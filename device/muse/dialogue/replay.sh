#!/bin/sh
# 这台 Mac 的复验入口。只使用已保存的公开依赖和本地基线。
set -eu
umask 077
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
cache="$root/backups/lx06-muse-dialogue-offline-20261227/deps"
toolchain="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin"
export MUSE_SDK_DIR="$cache/sdk" MUSE_TEST_PYTHON="$cache/python/bin/python3.12"
[ -x "$toolchain/cargo" ] && [ -x "$MUSE_TEST_PYTHON" ] && [ -d "$cache/cargo/registry/cache" ] ||
    { echo '缺少本机离线依赖，请查看 README.md' >&2; exit 2; }
export PATH="$toolchain:$HOME/.cargo/bin:$PATH"
export RUSTUP_TOOLCHAIN=stable-aarch64-apple-darwin
export BASE_ARCHIVE="$root/backups/lx06-doubao-stable-duplex10-20261222"
export GIT_NO_LAZY_FETCH=1
unset CARGO_TARGET_DIR MUSE_CA_PEM PYTHONPATH PYTHONHOME
work=$(mktemp -d /private/tmp/lx06-muse-replay.XXXXXXXX)
printf '离线构建目录 %s\n' "$work"
export CARGO_HOME="$work/cargo" RUSTFLAGS="--remap-path-prefix=$work=/build/lx06"
export ZIG_GLOBAL_CACHE_DIR="$work/zig" ZIG_LOCAL_CACHE_DIR="$work/zig-local"
export CARGO_ZIGBUILD_CACHE_DIR="$work/zigbuild" XDG_CACHE_HOME="$work/cache"
cp -R "$cache/cargo" "$CARGO_HOME"
sh "$here/build.sh" "$work/dialogue"
printf '验证产物 %s\n' "$work/dialogue/out"
