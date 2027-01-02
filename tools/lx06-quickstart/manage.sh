# 控制文件位于本次连接专用的临时目录。调用前核对清单。
. ./guard.sh
# 只向电脑传递约定标签。旧 V8 的返回码需要结合操作名解释。
report() {
    local rc=$1 tag
    [ "$rc" = 0 ] && return 0
    case "$2:$rc" in
        pair:14|pair:20|pair:21|pair:22|pair:30|gateway:*) tag=GATEWAY ;;
        pair:23|pair:24|pair:25|pair:27) tag=BLUETOOTH ;;
        pair:26|pair:28) tag=PAIR ;;
        pair:29) tag=PHONE ;;
        stage:15|pair:15|voice:14|sdk:23|*:61) tag=SPACE ;;
        stage:17|stage:18|pair:18|*:66) tag=TRANSFER ;;
        *:47|*:48|*:13|pair:11|voice:12) tag=BUSY ;;
        sdk:27|*:52) tag=KEY ;;
        *:60) tag=MODEL ;;
        *:62) tag=HOOK ;;
        *:63|sdk:24|stage:14|stage:19|stage:20|*:40|*:41|*:42|*:43|*:45|*:46) tag=CONFLICT ;;
        *:64) tag=CHANGE ;;
        *:65) tag=LOCK ;;
        *) tag=SERVICE ;;
    esac
    echo "LX06_ERROR $tag" >&2
}
trap 'report "$?" "$1"' EXIT
target || exit 60
sample
hook=$(maintenance) || exit 62
valid() { case "$1" in 1|5|6|15|16|56|156) return 0;; *) return 1;; esac; }
selected() { case "$1" in *"$2"*) return 0;; *) return 1;; esac; }
room() { sample; [ "$ram" -ge "$1" ] && [ "$tmp" -ge "$2" ] && [ "$data" -ge "$3" ] || exit 61; }
entry() {
    state=$(sh ./device.sh inspect) || {
        case "$?" in
            13) fail BUSY 63 ;;
            15) fail SPACE 61 ;;
            *) fail CONFLICT 63 ;;
        esac
    }
    set -- $state
    [ "$#" = 5 ] || exit 63
    kind=$1 stage=$2 account=$3 need=$4 models=$5
    # V8 在校验 identity 和 pairing 两个文件后报告 BOUND。
    # 新版另要求本机配对程序已观察到手机完成授权。
    if [ "$account" = BOUND ] && ! absent "$D/identity.json"; then
        if ! absent "$D/rejected.json" || ! regular "$Q/muse-auth" -rw------- ||
            [ "$(wc -c <"$Q/muse-auth")" -ne 76 ] ||
            ! grep -Fqx "AUTHORIZED $(digest "$D/identity.json")" "$Q/muse-auth"; then
            account=UNCONFIRMED
        fi
    fi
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
installed_dirs() {
    known_dir "$1/lx06-full" core.tar.xz xzdec models api_key &&
        known_dir "$1/lx06-doubao" voice.key &&
        known_dir "$1/lx06-route" manager.sh core.tar.xz payload.sha256 install.sha256 shared.sha256 doubao-voice &&
        known_dir "$1/lx06-voice" boot.sh voice-start.sh &&
        known_dir "$1/lx06-muse" sdk_token identity.json pairing.json rejected.json &&
        known_dir "$1/lx06-muse-voice-v7" voice.sh boot.before boot.voice voice.tar.xz doubao.xz
}
known_install() {
    installed_dirs "${F%/*}" &&
        known_dir "$Q" maintenance selection active boot-voice.log boot-maintenance.log muse-auth
}
# 基础包按完整目录依次发布。入口最后放置，之前不接收任何凭据。
# base.sha256 与任务一起核对，不能使用设备目录提供的清单决定删除范围。
new_base() {
    local parent=$1 dir f rel hash
    known_dir "$parent/lx06-full" core.tar.xz xzdec models &&
        known_dir "$parent/lx06-doubao" &&
        known_dir "$parent/lx06-route" manager.sh core.tar.xz payload.sha256 install.sha256 shared.sha256 doubao-voice &&
        known_dir "$parent/lx06-voice" boot.sh voice-start.sh || return 1
    for dir in lx06-full lx06-route lx06-voice; do
        for f in "$parent/$dir"/*; do
            absent "$f" && continue
            rel=$dir/${f##*/}
            if [ "$rel" = lx06-full/models ]; then
                cmp -s "$f" "$Q/selection" || return 1
            else
                hash=$(digest "$f") && [ "${#hash}" = 64 ] &&
                    grep -Fqx "$hash  $rel" ./base.sha256 || return 1
            fi
        done
    done
}
# 上一次进程可能在移走第一个目录后就消失，私有暂存目录也会保留。
partial_base() {
    local w f
    work=
    [ "$hook" = pending ] && absent "$Q/active" && absent "$E" && absent "$D" && absent "$V" &&
        cmp -s "$H" "$Q/maintenance" && known_dir "$Q" maintenance selection &&
        regular "$Q/selection" -rw------- && valid "$(cat "$Q/selection")" &&
        new_base "${F%/*}" || return 1
    for w in /data/.voice-new.*; do
        absent "$w" && continue
        [ -z "$work" ] && private "$w" && regular "$w/files.tar" -rw------- &&
            grep -Fqx "$(digest "$w/files.tar")  base.tar" ./base.sha256 || return 1
        for f in "$w"/* "$w"/.[!.]* "$w"/..?*; do
            absent "$f" && continue
            case "${f##*/}" in
                files.tar|lx06-full|lx06-route|lx06-doubao|lx06-voice) ;;
                *) return 1 ;;
            esac
        done
        new_base "$w" || return 1
        work=$w
    done
    # 旧版发布顺序保证已有的基础目录必有同一份选择记录。
    if ! absent "$F" || ! absent "$O" || ! absent "$B"; then
        regular "$F/models" -rw------- && cmp -s "$F/models" "$Q/selection" || return 1
    fi
}
clean_partial() {
    idle || fail BUSY 63
    partial_base || fail CONFLICT 63
    if [ -n "$work" ]; then rm -rf "$work"; fi
    rm -rf "$O" "$B" "$F"
    sync
}
stale_runtime() {
    local path
    for path in /tmp/lx06-full /tmp/lx06-route-package /tmp/lx06-muse-switch \
        /tmp/lx06-muse-standby /tmp/muse-pair.* /tmp/lx06-quick.*; do
        [ "$path" = "$PWD" ] || absent "$path" || return 0
    done
    return 1
}
# 卸载有两种提交结果。全卸载移动整个 Q，部分卸载仅移动 change。
# 先核对完整树、已恢复的入口及原选择，再允许移走已知内容。
change_tree() {
    local root=$1 file name
    private "$root" && regular "$root/models" -rw------- &&
        valid "$(cat "$root/models")" || return 1
    for file in "$root"/* "$root"/.[!.]* "$root"/..?*; do
        absent "$file" && continue
        name=${file##*/}
        case "$name" in
            models|voice|api_key|voice.key|doubao.xz|doubao-voice)
                regular "$file" -rw------- || regular "$file" -rwx------ || return 1 ;;
            lx06-full|lx06-route|lx06-doubao|lx06-voice|lx06-muse|lx06-muse-voice-v7)
                private "$file" || return 1 ;;
            *) return 1 ;;
        esac
    done
    installed_dirs "$root"
}
R=/data/.lx06-quick-retired
retired() {
    local f previous now digit
    private "$R" && absent "$J" || return 1
    if [ "$hook" = clean ]; then
        for f in "$D" "$V" "$O" "$B" "$E" "$F"; do absent "$f" || return 1; done
        for f in "$R"/* "$R"/.[!.]* "$R"/..?*; do
            absent "$f" && continue
            case "${f##*/}" in
                change) ;;
                maintenance) original "$f" || return 1 ;;
                selection|active|boot-voice.log|boot-maintenance.log|muse-auth)
                    regular "$f" -rw------- || return 1 ;;
                *) return 1 ;;
            esac
        done
        change_tree "$R/change" && original "$R/maintenance" &&
            cmp -s "$R/maintenance" "$H" && cmp -s "$R/selection" "$R/change/models" &&
            cmp -s "$R/selection" "$R/change/lx06-full/models" &&
            private "$R/change/lx06-voice" && private "$R/change/lx06-route" &&
            private "$R/change/lx06-doubao" || return 1
        # 有启动选择标记时必须与卸载事务相同。
        absent "$R/active" || cmp -s "$R/active" "$R/selection" || return 1
        for f in "$R/change/lx06-full/core.tar.xz" "$R/change/lx06-route/install.sha256"; do
            absent "$f" && continue
            grep -Fqx "$(digest "$f")  ${f#"$R/change/"}" ./base.sha256 || return 1
        done
    else
        [ "$hook" = active ] && change_tree "$R" &&
            regular "$Q/active" -rw------- && cmp -s "$Q/active" "$Q/selection" &&
            cmp -s "$Q/selection" "$F/models" || return 1
        previous=$(cat "$R/models")
        now=$(cat "$Q/selection")
        valid "$now" && [ "$now" != "$previous" ] || return 1
        for digit in 1 5 6; do
            if selected "$now" "$digit"; then selected "$previous" "$digit" || return 1; fi
        done
        for f in "$R"/*; do
            case "${f##*/}" in
                models|voice) continue ;;
                api_key) digit=1 ;;
                voice.key|doubao-voice|doubao.xz) digit=5 ;;
                lx06-muse|lx06-muse-voice-v7) digit=6 ;;
                *) return 1 ;;
            esac
            selected "$previous" "$digit" && ! selected "$now" "$digit" || return 1
        done
    fi
}
finish_retired() {
    hook=$(maintenance) || exit 62
    retired || fail CONFLICT 63
    rm -rf "$R"
    sync
}
# 保存被移除的程序与密钥，直到剩余服务通过就绪检查。掉线后可用 recover 撤销。
stash() {
    absent "$1" || { absent "$J/$2" && mv "$1" "$J/$2"; }
}
put_back() {
    absent "$J/$2" || { absent "$1" && mv "$J/$2" "$1"; }
}
rollback() {
    if private /tmp/lx06-muse-switch; then switch_voice recover BASE || exit 64; fi
    idle || fail BUSY 63
    installed_dirs "${F%/*}" || fail CONFLICT 63
    absent "$Q/active" || regular "$Q/active" -rw------- || fail CONFLICT 63
    # 不让中断前的临时副本成为符号链接写入目标。
    for next in "$Q/selection.next" "$Q/models.next"; do
        absent "$next" || regular "$next" -rw------- || fail CONFLICT 63
    done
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
        if [ "$need" = START ]; then start_base || exit 64; fi
        if [ -f "$J/voice" ]; then switch_voice install VOICE || exit 64; fi
        write_hook on || exit 64
        cp "$Q/selection" "$Q/active"
    fi
    rm -f "$J/voice" "$J/models"
    rmdir "$J"
    sync
    echo ROLLED_BACK
}
remove() {
    local rest= digit
    valid "$1" && known_install || exit 63
    idle || fail BUSY 63
    for digit in 1 5 6; do
        if selected "$1" "$digit"; then selected "$models" "$digit" || exit 63
        elif selected "$models" "$digit"; then rest=$rest$digit
        fi
    done
    if [ "$hook" != active ]; then [ -z "$rest" ] || exit 63; fi
    if selected "$rest" 6 && [ "$account" = UNCONFIRMED ]; then fail PHONE 64; fi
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
        finish_retired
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
    finish_retired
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
if ! absent "$R"; then
    retired || fail CONFLICT 63
    if [ "$1" = inspect ]; then
        echo "clean NEW NONE EMPTY RETIRED -"
    elif [ "$1" = recover ]; then
        idle || fail BUSY 63
        finish_retired
        echo RECOVERED
    else
        fail CHANGE 64
    fi
    exit
fi
if ! absent "$J"; then
    change_tree "$J" || fail CONFLICT 63
    if [ "$1" = inspect ]; then
        echo "$hook BASE NONE EMPTY ROLLBACK $(cat "$J/models")"
    elif [ "$1" = recover ]; then
        rollback
    else
        fail CHANGE 64
    fi
    exit
fi
if [ "$hook" = pending ] && absent "$E"; then
    partial_base || fail CONFLICT 63
    if [ -n "$work" ] || ! absent "$F"; then
        case "$1" in
            inspect) echo "pending NEW NONE EMPTY CLEANUP $(cat "$Q/selection")"; exit ;;
            recover) clean_partial; echo RECOVERED; exit ;;
            stage) [ "$(cat "$Q/selection")" = "$2" ] || exit 63; clean_partial ;;
            *) fail CHANGE 64 ;;
        esac
    fi
