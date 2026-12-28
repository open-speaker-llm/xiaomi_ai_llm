#!/bin/sh
# 在已有的独立构建目录中验证语音客户端和程序清单。
set -eu
umask 077
here=$(cd "$(dirname "$0")" && pwd)
work=$(cd "$1" && pwd)
export CARGO_NET_OFFLINE=true UV_OFFLINE=1 PIP_NO_INDEX=1 PYTHONDONTWRITEBYTECODE=1
export GIT_NO_LAZY_FETCH=1
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$work/voice-target}"
unset PYTHONOPTIMIZE
case "$CARGO_TARGET_DIR" in /*) ;; *) echo '编译输出需要绝对路径' >&2; exit 2;; esac
(cd "$work/out" && shasum -a 256 -c SHA256SUMS)
python3 "$here/voice_stage.py" stage "$work"
. "$work/hash.env"
export PYTHONPATH="$MUSE_SDK_DIR/linux/src"
MUSE_CA_PEM=$("$MUSE_TEST_PYTHON" -c 'import certifi; print(certifi.where())')
export MUSE_CA_PEM
(
    cd "$work/voice"
    cargo fmt
    sh build.sh
    cargo test --locked --offline voice::sim::encrypted_multiturn_loopback -- --exact --nocapture
)
python3 "$here/test_live.py" "$work"
bin=$work/out/persistent/lx06-muse-dialogue
cp "$CARGO_TARGET_DIR/aarch64-unknown-linux-musl/release/lx06-muse" "$bin"
chmod 700 "$bin"
file "$bin" | grep -E 'ELF 64-bit.*(aarch64|ARM64)'
python3 "$here/voice_stage.py" seal "$work"
(
    cd "$work/out"
    shasum -a 256 -c SHA256SUMS
    cd persistent
    sh -n manager.sh
    shasum -a 256 -c install.sha256
    shasum -a 256 -c payload.sha256
)
echo LX06_MUSE_DIALOGUE_OFFLINE_OK
