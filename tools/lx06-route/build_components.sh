#!/bin/sh
# Build userspace components locally. This script does not contact the speaker.
set -eu
[ "$#" = 1 ] || { echo 'usage: build_components.sh NEW_OUTPUT_DIRECTORY' >&2; exit 2; }
[ ! -e "$1" ] && [ ! -L "$1" ] || { echo OUTPUT_EXISTS >&2; exit 2; }
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
umask 077
mkdir -m 700 "$1"
out=$(CDPATH= cd -- "$1" && pwd)
zig cc -target arm-linux-gnueabihf.2.25 -Os -Wall -Wextra -Werror -Wno-unused-function -shared -fPIC \
    -DNATIVE_LX06_ROUTE_EVENTS=1 -DNATIVE_EVENT_LOG_LIMIT=131072 \
    "$root/device/native_asr/native_asr.c" -ldl -lpthread -o "$out/native_asr.so"
zig cc -target aarch64-linux-musl -static -Os -Wall -Wextra -Werror \
    -DNATIVE_LX06_ROUTE_EVENTS=1 "$root/device/native_asr/native_asr_ctl.c" -o "$out/native_asr_ctl"
zig cc -target aarch64-linux-musl -static -Os -Wall -Wextra -Werror \
    "$root/device/lx06_full/client_supervisor.c" -o "$out/client_supervisor"
(cd "$out" && shasum -a 256 client_supervisor native_asr.so native_asr_ctl > route-components.sha256)
