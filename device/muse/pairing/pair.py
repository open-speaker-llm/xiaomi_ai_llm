"""核对本机构建的两个配对文件。只有显式授权后才传到未绑定的音箱。"""
import argparse
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ssh_stream import frame
from speaker_layout import PUBLIC, installed_kit, launcher_guard

WORKER = "d31491e530f844cf17e356c174fb5f63e6da0e650d932cf5516806f3348deef7"
PINS = {
    "radio": "c6770512be637caad361730afc7f67c8d3312b0bbcf627c13cd522b5f0d0a8aa",
    "probe.tgz": "3c93dbc6973131f1422dac29dab64ba96d36dae5057de52f83214044b7f49aa7",
}


def gateway_query():
    """独立预检与正式配对使用完全相同的只读状态判断。"""
    s = (HERE / "session.sh").read_text()
    start = s.index("gateway_state() {")
    end = s.index('[ "$(id -u)"', start)
    return "set -eu\nG=/etc/init.d/mibt_mesh\n" + s[start:end] + "gateway_state\n"


# 电脑端工具仍可独立运行。先验证归档，再直接从中解压静态配对进程。
UNPACK = r"""cat >in.tar
[ "$(sha256sum in.tar|cut -d' ' -f1)" = "@ARCHIVE@" ] || exit 18
tar -xf in.tar radio
mkdir bundle
tar -xOf in.tar probe.tgz | (umask 022; tar -xzf - -C bundle)
rm -f in.tar"""


def prepare(folder, allow_pause=False, layout=PUBLIC, *, unpack=UNPACK):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, digest in PINS.items():
            path = folder / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"缺少配对文件 {name}")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"配对文件校验失败 {name}")
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o700 if name == "radio" else 0o600
            archive.addfile(entry, io.BytesIO(data))
    payload = buf.getvalue()
    template = (HERE / "session.sh").read_text()
    if template.count("@UNPACK@") != 1 or unpack.count("@ARCHIVE@") != 1:
        raise ValueError("配对校验字段异常")
    script = layout.render(template).replace("@UNPACK@", unpack)
    script = script.replace("@ARCHIVE@", hashlib.sha256(payload).hexdigest())
    script = script.replace("@WORKER@", WORKER)
    script = script.replace("@BOOT@", layout.boot).replace("@ROUTE@", layout.route)
    script = script.replace("@LAUNCHER@", launcher_guard(layout))
    script = script.replace("@ALLOW_PAUSE@", "yes" if allow_pause else "no")
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    return script, payload


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--check", action="store_true", help="仅离线校验")
    choice.add_argument("--gateway-off", action="store_true", help="仅在网关已关闭时配对，禁止启停网关")
    choice.add_argument("--pause-gateway-once", action="store_true",
                        help="授权本次配对临时暂停米家网关，可能中断相关自动化")
    args = p.parse_args()
    layout = PUBLIC if args.check else installed_kit(HERE.parent)
    script, data = prepare(args.folder, args.pause_gateway_once, layout)
    cmd, stream = frame(script, data)
    if args.check:
        print("PAIR_PACKAGE_OK")
        return
    print("仅允许已停用的网关，保持关闭。" if args.gateway_off else "网关开启时只临时暂停一次。")
    print("等终端显示设备名，再在手机上确认。", flush=True)
    result = subprocess.run([str(HERE.parent / "connect.sh"), cmd],
                            input=stream, timeout=210)
    if result.returncode:
        raise SystemExit(f"配对未完成或恢复尚未确认，先检查米家网关和配对状态。代码 {result.returncode}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise SystemExit(f"操作中止，请检查构建目录和音箱状态。{type(exc).__name__}") from None
