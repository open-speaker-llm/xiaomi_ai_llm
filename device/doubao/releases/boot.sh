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
# 分别是公开豆包基线和第七版全双工语音待机。
case "$(sha256sum "$entry" | cut -d' ' -f1)" in
    86bc79d42d9f3917ccaa244269e3bed066a397737c23cc242b5755d2f3b40e1f|\
    7aaf7f6db46c6e82726a93636ab3c7d06f9f7b8efe86a496b57188933a884f1c)
        exec /bin/sh "$entry" ;;
    *) echo LX06_VOICE_ENTRY_MISMATCH >&2; exit 1 ;;
esac
