# @legacy
# 装载已验证的语音程序。公共校验、锁、按键交接和原版恢复函数由 deploy.py 加入。
# @public
# 公开版直接从豆包切换到全双工。停用或切换失败时恢复豆包。
# @end
V=/data/lx06-muse-voice-v@RELEASE@
# @legacy
PREV=/data/lx06-muse-voice-v4
# @end
S=$M/ssh-start.sh
T=/tmp/lx06-muse-switch
XZ=/data/lx06-full/xzdec
ON=$V/boot.voice
OFF=$V/boot.before
BOOT_SHA=${2:-}
installation() {
    private "$V" && hash_is "$OFF" @BOOT@ && hash_is "$V/voice.tar.xz" @PACK@ &&
        hash_is "$XZ" @XZ@ && private "$M" && private "$D" &&
# @legacy
        package "$O" @OLD_INSTALL@ && hash_is "$D/standby.sh" @KEYS@ &&
        hash_is "$D/lx06-muse" @ORIGINAL@ && hash_is "$D/enabled" @ENABLED@
# @public
        package "$O" @OLD_INSTALL@ && absent "$K" && ! pidof lx06-muse >/dev/null
# @end
}
base() { installation; }
account() {
    local f
    absent "$D/rejected.json" && absent "$D/.refresh-in-progress" || return 1
    for f in identity.json pairing.json sdk_token; do
        [ -f "$D/$f" ] && [ ! -L "$D/$f" ] && [ -s "$D/$f" ] &&
            [ "$(ls -ln "$D/$f" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ] || return 1
    done
}
unpack() {
    local dest=$1
    installation && [ "$(df -k /tmp | awk 'END{print $4}')" -gt 12000 ] &&
        absent "$dest" && mkdir -m 700 "$dest" || return 1
    "$XZ" "$V/voice.tar.xz" >/dev/null &&
        "$XZ" "$V/voice.tar.xz" | tar -xf - -C "$dest" || return 1
    private "$dest" && preview "$dest" && absent "$dest/dialogue.enabled" &&
        [ -x "$dest/lx06-muse-dialogue" ] && [ -x "$dest/doubao-voice" ] &&
        sh -n "$dest/manager.sh"
}
audit() {
    installation && preview "$N" && ready "$N" "$TRIAL" &&
        [ "$(cat "$R/run/ready")" = "@NEW_PAYLOAD@" ] &&
        (cd "$R/runtime" && sha256sum -c manifest.sha256 >/dev/null) &&
# @legacy
        ! pidof lx06-muse >/dev/null &&
        ! sh "$D/standby.sh" status 8<&- | grep -qx STANDBY_RUNNING
# @public
        absent "$K" && ! pidof lx06-muse >/dev/null
# @end
}
online() {
    audit && hash_is "$FLAG" @FLAG@ && account && note VOICE_STANDBY_READY
}
arm() {
    audit && idle && native_audio && account && absent "$FLAG" &&
        timeout -t 8 "$N/lx06-muse-dialogue" inspect 8<&- </dev/null &&
        idle && (set -C; printf 'LX06_MUSE_DIALOGUE_V1\n' >"$FLAG") &&
        hash_is "$FLAG" @FLAG@
}
# 使用与原启动管理器相同的两次采样判定。开机静音时等到用户解除静音。
stock_ready() {
    local attempt=0 pns aivs ptr pair= prior=
    while [ "$attempt" -lt 45 ]; do
        if [ -e /tmp/mipns/mute ]; then
            [ "$1" = boot ] || return 1
            pair=; attempt=0; sleep 2; continue
        fi
        pns=$(pidof mipns-xiaomi); aivs=$(pidof mico_aivs_lab); ptr=
        case "$pns:$aivs" in
            *[!0-9:]*|:*|*:) ;;
            *) ptr=$(awk -v p="$pns" '$1=="state:"&&$2=="RUNNING"{run=1}
                   $1=="owner_pid"&&$3==p{owner=1}
                   $1=="appl_ptr"&&$3~/^[0-9]+$/{v=$3}
                   END{if(run&&owner)print v}' /proc/asound/card0/pcm3c/sub0/status 2>/dev/null) ;;
        esac
        if [ -n "$ptr" ] && [ -n "$prior" ] && [ "$ptr" != "$prior" ] &&
            [ "$pair" = "$pns:$aivs" ] && native_audio && idle &&
            awk '/MemAvailable:/{ok=$2>=35000}END{exit !ok}' /proc/meminfo; then return 0; fi
        prior=$ptr; pair=$pns:$aivs; attempt=$((attempt+1)); sleep 2
    done
    return 1
}
start_runtime() {
    local since
    package "$N" "$1" && { absent "$R" || clean "$TRIAL"; } || return 1
    since=$(now)
    if ! sh "$N/manager.sh" start 8<&- || ! wait_ready "$N" "$TRIAL"; then
        env_alloc_failed "$since" && { absent "$R" || clean "$TRIAL"; } &&
            idle && installation && package "$N" "$1" && compact_once || return 1
        note VOICE_RETRY_AFTER_COMPACTION
        sh "$N/manager.sh" start 8<&- && wait_ready "$N" "$TRIAL" || return 1
    fi
    ready "$N" "$TRIAL"
}
start_voice() {
    absent "$R" && private "$T" && unpack "$T/new" && absent "$N" &&
        mv "$T/new" "$N" && stock_ready "$1" && start_runtime @NEW_INSTALL@ && arm
}
replace_boot() {
    local src=$1 expect=$2 target=$3 tmp
    hash_is "$S" "$expect" && hash_is "$src" "$target" && sh -n "$src" || return 1
    tmp=$(mktemp "$M/.voice-boot.XXXXXX") || return 1
    if cp "$src" "$tmp" && chmod 700 "$tmp" && hash_is "$tmp" "$target" &&
        sync && hash_is "$S" "$expect" && mv -f "$tmp" "$S"; then
        sync
        hash_is "$S" "$target"
        return $?
    fi
    rm -f "$tmp"
    return 1
}
remove_stopped() {
    local dir=$1 id=$2
    private "$dir" && [ "$(cat "$dir/package.id")" = "$id" ] &&
        grep -qx RESTORED "$dir/stopped" && absent "$dir/manager.lock" &&
        absent "$dir/run/manager.owner" && absent "$dir/run/auth.headers" &&
        awk -v p="$dir" '$5==p || index($5,p"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo ||
        return 1
    rm -rf "$dir"
}
restore_original() {
    # 若未提交新开机入口，原启动文件始终有效。只处理可证明归属的运行目录。
    local since
    installation || return 61
    if private "$N"; then
        preview "$N" && disarm && wait_free || return 62
    fi
    if owns "$TRIAL"; then
        if ! clean "$TRIAL"; then
            preview "$N" && sh "$N/manager.sh" stop 8<&- || return 63
        fi
        clean "$TRIAL" && absent "$T/finished" && mv "$R" "$T/finished" || return 64
    fi
    if private "$T/stable"; then
        absent "$R" && mv "$T/stable" "$R" || return 65
    fi
    if private "$N"; then
        absent "$T/new" && preview "$N" && mv "$N" "$T/new" || return 66
    fi
    if ! ready "$O" "$STABLE"; then
        if absent "$R"; then
            since=$(now)
            if ! sh "$O/manager.sh" start 8<&- || ! wait_ready "$O" "$STABLE"; then
                env_alloc_failed "$since" && absent "$R" && compact_once &&
                    sh "$O/manager.sh" start 8<&- && wait_ready "$O" "$STABLE" || return 67
            fi
        else
            start_stable || return 68
        fi
    fi
# @legacy
    launch_keys && ready "$O" "$STABLE" || return 69
# @public
    ready "$O" "$STABLE" || return 69
# @end
    note ORIGINAL_READY
}
tidy() {
    if private "$T/stable"; then remove_stopped "$T/stable" "$STABLE" || return 1; fi
    if private "$T/finished"; then remove_stopped "$T/finished" "$TRIAL" || return 1; fi
    if private "$T/new"; then
        preview "$T/new" && absent "$T/new/dialogue.enabled" && rm -rf "$T/new" || return 1
    fi
    rmdir "$T"
}
recover_on_error() {
    local rc=$? back=0
    trap - EXIT
    trap ':' TERM INT
    note "VOICE_START_FAILED_$rc"
    if [ "$ACTION" = install ] && hash_is "$S" "$BOOT_SHA"; then
        replace_boot "$OFF" "$BOOT_SHA" @BOOT@ || note BOOT_RECOVERY_FAILED
    fi
    restore_original || back=$?
    if [ "$back" != 0 ]; then note "RECOVERY_FAILED_$back"; else tidy || note CHECK_TEMPORARY; fi
    exit "$rc"
}
transition() {
    local action=$1
    installation && account && absent "$T" && absent /tmp/lx06-muse-trial || return 20
    if [ "$action" = install ]; then
        hash_is "$S" @BOOT@ && hash_is "$ON" "$BOOT_SHA" &&
            ready "$O" "$STABLE" && idle && native_audio && absent "$N" &&
# @legacy
            sh "$D/standby.sh" status 8<&- | grep -qx WAITING_FOR_KEYS || return 21
# @public
            absent "$K" && ! pidof lx06-muse >/dev/null || return 21
# @end
    else
        if online; then return 0; fi
        absent "$R" && absent "$N" || return 22
    fi
    mkdir -m 700 "$T" || return 23
    trap recover_on_error EXIT
    trap 'exit 24' TERM INT
    if [ "$action" = install ]; then
# @legacy
        pause_keys && idle && ready "$O" "$STABLE" || return 25
# @public
        installation && idle && ready "$O" "$STABLE" || return 25
# @end
        note SWITCHING
        sh "$O/manager.sh" stop 8<&- && clean "$STABLE" && mv "$R" "$T/stable" || return 26
    fi
    start_voice "$action" && online || return 27
    if [ "$action" = install ]; then
        replace_boot "$ON" @BOOT@ "$BOOT_SHA" || return 28
    fi
    trap - EXIT TERM INT
    note VOICE_COMMITTED
    tidy || note CHECK_TEMPORARY
    return 0
}
rollback() {
    installation && hash_is "$S" "$BOOT_SHA" && idle &&
        absent "$T" && mkdir -m 700 "$T" || return 41
    replace_boot "$OFF" "$BOOT_SHA" @BOOT@ || return 42
    restore_original || return $?
    tidy || note CHECK_TEMPORARY
}
# @legacy
# 闪存中的恢复入口固定为第四版。替换闪存副本时，内存中的现用版本仍在待机。
previous_digest() {
    if hash_is "$1/install.sha256" @LIVE_INSTALL@; then echo @LIVE_INSTALL@; else echo @PREVIOUS_INSTALL@; fi
}
previous_package() {
    package "$1" "$(previous_digest "$1")" && hash_is "$1/payload.sha256" @NEW_PAYLOAD@
}
previous_ready() {
    previous_package "$N" && ready "$N" "$TRIAL" && hash_is "$FLAG" @FLAG@ &&
        hash_is "$S" @PREVIOUS_BOOT@ && hash_is "$PREV/voice.sh" @PREVIOUS_LOADER@ &&
        hash_is "$PREV/voice.tar.xz" @PREVIOUS_PACK@ && private "$PREV"
}
undo_upgrade() {
    local rc=$?
    trap - EXIT
    trap ':' TERM INT
    note "UPGRADE_FAILED_$rc"
    if hash_is "$S" "$BOOT_SHA"; then
        replace_boot "$PREV/boot.voice" "$BOOT_SHA" @PREVIOUS_BOOT@ || exit 81
    fi
    if private "$T/previous"; then
        previous_package "$T/previous" || exit 82
        if private "$N"; then
            preview "$N" && disarm && wait_free || exit 83
            if ! clean "$TRIAL"; then
                sh "$N/manager.sh" stop 8<&- && clean "$TRIAL" || exit 84
            fi
            absent "$T/new" && mv "$N" "$T/new" || exit 85
        fi
        absent "$N" && mv "$T/previous" "$N" || exit 86
    fi
    previous_package "$N" && { ready "$N" "$TRIAL" || start_runtime "$(previous_digest "$N")"; } || exit 87
    if absent "$FLAG"; then
        hash_is "$T/enabled" @FLAG@ && mv "$T/enabled" "$FLAG" || exit 88
    fi
    previous_ready && note VOICE_PREVIOUS_RESTORED || exit 89
    tidy || note CHECK_TEMPORARY
    exit "$rc"
}
upgrade() {
    installation && account && previous_ready && idle && native_audio &&
        hash_is "$ON" "$BOOT_SHA" && hash_is "$PREV/boot.voice" @PREVIOUS_BOOT@ &&
        absent /tmp/lx06-muse-trial && absent "$T" && mkdir -m 700 "$T" || return 70
    unpack "$T/new" || { tidy || note CHECK_TEMPORARY; return 71; }
    if [ "$ACTION" = verify-upgrade ]; then
        tidy && note EXPANSION_VERIFIED || return 72
        return 0
    fi
    trap undo_upgrade EXIT
    trap 'exit 73' TERM INT
    previous_ready && idle && mv "$FLAG" "$T/enabled" && idle || return 74
    note VOICE_UPGRADING
    sh "$N/manager.sh" stop 8<&- && clean "$TRIAL" && mv "$N" "$T/previous" || return 75
    mv "$T/new" "$N" && stock_ready upgrade && start_runtime @NEW_INSTALL@ &&
        arm && online || return 76
    replace_boot "$ON" @PREVIOUS_BOOT@ "$BOOT_SHA" || return 77
    trap - EXIT TERM INT
    note VOICE_COMMITTED
    previous_package "$T/previous" && hash_is "$T/enabled" @FLAG@ &&
        rm -rf "$T/previous" && rm -f "$T/enabled" && rmdir "$T" || note CHECK_TEMPORARY
    return 0
}
# @end
ACTION=$1
private "$M" || exit 1
if [ "$ACTION" = eligible ]; then
# @legacy
    # 查看安装状态，不操作服务。异常时原开机入口继续启动豆包和按键版。
# @public
    # 只检查安装和绑定。失败时，启动入口继续加载豆包。
# @end
    installation && account || exit 1
    exit 0
fi
trap '' HUP
exec 8<"$M"
flock -n 8 || exit 2
case "$ACTION" in
# @legacy
    upgrade|verify-upgrade) upgrade || exit $? ;;
# @end
    install|boot) transition "$ACTION" || exit $? ;;
    rollback) rollback || exit $? ;;
    recover) private "$T" && hash_is "$S" @BOOT@ && restore_original && tidy || exit 49 ;;
    status) online || exit 50 ;;
    verify)
        installation && account && ready "$O" "$STABLE" && idle && native_audio &&
            hash_is "$ON" "$BOOT_SHA" && absent "$T" && mkdir -m 700 "$T" &&
            unpack "$T/new" && tidy && note EXPANSION_VERIFIED || exit 51 ;;
    *) exit 3 ;;
esac
