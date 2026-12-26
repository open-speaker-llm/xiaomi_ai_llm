# One worker per session. The input stays live while the ring is rotating.
umask 077
. /tmp/lx06-full/runtime/common.sh || exit 1
# stdout is a one-byte acknowledgement pipe. Diagnostics go to the client log.
log() { printf '%s\n' "$*" >&2; }
monotonic_ms() { awk '{printf "%.0f", $1*1000}' /proc/uptime; }
wake=${LX06_DOUBAO_WAKE:-}
lease=/tmp/native_followup/duplex.lease
owner=$1
case "$owner" in ''|*[!0-9]*) exit 1;; esac
owns_session() {
    [ -n "$wake" ] && [ -f "$lease" ] &&
        IFS=' ' read -r pid rest < "$lease" && [ "$pid" = "$owner" ] &&
        kill -0 "$owner" 2>/dev/null && full_followup_same_wake "$wake" &&
        [ ! -e /tmp/mipns/mute ] && [ -f "$RUN/ready" ]
}
claimed=0
pixel=0
mode=
refresh=0
deferred=0
quiet=0
while owns_session; do
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
    effects=$(full_playback_led_effects) || exit 0
    case "$effects" in
        '')
            # The ROM can still draw its last frame after its queue is empty.
            if [ "$quiet" = 0 ]; then quiet=1; sleep 0.08; continue; fi
            deferred=0 ;;
        1|2|11)
            mode=; quiet=0
            deferred=$((deferred+1))
            [ "$deferred" != 1 ] || log 'DOUBAO_LED waiting_for_native'
            [ "$claimed" = 0 ] || [ "$deferred" -lt 6 ] || exit 0
            sleep 0.08
            continue ;;
        *) exit 0 ;;
    esac
    owns_session || exit 0
    if [ "$claimed" = 0 ]; then
        (set -C; : > "$RUN/playback-led.active") 2>/dev/null || exit 0
        trap 'full_followup_led_finish "$wake" duplex' EXIT
        trap 'exit 0' HUP INT TERM
        claimed=1
    fi
    next=listening
    [ ! -e /tmp/native_followup/duplex.play ] || next=playing
    if [ "$mode" != "$next" ]; then
        mode=$next
        refresh=0
        if [ "$mode" = playing ]; then
            full_playback_led_rgb 0 || exit 1
        else
            full_playback_led_rgb 0x00c800 || exit 1
        fi
        log "DOUBAO_LED $mode"
        if [ "$claimed" = 1 ]; then
            owns_session || exit 0
            printf 'R' || exit 1
            claimed=2
        fi
    elif [ "$mode" = listening ]; then
        # Repeat the first frame, then repair a late native clear without
        # changing the visible colour or playing another cue.
        if [ "$refresh" = 0 ]; then
            full_playback_led_rgb 0x00c800 || exit 1
        fi
        refresh=$(((refresh+1)%5))
    fi
    if [ "$mode" = playing ]; then
        full_playback_led_pixel "$(((pixel+15)%18))" 0 &&
            full_playback_led_pixel "$(((pixel+16)%18))" 0x002000 &&
            full_playback_led_pixel "$(((pixel+17)%18))" 0x005800 &&
            full_playback_led_pixel "$pixel" 0x00bc00 || exit 1
        pixel=$(((pixel+1)%18))
    fi
    sleep 0.085
done
