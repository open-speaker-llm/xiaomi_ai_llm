#!/bin/sh
# 只在构建机运行。--offline 使用本地已固定版本的 sdk、bluez 和 Cargo 缓存。
set -eu
umask 077
[ "$#" = 1 ] || [ "$#" = 2 ] || exit 2
here=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
case "$1" in /*) ;; *) echo "请指定绝对路径"; exit 2 ;; esac
case "$1/" in "$here"/*) exit 2 ;; esac
unset PYTHONHOME PYTHONPATH CARGO_ENCODED_RUSTFLAGS
export GIT_TERMINAL_PROMPT=0 PYTHONDONTWRITEBYTECODE=1
case "${2:-}" in
    "")
        mkdir "$1"
        cd "$1"
        git clone --no-checkout --filter=blob:none https://github.com/meta/muse-gadget-sdk.git sdk
        git -C sdk sparse-checkout set xplat/mg_link_setup protocols linux
        git -C sdk checkout --detach e09d853cb949c707c443a98f8463cd83226885dc
        git clone --no-checkout --filter=blob:none https://github.com/bluez/bluez.git bluez
        git -C bluez sparse-checkout set src/shared lib
        git -C bluez checkout --detach fc302ab6774cbf2ad20bd7a020bb0eff353863de ;;
    --offline)
        cd "$1"
        export GIT_NO_LAZY_FETCH=1 ;;
    *) exit 2 ;;
esac
for path in stage native tests replay radio probe.tgz target; do
    [ ! -e "$path" ] && [ ! -L "$path" ] || { echo "请使用新的构建目录"; exit 2; }
done
cp -R "$here/stage" "$here/tests" .
mkdir native
cp -R "$here/native/Cargo.toml" "$here/native/Cargo.lock" "$here/native/src" native/
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/target" ZIG_GLOBAL_CACHE_DIR="$PWD/zig-global"
export ZIG_LOCAL_CACHE_DIR="$PWD/zig-local" CARGO_ZIGBUILD_CACHE_DIR="$PWD/zigbuild"
export RUSTFLAGS="--remap-path-prefix=$PWD=/build/lx06-pair --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/build/cargo"
python3 -I -c 'import sys,certifi,cryptography; assert sys.version_info[:3]==(3,12,13) and certifi.__version__=="2026.11.20"'
MUSE_CA_PEM=$(python3 -I -c 'import certifi; print(certifi.where())')
export MUSE_CA_PEM
[ "$(shasum -a 256 "$MUSE_CA_PEM" | cut -d" " -f1)" = bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1 ] || exit 3
sh stage/build.sh
python3 stage/fixtures.py
python3 replay/replay.py
cargo fmt --manifest-path native/Cargo.toml --check
cargo clippy --manifest-path native/Cargo.toml --all-targets --locked -- -D warnings
cargo test --manifest-path native/Cargo.toml --locked
python3 tests/test_worker.py
(
    cd native
    export RUSTFLAGS="$RUSTFLAGS -Clinker=rust-lld"
    cargo zigbuild --locked --release --target aarch64-unknown-linux-musl
)
python3 stage/pack.py
python3 "$here/pair.py" "$PWD" --check
