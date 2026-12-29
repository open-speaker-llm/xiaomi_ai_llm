#!/usr/bin/env python3
"""LX06 机主的离线核对、专用登录密钥和已授权 SSH 首次验证。"""

import argparse
import hmac
import ipaddress
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

import baseline


class SetupError(Exception):
    """只使用可安全展示的固定诊断信息。"""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "参数错误。请在命令或子命令后加 --help 查看用法。\n")


def require_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise SetupError("私有目录必须是当前用户独占的真实目录，权限为 700。")


def profile(name, create=False):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}", name):
        raise SetupError("名称只能用字母、数字、下划线和短横线，首位用字母或数字。")
    root = Path.home() / ".lx06-ssh"
    if create:
        root.mkdir(mode=0o700, exist_ok=True)
    require_directory(root)
    target = root / name
    if create:
        try:
            target.mkdir(mode=0o700)
        except FileExistsError:
            raise SetupError("该名称已经存在。不会覆盖密钥，请换一个名称。") from None
    require_directory(target)
    return target


def read_small(path, *, private=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not 0 < info.st_size <= 16384):
            raise SetupError("需要单一、非空、无链接的普通文件。")
        if private and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise SetupError("请检查本地密钥或主机记录的所有者和权限。")
        data = stream.read(16385)
        if len(data) != info.st_size:
            raise SetupError("读取期间文件发生变化。")
        return data


def public_identity(data):
    """只接受一行标准公钥。由本机 OpenSSH 解析并计算指纹。"""
    lines = data.splitlines()
    fields = lines[0].split() if len(lines) == 1 else []
    if (len(fields) < 2 or fields[0] not in (b"ssh-ed25519", b"ssh-rsa")
            or not re.fullmatch(rb"[a-zA-Z0-9+/]+={0,2}", fields[1])):
        raise SetupError("需要单行 OpenSSH RSA 或 Ed25519 公钥，不能提供私钥。")
    clean = b" ".join(fields[:2])
    result = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", "-"],
                            input=clean + b"\n", capture_output=True, timeout=10)
    parts = result.stdout.split()
    if (result.returncode or len(parts) < 2
            or not re.fullmatch(rb"SHA256:[A-Za-z0-9+/]{43}", parts[1])
            or not parts[0].isdigit() or (fields[0] == b"ssh-rsa" and int(parts[0]) < 2048)):
        raise SetupError("主机或用户公钥无效，RSA 密钥至少需要 2048 位。")
    return clean, parts[1].decode("ascii")


def owner_identity(folder):
    # 客户端私钥只交给 OpenSSH。不要把其内容读入 Python 或写入日志。
    key = (folder / "owner").lstat()
    if (not stat.S_ISREG(key.st_mode) or key.st_uid != os.getuid()
            or key.st_nlink != 1 or key.st_mode & 0o077 or not 0 < key.st_size <= 16384):
        raise SetupError("专用私钥必须由当前用户独占，且权限为 600。")
    if os.path.lexists(folder / "owner-cert.pub"):
        raise SetupError("此工具不使用外部 SSH 证书。")
    return public_identity(read_small(folder / "owner.pub", private=True))


def initialize(name):
    folder = profile(name, create=True)
    # 不把口令放进参数、配置或日志。交给 ssh-keygen 在本机终端询问。
    result = subprocess.run(
        ["ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-C", "lx06-owner", "-f", "owner"],
        cwd=folder, umask=0o077, check=False,
    )
    if result.returncode:
        raise SetupError("本地密钥生成未完成。请用新名称重新开始。")
    os.chmod(folder / "owner.pub", 0o600, follow_symlinks=False)
    owner_identity(folder)
    print(f"已生成专用密钥。仅将 ~/.lx06-ssh/{name}/owner.pub 用于本机授权。")
    print("请由已获授权的维护入口登记公钥，保管好本机私钥。尚未连接音箱。")


def endpoint(host, port):
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        raise SetupError("请输入音箱的局域网 IPv4 地址。") from None
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if not any(ip in ipaddress.IPv4Network(network) for network in networks):
        raise SetupError("只支持单台局域网音箱的私有 IPv4 地址。")
    if not 1 <= port <= 65535:
        raise SetupError("端口应在 1 到 65535 之间。")
    return str(ip) if port == 22 else f"[{ip}]:{port}"


