"""在独立构建目录移除 V8 旧中转地址，重编译依赖运行清单的程序。"""

import io
import lzma
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

from package import ROOT, archive, check, manifest, material, sha, unpack

sys.path.insert(0, str(ROOT / "tools/lx06-route"))
import build_package
import build_release

TARGET = "aarch64-unknown-linux-musl"
CERT = "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1"


def compressed(data):
    return lzma.compress(
        data,
        check=lzma.CHECK_CRC32,
        filters=[
            {"id": lzma.FILTER_ARM},
            {"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 1048576},
        ],
    )


def clean_core(blob):
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:xz") as tar:
        files = {item.name: tar.extractfile(item).read() for item in tar}
    check(build_package.archive(files) == blob, "原始运行包布局不同")
    client = files["native_first_client.sh"]
    new, count = re.subn(
        rb'(?m)^SERVER="\$\{SERVER:-http://(?:[0-9]+\.){3}[0-9]+:8080\}"$',
        b'SERVER="${SERVER:-http://127.0.0.1:8080}"',
        client,
    )
    check(count == 1, "未找到唯一旧中转地址")
    files["native_first_client.sh"] = new
    files["manifest.sha256"] = files["manifest.sha256"].replace(
        sha(client).encode(), sha(new).encode()
    )
    return build_package.archive(files), files


def cargo(folder, output, env, muse=False):
    env = {
        **os.environ,
        **env,
        "CARGO_NET_OFFLINE": "true",
        "CARGO_TARGET_DIR": str(output),
        "CARGO_ZIGBUILD_CACHE_DIR": str(output / "zigbuild"),
        "XDG_CACHE_HOME": str(output / "cache"),
    }
    for key in ("CARGO_ENCODED_RUSTFLAGS", "LX06_DUPLEX10_LEGACY"):
        env.pop(key, None)
    home = Path(env.get("CARGO_HOME", Path.home() / ".cargo")).resolve()
    root = folder.parents[1]
    env["RUSTFLAGS"] = (
        f"--remap-path-prefix={home}=/build/cargo --remap-path-prefix={root}=/build/quick"
    )
    if muse:
        env["RUSTFLAGS"] += " -Clinker=rust-lld"
        subprocess.run(["cargo", "fmt"], cwd=folder, env=env, check=True)
    subprocess.run(
        ["cargo", "zigbuild", "--locked", "--offline", "--release", "--target", TARGET],
        cwd=folder,
        env=env,
        check=True,
    )
    binary = (
        output / TARGET / "release" / ("lx06-muse" if muse else "doubao-voice")
    ).read_bytes()
    check(
        binary.startswith(b"\x7fELF") and binary[18:20] == b"\xb7\0", "运行程序架构不符"
    )
    return binary


def compile_clients(parts, work, cert):
    check(sha(cert.read_bytes()) == CERT, "请使用 V8 相同版本的 certifi CA 公共证书包")
    source, dialogue = build_release.prepare(work, public=True)
    base = unpack(parts["base.tar"])
    voice = unpack(parts["voice.tar"])
    nested = unpack(lzma.decompress(voice["voice.tar.xz"]))
    bins = {}
    for name, blob in (
        ("base", base["lx06-route/core.tar.xz"]),
        ("voice", nested["core.tar.xz"]),
    ):
        clean, files = clean_core(blob)
        payload = manifest(
            {"core.tar.xz": clean, "shared.sha256": base["lx06-route/shared.sha256"]}
        )
        env = {
            "LX06_ADAPTER_SHA": sha(files["native_asr.so"]),
            "LX06_CTL_SHA": sha(files["native_asr_ctl"]),
            "LX06_LED_SHA": sha(files["common.sh"]),
            "LX06_PAYLOAD_SHA": sha(payload),
        }
        folder = (
            ROOT / "device/doubao" if name == "base" else dialogue / "device/doubao"
        )
        if name == "base":
            # 避免在源码树写入 Cargo 和 Zig 的中间文件。
            import shutil

            dest = work / "base/device/doubao"
            for file in ("Cargo.toml", "Cargo.lock"):
                dest.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(folder / file, dest / file)
            for group in ("src", "route", "releases"):
                shutil.copytree(
                    folder / group,
                    dest / group,
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
            folder = dest
        bins[name] = cargo(folder, work / "target", env)
        check(sha(payload).encode() in bins[name], "豆包程序未包含对应的运行摘要")
    out = dialogue / "out/persistent"
    out.mkdir(parents=True)
    (out / "core.tar.xz").write_bytes(clean)
    (out / "payload.sha256").write_bytes(payload)
    (out.parent / "adapter.sha256").write_text(env["LX06_ADAPTER_SHA"] + "\n")
    subprocess.run(
        [sys.executable, "-B", source / "voice_stage.py", "stage", dialogue], check=True
    )
    bins["muse"] = cargo(
        dialogue / "voice",
        work / "muse-target",
        {
            "MUSE_CA_PEM": str(cert.resolve()),
            "DIALOGUE_PAYLOAD": sha(payload),
            "DIALOGUE_LED": env["LX06_LED_SHA"],
        },
        muse=True,
    )
    check(sha(payload).encode() in bins["muse"], "Muse 程序未包含对应的运行摘要")
    return bins


def refresh(parts, tasks, bins):
    # 清单由内向外重建。二进制始终从源码编译，不改动已编译的字节。
    changes = {}

    def update(old, new):
        if old != new:
            changes[sha(old).encode()] = sha(new).encode()
        return new

    def replace(old):
        new = old
        for src, dst in changes.items():
            new = new.replace(src, dst)
        return update(old, new)

    base = unpack(parts["base.tar"])
    voice = unpack(parts["voice.tar"])
    nested = unpack(lzma.decompress(voice["voice.tar.xz"]))
    for files, prefix, name in ((base, "lx06-route/", "base"), (nested, "", "voice")):
        key = prefix + "core.tar.xz"
        files[key] = update(files[key], clean_core(files[key])[0])
        payload = prefix + "payload.sha256"
        files[payload] = replace(files[payload])
        check(sha(files[payload]).encode() in bins[name], "程序和运行摘要不同")
        if name == "base":
            key = prefix + "doubao-voice"
            files[key] = update(files[key], bins["base"])
        else:
            previous = lzma.decompress(voice["doubao.xz"])
            update(previous, bins["voice"])
            voice["doubao.xz"] = update(voice["doubao.xz"], compressed(bins["voice"]))
            key = "lx06-muse-dialogue"
            files[key] = update(files[key], bins["muse"])
            check(sha(files[payload]).encode() in bins["muse"], "Muse 运行摘要不同")
        for file in ("manager.sh", "install.sha256"):
            files[prefix + file] = replace(files[prefix + file])
        for line in files[prefix + "install.sha256"].decode().splitlines():
            digest, file = line.split("  ")
            check(sha(files[prefix + file]) == digest, "运行清单不符 " + file)
    voice["voice.tar.xz"] = update(
        voice["voice.tar.xz"],
        compressed(archive(nested, {"manager.sh", "lx06-muse-dialogue"})),
    )
    voice["boot.before"] = replace(voice["boot.before"])
    base["lx06-voice/voice-start.sh"] = voice["boot.before"]
    for name in ("voice.sh", "boot.voice"):
        voice[name] = replace(voice[name])
    base["lx06-voice/boot.sh"] = replace(base["lx06-voice/boot.sh"])
    parts["base.tar"] = update(
        parts["base.tar"],
        archive(base, {n for n in base if not n.endswith((".xz", ".sha256"))}),
    )
    parts["voice.tar"] = update(
        parts["voice.tar"], archive(voice, {"voice.sh", "boot.before", "boot.voice"})
    )
    for name in tasks:
        if name.endswith(".sh"):
            tasks[name] = replace(tasks[name])
    for name, content in {**tasks, **base, **nested, **voice}.items():
        check(not any(digest in content for digest in changes), "残留旧清单 " + name)
    check(
        len(parts["base.tar"]) <= 2200 * 1024
        and len(parts["voice.tar"]) <= 1900 * 1024,
        "需要重新评估容量",
    )


if __name__ == "__main__":
    os.umask(0o077)
    _, parts = material(Path(sys.argv[1]))
    work = Path(sys.argv[2]).resolve()
    work.mkdir(mode=0o700)
    bins = compile_clients(parts, work, Path(sys.argv[3]))
    for name, data in bins.items():
        (work / (name + "-client")).write_bytes(data)
        print(name, sha(data))
