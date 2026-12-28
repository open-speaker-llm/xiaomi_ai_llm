"""从仓库里的 duplex10 构建全双工客户端。构建过程不读取用户配置，也不连接音箱。"""
import argparse
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / "dialogue"))
from trial.ram import stage_sources


def prepare(work):
    dialogue = stage_sources(work, native=True)
    build = work / "dialogue"
    build.mkdir(mode=0o700)
    doubao = ROOT / "device/doubao"
    for line in (doubao / "releases/duplex10-route.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        src = ROOT / name
        if (not src.resolve().is_relative_to(ROOT) or Path(name).is_absolute()
                or '..' in Path(name).parts or hashlib.sha256(src.read_bytes()).hexdigest() != digest):
            raise ValueError(f"分流源文件校验失败 {name}")
        (build / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, build / name)
    dest = build / "device/doubao"
    dest.mkdir(parents=True)
    for name in ("build.sh", "Cargo.lock", "Cargo.toml", "route", "src",
                 "lx06_adapter.c", "lx06_ctl.c", "lx06_duplex.h", "lx06_pcm.h",
                 "test_ctl.c", "test_pcm.c", "releases"):
        src = doubao / name
        if src.is_dir():
            shutil.copytree(src, dest / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(src, dest / name)
    # 使用与目标路径匹配的改写副本，保证测试和实际路由指向同一位置。
    spec = importlib.util.spec_from_file_location("release_extend", dialogue / "extend.py")
    extension = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extension)
    extension.extend_doubao(build)
    return dialogue, build


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path, help="新的空构建路径，目录必须尚未创建")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="仅检查分流、适配器和编解码")
    mode.add_argument("--public-inputs", type=Path, help="公开流程生成的 ettsc 和 shared 目录")
    mode.add_argument("--inputs", type=Path, help="与 duplex10 对应的固件构建材料")
    args = p.parse_args()
    public = args.public_inputs is not None
    args.inputs = args.public_inputs if public else args.inputs
    work = args.work.resolve()
    if work.is_relative_to(HERE) or work.is_relative_to(ROOT / "device/doubao"):
        p.error("构建目录不能位于设备源码目录中")
    if args.inputs and not args.inputs.is_dir():
        p.error("找不到固件构建材料目录")
    work.mkdir(mode=0o700, parents=True)
    dialogue, build = prepare(work)
    env = dict(os.environ, DIALOGUE_SRC=str(dialogue), PYTHONDONTWRITEBYTECODE="1",
               CARGO_NET_OFFLINE="true", PIP_NO_INDEX="1", UV_OFFLINE="1", GIT_NO_LAZY_FETCH="1")
    for k in ("DOUBAO_ROUTE_ARCHIVE", "DOUBAO_KEY_FILE", "DOUBAO_SYNTH_DIR", "DOUBAO_REAL_AUDIO",
              "CARGO_ENCODED_RUSTFLAGS", "PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE"):
        env.pop(k, None)
    # 只复制 crates.io 下载缓存和索引，不复制凭据、配置文件或解压过的源码。
    registry = Path(env.get("CARGO_HOME", Path.home() / ".cargo")).resolve() / "registry"
    for dest in (build / "cargo", work / "cargo"):
        for part in ("index", "cache"):
            for src in (registry / part).glob("index.crates.io-*"):
                if not src.is_dir() or src.is_symlink():
                    continue
                shutil.copytree(src, dest / "registry" / part / src.name,
                                ignore=shutil.ignore_patterns(".git"))
    env.update(CARGO_HOME=str(build / "cargo"))
    cmd = ["sh", "device/doubao/build.sh"]
    cmd += ["--check"] if args.check else [str(args.inputs.resolve()), "out", "--public-muse" if public else "--voice-route"]
    subprocess.run(cmd, cwd=build, env=env, check=True)
    if args.check:
        return
    env.update(CARGO_HOME=str(work / "cargo"), CARGO_TARGET_DIR=str(build / "voice-target"),
               RUSTFLAGS=f"--remap-path-prefix={work}=/build/lx06",
               ZIG_GLOBAL_CACHE_DIR=str(work / "zig"), ZIG_LOCAL_CACHE_DIR=str(work / "zig-local"),
               CARGO_ZIGBUILD_CACHE_DIR=str(work / "zigbuild"), XDG_CACHE_HOME=str(work / "cache"))
    subprocess.run(["sh", dialogue / "voice.sh", build], cwd=build, env=env, check=True)
    # 兼容四键回退。程序摘要在组装安装包时固定，不能从音箱直接复制。
    key = work / "keys"
    key.mkdir()
    for file in ("Cargo.toml", "Cargo.lock", "build.sh", "testwire.py"):
        shutil.copyfile(HERE / file, key / file)
    shutil.copytree(HERE / "src", key / "src")
    env["CARGO_TARGET_DIR"] = str(build / "voice-target")
    subprocess.run(["sh", "build.sh"], cwd=key, env=env, check=True)
    shutil.copyfile(build / "voice-target/aarch64-unknown-linux-musl/release/lx06-muse",
                    work / "lx06-muse-keys")
    print("LX06_MUSE_FULL_DUPLEX_OK", build / "out/persistent")


if __name__ == "__main__":
    main()
