"""校验 LX06 公开持久版。仅 --stage 在首次安装时向空目录上传程序，不启动服务。"""
import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "device/muse"))
from ssh_stream import frame

RELEASE = ROOT / "device/doubao/releases"
BOOT = {
    "boot.sh": "229a2b0aa598f0f71f591ad25fe6849fdcef4997dc65176fa50021737158341b",
    "voice-start.sh": "09302973527e3f0c61f1bef6abf8ae78ca31c2966bfd48080d93d7a973593389",
}
ROUTE = {"manager.sh", "doubao-voice", "core.tar.xz", "payload.sha256", "install.sha256", "shared.sha256"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(path, digest):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"缺少常规文件 {path.name}")
    data = path.read_bytes()
    if sha(data) != digest:
        raise ValueError(f"摘要不符 {path.name}")
    return data


def model_boot():
    """从已固定的旧模板生成修订 4 的独立入口，禁止与旧包混装。"""
    from speaker_layout import MODELS, MODELS_LAUNCHER, MODELS_VOICE, PUBLIC, PUBLIC_VOICE
    start = verified(RELEASE / "voice-start.sh", BOOT["voice-start.sh"])
    start = start.replace(PUBLIC.manager.encode(), MODELS.manager.encode())
    start = start.replace(PUBLIC.route.encode(), MODELS.route.encode())
    from speaker_layout import optional_doubao
    start = start.replace(b"route=/data/lx06-route\n", optional_doubao().encode() + b"route=/data/lx06-route\n")
    launcher = verified(RELEASE / "boot.sh", BOOT["boot.sh"])
    launcher = launcher.replace(PUBLIC.boot.encode(), MODELS.boot.encode())
    launcher = launcher.replace(PUBLIC_VOICE.encode(), MODELS_VOICE.encode())
    launcher = launcher.replace("V8 修订 3".encode(), "V8 修订 4".encode())
    if sha(start) != MODELS.boot or sha(launcher) != MODELS_LAUNCHER:
        raise ValueError("按需启动入口与清单不符")
    return {"boot.sh": launcher, "voice-start.sh": start}


def bundle(inputs, out, *, models=False):
    files = {}
    manifest = (RELEASE / ("models-base.sha256" if models else "duplex10-public.sha256")).read_bytes()
    verified(out / "SHA256SUMS", sha(manifest))
    for line in manifest.decode().splitlines():
        digest, name = line.split("  ")
        if name == "adapter.sha256":
            verified(out / name, digest)
            continue
        if name not in {"persistent/" + f for f in ROUTE}:
            raise ValueError("豆包清单有未知文件")
        files["lx06-route/" + Path(name).name] = verified(out / name, digest)
    if len(files) != len(ROUTE):
        raise ValueError("豆包程序不完整")
    if models:
        from speaker_layout import MODELS, MODELS_DOUBAO
        # 共享清单不列可选客户端。它有独立的启动摘要和安装时校验。
        key = "lx06-route/install.sha256"
        files[key] = files[key].replace(f"{MODELS_DOUBAO}  doubao-voice\n".encode(), b"")
        if sha(files[key]) != MODELS.route or sha(files["lx06-route/doubao-voice"]) != MODELS_DOUBAO:
            raise ValueError("可选豆包程序摘要不符")
    for line in files["lx06-route/shared.sha256"].decode().splitlines():
        digest, name = line.split("  ")
        if name not in ("core.tar.xz", "xzdec"):
            raise ValueError("共享清单有未知文件")
        files["lx06-full/" + name] = verified(inputs / "shared" / name, digest)
    boot = model_boot() if models else {n: verified(RELEASE / n, d) for n, d in BOOT.items()}
    for name, contents in boot.items():
        files["lx06-voice/" + name] = contents
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, content in sorted(files.items()):
            item = tarfile.TarInfo(name)
            item.size = len(content)
            item.mode = 0o600 if name.endswith((".xz", ".sha256")) else 0o700
            archive.addfile(item, io.BytesIO(content))
    return buf.getvalue()


