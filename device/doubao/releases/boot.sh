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
# 分别是公开豆包基线、四键回退和第七版语音待机。
case "$(sha256sum "$entry" | cut -d' ' -f1)" in
    0a0072bf8b73f6664d88ce691ecbaa87487ba1c7fcbfa75abca928c3876fbd6f|\
    5038ac5b4c9aa274210971f74858a5012422cba8373729acc560762a48855ede|\
    a74ab29a88b82695f157c3014f2460a5d56951b963405ecc85041f065a098c50)
        exec /bin/sh "$entry" ;;
    *) echo LX06_VOICE_ENTRY_MISMATCH >&2; exit 1 ;;
esac
