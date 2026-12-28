"""核对本机构建的两个配对文件。只有显式授权后才传到未绑定的音箱。"""
import argparse
import hashlib
import io
from pathlib import Path
import shlex
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
PINS = {
    "radio": "f488ee04e89455155587ef7320016f4aeb13b52ba047a816526f288c619fbcbc",
    "probe.tgz": "2b8acee4f11c725732e80cbdb05f6a1a20fdd23e91582f16a21128e9ebb38cf9",
}


def prepare(folder):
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
    if template.count("@ARCHIVE@") != 1:
        raise ValueError("配对校验字段异常")
    script = template.replace("@ARCHIVE@", hashlib.sha256(payload).hexdigest())
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    return script, payload


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--check", action="store_true", help="仅离线校验")
    choice.add_argument("--pause-gateway-once", action="store_true",
                        help="授权本次配对临时暂停米家网关，可能中断相关自动化")
    args = p.parse_args()
    script, data = prepare(args.folder)
    if args.check:
        print("PAIR_PACKAGE_OK")
        return
    print("本次仅允许暂停一次米家网关。等终端显示设备名，再在手机上确认。", flush=True)
    result = subprocess.run([str(HERE.parent / "connect.sh"), shlex.join(["/bin/sh", "-c", script])],
                            input=data, timeout=210)
    if result.returncode:
        raise SystemExit(f"配对未完成或恢复尚未确认，先检查米家网关和配对状态。代码 {result.returncode}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise SystemExit(f"操作中止，请检查构建目录和音箱状态。{type(exc).__name__}") from None
