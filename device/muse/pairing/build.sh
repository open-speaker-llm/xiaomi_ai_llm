#!/bin/sh
# 仅在新的本机构建目录中下载公开依赖。不会连接音箱。
set -eu
umask 077
[ "$#" = 1 ] || { echo "请给出新的配对构建目录"; exit 2; }
here=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
case "$1" in /*) ;; *) echo "请使用绝对路径"; exit 2;; esac
case "$1/" in "$here"/*) exit 2;; esac
# 只复用先前下载且能逐项校验的 APK。源码和运行时均在新目录重建。
mkdir "$1"
cd "$1"
export GIT_TERMINAL_PROMPT=0 PYTHONDONTWRITEBYTECODE=1
unset PYTHONHOME PYTHONPATH
python3 -c 'import sys,certifi; assert sys.version_info[:3]==(3,12,13) and certifi.__version__=="2026.11.20"'
cp -R "$here/stage" .
git clone --no-checkout --filter=blob:none https://github.com/meta/muse-gadget-sdk.git sdk
git -C sdk sparse-checkout set xplat/mg_link_setup protocols linux
git -C sdk checkout --detach e09d853cb949c707c443a98f8463cd83226885dc
git clone --no-checkout --filter=blob:none https://github.com/bluez/bluez.git bluez
git -C bluez sparse-checkout set src/shared lib
git -C bluez checkout --detach fc302ab6774cbf2ad20bd7a020bb0eff353863de
if [ -n "${MUSE_APK_CACHE:-}" ]; then
    mkdir arm
    while read -r sha name; do
        if [ -f "$MUSE_APK_CACHE/$name" ] && [ ! -L "$MUSE_APK_CACHE/$name" ]; then
            cp "$MUSE_APK_CACHE/$name" "arm/$name"
        fi
    done <stage/apk.sha256
fi
python3 stage/deps.py
sh stage/build.sh
python3 stage/fixtures.py
python3 replay/replay.py
python3 stage/pack.py --probe
python3 "$here/pair.py" "$PWD" --check
