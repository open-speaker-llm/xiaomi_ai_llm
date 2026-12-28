"""构建稀疏运行时文件清单。只装入测试必需的模块和本地测试代码。"""

import gzip
import io
import sys
import tarfile
import zipfile
from pathlib import Path as P

base = P("arm/base")
lib = base / "usr/lib"
py = lib / "python3.12"
site = py / "site-packages"
data = {}


def add(name, raw):
    assert name not in data and not name.startswith("/") and ".." not in name
    data[name] = raw.read_bytes() if isinstance(raw, P) else raw


add("loader", base / "lib/ld-musl-armhf.so.1")
add("python", base / "usr/bin/python3.12")
for soname in [
    "libpython3.12.so.1.0",
    "libcrypto.so.3",
    "libssl.so.3",
    "libgcc_s.so.1",
    "libffi.so.8",
    "libz.so.1",
    "libbz2.so.1",
    "liblzma.so.5",
]:
    files = list(lib.glob(soname + "*"))
    assert len(files) == 1
    add("lib/" + soname, files[0])
for name in [
    "_socket","_ssl","array","_bisect",
    "_blake2",
    "_bz2",
    "_datetime",
    "_hashlib",
    "_heapq",
    "_json",
    "_lzma",
    "_opcode",
    "_queue",
    "_random",
    "_struct",
    "binascii",
    "fcntl",
    "math",
    "resource",
    "select",
    "zlib",
]:
    add("lib/" + name + ".so", next((py / "lib-dynload").glob(name + ".*.so")))
add("lib/_cffi_backend.so", next(site.glob("_cffi_backend.*.so")))
for p in (site / "cryptography").rglob("*"):
    if p.is_file() and p.suffix in {".py", ".so"} and "__pycache__" not in p.parts:
        add("lib/" + p.relative_to(site).as_posix(), p)
import py_compile
import tempfile

if sys.version_info[:2] != (3, 12):
    raise SystemExit("Use Python 3.12")
scratch = tempfile.TemporaryDirectory()
output = P(scratch.name) / "entry.pyc"
stream = io.BytesIO()
with zipfile.ZipFile(
    stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
) as z:
    names = [
        "socket","ssl","selectors","__future__",
        "_collections_abc",
        "_weakrefset",
        "abc",
        "ast",
        "base64",
        "bisect",
        "bz2",
        "codecs",
        "codeop",
        "contextlib",
        "copy",
        "copyreg",
        "dataclasses",
        "datetime",
        "dis",
        "enum",
        "fnmatch",
        "functools",
        "genericpath",
        "glob",
        "hashlib",
        "heapq",
        "hmac",
        "inspect",
        "io",
        "ipaddress",
        "keyword",
        "linecache",
        "lzma",
        "ntpath",
        "opcode",
        "operator",
        "os",
        "pathlib",
        "posixpath",
        "queue",
        "random",
        "reprlib",
        "secrets",
        "shutil",
        "stat",
        "string",
        "struct",
        "textwrap",
        "threading",
        "token",
        "tokenize",
        "traceback",
        "types",
        "typing",
        "warnings",
        "weakref",
        "zipimport",
        "_compat_pickle",
        "platform",
        "_sitebuiltins",
        "numbers",
        "_pydatetime",
        "stringprep",
        "uuid",
    ]
    paths = [py / (n + ".py") for n in names if (py / (n + ".py")).is_file()]
    for n in [
        "collections",
        "encodings",
        "json",
        "logging",
        "importlib",
        "re",
        "urllib",
        "concurrent",
    ]:
        paths.extend((py / n).rglob("*.py"))
    for p in sorted(paths):
        if "__pycache__" in p.parts:
            continue
        if "encodings" in p.parts and p.stem not in {
            "__init__",
            "aliases",
            "utf_8",
            "ascii",
            "latin_1",
            "unicode_escape",
            "idna",
        }:
            continue
        logical = p.relative_to(py).as_posix()
        py_compile.compile(
            str(p),
            cfile=str(output),
            dfile="/lib/" + logical,
            doraise=True, optimize=2,
            invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
        )
        entry = zipfile.ZipInfo(logical + "c")
        entry.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(entry, output.read_bytes())
scratch.cleanup()
add("lib/python312.zip", stream.getvalue())
import certifi
import os
os.environ["SSL_CERT_FILE"]=certifi.where()
os.environ["SSL_CERT_DIR"]="/nonexistent"
sys.path.insert(0,"sdk/linux/src")
from musegadget import tls
if tls.check_trust_store()!=[]:raise SystemExit("CA rejected")
add("etc/ca.pem",P(certifi.where()))
add("lib/fetch.py", P("stage/fetch.py"))
for p in P("replay").rglob("*"):
    if "--probe" in sys.argv and "musegadget" not in p.parts:
        continue
    if p.is_file() and p.suffix in {".py", ".json"} and "__pycache__" not in p.parts:
        add("lib/" + p.relative_to("replay").as_posix(), p)
if "--probe" in sys.argv:
    add("lib/probe.py", P(__file__).with_name("probe.py"))


def bundle():
    compressed = io.BytesIO()
    with (
        gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0, compresslevel=5) as out,
        tarfile.open(fileobj=out, mode="w|", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name in sorted(data):
            content = data[name]
            entry = tarfile.TarInfo(name)
            entry.mode = 0o755 if name in {"loader", "python"} else 0o644
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
    return compressed.getvalue()


archive = bundle()
print(
    "EXTRACT_KIB",
    sum((len(d) + 4095) // 4096 * 4 for d in data.values()),
    "ARCHIVE_KIB",
    len(archive) // 1024,
    "FILES",
    len(data),
)
P("probe.tgz" if "--probe" in sys.argv else "runtime.tgz").write_bytes(archive)
P("runtime.manifest").write_text(
    "".join(f"{len(v):8} {k}\n" for k, v in sorted(data.items()))
)
