"""准备已核验的 ARMv7 运行库。只读取固定 SHA-256 清单中的包，提取 Python 和共享库。"""

import hashlib
import io
import os
import re
import tarfile
import time
from pathlib import Path as P
from urllib.request import urlopen

def download(name):
    url = "https://dl-cdn.alpinelinux.org/alpine/v3.23/main/armv7/" + name
    for attempt in range(3):
        try:
            with urlopen(url, timeout=40) as response:
                return response.read(12_000_000)
        except OSError:
            if attempt == 2:
                raise SystemExit(f"下载 {name} 超时或失败。请保留构建目录，稍后重试。") from None
            time.sleep(2 ** attempt)


if not __debug__:
    raise SystemExit("需要启用断言")
root = P("arm")
root.mkdir(exist_ok=True)
files = P(__file__).with_name("apk.sha256").read_text().splitlines()
for item in files:
    checksum, name = item.split()
    if not re.fullmatch(r"[a-z0-9+_.-]+\.apk", name):
        raise SystemExit("bad name")
    target = root / name
    if not target.exists():
        payload = download(name)
        if hashlib.sha256(payload).hexdigest() != checksum:
            raise SystemExit("download hash error")
        target.write_bytes(payload)
    data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise SystemExit("local file mismatch")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz", ignore_zeros=True) as tar:
        for m in tar:
            if not m.isfile() or not m.name.startswith(
                ("lib/", "usr/lib/", "usr/bin/python3.12")
            ):
                continue
            path = root / "base" / m.name
            if not path.resolve().is_relative_to((root / "base").resolve()):
                raise SystemExit("path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(tar.extractfile(m).read())
            # 保留上游文件时间，避免重复解包造成 .pyc 头和归档摘要变化。
            os.utime(path, (int(m.mtime), int(m.mtime)))
    print("OK", name)
