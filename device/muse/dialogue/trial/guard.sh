#!/bin/sh
# 只运行一次内存试用。不更改启动入口、已安装程序或按键待机开关。
set -u
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
D=/data/lx06-muse
M=/data/lx06-maintenance
K=/tmp/lx06-muse-standby
R=/tmp/lx06-full
O=/data/lx06-route
N=/tmp/lx06-route-package
T=/tmp/lx06-muse-trial
A=/tmp/native_followup
FLAG=$N/dialogue.enabled
LIVE=$R/run/client.log
STABLE='LX06_ROUTE_PERSISTENT_V1 @OLD_PAYLOAD@'
TRIAL='LX06_ROUTE_PACKAGE_V1 @NEW_PAYLOAD@'
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
private() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
hash_is() {
    [ ! -L "$1" ] && [ -f "$1" ] &&
        [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
}
package() {
    private "$1" && hash_is "$1/install.sha256" "$2" &&
        (cd "$1" && sha256sum -c install.sha256 >/dev/null) &&
        (cd /data/lx06-full && sha256sum -c "$1/shared.sha256" >/dev/null)
}
base() {
    private "$D" && private "$M" &&
        hash_is "$M/ssh-start.sh" @BOOT@ && hash_is "$D/standby.sh" @KEYS@ &&
        hash_is "$D/lx06-muse" @ORIGINAL@ &&
        hash_is "$D/enabled" @ENABLED@ && package "$O" @OLD_INSTALL@
}
preview() { package "$1" @NEW_INSTALL@; }
owns() { private "$R" && [ "$(cat "$R/package.id" 2>/dev/null)" = "$1" ]; }
ready() {
    owns "$2" && [ -s "$R/run/ready" ] &&
        sh "$1/manager.sh" status 8<&- 2>/dev/null | grep -qx FULL_READY
}
clean() {
    owns "$1" && absent "$R/manager.lock" && absent "$R/run/manager.owner" &&
        absent "$R/run/auth.headers" && absent "$A" && grep -qx RESTORED "$R/stopped"
}
idle() {
    absent /tmp/native_first_busy && absent "$A/route.pending" && absent "$A/duplex.lease" &&
        absent /tmp/mipns/mute && [ "$(cat /tmp/silent.flag)" = 0 ] &&
        ! pidof doubao-voice >/dev/null && ! pidof lx06-muse-dialogue >/dev/null
}
native_audio() {
    amixer -c 0 sget 'Loopback Enable' | grep -q "Item0: 'Enable'" &&
        grep -q '^state: RUNNING$' /proc/asound/card0/pcm3c/sub0/status
}
now() { cut -d. -f1 /proc/uptime; }
note() { echo "$(now) $1"; }
wait_ready() {
    local i=0
    while [ "$i" -lt 50 ]; do
        if [ -f "$R/run/ready" ] && ready "$1" "$2"; then return 0; fi
        sleep 1; i=$((i+1))
    done
    return 1
}
keys_wait() {
    local i=0
    while [ "$i" -lt 16 ]; do
        if sh "$D/standby.sh" status 8<&- | grep -qx WAITING_FOR_KEYS; then return 0; fi
        if [ -e /tmp/mipns/mute ] && sh "$D/standby.sh" status 8<&- | grep -qx MUTED; then return 0; fi
        sleep 1; i=$((i+1))
    done
    return 1
}
pause_keys() {
    local p c i=0 reserved=0
    private "$K" && sh "$D/standby.sh" status 8<&- | grep -qx WAITING_FOR_KEYS || return 1
    p=$(cat "$K/pid") || return 1
    case "$p" in ''|0|1|*[!0-9]*) return 1;; esac
    [ "$(readlink "/proc/$p/fd/9")" = "$K/lock" ] &&
        [ "$(tr '\000' ' ' < "/proc/$p/cmdline")" = "/bin/sh $D/standby.sh run " ] &&
        grep -qx WAIT_PHYSICAL_TRIGGER "$K/current" &&
        ! grep -qx LOCAL_TRIGGER_OK "$K/current" && idle || return 1
    if awk '/^SigIgn:/{exit !(substr($2,length($2)-3,1) ~ /[4567cdefCDEF]/)}' "/proc/$p/status"; then
        # 早期的恢复进程把忽略 TERM 传给了按键管理器。正常取消它的按键等待，
        # 在下一次等待前接管同一个独占锁。管理器发现锁已占用后会自行退出。
        c=$(cat "$K/child") || return 1
        case "$c" in ''|0|1|*[!0-9]*) return 1;; esac
        [ "$(readlink "/proc/$c/exe")" = "$D/lx06-muse" ] &&
            [ "$(readlink "/proc/$c/fd/1")" = "$K/current" ] &&
            [ "$(awk '/^PPid:/{print $2}' "/proc/$c/status")" = "$p" ] &&
            [ "$(tr '\000' ' ' < "/proc/$c/cmdline")" = "$D/lx06-muse wait-once " ] &&
            ! grep -qx LOCAL_TRIGGER_OK "$K/current" && idle || return 1
        exec 7<"$D"
        kill -TERM "$c" || { exec 7<&-; return 1; }
        while [ "$i" -lt 18 ]; do
            if flock -n 7; then reserved=1; break; fi
            sleep 0.1; i=$((i+1))
        done
        if [ "$reserved" != 1 ]; then exec 7<&-; return 1; fi
        note OLD_KEY_WAITER_RETIRED
        i=0
    else
        kill -TERM "$p" || return 1
    fi
    while [ "$i" -lt 20 ]; do
        if absent "$K/pid" && absent "$K/child" && flock -n "$K/lock" /bin/true &&
            ! pidof lx06-muse >/dev/null; then
            if [ "$reserved" = 1 ]; then exec 7<&-; fi
            note KEY_WAITER_PAUSED
            return 0
        fi
        sleep 1; i=$((i+1))
    done
    if [ "$reserved" = 1 ]; then exec 7<&-; fi
    return 1
}
launch_keys() {
    if ! sh "$D/standby.sh" status 8<&- | grep -qx STANDBY_RUNNING; then
        (trap '' HUP; exec /bin/sh "$D/standby.sh" run) 8<&- </dev/null >/dev/null 2>&1 &
    fi
    keys_wait
}
preflight() {
    [ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
        [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
        [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || return 21
    base && preview "$T/package" && absent "$N" && absent "$T/stable" &&
        absent "$T/finished" && absent "$T/package/dialogue.enabled" &&
        absent "$D/dialogue.enabled" && absent "$D/rejected.json" || return 22
    for f in sdk_token pairing.json identity.json; do
        [ ! -L "$D/$f" ] && [ -s "$D/$f" ] &&
          [ "$(ls -ln "$D/$f" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ] || return 23
    done
    ready "$O" "$STABLE" && idle &&
        sh "$D/standby.sh" status 8<&- | grep -qx WAITING_FOR_KEYS || return 24
    awk '/MemAvailable:/{ok=$2>35500} END{exit !ok}' /proc/meminfo || return 25
    (cd "$R/runtime" && sha256sum -c manifest.sha256 >/dev/null) || return 26
    native_audio || return 27
    note PRECHECK_OK
}
short_stats() {
    if owns "$TRIAL" && [ -f "$LIVE" ]; then
        grep -E '^(DIALOGUE_READY|DIALOGUE_LINK_OK|DIALOGUE_NATIVE enabled=[01]|DIALOGUE_BARGE count=[0-9]+ overlap_frames=[0-9]+|DIALOGUE_OVERLAP frames=[0-9]+ interrupts=[0-9]+|DIALOGUE_FALLBACK rapid_interrupts|DEVICE_AUTH_OK UNIQUE_SERVICE_OK|TRANSPORT_AUTH_OK NO_CALL|VM_STATUS=[A-Z]+|(EDGE_HTTP|WAKE_HTTP|RESUME_WAIT_S)=[0-9]+|STOP [a-z_]+|DIALOGUE_END turns=[0-9]+ replies=[0-9]+ frames=[0-9]+ reason=[a-z_]+ end_ack=[01])$' "$LIVE" | tail -22
        awk '/\[LX06-MUSE\] start$/{n++} /\[LX06-MUSE\] stopped$/{s++} /\[LX06-MUSE\] exit=[0-9]+$/{e++} END{print "ROUTED",n+0,"RETURNED",e+0,"REFUSED",s+0}' "$LIVE"
    fi
}
disarm() {
    if absent "$FLAG"; then return 0; fi
    hash_is "$FLAG" @FLAG@ && rm -f "$FLAG"
}
wait_free() {
    local i=0
    while [ "$i" -lt 132 ]; do
        if absent /tmp/native_first_busy && absent "$A/route.pending" && absent "$A/duplex.lease" &&
            ! pidof doubao-voice >/dev/null && ! pidof lx06-muse-dialogue >/dev/null; then return 0; fi
        sleep 1; i=$((i+1))
    done
    return 1
}
env_alloc_failed() {
    # 只识别本次启动以来 fw_env 申请连续内存失败的内核记录。
    dmesg | awk -v since="$1" '/fw_env: page allocation failure: order:4,/ {
        sub(/^\[[[:space:]]*/, "")
        if ($0 ~ /^[0-9]+[.]/ && $0+0 >= since) seen=1
    } END{exit !seen}'
}
compact_once() {
    [ -w /proc/sys/vm/compact_memory ] && echo 1 >/proc/sys/vm/compact_memory
}
start_stable() {
    local since
    since=$(now) || return 1
    clean "$STABLE" || return 1
    if sh "$O/manager.sh" start 8<&- && wait_ready "$O" "$STABLE"; then return 0; fi
    # 在原版已完全停止且确有该内存错误时，仅整理一次内存，再走完整启动校验。
    env_alloc_failed "$since" && base && clean "$STABLE" && absent "$N" &&
        absent "$T/stable" && absent /tmp/native_first_busy &&
        compact_once || return 1
    note STABLE_RETRY_AFTER_COMPACTION
    base && clean "$STABLE" && sh "$O/manager.sh" start 8<&- && wait_ready "$O" "$STABLE"
}
restore() {
    trap - EXIT
    trap '' HUP
    # 捕获信号仅保护当前恢复流程。新管理器和待机进程仍需正常接收 TERM。
    trap ':' INT TERM
    note RECOVERING
    base || return 61
    if private "$N"; then
        preview "$N" && disarm || return 62
    fi
    if owns "$TRIAL"; then
        wait_free || return 63
        short_stats
        if ! clean "$TRIAL"; then
            preview "$N" && sh "$N/manager.sh" stop 8<&- || return 64
        fi
        clean "$TRIAL" && absent "$T/finished" && mv "$R" "$T/finished" || return 65
    fi
    if private "$T/stable"; then
        absent "$R" && mv "$T/stable" "$R" || return 66
    fi
    owns "$STABLE" || return 67
    if private "$N"; then
        absent "$T/package" && mv "$N" "$T/package" || return 68
    fi
    if ! ready "$O" "$STABLE"; then
        start_stable || return 69
    fi
    note STABLE_FULL_READY
    launch_keys || return 70
    base && ready "$O" "$STABLE" || return 71
    note ORIGINAL_READY
}
on_exit() {
    local rc=$? recovery=0
    restore || recovery=$?
    if [ "$recovery" -ne 0 ]; then note "RECOVERY_FAILED_$recovery"; exit "$recovery"; fi
    exit "$rc"
}
trial() {
    local start i=0 baseline=0
    preflight || return $?
    trap on_exit EXIT
    trap 'exit 42' TERM INT
    pause_keys && idle || return 30
    mv "$T/package" "$N" || return 31
    preview "$N" && ready "$O" "$STABLE" && idle || return 32
    note SWITCHING
    sh "$O/manager.sh" stop 8<&- && clean "$STABLE" || return 33
    mv "$R" "$T/stable" || return 34
    sh "$N/manager.sh" start 8<&- && wait_ready "$N" "$TRIAL" || return 35
    note PREVIEW_FULL_READY
    timeout -t 8 "$N/lx06-muse-dialogue" inspect 8<&- </dev/null || return 36
    idle && preview "$N" && native_audio || return 37
    note WAITING_FOR_ARM
    start=$(now)
    while [ "$(( $(now) - start ))" -lt 420 ]; do
        if [ -f "$T/finish" ]; then break; fi
        if [ -f "$T/arm" ] && absent "$FLAG" && [ "$(( $(now) - start ))" -lt 285 ]; then
            if idle && ready "$N" "$TRIAL" && native_audio && idle; then
                baseline=$(grep -c '\[LX06-MUSE\] exit=' "$LIVE" || :)
                i=0
                (set -C; printf 'LX06_MUSE_DIALOGUE_V1\n' > "$FLAG") || return 38
                mv "$T/arm" "$T/active" || return 39
                note ARMED
            fi
        fi
        if [ -f "$T/active" ] && [ "$(grep -c '\[LX06-MUSE\] exit=' "$LIVE" || :)" -gt "$baseline" ]; then
            disarm || return 40
            short_stats
            mv "$T/active" "$T/used"
            note WINDOW_CLOSED
        fi
        if [ -f "$T/active" ] && [ "$i" -ge 150 ] && absent "$A/route.pending"; then
            disarm || return 41
            note WINDOW_TIMED_OUT
            break
        fi
        if [ -f "$T/active" ]; then i=$((i+1)); fi
        [ -s "$R/run/ready" ] || return 43
        sleep 1
    done
    note END_REQUESTED
}
private "$T" && private "$M" || exit 1
cd "$T" || exit 1
exec 8<"$M"
flock -n 8 || exit 2
case "$1" in
    check) preflight || exit $? ;;
    run) trap '' HUP; trial || { rc=$?; note "TRIAL_FAILED_$rc"; exit "$rc"; } ;;
    recover) restore || { rc=$?; note "RECOVERY_FAILED_$rc"; exit "$rc"; } ;;
    *) exit 3 ;;
esac
