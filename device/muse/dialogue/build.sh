#!/bin/sh
# 只允许在新的本地目录构建。全程离线，无上传和安装步骤。
set -eu
umask 077
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
[ "$#" = 1 ] || { echo '用法 sh device/muse/dialogue/build.sh 新的绝对路径' >&2; exit 2; }
case "$1" in /*) ;; *) echo '需要新的绝对路径' >&2; exit 2;; esac
: "${MUSE_SDK_DIR:?需要已下载的 SDK 仓库}"
: "${MUSE_TEST_PYTHON:?需要已安装测试依赖的 Python 3.12}"
export CARGO_NET_OFFLINE=true UV_OFFLINE=1 PIP_NO_INDEX=1 PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
sh "$here/route.sh" "$1" "${BASE_ARCHIVE:-$root/backups/lx06-doubao-stable-duplex10-20261222}"
sh "$here/voice.sh" "$1"
