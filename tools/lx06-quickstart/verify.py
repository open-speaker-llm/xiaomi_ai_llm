"""离线验收发布 ZIP。仅在临时目录运行已核对的安装脚本，用替身代替设备命令。"""

import argparse
import lzma
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import package as pkg

# SHA256SUMS 与 ZIP 在一起，只能识别传输出错。模拟前再对照仓库内审核过的版本。
ARCHIVES = {
    "base.tar": "997a28ea8e772073f77d0d311dec16fab37fac7cf9662df23f5d5e12683d6be9",
    "pair.tar": "f2c125f139cff4ff2e68210affa680baf79eca086c57d4a0e79890a35035c34b",
    "tasks.tar": "418bbd2bb268b970479c0d9ebdbac83eeef2c8e6eb138a20ba5b75d7aad69d67",
    "voice.tar": "b13ad7ff8a2592073f0845135cfdfba34f4044b277140486899d118a4717007c",
}
MOCK = r"""
id() { echo 0; }
micocfg_model() { echo LX06; }
fw_env() { if [ "$2" = board_id ]; then echo 3; else echo boot0; fi; }
uci() { echo 1.94.14; }
flock() { :; }
sync() { :; }
pidof() { return 1; }
df() { echo disk 102400 0 102400; }
ls() { case "$1" in -ln|-ldn) command ls "$@" | awk '{sub(/[@+]$/, "", $1); $3=0; $4=0; print}';; *) command ls "$@";; esac; }
sha256sum() { shasum -a 256 "$@"; }
sh() { if [ "$1" = -n ]; then /bin/sh "$@"; elif [ "$2" = status ]; then echo FULL_READY; else return 1; fi; }
"""


def verify_list(files, key):
    rows = files[key].decode().splitlines()
    seen = set()
    for row in rows:
        digest, name = row.split("  ")
        pkg.check(
            name not in seen and pkg.sha(files[name]) == digest, "摘要错误 " + name
        )
        seen.add(name)
    return seen


def contains(content, data):
    pkg.check(pkg.sha(data).encode() in content, "未找到引用的运行摘要")


def verify_links(parts, tasks):
    base = pkg.unpack(parts["base.tar"])
    voice = pkg.unpack(parts["voice.tar"])
    nested = pkg.unpack(lzma.decompress(voice["voice.tar.xz"]))
    addon = lzma.decompress(voice["doubao.xz"])
    shared = {k.split("/")[1]: v for k, v in base.items() if k.startswith("lx06-full/")}
    shared["ettsc"] = pkg.unpack(lzma.decompress(shared["core.tar.xz"]))["ettsc"]
    route = {k.split("/")[1]: v for k, v in base.items() if k.startswith("lx06-route/")}
    contains(tasks["stage.sh"], parts["base.tar"])
    contains(tasks["voice-stage.sh"], parts["voice.tar"])
    contains(tasks["guard.sh"], base["lx06-voice/boot.sh"])
    contains(tasks["voice-boot.sh"], base["lx06-voice/boot.sh"])
    for profile in (route, nested):
        contains(tasks["voice-boot.sh"], profile["payload.sha256"])
    contains(tasks["device.sh"], base["lx06-voice/boot.sh"])
    pkg.check(
        voice["boot.before"] == base["lx06-voice/voice-start.sh"], "基础入口不匹配"
    )
    for name in ("boot.before", "boot.voice"):
        contains(base["lx06-voice/boot.sh"], voice[name])
        contains(tasks["device.sh"], voice[name])
    for name in ("voice.sh", "voice.tar.xz", "doubao.xz"):
        contains(tasks["voice-stage.sh"], voice[name])
    for profile, program in ((route, route["doubao-voice"]), (nested, addon)):
        verify_list(profile, "payload.sha256")
        verify_list(profile, "install.sha256")
        verify_list(
            {**shared, "shared.sha256": profile["shared.sha256"]}, "shared.sha256"
        )
        core = pkg.unpack(lzma.decompress(profile["core.tar.xz"]))
        core["ettsc"] = shared["ettsc"]
        verify_list(core, "manifest.sha256")
        contains(voice["voice.sh"], profile["install.sha256"])
        contains(profile["manager.sh"], program)
        contains(profile["manager.sh"], profile["payload.sha256"])
        for binary in (program, profile.get("lx06-muse-dialogue", program)):
            pkg.check(
                binary[:6] == b"\x7fELF\x02\x01" and binary[18:20] == b"\xb7\0",
                "错误架构",
            )
            contains(binary, profile["payload.sha256"])
            for member in ("native_asr.so", "native_asr_ctl", "common.sh"):
                contains(binary, core[member])
    contains(nested["manager.sh"], nested["lx06-muse-dialogue"])
    for mode in ("off", "pause"):
        script = tasks[f"pair-{mode}.sh"]
        contains(script, parts["pair.tar"])
        pkg.check(
            b"advertise 600 " in script and b"--fifo" not in script, "配对传输路径错误"
        )


