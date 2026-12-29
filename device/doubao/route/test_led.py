"""Replay the real LED worker and ROM helpers with file-only hardware stubs."""
from pathlib import Path
import subprocess
import sys
import tempfile


def main(stage):
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        common = (stage / "device/lx06_full/common.sh").read_text()
        led = (here / "led.sh").read_text()
        duplex = (here / "duplex_led.sh").read_text()
        paths = {
            "/tmp/lx06-full": "./full",
            "/tmp/native_followup/physical-wake": "./wake",
            "/tmp/mipns/mute": "./muted",
            "/tmp/silent.flag": "./silent",
        }
        for src, dst in paths.items():
            common = common.replace(src, dst)
            led = led.replace(src, dst)
            duplex = duplex.replace(src, dst)
        duplex = duplex.replace("/tmp/native_followup/duplex.", "./duplex.")
        duplex = duplex.replace("/tmp/native_followup", ".").replace("/tmp/mico_aivs_lab", ".")
        duplex = duplex.replace("/proc/uptime", "./uptime")
        (base / "full/runtime").mkdir(parents=True)
        (base / "full/run").mkdir()
        (base / "full/run/ready").touch()
        (base / "full/runtime/common.sh").write_text(common + r'''
full_private_file() { test -f "$1"; }
full_playback_led_effects() {
    if [ "$scenario" = query-error ]; then return 1
    elif [ -e native ]; then echo 5
    elif [ -e thinking ] && [ ! -e released ]; then echo 2
    fi
}
full_playback_led_pixel() {
    if [ "$scenario" = write-error ] && [ "$2" = 0x00c800 ]; then return 1; fi
    if [ -e thinking ] && [ ! -e released ]; then : > collision; fi
    if [ "$scenario" = playing-wait ] && [ "$2" = 0x00bc00 ]; then echo 103.31 > uptime; fi
    echo "$1 $2" >> pixels
}
sleep() {
    if [ "$1" = 0.08 ] || [ "$1" = 0.05 ]; then
        : > released
        case "$scenario" in
            mute-wait) : > muted;;
            handoff-wait) echo "11 200" > wake;;
            finish-wait) : > heard;;
        esac
    elif [ "$1" = 0.10 ]; then
        : > heard
    elif [ "$1" = 0.085 ]; then
        : > played
        case "$scenario" in
            handoff) echo "11 200" > wake;;
            mute) : > muted;;
        esac
    fi
}
kill() {
    case "$2" in
        111) [ ! -e heard ];;
        222) [ ! -e played ];;
        *) return 1;;
    esac
}
''')
        ctl = base / "full/runtime/native_asr_ctl"
        ctl.write_text("#!/bin/sh\necho 'mipns=11 aivs=12 phase=4 sequence=1 dialog=test final=0 finished=0'\n")
        ctl.chmod(0o700)
        for case in ("ok", "no-reply", "native", "stale", "mute", "handoff", "silent",
                     "delayed", "mute-wait", "handoff-wait", "finish-wait"):
            for name in ("muted", "native", "heard", "played", "pixels", "thinking",
                         "released", "collision"):
                (base / name).unlink(missing_ok=True)
            (base / "wake").write_text("11 100\n" if case != "stale" else "11 200\n")
            (base / "silent").write_text("1\n" if case == "silent" else "0\n")
            if case == "native":
                (base / "native").touch()
            if case == "delayed" or case.endswith("-wait"):
                (base / "thinking").touch()
            result = subprocess.run(["sh", "-c", "LX06_DOUBAO_WAKE='11 100'\nscenario=$2\n" + led,
                                     "worker", "111", case], cwd=base, text=True,
                                    input="" if case == "no-reply" or case.endswith("-wait") else "222\n",
                                    capture_output=True, timeout=3)
            assert result.returncode == (1 if case == "write-error" else 0), (case, result.stderr)
            assert not (base / "full/run/playback-led.active").exists(), case
            assert not (base / "collision").exists(), case
            if case in ("native", "stale", "silent") or case.endswith("-wait"):
                assert not (base / "pixels").exists(), case
                continue
            values = (base / "pixels").read_text().splitlines()
            assert values[:18] == [f"{i} 0x00c800" for i in range(18)], case
            assert ("DOUBAO_LED playing" in result.stdout) == (case != "no-reply"), case
            if case in ("mute", "handoff"):
                assert values[-1] == "0 0x00bc00", case  # no late overwrite
            else:
                assert values[-18:] == [f"{i} 0" for i in range(18)], case
        with (base / "full/runtime/common.sh").open("a") as common_file:
            common_file.write(r'''
step=0
ticks=0
kill() { [ "$2" = 333 ]; }
sleep() {
    if [ "$1" = 0.08 ]; then
        # Keep the ROM effect for 40 polls (3.2 s) without real sleeps.
        if [ ! -e released ]; then
            ticks=$((ticks+1))
            case "$scenario" in
                slow|mute-wait|handoff-wait|playing-wait|ended-wait|exit-wait)
                    [ "$ticks" -le 41 ] || exit 2
                    case "$scenario:$ticks" in
                        playing-wait:15|ended-wait:15) : > duplex.play ;;
                        ended-wait:36) rm -f duplex.play ;;
                        exit-wait:35) rm -f duplex.lease ;;
                    esac
                    [ "$ticks" -ge 40 ] || return 0
                    case "$scenario" in
                        mute-wait) : > muted; return ;;
                        handoff-wait) echo "11 200" > wake; return ;;
                    esac
                    echo "$ticks" > polls ;;
            esac
        fi
        # 40 busy samples plus the 80 ms interval between two empty samples.
        if [ "$scenario" = playing-wait ] && [ -e released ]; then echo 103.28 > uptime; fi
        : > released
        return
    fi
    step=$((step+1))
    if [ "$scenario" = playing-wait ]; then
        # Never leave the answering state before the call ends.
        if [ "$step" = 9 ]; then rm -f duplex.lease; fi
        [ "$step" -lt 10 ] || exit 2
        return 0
    fi
    if [ "$scenario" = late-clear ]; then
        # The last native LED frame can clear a ring after the effect ends.
        case "$step" in
            1) echo cleared >> pixels ;;
            5) echo cleared >> pixels ;;
            12) rm -f duplex.lease ;;
            13) exit 2 ;;
        esac
        return
    fi
    case "$step" in
        1) : > duplex.play ;;
        2) rm -f duplex.play
           case "$scenario" in
               mute) : > muted;;
               handoff) echo "11 200" > wake;;
               native) : > native;;
           esac ;;
        3) rm -f duplex.lease ;;
        *) exit 2 ;;
    esac
}
''')
        # The archived worker still acknowledges readiness to the Muse client.
        independent = "native_effect=" in duplex
        ack = "" if independent else "R"
        for case in ("ok", "delayed", "slow", "playing-wait", "ended-wait", "exit-wait",
                     "query-error", "write-error", "mute-wait", "handoff-wait",
                     "mute", "handoff", "native", "wrong-owner", "silent", "late-clear"):
            for name in ("muted", "native", "released", "pixels", "collision", "thinking", "duplex.play"):
                (base / name).unlink(missing_ok=True)
            (base / "wake").write_text("11 100\n")
            (base / "silent").write_text("1\n" if case=="silent" else "0\n")
            (base / "uptime").write_text("100.00\n")
            (base / "duplex.lease").write_text("444 1 11 100\n" if case=="wrong-owner" else "333 1 11 100\n")
            if case in ("delayed", "slow") or case.endswith("-wait"):
                (base / "thinking").touch()
            result = subprocess.run(["sh", "-c", "LX06_DOUBAO_WAKE='11 100'\nscenario=$2\n" + duplex,
                                     "duplex-led", "333", case], cwd=base, text=True,
                                    capture_output=True, timeout=3)
            assert result.returncode == (1 if case == "write-error" else 0), (case, result.stderr)
            assert not (base / "full/run/playback-led.active").exists(), case
            assert not (base / "collision").exists(), case
            if case == "slow":
                assert (base / "polls").read_text().strip() == "40"
                assert result.stderr.count("DOUBAO_LED waiting_for_native") == 1
                if independent:
                    assert "DOUBAO_LED native_effect=2 poll=1" in result.stderr
                    assert "DOUBAO_LED released polls=40" in result.stderr
            if case in ("query-error", "write-error"):
                assert not result.stdout
                if independent:
                    reason = "query_failed" if case == "query-error" else "green_failed"
                    assert reason in result.stderr, result.stderr
                continue
            if case in ("wrong-owner", "silent", "mute-wait", "handoff-wait", "exit-wait"):
                assert not (base / "pixels").exists(), case
                assert result.stdout == "", case
                continue
            values = (base / "pixels").read_text().splitlines()
            if case == "playing-wait":
                assert result.stdout == ack
                assert "DOUBAO_LED playing" in result.stderr
                assert "DOUBAO_LED listening" not in result.stderr
                if independent:
                    assert "first=playing handoff_ms=3280 render_ms=30" in result.stderr, result.stderr
                    assert result.stderr.count("handoff_ms=") == 1
                assert any(v.endswith(" 0x00bc00") for v in values), case
                assert not any(v.endswith(" 0x00c800") for v in values), case
                continue
            assert values[:18] == [f"{i} 0x00c800" for i in range(18)], case
            if case == "late-clear":
                assert values[19:37] == values[:18], "lost green after native handoff"
                assert values[-36:-18] == values[:18], "lost steady green later"
                assert values[-18:] == [f"{i} 0" for i in range(18)], case
                assert result.stdout == ack, case
                continue
            assert result.stdout == ack, case
            assert result.stderr.count("DOUBAO_LED playing") == 1, case
            if case in ("mute", "handoff", "native"):
                assert values[-1] == "0 0x00bc00", case
            else:
                assert result.stderr.count("DOUBAO_LED listening") == 2, case
                assert values[-18:] == [f"{i} 0" for i in range(18)], case
    print("LX06_DUPLEX_LED_OK")
    print("LX06_DOUBAO_LED_OK")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
