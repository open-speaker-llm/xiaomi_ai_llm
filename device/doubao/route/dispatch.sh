# Sourced into the verified LX06 event loop at build time. The pending
# record remains occupied until the whole chat ends. No model history is shared.
lx06_doubao_turn() {
    local bin=/data/lx06-route/doubao-voice key=/data/lx06-doubao/voice.key
    local wake_pid wake_ms extra now rc=0
    [ "$FOLLOWUP_ENABLED" = 1 ] && [ "$1" -le 3000 ] &&
        [ ! -e /tmp/mipns/mute ] && [ ! -e /tmp/native_first_busy ] || return 1
    IFS=' ' read -r wake_pid wake_ms extra < /tmp/native_followup/physical-wake || return 1
    case "$wake_pid:$wake_ms" in :*|*:|*[!0-9:]*) return 1;; esac
    [ -z "$extra" ] && [ "$wake_pid" = "$(pidof mipns-xiaomi)" ] || return 1
    now=$(awk '{printf "%.0f", $1 * 1000}' /proc/uptime) || return 1
    [ "$now" -ge "$wake_ms" ] && [ "$((now - wake_ms))" -le 20000 ] || return 1
    [ "$(( (LX06_ROUTE_FINAL_MS - wake_ms) & 4294967295 ))" -le 20000 ] || return 1
    lx06_full_dir /data/lx06-doubao && lx06_full_file "$key" && [ -s "$key" ] &&
        lx06_full_file "$bin" -rwx------ &&
        [ "$(lx06_full_digest "$bin")" = "${LX06_DOUBAO_SHA:-}" ] || return 1
    log '[LX06-DOUBAO] start'
    LX06_DOUBAO_WAKE="$wake_pid $wake_ms" "$bin" lx06-duplex "$key" </dev/null 3>&- >>"$LOG_FILE" 2>&1 || rc=$?
    log "[LX06-DOUBAO] exit=$rc"
    return "$rc"
}
