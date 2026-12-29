# One worker per session. The input stays live while the ring is rotating.
umask 077
. /tmp/lx06-full/runtime/common.sh || exit 1
# The client never waits for this worker. Only emit fixed diagnostics.
log() { printf '%s\n' "$*" >&2; }
monotonic_ms() { awk '{printf "%.0f", $1*1000}' /proc/uptime 2>/dev/null || :; }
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
last_effect=
reported=0
# Sample at most three times. No extra timer process per frame.
led_begin=$(monotonic_ms)
led_free=
while owns_session; do
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
    effects=$(full_playback_led_effects) || { log "DOUBAO_LED query_failed"; exit 0; }
    case "$effects" in
        '')
            # The ROM can still draw its last frame after its queue is empty.
            if [ "$quiet" = 0 ]; then quiet=1; sleep 0.08; continue; fi
            if [ "$deferred" -gt 0 ]; then
                log "DOUBAO_LED released polls=$deferred"
                last_effect=
            fi
            deferred=0 ;;
        1|2|11)
            mode=; quiet=0
            deferred=$((deferred+1))
            [ "$deferred" != 1 ] || log 'DOUBAO_LED waiting_for_native'
            # Only record the three known effect IDs. Never log raw ubus output.
            if [ "$effects" != "$last_effect" ] && [ "$reported" -lt 6 ]; then
                log "DOUBAO_LED native_effect=$effects poll=$deferred"
                reported=$((reported+1))
                last_effect=$effects
            fi
            sleep 0.08
            continue ;;
        *) log "DOUBAO_LED other_effect"; exit 0 ;;
    esac
    owns_session || exit 0
    if [ "$claimed" = 0 ]; then
        led_free=$(monotonic_ms)
        (set -C; : > "$RUN/playback-led.active") 2>/dev/null || { log "DOUBAO_LED claim_failed"; exit 0; }
        trap 'full_followup_led_finish "$wake" duplex' EXIT
        trap 'exit 0' HUP INT TERM
        claimed=1
    fi
    # Re-read the current state after every handoff. An answer may have begun
    # or even finished while the native effect owned the ring.
    owns_session || exit 0
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
    next=listening
    [ ! -e /tmp/native_followup/duplex.play ] || next=playing
    if [ "$mode" != "$next" ]; then
        mode=$next
        refresh=0
        if [ "$mode" = playing ]; then
            full_playback_led_rgb 0 || exit 1
        else
            [ ! -e /tmp/native_followup/duplex.play ] || { mode=; continue; }
            full_playback_led_rgb 0x00c800 || { log "DOUBAO_LED green_failed"; exit 1; }
        fi
        log "DOUBAO_LED $mode"
    elif [ "$mode" = listening ]; then
        # Repeat the first frame, then repair a late native clear without
        # changing the visible colour or playing another cue.
        if [ "$refresh" = 0 ] && [ ! -e /tmp/native_followup/duplex.play ]; then
            full_playback_led_rgb 0x00c800 || { log "DOUBAO_LED green_failed"; exit 1; }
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
    if [ -n "$led_free" ]; then
        led_frame=$(monotonic_ms)
        if [ -n "$led_begin" ] && [ -n "$led_frame" ]; then
            log "DOUBAO_LED first=$mode handoff_ms=$((led_free-led_begin)) render_ms=$((led_frame-led_free))"
        fi
        led_free=
    fi
    sleep 0.085
done
