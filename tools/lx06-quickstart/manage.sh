# 控制文件位于本次连接专用的临时目录。调用前核对清单。
. ./guard.sh
target || exit 60
sample
hook=$(maintenance) || exit 62
valid() { case "$1" in 1|5|6|15|16|56|156) return 0;; *) return 1;; esac; }
selected() { case "$1" in *"$2"*) return 0;; *) return 1;; esac; }
room() { sample; [ "$ram" -ge "$1" ] && [ "$tmp" -ge "$2" ] && [ "$data" -ge "$3" ] || exit 61; }
entry() {
    state=$(sh ./device.sh inspect) || exit 63
    set -- $state
    [ "$#" = 5 ] || exit 63
    kind=$1 stage=$2 account=$3 need=$4 models=$5
    if [ "$kind" != NEW ]; then
        valid "$models" && regular "$Q/selection" -rw------- &&
            cmp -s "$F/models" "$Q/selection" || exit 63
    fi
}
ready() {
    if [ "$kind" = VOICE ]; then
        sh ./voice-status.sh | grep -Eq '^[0-9]+ VOICE_STANDBY_READY$'
    else
        [ "$need" = READY ] && [ "$kind" = BASE ]
    fi
}
switch_voice() {
    job=$(./session "$1") || return 1
    echo "$job" | grep -Eq '^JOB [1-9][0-9]* /tmp/lx06-voice-change\.[A-Za-z0-9]{6}$' || return 1
    pid=$(echo "$job" | cut -d' ' -f2)
    count=0
    while kill -0 "$pid" 2>/dev/null; do
        count=$((count+1))
        [ "$count" -le 120 ] || return 1
        sleep 1
    done
    entry
    ready && [ "$kind" = "$2" ]
}
write_hook() {
    local new expected
    maintenance >/dev/null || return 1
    new=$(mktemp "$M/.voice.XXXXXX") || return 1
    if [ "$1" = on ]; then
        expected=$(render | sha256sum | cut -d' ' -f1)
        render >"$new" || { rm -f "$new"; return 1; }
    else
        expected=$(digest "$Q/maintenance")
        cat "$Q/maintenance" >"$new" || { rm -f "$new"; return 1; }
    fi
    if chmod 700 "$new" && sh -n "$new" && [ "${#expected}" = 64 ] &&
        [ "$(digest "$new")" = "$expected" ] && sync &&
        maintenance >/dev/null && mv -f "$new" "$H"; then
        sync && [ "$(digest "$H")" = "$expected" ] && maintenance >/dev/null
    else
        rm -f "$new"
        return 1
    fi
}
# 换 Key 时必须读到完整的结束符。网络断开导致的半行不能覆盖旧值。
receive_key() {
    local value
    IFS= read -r value && [ -n "$value" ] || exit 66
    printf %s "$value" | sh "$@"
}
start_base() {
    room 35000 12001 1024
    # 已停止的同版管理器会复核 RESTORED 后重用临时目录。
    if absent /tmp/lx06-full && [ "$stage" = NONE ]; then
        ./session start >/dev/null
    else
        # 语音包已暂存且发生冷启动时，V8 的首次 START 会拒绝 STAGED。
        # 只在基础入口和运行目录均已核对的情况下重启同版管理器。
        [ "$kind:$need" = BASE:START ] && absent /tmp/lx06-route-package &&
            absent /tmp/mipns/mute && idle || return 1
        if ! absent /tmp/lx06-full; then
            private /tmp/lx06-full && grep -qx RESTORED /tmp/lx06-full/stopped || return 1
        fi
        sh "$O/manager.sh" start >/dev/null || return 1
        count=0
        until sh "$O/manager.sh" status | grep -qx FULL_READY; do
            count=$((count+1))
            [ "$count" -le 55 ] || return 1
            sleep 1
        done
    fi
}
stop_base() {
    sh "$O/manager.sh" stop >/dev/null &&
        grep -qx RESTORED /tmp/lx06-full/stopped &&
        absent /tmp/lx06-full/manager.lock &&
        absent /tmp/lx06-full/run/manager.owner
}
# 对要移走的目录逐项核对。不删除未知成员或硬链接。
known_dir() {
    local dir=$1 name file
    shift
    absent "$dir" && return 0
    private "$dir" || return 1
    for file in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do
        absent "$file" && continue
        name=${file##*/}
        case "$name" in *[!A-Za-z0-9_.-]*) return 1;; esac
        regular "$file" -rw------- || regular "$file" -rwx------ || return 1
        case " $* " in *" $name "*) ;; *) return 1;; esac
    done
}
known_install() {
    known_dir "$F" core.tar.xz xzdec models api_key &&
        known_dir "$B" voice.key &&
        known_dir "$O" manager.sh core.tar.xz payload.sha256 install.sha256 shared.sha256 doubao-voice &&
        known_dir "$E" boot.sh voice-start.sh &&
        known_dir "$D" sdk_token identity.json pairing.json rejected.json &&
        known_dir "$V" voice.sh boot.before boot.voice voice.tar.xz doubao.xz &&
        known_dir "$Q" maintenance selection active boot-voice.log boot-maintenance.log
}
# 保存被移除的程序与密钥，直到剩余服务通过就绪检查。掉线后可用 recover 撤销。
stash() {
    absent "$1" || { absent "$J/$2" && mv "$1" "$J/$2"; }
}
put_back() {
    absent "$J/$2" || { absent "$1" && mv "$J/$2" "$1"; }
}
rollback() {
    private "$J" && regular "$J/models" -rw------- &&
        valid "$(cat "$J/models")" && idle || exit 64
    if [ -f "$E/voice-start.sh" ] && [ "$(digest "$E/voice-start.sh")" = ce0f0b8657c2fb1c6252d68463bfec45ff82711d3c8d485e83dfd70731a6d043 ]; then
        switch_voice rollback BASE || exit 64
    fi
    if [ -f "$O/manager.sh" ] && regular "$O/manager.sh" -rwx------ &&
        [ "$(digest "$O/manager.sh")" = 1f1b386d5d9ce97a9f235ae0733987a138c3e568f3a1bcf3688c105cc391472e ] &&
        sh "$O/manager.sh" status | grep -qx FULL_READY; then
        stop_base || exit 64
    fi
    for dir in lx06-full lx06-doubao lx06-route lx06-voice lx06-muse lx06-muse-voice-v7; do
        put_back "/data/$dir" "$dir"
    done
    put_back "$F/api_key" api_key
    put_back "$B/voice.key" voice.key
    put_back "$O/doubao-voice" doubao-voice
    put_back "$V/doubao.xz" doubao.xz
    cp "$J/models" "$Q/selection.next"
    mv -f "$Q/selection.next" "$Q/selection"
    cp "$J/models" "$Q/models.next"
    mv -f "$Q/models.next" "$F/models"
    entry
    if [ -f "$Q/active" ]; then
        start_base || exit 64
        if [ -f "$J/voice" ]; then switch_voice install VOICE || exit 64; fi
        write_hook on || exit 64
    fi
    rm -f "$J/voice" "$J/models"
    rmdir "$J"
    sync
    echo ROLLED_BACK
}
remove() {
    local rest= digit
    valid "$1" && known_install && idle || exit 63
    for digit in 1 5 6; do
        if selected "$1" "$digit"; then selected "$models" "$digit" || exit 63
        elif selected "$models" "$digit"; then rest=$rest$digit
        fi
    done
    if [ "$hook" != active ]; then [ -z "$rest" ] || exit 63; fi
    if [ -n "$rest" ]; then room 26001 12001 1100; fi
    mkdir -m 700 "$J"
    cp "$F/models" "$J/models"
    if [ "$kind" = VOICE ]; then : > "$J/voice"; fi
    sync
    if [ "$kind" = VOICE ]; then switch_voice rollback BASE || exit 64; fi
    if [ "$need" = READY ]; then stop_base || exit 64
    elif ! absent /tmp/lx06-full; then
        grep -qx RESTORED /tmp/lx06-full/stopped && absent /tmp/lx06-full/manager.lock || exit 64
    fi
    if [ -z "$rest" ]; then
        write_hook off || exit 64
        for dir in lx06-full lx06-doubao lx06-route lx06-voice lx06-muse lx06-muse-voice-v7; do
            stash "/data/$dir" "$dir"
        done
        cmp -s "$H" "$Q/maintenance" && absent "$E" && absent "$F" || exit 64
        sync
        mv "$Q" /data/.lx06-quick-retired
        rm -rf /data/.lx06-quick-retired
        sync
        echo STOCK
        return
    fi
    if selected "$1" 6; then
        stash "$D" lx06-muse
        stash "$V" lx06-muse-voice-v7
    fi
    if selected "$1" 5; then
        stash "$B/voice.key" voice.key
        stash "$O/doubao-voice" doubao-voice
        if ! selected "$1" 6; then stash "$V/doubao.xz" doubao.xz; fi
    fi
    if selected "$1" 1; then stash "$F/api_key" api_key; fi
    printf %s "$rest" >"$Q/models.next"
    mv -f "$Q/models.next" "$F/models"
    cp "$F/models" "$Q/selection.next"
    mv -f "$Q/selection.next" "$Q/selection"
    sync
    entry
    start_base || exit 64
    if selected "$rest" 6; then switch_voice install VOICE || exit 64; fi
    entry
    ready && [ "$models" = "$rest" ] || exit 64
    cp "$Q/selection" "$Q/active"
    mv "$J" /data/.lx06-quick-retired
    sync
    rm -rf /data/.lx06-quick-retired
    echo "KEPT $rest"
}
if [ "$1" = logs ]; then
    if [ "$hook" = active ] && legacy_voice_hook; then echo LEGACY; fi
    if private "$Q"; then
        for log in "$Q/boot-voice.log" "$Q/boot-maintenance.log"; do
            absent "$log" && continue
            regular "$log" -rw------- && [ "$(wc -c <"$log")" -le 64 ] &&
                awk 'NR==1 && NF==3 && $1=="LX06_BOOT_V1" && $2~/^[0-9]+$/ &&
                     $3~/^(INVALID_SELECTION|BOOT_MISSING|BOOT_MISMATCH|VOICE_EXIT|NOT_READY|MUTED|MAINTENANCE_EXIT)$/ {line=$2" "$3}
                     END {if(NR!=1 || !line) exit 1; print line}' "$log" || exit 63
        done
    fi
    exit 0
