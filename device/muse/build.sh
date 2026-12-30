#!/bin/sh
# 只在电脑上构建。源码在 device/muse。SDK 和 Python 由调用方提供。
set -eu
umask 077
: "${MUSE_SDK_DIR:?请指定官方 SDK 仓库的绝对路径}"
: "${MUSE_TEST_PYTHON:?请指定已安装测试依赖的 Python 3.12 可执行文件}"
[ "$(git -C "$MUSE_SDK_DIR" rev-parse HEAD)" = e09d853cb949c707c443a98f8463cd83226885dc ] || exit 11
[ -z "$(git -C "$MUSE_SDK_DIR" status --porcelain -- linux/src)" ] || exit 12
cd "$(dirname "$0")"
export PYTHONPATH="$MUSE_SDK_DIR/linux/src" PYTHONDONTWRITEBYTECODE=1
export MUSE_CA_PEM=$("$MUSE_TEST_PYTHON" -c 'import certifi; print(certifi.where())')
[ -s "$MUSE_CA_PEM" ] || exit 13
SSL_CERT_FILE="$MUSE_CA_PEM" SSL_CERT_DIR=/nonexistent "$MUSE_TEST_PYTHON" - <<'PY'
from musegadget import tls
if tls.check_trust_store()!=[]:
    raise SystemExit("根证书清单未通过 SDK 检查")
print("TRUST_BUNDLE_OK")
PY
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
cargo test --locked
# Zig 仍编译 C 依赖。仅在生成音箱程序时用 rust-lld 链接目标自带的 musl。
# Zig 0.16 的 SmpAllocator 在 LX06 反复扩容音频缓冲时会持续占用新页。
if [ "${CARGO_ENCODED_RUSTFLAGS+x}" = x ]; then
    sep=$(printf '\037')
    export CARGO_ENCODED_RUSTFLAGS="${CARGO_ENCODED_RUSTFLAGS:+$CARGO_ENCODED_RUSTFLAGS$sep}-Clinker=rust-lld"
else
    export RUSTFLAGS="${RUSTFLAGS:+$RUSTFLAGS }-Clinker=rust-lld"
fi
cargo zigbuild --locked --release --target aarch64-unknown-linux-musl
shasum -a 256 "${CARGO_TARGET_DIR:-target}/aarch64-unknown-linux-musl/release/lx06-muse"
