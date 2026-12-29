"""只在本机模拟蓝牙广播和网关进程。不调用真实的无线设备或 SSH。"""
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest

SOURCE = Path(__file__).with_name("session.sh").read_text()
MOCK = r"""
set -eu
D="$PWD/account"
mkdir "$D" bundle
G=mock_gateway
w="$PWD"
child=
private() { test "$1" = "$w"; }
secret() { test -s "$1"; }
pidof() { test -f mesh; }
sleep() { command sleep 0.03; }
idle() { test ! -f "$D/pairing.json"; }
radio_free() { return 0; }
hcitool() { echo Connections:; }
timeout() { shift 2; "$@"; }
mock_gateway() {
    echo "$1" >>gateway-ops
    if [ "$1" = stop ]; then
        if [ "$mode" = late_stop ]; then
            (command sleep 0.065; rm -f mesh) &
        else
            rm -f mesh
        fi
    elif [ "${mode:-}" = retry_start ] && [ ! -e tried ]; then touch tried
    elif [ "${mode:-}" != failed_restore ]; then touch mesh; fi
}
btmgmt() {
    echo "$3" >>adv-ops
    if [ "$3" = add-adv ]; then
        [ "$mode" != refuse ] || return 1
        touch issued
    fi
}
gateway=active
case "${mode:-}" in off|off_cancel) gateway=disabled ;; *) touch mesh ;; esac
gateway_state() { echo "$gateway"; }
"""
RADIO = r"""#!/bin/sh
echo 'WAIT_RADIO name=MuseGadget012ABC' >&2
while [ ! -f begin ]; do sleep 0.01; done
[ -f mesh-stopped ] && [ ! -f mesh ] || exit 2
echo 'MuseGadget012ABC 02010611070c245fcf4e31468bcf46ea381c3ddd7f04ffffff00 11094d757365476164676574303132414243'
while [ ! -f issued ]; do sleep 0.01; done
if [ "$mode" = ok ] || [ "$mode" = off ] || [ "$mode" = late_stop ] || [ "$mode" = retry_start ]; then
    echo OK >account/identity.json
    echo OK >account/pairing.json
    echo DEVICE_RECORD_SAVED >&2
    echo AUTH_COMPLETED >&2
fi
"""


