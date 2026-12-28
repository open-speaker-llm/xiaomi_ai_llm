"""配对运行包仅含静态 Rust 程序。根证书已在构建时校验并编入程序。"""

import gzip
import hashlib
import io
from pathlib import Path
import tarfile


def elf(name):
    data = Path(name).read_bytes()
    if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError("需要 AArch64 Linux 程序")
    return data


radio = elf("radio")
worker = elf("target/aarch64-unknown-linux-musl/release/lx06-pair-worker")
if b"pairing.test" in worker or b"BEGIN CERTIFICATE" not in worker:
    raise ValueError("请检查发布构建和公共根证书")

out = io.BytesIO()
with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=5) as gz:
    with tarfile.open(fileobj=gz, mode="w|", format=tarfile.USTAR_FORMAT) as tar:
        entry = tarfile.TarInfo("pair-worker")
        entry.mode = 0o755
        entry.size = len(worker)
        tar.addfile(entry, io.BytesIO(worker))
Path("probe.tgz").write_bytes(out.getvalue())
for name, content in (("radio", radio), ("pair-worker", worker), ("probe.tgz", out.getvalue())):
    print(name, len(content), hashlib.sha256(content).hexdigest())
