#!/bin/sh
# LX06-only loader. The S12A manager is unchanged.
set -u
. /tmp/lx06-full/runtime/common.sh
PNS=/etc/init.d/pns
AIVS=/etc/init.d/mico_aivs_lab
DIR=/tmp/native_followup
SO=$R/native_asr.so
TAG=LX06_FULL_NATIVE_V1
hash_is() { [ "$(full_hash "$1")" = "$2" ]; }
mounted() { awk -v p="$1" '$2==p{n++} END{exit n==0}' /proc/mounts; }
owned() {
    local source
    case "$1" in "$PNS") source=$DIR/pns;; "$AIVS") source=$DIR/aivs;; *) return 1;; esac
    full_protocol_owned "$DIR" && mounted "$1" && [ ! -L "$source" ] &&
      grep -q "# $TAG" "$1" && cmp -s "$source" "$1" &&
      [ "$(ls -i "$source" | awk '{print $1}')" = "$(ls -i "$1" | awk '{print $1}')" ]
}
firmware() {
    full_session_identity &&
      hash_is /usr/bin/mipns-xiaomi 45d5f4d42da1b701e58f8a4b7d9542938f1ddb0af9999852f07523ac16d006c7 &&
      hash_is /usr/bin/mico_aivs_lab e7d03a1ddc5cd95caabfe6b87b0114236d2f54de07fd66b4e1f738252132f606 &&
      hash_is /usr/lib/libxaudio_engine.so ae3f7ca5502f74eb88d2001253cb0c3cd4fdb9d6e860c902b44964f0aa2dc65c &&
      hash_is /usr/lib/libmdspeech.so d8b48a1fc0f5032cae47801ff2e265dfddef2e7e50e870b64e48aeff64cc2e4a &&
      hash_is /usr/lib/libaivs_sdk.so 6ba3668e9fc39d5580bfd0ee79bee1b54e1f6ee76a13dee805a3c945e4a5eb45 &&
      hash_is /usr/lib/libaivs-message-util.so c0fc1b551e20962e6dceeb4b1a24b3d8a454e19bec8fd692f2229241691a0c31
}
needs_pns() {
    [ "$FULL_ROUTE_ONLY" = 0 ] || [ "$(jsonfilter -i "$R/capabilities.json" -e '@.native_followup')" = true ]
}
healthy() {
    local name pid
    full_session_identity || return 1
    if ! needs_pns; then
        owned "$AIVS" && ! mounted "$PNS" || return 1
        pid=$(pidof mico_aivs_lab)
        case "$pid" in ''|*[!0-9]*) return 1;; esac
        grep -Fq "$SO" /proc/$pid/maps && grep -q " pid=$pid ready role=2$" "$DIR/events.log" &&
            grep -q '^state: RUNNING$' /proc/asound/card0/pcm3c/sub0/status
        return $?
    fi
    owned "$PNS" && owned "$AIVS" || return 1
    for name in mipns-xiaomi mico_aivs_lab; do
        pid=$(pidof "$name")
        case "$pid" in ''|*' '*|*[!0-9]*) return 1;; esac
        grep -Fq "$SO" /proc/$pid/maps || return 1
    done
    grep -q '^state: RUNNING$' /proc/asound/card0/pcm3c/sub0/status && "$R/native_asr_ctl" status
}
stop_native() {
    local p pid touched=0 n=0 restart_rc=0 overlays services daemons
    firmware || return 1
    overlays="$PNS $AIVS"; services="$AIVS $PNS"; daemons='mipns-xiaomi mico_aivs_lab'
    if ! needs_pns; then overlays=$AIVS; services=$AIVS; daemons=mico_aivs_lab; fi
    for p in $overlays; do
        if mounted "$p" && ! owned "$p"; then echo FOREIGN_NATIVE_OVERLAY; return 1; fi
    done
    for p in $overlays; do
        if owned "$p"; then umount "$p" || return 1; touched=1; fi
    done
    for p in $daemons; do
        pid=$(pidof "$p")
        case "$pid" in ''|*' '*|*[!0-9]*) continue;; esac
        if grep -Fq "$SO" /proc/$pid/maps; then touched=1; fi
    done
    hash_is "$PNS" 911e6326b7862f832fc037e04eb2236b1ed38968b417647ae00cbdad0052d0ac &&
      hash_is "$AIVS" cc17eb3e7b4981098aa145c88804be57dbd931fb0cf7dd9ea19fafd7a432c819 || return 1
    if [ "$touched" = 1 ]; then
        for p in $services; do "$p" restart || restart_rc=1; done
    fi
    while [ "$n" -lt 30 ]; do
        local ok=1
        for p in $daemons; do
            pid=$(pidof "$p")
            case "$pid" in ''|*' '*|*[!0-9]*) ok=0; continue;; esac
            if grep -Fq "$SO" /proc/$pid/maps; then ok=0; fi
        done
        if [ "$ok" = 1 ] && grep -q '^state: RUNNING$' /proc/asound/card0/pcm3c/sub0/status; then
            [ "$restart_rc" = 0 ] || { echo NATIVE_RESTART_COMMAND_FAILED; return 1; }
            echo NATIVE_RESTORED; return 0
        fi
        n=$((n+1)); sleep 1
    done
    return 1
}
start_native() {
    local n=0 pns_required=0
    full_authorized && full_resource_ok && firmware && full_protocol_owned "$DIR" || return 1
    healthy >/dev/null 2>&1 && return 0
    mounted "$PNS" && return 1
    mounted "$AIVS" && return 1
    hash_is "$PNS" 911e6326b7862f832fc037e04eb2236b1ed38968b417647ae00cbdad0052d0ac &&
      hash_is "$AIVS" cc17eb3e7b4981098aa145c88804be57dbd931fb0cf7dd9ea19fafd7a432c819 || return 1
    if needs_pns; then
        pns_required=1
        amixer -c 0 sget 'Loopback Enable' | grep -q "Item0: 'Enable'" || return 1
        [ ! -e "$DIR/state" ] && [ ! -L "$DIR/state" ] || return 1
        "$R/native_asr_ctl" init || return 1
        awk -v tag="$TAG" -v so="$SO" '{print} /^_start_mipns_xiaomi\(\)/{armed=1}
          armed && /^[[:space:]]*procd_open_instance[[:space:]]*$/ {print "    # "tag;print "    procd_set_param env LD_PRELOAD="so;armed=0;n++} END{if(n!=1)exit 1}' "$PNS" > "$DIR/pns" || return 1
        sh -n "$DIR/pns" && chmod 700 "$DIR/pns" || return 1
    fi
    awk -v tag="$TAG" -v so="$SO" '{print}
      /^[[:space:]]*procd_open_instance[[:space:]]*$/ {print "    # "tag;print "    procd_set_param env LD_PRELOAD="so;n++} END{if(n!=1)exit 1}' "$AIVS" > "$DIR/aivs" || return 1
    sh -n "$DIR/aivs" && chmod 700 "$DIR/aivs" || return 1
    if mount --bind "$DIR/aivs" "$AIVS" &&
       { [ "$pns_required" = 0 ] || mount --bind "$DIR/pns" "$PNS"; } &&
       "$AIVS" restart && { [ "$pns_required" = 0 ] || "$PNS" restart; }; then
        while [ "$n" -lt 30 ]; do
            if healthy >/dev/null 2>&1; then echo NATIVE_READY; return 0; fi
            n=$((n+1)); sleep 1
        done
    fi
    stop_native
    return 1
}
case "${1:-status}" in start) start_native;; stop) stop_native;; status) healthy;; *) exit 2;; esac