def simulate(parts, tasks, models):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        data = root / "data"
        data.mkdir(0o700)
        (root / "tmp").mkdir(0o700)
        (root / "mounts").write_text("/dev/mtdblock4 / squashfs ro 0 0\n")

        def execute(name, *args, stdin=b"", success=True):
            src = tasks[name + ".sh"].decode()
            if name == "stage":
                expected = src.split('[ "$result" = \'', 1)[1].split("' ]", 1)[0]
                src = (
                    src[: src.index("compare_stock() {")]
                    + f"compare_stock() {{ echo '{expected}'; }}\n"
                    + src[src.index("result=$(compare_stock)") :]
                )
            src = re.sub(r"/(data|tmp)/", lambda m: str(root) + m[0], src)
            src = src.replace("cd /data\n", f'cd "{data}"\n').replace(
                "/proc/mounts", str(root / "mounts")
            )
            src = src.replace("df -k /data", f'df -k "{data}"')
            result = subprocess.run(
                ["sh", "-c", MOCK + src, "test", *args],
                cwd=root,
                input=stdin,
                capture_output=True,
                timeout=20,
                check=False,
            )
            pkg.check(
                (result.returncode == 0) == success,
                f"{models} {name} 返回 {result.returncode}",
            )
            return result.stdout

        execute("stage", models, stdin=parts["base.tar"][:-1], success=False)
        pkg.check(not list(data.iterdir()), "断传时已有写入")
        execute("stage", models, stdin=parts["base.tar"])
        execute("stage", models, stdin=parts["base.tar"], success=False)
        for n, name in (("1", "DEEPSEEK"), ("5", "DOUBAO")):
            if n in models:
                pkg.check(name.encode() in execute("device", "inspect"), "凭据选择错误")
                execute("device", name, stdin=b"invalid", success=False)
                execute("device", name, stdin=b"synthetic-example")
                execute("device", "REPLACE", n, stdin=b"invalid", success=False)
                dest = data / (
                    "lx06-full/api_key" if n == "1" else "lx06-doubao/voice.key"
                )
                pkg.check(dest.read_bytes() == b"synthetic-example", "原凭据被覆盖")
        pkg.check(b" READY " in execute("device", "inspect"), "基础服务未就绪")
        if "6" in models:
            muse = data / "lx06-muse"
            muse.mkdir(0o700)
            for name in ("sdk_token", "identity.json", "pairing.json"):
                (muse / name).write_bytes(b"synthetic")
                (muse / name).chmod(0o600)
            execute("voice-stage", stdin=parts["voice.tar"])
            pkg.check(
                (data / "lx06-muse-voice-v7/doubao.xz").exists() == ("5" in models),
                "选装豆包错误",
            )
            pkg.check(b"STAGED BOUND" in execute("device", "inspect"), "语音包状态错误")


