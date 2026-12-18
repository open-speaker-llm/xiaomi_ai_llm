#!/bin/sh
# Reproduce the pinned temporary package. No network or device operations.
set -eu
[ "$#" = 2 ] || { echo 'usage: build_trial.sh XZ_5_8_4_TAR_GZ NEW_DIRECTORY' >&2; exit 2; }
unset CDPATH
here=$(cd "$(dirname "$0")" && pwd)
xz=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
for tool in zig make cargo cargo-zigbuild python3 shasum; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
umask 077
mkdir -m 700 "$2"
out=$(cd "$2" && pwd)
sh "$here/build_components.sh" "$out/components"
sh "$here/build_xz_decoder.sh" "$xz" "$out/decoder"
(
    cd "$here/../../device/ettsc"
    export CARGO_TARGET_DIR="$out/cargo"
    # Rust embeds source locations in panic messages even with stripped symbols.
    unset CARGO_ENCODED_RUSTFLAGS
    export RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/build/lx06-public/.cargo"
    cargo zigbuild --release --locked --offline --target aarch64-unknown-linux-musl
)
python3 "$here/build_package.py" "$out/ram-package" --reproduce-trial \
    --components "$out/components" --decoder "$out/decoder/xzdec" \
    --ettsc "$out/cargo/aarch64-unknown-linux-musl/release/ettsc"
python3 "$here/bundle_trial.py" "$out/ram-package" "$xz" "$out/lx06-1.94.14-trial.zip"
