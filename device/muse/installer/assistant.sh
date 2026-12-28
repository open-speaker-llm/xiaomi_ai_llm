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
        echo "豆包已经就绪。清理当前基础包可重新运行并选 9。"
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
    entry=$1 stage=$2 key=$3 account=$4 need=$5
}
status() {
    case "$entry" in
        NEW) echo "原厂文件检查通过。尚未安装公开持久版。" ;;
        BASE)
            echo "开机入口为豆包。"
            case "$need" in
                DEEPSEEK) echo "下一步需要 DeepSeek 密钥。" ;;
                DOUBAO) echo "下一步需要豆包实时语音密钥。" ;;
                START) echo "语音服务尚未就绪。若刚启动，请稍后再检查。" ;;
                READY) echo "豆包持久版已就绪。" ;;
                *) die "密钥或服务状态不明。" ;;
            esac ;;
        KEYS) echo "开机入口为豆包和 Muse 四键待机。" ;;
        VOICE) echo "开机入口为 Muse 全双工语音和豆包。" ;;
        *) die "未识别的开机入口。" ;;
    esac
    case "$account" in
        EMPTY) echo "尚未写入 Muse 令牌。" ;;
        TOKEN) echo "已有令牌，尚未确认手机绑定。" ;;
        BOUND) echo "已有绑定记录，保留原账号。" ;;
    esac
    if [ "$entry" != BASE ] && [ "$stage" = STAGED ]; then
        sh ./voice-status.sh || die "运行状态未确认。请勿重复安装或断电。"
    elif [ "$entry" = KEYS ]; then
        sh ./keys-status.sh || die "四键程序未就绪。"
    fi
}
change() {
    echo "正在切换语音服务，最多等待约两分钟。请勿断电。"
    job=$(sh "./voice-$1.sh") || die "切换请求被拒绝，请确认音箱空闲。"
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
            die "未确认豆包恢复。"
    fi
    inspect
    status
}
base_setup() {
    if [ "$entry" = NEW ]; then
        need_part base
        confirm "将写入公开豆包、共享文件和语音开机入口。请先备份，确认有可恢复的开机机制。不会修改 SSH、分区或固件。" BASE
        if [ "$profile" = full ]; then check_space new 完整安装; else check_space base 基础安装; fi
        part base.tar | sh ./stage.sh || die "上传未确认，请检查空间和已有目录。"
        inspect
    fi
    [ "$entry" = BASE ] || return 0
    [ "$stage" = NONE ] || die "发现未清理的程序包。请先检查状态。"
    if [ "$need" != READY ]; then check_space start 启动豆包; fi
    if [ "$need" = DEEPSEEK ]; then
        confirm "写入自己的 DeepSeek 密钥，仅保存在音箱私有目录。设备管理员可读取。" KEY
        ./input deepseek | sh ./device.sh DEEPSEEK || die "未确认写入。请先查状态。"
        inspect
    fi
    if [ "$need" = DOUBAO ]; then
        confirm "写入自己的豆包实时语音密钥。请勿使用其他服务的密钥。" KEY
        ./input doubao | sh ./device.sh DOUBAO || die "未确认写入。请先查状态。"
        inspect
    fi
    if [ "$need" = START ]; then
        confirm "启动豆包持久版。小爱会短暂停止。请确认空闲并解除静音。" START
        check_space start 启动豆包
        sh ./device.sh START || die "未确认启动成功。请先核对状态，不要重复启动。"
        inspect
        if [ "$profile" = base ] && [ "$entry" = BASE ] && [ "$need" = READY ] && [ "$stage" = NONE ]; then
            installed pair
        fi
    fi
    [ "$need" = READY ] && [ "$entry" = BASE ] || die "还没有确认豆包就绪。"
    if [ "$account" != BOUND ]; then need_part pair; fi
    echo "请在你已有的开机机制中仅配置一次下列命令，等 /data 挂载后由 root 执行。"
    echo "    sh /data/lx06-voice/boot.sh"
    echo "保留原 SSH 维护方式，勿并行启动 manager.sh。没有可用开机机制请在此退出。"
    confirm "请先验证小爱、豆包和开机恢复。已验证才继续。断电测试前先退出。重新通电后，/data 暂存的完整包可复核后继续，/tmp 安装请重新预检。" READY
}
bind() {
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
            die "未能复核绑定、豆包服务或网关状态。请先检查，不要重新配对。"
        if [ "$profile" = pair ]; then installed voice; fi
        if [ "$option" = 8 ]; then
            echo "直传配对完成。维护包已保留。请清空剪贴板。退出后执行 sh ./lx06-memory-check.sh voice，按结果上传 lx06-voice.run，选 2。"
            exit 0
        fi
    fi
    [ "$account" = BOUND ] || die "未确认配对记录。"
}
ready_base() {
    [ "$entry:$stage:$need" = BASE:NONE:READY ] || die "请先确认豆包基础安装已完成且没有待处理的语音包。"
}
install_voice() {
    if [ "$entry" = VOICE ]; then echo "已安装，无需覆盖。"; return; fi
    base_setup
    bind
    if [ "$stage" = NONE ]; then need_part voice; fi
    confirm "安装 Muse 并短暂切换语音服务。知情后再使用，任何说出口令的人都可使用账号，通话时可能上传周围声音。邮件唤醒默认关闭。" INSTALL
    if [ "$stage" = NONE ]; then check_space voice 安装语音; else check_space staged 恢复语音; fi
    if [ "$entry" = BASE ]; then
        if [ "$key" = NONE ]; then
            part keys | sh ./key-save.sh || die "四键程序未确认写入。"
        fi
        sh ./keys-check.sh && sh ./keys-install.sh || die "未确认四键入口，已停止切换。"
    fi
    inspect
    [ "$entry" = KEYS ] || die "四键入口未确认。"
    if ! sh ./keys-status.sh | grep -qx STANDBY_RUNNING; then
        sh ./keys-enable.sh || die "四键待机启用失败。"
    fi
    i=0
    until sh ./keys-status.sh | grep -qx WAITING_FOR_KEYS; do
        i=$((i+1))
        [ "$i" -lt 12 ] || die "四键程序未就绪。请先解除静音，再查状态。"
        sleep 1
    done
    if [ "$stage" = NONE ]; then
        part voice.tar | sh ./voice-stage.sh || die "无法暂存语音包。请保留四键回退文件。"
    fi
    result=$(sh ./voice-verify.sh) || die "语音包展开验证失败。"
    echo "$result" | grep -Eq '^[0-9]+ EXPANSION_VERIFIED$' || die "未确认语音包完整性。"
    change install
    [ "$entry" = VOICE ] && [ "$stage" = STAGED ] && [ "$account" = BOUND ] || die "未确认语音安装状态。"
    echo "使用时说「小爱同学，打开 Muse」。听完问候或双音后再提问。按静音键可中止。"
    case "$profile" in full|voice) installed ;; esac
}
uninstall() {
    confirm "将恢复豆包，移除两个 Muse 入口和本地邮件授权。保留身份、SDK 令牌和配对。切换时请勿断电。" REMOVE
    [ "$(sh ./uninstall-check.sh)" = SAFE_TO_REMOVE ] || die "音箱忙、邮件授权异常或没有可移除的程序。"
    if [ "$entry" = VOICE ]; then change rollback; fi
    if [ "$entry" = KEYS ]; then
        if [ "$stage" = STAGED ]; then
            sh ./voice-status.sh | grep -qx ORIGINAL_BOOT || die "原入口未就绪。"
        fi
        sh ./keys-remove.sh || die "无法恢复豆包开机入口。"
    fi
    cleared=$(sh ./uninstall.sh) && echo "$cleared" | grep -qx PROGRAM_REMOVED_PAIRING_RETAINED ||
        die "未确认清理完成。请查状态和本机授权文件。"
    echo "已恢复豆包。如曾启用邮件，请在 Google 撤销对应的应用专用密码。"
}

