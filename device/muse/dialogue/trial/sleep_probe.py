"""一次性检查已配对的 LX06。只在实例明确休眠时执行一次 check-link。"""

import argparse
import shlex
import subprocess
from pathlib import Path

import manage

# 对应原版 duplex10 音频接口的本机验证构建。仅上传本次已验证的二进制。
DIGEST = "fe7d8dfcfb1206f7dc4a42d595b4c6b4eed1270d1ef33a1f2e0fecf7de390ade"

PROBE = r"""
private "$M" && base && ready "$O" "$STABLE" && idle && absent "$N" &&
  absent "$T" && absent "$D/.refresh-in-progress" &&
  sh "$D/standby.sh" status | grep -qx WAITING_FOR_KEYS || exit 21
exec 8<"$M"
flock -n 8 || exit 22
awk '/MemAvailable:/{ok=$2>35000}END{exit !ok}' /proc/meminfo || exit 23
d=$(mktemp -d /tmp/lx06-link-check.XXXXXX) || exit 24
private "$d" || exit 25
paused=0
cleanup_probe() {
    local rc=$?
    trap - EXIT
    trap ':' TERM INT
    if [ "$paused" = 1 ]; then
        launch_keys || rc=71
    fi
    rm -f "$d/client" && rmdir "$d" || rc=72
    base && ready "$O" "$STABLE" && keys_wait && absent "$A/duplex.lease" || rc=73
    if [ "$rc" -lt 71 ]; then echo STANDBY_CONFIRMED; fi
    exit "$rc"
}
trap cleanup_probe EXIT
trap 'exit 40' TERM INT
trap '' HUP
cat >"$d/client" && hash_is "$d/client" @PROBE@ && chmod 700 "$d/client" || exit 26
show_result() {
    printf '%s\n' "$1" | grep -E '^(VM_STATUS=[A-Z]+|DEVICE_AUTH_OK UNIQUE_SERVICE_OK|TRANSPORT_AUTH_OK NO_CALL|(EDGE_HTTP|WAKE_HTTP|RESUME_WAIT_S)=[0-9]+|STOP [a-z_]+)$' || :
}
rc=0
status=$(timeout -t 24 "$d/client" check 8<&- </dev/null 2>&1) || rc=$?
show_result "$status"
[ "$rc" = 0 ] || exit 27
if ! printf '%s\n' "$status" | grep -qx VM_STATUS=SUSPENDED; then
    echo WAKE_NOT_REQUESTED
    exit 0
fi
idle && base && ready "$O" "$STABLE" || exit 28
paused=1
pause_keys && idle || exit 29
result=$(timeout -t 40 "$d/client" check-link 8<&- </dev/null 2>&1) || rc=$?
show_result "$result"
[ "$rc" = 0 ] || exit 30
"""


def script():
    prefix = (manage.HERE / "guard.sh").read_text().split("preflight() {")[0]
    cmd = manage.HEADER.split("absent() {")[0] + prefix + PROBE
    values = dict(
        BOOT=manage.BOOT, KEYS=manage.KEYS, ORIGINAL=manage.ORIGINAL,
        OLD_INSTALL=manage.OLD_INSTALL, OLD_PAYLOAD=manage.OLD_PAYLOAD,
        NEW_INSTALL="unused", NEW_PAYLOAD="unused", PROBE=DIGEST,
        ENABLED=manage.sha(b"LX06_MUSE_KEYS_V1\n"),
    )
    for key, value in values.items():
        cmd = cmd.replace("@" + key + "@", value)
    if "@" in cmd:
        raise ValueError("存在未填充的校验值")
    subprocess.run(["/bin/sh", "-n"], input=cmd.encode(), check=True)
    return cmd


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("client", type=Path)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    payload = args.client.read_bytes()
    if manage.sha(payload) != DIGEST:
        raise ValueError("客户端校验未通过")
    command = script()
    if args.run:
        ret = subprocess.run(
            [str(manage.CONNECT), shlex.join(["/bin/sh", "-c", command])],
            input=payload, timeout=138,
        )
        raise SystemExit(ret.returncode)
    print("OFFLINE_PROBE_CHECK_OK")
