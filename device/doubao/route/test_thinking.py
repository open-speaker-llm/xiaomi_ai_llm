"""Replay the actual duplex worker against files, never a speaker or a live bus."""
from pathlib import Path
import subprocess
import sys
import tempfile


FAKE = r'''
step=0
RUN=./run
kill() { [ "$1" = -0 ] && { [ "$2" = 777 ] || [ "$2" = 333 ]; }; }
full_private_file() { [ -f "$1" ] && [ ! -L "$1" ]; }
full_followup_led_finish() { :; }
jsonfilter() {
    [ "$*" = "-e @.header.id" ] || exit 7
    case "$scenario" in
        json-error) return 1;;
        mute-race) : > mute;;
        silent-race) echo 1 > silent;;
        wake-race) echo '1 4500' > wake;;
        lease-race) echo '778 6000 1 200' > duplex.lease;;
    esac
    cat
}
ubus() {
    printf 'request %s\n' "$*" >> trace
    case "$scenario" in
        refused) return 1;;
        ignored) return 0;;
        *) : > cleared;;
    esac
}
effect() {
    case "$scenario" in
        mixed) printf '2\n11\n'; return;;
        other) echo 5; return;;
        empty) return 0;;
        listen) if [ "$step" = 0 ]; then echo 1; return; fi;;
        ready) if [ "$step" = 0 ]; then echo 11; return; fi;;
        late) if [ "$step" = 6 ] || [ "$step" = 7 ]; then echo 11; return; fi;;
        again) if [ "$step" -ge 3 ] && [ "$step" -lt 11 ]; then echo 2; return; fi;;
    esac
    if [ ! -f cleared ]; then
        if [ "$step" -lt 11 ]; then echo 2; elif [ "$step" = 11 ]; then echo 11; fi
    fi
    return 0
}
full_playback_led_effects() {
    if [ "$step" = 0 ] && [ -f observed ]; then
        case "$scenario" in
            changed) echo 11; return;;
            failed) echo 2; return 1;;
            lost) rm route.pending;;
            stale) echo 'new-id' > event.log;;
        esac
    fi
    : > observed
    effect
}
full_playback_led_pixel() {
    if [ -n "$(effect)" ]; then echo collision >> trace; fi
    case "$2" in
        0x00c800) [ "$1" != 0 ] || echo "green $step" >> trace;;
        0x00bc00) echo "spinner $step" >> trace;;
    esac
}
sleep() {
    step=$((step+1))
    if [ "$step" -ge 17 ]; then : > duplex.lease; fi
    if [ "$step" -gt 19 ]; then exit 5; fi
}
case "$scenario" in
    playing|late) : > duplex.play;;
    no-route) rm route.pending;;
    wrong-owner) echo 'LX06_ROUTE_OWNER_V2 444 1 deepseek auto' > route.owner;;
    no-event) rm event.log;;
    wrong-dialog) echo other > event.log;;
    wrong-word) echo 'LX06_DOUBAO_V1 333 dialog-id 500' > route.pending; echo other >> route.pending;;
    muse) printf 'LX06_MUSE_V1 333 dialog-id 500\nmuse\n' > route.pending;;
    old-wake) printf 'LX06_DOUBAO_V1 333 dialog-id 100\ndoubao\n' > route.pending;;
    pending) echo '777 pending' > duplex.lease; : > duplex.play;;
    expired) echo '777 4999 1 200' > duplex.lease;;
    lease-wake) echo '777 6000 1 210' > duplex.lease;;
    no-lease) rm duplex.lease;;
    muted) : > mute;;
    replaced) echo "1 300" > wake;;
esac
'''


def replay(stage):
    source = (Path(__file__).parent / "duplex_led.sh").read_text()
    common = (stage / "device/lx06_full/common.sh").read_text()
    for src, dest in (("/tmp/lx06-full/runtime/common.sh", "./common.sh"),
                      ("/tmp/native_followup/physical-wake", "./wake"),
                      ("/tmp/native_followup", "."), ("/tmp/mico_aivs_lab", "."),
                      ("/tmp/mipns/mute", "./mute"), ("/tmp/silent.flag", "./silent"),
                      ("/proc/uptime", "./uptime")):
        common = common.replace(src, dest)
        source = source.replace(src, dest)
    assert "/tmp/" not in source
    scenarios = ("same playing late again ignored refused no-route wrong-owner no-event "
                 "wrong-dialog wrong-word muse old-wake pending expired lease-wake no-lease "
                 "muted replaced mixed other empty listen ready changed failed lost stale "
                 "json-error mute-race silent-race wake-race lease-race").split()
    for case in scenarios:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "run").mkdir()
            (root / "run/ready").touch()
            for name, val in {
                "common.sh": common + FAKE, "event.log": "dialog-id", "uptime": "5.0",
                "trace": "", "silent": "0", "wake": "1 200", "duplex.lease": "777 6000 1 200",
                "route.owner": "LX06_ROUTE_OWNER_V2 333 1 deepseek auto",
                "route.pending": "LX06_DOUBAO_V1 333 dialog-id 500\ndoubao",
            }.items():
                (root / name).write_text(val + "\n")
            r = subprocess.run(["/bin/sh", "-c", source, "duplex-led", "777"], cwd=root,
                               env={"PATH": "/usr/bin:/bin", "scenario": case, "LX06_DOUBAO_WAKE": "1 200"},
                               capture_output=True, text=True, timeout=4)
            assert r.returncode == 0 and "dialog-id" not in r.stderr, (case, r.stderr)
            lines = (root / "trace").read_text().split()
            tries = case in ("same", "playing", "late", "again", "ignored", "refused")
            expected = 'request -t 1 call led shut {"L":2}'.split() if tries else []
            assert lines[:len(expected)] == expected, (case, lines, r.stderr)
            assert "request" not in lines[len(expected):] and "collision" not in lines, case
            frames = lines[len(expected):]
            if tries:
                outcome = "failed" if case == "refused" else "sent"
                assert r.stderr.count("think_release=" + outcome) == 1, (case, r.stderr)
            if case in ("mixed", "other", "muted", "replaced", "no-lease", "lease-race",
                        "mute-race", "wake-race", "silent-race"):
                assert not frames, (case, frames)
                continue
            playing = case in ("playing", "late", "pending")
            assert set(frames[::2]) == {"spinner" if playing else "green"}, (case, frames)
            steps = [int(v) for v in frames[1::2]]
            first = 13  # Eleven thinking polls, one ready poll, one quiet interval.
            if case == "empty":
                first = 1
            elif tries and case not in ("refused", "ignored"):
                first = 2
            assert steps[0] == first, (case, steps, r.stderr)
            if case == "late":
                assert 9 in steps and not {6, 7, 8}.intersection(steps)
            if case == "again":
                assert 12 in steps and not set(range(3, 12)).intersection(steps)
    print("LX06_THINKING_OK", len(scenarios))


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
