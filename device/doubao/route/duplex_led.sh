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
# The dispatcher holds the same atomic route.pending until the client exits.
# Use that record rather than guessing the dialog from the last ROM event.
route_dialog() {
    local dir=/tmp/native_followup magic pid dialog final extra word tag dispatcher rest started
    full_private_file "$dir/route.pending" && full_private_file "$dir/route.owner" &&
        { IFS=' ' read -r magic pid dialog final extra && IFS= read -r word; } <"$dir/route.pending" &&
        IFS=' ' read -r tag dispatcher rest <"$dir/route.owner" || return 1
    [ "$tag" = LX06_ROUTE_OWNER_V2 ] && [ "$pid" = "$dispatcher" ] &&
        [ "$magic" = LX06_DOUBAO_V1 ] && [ "$word" = doubao ] &&
        [ -z "$extra" ] && [ "${#dialog}" -lt 80 ] || return 1
    case "$pid" in ''|0*|*[!0-9]*) return 1;; esac
    case "$dialog" in ''|*[!A-Za-z0-9_-]*) return 1;; esac
    started=${wake#* }
    case "$final:$started" in :*|*:|0*|*:0*|*[!0-9:]*) return 1;; esac
    [ "${#final}" -le 10 ] && [ "${#started}" -le 10 ] &&
        [ "$(( (final - started) & 4294967295 ))" -le 20000 ] || return 1
    kill -0 "$pid" 2>/dev/null && printf '%s' "$dialog"
}
live_lease() {
    local pid deadline stamp now remaining
    IFS=' ' read -r pid deadline stamp <"$lease" &&
        [ "$pid" = "$owner" ] && [ "$stamp" = "$wake" ] || return 1
    case "$deadline" in ''|0*|*[!0-9]*) return 1;; esac
    [ "${#deadline}" -le 10 ] && [ "$deadline" -le 4294967295 ] || return 1
    now=$(monotonic_ms)
    case "$now" in ''|*[!0-9]*) return 1;; esac
    remaining=$(( (deadline - now) & 4294967295 ))
    [ "$remaining" -gt 0 ] && [ "$remaining" -le 2010 ]
}
# Same targeted request as full_playback_led_wait_idle. Never interrupt AIVS.
# The LED API accepts only an effect number. Recheck immediately before use.
release_thinking() {
    local expected latest again result=skipped log_file=/tmp/mico_aivs_lab/event.log
    expected=$(route_dialog) || { log 'DOUBAO_LED think_release=no_route'; return; }
    if [ -f "$log_file" ] && [ ! -L "$log_file" ] &&
        again=$(full_playback_led_effects) && [ "$again" = 2 ] &&
        [ "$(route_dialog)" = "$expected" ] &&
        latest=$(tail -n 1 "$log_file" 2>/dev/null | jsonfilter -e '@.header.id' 2>/dev/null) &&
        [ "$latest" = "$expected" ] && [ ! -e "$RUN/playback-led.active" ] &&
        [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] && live_lease && owns_session; then
        result=failed
        ubus -t 1 call led shut '{"L":2}' >/dev/null 2>&1 && result=sent
    fi
    # A successful request is not proof of release. Still require two idle polls.
    log "DOUBAO_LED think_release=$result"
}
claimed=0
pixel=0
mode=
refresh=0
deferred=0
quiet=0
last_effect=
reported=0
# Only the very first poll may request release, never a later ROM effect.
first_poll=1
led_begin=$(monotonic_ms)
led_free=
while owns_session; do
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
    effects=$(full_playback_led_effects) || { log "DOUBAO_LED query_failed"; exit 0; }
    if [ "$first_poll" = 1 ]; then
        first_poll=0
        if [ "$effects" = 2 ]; then release_thinking; fi
    fi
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
