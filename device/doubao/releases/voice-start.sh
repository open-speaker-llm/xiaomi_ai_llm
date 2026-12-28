#!/bin/sh
# LX06 公共语音入口。由机主已有的开机机制调用。只管理语音服务。
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
valid_file() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ln "$1" | awk '{print $1,$2,$3,$4}')" = '-rwx------ 1 0 0' ] &&
        [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
}
valid_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
valid_dir /data/lx06-voice || exit 1
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
    [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
    awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
        END{exit !(n==1 && ok)}' /proc/mounts || exit 1
route=/data/lx06-route
valid_dir "$route" &&
    valid_file "$route/manager.sh" 7c2a4c4706c4f730f74a4f03689947f5e8236e729be80f4852ddf3c2bc22ccb7 &&
    [ ! -L "$route/install.sha256" ] && [ -f "$route/install.sha256" ] &&
    [ "$(sha256sum "$route/install.sha256" | cut -d' ' -f1)" = d5ba6a2bbeb247bbfd2ab8c151b59e2d23b1429e28c4250a50443b1444c1bf9e ] &&
    (cd "$route" && sha256sum -c install.sha256 >/dev/null) || exit 1
(
    trap "" HUP
    exec /bin/sh "$route/manager.sh" boot
) </dev/null >/dev/null 2>&1 &
exit 0
