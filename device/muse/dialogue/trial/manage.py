"""LX06 试用控制。先在本机固定校验清单，再用既有连接上传到新建的私有内存目录。"""

import hashlib
import io
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CONNECT = ROOT/"backups/lx06-recovery-20261110-final/connect.command"
FILES = ["manager.sh", "core.tar.xz","payload.sha256","shared.sha256","install.sha256","doubao-voice","lx06-muse-dialogue"]
BOOT = "0c5c9f5b3a222721b32afb884c4c546be97490a6c35153f5a284ff4838995ea5"
OLD_INSTALL = "6e4c5578576105b71dfa03ebff38ed564af4b5bd95168ddec96edd571c3bd8a8"
OLD_PAYLOAD = "4be61f8e14a060fc77746831559fbc9d4cea1c380c9e481fad61fcfa74387c91"
KEYS = "155c50f88dcd002e2c6c843ca9309b6f7b1d8c364a018ad94965c22f9e351fea"
ORIGINAL = "ab6e6298aaee70f2169677c01c3106f6cf9db8fd24afbfbb1b4de046fdb6fc53"

def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def prepare(package):
    parts = {x:(package/x).read_bytes() for x in FILES}
    installation = "".join(f"{sha(parts[x])}  {x}\n" for x in sorted(FILES) if x!="install.sha256").encode()
    if parts["install.sha256"] != installation:
        raise ValueError("安装清单不符")
    values = dict(BOOT=BOOT,KEYS=KEYS,ORIGINAL=ORIGINAL,OLD_INSTALL=OLD_INSTALL,OLD_PAYLOAD=OLD_PAYLOAD,
                  ENABLED=sha(b"LX06_MUSE_KEYS_V1\n"),FLAG=sha(b"LX06_MUSE_DIALOGUE_V1\n"),
                  NEW_INSTALL=sha(installation),NEW_PAYLOAD=sha(parts["payload.sha256"]))
    manager = parts["manager.sh"].decode()
    for item in ["\nPACKAGE=/tmp/lx06-route-package\nRUNTIME_FILES=$DATA\n", "PAYLOAD_SHA="+values["NEW_PAYLOAD"],
                 "LX06_MUSE_SHA="+sha(parts["lx06-muse-dialogue"]),"LX06_DOUBAO_SHA="+sha(parts["doubao-voice"])]:
        if item not in manager: raise ValueError("管理入口不匹配")
    with tarfile.open(package/"core.tar.xz") as core:
        client=core.extractfile("native_first_client.sh").read()
        if b"/data/lx06-route/" in client or b"/tmp/lx06-route-package/lx06-muse-dialogue" not in client:
            raise ValueError("临时路径不匹配")
    guard=(HERE/"guard.sh").read_text()
    for key,val in values.items(): guard=guard.replace("@"+key+"@",val)
    if "@" in guard: raise ValueError("缺少校验值")
    guard=guard.encode()
    for script in [guard,parts["manager.sh"],client]:
        subprocess.run(["/bin/sh","-n"],input=script,check=True)
    data=io.BytesIO()
    with tarfile.open(fileobj=data, mode="w",format=tarfile.USTAR_FORMAT) as tar:
        for name,content in [("guard.sh",guard),*(("package/"+k,b) for k,b in parts.items())]:
            entry=tarfile.TarInfo(name)
            entry.size=len(content)
            entry.mode=0o700 if Path(name).name in ["guard.sh","manager.sh","lx06-muse-dialogue","doubao-voice"] else 0o600
            tar.addfile(entry,io.BytesIO(content))
    return data.getvalue(),sha(guard),values


