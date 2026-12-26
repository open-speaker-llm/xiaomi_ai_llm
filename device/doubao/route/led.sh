# One short-lived worker per turn. Audio never waits for a LED frame.
umask 077
. /tmp/lx06-full/runtime/common.sh || exit 1
NATIVE_ASR_CTL="$R/native_asr_ctl"
log() { printf '%s\n' "$*"; }
monotonic_ms() { awk '{printf "%.0f", $1*1000}' /proc/uptime; }
wake=${LX06_DOUBAO_WAKE:-}
[ -n "$wake" ] && full_followup_same_wake "$wake" || exit 0
[ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
case "$1" in ''|*[!0-9]*) exit 1;; esac
# A delayed response to the original wake can leave the firmware's thinking
# or ready effect on the ring when the software listener starts. The shared
# helper yields immediately in that case. Retry only for this live lease.
waiting=0
sequence=
while kill -0 "$1" 2>/dev/null && full_followup_same_wake "$wake" &&
      [ ! -e /tmp/mipns/mute ] && [ -f "$RUN/ready" ]; do
    full_followup_led "$1" "$wake"
    kill -0 "$1" 2>/dev/null || break
    state=$("$NATIVE_ASR_CTL" status 2>/dev/null) || break
    case "$state" in
        *" phase="[234]" sequence="*" final=0 finished=0") ;;
        *) break ;;
    esac
    current=${state#* sequence=}; current=${current%% *}
    [ -n "$sequence" ] || sequence=$current
    [ "$sequence" = "$current" ] || break
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || break
    effects=$(full_playback_led_effects) || break
    # Do not cancel queued effects or draw over another native interaction.
    for effect in $effects; do
        case "$effect" in 2|11) ;; *) break 2;; esac
    done
    if [ "$waiting" = 0 ]; then
        log "DOUBAO_LED deferred sequence=$sequence"
        waiting=1
    fi
    sleep 0.08
done

# The Rust player sends its PID only after starting a real answer. A
# cancelled question closes stdin instead. Never take over a native effect.
IFS= read -r player || exit 0
case "$player" in ''|*[!0-9]*) exit 1;; esac
owns_playback() {
    kill -0 "$player" 2>/dev/null && full_followup_same_wake "$wake" &&
        [ ! -e /tmp/mipns/mute ] && [ -f "$RUN/ready" ]
}
pixel=0
claimed=0
while owns_playback; do
    if [ "$((pixel % 3))" = 0 ]; then
        [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
        effects=$(full_playback_led_effects) || exit 0
        case "$effects" in
            '') ;;
            2|11) [ "$claimed" = 0 ] || exit 0; sleep 0.05; continue ;;
            *) exit 0 ;;
        esac
        owns_playback || exit 0
    fi
    if [ "$claimed" = 0 ]; then
        (set -C; : > "$RUN/playback-led.active") 2>/dev/null || exit 0
        trap 'full_followup_led_finish "$wake" playback' EXIT
        trap 'exit 0' HUP INT TERM
        claimed=1
        full_playback_led_rgb 0 || exit 1
        log 'DOUBAO_LED playing'
    fi
    full_playback_led_pixel "$(((pixel+15)%18))" 0 &&
        full_playback_led_pixel "$(((pixel+16)%18))" 0x002000 &&
        full_playback_led_pixel "$(((pixel+17)%18))" 0x005800 &&
        full_playback_led_pixel "$pixel" 0x00bc00 || exit 1
    sleep 0.085
    pixel=$(((pixel+1)%18))
done