fi
if [ "$1" = recover ]; then
    if private /tmp/lx06-muse-switch; then switch_voice recover BASE && echo RECOVERED; exit; fi
    fail NOTHING 64
fi
if [ "$hook" = clean ] || { [ "$hook" = pending ] && absent "$E"; }; then
    if stale_runtime; then
        if [ "$1" = inspect ]; then
            if [ "$hook" = clean ]; then echo "clean NEW NONE EMPTY REBOOT -"
            else echo "pending NEW NONE EMPTY REBOOT $(cat "$Q/selection")"; fi
            exit
        fi
        fail STALE 63
    fi
fi
if [ "$1" = inspect ] && [ "$hook" = pending ] && absent "$E"; then
    echo "pending NEW NONE EMPTY NONE $(cat "$Q/selection")"
    exit
fi
if [ "$1" = inspect ] && [ "$hook" = clean ]; then
    for dir in "$D" "$F" "$O" "$E" "$B" "$V" /tmp/lx06-route-package; do absent "$dir" || exit 63; done
    echo "clean NEW NONE EMPTY NONE -"
    exit
fi
entry
# 已保存但尚未启动的基础包也可能碰到上一轮残留。
# 已运行的服务及其正常工作目录不能算作残留。
case "$hook:$kind:$need" in
    pending:BASE:DEEPSEEK|pending:BASE:DOUBAO)
        if stale_runtime; then
            case "$1" in
                inspect) echo "$hook $kind $stage $account REBOOT $models"; exit ;;
                key|start) fail STALE 63 ;;
            esac
        fi ;;
