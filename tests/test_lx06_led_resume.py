"""Replay overlapping factory light effects without a speaker or real LEDs."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def led_fixture():
    client = (ROOT / 'device/native_first_client.sh').read_text()
    worker = re.search(r'^lx06_route_led_worker\(\) \{.*?^\}', client, re.M | re.S).group()
    worker = worker.replace('/tmp/silent.flag', './silent.flag')
    common = (ROOT / 'device/lx06_full/common.sh').read_text()
    common = common.replace('/tmp/mico_aivs_lab/event.log', './event.log')
    common = common.replace('/tmp/silent.flag', './silent.flag')
    common = common.replace('/tmp/native_followup/physical-wake', './wake')
    # Use the real queue parser and worker, but substitute files for the bus,
    # sysfs and monotonic clock. Advance the native dialog on each status read.
    common += r'''
RUN=.
full_private_file() { test -f "$1"; }
full_playback_led_pixel() {
    printf 'write %s %s %s\n' "$(cat step)" "$1" "$2" >> frames
}
'''
    driver = r'''
LX06_FULL_RUNTIME=.
log() { echo "$*"; }
monotonic_ms() { cat step; }
sleep() { echo "$1" >> delays; }
jsonfilter() { cat; }
ubus() {
    [ "$5" = status ] || { echo "$5" >> unexpected; return 1; }
    n=$(($(cat step)+1))
    echo "$n" > step
    [ "$n" -lt 52 ] || { : > stop; return 1; }
    # The first two polls are idle when the worker claims the ring.
    [ "$n" -ge 3 ] || return 0
    echo other-dialog > event.log
    if [ "$MODE:$n" = new:3 ]; then echo '42 2000' > wake; fi
    case "$MODE:$n" in
        stale:3|stale:4|new:3|long:3|changed:3) echo 11 ;;
        stale:5|stale:6|new:4|new:5|long:10|long:11|changed:5|changed:6) return 0 ;;
        changed:4) echo 1 ;;
        long:[4-9]) echo 11 ;;
        resume:3) return 0 ;;
        resume:4) echo 1 ;;
        resume:5) echo 2 ;;
        resume:6) return 0 ;;
        resume:7) echo 11 ;;
        resume:8) return 1 ;;
        resume:9) printf '2\n3\n' ;;
        resume:3[0-1]) return 0 ;;
        resume:32) echo 3 ;;
        resume:33|resume:34) return 0 ;;
        resume:*) [ "$n" -lt 35 ] && echo 2 || { : > stop; echo 3; } ;;
        onset:3) echo 1 ;;
        onset:4|onset:5) return 0 ;;
        stopped:3|error:3) return 0 ;;
        stopped:4|error:4) echo 2 ;;
        error:*) : > stop; return 1 ;;
        *) : > stop; echo 3 ;;
    esac
}
echo 0 > silent.flag
echo 0 > step
echo '42 1234' > wake
echo original-dialog > event.log
: > playing
: > frames
lx06_route_led_worker . original-dialog
'''
    return common, worker + '\n' + driver


class LX06LedResume(unittest.TestCase):
    def replay(self, mode):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            common, script = led_fixture()
            (root / 'common.sh').write_text(common)
            result = subprocess.run(['sh', '-c', 'MODE=' + mode + '\n' + script],
                                    cwd=root, capture_output=True, text=True, timeout=8)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((root / 'unexpected').exists(), 'must not cancel a factory effect')
            self.assertFalse((root / 'playback-led.active').exists())
            self.delays = [float(n) for n in (root / 'delays').read_text().splitlines()]
            writes = [line.split()[1:] for line in (root / 'frames').read_text().splitlines()]
            return writes, result.stdout

    def test_two_wakes_during_one_answer(self):
        writes, log = self.replay('resume')
        # A long native command, a single idle poll, a bus error and a second
        # wake must not cause any writes until two consecutive idle samples.
        self.assertEqual({int(n) for n, _, _ in writes}, {2, 3, 31, 34})
        self.assertEqual([int(p) for _, p, rgb in writes if rgb == '0x00ff00'],
                         list(range(18)))
        self.assertEqual(log.count('chase resumed'), 2)

    def test_command_between_accept_cue_and_first_pcm(self):
        writes, _ = self.replay('onset')
        self.assertEqual({int(n) for n, _, _ in writes}, {2, 5})
        self.assertTrue(any(rgb == '0x00ff00' for _, _, rgb in writes))

    def test_short_native_finish_is_rechecked_within_one_frame(self):
        writes, log = self.replay('stale')
        self.assertEqual({int(n) for n, _, _ in writes}, {2, 6})
        self.assertNotIn('chase paused', log)
        self.assertLessEqual(sum(self.delays[1:4]), 0.08)

    def test_new_wake_long_or_changed_effect_keeps_normal_guard(self):
        for mode, released in [('new', 5), ('long', 11), ('changed', 6)]:
            with self.subTest(mode=mode):
                writes, log = self.replay(mode)
                self.assertEqual({int(n) for n, _, _ in writes}, {2, released})
                self.assertIn('chase paused', log)

    def test_stop_during_new_dialog_or_bus_outage(self):
        for mode in ('stopped', 'error'):
            with self.subTest(mode=mode):
                writes, log = self.replay(mode)
                self.assertEqual({int(n) for n, _, _ in writes}, {2, 3})
                self.assertNotIn('chase resumed', log)