fi
absent /data/.lx06-quick-retired || exit 64
if [ "$1" = recover ]; then
    if ! absent "$J"; then rollback; exit; fi
    if private /tmp/lx06-muse-switch; then switch_voice recover BASE && echo RECOVERED; exit; fi
    exit 64
fi
absent "$J" || exit 64
if [ "$1" = inspect ] && [ "$hook" = clean ]; then
    for dir in "$D" "$F" "$O" "$E" "$B" "$V" /tmp/lx06-route-package; do absent "$dir" || exit 63; done
    echo "clean NEW NONE EMPTY NONE -"
    exit
fi
entry
case "$1" in
    inspect)
        if [ "$kind" = VOICE ] && ! ready; then
            echo "$hook VOICE $stage $account RESTART $models"
        elif [ "$kind" = NEW ]; then
            regular "$Q/selection" -rw------- && valid "$(cat "$Q/selection")" || exit 63
            echo "pending NEW NONE EMPTY NONE $(cat "$Q/selection")"
        else
            echo "$hook $state"
        fi ;;
    stage)
        [ "$kind" = NEW ] && valid "$2" && idle || exit 63
        room 35000 12001 4900
        if [ "$hook" = clean ]; then
            sh ./stock.sh >/dev/null || exit 63
            qnew=$(mktemp -d /data/.lx06-new.XXXXXX)
            trap 'rm -rf "$qnew"' EXIT
            cp "$H" "$qnew/maintenance"
            chmod 700 "$qnew/maintenance"
            cmp -s "$H" "$qnew/maintenance" && original "$qnew/maintenance" || exit 62
            printf %s "$2" >"$qnew/selection"
            sync
            absent "$Q" && mv "$qnew" "$Q" || exit 63
            trap - EXIT
        fi
        [ "$(cat "$Q/selection")" = "$2" ] || exit 63
        sh ./stage.sh "$2" ;;
    key)
        [ "$hook" = pending ] && [ "$need" = "$2" ] || exit 63
        case "$2" in DEEPSEEK|DOUBAO) receive_key ./device.sh "$2";; *) exit 63;; esac ;;
    replace)
        valid "$2" && selected "$models" "$2" && idle || exit 63
        case "$2" in
            1|5) ;;
            6) [ "$account" = TOKEN ] && absent "$D/identity.json" || exit 63 ;;
            *) exit 63 ;;
        esac
        receive_key ./device.sh REPLACE "$2" ;;
    suspend)
        # 新装失败时仅停止本机尚未提交的基础服务。旧版和正在通话的实例不动。
        if [ "$hook:$kind:$need" = pending:BASE:READY ]; then
            idle && stop_base && echo RESTORED || exit 64
        fi ;;
    restart)
        # 仅恢复新装时已切换、尚未启用就断电的服务。已有安装和运行进程不动。
        [ "$hook:$kind:$account" = pending:VOICE:BOUND ] && idle &&
            absent /tmp/lx06-full && absent /tmp/lx06-route-package || exit 64
        room 35000 12001 1024
        switch_voice rollback BASE && echo FULL_READY ;;
    start)
        [ "$kind:$need" = BASE:START ] && idle || exit 63
        start_base && echo FULL_READY ;;
    sdk)
        [ "$hook:$account:$need" = pending:EMPTY:READY ] && selected "$models" 6 || exit 63
        receive_key ./sdk-save.sh ;;
    gateway) sh ./gateway.sh ;;
    pair)
        [ "$hook:$account:$need" = pending:TOKEN:READY ] && selected "$models" 6 || exit 63
        room 35525 24025 1024
        case "$2" in off|pause) sh "./pair-$2.sh";; *) exit 63;; esac ;;
    voice)
        [ "$hook:$account:$kind:$need" = pending:BOUND:BASE:READY ] && idle || exit 63
        if [ "$stage" = NONE ]; then
            room 26001 12001 4478
            sh ./voice-stage.sh >/dev/null
        fi
        sh ./voice-verify.sh | grep -Eq '^[0-9]+ EXPANSION_VERIFIED$' || exit 64
        switch_voice install VOICE || exit 64
        echo VOICE_READY ;;
    enable-log)
        [ "$hook" = active ] && idle && ready || exit 64
        if legacy_voice_hook; then write_hook on || exit 62; fi
        [ "$(maintenance)" = active ] && ! legacy_voice_hook || exit 62
        echo LOG_ENABLED ;;
    enable)
        ready && idle || exit 64
        if selected "$models" 6; then [ "$kind:$account" = VOICE:BOUND ] || exit 64; fi
        if [ "$hook" = pending ]; then
            write_hook on || exit 62
            cp "$Q/selection" "$Q/active"
            sync
        fi
        [ "$(maintenance)" = active ] || exit 62
        echo ACTIVE ;;
    remove) remove "$2" ;;
    *) exit 63 ;;
esac
