#!/bin/sh
# Package-authorized LX06 integration. Native ABI approval belongs to the manager;
# a static manifest alone never grants these capabilities.
LX06_FULL_VERIFIED=0
LX06_FULL_ROOT=/tmp/lx06-full
LX06_FULL_RUNTIME=/tmp/lx06-full/runtime
LX06_FULL_RUN=/tmp/lx06-full/run

lx06_full_dir() {
    [ ! -L "$1" ] && [ -d "$1" ] &&
        [ "$(ls -ldn "$1" | awk '{print $1 " " $3 " " $4}')" = 'drwx------ 0 0' ]
}
lx06_full_file() {
    [ ! -L "$1" ] && [ -f "$1" ] &&
        [ "$(ls -ln "$1" | awk '{print $1 " " $2 " " $3 " " $4}')" = "${2:--rw-------} 1 0 0" ]
}
lx06_full_ticks() { awk '{sub(/^.*\) /,""); print $20}' "/proc/$1/stat" 2>/dev/null; }
lx06_full_digest() { sha256sum "$1" | awk '{print $1}'; }
lx06_full_marker() {
    local magic boot token digest extra
    lx06_full_dir "$LX06_FULL_ROOT" && lx06_full_dir "$LX06_FULL_RUNTIME" && lx06_full_dir "$LX06_FULL_RUN" &&
        lx06_full_file "$LX06_FULL_RUN/verified" && lx06_full_file "$LX06_FULL_RUNTIME/manifest.sha256" || return 1
    [ "$(wc -c < "$LX06_FULL_RUN/verified")" -le 256 ] &&
        [ "$(wc -c < "$LX06_FULL_RUNTIME/manifest.sha256")" -le 65536 ] || return 1
    [ "$(wc -l < "$LX06_FULL_RUN/verified")" -eq 4 ] || return 1
    {
        IFS= read -r magic && IFS= read -r boot && IFS= read -r token && IFS= read -r digest || return 1
        IFS= read -r extra && return 1
        [ -z "$extra" ] || return 1
        [ "$magic" = LX06_FULL_V1 ] && [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] || return 1
        [ "${#token}" = 32 ] && [ "${#digest}" = 64 ] || return 1
        case "$token$digest" in *[!0-9a-f]*) return 1;; esac
        [ "$digest" = "$(lx06_full_digest "$LX06_FULL_RUNTIME/manifest.sha256")" ] || return 1
        LX06_FULL_TOKEN=$token; LX06_FULL_BOOT=$boot; LX06_FULL_MANIFEST=$digest
    } < "$LX06_FULL_RUN/verified"
}
lx06_full_manifest() {
    local sum file extra parent mode count=0 required=0 expected=11
    [ "${LX06_ROUTE_EVENTS:-0}" != 1 ] || expected=10
    # Manager also enforces its frozen allowlist. Refuse unsafe manifest syntax here.
    awk 'NF!=2 || length($1)!=64 || $1~/[^0-9a-f]/ || $2~/[^A-Za-z0-9_.\/-]/ || $2~/^\// || $2~/(^|\/)\.\.?($|\/)/ || $2~/\/\// || seen[$2]++ {bad=1} END{exit bad || NR==0}' "$LX06_FULL_RUNTIME/manifest.sha256" || return 1
    while read -r sum file extra; do
        [ -z "$extra" ] || return 1
        parent="$LX06_FULL_RUNTIME/$file"
        while [ "$parent" != "$LX06_FULL_RUNTIME" ]; do
            [ ! -L "$parent" ] || return 1
            parent=${parent%/*}
        done
        mode=$(ls -ln "$LX06_FULL_RUNTIME/$file" | awk '{print $1 " " $2 " " $3 " " $4}') || return 1
        case "$mode" in '-rw------- 1 0 0'|'-rwx------ 1 0 0') :;; *) return 1;; esac
        [ -f "$LX06_FULL_RUNTIME/$file" ] || return 1
        case "$file" in
            native_first_client.sh|full.env|lx06_full_profile.sh|native_asr.sh|native_asr.so|native_asr_ctl|ettsc|capabilities.json|common.sh)
                required=$((required+1));;
            aivs_speech_guard|native_endpoint/manager.sh)
                [ "$expected" = 11 ] || return 1
                required=$((required+1));;
            client_supervisor) [ "$expected" = 11 ] || required=$((required+1));;
        esac
        count=$((count+1)); [ "$count" -le 256 ] || return 1
    done < "$LX06_FULL_RUNTIME/manifest.sha256"
    [ "$required" -eq "$expected" ] || return 1
    (cd "$LX06_FULL_RUNTIME" && sha256sum -c manifest.sha256 >/dev/null 2>&1)
}
lx06_route_backend() {
    # Never forward an existing DeepSeek key when testing another provider.
    case "$BACKEND:$LLM_API_BASE:$LLM_MODEL" in
        deepseek:https://api.deepseek.com:deepseek-flash)
            case "$LLM_WEB_SEARCH" in off|auto) ;; *) return 1;; esac
            LX06_KEY_FILE=/data/lx06-full/api_key ;;
        glm:https://open.bigmodel.cn/api/paas/v4:glm-5.3-flash|kimi:https://api.moonshot.cn/v1:kimi-k2.6|minimax:https://api.minimaxi.com/v1:MiniMax-M2.7)
            [ "$LLM_WEB_SEARCH" = off ] || return 1
            LX06_KEY_FILE="/data/lx06-full/api_key.$BACKEND" ;;
        *) return 1 ;;
    esac
    [ "$(jsonfilter -i "$LX06_FULL_RUNTIME/capabilities.json" -e '@.backend')" = "$BACKEND" ] &&
        [ "$(jsonfilter -i "$LX06_FULL_RUNTIME/capabilities.json" -e '@.web_search')" = "$LLM_WEB_SEARCH" ]
}
lx06_full_preflight() {
    LX06_FULL_VERIFIED=0
    [ "${DEVICE_PROFILE:-}" = lx06_1_94_14_full ] && [ "${CONFIG_FILE:-}" = "$LX06_FULL_RUNTIME/full.env" ] || return 1
    [ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
        [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || return 1
    awk '$2=="/" {n++; if($1=="/dev/mtdblock4" && $3=="squashfs" && ("," $4 ",") ~ /,ro,/ && ("," $4 ",") !~ /,rw,/) good=1} END{exit !(n==1 && good)}' /proc/mounts || return 1
    [ ! -L /tmp ] && [ ! -L /data ] && lx06_full_dir /data/lx06-full || return 1
    awk '$5=="/tmp/lx06-full" || index($5,"/tmp/lx06-full/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo || return 1
    lx06_full_marker && lx06_full_manifest || return 1
    # Source only after common.sh's membership, permissions and digest passed.
    # Keep its globals isolated from the formal client's runtime variables.
    ( . "$LX06_FULL_RUNTIME/common.sh"; full_session_identity &&
        [ "$FULL_TOKEN" = "$LX06_FULL_TOKEN" ] &&
        [ "${FULL_ROUTE_ONLY:-0}" = "${LX06_ROUTE_EVENTS:-0}" ] ) || return 1
    [ "$NATIVE_ASR_MANAGER" = "$LX06_FULL_RUNTIME/native_asr.sh" ] &&
        [ "$NATIVE_ASR_CTL" = "$LX06_FULL_RUNTIME/native_asr_ctl" ] &&
        [ "$NATIVE_ENDPOINT_MANAGER" = "$LX06_FULL_RUNTIME/native_endpoint/manager.sh" ] &&
        [ "$AIVS_GUARD_BIN" = "$LX06_FULL_RUNTIME/aivs_speech_guard" ] &&
        [ "$DEVICE_TTS_BIN" = "$LX06_FULL_RUNTIME/ettsc" ] &&
        [ "$LOG_FILE" = "$LX06_FULL_RUN/client.log" ] && [ "$PID_FILE" = "$LX06_FULL_RUN/client.pid" ] &&
        [ "$HOOK_WAKEUP" = "$LX06_FULL_RUN/wakeup.sh" ] && [ "$ORIG_WAKEUP" = "$LX06_FULL_RUN/wakeup.original" ] &&
        [ "$EVENT_FIFO" = "$LX06_FULL_RUN/events.fifo" ] && [ "$EVENT_LOG" = "$LX06_FULL_RUN/events.log" ] || return 1
    [ "$AUDIO_CAPTURE_SETUP:$LLM_MASTER_VOLUME:$LLM_DIRAC_ENABLED:$DEVICE_TTS_GAIN" = off:none:0:1.0 ] || return 1
    [ "$LLM_PIPELINE:$TTS_ENGINE:$DEVICE_TTS_STREAM" = native:device:1 ] || return 1
    LX06_KEY_FILE=/data/lx06-full/api_key
    if [ "${LX06_ROUTE_EVENTS:-0}" = 1 ]; then
        [ "$NATIVE_ENDPOINT_ENABLED:$PAUSE_NATIVE_ASR_DURING_LLM:$AIVS_GUARD_ENABLED:$AIVS_EARLY_GUARD_ENABLED" = 0:0:0:0 ] &&
        [ "$DEVICE_TTS_PERSISTENT:$DEVICE_TTS_EARLY_START:$DEVICE_TTS_PREWARM:${LLM_WEB_SPECULATIVE:-}" = 0:0:0:0 ] &&
        [ "$FREEZE_NATIVE_PLAYER_ON_FALLBACK:$FREEZE_NATIVE_PLAYER_ON_THINK" = 0:0 ] &&
        lx06_route_backend || return 1
        case "$FOLLOWUP_ENABLED:$(jsonfilter -i "$LX06_FULL_RUNTIME/capabilities.json" -e '@.native_followup')" in
            0:|0:false) ;;
            1:true) [ "$FOLLOWUP_RECORD_MODE:$FOLLOWUP_ASR_ENGINE" = native_live:native_live ] || return 1 ;;
            *) return 1 ;;
        esac
    else
        [ "$DEVICE_TTS_PERSISTENT" = 1 ] || return 1
        case "$DEVICE_TTS_EARLY_START" in 0|1) ;; *) return 1 ;; esac
        [ "$FOLLOWUP_ENABLED:$FOLLOWUP_RECORD_MODE:$FOLLOWUP_ASR_ENGINE:$NATIVE_ENDPOINT_ENABLED" = 1:native_live:native_live:1 ] || return 1
    fi
    [ "$NATIVE_RESULT_SOURCE" = aivs_lab_instruction ] || return 1
    lx06_full_file "$LX06_KEY_FILE" || return 1
    [ "$(wc -c < "$LX06_KEY_FILE")" -le 256 ] || return 1
    # Recheck the manager's post-ABI authorization after the manifest reads.
    lx06_full_marker || return 1
    LX06_FULL_VERIFIED=1
}
lx06_full_owner() {
    local magic boot pid ticks token extra
    lx06_full_dir "$LX06_FULL_RUN/client.lock" && lx06_full_file "$LX06_FULL_RUN/client.lock/owner" || return 1
    read -r magic boot pid ticks token extra < "$LX06_FULL_RUN/client.lock/owner" || return 1
    [ "$magic" = LX06_FULL_CLIENT_V1 ] && [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] &&
        [ "$pid" = "$$" ] && [ "$ticks" = "$(lx06_full_ticks "$$")" ] &&
        [ "$token" = "$LX06_FULL_TOKEN" ] && [ -z "$extra" ]
}
lx06_full_start() {
    local file
    unset LLM_API_KEY DEEPSEEK_API_KEY
    LLM_API_KEY=$(cat "$LX06_KEY_FILE") || return 1
    [ "$(wc -c < "$LX06_KEY_FILE")" = "${#LLM_API_KEY}" ] && [ "${#LLM_API_KEY}" -ge 16 ] || return 1
    case "$LLM_API_KEY" in *[!A-Za-z0-9_.-]*) return 1;; esac
    for file in "$LX06_FULL_RUN/auth.headers" "$LOG_FILE" "$PID_FILE" "$HOOK_WAKEUP" "$ORIG_WAKEUP" "$EVENT_LOG" "$EVENT_FIFO"; do
        [ ! -e "$file" ] && [ ! -L "$file" ] || return 1
    done
    umask 077
    mkdir "$LX06_FULL_RUN/client.lock" || return 1
    printf 'LX06_FULL_CLIENT_V1 %s %s %s %s\n' "$LX06_FULL_BOOT" "$$" "$(lx06_full_ticks "$$")" "$LX06_FULL_TOKEN" > "$LX06_FULL_RUN/client.lock/owner" || return 1
    LLM_AUTH_HEADER_FILE="$LX06_FULL_RUN/auth.headers"
    if ! printf 'Authorization: Bearer %s\n' "$LLM_API_KEY" > "$LLM_AUTH_HEADER_FILE"; then
        rm -f "$LX06_FULL_RUN/client.lock/owner"; rmdir "$LX06_FULL_RUN/client.lock"; return 1
    fi
    # Hook invocations have their own environment; install_hook also pins this path.
    export CONFIG_FILE
    return 0
}
lx06_full_hook_owned() {
    awk '$5=="/bin/wakeup.sh" {n++} END{exit n!=1}' /proc/self/mountinfo || return 1
    [ ! -L "$HOOK_WAKEUP" ] && [ -f "$HOOK_WAKEUP" ] || return 1
    [ "$(ls -i /bin/wakeup.sh | awk '{print $1}')" = "$(ls -i "$HOOK_WAKEUP" | awk '{print $1}')" ] &&
        grep -q "^# LX06_FULL_HOOK $LX06_FULL_TOKEN$" /bin/wakeup.sh && cmp -s /bin/wakeup.sh "$HOOK_WAKEUP"
}
lx06_full_restore_hook() {
    if awk '$5=="/bin/wakeup.sh"{found=1} END{exit !found}' /proc/self/mountinfo; then
        lx06_full_owner && lx06_full_hook_owned || return 1
        umount /bin/wakeup.sh || return 1
    fi
    return 0
}
lx06_full_finish() {
    lx06_full_owner || return 1
    if [ -e "$LX06_FULL_RUN/auth.headers" ] || [ -L "$LX06_FULL_RUN/auth.headers" ]; then
        lx06_full_file "$LX06_FULL_RUN/auth.headers" || return 1
        rm -f "$LX06_FULL_RUN/auth.headers" || return 1
    fi
    unset LLM_API_KEY DEEPSEEK_API_KEY
    rm "$LX06_FULL_RUN/client.lock/owner" && rmdir "$LX06_FULL_RUN/client.lock"
}
lx06_full_hook_check() {
    local magic boot pid ticks token extra
    lx06_full_marker || return 1
    lx06_full_dir "$LX06_FULL_RUN/client.lock" && lx06_full_file "$LX06_FULL_RUN/client.lock/owner" || return 1
    read -r magic boot pid ticks token extra < "$LX06_FULL_RUN/client.lock/owner" || return 1
    case "$pid:$ticks" in *[!0-9:]*|:*|*:) return 1;; esac
    [ "$magic" = LX06_FULL_CLIENT_V1 ] && [ "$boot" = "$LX06_FULL_BOOT" ] &&
        [ "$token" = "$LX06_FULL_TOKEN" ] && [ -z "$extra" ] && [ "$pid" -gt 1 ] &&
        [ "$ticks" = "$(lx06_full_ticks "$pid")" ]
}

# A sourced library does not dispatch the client's command.
if [ "${1:-}" = hook-check ]; then lx06_full_hook_check; exit "$?"; fi
