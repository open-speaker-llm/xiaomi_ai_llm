"""LX06 原厂文件的离线比对。仅读取固定文件，不解包、不挂载、不执行。"""

import hashlib
import os
from pathlib import Path
import re
import stat


MODEL = "LX06"
ROM = "1.94.14"
BOARD = "3"
SLOT = "boot0"
MIB = 1024 * 1024

# 原厂完整逻辑分区。拒绝截短、压缩、带 OOB 或修改过的副本。
PARTITIONS = {
    "boot0": (6 * MIB, "d83bc1f875a100169f37c91b418573c9f4a527d5fcb62b208a8aef299d5bd3aa"),
    "system0": (40 * MIB, "9b3462d7799e9f740f1ee6deebe38f273c657498dd1b9db43b81429a8f70e8ae"),
}

# 与项目 tools/lx06-route/lx06-compare.sh 的 1.94.14 基准一致。
VOICE_FILES = {
    "usr/bin/mipns-xiaomi": "45d5f4d42da1b701e58f8a4b7d9542938f1ddb0af9999852f07523ac16d006c7",
    "usr/bin/mico_aivs_lab": "e7d03a1ddc5cd95caabfe6b87b0114236d2f54de07fd66b4e1f738252132f606",
    "usr/lib/libxaudio_engine.so": "ae3f7ca5502f74eb88d2001253cb0c3cd4fdb9d6e860c902b44964f0aa2dc65c",
    "usr/lib/libmdspeech.so": "d8b48a1fc0f5032cae47801ff2e265dfddef2e7e50e870b64e48aeff64cc2e4a",
    "usr/lib/libaivs_sdk.so": "6ba3668e9fc39d5580bfd0ee79bee1b54e1f6ee76a13dee805a3c945e4a5eb45",
    "usr/lib/libaivs-message-util.so": "c0fc1b551e20962e6dceeb4b1a24b3d8a454e19bec8fd692f2229241691a0c31",
    "etc/init.d/pns": "911e6326b7862f832fc037e04eb2236b1ed38968b417647ae00cbdad0052d0ac",
    "etc/init.d/mico_aivs_lab": "cc17eb3e7b4981098aa145c88804be57dbd931fb0cf7dd9ea19fafd7a432c819",
}


def compare_at(folder, relative, expected, size=None):
    """逐级拒绝符号链接。仅读取目录内的普通文件。"""
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        return "unreadable"
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    maximum = size if size is not None else 64 * MIB
    try:
        parent = os.open(folder, flags | os.O_DIRECTORY)
        parts = path.parts
        try:
            for part in parts[:-1]:
                child = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
                os.close(parent)
                parent = child
            item = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(item.st_mode):
                return "unreadable"
            fd = os.open(parts[-1], flags, dir_fd=parent)
        finally:
            os.close(parent)
        with os.fdopen(fd, "rb") as data:
            info = os.fstat(fd)
            if not os.path.samestat(item, info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return "unreadable"
            if (size is not None and info.st_size != size) or info.st_size > maximum:
                return "different"
            digest = hashlib.sha256()
            count = 0
            while count < info.st_size:
                chunk = data.read(min(MIB, info.st_size - count))
                if not chunk:
                    return "unreadable"
                digest.update(chunk)
                count += len(chunk)
            if data.read(1) or os.fstat(fd).st_mtime_ns != info.st_mtime_ns:
                return "unreadable"
            return "same" if digest.hexdigest() == expected else "different"
    except (OSError, ValueError):
        return "unreadable"


def report(model, firmware, board=None, slot=None, boot0=None, system0=None, rootfs=None):
    """仅返回固定标签和版本数字，不输出原始输入、路径或设备摘要。"""
    version = firmware if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){2}", firmware) else "other"
    model = MODEL if model == MODEL else "other"
    board = "unknown" if board is None else BOARD if board == BOARD else "other"
    slot = "unknown" if slot is None else slot if slot in ("boot0", "boot1") else "other"
    rows = ["LX06_OFFLINE_V1", f"model={model} rom={version} board={board} slot={slot}"]
    mismatched = model != MODEL or version != ROM or board == "other" or slot not in (SLOT, "unknown")
    incomplete = "unknown" in (board, slot)
    if model == MODEL:
        for name, path in (("boot0", boot0), ("system0", system0)):
            if path is None:
                continue
            size, expected = PARTITIONS[name]
            path = Path(path)
            state = compare_at(path.parent, path.name, expected, size) if path.name else "unreadable"
            rows.append(f"{name}={state}")
            mismatched |= state != "same"
        if rootfs is not None:
            for name, expected in VOICE_FILES.items():
                state = compare_at(rootfs, name, expected)
                rows.append(f"/{name}={state}")
                mismatched |= state != "same"
    status = "outside" if mismatched else "incomplete" if incomplete else "declared-match"
    rows.extend([f"result={status}", "END_LX06_OFFLINE"])
    return status, "\n".join(rows)
