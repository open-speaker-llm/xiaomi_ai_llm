# 在设备上执行。预检和每次变更共用。禁止打印凭据、设备编号和完整日志。
set +x
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin LC_ALL=C
Q=/data/lx06-quick
M=/data/lx06-maintenance
H=$M/ssh-start.sh
F=/data/lx06-full
B=/data/lx06-doubao
O=/data/lx06-route
E=/data/lx06-voice
D=/data/lx06-muse
V=/data/lx06-muse-voice-v7
J=$Q/change
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
private() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
regular() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ln "$1" | awk '{print $1,$2,$3,$4}')" = "$2 1 0 0" ]
}
digest() { sha256sum "$1" | cut -d' ' -f1; }
idle() {
    absent /tmp/native_first_busy && absent /tmp/native_followup/duplex.lease &&
        absent /tmp/native_followup/route.pending && absent /tmp/lx06-muse-switch &&
        ! pidof lx06-muse-dialogue >/dev/null
}
target() {
    [ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] &&
        [ "$(micocfg_model)" = LX06 ] &&
        [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
        [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
        [ ! -L /data ] && [ ! -L /tmp ] &&
        [ "$(ls -ldn /data | awk '{print $1,$3}')" = 'drwxr-xr-x 0' ] &&
        awk '$2=="/" {r++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" &&
            (","$4",")~/,ro,/ && (","$4",")!~/,rw,/)}
            $2=="/data"{d++;flash=($3=="ubifs" && (","$4",")~/,rw,/)}
            $2~/^\/data\/(\.?lx06-|\.voice-new\.)/ {bad=1}
            END{exit !(r==1 && ok && d==1 && flash && !bad)}' /proc/mounts
}
free_kib() {
    df -k "$1" | awk 'END{if(NF<5 || $(NF-1)!~/^[0-9]+%$/ || $(NF-2)!~/^[0-9]+$/) exit 1; print $(NF-2)}'
}
fail() { echo "LX06_ERROR $1" >&2; exit "$2"; }
sample() {
    ram=$(awk '/^MemAvailable:/{n++;if(NF==3 && $2~/^[0-9]+$/ && $3=="kB")v=$2}
              END{if(n!=1 || v=="")exit 1;print v}' /proc/meminfo) &&
        tmp=$(free_kib /tmp) && data=$(free_kib /data) || fail SPACE 61
}
# 仅接受两种已核对的维护脚本。未知包装器和自定义入口均保持原样。
original() {
    regular "$1" -rwx------ || return 1
    case "$(digest "$1")" in
        d5bfb61d0c4792eaba38646f6e7651cc9fb573a1eb3f473218ca2f184f3a2b34) ;;
        c8f5a20fde180bd939b05ae1a097407bd3fa61962463b3097701e20ce527c02c)
            regular "$M/ssh-start.core-v1.sh" -rwx------ &&
                [ "$(digest "$M/ssh-start.core-v1.sh")" = d5bfb61d0c4792eaba38646f6e7651cc9fb573a1eb3f473218ca2f184f3a2b34 ] ;;
        *) return 1 ;;
    esac
}
render_v1() {
    # 仅用于识别首版快装已安装的入口。
    cat <<'HOOK'
#!/bin/sh
if [ -f /data/lx06-quick/active ] && [ ! -e /data/lx06-quick/change ] && [ "$(sha256sum /data/lx06-voice/boot.sh | cut -d' ' -f1)" = 2c5255f3b114c98ef23849d68d81f66965e76ce0cdc7328f668ce8a975d9d354 ]; then (trap '' HUP; exec /bin/sh /data/lx06-voice/boot.sh) </dev/null >/dev/null 2>&1 & fi
HOOK
    cat "$Q/maintenance"
}
render() {
    [ -s ./voice-boot.sh ] && cat ./voice-boot.sh "$Q/maintenance"
}
legacy_voice_hook() {
    [ "$(render_v1 | sha256sum | cut -d' ' -f1)" = "$(digest "$H")" ]
}
# 已审查的多行入口按整个文件核对。其余只认简单的直接调用。
# 不解释任意 Shell，不执行被检查的文件。拒绝不认识的控制流和重定向。
active_rc() {
    local file=/etc/rc.local
    [ -f "$file" ] && [ ! -L "$file" ] && [ "$(wc -c <"$file")" -le 16384 ] || return 1
    if [ "$(digest "$file")" = c1635bd9481eed26e71dfe69f8c1c26421af59d4bf7e392151f586de79b63e78 ]; then
        return 0
    fi
    sh -n "$file" 2>/dev/null && awk -v script="$H" '
        /^[ \t]*(#|$)/ {next}
        {
            sub(/[ \t]+#.*/, ""); sub(/^[ \t]+/, ""); sub(/[ \t]+$/, "")
            if ($0=="exit 0" && seen && !done) {done=1; next}
            if (done || seen) {bad=1; next}
            sub(/[ \t]*&$/, ""); sub(/^exec[ \t]+/, "")
            sub(/^(\/bin\/)?sh[ \t]+/, "")
            if ($0==script || $0=="\"" script "\"" || $0==q script q) seen=1
            else bad=1
        }
        END {exit !(seen && !bad)}
    ' q="'" "$file"
}
maintenance() {
    private "$M" && regular "$M/enabled" -rw------- &&
        grep -qx lx06-maintenance-v1 "$M/enabled" && regular "$H" -rwx------ &&
        active_rc || return 1
    if absent "$Q"; then original "$H" || return 1; echo clean; return; fi
    private "$Q" && original "$Q/maintenance" || return 1
    if cmp -s "$H" "$Q/maintenance"; then
        echo pending
    else
        [ -s ./voice-boot.sh ] && {
            [ "$(render | sha256sum | cut -d' ' -f1)" = "$(digest "$H")" ] || legacy_voice_hook
        } || return 1
        if absent "$Q/active"; then echo pending; else echo active; fi
    fi
}
