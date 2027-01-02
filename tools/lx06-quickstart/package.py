"""从经过 SHA-256 核对的 V8 修订 4 产物生成快装包。只写本地新文件。"""

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "device/muse"))
from pairing import pair
from speaker_layout import MODELS, launcher_guard

TITLE = "lx06-1.94.14-quick-preview.3"
V8 = "lx06-multimodel-persistent-v8-preview"
V8_SHA = "3730d311a51a65cf86f111dcec845cb6b05592aec0afba74c03f1470dd0e814e"
RUN_SHA = "8ab190652340afddc04b934e1e213b9cabeb71cbf13ea5c6a05f47ec532bda87"
TASKS = (
    "device.sh",
    "stage.sh",
    "stock.sh",
    "sdk-save.sh",
    "gateway.sh",
    "voice-status.sh",
    "voice-stage.sh",
    "voice-verify.sh",
    "voice-install.sh",
    "voice-rollback.sh",
    "voice-recover.sh",
    "session",
)
FORBIDDEN = re.compile(
    rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY|/Users/|/Volumes/|192\.168\.\d+\.\d+|"
    rb"mgst_[A-Za-z0-9_-]{43}|sk-[A-Za-z0-9]{20,}|github_pat_[a-zA-Z0-9_]{25,}"
)
BAD_EXT = (
    ".img",
    ".bin",
    ".raw",
    ".zip",
    ".pub",
    ".pem",
    ".key",
    ".env",
    ".dylib",
    ".dtb",
    ".squashfs",
    ".log",
    ".pyc",
    ".ppk",
    ".p12",
    ".pfx",
    ".der",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def inspect(name, data):
    path = PurePosixPath(name)
    check(
        not path.is_absolute()
        and not any(p.startswith(".") for p in path.parts)
        and "\\" not in name
        and ":" not in name
        and path.as_posix() == name
        and path.name.lower()
        not in {
            "authorized_keys",
            "id_rsa",
            "id_ed25519",
            "known_hosts",
            "host_key",
            "api_key",
            "sdk_token",
            "identity.json",
            "pairing.json",
            "auth.headers",
            "device-verified.json",
            "serial",
            "serialno",
            "rc.local",
            "update",
        }
        and (
            not name.lower().endswith(BAD_EXT)
            or (
                name == "full.env"
                and sha(data)
                == "41115910d4b8fadad04ba81c1baaeac889e01beb26db169cc5eb9d18d6b100f5"
            )
        )
        and not FORBIDDEN.search(data),
        "归档检查未通过 " + name,
    )


def unpack(data):
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for item in tar:
            check(item.isfile() and item.name not in out, "归档成员重复或类型错误")
            content = tar.extractfile(item).read()
            inspect(item.name, content)
            out[item.name] = content
    return out


def archive(files, executable):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(files.items()):
            inspect(name, data)
            item = tarfile.TarInfo(name)
            item.mode = 0o700 if name in executable else 0o600
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    return buf.getvalue()


def material(path):
    data = path.read_bytes()
    check(sha(data) == V8_SHA, "需要固定的 V8 修订 4 ZIP，不能复用未知预览包")
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for member in z.infolist():
            name = member.filename.removeprefix(V8 + "/")
            if name in (
                "source/device/ettsc/deploy.sh",
                "source/device/ettsc/.gitignore",
            ):
                continue  # 旧部署脚本含开发机地址，不属于构建输入。
            if name.startswith(("licenses/", "source/")) or name in (
                "LICENSE",
                "THIRD-PARTY.md",
            ):
                content = z.read(member)
                if name == "source/ettsc-sources.sha256":
                    content = b"".join(
                        l
                        for l in content.splitlines(keepends=True)
                        if not l.endswith((b"deploy.sh\n", b".gitignore\n"))
                    )
                inspect(name, content)
                files[name] = content
        run = z.read(V8 + "/lx06-multimodel-persistent-v8.run")
    check(sha(run) == RUN_SHA, "音箱程序摘要不符")
    size = int(re.search(rb"\nsize=(\d+)\n", run)[1])
    parts = unpack(run[-size:])
    return files, parts


def change(data, source, target):
    check(data.count(source) == 1, "配对模板已变更，请重新核对 " + source)
    return data.replace(source, target)


def pairing(files, parts, tasks, work):
    # 放宽等待手机发现设备的时间。手机建立连接后沿用 SDK 会话的认证时限。
    for name, content in files.items():
        if name.startswith(("source/bluez/", "source/sdk/", "source/stage/")):
            path = work / name[7:]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    source = files["source/stage/probe.c"].decode()
    for old, new in [
        ("alarm(165)", "alarm(745)"),
        ("alarm(160)", "alarm(740)"),
        ("now_ms() + 98000", "now_ms() + 695000"),
    ]:
        source = change(source, old, new)
    files["source/stage/probe.c"] = source.encode()
    (work / "stage/probe.c").write_text(source)
    # 上游依赖取自已经整体校验的源码快照，无需 .git 或联网检出。
    script = files["source/stage/build.sh"].decode()
    script = "set -eu\n" + script[script.index("b=bluez/src/shared") :]
    files["source/stage/build-quick.sh"] = script.encode()
    subprocess.run(["sh", "-eu"], cwd=work, input=script.encode(), check=True)
    pair_files = unpack(parts["pair.tar"])
    check({n: sha(d) for n, d in pair_files.items()} == pair.PINS, "配对输入不符")
    radio = (work / "radio").read_bytes()
    check(
        radio[:6] == b"\x7fELF\x02\x01" and radio[18:20] == b"\xb7\0",
        "蓝牙程序架构不符",
    )
    pair_files["radio"] = radio
    parts["pair.tar"] = archive(pair_files, {"radio"})
    session = files["source/pairing/session.sh"].decode()
    for old, new in [
        ("sleep 113", "sleep 718"),
        ("advertise 85 ", "advertise 600 "),
        ('"$i" -lt 90', '"$i" -lt 690'),
        ('"$i" = 36', '"$i" = 300'),
        ("advertise 48 ", "advertise 300 "),
    ]:
        session = change(session, old, new)
    files["source/pairing/session.sh"] = session.encode()
    for label, allow in (("off", "no"), ("pause", "yes")):
        code = MODELS.render(session).replace("@UNPACK@", pair.UNPACK)
        for key, value in {
            "ARCHIVE": sha(parts["pair.tar"]),
            "WORKER": pair.WORKER,
            "BOOT": MODELS.boot,
            "ROUTE": MODELS.route,
            "LAUNCHER": launcher_guard(MODELS),
            "ALLOW_PAUSE": allow,
        }.items():
            code = code.replace("@" + key + "@", value)
        check(not re.search("@[A-Z_]+@", code), "配对脚本占位符未填")
        tasks[f"pair-{label}.sh"] = code.encode()


def manifest(files):
    return "".join(f"{sha(d)}  {n}\n" for n, d in sorted(files.items())).encode()


CLIENTS = {
    "base": "900ebdf6430966c9a57f155528c9536165ec78f2ec9e7bc1ad9a685f8dbeafce",
    "voice": "ed4967e7308309ba9e85733c6f6e2c1ae7dd4ee27d509d0b5219afa253062ea9",
    "muse": "8e6e65d95b48fce7f861ff44b205023bdf474c23a451334e7989bae27b8bca0a",
}


def scan_payload(name, content):
    import lzma

    inspect(name, content)
    if name.endswith((".tar", ".tgz", ".tar.xz")):
        with tarfile.open(fileobj=io.BytesIO(content)) as tar:
            for item in tar:
                check(item.isfile(), "非普通运行文件 " + item.name)
                scan_payload(item.name, tar.extractfile(item).read())
    elif name.endswith(".xz"):
        inspect(name, lzma.decompress(content))


def build(path, clients):
    import runtime

    binaries = {}
    for name, digest in CLIENTS.items():
        data = (clients / (name + "-client")).read_bytes()
        check(sha(data) == digest, "快装程序版本错误 " + name)
        binaries[name] = data
    files, parts = material(path)
    original = unpack(parts.pop("tasks.tar"))
    tasks = {n: original[n] for n in TASKS}
    with tempfile.TemporaryDirectory() as temp:
        pairing(files, parts, tasks, Path(temp))
    for name in ("manage.sh", "guard.sh", "voice-boot.sh"):
        tasks[name] = (HERE / name).read_bytes()
    runtime.refresh(parts, tasks, binaries)
    tasks["base.sha256"] = manifest(
        {**unpack(parts["base.tar"]), "base.tar": parts["base.tar"]}
    )
    for name, data in tasks.items():
        if name.endswith(".sh"):
            subprocess.run(["sh", "-n"], input=data, check=True)
    tasks["tasks.sha256"] = manifest(tasks)
    parts["tasks.tar"] = archive(tasks, {"session"})
    for name, content in parts.items():
        scan_payload(name, content)
    files.update(parts)
    for name in ("guard.sh", "manage.sh"):
        files[name] = tasks[name]
    for name in ("quick.py", "usb_stock.py", "windows_usb.py"):
        files[name] = (HERE / name).read_bytes()
    files["baseline.py"] = (HERE.parent / "lx06-ssh-setup/baseline.py").read_bytes()
    files["README.txt"] = change(
        (ROOT / "docs/getting-started/lx06-quick.md").read_text(),
        "../testing/lx06-quick-validation.md",
        "CHECKLIST.md",
    ).encode()
    files["USB.md"] = (ROOT / "docs/getting-started/lx06-usb.md").read_bytes()
    files["README.txt"] = files["README.txt"].replace(b"(lx06-usb.md)", b"(USB.md)")
    checklist = (ROOT / "docs/testing/lx06-quick-validation.md").read_text()
    checklist = checklist.replace("../getting-started/lx06-usb.md", "USB.md")
    github = (
        "https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/codex/lx06-quickstart/"
    )
    checklist = checklist.replace("../getting-started/lx06-quick.md", "README.txt")
    for link in (
        "lx06-quick-progress.md",
        "2026-11-10-lx06-ssh.md",
        "../../tools/lx06-quickstart/README.md",
        "../getting-started/bringup.md",
    ):
        path = (ROOT / "docs/testing" / link).resolve().relative_to(ROOT)
        checklist = checklist.replace("](" + link, "](" + github + path.as_posix())
    files["CHECKLIST.md"] = checklist.encode()
    credits = files["THIRD-PARTY.md"].decode()
    files["THIRD-PARTY.md"] = (
        (HERE / "NOTICE.md").read_bytes()
        + b"\n"
        + credits[credits.index("- [项目源码") :].encode()
    )
    files["SHA256SUMS"] = manifest(files)
    return files


def package(files, root):
    import audit_quick

    audit_quick.bundle_files(files)
    target = root / (TITLE + ".zip")
    for name, content in files.items():
        inspect(name, content)
    root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x") as z:
        for name, content in sorted(files.items()):
            item = zipfile.ZipInfo(TITLE + "/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            z.writestr(item, content, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        check(
            z.testzip() is None and len(z.infolist()) == len(files), "ZIP 读回校验失败"
        )
    digest = manifest({target.name: target.read_bytes()})
    with target.with_suffix(".zip.sha256").open("xb") as f:
        f.write(digest)
    print(digest.decode().strip())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v8_zip", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(build(args.v8_zip, args.clients), args.output)
