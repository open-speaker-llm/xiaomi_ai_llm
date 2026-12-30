"""用本机构建的 common.sh 回放等待灯。灯环和设备状态都用临时文件替代。"""
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
CASES = (
    "normal", "queued", "cancelled", "handoff", "interrupted", "replaced",
    "leave", "occupied", "native", "silent", "muted", "stale", "lease",
)
MOCK = r"""
full_private_file() { test -f "$1"; }
full_playback_led_effects() { if [ -f native ]; then echo 5; elif [ -f history ]; then echo 2; fi; }
full_playback_led_pixel() { echo "$1 $2" >>pixels; }
kill() { test "$2" = 333 && test ! -f dead; }
step=0
sleep() {
    if [ "$1" = 0.08 ]; then rm -f history; return; fi
    step=$((step+1))
    if [ "$step" = 20 ]; then
        case "$scenario" in
           normal|queued) touch dead;;
           cancelled) touch muted;;
           handoff) echo "22 91" > physical-wake;;
           interrupted) touch native;;
           replaced) echo "new owner" > ./full/run/playback-led.active;;
           leave) echo "NEW" > route.pending;;
        esac
    fi
    if [ "$step" -gt 21 ]; then exit 2; fi
}
"""


def local_paths(source):
    for device, local in (
        ("/tmp/lx06-full", "./full"), ("/tmp/native_followup/", "./"),
        ("/tmp/mipns/mute", "./muted"), ("/tmp/silent.flag", "./silent"),
        ("/proc/uptime", "./uptime"),
    ):
        source = source.replace(device, local)
    return source


def exercise(root, common, case):
    (root / "full/runtime").mkdir(parents=True)
    run = root / "full/run"
    run.mkdir()
    (run / "ready").touch()
    (root / "full/runtime/common.sh").write_text(local_paths(common) + MOCK)
    (root / "uptime").write_text("100 0\n")
    (root / "physical-wake").write_text("11 100\n")
    record = "NO\n" if case == "stale" else "LX06_MUSE_V1 99 e 11\nmuse\n"
    (root / "route.pending").write_text(record)
    (root / "silent").write_text("1" if case == "silent" else "0")
    marker = run / "playback-led.active"
    if case == "occupied":
        marker.write_text("someone else\n")
    if case == "lease":
        (root / "duplex.lease").touch()
    if case in ("native", "muted"):
        (root / case).touch()
    if case == "queued":
        (root / "history").touch()
    session = "LX06_MUSE_WAKE='11 100'\nLX06_MUSE_EVENT='99 e 11'\n"
    script = session + f"scenario={case}\n" + local_paths((HERE / "wake_led.sh").read_text())
    subprocess.run(
        ["/bin/sh", "-c", script, "wait", "333"], cwd=root, check=True, timeout=5,
    )
    if case == "occupied":
        assert marker.read_text() == "someone else\n"
    elif case == "replaced":
        assert marker.read_text() == "new owner\n"
    else:
        assert not marker.exists()
    if case in ("occupied", "silent", "native", "muted", "stale", "lease"):
        assert not (root / "pixels").exists()
        return
    pixels = (root / "pixels").read_text().splitlines()
    expected = [f"{i % 18} 0x003cc8" for i in range(20)]
    assert [x for x in pixels if x.endswith("0x003cc8")] == expected
    assert all("0x00c800" not in x and "0xc83c00" not in x for x in pixels)
    if case in ("cancelled", "handoff", "interrupted", "replaced"):
        assert pixels[-1] == expected[-1]
    else:
        assert pixels[-18:] == [f"{i} 0" for i in range(18)]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请启用 Python 断言")
    with tarfile.open(Path(sys.argv[1]) / "core.tar.xz") as package:
        shell = package.extractfile("common.sh").read().decode()
    for scenario in CASES:
        with tempfile.TemporaryDirectory() as temp:
            exercise(Path(temp), shell, scenario)
        print("OK", scenario)
