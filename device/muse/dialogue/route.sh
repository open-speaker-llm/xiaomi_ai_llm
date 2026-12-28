#!/bin/sh
# 需要一套本机验证过的 duplex10 离线构建输入。拒绝在原目录中修改。
set -eu
umask 077
DIALOGUE_SRC=$(cd "$(dirname "$0")" && pwd)
export DIALOGUE_SRC
BASE_ARCHIVE=$(cd "$2" && pwd)
export PYTHONDONTWRITEBYTECODE=1
python3 "$DIALOGUE_SRC/prepare.py" "$1" "$BASE_ARCHIVE"
cd "$1"
export CARGO_HOME="$PWD/cargo" CARGO_NET_OFFLINE=true
export DOUBAO_ROUTE_ARCHIVE="$BASE_ARCHIVE/route-base.tar"
unset DOUBAO_KEY_FILE DOUBAO_SYNTH_DIR DOUBAO_REAL_AUDIO
sh device/doubao/build.sh "$BASE_ARCHIVE/inputs" out --voice-route
echo LX06_DUAL_ROUTE_BUILD_OK
