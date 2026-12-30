"""电脑端安装工具共用的 SSH 传输。标准输入依次承载脚本和原始负载。"""
import hashlib
import shlex


def frame(script, payload=b""):
    # SSH 命令只含长度和摘要。dd 每次读一个字节，避免预读后面的二进制数据。
    # 仅将已知的安装脚本暂存到 /tmp，文件和凭据仍由原脚本直接从 stdin 读取。
    code = script.encode("utf-8")
    loader = f"""set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
umask 077
ulimit -c 0
f=$(mktemp /tmp/lx06-script.XXXXXX)
trap 'rm -f "$f"' EXIT
trap 'exit 130' HUP INT TERM
dd bs=1 count={len(code)} of="$f" 2>/dev/null
[ "$(sha256sum <"$f" | cut -d' ' -f1)" = {hashlib.sha256(code).hexdigest()} ] || exit 61
/bin/sh -n "$f"
/bin/sh "$f"
"""
    command = shlex.join(["/bin/sh", "-c", loader])
    if len(command.encode()) > 512:
        raise ValueError("SSH 引导命令过长")
    return command, code + payload
