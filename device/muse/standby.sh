#!/bin/sh
# LX06 板号 3，固定在现场通过的版本。待机只启动按键等待，不作云端探测。
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
D=/data/lx06-muse
R=/tmp/lx06-muse-standby
B=$D/lx06-muse
G=/data/lx06-route/manager.sh
READY=/tmp/lx06-full/run/ready
MUTE=/tmp/mipns/mute
CLIENT=ab6e6298aaee70f2169677c01c3106f6cf9db8fd24afbfbb1b4de046fdb6fc53
MANAGER=aa62e8fe70fb2757b9ce232ea739ed2435f37ae0606bc3122d6f461acd954196
ACTIVE=LX06_MUSE_KEYS_V1
safe_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        ls -ldn "$1" | awk '$1=="drwx------" && $3==0 && $4==0 {ok=1} END{exit !ok}'
}
private_file() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        ls -ldn "$1" | awk -v mode="$2" '$1==mode && $2==1 && $3==0 && $4==0 {ok=1} END{exit !ok}'
}
hash_is() {
    private_file "$1" "-rwx------" && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
}
enabled() {
    private_file "$D/enabled" "-rw-------" && grep -qx "$ACTIVE" "$D/enabled"
}
running() {
    pid=$(cat "$R/pid" 2>/dev/null) || return 1
    case "$pid" in ''|*[!0-9]*|0|1) return 1;; esac
    [ "$(readlink "/proc/$pid/fd/9")" = "$R/lock" ] &&
        [ "$(tr '\000' ' ' < "/proc/$pid/cmdline")" = "/bin/sh $D/standby.sh run " ]
}
child_running() {
    child=$(cat "$R/child" 2>/dev/null) || return 1
    case "$child" in ''|*[!0-9]*|0|1) return 1;; esac
    [ "$(readlink "/proc/$child/exe")" = "$B" ] &&
        [ "$(readlink "/proc/$child/fd/1")" = "$R/current" ] &&
        [ "$(awk '/^PPid:/{print $2}' "/proc/$child/status")" = "$pid" ]
}
state() {
    printf '%s\n' "$1" > "$R/state.new" && mv "$R/state.new" "$R/state"
}
configured() {
    [ "$(micocfg_model)" = LX06 ] && [ "$(fw_env -g board_id)" = 3 ] &&
        [ "$(fw_env -g boot_part)" = boot0 ] &&
        [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
        safe_dir /data/lx06-route && hash_is "$G" "$MANAGER" && hash_is "$B" "$CLIENT" &&
        private_file "$D/sdk_token" "-rw-------" &&
        private_file "$D/pairing.json" "-rw-------" &&
        private_file "$D/identity.json" "-rw-------" && [ ! -e "$D/rejected.json" ]
}
available() {
    [ -s "$READY" ] && [ ! -e "$MUTE" ] && [ ! -e /tmp/native_first_busy ] &&
        [ ! -e /tmp/native_followup/duplex.lease ] &&
        awk '/^MemAvailable:/{ok=($2>26000)} END{exit !ok}' /proc/meminfo
}
shutdown() {
    trap - EXIT INT TERM
    pid=$$
    if child_running; then kill -TERM "$child" 2>/dev/null || :; wait "$child" 2>/dev/null || :; fi
    rm -f "$R/child" "$R/pid"
    if [ "${blocked:-0}" = 0 ]; then state STOPPED; fi
}
serve() {
    enabled || return 0
    exec 9>"$R/lock"
    flock -n 9 || return 0
    trap '' HUP
    trap shutdown EXIT
    trap 'exit 0' INT TERM
    echo "$$" > "$R/pid"
    state STARTING
    attempts=0
    until configured; do
        attempts=$((attempts+1))
        if [ "$attempts" -ge 3 ] || ! enabled; then return 1; fi
        sleep 3
    done
    while enabled; do
        if ! available; then
            if [ -e "$MUTE" ]; then state MUTED; else state WAITING_FOR_AUDIO; fi
            sleep 3
            continue
        fi
        if ! sh "$G" status 2>/dev/null | grep -qx FULL_READY; then
            state WAITING_FOR_AUDIO
            sleep 5
            continue
        fi
        enabled && hash_is "$B" "$CLIENT" || return 1
        state ARMING
        "$B" wait-once 9>&- </dev/null > "$R/current" 2>&1 &
        job=$!
        echo "$job" > "$R/child"
        rc=0
        wait "$job" || rc=$?
        rm -f "$R/child"
        if ! enabled; then break; fi
        if grep -qx "STOP trigger_timeout" "$R/current"; then continue; fi
        if grep -qx "LOCAL_TRIGGER_OK" "$R/current"; then
            { date; cat "$R/current"; echo "DONE $rc"; } > "$R/last.new"
            mv "$R/last.new" "$R/last"
        fi
        case "$rc" in
            0) state REARMING; sleep 1;;
            2)
                if grep -Eq '^STOP (quota_or_rate_limit|wake_limited|reauthorize|revoked|wrong_device|wrong_keymap|owner_changed|refresh_locked|maker_changed|bad_state|wrong_audio_adapter|voice_not_admitted|account_error|already_armed)$' "$R/current"; then
                    blocked=1
                    state BLOCKED
                    return 1
                fi
                state PAUSED; sleep 3;;
            *) blocked=1; state BLOCKED; return 1;;
        esac
    done
}
status() {
    if enabled; then echo AUTO_ENABLED; else echo AUTO_DISABLED; fi
    if running; then
        echo STANDBY_RUNNING
        if child_running && [ ! -e "$MUTE" ] && grep -qx WAIT_PHYSICAL_TRIGGER "$R/current"; then
            if grep -qx LOCAL_TRIGGER_OK "$R/current"; then echo TRIGGERED; else echo WAITING_FOR_KEYS; fi
        else
            grep -E '^(MUTED|STARTING|ARMING|WAITING_FOR_AUDIO|REARMING|PAUSED)$' "$R/state" || :
        fi
    else
        echo STANDBY_STOPPED
        if [ -f "$R/state" ] && grep -qx BLOCKED "$R/state"; then echo BLOCKED; fi
    fi
    if [ -f "$R/last" ]; then
        grep -E '^(INPUT_FRAMES=|STOP [a-z_]+$|DONE [0-9]+$|PLAYBACK_DONE$)' "$R/last" | sed 's/^/LAST /' || :
    fi
}
safe_dir "$D" || exit 20
cd "$D"
if [ ! -e "$R" ]; then mkdir -m 700 "$R" || [ -d "$R" ]; fi
safe_dir "$R" || exit 21
case "${1:-}" in
    run) serve ;;
    check) configured && available && sh "$G" status | grep -qx FULL_READY && "$B" inspect || exit 22 ;;
    enable)
        configured || exit 23
        if ! enabled; then
            [ ! -e "$D/enabled" ] && [ ! -L "$D/enabled" ] || exit 24
            (set -C; printf '%s\n' "$ACTIVE" > "$D/enabled")
            sync
        fi
        echo AUTO_ENABLED
        ;;
    disable)
        if enabled; then rm -f "$D/enabled"; sync; fi
        [ ! -e "$D/enabled" ] && [ ! -L "$D/enabled" ] || exit 25
        if running; then
            kill -TERM "$pid" 2>/dev/null || :
            i=0
            while running && [ "$i" -lt 22 ]; do sleep 1; i=$((i+1)); done
        fi
        if running; then exit 26; fi
        flock -n "$R/lock" /bin/true || exit 27
        echo DISABLED
        ;;
    status) status ;;
    *) exit 2 ;;
esac
