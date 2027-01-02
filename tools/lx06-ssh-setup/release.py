"""只打包审核过的文本文件。没有目录递归、Git 写入或网络操作。"""

import argparse
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import zipfile


NAME = "lx06-ssh-setup-0.1.0"
FILES = (".gitignore", "LICENSE", "README.md", "baseline.py", "lx06_ssh.py",
         "release.py", "test_lx06_ssh_setup.py")
# 此处为补充拦截。唯一的打包入口是上方固定清单。
FORBIDDEN = (
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----",
    rb"(?:ssh-(?:rsa|ed25519)|ecdsa-sha2-\S+)\s+[A-Za-z0-9+/]{32,}",
    rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])",
    rb"(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}",
    rb"/(?:Users|Volumes|home|private/tmp)/[^\s]+",
    rb"(?i)(?:api[_-]?key|token|password)\s*[:=]\s*[\"']?[a-z0-9_./+-]{14,}",
    rb"(?:sk-|ghp_|github_pat_)[a-zA-Z0-9_-]{16,}",
    rb"[A-Za-z0-9+/]{128,}={0,2}",
)


class ReleaseError(Exception):
    pass


def read_source(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not 0 < info.st_size <= 128 * 1024):
            raise ReleaseError("文件类型、链接数或大小异常：" + path.name)
        data = source.read(info.st_size + 1)
    if len(data) != info.st_size or b"\0" in data:
        raise ReleaseError("文件内容异常：" + path.name)
    data.decode("utf-8")
    # RFC 1918 的三个网络定义不是某一台设备的地址。
    inspected = data
    for network in (b"10.0.0.0/8", b"172.16.0.0/12", b"192.168.0.0/16"):
        inspected = inspected.replace(b'"' + network + b'"', b'"network"')
    if any(re.search(pattern, inspected) for pattern in FORBIDDEN):
        raise ReleaseError("文件疑似含敏感信息：" + path.name)
    return data


def build(folder):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as output:
        for name in FILES:
            entry = zipfile.ZipInfo(NAME + "/" + name, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            output.writestr(entry, read_source(folder / name))
    return archive.getvalue()


def publish_local(folder, destination):
    data = build(folder)
    checksum = hashlib.sha256(data).hexdigest()
    destination.mkdir(parents=True, exist_ok=False)
    target = destination / (NAME + ".zip")
    with target.open("xb") as stream:
        stream.write(data)
    with (destination / (target.name + ".sha256")).open("x", encoding="ascii") as stream:
        stream.write(checksum + "  " + target.name + "\n")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="在新的本地目录中生成源码 ZIP 和 SHA-256。")
    parser.add_argument("--out", required=True, type=Path, help="尚不存在的输出目录")
    try:
        result = publish_local(Path(__file__).resolve().parent, parser.parse_args().out)
    except ReleaseError as exc:
        parser.exit(1, str(exc) + "\n")
    except (OSError, UnicodeError):
        parser.exit(1, "打包失败，请检查输入文件、文本编码、文件权限和输出目录。\n")
    print(result.name + " 和对应的 .sha256 已生成。")
