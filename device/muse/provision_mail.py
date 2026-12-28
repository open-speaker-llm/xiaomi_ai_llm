"""由机主在 Mac 终端授权。只有音箱经 TLS 登录 Gmail，配置阶段不投递邮件。"""

import getpass
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import warnings

BACKUPS = Path(__file__).resolve().parents[2] / "backups"
CONNECT = BACKUPS / "lx06-recovery-20261110-final/connect.command"
SENDER = BACKUPS / "lx06-muse-dialogue-offline-20261227/mail-sender"
BOOT = "4aba9b3a9680822924a59c78540b849a31ff59e0c3f36a5bd0a6f360e29a9ee5"
BINARY = "cc9eae2fa87d97c20b73a30769674e154c47e20142fd6c284c27654708328e93"
CHECK = r"""
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
# 只配置运行中的客户端。直接核对已挂载的 boot0、开机文件和运行程序。
# 避免读取下次启动使用的 NAND 环境，fw_env 读取需要额外的连续内存。
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
    [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
    awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
         END{exit !(n==1 && ok)}' /proc/mounts || exit 10
M=/data/lx06-maintenance
N=/tmp/lx06-route-package
D=/data/lx06-muse
exec 8<"$M"
flock -n 8 || exit 11
for p in "$M" "$N" "$D"; do
    [ ! -L "$p" ] && [ "$(ls -ldn "$p" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ] || exit 12
done
check_file() {
    [ ! -L "$1" ] && [ -f "$1" ] && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
}
check_file "$M/ssh-start.sh" @BOOT@ &&
    check_file "$N/lx06-muse-dialogue" @BINARY@ &&
    [ -f /tmp/lx06-full/run/ready ] && [ -f "$N/dialogue.enabled" ] &&
    [ ! -e /tmp/lx06-muse-switch ] && [ ! -e "$D/.refresh-in-progress" ] &&
    [ ! -e "$D/rejected.json" ] && [ "$(df -k /data | awk 'END{print $4}')" -ge 256 ] || exit 13
[ ! -e /tmp/native_followup/route.pending ] && [ ! -e /tmp/native_followup/duplex.lease ] &&
    [ ! -e /tmp/native_first_busy ] && ! pidof lx06-muse-dialogue >/dev/null || exit 14
"""


def remote(payload=None):
    if not all(re.fullmatch("[a-f0-9]{64}", digest) for digest in (BOOT, BINARY)):
        raise SystemExit("缺少已核对的程序版本。")
    command = CHECK.replace("@BOOT@", BOOT).replace("@BINARY@", BINARY)
    if payload is None:
        command += "echo MAIL_SETUP_READY\n"
    else:
        command += 'exec timeout -t 32 "$N/lx06-muse-dialogue" mail-setup\n'
    return subprocess.run(
        [str(CONNECT), shlex.join(["/bin/sh", "-c", command])],
        input=payload or b"",
        capture_output=True,
        timeout=45,
        check=False,
    )


def pinned_sender():
    fd = os.open(SENDER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o077 or info.st_size > 254):
            raise SystemExit("本机发件地址文件权限不符。")
        address = f.read().decode("ascii").strip()
        if not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9.-]+", address):
            raise SystemExit("本机发件地址格式不符。")
        return address


def recipient(address):
    address = address.strip()
    if (not re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9._+-]{0,63}@muse\.ai", address)
            or ".." in address or ".@" in address):
        raise SystemExit("请粘贴上次测试成功的 Muse 收件地址，域名应为 muse.ai。未发送。")
    return address


def configure(sender, target, key):
    key = key.replace(" ", "")
    if not re.fullmatch(r"[A-Za-z0-9]{16}", key):
        raise SystemExit("需要 Google 生成的 16 位应用专用密码。请勿输入登录密码。")
    payload = json.dumps({"from": sender, "to": recipient(target), "key": key}).encode("ascii")
    result = remote(payload)
    if result.returncode == 0 and result.stdout.strip() == b"MAIL_CONFIGURED_NO_MESSAGE":
        print("配置成功。音箱已验证 Gmail 登录并保存授权，未发邮件。请清空剪贴板。")
        return
    errors = result.stderr.splitlines()
    for code, hint in [
        (b"STOP mail_auth", "Gmail 拒绝登录。请核对创建专用密码的账号与发件地址是否相同。"),
        (b"STOP mail_address_locked", "音箱已锁定原发件地址和收件地址，未更改。"),
        (b"STOP mail_owner", "音箱配对已变更，未更改。"),
        (b"STOP mail_save", "无法确认授权已保存。请检查音箱存储空间。"),
        (b"STOP already_armed", "音箱正在使用。请在通话结束后再试。"),
    ]:
        if code in errors:
            raise SystemExit(hint)
    raise SystemExit("未确认配置成功。请清空剪贴板，只反馈这条提示。")


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("请在 Mac 双击 LX06-Muse-Mail.command，不能从命令行传入密码。")
    sender = pinned_sender()
    print("正在核对音箱。不会开启语音或发送邮件。")
    ready = remote()
    if ready.returncode or ready.stdout.strip() != b"MAIL_SETUP_READY":
        raise SystemExit("音箱忙、版本不符或连接失败。没有读取授权。")
    print("将使用已指定的发件账号。仅当有人说出打开 Muse 的口令且确认休眠时，音箱才会发信。")
    print("请用这个账号打开 https://myaccount.google.com/apppasswords ，创建 LX06 Muse。")
    print("如果页面不可用，先查看 https://myaccount.google.com/signinoptions/two-step-verification")
    print("不要使用 Google 登录密码、短信验证码或备用验证码。")
    print("应用专用密码保存在音箱私有目录中，设备管理员可能读取它。可在 Google 账号中撤销。")
    print("以下输入均不显示。每次输入后按回车。按 Ctrl+C 取消。")
    warnings.simplefilter("error", getpass.GetPassWarning)
    target = recipient(getpass.getpass("粘贴上次收信成功的 Muse 收件地址（域名为 muse.ai）\n"))
    if getpass.getpass("再次粘贴同一收件地址，确认无误\n").strip() != target:
        raise SystemExit("两次收件地址不同。没有读取密码。")
    key = getpass.getpass("粘贴发件账号为 LX06 Muse 生成的 16 位应用专用密码\n")
    print("音箱正在验证登录。请稍候。")
    configure(sender, target, key)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("已中止。请清空剪贴板。") from None
    except (OSError, UnicodeError, EOFError, getpass.GetPassWarning, subprocess.SubprocessError):
        raise SystemExit("本机配置或连接异常。请清空剪贴板。不要发送密码或截图。") from None
