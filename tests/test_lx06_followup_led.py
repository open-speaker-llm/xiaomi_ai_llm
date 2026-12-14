"""Check the complete native listen interval with a synthetic LED bus."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LX06FollowupLED(unittest.TestCase):
    def test_only_software_listen_blue_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test = ROOT / 'device/native_asr/test_lx06_followup_led.c'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-I', str(test.parent),
                            str(test), '-o', 'check'], cwd=root, check=True)
            subprocess.run(['./check'], cwd=root, check=True, timeout=5)

    def replay(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = (ROOT / 'device/native_first_client.sh').read_text()
            common = (ROOT / 'device/lx06_full/common.sh').read_text()
            listen = re.search(r'^wait_native_live_asr\(\) \{.*?^\}', client, re.M | re.S).group()
            for old, new in [('/tmp/native_followup/physical-wake', './wake'),
                             ('/tmp/native_followup_text', './text'),
                             ('/tmp/silent.flag', './silent.flag'),
                             ('/tmp/mipns/mute', './mute')]:
                listen, common = listen.replace(old, new), common.replace(old, new)
            common = common.replace('> /sys/devices/i2c-0/0-003a/led_rgb', '>> ./pixels')
            (root / 'common.sh').write_text(common + '\nRUN=.\nfull_private_file() { test -f "$1"; }\n')
            code = listen + r'''
LX06_FULL_RUNTIME=.
LX06_ROUTE_DIALOG=first
LX06_ROUTE_EVENTS=1
NATIVE_ASR_CTL=ctl
NATIVE_ASR_LISTEN_TIMEOUT=8
LED_FEEDBACK_TOKEN_FILE=token
echo '12 100' > wake
echo 0 > silent.flag
: > pixels
: > calls
finish_llm_playback() { :; }
route_beep_allowed() { return 1; }
set_busy() { :; }
clear_busy() { :; }
set_state() { :; }
log() { echo "$*"; }
led_feedback_llm_followup_listening() { echo generic; }
monotonic_ms() { echo 42; }
native_dialog_compact() { echo "$1"; }
jsonfilter() { cat; }
ubus() {
    case "$5" in
        status)
            if [ -e tail-effect ]; then
                echo 2; echo 11; rm tail-effect
                if [ "$MODE" = tailwake ]; then echo '12 888' > wake; fi
            else
                cat effect
            fi ;;
        shut) echo "$6" >> calls; : > effect ;;
        *) echo invalid >> calls; return 1 ;;
    esac
}
ctl() {
    case "$1" in
        status) printf 'mipns=12 aivs=13 phase=%s sequence=3 dialog=follow final=0 finished=0\n' "$(cat phase)" ;;
        listen)
            echo 4 > phase
            case "$MODE" in
                timeout) sleep 0.10; echo 1 > effect ;;
                other) echo 3 > effect ;;
                muted) : > mute; echo 1 > effect ;;
                failure) return 1 ;;
                idle|tail|tailwake) : > effect ;;
                *) echo 1 > effect ;;
            esac
            sleep 0.38
            cp pixels during
            case "$MODE" in
                handoff) echo '12 777' > wake; echo 8 > phase; echo 1 > effect; return 125 ;;
                answer) echo text; return 0 ;;
                tail|tailwake) : > tail-effect; return 124 ;;
                *) return 124 ;;
            esac ;;
    esac
}
echo 0 > phase
: > effect
if [ "$MODE" = s12a ]; then unset LX06_ROUTE_DIALOG LX06_ROUTE_EVENTS; fi
if [ "$MODE" = new_wake ]; then LX06_TURN_WAKE='12 99'; fi
wait_native_live_asr
echo "result=$?"
'''
            run = subprocess.run(['sh', '-c', code], cwd=root, text=True, capture_output=True,
                                 env=dict(os.environ, MODE=mode), timeout=5)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stderr, '')
            self.assertFalse((root / 'playback-led.active').exists())
            pixels = (root / 'pixels').read_text().splitlines()
            during = (root / 'during').read_text().splitlines() if (root / 'during').exists() else []
            return run.stdout, (root / 'calls').read_text().splitlines(), during, pixels

    def test_solid_green_until_timeout_or_next_answer(self):
        for mode, rc in [('timeout', 124), ('answer', 0), ('idle', 124)]:
            with self.subTest(mode=mode):
                log, calls, during, pixels = self.replay(mode)
                self.assertIn(f'result={rc}', log)
                self.assertNotIn('generic', log)
                self.assertEqual(calls, [] if mode == 'idle' else ['{"L":1}'])
                self.assertEqual(during[-18:], [f'{i} 0x00c800' for i in range(18)])
                self.assertEqual(pixels[-18:], [f'{i} 0' for i in range(18)])

    def test_physical_wake_keeps_its_own_blue(self):
        log, calls, during, pixels = self.replay('handoff')
        self.assertIn('result=125', log)
        self.assertEqual(calls, ['{"L":1}'])
        self.assertTrue(during)
        self.assertEqual(during, pixels)

    def test_new_wake_between_end_cue_and_listen_does_not_open_microphone(self):
        log, calls, during, pixels = self.replay('new_wake')
        self.assertIn('result=125', log)
        self.assertNotIn('native live listening', log)
        self.assertEqual((calls, during, pixels), ([], [], []))

    def test_timeout_waits_for_native_think_instead_of_dropping_cleanup(self):
        log, calls, during, pixels = self.replay('tail')
        self.assertIn('result=124', log)
        self.assertTrue(during)
        self.assertEqual(calls, [])
        self.assertEqual(pixels[-18:], [f'{i} 0' for i in range(18)])
        self.assertIn('followup cleared', log)

    def test_wake_during_delayed_cleanup_keeps_native_ring(self):
        log, calls, during, pixels = self.replay('tailwake')
        self.assertIn('result=124', log)
        self.assertEqual(calls, [])
        self.assertTrue(during)
        self.assertEqual(during, pixels)
        self.assertIn('followup handoff', log)

    def test_other_effect_muted_failed_and_s12a(self):
        for mode in ['other', 'muted', 'failure', 's12a']:
            with self.subTest(mode=mode):
                log, calls, _, pixels = self.replay(mode)
                self.assertEqual((calls, pixels), ([], []))
                self.assertEqual('generic' in log, mode == 's12a')
