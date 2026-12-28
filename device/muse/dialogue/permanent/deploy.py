"""LX06 原厂全双工版本。仅使用已校验的固定包，不读取设备凭据。"""
import argparse
import io
import lzma
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "trial"), str(HERE.parents[1])]
import manage
import standby

sha = manage.sha
CACHE = manage.ROOT / "backups/lx06-muse-dialogue-offline-20261227"
PACKAGE = CACHE / "ram-trial/out-native-4/persistent"
SAVED = CACHE / "voice-install-v4"
PIN = "7fa42040f92ec7d99c2eefb7cae11d9858fa0d17010edf359d431584525852e9"
PREVIOUS = {
    "PREVIOUS_BOOT": "14e75bd12d3b439e070567f20dce1104d610eab5c937e5a6bb0f09a5ed7d7240",
    "PREVIOUS_LOADER": "fe2971a45d9c4caf6be471c3ecf2b55adf8efcd7e799707e06f2d0194cfa8137",
    "PREVIOUS_PACK": "94ab282708f7cabefa0a8d14fafffb5d39374ec7978fd8cda411cec69e72adbb",
    "PREVIOUS_INSTALL": "c5f8308bcbaa8f7558a66ca4cbec5f8b1adb09d61fb79cb637a17b7ddc1d21d8",
}
XZ = "0fef99d91061c62336d15b251b392d93a79122c3d78a4460539b03cec0f92983"

# 维护、网关及 SSH 初始化保持原样。只替换语音服务的启动分支。
HOOK = """# LX06_MUSE_NATIVE_DUPLEX_V4
voice=/data/lx06-muse-voice-v4
if valid_dir "$voice" && valid_file "$voice/voice.sh" @LOADER@ &&
    valid_file "$voice/boot.before" @BOOT@ &&
    [ ! -L "$voice/voice.tar.xz" ] && [ -f "$voice/voice.tar.xz" ] &&
    [ "$(sha256sum "$voice/voice.tar.xz" | cut -d' ' -f1)" = @PACK@ ] &&
    /bin/sh "$voice/voice.sh" eligible </dev/null >/dev/null 2>&1; then
    (
        trap "" HUP
        set -C
        exec /bin/sh "$voice/voice.sh" boot </dev/null >/tmp/lx06-voice-boot.log 2>&1
    ) &
    exit 0
fi
"""


def template(s, values):
    for key, value in values.items():
        s = s.replace("@" + key + "@", value)
    if re.search(r"@[A-Z][A-Z0-9_]*@", s):
        raise ValueError("校验字段不完整")
    return s


def archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.mode = 0o700 if name in ("manager.sh", "doubao-voice", "lx06-muse-dialogue",
                                         "voice.sh", "boot.before", "boot.voice") else 0o600
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def boot_before():
    with tarfile.open(standby.BASE, "r") as tar:
        old = tar.extractfile("lx06-maintenance/ssh-start.sh").read()
    if sha(old) != standby.ORIGINAL or not old.endswith(b"exit 0\n"):
        raise ValueError("原版基线不匹配")
    boot = old[:-7] + standby.HOOK.replace("@SCRIPT@", manage.KEYS).encode() + b"exit 0\n"
    if sha(boot) != manage.BOOT:
        raise ValueError("按键启动文件不匹配")
    return boot


