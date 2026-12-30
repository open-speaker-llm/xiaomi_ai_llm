#!/bin/sh
# LX06 本机安装包。二进制数据跟在本段之后。请先按随包说明核对整个文件的 SHA-256。
set +x
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin LC_ALL=C
case "$0" in /*) run=$0 ;; *) run=$PWD/$0 ;; esac
size=@LENGTH@
checksum() {
    if command -v sha256sum >/dev/null; then sha256sum; else shasum -a 256; fi
}
[ -f "$run" ] && [ ! -L "$run" ] &&
  [ "$(wc -c <"$run")" -eq @TOTAL@ ] &&
  [ "$(tail -c "$size" "$run" | checksum | cut -d' ' -f1)" = @DIGEST@ ] ||
    { echo "安装包损坏或传输不完整。请重新核对 SHA-256。" >&2; exit 1; }
if [ "$#" = 1 ] && [ "$1" = --check ]; then echo LX06_PAYLOAD_OK; exit 0; fi
[ "$#" = 0 ] && [ "$(id -u)" = 0 ] && [ -t 0 ] && [ -t 1 ] && [ -t 2 ] &&
  [ "$(uname -m)" = aarch64 ] && [ "$(micocfg_model)" = LX06 ] &&
  [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
  awk '$2=="/"{n++; ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
       END{exit !(n==1 && ok)}' /proc/mounts ||
    { echo "仅支持 LX06 1.94.14 boot0 的 root 交互终端。检查文件可用 --check。" >&2; exit 2; }
[ "$(ls -ln "$run" | awk '{print $1,$2,$3}')" = '-rw------- 1 0' ] ||
    { echo "请确认是自己上传的单链接文件，并设为 root 所有、权限 600。" >&2; exit 3; }
exec 7<"$run"
flock -n 7 || { echo "已有安装助手在运行。"; exit 4; }
[ "$(df -k /tmp | awk 'END{print $4}')" -gt 1024 ] ||
    { echo "无法确认 /tmp 有足够空间展开控制文件。请移走当前安装包后重新预检。" >&2; exit 5; }
work=$(mktemp -d /tmp/lx06-setup.XXXXXX)
trap 'rm -rf "$work"' EXIT
trap 'exit 130' HUP INT TERM
# 只展开控制脚本、输入程序、服务启动程序和配对接收器。大文件按需读取。
tail -c "$size" "$run" | tar -xOf - tasks.tar >"$work/tasks.tar"
[ "$(checksum <"$work/tasks.tar" | cut -d' ' -f1)" = @TASK_SHA@ ] || exit 6
tar -xf "$work/tasks.tar" -C "$work"
rm "$work/tasks.tar"
cd "$work"
. ./cleanup.sh
remember_upload @FILENAME@ @PROFILE@ @PROBE_SHA@
sh ./assistant.sh "$run" "$size" @PROFILE@ @DIRECT@ 7<&-
cleanup_upload @PROFILE@
exit 0
