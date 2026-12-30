"""由机主在自己的 Mac 终端运行。将一枚设备专用 SDK 令牌通过已固定主机密钥的 SSH 送到对应音箱。"""

import getpass
import re
import shlex
import subprocess
import sys
import warnings
from pathlib import Path

CONNECT = (
    Path(__file__).resolve().parents[2]
    / "backups/lx06-recovery-20261110-final/connect.command"
)
CHECK = """
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
umask 077
ulimit -c 0
[ "$(micocfg_model)" = LX06 ] && [ "$(fw_env -g board_id)" = 3 ] &&
[ "$(fw_env -g boot_part)" = boot0 ] &&
[ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || exit 21
sh /data/lx06-route/manager.sh status | grep -qx FULL_READY || exit 22
[ "$(df -k /data | awk 'END{print $4}')" -ge 1024 ] || exit 23
d=/data/lx06-muse
[ ! -L "$d" ] && [ ! -e "$d" ] || exit 24
"""
INSTALL = """
mkdir -m 700 "$d" || exit 25
cd "$d"
fail() { rm -f .new; cd /; rmdir "$d" 2>/dev/null || :; }
trap fail EXIT
trap 'exit 26' HUP INT TERM
head -c 49 > .new
[ "$(wc -c < .new)" -eq 48 ] &&
grep -Eq '^mgst_[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$' .new || exit 27
chmod 600 .new
mv .new sdk_token
trap - EXIT
echo SDK_READY
"""


def remote(body, payload=b""):
    return subprocess.run(
        [str(CONNECT), shlex.join(["/bin/sh", "-c", CHECK + body])],
        input=payload,
        capture_output=True,
        timeout=20,
        check=False,
    )


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("请双击 LX06-Muse.command，在本机终端单独输入。")
    if not CONNECT.is_file():
        raise SystemExit("找不到本项目的音箱连接脚本。请保留文件原有位置。")
    print("仅配置本项目的 LX06 音箱。不会开蓝牙、停网关或开启语音。")
    result = remote("echo OK")
    if result.returncode == 24:
        raise SystemExit("音箱上已有 Muse 目录。未覆盖原文件。")
    if result.returncode or result.stdout.strip() != b"OK":
        raise SystemExit("设备状态或连接检查未通过，未输入令牌。")
    print(
        "请使用同一账号在 https://gadgets.muse.ai/settings/sdk-tokens 生成的专用 SDK 令牌。"
    )
    print(
        "令牌只通过 SSH 标准输入发给音箱，保存在 /data/lx06-muse/sdk_token，限 root 读取。"
    )
    warnings.simplefilter("error", getpass.GetPassWarning)
    token = getpass.getpass(
        "粘贴 SDK 令牌后按回车。输入不会显示，Ctrl+C 取消。\n"
    ).strip()
    if not re.fullmatch(r"mgst_[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]", token):
        raise SystemExit("格式与 SDK 要求不符。未发送。请重新打开本工具。")
    result = remote(INSTALL, token.encode("ascii"))
    if result.returncode or result.stdout.strip() != b"SDK_READY":
        raise SystemExit("未确认写入。请只反馈此提示，不要发送令牌。")
    print("已写入音箱。请清空剪贴板，只回复“已写入”。")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        raise SystemExit("已中止。") from None
    except (OSError, subprocess.SubprocessError):
        raise SystemExit("连接中断。请先核实音箱状态。") from None