def minimum_data_kib(data):
    return 2 * (len(data) // 1024 + 1) + 513


def command(data, *, check_only=False, models=False):
    # 强制沿用公开试用包同一组原厂文件比对。拒绝不明的机型、分区或覆盖挂载。
    compare = (ROOT / "tools/lx06-route/lx06-compare.sh").read_text()
    names = re.findall(r"^compare_file (/[a-zA-Z0-9_./-]+) [a-f0-9]{64}$", compare, re.M)
    if len(set(names)) != 8:
        raise ValueError("原厂文件校验列表不完整")
    expected = "\n".join(["LX06_COMPARE_V1", "model=LX06 rom=1.94.14 board=3 boot=boot0 root=mtdblock4-ro",
                          *(name + "=same" for name in names), "END_LX06_COMPARE"])
    check = r"""
set -eu
umask 077
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
[ "$(id -u)" = 0 ] || exit 11
compare_stock() {
@COMPARE@
}
result=$(compare_stock) || exit 12
[ "$result" = '@EXPECTED@' ] || exit 12
cd /data
exec 8<.
flock -n 8 || exit 13
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
empty_target() {
    for d in lx06-route lx06-full lx06-voice lx06-muse lx06-muse-voice-v7 lx06-doubao \
        /tmp/lx06-route-package /tmp/lx06-full /tmp/native_first_busy /tmp/native_followup/duplex.lease; do
        absent "$d" || return 1
    done
}
empty_target || exit 14
[ "$(df -k /data | awk 'END{print $4}')" -ge @SPACE@ ] || exit 15
""".replace("@COMPARE@", compare).replace("@EXPECTED@", expected).replace(
        "@SPACE@", str(minimum_data_kib(data)))
    if check_only:
        return check + "echo PUBLIC_TARGET_OK\n"
    save = ""
    if models:
        from speaker_layout import MODELS_DOUBAO
        save = """printf %s "$1" >lx06-full/models &&
    test -x lx06-route/doubao-voice &&
    [ "$(sha256sum lx06-route/doubao-voice | cut -d' ' -f1)" = @PIN@ ] &&
    { case "$1" in *5*) : ;; *) rm lx06-route/doubao-voice ;; esac; } &&""".replace("@PIN@", MODELS_DOUBAO)
        check += '\n@MODELS@\nvalid_models "$1" || exit 14\n'
    return check + r"""w=$(mktemp -d /data/.voice-new.XXXXXX)
trap 'rm -rf "$w"' EXIT
trap 'exit 16' HUP TERM INT
cat > "$w/files.tar"
[ "$(sha256sum "$w/files.tar" | cut -d' ' -f1)" = @SHA@ ] || exit 17
(
    cd "$w" &&
    mkdir -m 700 lx06-full lx06-route lx06-voice lx06-doubao &&
    tar -xf files.tar &&
    @SAVE_MODELS@
    (cd lx06-route && sha256sum -c install.sha256 >/dev/null) &&
    (cd lx06-full && sha256sum -c ../lx06-route/shared.sha256 >/dev/null) &&
    test -x lx06-full/xzdec && @CHECK_DOUBAO@ test -x lx06-route/manager.sh &&
    test -x lx06-voice/boot.sh && test -x lx06-voice/voice-start.sh &&
    sh -n lx06-voice/boot.sh && sh -n lx06-voice/voice-start.sh
) || exit 18
empty_target || exit 19
# 先完成校验。最后才放置入口。发生故障只清理本次创建的临时目录。
for dir in lx06-full lx06-doubao lx06-route lx06-voice; do
    absent "$dir" && mv "$w/$dir" "$dir" || exit 20
done
sync
echo PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART
""".replace("@SHA@", sha(data)).replace(
        "@SAVE_MODELS@", save).replace("@CHECK_DOUBAO@", "" if models else "test -x lx06-route/doubao-voice &&")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("out", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--stage", metavar="SSH_ALIAS")
    args = parser.parse_args()
    data = bundle(args.inputs, args.out)
    script = command(data)
    subprocess.run(["sh", "-n"], input=script.encode(), check=True)
    loader, stream = frame(script, data)
    if args.check:
        print("PUBLIC_STAGE_CHECK_OK")
        return
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.stage):
        parser.error("请使用已固定主机密钥的 SSH 主机别名")
    cmd = ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
           "-o", "ControlPath=none", "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
           "-l", "root", args.stage, loader]
    result = subprocess.run(cmd, input=stream, timeout=120, capture_output=True)
    if result.returncode or result.stdout.strip() != b"PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART":
        raise SystemExit(f"未确认上传成功。请先检查设备状态。代码 {result.returncode}")
    print("PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART")


if __name__ == "__main__":
    main()