class Session(unittest.TestCase):
    def test_gateway_query(self):
        query = SOURCE[SOURCE.index("gateway_state() {"):SOURCE.index('[ "$(id -u)"')]
        gate = SOURCE[SOURCE.index("gateway=$(gateway_state)"):SOURCE.index("radio_free || exit 14")]
        # 实际执行会话里的状态判断。模拟 ubus 响应、jsonfilter 和进程状态。
        mock = r"""
set -eu
G=/bin/sh
ubus() { cat reply; }
pidof() { [ "$daemon" = yes ]; }
jsonfilter() {
    "$python" -c 'import json,sys
x=json.load(sys.stdin)[sys.argv[1][2:]]
print(x if type(x) == str else json.dumps(x))' "$2"
}
"""
        enabled = dict(mesh_is_support=True, mesh_is_enable=True, mesh_is_running=True, mesh_status="BTMESH_IDLE")
        disabled = dict(enabled, mesh_is_enable=False, mesh_is_running=False)
        for info, pause, daemon, code in (
                (enabled, "yes", "yes", 0), (enabled, "no", "yes", 14),
                (enabled, "yes", "no", 14), (disabled, "no", "yes", 0),
                (disabled, "yes", "no", 0), (dict(disabled, mesh_status="BTMESH_DISABLED"), "no", "no", 0),
                (dict(disabled, mesh_status="BTMESH_STOPPED"), "no", "yes", 0),
                (dict(enabled, mesh_is_enable=False), "yes", "yes", 14),
                (dict(enabled, mesh_status="BUSY"), "yes", "yes", 14),
                (dict(disabled, mesh_is_running="false"), "no", "no", 14),
                (dict(disabled, mesh_is_support=False), "no", "no", 14), ({}, "yes", "no", 14)):
            with self.subTest(info=info, pause=pause, daemon=daemon), tempfile.TemporaryDirectory() as temp:
                Path(temp, "reply").write_text(json.dumps({"code": 0, "info": json.dumps(info)}))
                cmd = mock + query + gate.replace("@ALLOW_PAUSE@", pause)
                result = subprocess.run(["sh", "-c", cmd], cwd=temp, capture_output=True, text=True,
                                        env={"PATH": "/usr/bin:/bin", "python": sys.executable, "daemon": daemon})
                self.assertEqual(result.returncode, code, result.stderr)
        self.assertLess(SOURCE.index("gateway=$(gateway_state)"), SOURCE.index("@UNPACK@"))

    def test_already_bound(self):
        idle = SOURCE[SOURCE.index("idle() {"):SOURCE.index("radio_free() {")]
        code = 'D=.\nabsent() { test ! -e "$1"; }\n' + idle + 'idle\n'
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, "pairing.json").touch()
            self.assertNotEqual(subprocess.run(["sh", "-c", code], cwd=temp).returncode, 0)
        self.assertLess(SOURCE.index("&& idle || exit 11"), SOURCE.index('"$G" stop'))

    def test_restore(self):
        cleanup = SOURCE[SOURCE.index("restore() {"):SOURCE.index("@UNPACK@")]
        # 工作目录由 TemporaryDirectory 清理。用同步回放测试主恢复路径。
        cleanup = cleanup.replace("cd /", ":").replace('rm -rf "$w"', ":")
        body = SOURCE[SOURCE.index("./radio </dev/null"):].replace("-lt 18", "-lt 100")
        body = body[:body.index("# 保留一个闪断")] + body[body.index('if [ "$gateway" = active ]; then'):]
        for mode, code in (("ok", 0), ("late_stop", 0), ("retry_start", 0), ("refuse", 25), ("cancel", 28), ("failed_restore", 30), ("off", 0), ("off_cancel", 28)):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                radio = Path(temp, "radio")
                radio.write_text(RADIO)
                radio.chmod(0o700)
                result = subprocess.run(["sh", "-c", MOCK + cleanup + body],
                                        env={"PATH": "/bin:/usr/bin", "mode": mode},
                                        cwd=temp, capture_output=True, text=True, timeout=8)
                self.assertEqual(result.returncode, code, (result.stdout, result.stderr, Path(temp, 'events').read_text()))
                self.assertEqual(Path(temp, "mesh").exists(), mode not in ("failed_restore", "off", "off_cancel"))
                self.assertFalse(Path(temp, "bundle").exists())
                if mode.startswith("off"):
                    self.assertFalse(Path(temp, "gateway-ops").exists())
                    self.assertIn("GATEWAY_UNCHANGED_OFF", result.stdout)
                else:
                    expected = "stop\nstart\n"
                    if mode in ("retry_start", "failed_restore"):
                        expected += "start\n"
                    self.assertEqual(Path(temp, "gateway-ops").read_text(), expected)
                self.assertEqual(Path(temp, "adv-ops").read_text(),
                                 "add-adv\n" if mode == "refuse" else "add-adv\nrm-adv\n")
                self.assertEqual("PAIR_SAVED" in result.stdout, mode in ("ok", "off", "late_stop", "retry_start"))

    def test_watchdog(self):
        self.assertLess(SOURCE.index("sleep 113"), SOURCE.index('"$G" stop'))
        restore = SOURCE[SOURCE.index("restore() {"):SOURCE.index("finish() {")]
        code = MOCK + restore + 'rm mesh; touch restart advertising; restore; restore\n'
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["sh", "-c", code], cwd=temp, check=True)
            self.assertEqual(Path(temp, "gateway-ops").read_text(), "start\n")
            self.assertEqual(Path(temp, "adv-ops").read_text(), "rm-adv\n")
        # 即使留下恢复标记，原本关闭的网关也不能被看门狗启动。
        with tempfile.TemporaryDirectory() as temp:
            code = MOCK + restore + "touch restart advertising; restore; restore\n"
            subprocess.run(["sh", "-c", code], cwd=temp, check=True, env={"mode": "off", "PATH": "/bin:/usr/bin"})
            self.assertFalse(Path(temp, "gateway-ops").exists())
            self.assertEqual(Path(temp, "adv-ops").read_text(), "rm-adv\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
