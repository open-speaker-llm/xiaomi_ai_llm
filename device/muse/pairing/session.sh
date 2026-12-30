#!/bin/sh
# 由 pair.py 注入一次传输的摘要。禁止对已绑定的音箱执行。
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
D=/data/lx06-muse
M=/data/lx06-maintenance
O=/data/lx06-route
G=/etc/init.d/mibt_mesh
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
private() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
      [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
secret() {
    [ -s "$1" ] && [ -f "$1" ] && [ ! -L "$1" ] &&
      [ "$(ls -ln "$1" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ]
}
idle() {
    absent "$D/pairing.json" && absent "$D/rejected.json" && absent "$D/.refresh-in-progress" &&
      absent /tmp/native_first_busy && absent /tmp/native_followup/duplex.lease &&
      absent /tmp/native_followup/route.pending && absent /tmp/lx06-muse-switch &&
      ! pidof lx06-muse-dialogue >/dev/null && ! pidof lx06-muse >/dev/null
}
radio_free() {
    links=$(hcitool con) && [ "$links" = "Connections:" ] &&
      btmgmt -i hci0 advinfo | grep -q 'Instances list with 0 items'
}
# 进程缺失本身不能证明网关关闭。只接受原厂接口的明确状态。
gateway_state() {
    local reply info field supported enabled running state
    reply=$(ubus -t 3 call mibt_mesh mesh_status 2>/dev/null) || return 1
    [ "$(printf '%s\n' "$reply" | jsonfilter -e '@.code')" = 0 ] || return 1
    info=$(printf '%s\n' "$reply" | jsonfilter -e '@.info') || return 1
    for field in mesh_is_support mesh_is_enable mesh_is_running; do
        [ "$(printf '%s\n' "$info" | grep -oE "\"$field\"[[:space:]]*:[[:space:]]*(true|false)" | wc -l)" -eq 1 ] || return 1
    done
    supported=$(printf '%s\n' "$info" | jsonfilter -e '@.mesh_is_support') || return 1
    enabled=$(printf '%s\n' "$info" | jsonfilter -e '@.mesh_is_enable') || return 1
    running=$(printf '%s\n' "$info" | jsonfilter -e '@.mesh_is_running') || return 1
    state=$(printf '%s\n' "$info" | jsonfilter -e '@.mesh_status') || return 1
    case "$supported:$enabled:$running:$state" in
        true:true:true:BTMESH_IDLE)
            [ -x "$G" ] && pidof mibt_mesh_rtl >/dev/null || return 1
            echo active ;;
        true:false:false:BTMESH_IDLE|true:false:false:BTMESH_DISABLED|true:false:false:BTMESH_STOPPED)
            echo disabled ;;
        *) return 1 ;;
    esac
}
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
  [ "$(fw_env -g board_id)" = 3 ] && [ "$(fw_env -g boot_part)" = boot0 ] &&
  [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
  awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
       END{exit !(n==1 && ok)}' /proc/mounts || exit 10
private "$D" && private "$M" && private "$O" && secret "$D/sdk_token" &&
  { absent "$D/identity.json" || secret "$D/identity.json"; } && idle || exit 11
[ ! -L "$M/ssh-start.sh" ] &&
  [ "$(sha256sum "$M/ssh-start.sh"|cut -d' ' -f1)" = @BOOT@ ] &&
  [ "$(sha256sum "$O/install.sha256"|cut -d' ' -f1)" = @ROUTE@ ] &&
  (cd "$O" && sha256sum -c install.sha256 >/dev/null) &&
  sh "$O/manager.sh" status | grep -qx FULL_READY || exit 12
@LAUNCHER@
exec 8<"$M"
flock -n 8 && idle || exit 13
gateway=$(gateway_state) || { echo GATEWAY_UNKNOWN; exit 14; }
[ "$gateway" = disabled ] || [ "@ALLOW_PAUSE@" = yes ] || { echo GATEWAY_ACTIVE; exit 14; }
radio_free || exit 14
[ "$(df -k /tmp|awk 'END{print $4}')" -gt 23000 ] &&
  [ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 34500 ] || exit 15
installer=$PWD
w=$(mktemp -d /tmp/muse-pair.XXXXXX)
private "$w" || exit 16
cd "$w"
child=
# 只有本次启动的广播及由本次暂停的网关需要恢复。两个路径均在私有工作目录内。
restore() {
    if [ -f advertising ]; then
        timeout -t 4 btmgmt -i hci0 rm-adv 1 >/dev/null 2>&1 || :
        rm -f advertising
    fi
    if [ "$gateway" = active ] && [ -f restart ]; then
        # 原厂服务由 procd 异步管理。只恢复本轮暂停的网关。
        # 若第一次启动后仍无进程，最多补一次。不能把正在退出的旧进程当作恢复成功。
        local tries=0
        while :; do
            if ! pidof mibt_mesh_rtl >/dev/null; then
                case "$tries" in
                    0|4) timeout -t 5 "$G" start </dev/null >/dev/null 2>&1 8<&- || : ;;
                esac
            fi
            sleep 1
            if pidof mibt_mesh_rtl >/dev/null && [ "$(gateway_state)" = active ]; then break; fi
            tries=$((tries+1))
            [ "$tries" -lt 10 ] || return 1
        done
        rm -f restart
    fi
}
finish() {
    code=$?
    trap - EXIT
    trap '' HUP INT TERM
    if [ -n "$child" ]; then
        kill "$child" 2>/dev/null || :
        wait "$child" 2>/dev/null || :
    fi
    # 即使网关恢复失败，也不保留临时凭据和配对程序。
    if private "$w"; then rm -rf "$w/bundle"; fi
    if restore; then
        rm -f watch
        if [ "$gateway" = disabled ]; then
            if [ "$(gateway_state)" = disabled ]; then echo GATEWAY_UNCHANGED_OFF
            else echo CHECK_GATEWAY; code=30; fi
        elif pidof mibt_mesh_rtl >/dev/null; then echo GATEWAY_PROCESS_OK; fi
        cd /
        if private "$w"; then rm -rf "$w"; fi
    else
        echo CHECK_GATEWAY
        code=30
    fi
    exit "$code"
}
trap finish EXIT
trap 'exit 17' HUP INT TERM
@UNPACK@
[ -f bundle/pair-worker ] && [ -x bundle/pair-worker ] && [ ! -L bundle/pair-worker ] &&
    [ "$(sha256sum bundle/pair-worker | cut -d' ' -f1)" = "@WORKER@" ] || exit 18
