"""安装经过本人构建或校验的 LX06 客户端。已有客户端或绑定不完整时停止。"""

import hashlib
import shlex
import subprocess
import sys
from pathlib import Path

CONNECT = (
    Path(__file__).resolve().parents[2]
    / "backups/lx06-recovery-20261110-final/connect.command"
)
CMD = r"""
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
umask 077
ulimit -c 0
[ "$(micocfg_model)" = LX06 ] && [ "$(fw_env -g board_id)" = 3 ] &&
[ "$(fw_env -g boot_part)" = boot0 ] && [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || exit 20
sh /data/lx06-route/manager.sh status | grep -qx FULL_READY || exit 21
d=/data/lx06-muse
[ ! -L "$d" ] && [ -d "$d" ] && ls -ldn "$d" | awk '$1=="drwx------" && $3==0 && $4==0{ok=1}END{exit !ok}' || exit 22
cd "$d"
for f in sdk_token pairing.json identity.json; do
    [ ! -L "$f" ] && [ -s "$f" ] && ls -ln "$f" | awk '$1=="-rw-------" && $3==0 && $4==0{ok=1}END{exit !ok}' || exit 23
done
[ ! -e lx06-muse ] && [ ! -L lx06-muse ] || exit 24
[ "$(df -k /data|awk 'END{print $4}')" -gt 4608 ] || exit 25
[ "$(awk '/^MemAvailable/{print $2}' /proc/meminfo)" -gt 26000 ] || exit 26
[ ! -e /tmp/native_first_busy ] && [ ! -e /tmp/native_followup/duplex.lease ] || exit 27
f=$(mktemp "$d/.program-XXXXXX")
trap 'rm -f "$f"' EXIT
trap 'exit 2' HUP TERM INT
cat > "$f"
[ "$(sha256sum "$f"|cut -d' ' -f1)" = "@SHA@" ] || exit 28
chmod 700 "$f"
timeout -t 5 "$f" inspect </dev/null
ln "$f" lx06-muse
sync
echo INSTALLED_NO_AUTOSTART
"""


def main():
    if len(sys.argv) != 2:
        raise SystemExit("用法  python3 install.py 本机构建的可执行文件路径")
    binary = Path(sys.argv[1]).read_bytes()
    if (
        not 500000 < len(binary) < 2100000
        or binary[:6] != b"\x7fELF\x02\x01"
        or binary[18:20] != b"\xb7\x00"
    ):
        raise SystemExit("设备端文件架构或大小不符")
    cmd = CMD.replace("@SHA@", hashlib.sha256(binary).hexdigest())
    result = subprocess.run(
        [str(CONNECT), shlex.join(["/bin/sh", "-c", cmd])],
        input=binary,
        timeout=55,
        check=False,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
