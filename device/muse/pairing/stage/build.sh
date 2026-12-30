#!/bin/sh
set -eu
export ZIG_GLOBAL_CACHE_DIR="$PWD/zig-global" ZIG_LOCAL_CACHE_DIR="$PWD/zig-local"
[ "$(git -C sdk rev-parse HEAD)" = e09d853cb949c707c443a98f8463cd83226885dc ] || exit 41
[ "$(git -C bluez rev-parse HEAD)" = fc302ab6774cbf2ad20bd7a020bb0eff353863de ] || exit 42
[ -z "$(git -C sdk status --porcelain)" ] && [ -z "$(git -C bluez status --porcelain)" ] || exit 43
b=bluez/src/shared
# 只构建实际使用的蓝牙启动器。互通测试在构建主机上完成。
zig cc -target aarch64-linux-musl -Os -s -static -std=gnu11 -ffunction-sections -fdata-sections -Wl,--gc-sections \
        -DHAVE_LINUX_IF_ALG_H=1 -DHAVE_LINUX_TYPES_H=1 -I. \
        -Ibluez/lib -Ibluez -Isdk/xplat/mg_link_setup/include -Isdk/protocols \
        bluez/lib/bluetooth/uuid.c bluez/lib/bluetooth/bluetooth.c \
        "$b"/gatt-db.c "$b"/gatt-server.c "$b"/gatt-helpers.c "$b"/att.c "$b"/crypto.c \
        "$b"/util.c "$b"/mainloop.c "$b"/mainloop-notify.c "$b"/io-mainloop.c "$b"/queue.c "$b"/timeout-mainloop.c \
        stage/probe.c -o radio