esac
case "$1" in
    key|replace|sdk|start|pair|voice|enable|remove|enable-log)
        idle || fail BUSY 63
        case "$1" in start|pair|voice|enable) absent /tmp/mipns/mute || fail MUTED 64;; esac ;;
esac
case "$1" in
    inspect)
        if [ "$kind" = VOICE ] && ! ready; then
            echo "$hook VOICE $stage $account RESTART $models"
        elif [ "$kind" = NEW ]; then
            regular "$Q/selection" -rw------- && valid "$(cat "$Q/selection")" || exit 63
            echo "pending NEW NONE EMPTY NONE $(cat "$Q/selection")"
        else
            echo "$hook $kind $stage $account $need $models"
        fi ;;
    stage)
        [ "$kind" = NEW ] && valid "$2" || exit 63
        idle || fail BUSY 63
        room 35000 12001 4900
        if [ "$hook" = clean ]; then
            sh ./stock.sh >/dev/null
            qnew=$(mktemp -d /data/.lx06-new.XXXXXX)
            trap 'rc=$?; rm -rf "$qnew"; report "$rc" "$1"' EXIT
            cp "$H" "$qnew/maintenance"
            chmod 700 "$qnew/maintenance"
            cmp -s "$H" "$qnew/maintenance" && original "$qnew/maintenance" || exit 62
            printf %s "$2" >"$qnew/selection"
            sync
            absent "$Q" && mv "$qnew" "$Q" || exit 63
            trap 'report "$?" "$1"' EXIT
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
        case "$2" in off|pause) sh "./pair-$2.sh";; *) exit 63;; esac
        # pair 脚本仅在 AUTH_COMPLETED 且网关检查通过后返回成功。
        regular "$D/identity.json" -rw------- && regular "$D/pairing.json" -rw------- &&
            absent "$D/rejected.json" && absent "$Q/muse-auth" || fail PHONE 64
        auth=$(digest "$D/identity.json")
        [ "${#auth}" = 64 ] && printf 'AUTHORIZED %s\n' "$auth" >"$Q/muse-auth" && sync || fail PHONE 64
        echo PHONE_AUTHORIZED ;;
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