def exercise_control(parts, tasks):
    """让电脑向导和包内 V8 脚本共用临时目录。只替换硬件、进程和传输。"""
    from unittest.mock import patch

    import quick

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        data = root / "data"
        data.mkdir()
        (root / "tmp").mkdir()
        (root / "mounts").write_text("/dev/mtdblock4 / squashfs ro 0 0\n")
        maintenance = data / "lx06-maintenance"
        maintenance.mkdir(0o700)
        (maintenance / "enabled").write_text("lx06-maintenance-v1\n")
        (maintenance / "enabled").chmod(0o600)
        hook = maintenance / "ssh-start.sh"
        original = b"#!/bin/sh\nwait\nexit 0\n"
        hook.write_bytes(original)
        hook.chmod(0o700)
        (root / "rc.local").write_text(str(hook) + "\n")
        mock = (
            MOCK[: MOCK.index("sh() {")]
            + r"""
df() { echo disk 102400 0 102400 0% .; }
target() { :; }
sample() { ram=45000; tmp=31000; data=8000; }
sh() {
    case "$1" in
        */lx06-route/manager.sh)
            case "$2" in
                status) [ -f running ] && echo FULL_READY ;;
                stop) rm running; mkdir -p ./tmp/lx06-full; echo RESTORED >./tmp/lx06-full/stopped ;;
                start) touch running ;;
                *) return 1 ;;
            esac ;;
        *) /bin/sh "$@" ;;
    esac
}
"""
        )
        for name in (
            "device.sh",
            "stock.sh",
            "stage.sh",
            "guard.sh",
            "manage.sh",
            "voice-boot.sh",
        ):
            src = tasks[name].decode()
            if name in ("stock.sh", "stage.sh"):
                expected = src.split('[ "$result" = \'', 1)[1].split("' ]", 1)[0]
                src = (
                    src[: src.index("compare_stock() {")]
                    + f"compare_stock() {{ echo '{expected}'; }}\n"
                    + src[src.index("result=$(compare_stock)") :]
                )
            src = re.sub(r"/(data|tmp)/", lambda m: str(root) + m[0], src)
            src = src.replace("cd /data\n", f'cd "{data}"\n')
            src = src.replace("/proc/mounts", str(root / "mounts")).replace(
                "/etc/rc.local", str(root / "rc.local")
            )
            src = src.replace(
                "d5bfb61d0c4792eaba38646f6e7651cc9fb573a1eb3f473218ca2f184f3a2b34",
                pkg.sha(original),
            )
            if name == "guard.sh":
                src += mock
            (root / name).write_text(mock + src)
        (root / "base.sha256").write_bytes(tasks["base.sha256"])
        (root / "session").write_text(
            '#!/bin/sh\n[ "$1" = start ] && exec /bin/sh ./device.sh START\n'
        )
        (root / "session").chmod(0o700)

        class Local:
            files = parts
            space = quick.Space(45000, 31000, 8000)

            def task(self, action, data=b"", *, fail=False):
                if action.startswith(("key ", "replace ")):
                    data += b"\n"
                result = subprocess.run(
                    ["sh", "manage.sh", *action.split()],
                    cwd=root,
                    input=data,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                pkg.check(
                    (result.returncode != 0) == fail,
                    f"控制脚本 {action} 返回 {result.returncode}",
                )
                return result.stdout.decode().strip()

            def status(self):
                return quick.Status.parse(self.task("inspect"))

            def stage(self, models):
                pkg.check(
                    self.task("stage " + models, parts["base.tar"])
                    == "PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART",
                    "未确认暂存",
                )

        speaker = Local()
        pkg.check(speaker.status().hook == "clean", "初始状态错误")
        speaker.task("stage 15", parts["base.tar"][:-16], fail=True)
        pkg.check(speaker.status().models == "15", "未保留续装选择")
        # 最后一个目录发布前模拟断电。保留原始暂存文件和三个已发布目录。
        stage = root / "stage.sh"
        normal = stage.read_text()
        point = '    absent "$dir" && mv "$w/$dir" "$dir" || exit 20'
        pkg.check(normal.count(point) == 1, "基础包发布顺序变化")
        stage.write_text(
            normal.replace(
                point, '    [ "$dir" != lx06-voice ] || kill -KILL $$\\n' + point
            )
        )
        try:
            speaker.task("stage 15", parts["base.tar"], fail=True)
        finally:
            stage.write_text(normal)
        pkg.check(
            speaker.status().need == "CLEANUP" and not (data / "lx06-voice").exists(),
            "未识别部分安装",
        )
        pkg.check(
            speaker.task("recover") == "RECOVERED"
            and not list(data.glob(".voice-new.*"))
            and not (data / "lx06-full").exists(),
            "未清除上次基础安装",
        )

        with patch.object(
            quick, "credential", return_value=b"synthetic-example"
        ) as ask:
            quick.install(speaker, speaker.status(), "15")
            quick.install(speaker, speaker.status(), "15")
            pkg.check(
                ask.call_count == 2 and speaker.status().complete(), "重复安装错误"
            )
        # 运行组包后的真实入口。先移开临时副本中的启动器，不会执行 ARM 程序。
        launcher = data / "lx06-voice/boot.sh"
        moved = root / "saved-launcher"
        launcher.rename(moved)
        try:
            subprocess.run(
                ["sh", str(hook)], cwd=root, timeout=10, check=True, capture_output=True
            )
            pkg.check(
                speaker.task("logs").endswith(" BOOT_MISSING"), "包内启动日志缺失"
            )
        finally:
            moved.rename(launcher)
        speaker.task("replace 1", b"invalid", fail=True)
        key = data / "lx06-full/api_key"
        pkg.check(key.read_bytes() == b"synthetic-example", "错误凭据覆盖了旧值")
        pkg.check(
            speaker.task("remove 5") == "KEPT 1"
            and speaker.status().complete()
            and key.is_file(),
            "单独卸载失败",
        )
        pkg.check(
            speaker.task("remove 1") == "STOCK"
            and speaker.status().hook == "clean"
            and hook.read_bytes() == original,
            "原入口未恢复",
        )
        print("电脑向导与包内控制脚本联测通过")


def main(path):
    pkg.check(
        path.with_suffix(".zip.sha256").read_bytes()
        == pkg.manifest({path.name: path.read_bytes()}),
        "整包校验失败",
    )
    with zipfile.ZipFile(path) as z:
        files = {}
        for row in z.infolist():
            name = row.filename.removeprefix(pkg.TITLE + "/")
            pkg.check(name != row.filename and name not in files, "归档路径错误")
            files[name] = z.read(row)
            pkg.inspect(name, files[name])
    pkg.check(
        verify_list(files, "SHA256SUMS") == files.keys() - {"SHA256SUMS"}, "多余文件"
    )
    for n in (
        "LICENSE",
        "README.txt",
        "CHECKLIST.md",
        "USB.md",
        "THIRD-PARTY.md",
        "source/bluez/COPYING",
        "source/sdk/LICENSE",
        "licenses/muse.txt",
        "licenses/zig/LICENSE",
    ):
        pkg.check(n in files, "缺少许可 " + n)
    import audit_quick

    audit_quick.bundle_files(files)
    parts = {n: d for n, d in files.items() if n.endswith(".tar")}
    pkg.check(
        {k: pkg.sha(v) for k, v in parts.items()} == ARCHIVES, "归档不属于已核对的版本"
    )
    pkg.check(len({k.casefold() for k in files}) == len(files), "存在 Windows 同名文件")
    for name in files:
        pkg.check(
            not re.search(
                r'(^|/)(NUL|CON|PRN|AUX|LPT[0-9]|COM[0-9])(\.|/|$)|[<>:"\\|?*]|[. ](/|$)',
                name,
                re.IGNORECASE,
            ),
            "Windows 不支持的文件名",
        )
    for entry in ("quick.py", "usb_stock.py", "windows_usb.py", "baseline.py"):
        source = (
            pkg.HERE if entry != "baseline.py" else pkg.HERE.parent / "lx06-ssh-setup"
        )
        pkg.check(files[entry] == (source / entry).read_bytes(), "入口与仓库版本不符")
    for name, blob in parts.items():
        pkg.scan_payload(name, blob)
    tasks = pkg.unpack(parts["tasks.tar"])
    pkg.check(
        verify_list(tasks, "tasks.sha256") == tasks.keys() - {"tasks.sha256"},
        "脚本清单不完整",
    )
    for name in ("guard.sh", "manage.sh"):
        pkg.check(files[name] == tasks[name], "控制文件不符")
    verify_links(parts, tasks)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, content in files.items():
            if name in {
                *ARCHIVES,
                "guard.sh",
                "manage.sh",
                "quick.py",
                "usb_stock.py",
                "windows_usb.py",
                "baseline.py",
                "SHA256SUMS",
            }:
                (root / name).write_bytes(content)
        for entry in ("quick.py", "usb_stock.py"):
            subprocess.run(
                [sys.executable, "-B", entry, "--help"],
                cwd=root,
                check=True,
                stdout=subprocess.DEVNULL,
            )
        subprocess.run(
            [sys.executable, "-B", "-c", "import quick;quick.package()"],
            cwd=root,
            check=True,
        )
    exercise_control(parts, tasks)
    for models in ("1", "5", "6", "15", "16", "56", "156"):
        simulate(parts, tasks, models)
        print("通过", models, flush=True)
    print("ZIP 核对通过", len(files), "个文件，含许可和对应源码。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    main(parser.parse_args().zip)