HEADER = r"""
set -eu
umask 077
ulimit -c 0
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
T=/tmp/lx06-muse-trial
R=/tmp/lx06-full
N=/tmp/lx06-route-package
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] && [ "$(fw_env -g board_id)" = 3 ] &&
 [ "$(fw_env -g boot_part)" = boot0 ] && [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] || exit 10
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
private() { [ -d "$1" ] && [ ! -L "$1" ] && [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]; }
hash_is() { [ -f "$1" ] && [ ! -L "$1" ] && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]; }
valid() { private "$T" && hash_is "$T/guard.sh" @GUARD@; }
"""
COMMANDS = {
    "clean":r"""
valid && absent "$N" && absent "$T/stable" &&
  hash_is /data/lx06-maintenance/ssh-start.sh @BOOT@ &&
  hash_is /data/lx06-route/install.sha256 @OLD_INSTALL@ &&
  (cd /data/lx06-route && sha256sum -c install.sha256 >/dev/null) &&
  [ "$(cat "$R/run/ready")" = "@OLD_PAYLOAD@" ] &&
  sh /data/lx06-route/manager.sh status | grep -qx FULL_READY || exit 41
sh /data/lx06-muse/standby.sh status | grep -qx STANDBY_RUNNING || exit 42
if [ -f "$T/supervisor" ];then
    grep -q ' ORIGINAL_READY$' "$T/log" || exit 43
    ! kill -0 "$(cat "$T/supervisor")" 2>/dev/null || exit 44
fi
private "$T/package" && hash_is "$T/package/install.sha256" @NEW_INSTALL@ &&
  (cd "$T/package" && sha256sum -c install.sha256 >/dev/null) || exit 45
if ! absent "$T/finished";then
    private "$T/finished" && [ "$(cat "$T/finished/package.id")" = "LX06_ROUTE_PACKAGE_V1 @NEW_PAYLOAD@" ] &&
        grep -qx RESTORED "$T/finished/stopped" && absent "$T/finished/manager.lock" &&
        absent "$T/finished/run/auth.headers" || exit 46
fi
awk -v p="$T" '$5==p || index($5,p"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo || exit 47
rm -rf /tmp/lx06-muse-trial
absent "$T" && echo TEMPORARY_TRIAL_FILES_CLEARED
""",
    "stage": r"""
absent "$T" && absent "$N" && [ "$(df -k /tmp | awk 'END{print $4}')" -gt 15000 ] &&
 awk '/MemAvailable:/{ok=$2>37000} END{exit !ok}' /proc/meminfo || exit 11
mkdir -m 700 "$T"
cd "$T"
mkdir -m 700 package
cat >upload.tar
hash_is upload.tar @TAR@ || exit 12
tar -xf upload.tar
rm -f upload.tar
valid || exit 13
sh -n guard.sh
sh guard.sh check
""",
    "check": 'valid && sh "$T/guard.sh" check || exit $?',
    "link":r"""
valid && private "$N" && hash_is "$N/install.sha256" @NEW_INSTALL@ &&
 (cd "$N" && sha256sum -c install.sha256 >/dev/null) &&
 [ "$(cat "$R/run/ready")" = "@NEW_PAYLOAD@" ] && absent "$T/finish" &&
 absent "$T/active" && absent "$T/arm" && absent "$N/dialogue.enabled" &&
 absent /tmp/native_followup/duplex.lease && absent /tmp/native_first_busy &&
 absent /tmp/mipns/mute && absent /tmp/native_followup/route.pending &&
 grep -q ' WAITING_FOR_ARM$' "$T/log" || exit 21
timeout -t 44 "$N/lx06-muse-dialogue" check-link </dev/null
""",
    "run": r"""
valid && absent "$T/log" && absent "$T/finish" || exit 15
cd "$T"
(trap '' HUP; exec /bin/sh "$T/guard.sh" run) </dev/null >log 2>&1 &
echo "$!" > supervisor
echo TRIAL_REQUESTED
""",
    "arm":r"""
valid && private "$N" && hash_is "$N/install.sha256" @NEW_INSTALL@ &&
 [ "$(cat "$R/run/ready")" = "@NEW_PAYLOAD@" ] && absent "$T/finish" &&
 absent "$T/active" && absent "$T/arm" && absent "$N/dialogue.enabled" &&
 absent /tmp/mipns/mute && absent /tmp/native_first_busy && absent /tmp/native_followup/route.pending &&
 grep -q ' WAITING_FOR_ARM$' "$T/log" || exit 16
(set -C; : >"$T/arm")
i=0
while [ "$i" -lt 9 ];do
 if hash_is "$N/dialogue.enabled" @FLAG@ && [ -f "$T/active" ];then echo WINDOW_OPEN;date;exit 0;fi
 sleep 1;i=$((i+1))
done
rm -f "$T/arm"
exit 17
""",
    "finish":r"""
valid || exit 18
: >"$T/finish"
echo FINISH_REQUESTED
""",
    "recover":r"""
valid && [ -f "$T/log" ] && [ ! -L "$T/log" ] || exit 19
rc=0
sh "$T/guard.sh" recover >>"$T/log" 2>&1 || rc=$?
tail -n 8 "$T/log" | grep -E '^[0-9]+ (RECOVERING|RECOVERY_FAILED_[0-9]+|STABLE_FULL_READY|ORIGINAL_READY)$' || :
exit "$rc"
""",
    "status":r"""
valid || exit 20
if [ -f "$T/log" ]; then tail -n 30 "$T/log" | grep -E '^([0-9]+ [A-Z_0-9]+|DIALOGUE_|DEVICE_AUTH_OK|TRANSPORT_AUTH_OK|CONTROL_OK|RESAMPLE_|ROUTED |START_REQUESTED|VM_STATUS=[A-Z]+|(EDGE_HTTP|RESUME_WAIT_S|WAKE_HTTP)=|STOP [a-z_]+$|PAYLOAD_REJECTED|RESTORE_NOT_CONFIRMED|STOP_TIMEOUT|MANAGER_NOT_RUNNING)' || :;fi
if [ -s "$T/supervisor" ] && kill -0 "$(cat "$T/supervisor")" 2>/dev/null;then echo SUPERVISED;fi
if [ -f "$R/run/ready" ];then
 case "$(cat "$R/run/ready")" in
    @OLD_PAYLOAD@) echo ORIGINAL; sh /data/lx06-muse/standby.sh status | grep -v '^LAST ' || :;;
    @NEW_PAYLOAD@)
       echo PREVIEW
       hash_is "$N/dialogue.enabled" @FLAG@ && echo WINDOW_OPEN || :
       [ -e /tmp/native_followup/duplex.lease ] && echo AUDIO_LEASE || :
       [ -e /tmp/native_followup/route.pending ] && echo PENDING || :
       [ -e /tmp/mipns/mute ] && echo MUTED || :
       grep -E '^(DIALOGUE_|TRANSPORT_AUTH_OK|DEVICE_AUTH_OK|VM_STATUS=[A-Z]+|(EDGE_HTTP|RESUME_WAIT_S|WAKE_HTTP)=[0-9]+$|STOP [a-z_]+$)' "$R/run/client.log" | tail -18 || :
       awk '/\[LX06-MUSE\] start$/{n++} /\[LX06-MUSE\] stopped$/{s++} /\[LX06-MUSE\] exit=[0-9]+$/{e++} END{print "ROUTED",n+0,"RETURNED",e+0,"REFUSED",s+0}' "$R/run/client.log"
       if [ -e /tmp/native_followup/events.log ];then awk '/LX06_ROUTE_FINAL/{n++} /reason=muse/{m++} END{print "ROUTE_EVENTS",n+0,"MUSE",m+0}' /tmp/native_followup/events.log;fi
       ;;
    *) echo OTHER;;
 esac
else echo SERVICE_TRANSITION; fi
if [ -f "$R/stopped" ];then grep -E '^(RESTORED|RESTORE_FAILED)$' "$R/stopped" || :;fi
if [ -f "$R/last-reason" ];then grep -E '^[a-z_]+$' "$R/last-reason" || :;fi
awk '/MemAvailable:/{print $1,$2}' /proc/meminfo
date
"""
}


def run(action,package):
    data,guard,values=prepare(package)
    print("GUARD",guard,"INSTALL",values['NEW_INSTALL'],flush=True)
    if action=="offline": return
    cmd=HEADER+COMMANDS[action]
    for key,val in dict(values,GUARD=guard,TAR=sha(data)).items():
        cmd=cmd.replace("@"+key+"@",val)
    subprocess.run(["sh","-n"],input=cmd.encode(),check=True)
    ret=subprocess.run([str(CONNECT),shlex.join(["/bin/sh","-c",cmd])],input=data if action=="stage" else b"",timeout=135)
    raise SystemExit(ret.returncode)


if __name__ == "__main__":
    run(sys.argv[1],Path(sys.argv[2]))
