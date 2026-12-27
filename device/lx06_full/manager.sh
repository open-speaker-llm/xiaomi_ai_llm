#!/bin/sh
# Installed template: the packager replaces the one payload digest below.
# No flash, boot slot, SSH or OTA operations belong in this service.
set -u
umask 077
DATA=/data/lx06-full
KEY_NAME=api_key
PACKAGE=$DATA
RUNTIME_FILES=$PACKAGE
case "$PACKAGE" in
    "$DATA") ROUTE_ONLY=0; PACKAGE_TAG=LX06_FULL_PACKAGE_V1 ;;
    /tmp/lx06-route-package) ROUTE_ONLY=1; PACKAGE_TAG=LX06_ROUTE_PACKAGE_V1 ;;
    /data/lx06-route) ROUTE_ONLY=1; PACKAGE_TAG=LX06_ROUTE_PERSISTENT_V1; RUNTIME_FILES=$DATA ;;
    *) exit 2 ;;
esac
FULL=/tmp/lx06-full
R=$FULL/runtime
RUN=$FULL/run
PAYLOAD_SHA=@PAYLOAD_SHA@
START_MEMORY_KIB=35000
hash() { sha256sum "$1" | awk '{print $1}'; }
ticks() { awk '{sub(/^.*\) /, ""); print $20}' "/proc/$1/stat" 2>/dev/null; }
private_dir() {
    [ ! -L "$1" ] && [ -d "$1" ] &&
      [ "$(ls -ldn "$1" | awk '{print $1 " " $3 " " $4}')" = 'drwx------ 0 0' ]
}
private_file() {
    [ ! -L "$1" ] && [ -f "$1" ] &&
      [ "$(ls -ln "$1" | awk '{print $1 " " $2 " " $3 " " $4}')" = "${2:--rw-------} 1 0 0" ]
}
unmounted() { awk -v p="$1" '$5==p || index($5,p"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo; }
payload_ok() {
    [ "$(id -u)" = 0 ] && private_dir "$DATA" && private_dir "$PACKAGE" &&
      unmounted "$PACKAGE" && private_file "$PACKAGE/payload.sha256" || return 1
    [ "$(hash "$PACKAGE/payload.sha256")" = "$PAYLOAD_SHA" ] || return 1
    # Digest pins a host-generated closed list, not caller-controlled tar names.
    private_file "$PACKAGE/core.tar.xz" && private_file "$RUNTIME_FILES/xzdec" -rwx------ &&
      private_file "$DATA/$KEY_NAME" || return 1
    if [ "$ROUTE_ONLY" = 0 ]; then
        private_file "$DATA/model.squashfs" && private_file "$DATA/cache_release" -rwx------ || return 1
    fi
    if [ "$RUNTIME_FILES" != "$PACKAGE" ]; then
        private_file "$PACKAGE/shared.sha256" && private_file "$DATA/core.tar.xz" && unmounted "$DATA" || return 1
    fi
    (cd "$PACKAGE" && sha256sum -c payload.sha256 >/dev/null) || return 1
    if [ "$RUNTIME_FILES" != "$PACKAGE" ]; then
        (cd "$DATA" && sha256sum -c "$PACKAGE/shared.sha256" >/dev/null) || return 1
    fi
    # Reclaim only the fully verified package cache before fw_env can request
    # contiguous NAND buffers. This does not replace any identity check.
    if [ "$ROUTE_ONLY" = 0 ]; then release_package_cache || { echo CACHE_RELEASE_REJECTED; return 1; }; fi
    [ "$(micocfg_model)" = LX06 ] && [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
      [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
      awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)} END{exit !(n==1 && ok)}' /proc/mounts
}
release_package_cache() {
    # Called only after complete payload metadata and digest verification.
    # Recheck the pinned manifest and
    # executable immediately before execution without rereading the big image.
    local expected
    private_dir "$DATA" && private_file "$DATA/payload.sha256" &&
      [ "$(hash "$DATA/payload.sha256")" = "$PAYLOAD_SHA" ] &&
      private_file "$DATA/cache_release" -rwx------ || return 1
    expected=$(awk '$2=="cache_release"{n++;value=$1} END{if(n==1)print value;else exit 1}' "$DATA/payload.sha256") || return 1
    [ "${#expected}" = 64 ] && [ "$(hash "$DATA/cache_release")" = "$expected" ] || return 1
    timeout -t 3 "$DATA/cache_release"
}
root_owned() {
    private_dir "$FULL" && private_file "$FULL/package.id" &&
      [ "$(cat "$FULL/package.id")" = "$PACKAGE_TAG $PAYLOAD_SHA" ] && unmounted "$FULL"
}
manager_pid() {
    local magic boot pid start token digest extra
    root_owned && private_dir "$RUN" && private_file "$RUN/manager.owner" || return 1
    read -r magic boot pid start token digest extra < "$RUN/manager.owner" || return 1
    [ "$magic" = LX06_FULL_MANAGER_V1 ] && [ -z "$extra" ] &&
      [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] || return 1
    case "$pid:$start" in *[!0-9:]*|:*|*:) return 1;; esac
    [ "$pid" -gt 1 ] && [ "$start" = "$(ticks "$pid")" ] || return 1
    MANAGER_PID=$pid; MANAGER_TICKS=$start
}
stop_service() {
    local n=0
    manager_pid || { echo MANAGER_NOT_RUNNING; return 1; }
    # A private stop request avoids the shell's deferred TERM during wait.
    : > "$RUN/stop.request"
    while [ "$n" -lt 60 ]; do
        if [ "$(ticks "$MANAGER_PID")" != "$MANAGER_TICKS" ]; then
            [ -f "$FULL/stopped" ] && grep -qx RESTORED "$FULL/stopped" && return 0
            echo RESTORE_NOT_CONFIRMED; return 1
        fi
        sleep 1; n=$((n+1))
    done
    echo STOP_TIMEOUT; return 1
}
status_service() {
    manager_pid && private_file "$RUN/ready" || return 1
    [ "$(cat "$RUN/ready")" = "$PAYLOAD_SHA" ] || return 1
    . "$R/common.sh"
    full_session_identity && full_resource_ok && sh "$R/native_asr.sh" status || return 1
    [ "$ROUTE_ONLY" = 1 ] || sh "$R/native_endpoint/manager.sh" status || return 1
    private_file "$RUN/client.pid" || return 1
    local pid
    pid=$(cat "$RUN/client.pid")
    case "$pid" in ''|*[!0-9]*) return 1;; esac
    [ "$pid" -gt 1 ] && [ -r /proc/$pid/stat ] || return 1
    echo FULL_READY
}
restore_hook() {
    # The client normally unmounts its own hook. This handles forced child exit.
    if awk '$5=="/bin/wakeup.sh"{found=1} END{exit !found}' /proc/self/mountinfo; then
        private_file "$RUN/wakeup.sh" -rwx------ &&
          [ "$(ls -i "$RUN/wakeup.sh" | awk '{print $1}')" = "$(ls -i /bin/wakeup.sh | awk '{print $1}')" ] &&
          cmp -s "$RUN/wakeup.sh" /bin/wakeup.sh &&
          grep -qx "# LX06_FULL_HOOK $TOKEN" /bin/wakeup.sh || return 1
        umount /bin/wakeup.sh || return 1
    fi
}
bounded_log() {
    local path=$1 limit=$2 size
    [ -e "$path" ] || return 0
    private_file "$path" || return 1
    size=$(wc -c < "$path")
    if [ "$size" -gt "$limit" ]; then
        # Existing writers use append mode. Keep the inode; don't unlink an fd.
        tail -c 16384 "$path" > "$path.tail" && cat "$path.tail" > "$path" && rm "$path.tail" || return 1
    fi
}
record_resource_failure() {
    local stage=${1:-} value
    [ "$#" -eq 1 ] || return 1
    case "$stage" in pre_client|client_start|running) ;; *) return 1;; esac
    [ "${FULL_RESOURCE_SAMPLED:-0}" = 1 ] || return 1
    for value in "${FULL_RESOURCE_AVAILABLE_KIB:-}" "${FULL_RESOURCE_FREE_KIB:-}" "${FULL_RESOURCE_DATA_KIB:-}"; do
        [ "$value" = unknown ] || full_resource_number "$value" || return 1
    done
    [ "${FULL_RESOURCE_UPTIME_S:-}" = unknown ] || full_resource_uptime "${FULL_RESOURCE_UPTIME_S:-}" || return 1
    for value in "${FULL_RESOURCE_MEMORY_READ:-}" "${FULL_RESOURCE_DATA_READ:-}" "${FULL_RESOURCE_UPTIME_READ:-}"; do
        case "$value" in ok|invalid) ;; *) return 1;; esac
    done
    full_resource_number "${FULL_RESOURCE_FAILURES:-}" &&
        [ "$FULL_RESOURCE_FAILURES" -ge 1 ] && [ "$FULL_RESOURCE_FAILURES" -le 31 ] || return 1
    root_owned && private_dir "$RUN" && unmounted "$RUN" || return 1
    [ ! -e "$RUN/resource-first-failure" ] && [ ! -L "$RUN/resource-first-failure" ] || return 1
    (umask 077; set -C
        printf 'LX06_RESOURCE_FAILURE_V1 stage=%s uptime_s=%s available_kib=%s free_kib=%s data_kib=%s failures=%s memory_read=%s data_read=%s uptime_read=%s\n' \
            "$stage" "$FULL_RESOURCE_UPTIME_S" "$FULL_RESOURCE_AVAILABLE_KIB" "$FULL_RESOURCE_FREE_KIB" \
            "$FULL_RESOURCE_DATA_KIB" "$FULL_RESOURCE_FAILURES" "$FULL_RESOURCE_MEMORY_READ" \
            "$FULL_RESOURCE_DATA_READ" "$FULL_RESOURCE_UPTIME_READ" > "$RUN/resource-first-failure"
    ) || return 1
    private_file "$RUN/resource-first-failure" && [ "$(wc -c < "$RUN/resource-first-failure")" -le 512 ]
}
cleanup_error() {
    # Fixed callers only; one bounded code per failed stage, no command output.
    CLEANUP_ERRORS="${CLEANUP_ERRORS:+$CLEANUP_ERRORS }$1"
    echo "CLEANUP_ERROR stage=$1"
}
cleanup() {
    local result=0 p recovery_authorized=1 CLEANUP_ERRORS= protocols=/tmp/native_followup
    [ "$ROUTE_ONLY" = 1 ] || protocols="$protocols /tmp/xiaomi_native_wake_probe"
    trap '' INT TERM HUP
    rm -f "$RUN/ready" "$RUN/verified"
    if [ -n "$CLIENT_PID" ]; then
        if [ "$(ticks "$CLIENT_PID")" = "$CLIENT_TICKS" ]; then kill -TERM "$CLIENT_PID" 2>/dev/null || :; fi
        wait "$CLIENT_PID" 2>/dev/null || :
    fi
    if [ "${IDENTITY_PUBLISHED:-0}" = 1 ] || [ -e "$RUN/identity.proof" ] || [ -L "$RUN/identity.proof" ] ||
       [ "$PROTOCOLS" = 1 ] || [ "$MODEL_ATTEMPTED" = 1 ] || [ "$NATIVE_ATTEMPTED" = 1 ] || [ "$ENDPOINT_ATTEMPTED" = 1 ]; then
        if ! full_session_identity; then cleanup_error identity; result=1; recovery_authorized=0; fi
    fi
    if [ "$recovery_authorized" = 1 ]; then
        if [ "$ROUTE_ONLY" = 1 ] && [ "$COMMON_LOADED" = 1 ]; then
            full_playback_led_stop || { cleanup_error playback_led; result=1; }
        fi
        restore_hook || { cleanup_error hook; result=1; }
        if [ "$ENDPOINT_ATTEMPTED" = 1 ]; then sh "$R/native_endpoint/manager.sh" stop || { cleanup_error endpoint; result=1; }; fi
        if [ "$NATIVE_ATTEMPTED" = 1 ]; then sh "$R/native_asr.sh" stop || { cleanup_error native; result=1; }; fi
        if [ "$MODEL_ATTEMPTED" = 1 ]; then sh "$R/model.sh" stop || { cleanup_error model; result=1; }; fi
    fi
    if [ -e "$RUN/auth.headers" ] || [ -L "$RUN/auth.headers" ]; then
        private_file "$RUN/auth.headers" && rm "$RUN/auth.headers" || { cleanup_error auth_header; result=1; }
    fi
    # Retain bounded evidence, never delete an unowned or mounted protocol dir.
    if [ "$result" = 0 ] && [ "$PROTOCOLS" = 1 ]; then
        for p in $protocols; do
            full_protocol_owned "$p" && unmounted "$p" || { cleanup_error protocol_ownership; result=1; break; }
        done
        if [ "$result" = 0 ]; then
            if [ "$ROUTE_ONLY" = 0 ]; then
                tail -c 32768 /tmp/xiaomi_native_wake_probe/daily.log > "$RUN/endpoint-last.log" 2>/dev/null || :
            fi
            # C callback/IPC metadata lives separately from shell wake events.
            # Preserve only the private bounded log, never PCM streams/state.
            if [ -e /tmp/native_followup/events.log ] || [ -L /tmp/native_followup/events.log ]; then
                private_file /tmp/native_followup/events.log &&
                  { [ ! -e "$RUN/native-last.log" ] && [ ! -L "$RUN/native-last.log" ]; } &&
                  tail -c 32768 /tmp/native_followup/events.log > "$RUN/native-last.log" || { cleanup_error native_log; result=1; }
            fi
        fi
        if [ "$result" = 0 ]; then
            for p in $protocols; do rm -rf "$p" || { cleanup_error protocol_remove; result=1; }; done
        fi
    fi
    if [ "$PROTOCOLS" = 0 ] && [ "$COMMON_LOADED" = 1 ] && [ "$recovery_authorized" = 1 ] &&
       [ "${IDENTITY_PUBLISHED:-0}" = 1 ]; then
        for p in $protocols; do
            if full_protocol_owned "$p" && unmounted "$p"; then rm -rf "$p" || { cleanup_error partial_protocol_remove; result=1; }; fi
        done
    fi
    if { [ ! -e "$FULL/last-reason" ] && [ ! -L "$FULL/last-reason" ]; } || private_file "$FULL/last-reason"; then
        printf '%s\n' "$REASON" > "$FULL/last-reason" || { cleanup_error reason_report; result=1; }
    else cleanup_error reason_report; result=1; fi
    if { [ ! -e "$FULL/last-cleanup-errors" ] && [ ! -L "$FULL/last-cleanup-errors" ]; } || private_file "$FULL/last-cleanup-errors"; then
        printf '%s\n' "${CLEANUP_ERRORS:-none}" > "$FULL/last-cleanup-errors" || { cleanup_error error_report; result=1; }
    else cleanup_error error_report; result=1; fi
    # Validate and write the result before revoking the only ownership evidence.
    # External stop still waits for this manager to exit before trusting it.
    if { [ ! -e "$FULL/stopped" ] && [ ! -L "$FULL/stopped" ]; } || private_file "$FULL/stopped"; then
        if [ "$result" = 0 ]; then
            echo RESTORED > "$FULL/stopped" || { cleanup_error stopped_report; result=1; }
        else echo RESTORE_FAILED > "$FULL/stopped" || cleanup_error stopped_report; fi
    else cleanup_error stopped_report; result=1; fi
    # A failed restoration retains the live generation's evidence. Once this
    # manager exits, its PID/ticks check makes that evidence non-authorizing.
    if [ "$result" = 0 ]; then
        if rm -f "$RUN/identity.proof" "$RUN/manager.owner"; then
            rmdir "$FULL/manager.lock" 2>/dev/null || { cleanup_error evidence_lock; result=1; }
        else cleanup_error evidence_files; result=1; fi
        if [ "$result" != 0 ] && private_file "$FULL/stopped"; then echo RESTORE_FAILED > "$FULL/stopped"; fi
    fi
    echo "FULL_EXIT reason=$REASON restored=$((1-result))"
    return "$result"
}
arm_cleanup() {
    ACQUIRED=1
    trap 'cleanup' EXIT
    trap 'REASON=signal; exit 0' INT TERM
    trap '' HUP
}
prepare() {
    local p digest token
    local memory free
    memory=$(awk '/MemAvailable:/{print $2}' /proc/meminfo)
    free=$(awk '/MemFree:/{print $2}' /proc/meminfo)
    case "$memory:$free" in *[!0-9:]*|:*|*:|*::*) return 1;; esac
    [ "$memory" -ge "$START_MEMORY_KIB" ] || return 1
    [ "$ROUTE_ONLY" = 1 ] || [ "$free" -ge 4096 ] || return 1
    for p in /tmp/native_followup /tmp/xiaomi_native_wake_probe /tmp/xiaomi_neural_shadow; do
        [ ! -e "$p" ] && [ ! -L "$p" ] || return 1
    done
    # An exact, inactive previous generation can be replaced. Foreign state fails.
    if [ -e "$FULL" ] || [ -L "$FULL" ]; then
        root_owned || return 1
        [ -f "$FULL/stopped" ] && grep -qx RESTORED "$FULL/stopped" || return 1
        [ ! -e "$FULL/manager.lock" ] && [ ! -L "$FULL/manager.lock" ] || return 1
        mkdir "$FULL/manager.lock" || return 1
        arm_cleanup
        rm -rf "$FULL/previous"
        if [ -d "$RUN" ]; then mv "$RUN" "$FULL/previous" || return 1; fi
        rm -rf "$R" "$FULL/endpoint-stage"
        rm -f "$FULL/stopped"
    else
        mkdir "$FULL" || return 1
        if ! printf '%s %s\n' "$PACKAGE_TAG" "$PAYLOAD_SHA" > "$FULL/package.id" || ! mkdir "$FULL/manager.lock"; then
            # Only the root created by this invocation is eligible here. rmdir
            # refuses any unexpected contents; never recursively remove it.
            rm -f "$FULL/package.id"
            rmdir "$FULL" 2>/dev/null || :
            return 1
        fi
        arm_cleanup
    fi
    mkdir "$RUN" "$R" || return 1
    [ "$ROUTE_ONLY" = 1 ] || mkdir "$FULL/endpoint-stage" || return 1
    # Do not leave a compressed copy in RAM alongside the expanded libraries.
    "$RUNTIME_FILES/xzdec" "$PACKAGE/core.tar.xz" > /dev/null || return 1
    "$RUNTIME_FILES/xzdec" "$PACKAGE/core.tar.xz" | tar -xf - -C "$R" || return 1
    if [ "$RUNTIME_FILES" != "$PACKAGE" ]; then
        "$RUNTIME_FILES/xzdec" "$DATA/core.tar.xz" | tar -xOf - ettsc > "$R/ettsc" || return 1
        chmod 700 "$R/ettsc" || return 1
    fi
    (cd "$R" && sha256sum -c manifest.sha256 >/dev/null) || return 1
    . "$R/common.sh"
    COMMON_LOADED=1
    FULL_ROUTE_ONLY=$ROUTE_ONLY
    full_identity && full_resource_ok || return 1
    for p in /tmp/native_followup /tmp/xiaomi_native_wake_probe /tmp/xiaomi_neural_shadow; do
        [ ! -e "$p" ] && [ ! -L "$p" ] || return 1
    done
    digest=$(hash "$R/manifest.sha256")
    TOKEN=$(hexdump -n 16 -e '16/1 "%02x"' /dev/urandom)
    [ "${#TOKEN}" = 32 ] || return 1
    printf 'LX06_FULL_MANAGER_V1 %s %s %s %s %s\n' "$(cat /proc/sys/kernel/random/boot_id)" "$$" "$(ticks "$$")" "$TOKEN" "$digest" > "$RUN/manager.owner"
    full_publish_identity "$PAYLOAD_SHA" || return 1
    IDENTITY_PUBLISHED=1
    mkdir /tmp/native_followup || return 1
    printf 'LX06_FULL_PROTOCOL_V1 %s\n' "$digest" > /tmp/native_followup/full-owner
    if [ "$ROUTE_ONLY" = 0 ]; then
        mkdir /tmp/xiaomi_native_wake_probe || return 1
        printf 'LX06_FULL_PROTOCOL_V1 %s\n' "$digest" > /tmp/xiaomi_native_wake_probe/full-owner
        cp "$R/native_endpoint/native_wake_pool" "$R/native_endpoint/native_resident_session" /tmp/xiaomi_native_wake_probe/ || return 1
    fi
    PROTOCOLS=1
    full_authorized && full_resource_ok
}
run_service() {
    CLIENT_PID=; CLIENT_TICKS=; TOKEN=; PROTOCOLS=0; COMMON_LOADED=0; ACQUIRED=0; REASON=prepare_failed
    MODEL_ATTEMPTED=0; NATIVE_ATTEMPTED=0; ENDPOINT_ATTEMPTED=0
    IDENTITY_PUBLISHED=0
    payload_ok || { echo PAYLOAD_REJECTED; return 1; }
    prepare || { echo PREPARE_REJECTED; return 1; }
    if [ "$ROUTE_ONLY" = 0 ]; then
        REASON=model_mount_failed; MODEL_ATTEMPTED=1
        sh "$R/model.sh" start || return 1
    fi
    REASON=native_start_failed; NATIVE_ATTEMPTED=1
    sh "$R/native_asr.sh" start || return 1
    if [ "$ROUTE_ONLY" = 0 ]; then
        REASON=endpoint_start_failed; ENDPOINT_ATTEMPTED=1
        sh "$R/native_endpoint/manager.sh" start || return 1
    fi
    full_resource_ok || { REASON=resource_limit; record_resource_failure pre_client || echo RESOURCE_DIAGNOSTIC_UNAVAILABLE; return 1; }
    printf 'LX06_FULL_V1\n%s\n%s\n%s\n' "$(cat /proc/sys/kernel/random/boot_id)" "$TOKEN" "$(hash "$R/manifest.sha256")" > "$RUN/verified"
    CONFIG_FILE="$R/full.env" "$R/client_supervisor" /bin/sh "$R/native_first_client.sh" start > "$RUN/client-launch.log" 2>&1 </dev/null &
    CLIENT_PID=$!; CLIENT_TICKS=$(ticks "$CLIENT_PID")
    local n=0 memory minimum=999999
    REASON=client_start_failed
    while [ "$n" -lt 30 ]; do
        full_resource_ok || { REASON=resource_limit; record_resource_failure client_start || echo RESOURCE_DIAGNOSTIC_UNAVAILABLE; return 1; }
        [ "$(ticks "$CLIENT_PID")" = "$CLIENT_TICKS" ] || return 1
        if [ -f "$RUN/client.log" ] && grep -q '\[IDLE\] 等待原生唤醒词' "$RUN/client.log"; then break; fi
        n=$((n+1)); sleep 1
    done
    [ "$n" -lt 30 ] || return 1
    printf '%s\n' "$PAYLOAD_SHA" > "$RUN/ready"
    echo FULL_READY
    n=0
    while [ ! -f "$RUN/stop.request" ]; do
        full_resource_ok || { REASON=resource_limit; record_resource_failure running || echo RESOURCE_DIAGNOSTIC_UNAVAILABLE; return 1; }
        [ "$(ticks "$CLIENT_PID")" = "$CLIENT_TICKS" ] || { REASON=client_exit; return 1; }
        memory=$(awk '/MemAvailable:/{print $2}' /proc/meminfo)
        if [ "$memory" -lt "$minimum" ]; then minimum=$memory; printf '%s\n' "$minimum" > "$RUN/min-memory-kib"; fi
        # A resident worker may renew between requests; tolerate short transition.
        if { [ "$ROUTE_ONLY" = 1 ] || sh "$R/native_endpoint/manager.sh" status >/dev/null 2>&1; } &&
           sh "$R/native_asr.sh" status >/dev/null 2>&1; then n=0; else n=$((n+1)); fi
        [ "$n" -lt 5 ] || { REASON=native_unhealthy; return 1; }
        bounded_log "$RUN/client.log" 262144 && bounded_log "$RUN/events.log" 131072 || { REASON=log_ownership; return 1; }
        sleep 1
    done
    REASON=requested_stop
}
boot_service() {
    [ "$PACKAGE_TAG" = LX06_ROUTE_PERSISTENT_V1 ] || return 1
    local attempt=0 pns aivs ptr last_pair= last_ptr=
    while [ "$attempt" -lt 45 ]; do
        if manager_pid; then status_service; return $?; fi
        # The stock mute switch can leave PCM in PREPARED or briefly RUNNING
        # while mipns restarts. Defer without opening the mic or timing out.
        if [ -e /tmp/mipns/mute ]; then
            last_pair=; attempt=0
            sleep 2
            continue
        fi
        pns=$(pidof mipns-xiaomi)
        aivs=$(pidof mico_aivs_lab)
        ptr=
        case "$pns:$aivs" in
            *[!0-9:]*|:*|*:) ;;
            *)
                ptr=$(awk -v p="$pns" '$1=="state:" && $2=="RUNNING"{running=1}
                    $1=="owner_pid" && $3==p{owner=1}
                    $1=="appl_ptr" && $3~/^[0-9]+$/{ptr=$3}
                    END{if(running && owner) print ptr}' /proc/asound/card0/pcm3c/sub0/status 2>/dev/null) ;;
        esac
        # Require two consecutive samples with the same daemons and moving audio.
        if [ -n "$ptr" ] && [ -n "$last_ptr" ] && [ "$ptr" != "$last_ptr" ] &&
            [ "$last_pair" = "$pns:$aivs" ] && [ ! -e /tmp/mipns/mute ] &&
            awk -v min="$START_MEMORY_KIB" '/^MemAvailable:/{ready=($2>=min)} END{exit !ready}' /proc/meminfo; then
            if manager_pid; then status_service; else run_service; fi
            return $?
        fi
        last_pair=$pns:$aivs; last_ptr=$ptr
        attempt=$((attempt+1)); sleep 2
    done
    echo BOOT_STOCK_NOT_READY
    return 1
}
case "${1:-status}" in
    run) run_service;;
    boot) boot_service;;
    start)
        payload_ok || exit 1
        if manager_pid; then status_service; exit "$?"; fi
        (trap '' HUP; exec /bin/sh "$PACKAGE/manager.sh" run) </dev/null >/dev/null 2>&1 &
        echo START_REQUESTED
        ;;
    stop) stop_service;;
    status) status_service;;
    *) echo 'usage: manager.sh start|stop|status|run' >&2; exit 2;;
esac