def bind(name, host, port, host_key, fingerprint):
    address = endpoint(host, port)
    folder = profile(name)
    owner, _ = owner_identity(folder)
    public, actual = public_identity(read_small(host_key))
    if public == owner:
        raise SetupError("登录公钥和音箱主机公钥不能相同。")
    if not fingerprint.isascii() or not hmac.compare_digest(actual, fingerprint):
        raise SetupError("主机公钥与独立核实的指纹不一致，停止绑定。")
    try:
        fd = os.open(folder / "known_hosts", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SetupError("此名称已绑定。不会覆盖原有主机记录。") from None
    with os.fdopen(fd, "wb") as target:
        target.write(address.encode("ascii") + b" " + public + b"\n")
    print("已在本机固定主机公钥。尚未连接音箱。")


def pinned_target(folder):
    record = read_small(folder / "known_hosts", private=True)
    match = re.fullmatch(rb"(?:([0-9.]+)|\[([0-9.]+)\]:([0-9]{1,5})) ([^\r\n]+)\n", record)
    if not match:
        raise SetupError("主机记录无效，需要单一地址和主机公钥。")
    host = (match[1] or match[2]).decode("ascii")
    port = int(match[3] or b"22")
    canonical = endpoint(host, port)
    key, _ = public_identity(match[4])
    if record != canonical.encode("ascii") + b" " + key + b"\n":
        raise SetupError("主机记录格式异常。")
    return host, port


# 固定命令，只输出身份和挂载状态。没有交互 Shell 或自定义命令选项。
IDENTITY_CHECK = r"""set -e
id -u
micocfg_model
uci -c /usr/share/mico get version.version.ROM
board=$(fw_env -g board_id)
slot=$(fw_env -g boot_part)
printf '%s\n%s\n' "$board" "$slot"
awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" &&
  (","$4",")~/,ro,/ && (","$4",")!~/,rw,/)} END{if(n==1 && ok)print "mtdblock4-ro"}' /proc/mounts
"""


def ssh_args(host, port, legacy_rsa):
    endpoint(host, port)
    options = [
        "StrictHostKeyChecking=yes", "UserKnownHostsFile=./known_hosts",
        "GlobalKnownHostsFile=/dev/null", "UpdateHostKeys=no", "VerifyHostKeyDNS=no",
        "IdentityFile=./owner",
        "PreferredAuthentications=publickey", "IdentitiesOnly=yes", "IdentityAgent=none",
        "PasswordAuthentication=no", "KbdInteractiveAuthentication=no",
        "ForwardAgent=no", "ClearAllForwardings=yes", "ConnectTimeout=6", "ConnectionAttempts=1",
    ]
    if legacy_rsa:
        options += ["HostKeyAlgorithms=+ssh-rsa", "PubkeyAcceptedAlgorithms=+ssh-rsa"]
    command = ["ssh", "-F", "/dev/null", "-T", "-n", "-p", str(port)]
    for option in options:
        command.extend(["-o", option])
    return command + ["root@" + host, IDENTITY_CHECK]


def verify(name, legacy_rsa=False):
    folder = profile(name)
    owner_identity(folder)
    host, port = pinned_target(folder)
    result = subprocess.run(ssh_args(host, port, legacy_rsa), cwd=folder, capture_output=True,
                            timeout=60, check=False, env={**os.environ, "LC_ALL": "C"})
    if result.returncode:
        error = result.stderr.lower()
        if b"host key verification failed" in error or b"identification has changed" in error:
            raise SetupError("主机身份检查失败。保留原记录，重新独立核对设备。")
        if b"permission denied" in error:
            raise SetupError("公钥未获授权或私钥不可用。没有尝试密码登录。")
        if b"no matching host key type" in error or b"no mutual signature" in error:
            raise SetupError("SSH 算法协商失败。请先核实设备支持的算法。")
        raise SetupError("未完成连接或只读检查。请核对维护服务、网络和端口。")
    expected = ["0", baseline.MODEL, baseline.ROM, baseline.BOARD, baseline.SLOT, "mtdblock4-ro"]
    if result.stdout.splitlines() != [value.encode("ascii") for value in expected]:
        raise SetupError("登录身份、机型、固件、板号、启动槽或挂载结果与记录不符。")
    print("VERIFY_OK  已授权的 root SSH 与 LX06 1.94.14、板号 3、boot0、只读 system0 一致。")
    print("请让小爱报时，另行确认唤醒和语音。此结果不证明断电后仍可登录。")


def cli():
    parser = Parser(description="LX06 机主工具。只核对本地材料和已获授权的 SSH，不开启服务。")
    subs = parser.add_subparsers(dest="action", required=True)
    check = subs.add_parser("check", help="离线核对固件，打印可分享的比对结果")
    check.add_argument("--model", required=True, help="机身标注的型号")
    check.add_argument("--firmware", required=True, help="小爱音箱 App 显示的固件版本")
    check.add_argument("--board", help="已知板号，可省略")
    check.add_argument("--slot", help="已知启动槽，可省略")
    check.add_argument("--boot0", type=Path, help="本地 boot0 原始逻辑分区副本")
    check.add_argument("--system0", type=Path, help="本地 system0 原始逻辑分区副本")
    check.add_argument("--rootfs", type=Path, help="本地已解包的原厂系统目录，仅比对八个文件")
    for action, text in (("init", "本机生成独立的用户密钥"), ("bind", "离线核对并固定音箱主机公钥"),
                         ("verify", "对已授权的单台音箱执行一次只读 SSH 检查")):
        command = subs.add_parser(action, help=text)
        command.add_argument("--name", required=True, help="本机使用的音箱别名，例如 desk")
        if action == "bind":
            command.add_argument("--host", required=True, help="局域网 IPv4 地址")
            command.add_argument("--port", required=True, type=int, help="已知的 SSH 服务端口")
            command.add_argument("--host-key", required=True, type=Path, help="音箱的 OpenSSH 主机公钥文件")
            command.add_argument("--fingerprint", required=True, help="经独立可信渠道确认的 SHA256 指纹")
        if action == "verify":
            command.add_argument("--legacy-rsa", action="store_true", help="仅本次兼容已确认的旧版 RSA 设备")
    return parser


def main(argv=None):
    args = vars(cli().parse_args(argv))
    action = args.pop("action")
    try:
        if action == "check":
            status, report = baseline.report(**args)
            print(report)
            if status == "outside":
                print("超出已核对范围或文件不匹配。保留原厂状态，不要套用其他版本。")
                return 3
            if status == "incomplete":
                print("缺少板号或启动槽。请勿为补齐信息而拆机。")
                return 3
            print("所填信息和已提供的文件符合参考记录。未检查实机或 SSH 状态。")
        else:
            {"init": initialize, "bind": bind, "verify": verify}[action](**args)
        return 0
    except SetupError as exc:
        print(str(exc), file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("本次检查超时，已停止。", file=sys.stderr)
    except (OSError, ValueError):
        print("操作未完成。请核对 OpenSSH、私有目录权限和输入文件。", file=sys.stderr)
    except KeyboardInterrupt:
        print("已中止。", file=sys.stderr)
        return 130
    return 2


if __name__ == "__main__":
    sys.exit(main())
