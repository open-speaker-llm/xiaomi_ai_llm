#!/bin/sh
# Build on the host. Never opens a microphone, calls an API or installs files.
set -eu
umask 077
start=$PWD
cd "$(dirname "$0")"
root=$(cd ../.. && pwd)
export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
export CARGO_TARGET_DIR="$PWD/target"
export ZIG_GLOBAL_CACHE_DIR="$PWD/target/zig" ZIG_LOCAL_CACHE_DIR="$PWD/target/zig-local"
export CARGO_ZIGBUILD_CACHE_DIR="$PWD/target/zigbuild" XDG_CACHE_HOME="$PWD/target/cache"
export RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/build/doubao/.cargo --remap-path-prefix=$root=/build/doubao"
unset LX06_DUPLEX10_LEGACY LX06_ADAPTER_SHA LX06_CTL_SHA LX06_PAYLOAD_SHA LX06_LED_SHA
mkdir -p target
package=ram-package
out=
check_only=0
stable_manifest=
public_route=
usage() {
    echo 'build.sh [--check | VERIFIED_INPUTS NEW_OUTPUT [--voice-route | --stable | --public | --public-muse | --models | --models-voice]]' >&2
    exit 2
}
case "$#" in
    0|2) ;;
    1) [ "$1" = --check ] || usage; package=persistent; check_only=1 ;;
    3) package=persistent
       case "$3" in
           --voice-route) ;;
           --public) public_route=duplex10; stable_manifest="$PWD/releases/duplex10-public.sha256" ;;
           --models) public_route=models-base ;;
           --models-voice) public_route=models-voice ;;
           --public-muse) public_route=muse-v7 ;;
           --stable) stable_manifest="$PWD/releases/duplex10.sha256" ;;
           *) usage ;;
       esac ;;
    *) usage ;;
esac

# Preserve both archived maintenance builds. Public packages and --check
# exercise the audio-first entry and independent indicator.
if [ "$package" = persistent ] && [ -z "$public_route" ] && [ "$check_only" = 0 ]; then
    export LX06_DUPLEX10_LEGACY=1
fi

# Keep the route ABI fixed even in a source-only restore without Git history.
export_route() {
    if [ "$package" = persistent ] && [ -z "${DOUBAO_ROUTE_ARCHIVE:-}" ]; then
        python3 route/prepare.py stage "$stage"
        return
    fi
    if [ -n "${DOUBAO_ROUTE_ARCHIVE:-}" ]; then
        [ "$package" = persistent ] || usage
        # Verify a private copy before extracting or executing any archived code.
        (cd "$start" && cat < "$DOUBAO_ROUTE_ARCHIVE") > "$stage/base.tar"
        expected=d47cb3679fb8745fa46a54c60fc5b7ce726b577b299195bbd0554e0415663758
        [ "$(shasum -a 256 "$stage/base.tar" | cut -d ' ' -f1)" = "$expected" ] || {
            echo 'LX06 route archive SHA-256 mismatch' >&2
            exit 1
        }
    else
        # The optional RAM build still uses the released trial.1 ABI.
        base=7be95417cca73d87ae422d76b855febcdcbb95b9
        git -C "$root" cat-file -e "$base^{commit}" 2>/dev/null || {
            printf 'Missing LX06 Git commit %s. See device/doubao/BUILD.md.\n' "$base" >&2
            exit 1
        }
        git -C "$root" archive "$base" device/endpoint_probe/native_parent.h \
            device/native_asr device/lx06_full device/lib/lx06_full_profile.sh \
            device/native_first_client.sh device/profiles tools/lx06-route > "$stage/base.tar"
    fi
    tar -xf "$stage/base.tar" -C "$stage"
}

testdir=$(mktemp -d "$PWD/target/pcm-test.XXXXXXXX")
stage=
cleanup() {
    rm -rf "$testdir"
    if [ -n "$stage" ]; then rm -rf "$stage"; fi
}
trap cleanup EXIT
if [ "$#" -gt 0 ]; then
    stage=$(mktemp -d "$PWD/target/stage.XXXXXXXX")
    export_route
fi
cc -Wall -Wextra -Werror test_pcm.c -o "$testdir/check"
(cd "$testdir" && ./check)
cargo test --locked
if [ "$check_only" = 1 ]; then
    cargo run --locked -- selftest
else
    cargo build --locked --release
    target/release/doubao-voice selftest
