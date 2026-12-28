#!/bin/sh
set -eu
export ZIG_GLOBAL_CACHE_DIR="$PWD/zig-global" ZIG_LOCAL_CACHE_DIR="$PWD/zig-local"
[ "$(git -C sdk rev-parse HEAD)" = e09d853cb949c707c443a98f8463cd83226885dc ] || exit 41
[ "$(git -C bluez rev-parse HEAD)" = fc302ab6774cbf2ad20bd7a020bb0eff353863de ] || exit 42
[ -z "$(git -C sdk status --porcelain)" ] && [ -z "$(git -C bluez status --porcelain)" ] || exit 43
b=bluez/src/shared
python3 - <<'PY'
import json
from pathlib import Path
v=next(v for v in json.loads(Path('sdk/linux/tests/vectors/link_pairing_v5.json').read_text())['vectors'] if v['name']=='community_app_gadget_v5')
hello={"action":"pairing_client_hello","version":5,"pairing_auth":"none","pairing_policy":"confirm_app","mobile_pub":v["mobile_pub"],"mobile_nonce":v["mobile_nonce"]}
Path('fixture.h').write_text('#define TEST_HELLO '+json.dumps(json.dumps(hello))+'\n')
PY
for mode in offline radio; do
    extra=""
    if [ "$mode" = offline ]; then extra="-DLOCAL_CHECK=1 -DMUSE_MOCK=1"; fi
    zig cc -target aarch64-linux-musl -Os -s -static -std=gnu11 -ffunction-sections -fdata-sections -Wl,--gc-sections $extra \
        -DHAVE_LINUX_IF_ALG_H=1 -DHAVE_LINUX_TYPES_H=1 -I. \
        -Ibluez/lib -Ibluez -Isdk/xplat/mg_link_setup/include -Isdk/protocols \
        bluez/lib/bluetooth/uuid.c bluez/lib/bluetooth/bluetooth.c \
        "$b"/gatt-db.c "$b"/gatt-server.c "$b"/gatt-helpers.c "$b"/att.c "$b"/crypto.c \
        "$b"/util.c "$b"/mainloop.c "$b"/mainloop-notify.c "$b"/io-mainloop.c "$b"/queue.c "$b"/timeout-mainloop.c \
        stage/probe.c -o "$mode"
done
zig cc -target aarch64-linux-musl -static -Oz -s -Wall -Wextra -Werror stage/watch.c -o watch
wc -c watch offline