def build():
    _, _, v = manage.prepare(PACKAGE)
    if v["NEW_INSTALL"] != PIN:
        raise ValueError("全双工包与预期摘要不符")
    boot = boot_before()
    data = archive({f: (PACKAGE / f).read_bytes() for f in manage.FILES})
    packed = lzma.compress(data, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32,
                           filters=[{"id": lzma.FILTER_ARM},
                                    {"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 1048576}])
    if lzma.decompress(packed) != data:
        raise ValueError("压缩包验证失败")
    v.update(PACK=sha(packed), XZ=XZ, **PREVIOUS)
    common = (manage.HERE / "guard.sh").read_text()
    prefix = "#!/bin/sh\n" + common[common.index("set -u\n"):common.index("base() {")]
    prefix += common[common.index("preview() {"):common.index("preflight() {")]
    prefix += common[common.index("disarm() {"):common.index("restore() {")]
    loader = template(prefix + (HERE / "voice.sh").read_text(), v).encode()
    v["LOADER"] = sha(loader)
    anchor = b"route=/data/lx06-route\n"
    if boot.count(anchor) != 1:
        raise ValueError("启动入口不唯一")
    after = boot.replace(anchor, template(HOOK, v).encode() + anchor)
    v["AFTER"] = sha(after)
    files = {"voice.tar.xz": packed, "voice.sh": loader, "boot.before": boot, "boot.voice": after}
    for code in [loader, boot, after]:
        subprocess.run(["/bin/sh", "-n"], input=code, check=True)
    return files, v


PREFIX = r"""
V=/data/lx06-muse-voice-v4
S=/data/lx06-maintenance/ssh-start.sh
M=/data/lx06-maintenance
O=/data/lx06-route
T=/tmp/lx06-muse-switch
LOG=/tmp/lx06-voice-install.log
files_ok() {
    private "$1" && hash_is "$1/boot.before" @BOOT@ && hash_is "$1/boot.voice" @AFTER@ &&
       hash_is "$1/voice.sh" @LOADER@ && hash_is "$1/voice.tar.xz" @PACK@ &&
       [ "$(ls -ln "$1/voice.sh" | awk '{print $1,$2,$3,$4}')" = '-rwx------ 1 0 0' ] &&
       sh -n "$1/voice.sh" && sh -n "$1/boot.voice" && sh -n "$1/boot.before"
}
private "$M" && private "$O" && hash_is "$O/install.sha256" @OLD_INSTALL@ &&
    (cd "$O" && sha256sum -c install.sha256 >/dev/null) &&
    awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
        END{exit !(n==1 && ok)}' /proc/mounts || exit 11
"""

STAGE = r"""
absent "$T" && absent "$V" && absent /tmp/native_first_busy &&
    absent /tmp/native_followup/duplex.lease || exit 12
if hash_is "$S" @BOOT@; then
    absent "$N" && sh "$O/manager.sh" status | grep -qx FULL_READY || exit 12
    current=@BOOT@
    reserve=2200
elif hash_is "$S" @PREVIOUS_BOOT@; then
    old=/data/lx06-muse-voice-v3
    private "$old" && hash_is "$old/voice.sh" @PREVIOUS_LOADER@ &&
        hash_is "$old/voice.tar.xz" @PREVIOUS_PACK@ &&
        sh "$old/voice.sh" status | grep -q ' VOICE_STANDBY_READY$' || exit 12
    current=@PREVIOUS_BOOT@
    reserve=1100
else exit 12; fi
exec 8<"$M"
flock -n 8 || exit 13
[ "$(df -k /data | awk 'END{print $4}')" -gt "$((reserve+@SIZE_KIB@))" ] || exit 14
d=$(mktemp -d /data/.muse-voice.XXXXXX)
private "$d" || exit 15
f=$(mktemp /tmp/.muse-voice.XXXXXX)
clear_stage() {
    rm -f "$f"
    if private "$d"; then
        rm -f "$d/voice.sh" "$d/boot.before" "$d/boot.voice" "$d/voice.tar.xz"
        rmdir "$d"
    fi
}
trap clear_stage EXIT
cat >"$f"
hash_is "$f" @UPLOAD@ && tar -xf "$f" -C "$d" && files_ok "$d" &&
    [ "$(df -k /data | awk 'END{print $4}')" -gt "$reserve" ] &&
    hash_is "$S" "$current" && absent "$V" || exit 16
mv "$d" "$V"
sync
files_ok "$V" && echo PERSISTENT_STAGED || exit 17
df -k /data
"""
RUN = r"""
files_ok "$V" || exit 18
case "$action" in
  verify|install) hash_is "$S" @BOOT@ || exit 19 ;;
  verify-upgrade|upgrade) hash_is "$S" @PREVIOUS_BOOT@ || exit 19 ;;
  rollback|boot-test) hash_is "$S" @AFTER@ || exit 20 ;;
  recover) hash_is "$S" @BOOT@ && private "$T" || exit 21 ;;
esac
case "$action" in
  verify|verify-upgrade) sh "$V/voice.sh" "$action" @AFTER@ ;;
  install|rollback|recover|upgrade)
    log=$(mktemp /tmp/lx06-voice-change.XXXXXX)
    (trap '' HUP; exec /bin/sh "$V/voice.sh" "$action" @AFTER@) </dev/null >"$log" 2>&1 &
    echo "JOB $! $log" ;;
  status)
    if hash_is "$S" @AFTER@; then
        echo VOICE_AUTO_ENABLED
        sh "$V/voice.sh" status @AFTER@
    elif hash_is "$S" @BOOT@; then
        echo ORIGINAL_BOOT
        sh "$O/manager.sh" status | grep -x FULL_READY
    else exit 22; fi
    sh /data/lx06-muse/standby.sh status | grep -E '^(STANDBY_RUNNING|STANDBY_STOPPED|WAITING_FOR_KEYS|MUTED)$' || :
    if [ ! -e /tmp/native_followup/duplex.lease ] && [ ! -e /tmp/native_first_busy ] &&
        [ ! -e /tmp/native_followup/route.pending ] && ! pidof lx06-muse-dialogue >/dev/null; then
        echo MUSE_IDLE_NO_LEASE
    fi
    awk '/MemAvailable:/{print $1,$2}' /proc/meminfo
    df -k /data ;;
  boot-test)
    # 已运行时只检查幂等性。没有执行维护、OTA 或 SSH 入口。
    sh "$V/voice.sh" status @AFTER@
    before=$(cat "$R/run/client.pid")
    sh "$V/voice.sh" boot
    [ "$before" = "$(cat "$R/run/client.pid")" ] && echo BOOT_REENTRY_NO_DUPLICATE || exit 23 ;;
esac
"""


def command(action, files, values):
    payload = archive(files) if action == "stage" else b""
    script = manage.HEADER.split("valid() {")[0] + PREFIX
    if action == "stage":
        script += STAGE
    elif action in ("install", "rollback", "recover", "verify", "boot-test", "status",
                    "verify-upgrade", "upgrade"):
        script += "action=" + action + "\n" + RUN
    else:
        raise ValueError("无效操作")
    script = template(script, dict(values, UPLOAD=sha(payload), SIZE_KIB=str(300 + len(payload)//1024)))
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    return script, payload


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "stage", "verify", "install", "status",
                                           "rollback", "recover", "boot-test", "verify-upgrade", "upgrade"))
    args = parser.parse_args()
    files, v = build()
    print("BOOT", v["AFTER"], "PACK_BYTES", len(files["voice.tar.xz"]), flush=True)
    if args.action == "build":
        SAVED.mkdir(mode=0o700, exist_ok=True)
        for name, payload in files.items():
            path = SAVED / name
            if path.exists():
                if path.read_bytes() != payload:
                    raise ValueError("本机已有不同版本 " + name)
            else:
                with path.open("xb") as f:
                    f.write(payload)
        print("LOCAL_VERIFIED")
        return
    if any((SAVED / k).read_bytes() != data for k, data in files.items()):
        raise ValueError("本地版本与本次验证不一致")
    script, data = command(args.action, files, v)
    ret = subprocess.run([str(manage.CONNECT), shlex.join(["/bin/sh", "-c", script])],
                         input=data, timeout=150)
    raise SystemExit(ret.returncode)


if __name__ == "__main__":
    main()
