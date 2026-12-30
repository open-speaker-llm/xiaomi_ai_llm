# 仅由校验过安装包的入口在私有临时目录调用。所有命令都在音箱本机执行。
set +x
set -eu
set -f
run=$1
size=$2
profile=$3
skip=${4:-} tail_bytes=${5:-} digest=${6:-}
pair_limit=pair
die() { printf '\n%s\n' "$1" >&2; exit 1; }
confirm() {
    printf '\n%s\n输入 %s 确认，直接回车退出。' "$1" "$2"
    IFS= read -r answer || exit 1
    [ "$answer" = "$2" ] || { echo "已取消这一步。之前完成的步骤保留。"; exit 0; }
}
part() { tail -c "$size" "$run" | tar -xOf - "$1"; }
need_part() {
    if [ "$option:$profile:$1" = 8:manage:pair ]; then return 0; fi
    case "$profile:$1" in
        full:*|base:base|pair:pair|voice:voice) return 0 ;;
    esac
    if [ "$profile:$1" = base:pair ]; then
        echo "基础服务已经就绪。清理当前基础包可重新运行并选 9。"
    fi
    echo "当前包不适用于下一步。退出后请先确认上一步临时包已清理，执行 sh ./lx06-memory-check.sh $1，按结果继续。"
    exit 0
}
# 只有本次确实完成的安装阶段或明确确认的基础包清理才向外层入口报告。返回码 0 也可能是取消或仅查状态。
installed() {
    printf '%s\n' "$profile" > .installed || echo "无法记录完成状态，安装包将保留。" >&2
    if [ "$#" = 1 ]; then
        echo "本阶段已完成。退出后执行 sh ./lx06-memory-check.sh $1，按预检结果上传对应文件并选择菜单。"
    fi
    echo "请清空剪贴板。"
    exit 0
}
F=/data/lx06-full
B=/data/lx06-doubao
D=/data/lx06-muse
@MODELS@
. ./resources.sh
check_space() {
    resources || die "未启动这一步。"
    limits "$1" 0
    fits "$2" && return 0
    if [ "$profile" = full ] && [ "$data_free" -ge "$min_data" ]; then
        die "余量不足。请退出并移走临时完整包，用 lx06-memory-check.sh 重新评估分步安装。"
    fi
    if [ "$profile:$1" = pair:pair ]; then
        die "余量不足。退出后移走本次上传的配对包，执行 sh ./lx06-memory-check.sh direct 评估直传。"
    fi
    die "余量不足，已停止。请检查内存和存储空间。勿停用原厂服务或删除现有程序。"
}
# 仅选 2 或 8 时统计。子进程的标准输入来自 /dev/null，退出时只显示采样次数和最低值。
watch_memory() {
    trap '' HUP INT TERM
    count=0 low=
    while [ -f ./assistant.sh ] && kill -0 "$1" 2>/dev/null; do
        if sample=$(available_kib); then
            count=$((count+1))
            if [ -z "$low" ] || [ "$sample" -lt "$low" ]; then low=$sample; fi
        fi
        [ ! -e .sampling-done ] || break
        sleep 1
    done
    if [ "$count" -gt 0 ]; then
        printf '\n安装期间采样 %s 次，最低 MemAvailable %s KiB。\n' "$count" "$low"
    else
        echo "没有有效的内存样本。"
    fi
}
stop_watch() {
    : > .sampling-done
    wait "$watcher" || echo "内存采样已中断。" >&2
}
inspect() {
    state=$(sh ./device.sh inspect) || die "无法确认型号、原厂文件、剩余空间或公开版状态。旧版请用原工具维护。"
    set -- $state
    [ "$#" = 5 ] || die "无法确认音箱状态。"
    entry=$1 stage=$2 account=$3 need=$4 models=$5
    if [ "$entry" != NEW ]; then valid_models "$models" || die "模型清单无效。"; fi
}
show_models() {
    local rest=$models digit default=
    printf '已选服务'
    while [ -n "$rest" ]; do
        digit=${rest%"${rest#?}"}
        rest=${rest#?}
        model_info "$digit"
        printf '  %s %s' "$digit" "$title"
        case "$digit" in [1-4]) [ -n "$default" ] || default=$title;; esac
    done
    printf '\n'
    if [ -n "$default" ]; then echo "默认文字问答使用 $default。"; else echo "未选择文字模型，普通问答交给小爱。"; fi
}
choose_models() {
    echo "1 DeepSeek   2 MiniMax   3 GLM   4 Kimi   5 豆包实时语音   6 Muse"
    echo "可多选，连续输入编号。例如 6 只启用 Muse，56 启用豆包和 Muse。"
    echo "第一个文字模型负责未点名的问答。只需所选服务的密钥。确认 BASE 后固定选择。菜单 10 只能换密钥。"
    printf '请选择服务，直接回车退出。'
    IFS= read -r models || exit 1
    [ -n "$models" ] || exit 0
    valid_models "$models" || die "只接受编号 1 到 6，不要重复或加空格。未安装。"
    show_models
}
change_key() {
    [ "$entry" != NEW ] || die "请先安装。"
    echo "输入已选服务的单个编号。只修改一份密钥，全程隐藏输入。"
    echo "Muse 仅在尚未创建身份和绑定时允许换 SDK 令牌。"
    IFS= read -r number || exit 1
    [ -n "$number" ] || exit 0
    model_info "$number" && selected "$number" || die "服务未选中或编号无效。"
    if [ "$number" = 6 ] && [ "$account" != TOKEN ]; then
        die "已有身份或已绑定的 Muse 必须保留原 SDK 令牌。初次配置请用菜单 2。"
    fi
    confirm "替换 $title 的现有密钥。请确认音箱空闲。设备管理员可读。不会测试云端授权。" CHANGE
    ./input "$kind" | sh ./device.sh REPLACE "$number" ||
        die "未确认更换。请核对输入、现有文件、配对状态和音箱是否空闲。"
    echo "已更新 $title，下次新会话或配对时生效。请清空剪贴板。"
}
status() {
    if [ "$entry" = NEW ]; then echo "原厂文件检查通过。尚未安装公开持久版。"; return; fi
    show_models
    case "$entry" in
        BASE)
            echo "开机入口为基础语音服务。"
            case "$need" in
                DEEPSEEK|MINIMAX|GLM|KIMI|DOUBAO) echo "还需配置 $need 密钥。" ;;
                START) echo "语音服务尚未就绪。若刚启动，请稍后再检查。" ;;
                READY) echo "基础语音服务已就绪。" ;;
                *) die "密钥或服务状态不明。" ;;
            esac ;;
        VOICE) echo "开机入口已启用 Muse 全双工语音。" ;;
        *) die "未识别的开机入口。" ;;
    esac
    if selected 6; then
        case "$account" in
            EMPTY) echo "尚未写入 Muse 令牌。" ;;
            TOKEN) echo "已有令牌，尚未确认手机绑定。" ;;
            BOUND) echo "已有绑定记录，保留原账号。" ;;
        esac
    fi
    if [ "$entry" != BASE ] && [ "$stage" = STAGED ]; then
        # 切换完成后有时只能读到入口标记。只复查状态，不重发安装或启动命令。
        checks=0
        while :; do
            if snapshot=$(sh ./voice-status.sh) &&
                printf '%s\n' "$snapshot" | grep -qx VOICE_AUTO_ENABLED &&
                printf '%s\n' "$snapshot" | grep -Eq '^[0-9]+ VOICE_STANDBY_READY$'; then
                printf '%s\n' "$snapshot"
                break
            fi
            checks=$((checks+1))
            [ "$checks" -lt 3 ] || die "运行状态未确认。请勿重复安装或断电。"
            sleep 1
        done
    fi
}
change() {
    echo "正在切换语音服务，最多等待约两分钟。请勿断电。"
    job=$(./session "$1") || die "切换请求被拒绝，请确认音箱空闲。"
    echo "$job" | grep -Eq '^JOB [1-9][0-9]* /tmp/lx06-voice-change\.[A-Za-z0-9]{6}$' ||
        die "未识别的切换任务。请检查状态。"
    pid=$(echo "$job" | cut -d' ' -f2)
    i=0
    while kill -0 "$pid" 2>/dev/null; do
        i=$((i+1))
        [ "$i" -lt 120 ] || die "仍未确认完成，请先查状态。"
        sleep 1
    done
    result=$(sh ./voice-status.sh) || die "无法确认切换结果，请查状态。"
    if [ "$1" = install ]; then
        echo "$result" | grep -qx VOICE_AUTO_ENABLED &&
          echo "$result" | grep -Eq '^[0-9]+ VOICE_STANDBY_READY$' || die "语音待机未就绪。"
    else
        echo "$result" | grep -qx ORIGINAL_BOOT && echo "$result" | grep -qx FULL_READY ||
            die "未确认基础服务恢复。"
    fi
    inspect
    status
}
base_setup() {
    local started=no
    if [ "$entry" != NEW ] && ! selected 6; then need_part base; fi
    if [ "$entry" = NEW ]; then
        need_part base
        choose_models
        confirm "按以上选择安装共享语音程序。请先备份，确认有开机机制。不会修改 SSH、分区或固件。" BASE
        if [ "$profile" = full ] && selected 6; then check_space new 完整安装; else check_space base 基础安装; fi
        part base.tar | sh ./stage.sh "$models" || die "上传未确认，请检查空间和已有目录。"
        inspect
    fi
    [ "$entry" = BASE ] || return 0
    if [ "$stage" = STAGED ]; then
        [ "$account:$need" = BOUND:READY ] || die "请先确认绑定和基础服务状态。"
        sh ./voice-status.sh | grep -qx ORIGINAL_BOOT || die "请核对同版语音包和基础入口。"
        return
    fi
    if [ "$need" != READY ]; then check_space start 启动基础服务; fi
    for number in 1 2 3 4 5; do
        selected "$number" || continue
        model_info "$number"
        [ "$need" = "$model" ] || continue
        confirm "写入自己的 $title 密钥。仅保存在音箱私有目录，管理员可读。请在隐藏提示出现后粘贴两次。" KEY
        ./input "$kind" | sh ./device.sh "$need" || die "未确认写入。请先查状态。"
        inspect
    done
    if [ "$need" = START ]; then
        confirm "启动共享语音服务。小爱会短暂停止。请确认空闲并解除静音。" START
        check_space start 启动基础服务
        ./session start || die "未确认启动成功。请先核对状态，不要重复启动。"
        inspect
        started=yes
    fi
    [ "$need" = READY ] && [ "$entry" = BASE ] || die "还没有确认基础服务就绪。"
    echo "请在你已有的开机机制中仅配置一次下列命令，等 /data 挂载后由 root 执行。"
    echo "    sh /data/lx06-voice/boot.sh"
    echo "保留原 SSH 维护方式，勿并行启动 manager.sh。没有可用开机机制请在此退出。"
    if ! selected 6; then
        echo "基础服务已就绪。未选 Muse，跳过 SDK 令牌、蓝牙、网关和邮件设置。"
        if [ "${started:-no}" = yes ]; then installed; fi
        exit 0
    fi
    if [ "$profile" = base ] && [ "${started:-no}" = yes ]; then installed pair; fi
    if [ "$account" != BOUND ]; then need_part pair; fi
    confirm "请先验证小爱、已选基础服务和开机恢复。已验证才继续。断电测试前先退出。重新通电后，/data 暂存的完整包可复核后继续，/tmp 安装请重新预检。" READY
}
bind() {
    selected 6 || die "未选择 Muse。不会操作蓝牙。"
    if [ "$account" != BOUND ]; then check_space "$pair_limit" 蓝牙配对; fi
    if [ "$account" = EMPTY ]; then
        sh ./sdk-check.sh || die "设备状态不允许写入令牌。"
        confirm "在手机同一账号创建本机专用令牌 https://gadgets.muse.ai/settings/sdk-tokens 。令牌保存在音箱，管理员可能读取。" SDK
        ./input sdk | sh ./sdk-save.sh || die "令牌未确认写入。请检查后继续。"
        inspect
    fi
    if [ "$account" = TOKEN ]; then
        if [ "$option" = 8 ]; then
            echo "请在电脑另开终端，进入同一份解压目录。确认网关操作后，按屏幕上的命令发送 lx06-pair.run。收到文件并校验通过后才会开启配对。"
        fi
        gateway=$(sh ./gateway.sh) || die "无法确认米家网关状态，未广播。"
        echo "请在可信环境下打开手机 Muse 的「允许社区设备」，断开蓝牙音频。"
        echo "广播开始后只选 PAIR_WINDOW 显示的名称，核对尾号。确认配对，网络选 Use current connection。"
        case "$gateway" in
            disabled)
                confirm "已确认网关关闭。保持关闭，开启一次蓝牙配对窗口。" PAIR
                mode=off ;;
            active)
                confirm "配对将临时暂停并恢复米家网关。门锁远程控制、传感器和自动化可能中断或延迟。仅授权本次暂停。" PAUSE
                mode=pause ;;
            *) die "网关状态未知，已停止。" ;;
        esac
        check_space "$pair_limit" 蓝牙配对
        if [ "$option" = 8 ]; then
            sh "./pair-$mode.sh" "$skip" "$tail_bytes" "$digest" </dev/null
        else
            part pair.tar | sh "./pair-$mode.sh"
        fi || die "未确认配对或网关恢复。请先检查手机及米家状态，切勿直接重绑。"
        echo "请关闭允许社区设备，确认手机已添加、米家网关和相关设备恢复原状。"
        inspect
        [ "$account" = BOUND ] && [ "$entry" = BASE ] && [ "$need" = READY ] &&
            restored=$(sh ./gateway.sh) && [ "$restored" = "$gateway" ] ||
            die "未能复核绑定、基础语音服务或网关状态。请先检查，不要重新配对。"
        if [ "$profile" = pair ]; then installed voice; fi
        if [ "$option" = 8 ]; then
            echo "直传配对完成。维护包已保留。请清空剪贴板。退出后执行 sh ./lx06-memory-check.sh voice，按结果上传 lx06-voice.run，选 2。"
            exit 0
        fi
    fi
    [ "$account" = BOUND ] || die "未确认配对记录。"
}
ready_base() {
    [ "$entry:$stage:$need" = BASE:NONE:READY ] || die "请先确认基础安装已完成且没有待处理的语音包。"
}
install_voice() {
    if [ "$entry" = VOICE ]; then echo "已安装，无需覆盖。"; return; fi
    base_setup
    bind
    if [ "$stage" = NONE ]; then need_part voice; fi
    confirm "安装 Muse 并短暂切换语音服务。知情后再使用，任何说出口令的人都可使用账号，通话时可能上传周围声音。邮件唤醒默认关闭。" INSTALL
    if [ "$stage" = NONE ]; then check_space voice 安装语音; else check_space staged 恢复语音; fi
    inspect
    [ "$entry:$account:$need" = BASE:BOUND:READY ] || die "请先核对基础服务和绑定状态。"
    if [ "$stage" = NONE ]; then
        need_part voice
        part voice.tar | sh ./voice-stage.sh || die "无法暂存语音包，保留原基础入口。"
    fi
    result=$(sh ./voice-verify.sh) || die "语音包展开验证失败。"
    echo "$result" | grep -Eq '^[0-9]+ EXPANSION_VERIFIED$' || die "未确认语音包完整性。"
    change install
    [ "$entry" = VOICE ] && [ "$stage" = STAGED ] && [ "$account" = BOUND ] || die "未确认语音安装状态。"
    echo "使用时说「小爱同学，打开 Muse」。听完问候或双音后再提问。按静音键可中止。"
    case "$profile" in full|voice) installed ;; esac
}
uninstall() {
    confirm "将恢复基础服务，移除 Muse 语音入口和本地邮件授权。保留身份、SDK 令牌和配对。切换时请勿断电。" REMOVE
    [ "$(sh ./uninstall-check.sh)" = SAFE_TO_REMOVE ] || die "音箱忙、邮件授权异常或没有可移除的程序。"
    if [ "$entry" = VOICE ]; then change rollback; fi
    cleared=$(sh ./uninstall.sh) && echo "$cleared" | grep -qx PROGRAM_REMOVED_PAIRING_RETAINED ||
        die "未确认清理完成。请查状态和本机授权文件。"
    echo "已恢复基础服务。如曾启用邮件，请在 Google 撤销对应的应用专用密码。"
}

