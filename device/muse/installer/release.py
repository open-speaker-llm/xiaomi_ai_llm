"""在构建端制作多模型语音助手的持久安装版预览 ZIP。只收录明确列出的文件，不发布到网络。"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build

ROOT = build.ROOT
sys.path.insert(0, str(ROOT / "tools/lx06-route"))
import bundle_trial
from build_package import read, verified

TITLE = Path(build.NAME).stem + "-preview"
BLUEZ = "fc302ab6774cbf2ad20bd7a020bb0eff353863de"
SDK = "e09d853cb949c707c443a98f8463cd83226885dc"


def git_source(repo, commit, names):
    # 从指定版本的 Git 对象读取。不要打包工作目录、测试日志或 .git。
    # 稀疏检出中 git archive 可能读取未下载的无关对象。
    index = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", commit, "--", *names],
                                    env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})
    for row in index.decode().splitlines():
        meta, name = row.split("\t")
        mode, kind, digest = meta.split()
        if not mode.startswith("100") or kind != "blob" or not (
                name in names or name.endswith((".h", ".c", ".py"))):
            continue
        data = read(repo / name)
        if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != digest:
            raise ValueError("上游源码与固定提交不同")
        yield "source/" + repo.name + "/" + name, data


def notices(pairing, xz):
    yield from bundle_trial.materials(xz)
    # Zig 0.16.0 的独立发行包与系统包目录结构不同。只随附已核对的两份许可。
    zig = Path(os.environ.get("ZIG_ROOT") or Path(shutil.which("zig")).resolve().parent)
    if not (zig / "LICENSE").is_file() and zig.name == "bin":
        zig = zig.parent
    lib = zig / "lib"
    if (lib / "zig").is_dir():
        lib = lib / "zig"
    yield "licenses/zig/LICENSE", verified(
        zig / "LICENSE", "5c537d6853e005298a285d508cff9ac7192cea23576c840d485b2b586a7ff177")
    yield "licenses/musl/COPYRIGHT", verified(
        lib / "libc/musl/COPYRIGHT", "f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af")
    for project in ("muse", "doubao"):
        meta = json.loads(subprocess.check_output(
            ["cargo", "metadata", "--format-version", "1", "--locked", "--offline",
             "--filter-platform", bundle_trial.TARGET], cwd=ROOT / "device" / project))
        rows = []
        for dep in sorted(meta["packages"], key=lambda item: item["id"]):
            if not dep["source"]:
                continue
            base = Path(dep["manifest_path"]).parent
            name = dep["name"] + "-" + dep["version"]
            paths = sorted(p for p in base.iterdir() if p.is_file() and
                           p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "UNLICENSE")))
            if not paths:
                raise ValueError("缺少依赖声明 " + name)
            for path in paths:
                yield "licenses/" + name + "/" + path.name, read(path)
            rows.append(f"{name}  {dep['license']}\n")
        yield "licenses/" + project + ".txt", "".join(rows).encode()
    yield from git_source(pairing / "bluez", BLUEZ, ["COPYING", "COPYING.LIB", "lib", "src/shared"])
    modules = ("__init__", "ble_framing", "ble_setup", "config", "identity", "pairing", "server_hosts")
    yield from git_source(pairing / "sdk", SDK, [
        "LICENSE", "xplat/mg_link_setup/include", "protocols/mgcommands.h",
        "linux/tests/vectors/link_pairing_v5.json",
        *("linux/src/musegadget/" + n + ".py" for n in modules)])
    stage = HERE.parent / "pairing/stage"
    for name in ("apk.sha256", "build.sh", "deps.py", "fetch.py", "fixtures.py", "pack.py",
                 "probe.c", "probe.py", "replay.py", "vault.h", "watch.c"):
        yield "source/stage/" + name, read(stage / name)
    for name in ("assistant.sh", "header.sh", "cleanup.sh", "device.sh", "resources.sh", "preflight.sh",
                 "input.c", "stream.zig", "receive.sh", "build.py", "release.py"):
        yield "source/installer/" + name, read(HERE / name)
    for name in ("build.sh", "pair.py", "session.sh"):
        yield "source/pairing/" + name, read(stage.parent / name)
    yield "source/build_public_runtime.sh", read(ROOT / "tools/lx06-route/build_public_runtime.sh")
    rows = []
    for line in (stage / "apk.sha256").read_text().splitlines():
        checksum, name = line.split()
        if not re.fullmatch(r"[a-z0-9+_.-]+\.apk", name):
            raise ValueError("未知的依赖路径")
        raw = verified(pairing / "arm" / name, checksum)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz", ignore_zeros=True) as apk:
            info = dict(s.split(" = ", 1) for s in apk.extractfile(".PKGINFO").read().decode().splitlines()
                        if " = " in s)
            rows.append(f"{name}  {info['license']}\nhttps://gitlab.alpinelinux.org/alpine/aports/-/tree/"
                        f"{info['commit']}/main/{info['origin']}\n")
            for f in apk:
                if f.isfile() and Path(f.name).name.startswith(("LICENSE", "COPYING")):
                    yield "licenses/alpine/" + name + "/" + Path(f.name).name, apk.extractfile(f).read()
    yield "licenses/alpine/packages.txt", "".join(rows).encode()
    python = os.environ["MUSE_TEST_PYTHON"]
    cmd = ("from importlib.metadata import distribution; d=distribution('certifi');"
           "assert d.version=='2026.11.20';"
           "print(next(i.locate() for i in d.files if i.name.startswith('LICENSE')))")
    cert = Path(subprocess.check_output([python, "-I", "-c", cmd], text=True).strip())
    yield "licenses/certifi/LICENSE", read(cert)


def write_package(items, path):
    # 固定时间、权限、顺序。安装包以外的说明和对应源码只留在电脑端。
    files = {}
    for name, data in items:
        if (name.startswith(("/", ".")) or "\\" in name or ".." in Path(name).parts
                or any(c.isspace() for c in name) or name == "SHA256SUMS"):
            raise ValueError("非法归档路径 " + name)
        if files.setdefault(name, data) != data:
            raise ValueError("文件重名 " + name)
    files["SHA256SUMS"] = "".join(f"{build.sha(files[n])}  {n}\n" for n in sorted(files)).encode()
    with zipfile.ZipFile(path, "x") as archive:
        for name in sorted(files):
            item = zipfile.ZipInfo(TITLE + "/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            archive.writestr(item, files[name], compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip():
            raise ValueError("压缩包校验失败")
    return f"{build.sha(path.read_bytes())}  {path.name}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "doubao", "work", "pairing", "xz", "dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.dest.mkdir(mode=0o700)
    parts = list(build.build(args.inputs, args.doubao, args.work, args.pairing))
    for name, data in parts:
        with (args.dest / name).open("xb") as file:
            file.write(data)
        if name != build.PROBE:
            subprocess.run(["sh", str(args.dest / name), "--check"], check=True)
    sums = "".join(f"{build.sha(data)}  {name}\n" for name, data in parts)
    (args.dest / "SHA256SUMS").write_text(sums)
    docs = [("README.txt", read(HERE / "QUICKSTART.txt")), ("THIRD-PARTY.md", read(HERE / "THIRD-PARTY.md"))]
    dest = args.dest / (TITLE + ".zip")
    check = write_package([*parts, *docs, *notices(args.pairing, args.xz)], dest)
    (args.dest / (dest.name + ".sha256")).write_text(check)
    print(check, end="")


if __name__ == "__main__":
    main()
