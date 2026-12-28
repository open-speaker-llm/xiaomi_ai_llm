"""用已校验的公开构建生成 LX06 本机安装文件。只在打包电脑运行。"""
import argparse
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "device/doubao")]
import kit
import stage_public
from pairing import pair

NAME = "lx06-multimodel-persistent-v7.run"
PROBE = "lx06-memory-check.sh"
MAIL = r"""
# 等输入完整后才计登录超时。空输入不会启动客户端。
set +x
message=$(cat)
[ -n "$message" ] && [ "${#message}" -le 768 ] || exit 18
printf '%s' "$message" | timeout -t 32 "$N/lx06-muse-dialogue" mail-setup
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(parts):
    output = io.BytesIO()
    with tarfile.open(mode="w", fileobj=output, format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(parts.items()):
            if not re.fullmatch(r"[a-z][a-z0-9.-]*", name):
                raise ValueError("不支持的文件名")
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o700 if name == "input" else 0o600
            tar.addfile(entry, io.BytesIO(data))
    return output.getvalue()


def shell(code):
    data = code.encode() if isinstance(code, str) else code
    if re.search(rb"@[A-Z_]+@", data) or b"/data/lx06-maintenance/" in data:
        raise ValueError("安装脚本仍含占位符或旧版路径")
    subprocess.run(["sh", "-n"], input=data, check=True)
    return data


def build_input(temp):
    output = temp / "input"
    subprocess.run(["zig", "cc", "-target", "aarch64-linux-musl", "-static", "-Oz", "-s",
                    "-Wall", "-Wextra", "-Werror", str(HERE / "input.c"), "-o", str(output)],
                   check=True)
    data = output.read_bytes()
    if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError("输入助手的架构不符")
    return data


def resources(parts):
    # 预留四键文件、语音归档、部署脚本的 2200 + 300 KiB 余量和目录开销。
    base = parts["base.tar"]
    base_data = stage_public.minimum_data_kib(base)
    voice_kib = (len(parts["keys"]) + len(parts["voice.tar"]) + 1023) // 1024
    voice_data = max(4609, 2200 + 300 + 128 + voice_kib)
    sizes = {"BASE_DATA": base_data, "VOICE_DATA": voice_data,
             "NEW_DATA": max(base_data, len(base) // 1024 + 256 + voice_data)}
    script = (HERE / "resources.sh").read_text()
    for name, value in sizes.items():
        script = script.replace("@" + name + "@", str(value))
    return script


def contents(inputs, doubao, folder, prompt):
    kit.check_kit(folder)
    if kit.installed_kit(folder) is not kit.PUBLIC:
        raise ValueError("本机助手仅支持公开版")
    base = kit.read(folder / "voice-start.sh", kit.PUBLIC.boot)
    files, values, standby = kit.assemble(folder, base)
    entry = (HERE / "device.sh").read_text().replace("\n@PUBLIC@\n", "\n" + kit.entry_script(
        kit.BASE, kit.PUBLIC) + "\n")
    for name, value in {"INITIAL": kit.PUBLIC.boot, "KEYS": values["BOOT"],
                        "VOICE": values["AFTER"], "KEYPIN": kit.KEY_PIN,
                        "STANDBY": kit.sha(standby)}.items():
        entry = entry.replace("@" + name + "@", value)
    payload = {"base.tar": stage_public.bundle(inputs, doubao),
               "keys": kit.read(folder / kit.KEY_NAME, kit.KEY_PIN)}
    scripts = {
        "assistant": (HERE / "assistant.sh").read_text(),
        "cleanup": (HERE / "cleanup.sh").read_text(),
        "device": entry,
        "stage": stage_public.command(payload["base.tar"]),
        "stock": stage_public.command(payload["base.tar"], check_only=True),
        "gateway": pair.gateway_query(),
        "sdk-check": kit.provision_sdk.CHECK,
        "sdk-save": kit.provision_sdk.CHECK + kit.provision_sdk.INSTALL,
        "key-save": kit.install.CMD.replace("@SHA@", kit.KEY_PIN),
        "mail-check": kit.mail_check(values),
        "mail-save": kit.mail_check(values) + MAIL,
        "mail-remove": kit.mail_remove_command(values),
        "uninstall-check": kit.uninstall_check(kit.PUBLIC),
        "uninstall": kit.uninstall_command(files, kit.PUBLIC),
    }
    for mode in ("off", "pause"):
        cmd, data = pair.prepare(folder / "pairing", mode == "pause", kit.PUBLIC)
        if payload.setdefault("pair.tar", data) != data:
            raise ValueError("配对程序不一致")
        scripts["pair-" + mode] = cmd
    for action in ("check", "install", "enable", "status", "remove"):
        scripts["keys-" + action] = kit.standby.compose(action, base, standby)[0]
    for action in ("stage", "verify", "install", "status", "rollback", "recover"):
        cmd, data = kit.deploy.command(action, files, values)
        scripts["voice-" + action] = cmd
        if action == "stage":
            payload["voice.tar"] = data
    scripts["resources"] = resources(payload)
    tasks = {name + ".sh": shell(code) for name, code in scripts.items()}
    tasks["input"] = prompt
    payload["tasks.tar"] = archive(tasks)
    return payload


def filename(profile):
    if profile == "full":
        return NAME
    if profile in ("base", "pair", "voice", "manage"):
        return f"lx06-{profile}.run"
    raise ValueError("不支持的安装阶段")


def wrap(parts, profile="full", *, probe_sha):
    body = archive(parts)
    header = (HERE / "header.sh").read_text().replace("@LENGTH@", str(len(body)))
    header = header.replace("@PROFILE@", profile).replace("@FILENAME@", filename(profile))
    header = header.replace("@PROBE_SHA@", probe_sha)
    header = header.replace("@DIGEST@", sha(body)).replace("@TASK_SHA@", sha(parts["tasks.tar"]))
    size = len(header.encode()) - len("@TOTAL@") + 12 + len(body)
    data = shell(header.replace("@TOTAL@", f"{size:12d}")) + body
    if len(data) != size:
        raise ValueError("长度异常")
    return data


def preflight(parts, packages):
    # 按实际文件向上取整到 4 KiB，再预留 1 MiB 展开控制文件。
    script = (HERE / "preflight.sh").read_text().replace("@NAME@", NAME)
    for profile in ("full", "base", "pair", "voice"):
        name = filename(profile)
        overhead = (len(packages[name]) + 4095) // 4096 * 4 + 1024
        script = script.replace("@" + profile.upper() + "@", str(overhead))
    return shell("#!/bin/sh\nset -eu\nexport PATH=/bin:/usr/bin:/sbin:/usr/sbin LC_ALL=C\n" + resources(parts) + script)


def build(inputs, doubao, work, pairing):
    with tempfile.TemporaryDirectory() as td:
        temp = Path(td)
        # 从源代码和已固定的程序重新组装。绝不复制用户配置或已有工具包。
        kit.pack(work, pairing, temp / "kit")
        parts = contents(inputs, doubao, temp / "kit", build_input(temp))
        profiles = {"full": parts}
        # 可选分步包，减小 /tmp 在配对、切换和日常维护期间的常驻占用。
        for profile, files in (("base", ["base.tar"]), ("pair", ["pair.tar"]),
                               ("voice", ["keys", "voice.tar"]), ("manage", [])):
            profiles[profile] = {k: parts[k] for k in ["tasks.tar", *files]}
        # 预检脚本依赖各包的长度。先按固定宽度预留摘要，再写入同版预检脚本的 SHA-256。
        packages = {filename(p): wrap(files, p, probe_sha="0" * 64) for p, files in profiles.items()}
        probe = preflight(parts, packages)
        for profile, files in profiles.items():
            name = filename(profile)
            data = wrap(files, profile, probe_sha=sha(probe))
            if len(data) != len(packages[name]):
                raise ValueError("预检脚本中的安装包长度失效")
            yield name, data
        yield PROBE, probe


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "doubao", "work", "pairing", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    packages = build(args.inputs, args.doubao, args.work, args.pairing)
    args.output.mkdir(mode=0o700)
    index = []
    for name, data in packages:
        path = args.output / name
        with path.open("xb") as f:
            f.write(data)
        if name != PROBE:
            subprocess.run(["sh", str(path), "--check"], check=True)
        index.append(f"{sha(data)}  {name}\n")
        print(f"{name}  {len(data)} bytes")
    (args.output / "SHA256SUMS").write_text("".join(index))
    print("LX06_SPEAKER_INSTALLER_OK")


if __name__ == "__main__":
    main()
