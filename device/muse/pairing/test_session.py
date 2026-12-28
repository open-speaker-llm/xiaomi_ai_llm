"""只在本机模拟蓝牙广播和网关进程。不调用真实的无线设备或 SSH。"""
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
    if [ "$1" = stop ]; then rm -f mesh
    elif [ "${mode:-}" != failed_restore ]; then touch mesh; fi
}
btmgmt() {
    echo "$3" >>adv-ops
    if [ "$3" = add-adv ]; then
        [ "$mode" != refuse ] || return 1
        touch issued
    fi
}
touch mesh
"""
RADIO = r"""#!/bin/sh
echo 'WAIT_RADIO name=MuseGadget012ABC' >&2
while [ ! -f begin ]; do sleep 0.01; done
[ -f mesh-stopped ] && [ ! -f mesh ] || exit 2
echo 'MuseGadget012ABC 02010611070c245fcf4e31468bcf46ea381c3ddd7f04ffffff00 11094d757365476164676574303132414243'
while [ ! -f issued ]; do sleep 0.01; done
if [ "$mode" = ok ]; then
    echo OK >account/identity.json
    echo OK >account/pairing.json
    echo DEVICE_RECORD_SAVED >&2
    echo AUTH_COMPLETED >&2
fi
"""


class Session(unittest.TestCase):
    def test_already_bound(self):
        idle = SOURCE[SOURCE.index("idle() {"):SOURCE.index("radio_free() {")]
        code = 'D=.\nabsent() { test ! -e "$1"; }\n' + idle + 'idle\n'
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, "pairing.json").touch()
            self.assertNotEqual(subprocess.run(["sh", "-c", code], cwd=temp).returncode, 0)
        self.assertLess(SOURCE.index("&& idle || exit 11"), SOURCE.index('"$G" stop'))

    def test_restore(self):
        cleanup = SOURCE[SOURCE.index("restore() {"):SOURCE.index("cat >in.tar")]
        # 工作目录由 TemporaryDirectory 清理。用同步回放测试主恢复路径。
        cleanup = cleanup.replace("cd /", ":").replace('rm -rf "$w"', ":")
        body = SOURCE[SOURCE.index("./radio </dev/null"):].replace("-lt 18", "-lt 100")
        body = body[:body.index("# 保留一个闪断")] + body[body.index(": >restart"):]
        for mode, code in (("ok", 0), ("refuse", 25), ("cancel", 28), ("failed_restore", 30)):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                radio = Path(temp, "radio")
                radio.write_text(RADIO)
                radio.chmod(0o700)
                result = subprocess.run(["sh", "-c", MOCK + cleanup + body],
                                        env={"PATH": "/bin:/usr/bin", "mode": mode},
                                        cwd=temp, capture_output=True, text=True, timeout=8)
                self.assertEqual(result.returncode, code, (result.stdout, result.stderr, Path(temp, 'events').read_text()))
                self.assertEqual(Path(temp, "mesh").exists(), mode != "failed_restore")
                self.assertFalse(Path(temp, "bundle").exists())
                self.assertEqual(Path(temp, "gateway-ops").read_text(), "stop\nstart\n")
                self.assertEqual(Path(temp, "adv-ops").read_text(),
                                 "add-adv\n" if mode == "refuse" else "add-adv\nrm-adv\n")
                self.assertEqual("PAIR_SAVED" in result.stdout, mode == "ok")

    def test_watchdog(self):
        self.assertLess(SOURCE.index("sleep 113"), SOURCE.index('"$G" stop'))
        restore = SOURCE[SOURCE.index("restore() {"):SOURCE.index("finish() {")]
        code = MOCK + restore + 'rm mesh; touch restart advertising; restore; restore\n'
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["sh", "-c", code], cwd=temp, check=True)
            self.assertEqual(Path(temp, "gateway-ops").read_text(), "start\n")
            self.assertEqual(Path(temp, "adv-ops").read_text(), "rm-adv\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