echo "LX06 多模型语音助手 · 持久安装版 V@VERSION@ 修订 @REVISION@ 纯语音版 ($profile) · 实机首装待验证"
case "$profile" in
    full|voice)
        case "$run" in
            /data/*) echo "选 2 安装成功后只清理当前完整包。失败或取消时保留。" ;;
            *) echo "选 2 安装成功后自动清理当前标准安装包和同版预检脚本。失败或取消时保留。" ;;
        esac ;;
    base|pair) echo "选 2 完成本阶段后自动清理当前标准安装包，保留预检脚本。失败或取消时保留。" ;;
esac
echo "1  检查状态                 2  选模型并安装或继续安装"
echo "3  配置邮件唤醒（可选）     4  清除邮件授权"
echo "5  停用 Muse，保留基础服务     6  卸载 Muse，保留配对"
echo "7  恢复中断的切换           0  退出"
case "$profile" in
    manage) echo "8  用电脑直传配对包（需另开一个终端）" ;;
    base) echo "9  基础服务已就绪，清理本次上传的基础包" ;;
esac
echo "10 修改已选模型密钥"
printf '请选择，直接回车退出。'
IFS= read -r option || exit 1
case "$option" in
    0|'') exit 0 ;;
    [1-7]|10) ;;
    8) [ "$profile" = manage ] || die "直传请使用维护包。" ;;
    9) [ "$profile" = base ] || die "清理请使用基础包。" ;;
    *) die "未识别的选项，未执行操作。" ;;
esac
inspect
# 服务中断时，恢复命令须能独立于运行状态检查执行。
if [ "$option" != 7 ]; then status; fi
case "$option" in
    1) resources; exit 0 ;;
    10) change_key; exit 0 ;;
    9)
        ready_base
        confirm "只删除本次运行的标准 lx06-base.run，保留预检脚本和已安装的程序。" CLEAN
        inspect
        ready_base
        if selected 6; then installed pair; else installed; fi ;;
    2|8)
        if [ "$option" = 8 ]; then
            ready_base
            selected 6 || die "未选择 Muse。不会操作蓝牙。"
            case "$account" in EMPTY|TOKEN) ;; *) die "已绑定或状态未知，禁止直传。" ;; esac
            [ -x ./stream ] && [ -n "$skip" ] && [ -n "$tail_bytes" ] &&
                [ "${#digest}" = 64 ] || die "缺少直传信息，请核对同版维护包。"
            pair_limit=direct
        fi
        watch_memory "$$" </dev/null &
        watcher=$!
        trap stop_watch EXIT
        trap 'exit 130' HUP INT TERM
        install_voice ;;
    3|4)
        [ "$entry" = VOICE ] || die "请先完成语音安装。"
        if [ "$option" = 3 ]; then
            sh ./mail-check.sh || die "无法确认设备状态。"
            echo "仅用于已在 Muse 验证的专用 Gmail 发件账号。确认休眠时，音箱可自动发送唤醒邮件。"
            confirm "应用专用密码可能允许读邮件，音箱管理员可读取。此次只验证登录并保存，不发邮件。" MAIL
            result=$(./input mail | sh ./mail-save.sh 2>/dev/null) &&
                [ "$result" = MAIL_CONFIGURED_NO_MESSAGE ] || die "无法确认邮件配置。请核对账号与授权。"
            echo "已验证并保存邮件授权，请清空剪贴板。"
        else
            confirm "删除音箱上的邮件授权，保留语音绑定。" CLEAR
            sh ./mail-remove.sh || die "未确认清除。请先检查授权文件。"
            echo "请在 Google 账号撤销对应的应用专用密码。"
        fi ;;
    5)
        [ "$entry" = VOICE ] || die "当前不在语音待机。"
        confirm "停用 Muse，恢复基础入口。保留绑定和邮件授权，选 2 可重新启用。" BACK
        change rollback ;;
    6) selected 6 || die "未选择 Muse，无需卸载。"; uninstall ;;
    7)
        [ "$entry" = BASE ] && [ "$stage" = STAGED ] || die "不适用恢复操作。"
        confirm "仅用于切换中断。尝试恢复基础语音服务，保留 Muse 绑定。" RECOVER
        change recover ;;
esac
echo "操作结束。需要其他功能时请再次运行本文件。请清空剪贴板。"
