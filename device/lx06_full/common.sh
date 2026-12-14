#!/bin/sh
FULL=/tmp/lx06-full
R=$FULL/runtime
RUN=$FULL/run
DATA=/data/lx06-full
FULL_STRONG_IDENTITY_PID=
FULL_STRONG_IDENTITY_BOOT=
full_hash() { sha256sum "$1" | awk '{print $1}'; }
full_ticks() { awk '{sub(/^.*\) /, ""); print $20}' "/proc/$1/stat" 2>/dev/null; }
full_platform_identity() {
    [ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
      [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
      awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/ && (","$4",")!~/,rw,/)} END{exit !(n==1 && ok)}' /proc/mounts
}
full_identity() {
    FULL_STRONG_IDENTITY_PID=; FULL_STRONG_IDENTITY_BOOT=
    full_platform_identity && [ "$(fw_env -g board_id)" = 3 ] &&
      [ "$(fw_env -g boot_part)" = boot0 ] || return 1
    FULL_STRONG_IDENTITY_BOOT=$(cat /proc/sys/kernel/random/boot_id) || return 1
    [ "${#FULL_STRONG_IDENTITY_BOOT}" = 36 ] || return 1
    case "$FULL_STRONG_IDENTITY_BOOT" in *[!0-9a-f-]*) return 1;; esac
    FULL_STRONG_IDENTITY_PID=$$
}
full_private_dir() {
    [ ! -L "$1" ] && [ -d "$1" ] &&
      [ "$(ls -ldn "$1" | awk '{print $1 " " $3 " " $4}')" = 'drwx------ 0 0' ]
}
full_private_file() {
    [ ! -L "$1" ] && [ -f "$1" ] &&
      [ "$(ls -ln "$1" | awk '{print $1 " " $2 " " $3 " " $4}')" = "${2:--rw-------} 1 0 0" ]
}
full_playback_led_effects() {
    local status effects
    status=$(ubus -t 1 call led status) || return 1
    effects=$(printf '%s\n' "$status" | jsonfilter -e '@.info') || return 1
    [ -n "$effects" ] || return 0
    effects=$(printf '%s\n' "$effects" | jsonfilter -e '@.effect[*].type') || effects=""
    printf '%s\n' "${effects:-unknown}"
}
full_playback_led_idle() {
    local effects
    effects=$(full_playback_led_effects) || return 2
    [ -z "$effects" ]
}
full_playback_led_pixel() {
    printf '%s %s\n' "$1" "$2" > /sys/devices/i2c-0/0-003a/led_rgb
}
full_playback_led_rgb() {
    local pixel=0
    while [ "$pixel" -lt 18 ]; do
        full_playback_led_pixel "$pixel" "$1" || return 1
        pixel=$((pixel+1))
    done
}
full_playback_led_wait_idle() {
    local dialog=$1 stop=$2 replace_think=$3 attempt=0 idle=0 effects current
    while [ "$attempt" -lt 18 ] && [ ! -e "$stop" ]; do
        effects=$(full_playback_led_effects) || return 1
        case "$effects" in
            '')
                # The driver finishes clearing the ring after the queue goes empty.
                if [ "$idle" = 1 ]; then
                    [ ! -e "$stop" ]
                    return $?
                fi
                idle=1 ;;
            1|2|11)
                idle=0
                current=$(tail -n 1 /tmp/mico_aivs_lab/event.log | jsonfilter -e '@.header.id') || return 1
                [ "$current" = "$dialog" ] || return 1
                # Replace only the thinking effect from this DeepSeek handoff.
                if [ "$effects:$replace_think" = 2:1 ] && [ "$attempt" -lt 6 ]; then
                    ubus -t 1 call led shut '{"L":2}' >/dev/null || return 1
                    replace_think=0
                fi ;;
            *) return 1 ;;
        esac
        attempt=$((attempt+1))
        sleep 0.22
    done
    return 1
}
# A delayed Dialog.Finish may flash the firmware's ready effect (11) for
# less than a frame. Do not cancel it or draw over it. Only this isolated
# effect, with an unchanged physical wake, may use the short idle checks.
full_playback_led_wake() {
    local stamp=""
    [ -f /tmp/native_followup/physical-wake ] &&
        IFS= read -r stamp < /tmp/native_followup/physical-wake || return 1
    [ -n "$stamp" ] && printf '%s' "$stamp"
}
full_playback_led_frame_available() {
    local dir=$1 wake=$2 effects attempt=0 idle=0
    effects=$(full_playback_led_effects) || return 1
    [ -n "$effects" ] || return 0
    [ "$effects" = 11 ] && [ -n "$wake" ] && full_followup_same_wake "$wake" || return 1
    while [ "$attempt" -lt 6 ]; do
        sleep 0.02
        [ ! -e "$dir/stop" ] && [ -e "$dir/playing" ] || return 1
        effects=$(full_playback_led_effects) || return 1
        full_followup_same_wake "$wake" || return 1
        case "$effects" in
            '') if [ "$idle" = 1 ]; then
                    [ ! -e /tmp/mipns/mute ] && [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ]
                    return $?
                fi
                idle=1 ;;
            11) idle=0 ;;
            *) return 1 ;;
        esac
        attempt=$((attempt+1))
    done
    return 1
}
# A wake during playback belongs to a different dialog. Never cancel its
# effects. Unlike initial acquisition, this wait lasts only as long as audio.
full_playback_led_wait_release() {
    local dir=$1 idle=0
    while [ -e "$dir/playing" ] && [ ! -e "$dir/stop" ]; do
        sleep 0.22
        [ ! -e "$dir/stop" ] || return 1
        if full_playback_led_idle; then
            # Require two quiet samples: the driver may still be clearing
            # the last frame, or transitioning from listening to speaking.
            if [ "$idle" = 1 ]; then
                [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] && [ ! -e "$dir/stop" ]
                return $?
            fi
            idle=1
        else
            idle=0
        fi
    done
    return 1
}
full_playback_led_stop() {
    local marker="$RUN/playback-led.active"
    if [ ! -e "$marker" ] && [ ! -L "$marker" ]; then return 0; fi
    full_private_file "$marker" || return 1
    # Leave a native effect untouched, including when ownership is unknown.
    if full_playback_led_idle; then full_playback_led_rgb 0 || return 1; fi
    rm "$marker"
}
full_followup_same_wake() {
    local current=""
    if [ -f /tmp/native_followup/physical-wake ]; then
        IFS= read -r current < /tmp/native_followup/physical-wake || return 1
    fi
    [ "$current" = "$1" ]
}
# Dialog.Finish can precede the last frame of the native reply. A new
# wake, a busy ring or an unreadable state keeps the microphone native.
full_parallel_control_done() {
    local finished=""
    [ -n "$1" ] && [ -f /tmp/native_followup/parallel-done ] &&
        IFS= read -r finished < /tmp/native_followup/parallel-done || return 1
    [ "$finished" = "$1" ] && full_followup_same_wake "$1" &&
        full_playback_led_idle || return 1
    sleep 0.22
    full_playback_led_idle && [ ! -e /tmp/mipns/mute ] &&
        [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] && full_followup_same_wake "$1"
}
# Native think (2) and ready (11) can be queued just as listen returns.
# The server may remove both without drawing a frame, leaving the last
# direct RGB write visible. Retain ownership until we can actually clear it.
full_followup_led_finish() {
    local wake=$1 seq=$2 marker="$RUN/playback-led.active"
    local effect effects reason=handoff tries=0 failures=0
    full_private_file "$marker" || return 1
    while :; do
        full_followup_same_wake "$wake" && [ ! -e /tmp/mipns/mute ] || { reason=handoff; break; }
        effects=$(full_playback_led_effects) || {
            failures=$((failures+1))
            reason=unknown
            [ "$failures" -lt 2 ] || break
            sleep 0.08
            continue
        }
        case "$effects" in
            '')
                full_followup_same_wake "$wake" && [ ! -e /tmp/mipns/mute ] || { reason=handoff; break; }
                full_playback_led_rgb 0 || { log "[LX06-LED] followup clear failed sequence=$seq"; return 1; }
                reason=cleared
                break ;;
            *)
                for effect in $effects; do
                    case "$effect" in 2|11) ;; *) reason=native; break 2 ;; esac
                done
                reason=native
                tries=$((tries+1))
                [ "$tries" -lt 14 ] || break
                sleep 0.08 ;;
        esac
    done
    rm "$marker" || return 1
    log "[LX06-LED] followup $reason sequence=$seq retries=$tries monotonic_ms=$(monotonic_ms)"
}
# Only the software wake for our live ASR request may replace listen blue.
# A physical wake, other effects, mute and unknown status all take priority.
full_followup_led() {
    local listener=$1 wake=$2 state effects seq="" current marker="$RUN/playback-led.active"
    local claimed=0 refresh=2 attempt=0
    [ "$(cat /tmp/silent.flag 2>/dev/null)" = 0 ] || return 0
    while kill -0 "$listener" 2>/dev/null && full_followup_same_wake "$wake" && [ ! -e /tmp/mipns/mute ]; do
        state=$("$NATIVE_ASR_CTL" status 2>/dev/null) || break
        case "$state" in
            # Native phases TRIGGERED, PREPARED, BOUND. Never paint a
            # pending request, a completed transcription or a handoff.
            *" phase="[234]" sequence="*" final=0 finished=0") ;;
            *" phase="[01]" "*)
                [ -z "$seq" ] && [ "$attempt" -lt 25 ] || break
                attempt=$((attempt+1)); sleep 0.04; continue ;;
            *) break ;;
        esac
        current=${state#* sequence=}; current=${current%% *}
        [ -n "$seq" ] || seq=$current
        [ "$seq" = "$current" ] || break
        effects=$(full_playback_led_effects) || break
        case "$effects" in ''|1) ;; *) break ;; esac
        if [ "$claimed" = 0 ]; then
            (umask 077; set -C; : > "$marker") 2>/dev/null || return 0
            claimed=1
        fi
        if [ "$effects" = 1 ]; then
            kill -0 "$listener" 2>/dev/null && full_followup_same_wake "$wake" || break
            ubus -t 1 call led shut '{"L":1}' >/dev/null || break
            sleep 0.04
            full_playback_led_idle || break
            # Redraw once after the driver drains its last native frame.
            refresh=2
        fi
        if [ "$refresh" -gt 0 ]; then
            kill -0 "$listener" 2>/dev/null && full_followup_same_wake "$wake" &&
                [ ! -e /tmp/mipns/mute ] || break
            full_playback_led_rgb 0x00c800 || break
            if [ "$refresh" = 2 ]; then
                log "[LX06-LED] followup green rgb=0,200,0 sequence=$seq monotonic_ms=$(monotonic_ms)"
            fi
            refresh=$((refresh-1))
        fi
        sleep 0.10
    done
    [ "$claimed" = 1 ] || return 0
    full_followup_led_finish "$wake" "$seq"
}
full_package_matches() {
    local payload=$1 tag digest extra package=$DATA
    full_private_file "$FULL/package.id" || return 1
    read -r tag digest extra < "$FULL/package.id" || return 1
    [ "$digest" = "$payload" ] && [ -z "$extra" ] || return 1
    case "$tag" in
        LX06_FULL_PACKAGE_V1) FULL_ROUTE_ONLY=0 ;;
        LX06_ROUTE_PACKAGE_V1) FULL_ROUTE_ONLY=1; package=/tmp/lx06-route-package ;;
        LX06_ROUTE_PERSISTENT_V1) FULL_ROUTE_ONLY=1; package=/data/lx06-route ;;
        *) return 1 ;;
    esac
    if [ "$FULL_ROUTE_ONLY" = 1 ]; then
        full_private_dir "$package" &&
            awk -v p="$package" '$5==p || index($5,p"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo || return 1
    fi
    full_private_file "$package/payload.sha256" && [ "$(full_hash "$package/payload.sha256")" = "$payload" ]
}
full_owner() {
    local magic boot pid ticks token digest extra
    full_private_dir "$FULL" && full_private_dir "$RUN" || return 1
    full_private_file "$RUN/manager.owner" && [ "$(wc -l < "$RUN/manager.owner")" -eq 1 ] &&
      [ "$(wc -c < "$RUN/manager.owner")" -le 256 ] || return 1
    read -r magic boot pid ticks token digest extra < "$RUN/manager.owner" || return 1
    [ "$magic" = LX06_FULL_MANAGER_V1 ] && [ -z "$extra" ] &&
      [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] || return 1
    case "$pid:$ticks" in ''|:*|*:|*[!0-9:]*) return 1;; esac
    [ "$pid" -gt 1 ] && [ "$ticks" = "$(full_ticks "$pid")" ] &&
      [ "${#token}" = 32 ] && [ "${#digest}" = 64 ] || return 1
    case "$token$digest" in *[!0-9a-f]*) return 1;; esac
    [ "$digest" = "$(full_hash "$R/manifest.sha256")" ] || return 1
    awk '{sub(/^.*\) /, ""); if($1=="Z" || $1=="X")exit 1}' "/proc/$pid/stat" || return 1
    FULL_MANAGER_PID=$pid; FULL_TOKEN=$token
}
full_publish_identity() {
    [ "$#" = 1 ] || return 1
    local payload=$1 magic boot pid ticks token digest extra
    [ "$FULL_STRONG_IDENTITY_PID" = "$$" ] &&
      [ "$FULL_STRONG_IDENTITY_BOOT" = "$(cat /proc/sys/kernel/random/boot_id)" ] && full_owner || return 1
    [ "$FULL_MANAGER_PID" = "$$" ] && full_package_matches "$payload" || return 1
    read -r magic boot pid ticks token digest extra < "$RUN/manager.owner" || return 1
    [ ! -e "$RUN/identity.proof" ] && [ ! -L "$RUN/identity.proof" ] || return 1
    (umask 077; set -C; printf 'LX06_FULL_IDENTITY_V1 %s %s %s %s %s %s LX06 1.94.14 3 boot0\n' \
        "$boot" "$pid" "$ticks" "$token" "$digest" "$payload" > "$RUN/identity.proof") || return 1
    full_session_identity
}
full_session_identity() {
    local magic boot pid ticks token digest payload model rom board slot extra
    full_platform_identity && full_owner || return 1
    [ ! -L /tmp ] && [ ! -L /data ] && full_private_dir "$R" && full_private_dir "$DATA" || return 1
    awk -v p="$FULL" -v d="$DATA" '$5==p || index($5,p"/")==1 || $5==d || index($5,d"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo || return 1
    full_private_file "$RUN/identity.proof" && full_private_file "$R/manifest.sha256" || return 1
    [ "$(wc -l < "$RUN/identity.proof")" -eq 1 ] &&
      [ "$(wc -c < "$RUN/identity.proof")" -le 512 ] || return 1
    read -r magic boot pid ticks token digest payload model rom board slot extra < "$RUN/identity.proof" || return 1
    [ "$magic" = LX06_FULL_IDENTITY_V1 ] && [ -z "$extra" ] &&
      [ "$model:$rom:$board:$slot" = LX06:1.94.14:3:boot0 ] &&
      [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] &&
      [ "$pid" = "$FULL_MANAGER_PID" ] && [ "$token" = "$FULL_TOKEN" ] &&
      [ "$(cat "$RUN/manager.owner")" = "LX06_FULL_MANAGER_V1 $boot $pid $ticks $token $digest" ] || return 1
    [ "${#payload}" = 64 ] || return 1
    case "$payload" in *[!0-9a-f]*) return 1;; esac
    [ "$digest" = "$(full_hash "$R/manifest.sha256")" ] && full_package_matches "$payload"
}
full_authorized() {
    local name expected=json_abi
    full_session_identity || return 1
    [ "$FULL_ROUTE_ONLY" = 1 ] || expected="$expected callback_registration pcm_frames"
    for name in $expected; do
        [ "$(jsonfilter -i "$R/capabilities.json" -e "@.verified.$name")" = true ] || return 1
    done
    [ "$(jsonfilter -i "$R/capabilities.json" -e '@.native_library_sha256')" = "$(full_hash "$R/native_asr.so")" ]
}
full_resource_number() {
    case "$1" in ''|*[!0-9]*) return 1;; esac
    [ "${#1}" -le 15 ]
}
full_resource_uptime() {
    local whole fraction
    case "$1" in *.*) whole=${1%%.*}; fraction=${1#*.};; *) return 1;; esac
    [ "${#1}" -le 31 ] && full_resource_number "$whole" && full_resource_number "$fraction"
}
full_resource_ok() {
    local memory_values space_rows value extra up idle
    # Reset before every read; a failed read cannot reuse the previous sample.
    FULL_RESOURCE_SAMPLED=0
    FULL_RESOURCE_AVAILABLE_KIB=unknown; FULL_RESOURCE_FREE_KIB=unknown
    FULL_RESOURCE_DATA_KIB=unknown; FULL_RESOURCE_UPTIME_S=unknown
    FULL_RESOURCE_MEMORY_READ=invalid; FULL_RESOURCE_DATA_READ=invalid; FULL_RESOURCE_UPTIME_READ=invalid
    FULL_RESOURCE_FAILURES=0
    if read -r up idle extra < /proc/uptime && [ -n "$idle" ] && [ -z "$extra" ] && full_resource_uptime "$up"; then
        FULL_RESOURCE_UPTIME_S=$up; FULL_RESOURCE_UPTIME_READ=ok
    fi
    # One meminfo read supplies both values used by this exact decision.
    if memory_values=$(awk '/^MemAvailable:/{a=$2;na++} /^MemFree:/{f=$2;nf++}
        END {print (na==1 && a~/^[0-9]+$/ && length(a)<=15 ? a : "unknown"),
                   (nf==1 && f~/^[0-9]+$/ && length(f)<=15 ? f : "unknown")}' /proc/meminfo 2>/dev/null); then
        read -r FULL_RESOURCE_AVAILABLE_KIB FULL_RESOURCE_FREE_KIB extra <<EOF
$memory_values
EOF
        if [ -n "$extra" ]; then FULL_RESOURCE_AVAILABLE_KIB=unknown; FULL_RESOURCE_FREE_KIB=unknown; fi
    fi
    if full_resource_number "$FULL_RESOURCE_AVAILABLE_KIB" && full_resource_number "$FULL_RESOURCE_FREE_KIB"; then
        FULL_RESOURCE_MEMORY_READ=ok
    else FULL_RESOURCE_FAILURES=$((FULL_RESOURCE_FAILURES+8)); fi
    if ! full_resource_number "$FULL_RESOURCE_AVAILABLE_KIB"; then FULL_RESOURCE_AVAILABLE_KIB=unknown
    elif [ "$FULL_RESOURCE_AVAILABLE_KIB" -lt 12288 ]; then FULL_RESOURCE_FAILURES=$((FULL_RESOURCE_FAILURES+1)); fi
    if ! full_resource_number "$FULL_RESOURCE_FREE_KIB"; then FULL_RESOURCE_FREE_KIB=unknown
    elif [ "${FULL_ROUTE_ONLY:-0}" = 0 ] && [ "$FULL_RESOURCE_FREE_KIB" -lt 4096 ]; then
        FULL_RESOURCE_FAILURES=$((FULL_RESOURCE_FAILURES+2))
    fi
    if space_rows=$(df -k /data 2>/dev/null); then
        value=$(printf '%s\n' "$space_rows" | awk 'NR==2{print $4}')
        if full_resource_number "$value"; then
            FULL_RESOURCE_DATA_KIB=$value; FULL_RESOURCE_DATA_READ=ok
        fi
    fi
    # Data space (including an unavailable reading) is observation only.
    # Historical failure bits 4/16 are retired; actual file I/O still must succeed.
    # Uptime is diagnostic only: unavailable time does not change resource gates.
    FULL_RESOURCE_SAMPLED=1
    [ "$FULL_RESOURCE_FAILURES" -eq 0 ]
}

full_cache_release() {
    # This exact root-only helper was target-tested. The active generation and
    # core manifest authorize this call; no cached PID/token grants permission.
    full_session_identity && full_private_file "$DATA/cache_release" -rwx------ || return 1
    [ "$(full_hash "$DATA/cache_release")" = 895b024c3fef4c288d6271f158fcd9fcbc2aae1435619ae23602936f31d2faa4 ] || return 1
    timeout -t 3 "$DATA/cache_release"
}
full_protocol_owned() {
    full_private_dir "$1" && full_private_file "$1/full-owner" &&
      [ "$(cat "$1/full-owner" 2>/dev/null)" = "LX06_FULL_PROTOCOL_V1 $(full_hash "$R/manifest.sha256")" ]
}
full_model_device() {
    local model=/tmp/xiaomi_neural_shadow dev
    full_protocol_owned "$model" || return 1
    dev=$(awk -v p="$model" '$2==p{n++;opts=","$4",";if($3=="squashfs" && opts~/,ro,/ && opts~/,nosuid,/ && opts~/,nodev,/ && opts!~/,noexec,/)dev=$1} END{if(n==1 && dev!="")print dev;else exit 1}' /proc/mounts) || return 1
    case "$dev" in /dev/loop*) case "${dev#/dev/loop}" in ''|*[!0-9]*) return 1;; esac;; *) return 1;; esac
    awk -v p="$model/" 'index($5,p)==1{bad=1} END{exit bad}' /proc/self/mountinfo || return 1
    [ "$(cat /sys/class/block/${dev##*/}/loop/backing_file)" = "$DATA/model.squashfs" ] &&
      [ "$(cat /sys/class/block/${dev##*/}/loop/autoclear)" = 1 ] || return 1
    printf '%s\n' "$dev"
}
full_model_owned() {
    local magic boot token dev digest extra current expected
    full_session_identity && full_private_file "$RUN/model.mount" || return 1
    [ "$(wc -l < "$RUN/model.mount")" -eq 1 ] && [ "$(wc -c < "$RUN/model.mount")" -le 256 ] || return 1
    read -r magic boot token dev digest extra < "$RUN/model.mount" || return 1
    expected=$(awk '$2=="model.squashfs"{print $1}' "$DATA/payload.sha256")
    [ "$magic" = LX06_MODEL_MOUNT_V1 ] && [ "$boot" = "$(cat /proc/sys/kernel/random/boot_id)" ] &&
      [ "$token" = "$FULL_TOKEN" ] && [ -z "$extra" ] && [ "${#digest}" = 64 ] && [ "$digest" = "$expected" ] || return 1
    current=$(full_model_device) && [ "$current" = "$dev" ]
}
