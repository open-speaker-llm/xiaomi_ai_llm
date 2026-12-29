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
    valid_file "$route/manager.sh" f29cb5b6a5616f9e6e3b574bbd45dc9c4e1ac8c83d21dacd0cebbbbb23df1e7f &&
    [ ! -L "$route/install.sha256" ] && [ -f "$route/install.sha256" ] &&
    [ "$(sha256sum "$route/install.sha256" | cut -d' ' -f1)" = 7028f388eb7a55fa0df02d7da4b9dc43655ad99670bc14c9663612332c009066 ] &&
    (cd "$route" && sha256sum -c install.sha256 >/dev/null) || exit 1
(
    trap "" HUP
    exec /bin/sh "$route/manager.sh" boot
) </dev/null >/dev/null 2>&1 &
exit 0
