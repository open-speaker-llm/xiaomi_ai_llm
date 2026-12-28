# 等待云端时只接管空闲的灯环，不申请音频授权。
umask 077
. /tmp/lx06-full/runtime/common.sh || exit 1
log() { printf '%s\n' "$*" >&2; }
monotonic_ms() { awk '{printf "%.0f", $1*1000}' /proc/uptime; }
owner=$1
wake=$LX06_MUSE_WAKE
event=$LX06_MUSE_EVENT
marker=$RUN/playback-led.active
case "$owner" in ''|*[!0-9]*) exit 1;; esac
waiting() {
    [ -n "$wake" ] && [ -n "$event" ] && kill -0 "$owner" 2>/dev/null &&
        [ -f "$RUN/ready" ] && [ ! -e /tmp/mipns/mute ] &&
        [ ! -e /tmp/native_followup/duplex.lease ] &&
        IFS= read -r pending < /tmp/native_followup/route.pending &&
        [ "$pending" = "LX06_MUSE_V1 $event" ] && full_followup_same_wake "$wake"
}
ours() {
    [ -f "$marker" ] && IFS= read -r tag < "$marker" && [ "$tag" = "muse-wait $$" ]
}
finish() {
    if ours; then full_followup_led_finish "$wake" muse-wait; fi
}
trap finish EXIT
trap 'exit 0' HUP INT TERM
pixel=0
quiet=0
claimed=0
while waiting; do
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || exit 0
    effects=$(full_playback_led_effects) || exit 0
    case "$effects" in
        '') if [ "$quiet" = 0 ]; then quiet=1; sleep 0.08; continue; fi ;;
        1|2|11) [ "$claimed" = 0 ] || exit 0
                quiet=0; sleep 0.08; continue ;;
        *) exit 0 ;;
    esac
    waiting || exit 0
    if [ "$claimed" = 0 ]; then
        (set -C; printf 'muse-wait %s\n' "$$" > "$marker") 2>/dev/null || exit 0
        claimed=1
        full_playback_led_rgb 0 || exit 1
    fi
    ours || exit 0
    full_playback_led_pixel "$(((pixel+15)%18))" 0 &&
        full_playback_led_pixel "$(((pixel+16)%18))" 0x000920 &&
        full_playback_led_pixel "$(((pixel+17)%18))" 0x001a58 &&
        full_playback_led_pixel "$pixel" 0x003cc8 || exit 1
    pixel=$(((pixel+1)%18))
    sleep 0.085
done
