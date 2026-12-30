"""用文件替身模拟切换、正常恢复和启动失败。不会打开连接。"""
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
s = (HERE/"guard.sh").read_text()
s=s[:s.index('private "$T" && private "$M" || exit 1')]
s=s.replace("export PATH=/bin:/usr/bin:/sbin:/usr/sbin","")
# 只有在独立临时目录启用文件替身。
mock = r"""
R=./current; O=./orig; T=./test; N=./ram; FLAG=$N/dialogue.enabled; LIVE=$R/run/client.log
private() { test -d "$1"; }
owns() { test "$(cat "$R/id" 2>/dev/null)" = "$1"; }
clean() { owns "$1" && test -f "$R/stopped"; }
ready() { owns "$2" && test -f "$R/run/ready"; }
wait_ready() { ready "$@"; }
wait_free() { :; }
base() { :; }
preview() { test -d "$1"; }
preflight() { :; }
pause_keys() { : >paused; }
launch_keys() { rm -f paused; }
idle() { :; }
native_audio() { test "$mode" != no_reference; }
compact_once() { test ! -e compacted && touch compacted; }
now() { echo 120; }
dmesg() {
    echo '[119.982738@3] fw_env: page allocation failure: order:4, mode:0'
    echo '[120.101010@1] other: page allocation failure: order:4, mode:0'
    if [ "$mode" = fragmented ]; then
        echo '[120.782731@0] fw_env: page allocation failure: order:4, mode:0'
    fi
}
hash_is() { test -f "$1"; }
timeout() { test "$mode" != inspect; }
sh() {
    case "$1 $2" in
        "./orig/manager.sh stop") rm "$R/run/ready"; touch "$R/stopped" ;;
        "./ram/manager.sh start")
           if test "$mode" = start; then return 1; fi
           mkdir -p "$R/run"
           echo "$TRIAL" > "$R/id"
           echo yes > "$R/run/ready"
           touch "$LIVE"
           : >"$T/arm" ;;
        "./ram/manager.sh stop") rm "$R/run/ready"; touch "$R/stopped" ;;
        "./orig/manager.sh start")
           if [ "$mode" = fragmented ] && [ ! -f compacted ]; then return 1; fi
           if [ "$mode" = unrelated ]; then return 1; fi
           rm "$R/stopped"; : >"$R/run/ready" ;;
        *) return 1 ;;
    esac
}
sleep() {
  if test -f "$FLAG"; then echo '[LX06-MUSE] exit=0' >> "$LIVE"; fi
  if test -f "$T/used"; then touch "$T/finish"; fi
}
exec 8</dev/null
mkdir -p "$R/run" "$O" "$T/package"
echo "$STABLE" > "$R/id"
touch "$R/run/ready"
mode=$1
trial || exit $?
"""
for mode,code in (("success",0),("start",35),("inspect",36),("no_reference",37),("fragmented",0),("unrelated",69)):
    with tempfile.TemporaryDirectory() as tmp:
        run=subprocess.run(["sh","-s","--",mode],cwd=tmp,input=s+mock,text=True,timeout=6,capture_output=True)
        assert (Path(tmp)/"compacted").exists() == (mode=="fragmented"), (mode,run.stdout)
        if mode=="unrelated":
            assert run.returncode==code and "RECOVERY_FAILED_69" in run.stdout, (run.returncode,run.stdout,run.stderr)
            print("GUARD_OK",mode)
            continue
        assert run.returncode==code and "ORIGINAL_READY" in run.stdout, (run.returncode,run.stdout,run.stderr)
        assert not (Path(tmp)/"paused").exists()
        assert (Path(tmp)/"current/run/ready").exists()
        if mode=="success":assert "WINDOW_CLOSED" in run.stdout
        print("GUARD_OK",mode)
