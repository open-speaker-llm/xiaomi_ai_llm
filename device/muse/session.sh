#!/bin/sh
# 在音箱本机延迟启动，管理连接可直接断开。仅在一次明确的按键请求后调用语音。
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
case "${1:-}" in
    check) mode=check ;;
    cue-test) mode=cue-test ;;
    check-link) mode=check-link ;;
    wait-once) mode=wait-once ;;
    *) exit 3 ;;
esac
[ "$(micocfg_model)" = LX06 ] && [ "$(fw_env -g board_id)" = 3 ] &&
[ "$(fw_env -g boot_part)" = boot0 ] && [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || exit 20
sh /data/lx06-route/manager.sh status | grep -qx FULL_READY || exit 21
[ ! -e /tmp/native_first_busy ] && [ ! -e /tmp/native_followup/duplex.lease ] || exit 22
[ "$(awk '/^MemAvailable/{print $2}' /proc/meminfo)" -gt 26000 ] || exit 23
cd /data/lx06-muse
[ "$(sha256sum lx06-muse | cut -d' ' -f1)" = "ab6e6298aaee70f2169677c01c3106f6cf9db8fd24afbfbb1b4de046fdb6fc53" ] || exit 24
[ -s pairing.json ] && [ -s identity.json ] || exit 25
dir=$(mktemp -d /tmp/muse-result.XXXXXX)
(
    trap '' HUP
    sleep 6
    date
    echo "RUN $mode"
    rc=0
    ./lx06-muse "$mode" || rc=$?
    echo "DONE $rc"
    date
) </dev/null >"$dir/status" 2>&1 &
echo "DETACHED $dir"
date
