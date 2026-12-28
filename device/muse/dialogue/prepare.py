"""只在新的工作目录中生成试验版。正式源码与设备保持原样。"""

import hashlib
import sys
import tarfile
from pathlib import Path

from extend import extend_doubao

INPUTS = {
    "cargo-cache.tar.gz": "252c8caed10138add54b9ad56c84319a135e2076ee2c2f5dbbb86568c5c7cb35",
    "duplex10-source.tar": "a4cb86494e518da7d61e6ae19921877b51a341a4ca62008b9c9ad5a757f1292d",
    "route-base.tar": "d47cb3679fb8745fa46a54c60fc5b7ce726b577b299195bbd0554e0415663758",
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def route(work, base):
    for name, expected in INPUTS.items():
        if sha(base / name) != expected:
            raise ValueError("基线不匹配 " + name)
    work.mkdir(mode=0o700)
    for name, dest in [
        ("duplex10-source.tar", work),
        ("cargo-cache.tar.gz", work / "cargo"),
    ]:
        with tarfile.open(base / name) as f:
            f.extractall(dest, filter="data")
    extend_doubao(work)


if __name__ == "__main__":
    route(Path(sys.argv[1]), Path(sys.argv[2]))
