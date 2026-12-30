"""管理 LX06 的按键待机。按固定备份核对启动文件，原文件只在设备内复制。"""

import argparse
import hashlib
import subprocess
import tarfile
from speaker_layout import LEGACY, PUBLIC
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKUPS = HERE.parents[1] / "backups"
CONNECT = BACKUPS / "lx06-recovery-20261110-final/connect.command"
BASE = BACKUPS / "lx06-doubao-stable-duplex10-20261222/installed.tar"
ORIGINAL = "93368589222f79e346fea1cf7d1100ff677e1ee61d0e58d1ba3587c5f349b67d"
ACTIONS = ("check", "install", "status", "enable", "disable", "remove", "boot-test")
HOOK = """# LX06_MUSE_STANDBY_V1
if valid_dir /data/lx06-muse && [ -f /data/lx06-muse/enabled ] &&
    valid_file /data/lx06-muse/standby.sh @SCRIPT@; then
    (
        trap "" HUP
        exec /bin/sh /data/lx06-muse/standby.sh run
    ) </dev/null >/dev/null 2>&1 &
fi
"""
REMOTE = r"""
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
D=/data/lx06-muse
M=/data/lx06-maintenance
S=$M/ssh-start.sh
A=$D/standby.sh
P=$D/boot.before-muse
MODE=@ACTION@
BASE=@BASE@
NEW=@NEW@
SHA=@SCRIPT@
safe_dir() {
    [ ! -L "$1" ] && [ -d "$1" ] &&
        ls -ldn "$1" | awk '$1=="drwx------" && $3==0 && $4==0 {ok=1} END{exit !ok}'
}
hash_is() {
    [ ! -L "$1" ] && [ -f "$1" ] &&
        ls -ldn "$1" | awk '$1=="-rwx------" && $2==1 && $3==0 && $4==0 {ok=1} END{exit !ok}' &&
        [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
}
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
installed() { hash_is "$S" "$NEW" && hash_is "$A" "$SHA" && hash_is "$P" "$BASE"; }
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
    [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
    [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || exit 20
safe_dir "$D" && safe_dir "$M" || exit 21
cd "$D"
exec 8<"$M"
flock -n 8 || exit 22
if [ "$MODE" = check ] || [ "$MODE" = install ]; then
    if installed; then echo HOOK_OK; /bin/sh "$A" status; exit 0; fi
    hash_is "$S" "$BASE" && absent "$A" && absent "$P" && absent "$D/enabled" || exit 23
    [ "$(df -k /data | awk 'END{print $4}')" -gt 3072 ] || exit 24
    [ ! -e /tmp/native_first_busy ] && [ ! -e /tmp/native_followup/duplex.lease ] || exit 25
    if pidof lx06-muse >/dev/null; then exit 26; fi
    (cd /data/lx06-route && sha256sum -c install.sha256 >/dev/null) || exit 27
    temp=$(mktemp -d "$D/.stage.XXXXXX")
    cleanup() { rm -f "$temp/script" "$temp/base" "$temp/start"; rmdir "$temp"; }
    trap cleanup EXIT
    trap 'exit 9' HUP INT TERM
    cp "$S" "$temp/base"
    chmod 700 "$temp/base"
    hash_is "$temp/base" "$BASE" || exit 28
    cat >"$temp/script" <<'MUSE_STANDBY_FILE'
@CONTENT@
MUSE_STANDBY_FILE
    chmod 700 "$temp/script"
    hash_is "$temp/script" "$SHA" || exit 29
    /bin/sh -n "$temp/script"
    /bin/sh "$temp/script" check </dev/null
    sed '$d' "$temp/base" > "$temp/start"
    cat >>"$temp/start" <<'MUSE_BOOT_HOOK'
@HOOK@exit 0
MUSE_BOOT_HOOK
    chmod 700 "$temp/start"
    hash_is "$temp/start" "$NEW" || exit 30
    /bin/sh -n "$temp/start"
    echo BASE_VERIFIED_SCRIPT_VERIFIED
    [ "$MODE" = install ] || exit 0
    hash_is "$S" "$BASE" && absent "$A" && absent "$P" && absent "$D/enabled" || exit 31
    mv "$temp/base" "$P"
    mv "$temp/script" "$A"
    sync
    hash_is "$P" "$BASE" && hash_is "$A" "$SHA" && hash_is "$S" "$BASE" || exit 32
    mv "$temp/start" "$S"
    sync
    installed || exit 33
    echo HOOK_INSTALLED_DISABLED
    exit 0
fi
installed || exit 34
/bin/sh -n "$S"
case "$MODE" in
    status|disable)
        echo HOOK_OK
        /bin/sh "$A" "$MODE" 8<&-
        ;;
    enable|boot-test)
        # 只执行新增的分支。沿用已核实的文件和目录校验，不重跑原来的维护、网关或豆包服务。
        if [ "$MODE" = enable ]; then /bin/sh "$A" enable 8<&-; fi
        [ -f "$D/enabled" ] || exit 35
@CHECKS@
        exec 8<&-
@HOOK@        echo BOOT_HOOK_INVOKED
        ;;
    remove)
        /bin/sh "$A" disable 8<&-
        installed && absent "$D/enabled" || exit 36
        restored=$(mktemp "$M/.restore-muse.XXXXXX")
        trap 'rm -f "$restored"' EXIT
        cp "$P" "$restored"
        chmod 700 "$restored"
        hash_is "$restored" "$BASE" && hash_is "$S" "$NEW" || exit 37
        /bin/sh -n "$restored"
        mv "$restored" "$S"
        sync
        hash_is "$S" "$BASE" || exit 38
        rm -f "$A" "$P"
        echo ORIGINAL_BOOT_RESTORED
        ;;
    *) exit 3 ;;
esac
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compose(action, original=None, script=None):
    if action not in ACTIONS:
        raise ValueError("命令无效")
    if original is None:
        with tarfile.open(BASE, "r") as archive:
            original = archive.extractfile("lx06-maintenance/ssh-start.sh").read()
    layout = PUBLIC if digest(original) == PUBLIC.boot else LEGACY
    pin = PUBLIC.boot if layout is PUBLIC else ORIGINAL
    if digest(original) != pin or not original.endswith(b"\nexit 0\n"):
        raise ValueError("原启动入口不匹配")
    if script is None:
        script = (HERE / "standby.sh").read_bytes()
    if not script.endswith(b"\n") or b"MUSE_STANDBY_FILE" in script:
        raise ValueError("待机脚本格式无效")
    sha = digest(script)
    hook = HOOK.replace("@SCRIPT@", sha)
    checks = original[
        original.index(b"valid_file() {") : original.index(
            f"valid_dir {layout.directory}".encode()
        )
    ].decode()
    proposed = original.removesuffix(b"exit 0\n") + hook.encode() + b"exit 0\n"
    remote = (
        layout.render(REMOTE).replace("@ACTION@", action)
        .replace("@HOOK@", hook)
        .replace("@BASE@", pin)
        .replace("@NEW@", digest(proposed))
        .replace("@CHECKS@", checks)
        .replace("@SCRIPT@", sha)
        .replace("@CONTENT@", script.decode()[:-1])
    ).encode()
    for code in (script, proposed, remote):
        subprocess.run(["/bin/sh", "-n"], input=code, check=True)
    return remote, digest(proposed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    args = parser.parse_args()
    command, expected = compose(args.action)
    print("HOOK_SHA256", expected, flush=True)
    result = subprocess.run(
        [str(CONNECT), "/bin/sh -s"], input=command, timeout=55, check=False
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
