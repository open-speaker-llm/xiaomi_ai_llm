# Called synchronously by the same process that owns the pending ASR event.
lx06_muse_turn() {
    local home=/data/lx06-muse bin=/data/lx06-route/lx06-muse-dialogue
    local pid stamp extra now rc=0
    [ "$FOLLOWUP_ENABLED" = 1 ] && [ "$1" -le 3000 ] &&
        [ ! -e /tmp/mipns/mute ] && [ ! -e /tmp/native_first_busy ] &&
        [ ! -e /tmp/native_followup/duplex.lease ] || return 1
    IFS=' ' read -r pid stamp extra < /tmp/native_followup/physical-wake || return 1
    case "$pid:$stamp" in :*|*:|*[!0-9:]*) return 1;; esac
    [ -z "$extra" ] && [ "$pid" = "$(pidof mipns-xiaomi)" ] || return 1
    now=$(awk '{printf "%.0f", $1*1000}' /proc/uptime) || return 1
    [ "$now" -ge "$stamp" ] && [ "$((now-stamp))" -le 20000 ] &&
        [ "$(( (LX06_ROUTE_FINAL_MS-stamp) & 4294967295 ))" -le 20000 ] || return 1
    lx06_full_dir "$home" && lx06_full_file "$home/dialogue.enabled" &&
        grep -qx 'LX06_MUSE_DIALOGUE_V1' "$home/dialogue.enabled" &&
        lx06_full_file "$bin" -rwx------ &&
        [ "$(lx06_full_digest "$bin")" = "${LX06_MUSE_SHA:-}" ] || return 1
    log '[LX06-MUSE] start'
    LX06_MUSE_WAKE="$pid $stamp" LX06_MUSE_EVENT="$$ $LX06_ROUTE_DIALOG $LX06_ROUTE_FINAL_MS" \
        "$bin" dialogue </dev/null 3>&- >>"$LOG_FILE" 2>&1 || rc=$?
    log "[LX06-MUSE] exit=$rc"
    return "$rc"
}
