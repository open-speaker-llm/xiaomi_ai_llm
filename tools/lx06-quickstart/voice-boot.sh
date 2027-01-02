#!/bin/sh
# 快装语音启动。打包时核对并更新下面三项摘要。原维护脚本紧随本文。
# 所有等待都放在子进程内。只保留每类最近一次失败，禁止转存程序输出。
lx06_boot_note() (
    umask 077
    PATH=/bin:/usr/bin:/sbin:/usr/sbin
    q=/data/lx06-quick
    [ -d "$q" ] && [ ! -L "$q" ] && [ -f "$q/active" ] &&
        [ ! -L "$q/active" ] && [ ! -e "$q/change" ] && [ ! -L "$q/change" ] || exit 0
    case "$1" in
        MAINTENANCE_EXIT) log="$q/boot-maintenance.log" ;;
        INVALID_SELECTION|BOOT_MISSING|BOOT_MISMATCH|VOICE_EXIT|NOT_READY|MUTED) log="$q/boot-voice.log" ;;
        *) exit 0 ;;
    esac
    [ ! -L "$log" ] && { [ ! -e "$log" ] || [ -f "$log" ]; } || exit 0
    now=$(date +%s) || now=0
    t=$(mktemp "$q/.note.XXXXXX") || exit 0
    if printf 'LX06_BOOT_V1 %s %s\n' "$now" "$1" >"$t" &&
        chmod 600 "$t" && mv -f "$t" "$log"; then exit 0; fi
    rm -f "$t"
) 2>/dev/null

(
    trap '' HUP
    PATH=/bin:/usr/bin:/sbin:/usr/sbin
    q=/data/lx06-quick
    entry=/data/lx06-voice/boot.sh
    run=/tmp/lx06-full/run
    [ ! -L "$q" ] && [ -f "$q/active" ] && [ ! -L "$q/active" ] &&
        [ ! -e "$q/change" ] && [ ! -L "$q/change" ] || exit 0
    models=$(cat "$q/active")
    case "$models" in
        1|5|15) expected=590d62798e8cd1702e8e2e52e5fcb13bfa476bb585073ab36fc40cbb18d02fec ;;
        6|16|56|156) expected=cf43163cda552d30fb3e3d1538cc61808255a2d8d280f0fe9f4644699c020cf2 ;;
        *) lx06_boot_note INVALID_SELECTION; exit 1 ;;
    esac
    [ -f "$entry" ] && [ ! -L "$entry" ] && [ ! -L /data/lx06-voice ] ||
        { lx06_boot_note BOOT_MISSING; exit 1; }
    [ "$(sha256sum "$entry" | cut -d' ' -f1)" = 2c5255f3b114c98ef23849d68d81f66965e76ce0cdc7328f668ce8a975d9d354 ] ||
        { lx06_boot_note BOOT_MISMATCH; exit 1; }
    /bin/sh "$entry" || { lx06_boot_note VOICE_EXIT; exit 1; }
    # boot.sh 返回成功后守护程序可能还在初始化。这里只观察，不停止服务。
    attempts=90
    while :; do
        [ ! -e "$q/change" ] && [ -f "$q/active" ] &&
            [ "$(cat "$q/active")" = "$models" ] || exit 0
        if [ -f "$run/ready" ] && [ "$(cat "$run/ready")" = "$expected" ] &&
            [ -s "$run/client.pid" ]; then
            case "$models" in
                *6*) grep -qx LX06_MUSE_DIALOGUE_V1 /tmp/lx06-route-package/dialogue.enabled && exit 0 ;;
                *) exit 0 ;;
            esac
        fi
        [ "$attempts" -gt 0 ] || break
        attempts=$((attempts - 1))
        sleep 2
    done
    if [ -e /tmp/mipns/mute ]; then lx06_boot_note MUTED; else lx06_boot_note NOT_READY; fi
) </dev/null >/dev/null 2>&1 &
# 保留已有维护脚本的返回值。不捕获其标准输出和错误流。
trap 'lx06_boot_rc=$?; trap - EXIT; if [ "$lx06_boot_rc" -ne 0 ]; then lx06_boot_note MAINTENANCE_EXIT || :; fi; exit "$lx06_boot_rc"' EXIT
