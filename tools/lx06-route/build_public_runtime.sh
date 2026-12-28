#!/bin/sh
# 在机主电脑离线重建持久版共用的两个运行文件。输出目录必须尚未创建。
set -eu
umask 077
[ "$#" = 2 ] || { echo 'build_public_runtime.sh XZ_5_8_4_TAR_GZ NEW_WORK' >&2; exit 2; }
unset CDPATH CARGO_ENCODED_RUSTFLAGS
here=$(cd "$(dirname "$0")" && pwd)
mkdir "$2"
work=$(cd "$2" && pwd)
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$work/tts-target"
export ZIG_GLOBAL_CACHE_DIR="$work/zig-global" ZIG_LOCAL_CACHE_DIR="$work/zig-local"
export CARGO_ZIGBUILD_CACHE_DIR="$work/zigbuild" XDG_CACHE_HOME="$work/cache"
export RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/build/lx06-public/.cargo"
sh "$here/build_xz_decoder.sh" "$1" "$work/decoder"
(
    cd "$here/../../device/ettsc"
    cargo zigbuild --release --locked --offline --target aarch64-unknown-linux-musl
)
python3 -I "$here/public_runtime.py" "$work/inputs" \
    "$work/tts-target/aarch64-unknown-linux-musl/release/ettsc" "$work/decoder/xzdec"
(cd "$work/inputs"; shasum -a 256 -c SHA256SUMS)
echo LX06_PUBLIC_RUNTIME_OK
