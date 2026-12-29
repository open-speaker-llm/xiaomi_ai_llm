# 在音箱端运行。包含工具包原有的机型、目录和启动器检查。
set +x
set -eu
umask 077
ulimit -c 0
if [ "$1" = inspect ] && [ ! -e /data/lx06-voice ] && [ ! -L /data/lx06-voice ]; then
    sh ./stock.sh >/dev/null
    echo 'NEW NONE EMPTY NONE -'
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
    @VOICE@) entry=VOICE ;;
    *) exit 41 ;;
esac
stage=NONE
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
fi
if [ "$stage" = STAGED ]; then
    [ "$account" = BOUND ] && [ "$(digest "$V/boot.before")" = @INITIAL@ ] &&
        [ "$(digest "$V/boot.voice")" = @VOICE@ ] || exit 45
fi
[ "$entry" != VOICE ] || [ "$stage" = STAGED ] || exit 45

@MODELS@
secret "$F/models" && [ "$(wc -c <"$F/models")" -le 6 ] &&
    models=$(cat "$F/models") && valid_models "$models" &&
    [ "$(wc -c <"$F/models")" -eq "${#models}" ] || exit 46
selected 6 || [ "$account:$stage" = EMPTY:NONE ] || exit 46
need=READY
for number in 1 2 3 4 5; do
    model_info "$number"
    if ! selected "$number"; then
        absent "$dest" || exit 46
    elif absent "$dest"; then
        [ "$entry:$stage:$account" = BASE:NONE:EMPTY ] || exit 46
        if [ "$need" = READY ]; then need=$model; fi
    else
        secret "$dest" || exit 46
    fi
done
if [ "$need:$entry" = READY:BASE ] &&
    ! sh "$O/manager.sh" status 2>/dev/null | grep -qx FULL_READY; then need=START; fi
if [ "$1" = inspect ]; then
    echo "$entry $stage $account $need $models"
    exit 0
fi
entry_hash=$(digest "$S")
[ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] && idle || exit 47
exec 8<"$M"
flock -n 8 && idle && [ "$(digest "$S")" = "$entry_hash" ] || exit 48
replace=no
if [ "$1" = REPLACE ]; then
    # 仅限本次安装选中的密钥。配对后更换 SDK 令牌会使账号刷新失效。
    model_info "$2" && selected "$2" && secret "$dest" || exit 51
    if [ "$2" = 6 ]; then
        [ "$account" = TOKEN ] && absent "$D/pairing.json" && absent "$D/identity.json" || exit 51
        exec 9<"$D"
        flock -n 9 || exit 51
    fi
    replace=yes
else
    [ "$entry:$stage:$need" = "BASE:NONE:$1" ] &&
        absent /tmp/lx06-route-package && absent /tmp/lx06-full || exit 47
    if [ "$1" = START ]; then
        [ ! -e /tmp/mipns/mute ] || exit 49
        sh "$O/manager.sh" start 8<&- || exit 49
        i=0
        until sh "$O/manager.sh" status 2>/dev/null | grep -qx FULL_READY; do
            i=$((i+1))
            [ "$i" -lt 55 ] || exit 49
            sleep 1
        done
        echo FULL_READY
        exit 0
    fi
    for number in 1 2 3 4 5; do
        model_info "$number"
        if [ "$model" = "$1" ]; then break; fi
    done
    [ "$model" = "$1" ] && selected "$number" && absent "$dest" &&
        [ "$account" = EMPTY ] || exit 51
fi

# 同目录临时文件。验证完成前不截断原密钥。不回显内容，也不产生旧密钥副本。
tmp=$(mktemp "$dest.XXXXXX")
trap 'rm -f "$tmp"' EXIT
trap 'exit 130' HUP INT TERM
cat >"$tmp"
secret "$tmp" && [ "$(wc -c <"$tmp")" -le 511 ] &&
    [ "$(wc -l <"$tmp")" -eq 0 ] || exit 52
case "$model" in
    MUSE) [ "$(wc -c <"$tmp")" -eq 48 ] &&
        grep -Eq '^mgst_[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$' "$tmp" || exit 52 ;;
    DOUBAO) [ "$(wc -c <"$tmp")" -ge 8 ] && grep -Eq '^[!-~]+$' "$tmp" || exit 52 ;;
    *) [ "$(wc -c <"$tmp")" -ge 16 ] && [ "$(wc -c <"$tmp")" -le 256 ] &&
        grep -Eq '^[A-Za-z0-9_.-]+$' "$tmp" || exit 52 ;;
esac
idle && [ "$(digest "$S")" = "$entry_hash" ] && secret "$F/models" &&
    [ "$(cat "$F/models")" = "$models" ] || exit 52
if [ "$replace" = yes ]; then
    if [ "$model" = MUSE ]; then
        absent "$D/pairing.json" && absent "$D/identity.json" || exit 52
    fi
    secret "$dest" && mv -f "$tmp" "$dest" || exit 52
else
    absent "$dest" && ln "$tmp" "$dest" || exit 52
    rm "$tmp"
fi
trap - EXIT
sync
secret "$dest" && echo KEY_STORED || exit 53
