"""以本地替身验证休眠检查。没有设备或网络访问。"""

import subprocess
import tempfile
from pathlib import Path

from sleep_probe import PROBE, script

MOCK = r"""
set -eu
M=. O=. D=. A=. N=preview T=trial STABLE=original
mode=$1
private() { test -d "$1"; }
base() { :; }
ready() { :; }
idle() { :; }
absent() { test ! -e "$1"; }
sh() { echo WAITING_FOR_KEYS; }
flock() { :; }
awk() { :; }
hash_is() { test "$mode" != bad_digest; }
pause_keys() { : >paused; echo PAUSE; }
launch_keys() { rm -f paused; echo RESTORE; }
keys_wait() { test ! -e paused; }
timeout() {
    if [ "$4" = check ]; then
        echo do-not-print-this
        if [ "$mode" = running ]; then echo VM_STATUS=RUNNING; else echo VM_STATUS=SUSPENDED; fi
        return 0
    fi
    test "$4" = check-link && test -f paused || return 91
    echo EDGE_HTTP=502
    if [ "$mode" = refused ]; then echo WAKE_HTTP=401; return 2; fi
    echo WAKE_HTTP=200
    echo 'TRANSPORT_AUTH_OK NO_CALL'
}
"""

script()
for mode, expected in (("running", 0), ("suspended", 0), ("refused", 30), ("bad_digest", 26)):
    with tempfile.TemporaryDirectory() as tmp:
        cmd = MOCK + PROBE.replace("/tmp/lx06-link-check.", "./test.")
        case = subprocess.run(
            ["/bin/sh", "-c", cmd, "test", mode], cwd=tmp, input="fixture",
            text=True, capture_output=True, timeout=5,
        )
        out = case.stdout.splitlines()
        assert case.returncode == expected, (mode, case)
        assert "do-not-print-this" not in out and not list(Path(tmp).iterdir())
        assert out[-1] == "STANDBY_CONFIRMED"
        if mode in ("suspended", "refused"):
            assert out.count("PAUSE") == out.count("RESTORE") == 1
            assert out.count("EDGE_HTTP=502") == 1
            assert ("WAKE_HTTP=401" if mode == "refused" else "WAKE_HTTP=200") in out
        else:
            assert not set(out).intersection({"PAUSE", "RESTORE", "EDGE_HTTP=502"})
        print("SLEEP_PROBE_OK", mode)