echo "LX06 多模型语音助手 · 持久安装版 V7 ($profile) · 实机首装待验证"
case "$profile" in
    full|voice)
        case "$run" in
            /data/*) echo "选 2 安装成功后只清理当前完整包。失败或取消时保留。" ;;
            *) echo "选 2 安装成功后自动清理当前标准安装包和同版预检脚本。失败或取消时保留。" ;;
        esac ;;
    base|pair) echo "选 2 完成本阶段后自动清理当前标准安装包，保留预检脚本。失败或取消时保留。" ;;
esac
echo "1  检查状态                 2  首次安装或继续安装"
echo "3  配置邮件唤醒（可选）     4  清除邮件授权"
echo "5  回退至豆包和四键待机     6  卸载 Muse，保留配对"
echo "7  恢复中断的切换           0  退出"
case "$profile" in
    manage) echo "8  用电脑直传配对包（需另开一个终端）" ;;
    base) echo "9  豆包已就绪，清理本次上传的基础包" ;;
esac
printf '请选择，直接回车退出。'
IFS= read -r option || exit 1
case "$option" in
    0|'') exit 0 ;;
    [1-7]) ;;
    8) [ "$profile" = manage ] || die "直传请使用维护包。" ;;
    9) [ "$profile" = base ] || die "清理请使用基础包。" ;;
    *) die "未识别的选项，未执行操作。" ;;
esac
inspect
# 服务中断时，恢复命令须能独立于运行状态检查执行。
if [ "$option" != 7 ]; then status; fi
case "$option" in
    1) resources; exit 0 ;;
    9)
        ready_base
        confirm "只删除本次运行的标准 lx06-base.run，保留预检脚本和已安装的程序。" CLEAN
        inspect
        ready_base
        installed pair ;;
    2|8)
        if [ "$option" = 8 ]; then
            ready_base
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
        confirm "切换至豆包和四键待机，仍可调用个人 Muse。保留邮件授权。" BACK
        change rollback ;;
    6) uninstall ;;
    7)
        [ "$entry" = KEYS ] && [ "$stage" = STAGED ] || die "不适用恢复操作。"
        confirm "仅用于切换中断。尝试恢复豆包与四键待机。" RECOVER
        change recover ;;
esac
echo "操作结束。需要其他功能时请再次运行本文件。请清空剪贴板。"
