#!/bin/sh
# 机主现有的开机机制只调用这个固定入口。无 SSH、网关或分区操作。
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
root=/data/lx06-voice
entry=$root/voice-start.sh
[ "$(id -u)" = 0 ] && [ ! -L "$root" ] && [ -d "$root" ] &&
    [ "$(ls -ldn "$root" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ] &&
    [ ! -L "$entry" ] && [ -f "$entry" ] &&
    [ "$(ls -ln "$entry" | awk '{print $1,$2,$3,$4}')" = '-rwx------ 1 0 0' ] || exit 1
# 分别是公开豆包基线和V8 修订 3 的全双工语音待机。
case "$(sha256sum "$entry" | cut -d' ' -f1)" in
    09302973527e3f0c61f1bef6abf8ae78ca31c2966bfd48080d93d7a973593389|\
    5663233029f98bee5fd91ee43abb27a865fd14607fc26867442ab8a1133a772d)
        exec /bin/sh "$entry" ;;
    *) echo LX06_VOICE_ENTRY_MISMATCH >&2; exit 1 ;;
esac