chmod 755 bundle/pair-worker
mkdir -p bundle/etc bundle/state
cp /etc/resolv.conf bundle/etc/resolv.conf
cp "$D/sdk_token" bundle/state/
if secret "$D/identity.json"; then cp "$D/identity.json" bundle/state/; fi
chmod 755 bundle bundle/etc
chmod 644 bundle/etc/resolv.conf
chown -R 32376:32376 bundle/state
chmod 700 bundle/state
./radio </dev/null >advertisement 2>events 8<&- &
child=$!
i=0
until grep -Eq '^WAIT_RADIO name=MuseGadget[A-F0-9]{6}$' events; do
    i=$((i+1))
    kill -0 "$child" && [ "$i" -lt 18 ] || exit 19
    sleep 1
done
idle && radio_free && [ "$(gateway_state)" = "$gateway" ] || exit 20
# 保留一个闪断后的清理路径。若主进程正常退出，工作目录和标记已消失。
: >watch
(
    trap '' HUP INT TERM
    sleep 113
    if [ -f watch ] && private "$w"; then
        rm -rf "$w/bundle"
        restore || exit 1
        cd /
        private "$w" && rm -rf "$w"
    fi
) </dev/null >/dev/null 2>&1 8<&- &
if [ "$gateway" = active ]; then
    : >restart
    timeout -t 6 "$G" stop </dev/null >/dev/null 2>&1 8<&- || exit 21
    # stop 返回时进程和蓝牙资源可能还在释放，等待期间不广播。
    i=0
    while pidof mibt_mesh_rtl >/dev/null || ! radio_free; do
        idle && [ "$i" -lt 4 ] || exit 22
        i=$((i+1))
        sleep 1
    done
    echo "GATEWAY_RELEASE_WAIT_S=$i"
else
    [ "$(gateway_state)" = disabled ] || exit 22
fi
idle && radio_free || exit 22
: >mesh-stopped
: >begin
i=0
until grep -Eq '^MuseGadget[A-F0-9]{6} [0-9a-f]+ [0-9a-f]+$' advertisement; do
    i=$((i+1))
    kill -0 "$child" && [ "$i" -lt 5 ] || exit 23
    sleep 1
done
read -r name ad scan <advertisement || exit 23
echo "$name" | grep -Eq '^MuseGadget[A-F0-9]{6}$' &&
  [ "$ad" = 02010611070c245fcf4e31468bcf46ea381c3ddd7f04ffffff00 ] &&
  echo "$scan" | grep -Eq '^11094d757365476164676574[0-9a-f]{12}$' || exit 24
# 先广播 SDK 设备名。没有连接时只刷新一次，兼容读取带连字符名称的手机。
advertise() {
    timeout -t 4 btmgmt -i hci0 add-adv -c -t "$1" -d "$2" -s "$3" 1 >/dev/null || return 1
    : >advertising
}
advertise 85 "$ad" "$scan" || exit 25
echo "PAIR_WINDOW $name"
i=0
while kill -0 "$child" 2>/dev/null; do
    i=$((i+1))
    [ "$i" -lt 90 ] || exit 26
    if [ ! -f "$D/pairing.json" ]; then idle || exit 26; fi
    if [ "$i" = 36 ] && ! grep -q '^PHONE_CONNECTED ' events &&
       [ "$(hcitool con)" = "Connections:" ]; then
        timeout -t 4 btmgmt -i hci0 rm-adv 1 >/dev/null || exit 27
        rm -f advertising
        radio_free || exit 27
        advertise 48 02010604ffffff0011070c245fcf4e31468bcf46ea381c3ddd7f \
          "12094d7573654761646765742d${scan#11094d757365476164676574}" || exit 27
        echo "PAIR_REFRESH MuseGadget-${name#MuseGadget}"
    fi
    sleep 1
done
wait "$child" || :
child=
grep -qx DEVICE_RECORD_SAVED events && secret "$D/pairing.json" &&
    secret "$D/identity.json" || exit 28
echo PAIR_SAVED
grep -qx AUTH_COMPLETED events || { echo CHECK_PHONE; exit 29; }
