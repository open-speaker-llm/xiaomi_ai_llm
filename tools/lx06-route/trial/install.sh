#!/usr/bin/env bash
# macOS (including the system Bash 3.2) and Linux. Run from the unpacked ZIP.
set +x
set -euo pipefail
export LC_ALL=C
unset CDPATH
cd -- "$(dirname -- "$0")"
die() { printf '%s\n' "$*" >&2; exit 1; }

action=${1:-install}
case "$action" in
    verify|check|install|status|stop|clean) ;;
    *) die "用法：bash install.sh [verify|check|install|status|stop|clean] [音箱地址] [SSH 端口]" ;;
esac
(( $# <= 3 )) || die "请勿将 API 密钥放在命令行。"

if command -v shasum >/dev/null; then
    digest=(shasum -a 256)
elif command -v sha256sum >/dev/null; then
    digest=(sha256sum)
else
    die "缺少 shasum 或 sha256sum。"
fi
verify() {
    [[ -f $1 && ! -L $1 ]] && [[ $("${digest[@]}" < "$1" | awk '{print $1}') == "$2" ]] ||
        die "$1 缺失或校验失败。请重新下载并完整解压试用包。"
}
verify device.sh '@DEVICE_SHA@'
verify stock.sha256 '@STOCK_SHA@'
verify trial.tar '@TAR_SHA@'
echo "LX06 1.94.14 试用包校验通过。"
[[ $action != verify ]] || exit 0

host=${2:-}
port=${3:-}
if [[ -z $host ]]; then
    read -r -p '音箱 IP 或 SSH 别名：' host
    read -r -p 'SSH 端口（回车沿用 SSH 配置）：' port
fi
host=${host#root@}
[[ $host =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "请输入有效的音箱 IP 或 SSH 别名。"
options=(-T -o ConnectTimeout=10 -o ForwardAgent=no -o ClearAllForwardings=yes -l root)
if [[ -n $port ]]; then
    [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && (( port <= 65535 )) || die "SSH 端口应为 1 至 65535。"
    options+=(-p "$port")
fi
# The command contains only fixed actions and the verified script. No user input
# or credentials are interpolated into the remote command.
remote() {
    ssh "${options[@]}" "$host" "set -- $1
$(cat device.sh)" || {
        rc=$?
        if [[ $rc == 255 ]]; then
            echo "SSH 连接失败。请核对地址、端口、主机指纹和登录方式。" >&2
        fi
        return "$rc"
    }
}

case "$action" in
    status|stop|clean) remote "$action" </dev/null; exit 0 ;;
esac
state=$(remote check < stock.sha256)
case "$state" in
    NEW_KEY) echo "安装时需要您自己的 DeepSeek API 密钥。" ;;
    EXISTING_KEY) echo "将沿用音箱已有密钥，不会覆盖。" ;;
    *) die "设备检查结果异常，已停止。请检查 SSH 登录输出。" ;;
esac
[[ $action != check ]] || exit 0
unset trial_key
trial_key=''
if [[ $state == NEW_KEY ]]; then
    echo "密钥会保存在音箱 /data/lx06-full/api_key。结束试用时可用 clean 清理。"
    IFS= read -rs -p 'DeepSeek API 密钥（输入不显示）：' trial_key || die "未收到密钥。"
    echo
    [[ $trial_key =~ ^[a-zA-Z0-9_-]+$ ]] && (( ${#trial_key} >= 16 && ${#trial_key} <= 256 )) ||
        die "密钥格式不符，未上传。请检查空格和长度。"
fi
echo "正在上传并校验……"
remote stage < trial.tar
echo "正在启动，等待音箱就绪……"
printf '%s\n' "$trial_key" | remote start
unset trial_key
echo "先说“小爱同学，现在几点了？”报时结束后说“小爱同学，用一句话介绍杭州西湖。”"
echo "结束试用请运行 bash install.sh stop，清理本次安装请运行 bash install.sh clean。"
