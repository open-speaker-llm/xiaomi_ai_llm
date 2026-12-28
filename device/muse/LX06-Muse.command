#!/bin/sh
# 仅由机主直接打开。全程关闭输入回显，不接受命令行令牌。
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
exec python3 -I -B provision_sdk.py
