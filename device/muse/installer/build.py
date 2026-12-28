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
            entry.mode = 0o700 if name in ("input", "stream") else 0o600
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


def build_stream(temp, payload, *, native=False):
    """把已固定的归档布局和块摘要编入接收器。native 仅用于离线测试。"""
    block = 65536

    def literal(digest):
        return "{" + ",".join(map(str, digest)) + "}"

    layout = [f"pub const block = {block};", f"pub const total = {len(payload)};"]
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tar:
        if tar.getnames() != list(pair.PINS):
            raise ValueError("配对归档布局错误")
        for entry in tar.getmembers():
            if not entry.isfile() or sha(tar.extractfile(entry).read()) != pair.PINS[entry.name]:
                raise ValueError("配对归档内容错误")
            field = entry.name.split(".")[0]
            layout += [f"pub const {field} = {entry.offset_data};",
                       f"pub const {field}_size = {entry.size};"]
    layout += ["pub const digest = [32]u8" + literal(hashlib.sha256(payload).digest()) + ";",
               "pub const hashes = [_][32]u8{"]
    for pos in range(0, len(payload), block):
        layout.append("." + literal(hashlib.sha256(payload[pos:pos + block]).digest()) + ",")
    layout.append("};")
    (temp / "layout.zig").write_text("\n".join(layout))
    (temp / "stream.zig").write_bytes((HERE / "stream.zig").read_bytes())
    target = [] if native else ["-target", "aarch64-linux-musl", "-static"]
    subprocess.run(["zig", "build-exe", "stream.zig", "-lc", "-O", "ReleaseSmall", "-fstrip",
                    "-femit-bin=stream", *target], cwd=temp, check=True)
    data = (temp / "stream").read_bytes()
    if not native and (data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00"):
        raise ValueError("配对接收器的架构不符")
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
    receiver = (HERE / "receive.sh").read_text().replace("@RADIO@", pair.PINS["radio"])
    for mode in ("off", "pause"):
        cmd, data = pair.prepare(folder / "pairing", mode == "pause", kit.PUBLIC, unpack=receiver)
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
    tasks["stream"] = build_stream(folder.parent, payload["pair.tar"])
    payload["tasks.tar"] = archive(tasks)
    return payload


def filename(profile):
    if profile == "full":
        return NAME
    if profile in ("base", "pair", "voice", "manage"):
        return f"lx06-{profile}.run"
    raise ValueError("不支持的安装阶段")


def direct_args(package, payload):
    # 只有管理包接收同一批构建的配对包。跳过外层头和尾，整个文件仍需校验。
    prefix = package.index(payload)
    suffix = len(package) - prefix - len(payload)
    if not (0 < prefix <= 65536 and 0 < suffix <= 1048576):
        raise ValueError("直传包布局错误")
    return f"{prefix:08d} {suffix:08d} {sha(package)}"


def wrap(parts, profile="full", *, probe_sha, direct=""):
    body = archive(parts)
    header = (HERE / "header.sh").read_text().replace("@LENGTH@", str(len(body)))
    header = header.replace("@PROFILE@", profile).replace("@FILENAME@", filename(profile))
    if profile == "manage":
        if not re.fullmatch(r"[0-9]{8} [0-9]{8} [a-f0-9]{64}", direct):
            raise ValueError("缺少配对包的直传参数")
    elif direct:
        raise ValueError("只有管理包能接收直传参数")
    header = header.replace("@PROBE_SHA@", probe_sha).replace("@DIRECT@", direct)
    header = header.replace("@DIGEST@", sha(body)).replace("@TASK_SHA@", sha(parts["tasks.tar"]))
    size = len(header.encode()) - len("@TOTAL@") + 12 + len(body)
    data = shell(header.replace("@TOTAL@", f"{size:12d}")) + body
    if len(data) != size:
        raise ValueError("长度异常")
    return data


def preflight(parts, packages):
    # 按实际文件向上取整到 4 KiB，再预留 1 MiB 展开控制文件。
    script = (HERE / "preflight.sh").read_text().replace("@NAME@", NAME)
    for profile in ("full", "base", "pair", "voice", "manage"):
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
        placeholder = "00000000 00000000 " + "0" * 64
        packages = {filename(p): wrap(files, p, probe_sha="0" * 64,
                                      direct=placeholder if p == "manage" else "")
                    for p, files in profiles.items()}
        probe = preflight(parts, packages)
        pair_package = wrap(profiles["pair"], "pair", probe_sha=sha(probe))
        args = direct_args(pair_package, parts["pair.tar"])
        for profile, files in profiles.items():
            name = filename(profile)
            data = pair_package if profile == "pair" else wrap(
                files, profile, probe_sha=sha(probe), direct=args if profile == "manage" else "")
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