fi
if [ "$#" -gt 0 ]; then
    if [ "$check_only" = 0 ]; then
        inputs=$(cd "$start" && cd "$1" && pwd)
        out=$(cd "$start" && mkdir "$2" && cd "$2" && pwd)
    fi
    if [ "$package" = persistent ]; then
        python3 route/prepare.py prepare "$stage"
        sh -n "$stage/device/native_first_client.sh"
        sh -n route/led.sh
        sh -n route/duplex_led.sh
        LX06_LED_SHA=$(shasum -a 256 "$stage/device/lx06_full/common.sh" | cut -d ' ' -f1)
        export LX06_LED_SHA
    fi
    # Keep the ordinary assistant intact. Adapt only the isolated export.
    cp lx06_pcm.h lx06_duplex.h "$stage/device/native_asr/"
    mv "$stage/device/native_asr/native_asr.c" "$stage/device/native_asr/base_asr.c"
    cp lx06_adapter.c "$stage/device/native_asr/native_asr.c"
    mv "$stage/device/native_asr/native_asr_ctl.c" "$stage/device/native_asr/base_ctl.c"
    cp lx06_ctl.c "$stage/device/native_asr/native_asr_ctl.c"
    cc -Wall -Wextra -Werror -DCONTROL_DIR='"."' "$stage/device/native_asr/native_asr_ctl.c" -o "$testdir/ctl"
    cc -Wall -Wextra -Werror -DCONTROL_DIR='"."' -I"$stage/device/native_asr" test_ctl.c -o "$testdir/check-ctl"
    (cd "$testdir" && ./check-ctl)
    if [ "$package" = persistent ]; then
        cc -Wall -Wextra -Werror -DNATIVE_LX06_ROUTE_EVENTS=1 -DCONTROL_DIR='"."' "$stage/device/native_asr/native_asr_ctl.c" -o "$testdir/route-ctl"
        python3 route/test_route.py "$stage" "$testdir/route-ctl"
        python3 route/test_led.py "$stage"
        python3 route/test_thinking.py "$stage"
    fi
    if [ "$check_only" = 1 ]; then
        echo LX06_DOUBAO_CHECK_OK
        exit 0
    fi
    case "$public_route" in
        models-base|models-voice)
            python3 route/models.py "$stage" "$public_route"
            sh -n "$stage/device/native_first_client.sh"
            sh -n "$stage/device/lib/lx06_full_profile.sh"
            python3 route/test_models.py "$stage" "$public_route" ;;
    esac
    sh "$stage/tools/lx06-route/build_components.sh" "$stage/components"
    set --
    if [ -n "$public_route" ]; then
        set -- --web-search auto --public-route "$public_route" --shared-runtime "$inputs/shared" \
            --ettsc "$inputs/ettsc" --decoder "$inputs/shared/xzdec"
    else
        if [ "$package" = persistent ]; then
            set -- --web-search auto --shared-runtime "$inputs/package-v27"
        fi
        set -- "$@" --abi-receipt "$inputs/diagnostics-v1/verified-result.json" \
            --abi-log "$inputs/diagnostics-v1/target-probe.log" \
            --ettsc "$inputs/ettsc-aarch64-v1/ettsc" --decoder "$inputs/decoder-minimal-v2/xzdec"
    fi
    python3 "$stage/tools/lx06-route/build_package.py" "$out/$package" "$@" \
        --components "$stage/components" --native-followup --voice-cues
    LX06_ADAPTER_SHA=$(shasum -a 256 "$stage/components/native_asr.so" | cut -d ' ' -f1)
    LX06_CTL_SHA=$(shasum -a 256 "$stage/components/native_asr_ctl" | cut -d ' ' -f1)
    LX06_PAYLOAD_SHA=$(shasum -a 256 "$out/$package/payload.sha256" | cut -d ' ' -f1)
    export LX06_ADAPTER_SHA LX06_CTL_SHA LX06_PAYLOAD_SHA
    printf '%s\n' "$LX06_ADAPTER_SHA" > "$out/adapter.sha256"
fi
cargo zigbuild --locked --release --target aarch64-unknown-linux-musl
bin=target/aarch64-unknown-linux-musl/release/doubao-voice
file "$bin"
if [ -n "${out:-}" ]; then
    if [ "$package" = persistent ]; then
        cp "$bin" "$out/$package/"
        python3 route/prepare.py seal "$out/$package"
        (cd "$out" && export LC_ALL=C && shasum -a 256 adapter.sha256 persistent/* > SHA256SUMS)
        if [ -n "$stable_manifest" ]; then
            cmp "$stable_manifest" "$out/SHA256SUMS" || {
                echo "Build differs from $stable_manifest" >&2
                exit 1
            }
            echo "LX06_DOUBAO_STABLE_OK $(basename "$stable_manifest" .sha256)"
        fi
    else
        cp "$bin" "$out/"
        (cd "$out" && shasum -a 256 doubao-voice adapter.sha256 ram-package/* > SHA256SUMS)
    fi
fi
