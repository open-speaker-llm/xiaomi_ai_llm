# 在音箱端运行。包含工具包原有的机型、目录和启动器检查。
set +x
set -eu
umask 077
ulimit -c 0
if [ "$1" = inspect ] && [ ! -e /data/lx06-voice ] && [ ! -L /data/lx06-voice ]; then
    sh ./stock.sh >/dev/null
    echo 'NEW NONE NONE EMPTY NONE'
    exit 0
fi
@PUBLIC@
F=/data/lx06-full
B=/data/lx06-doubao
private "$F" && private "$B" && (cd "$F" && sha256sum -c "$O/shared.sha256" >/dev/null) || exit 40
secret() {
    [ -f "$1" ] && [ ! -L "$1" ] && [ -s "$1" ] &&
        [ "$(ls -ln "$1" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ]
}
case "$(digest "$S")" in
    @INITIAL@) entry=BASE ;;
    @KEYS@) entry=KEYS ;;
    @VOICE@) entry=VOICE ;;
    *) exit 41 ;;
esac
stage=NONE
key=NONE
account=EMPTY
if ! absent "$V"; then private "$V" || exit 42; stage=STAGED; fi
if ! absent "$D"; then
    private "$D" && secret "$D/sdk_token" || exit 43
    account=TOKEN
    absent "$D/identity.json" || secret "$D/identity.json" || exit 43
    if ! absent "$D/pairing.json"; then
        secret "$D/pairing.json" && secret "$D/identity.json" || exit 43
        account=BOUND
    fi
    if ! absent "$D/lx06-muse"; then
        [ "$(digest "$D/lx06-muse")" = @KEYPIN@ ] || exit 44
        key=PRESENT
    fi
fi
if [ "$entry" != BASE ]; then
    [ "$key" = PRESENT ] && [ "$account" = BOUND ] &&
        [ "$(digest "$D/boot.before-muse")" = @INITIAL@ ] &&
        [ "$(digest "$D/standby.sh")" = @STANDBY@ ] || exit 45
fi
[ "$entry" != VOICE ] || [ "$stage" = STAGED ] || exit 45

need=READY
if [ "$entry" = BASE ]; then
    if absent "$F/api_key"; then need=DEEPSEEK
    elif absent "$B/voice.key"; then need=DOUBAO
    else
        secret "$F/api_key" && secret "$B/voice.key" || exit 46
        if ! sh "$O/manager.sh" status 2>/dev/null | grep -qx FULL_READY; then need=START; fi
    fi
fi
if [ "$1" = inspect ]; then
    echo "$entry $stage $key $account $need"
    exit 0
fi
[ "$entry" = BASE ] && [ "$stage" = NONE ] && [ "$need" = "$1" ] &&
    [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
    idle && absent /tmp/lx06-route-package && absent /tmp/lx06-full || exit 47
exec 8<"$M"
flock -n 8 && idle && [ "$(digest "$S")" = @INITIAL@ ] || exit 48
case "$1" in
    DEEPSEEK) dest=$F/api_key ;;
    DOUBAO) dest=$B/voice.key ;;
    START)
        [ ! -e /tmp/mipns/mute ] || exit 49
        sh "$O/manager.sh" start 8<&- || exit 49
        i=0
        until sh "$O/manager.sh" status 2>/dev/null | grep -qx FULL_READY; do
            i=$((i+1))
            [ "$i" -lt 55 ] || exit 49
            sleep 1
        done
        echo FULL_READY
        exit 0 ;;
    *) exit 50 ;;
esac
absent "$dest" && [ "$account" = EMPTY ] || exit 51
tmp=$(mktemp "$dest.XXXXXX")
trap 'rm -f "$tmp"' EXIT
trap 'exit 130' HUP INT TERM
cat >"$tmp"
secret "$tmp" && [ "$(wc -c <"$tmp")" -le 512 ] && absent "$dest" || exit 52
ln "$tmp" "$dest"
rm "$tmp"
trap - EXIT
sync
secret "$dest" && echo KEY_STORED || exit 53
