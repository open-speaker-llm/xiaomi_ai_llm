import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'device/native_asr'


class LX06RouteEventsTest(unittest.TestCase):
    def test_followup_with_private_auth_does_not_use_first_turn_timing_wrapper(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            header = root / 'auth.headers'
            header.write_text('Authorization: Bearer synthetic-test-token\n')
            header.chmod(0o600)
            native_web = shlex.quote(str(ROOT / 'device/lib/native_web.sh'))
            script = '. ' + native_web + '\n' + r'''
LLM_AUTH_HEADER_FILE="$FIX/auth.headers"
LLM_WEB_MARK_DIR="$FIX"
LLM_API_BASE=https://example.invalid
LLM_DIRECT_TIMEOUT=5
NATIVE_ASR_CTL=trace_curl
LX06_ROUTE_DIALOG=fixture
ls() { printf '%s\n' '-rw------- 1 0 0'; }
log() { :; }
llm_web_now_ms() { echo 1000; }
llm_web_init() { :; }
llm_web_enrich() { LLM_WEB_MESSAGES="$1"; }
llm_web_left_ms() { echo 0; }
llm_web_mark() { :; }
llm_build_request() { echo '{}'; }
trace_curl() { printf 'traced:%s:%s:%s\n' "$2" "$3" "$4"; }
curl() { printf 'plain\n'; }
LX06_ROUTE_FINAL_MS=1000
LX06_ROUTE_EVENT_MS=1005
llm_open_stream '[]' || exit 1
LX06_ROUTE_FINAL_MS=''
LX06_ROUTE_EVENT_MS=''
llm_open_stream '[]'
'''
            result = subprocess.run(['sh', '-c', script], env={**os.environ, 'FIX': temp},
                                    capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stdout.splitlines(), ['traced:fixture:1000:1005', 'plain'])

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_open_intent_requires_more_than_a_device_word(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'intent.c'
            source.write_text(r'''
#include "control.h"
#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
#define NATIVE_BUSY_FILE CONTROL_DIR "/busy"
static void note(const char *fmt, ...) { (void)fmt; }
#include "failure_gate.h"
#include "lx06_route_events.h"
int main(void) {
    const char *native[] = {"现在几点了", "请把客厅灯关掉", "关掉卧室空调", "把空调调到二十六度",
        "为什么客厅灯关不掉", "关灯，然后解释为什么天空是蓝色的", "客厅灯开了吗", "调高一点"};
    const char *open[] = {"为什么天空是蓝色的", "为什么灯泡会发热", "比较电磁炉和燃气灶",
        "帮我写一句提醒大家关灯的话", "用一句话解释为什么海水是咸的"};
    for (size_t i = 0; i < ROUTE_COUNT(native); i++) assert(!lx06_open_question(native[i]));
    for (size_t i = 0; i < ROUTE_COUNT(open); i++) assert(lx06_open_question(open[i]));
}
''')
            binary = Path(temp) / 'intent'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                            '-I', str(NATIVE), str(source), '-lpthread', '-o', str(binary)], check=True)
            subprocess.run([str(binary)], timeout=5, check=True)

    def test_matching_notification_and_timeout_consume_each_dialog_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ctl = root / 'ctl'
            ctl.write_text('#!/bin/sh\nprintf "1025\\n"\n')
            ctl.chmod(0o700)
            shell = (ROOT / 'device/native_first_client.sh').read_text()
            functions = '\n'.join(re.search(rf'^{name}\(\) \{{.*?^\}}', shell, re.M | re.S).group()
                                  for name in ('lx06_route_handle', 'lx06_route_play_turn'))
            path = shlex.quote(str(root / 'route.pending'))
            functions = functions.replace('/tmp/native_followup/route.pending', path)
            script = functions + '\npending=' + path + '\nNATIVE_ASR_CTL=' + shlex.quote(str(ctl)) + r'''
FOLLOWUP_ENABLED=0
log() { printf '%s\n' "$*"; }
handle_llm_dialog() { printf 'request:%s:%s\n' "$1" "$2"; }
printf 'LX06_ROUTE_V1 %s first 1000\n为什么天空是蓝色的？\n' "$$" > "$pending"
lx06_route_handle stale
test -f "$pending" || exit 91
lx06_route_handle first
lx06_route_handle first
printf 'LX06_ROUTE_V1 %s second 1000\n比较木头和铁。\n' "$$" > "$pending"
lx06_route_handle ''
lx06_route_handle second
test ! -e "$pending"
'''
            result = subprocess.run(['sh', '-c', script], capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stdout.splitlines(), [
                '[LX06-ROUTE-RECEIVED] dialog=first final_to_event_ms=25 via=event',
                'request:lx06-first:为什么天空是蓝色的？',
                '[LX06-ROUTE-RECEIVED] dialog=second final_to_event_ms=25 via=timeout',
                'request:lx06-second:比较木头和铁。',
            ])

    def test_followup_uses_same_history_after_playback_and_exits_cleanly(self):
        client = (ROOT / 'device/native_first_client.sh').read_text()
        functions = '\n'.join(re.search(rf'^{name}\(\) \{{.*?^\}}', client, re.M | re.S).group()
                              for name in ('lx06_route_play_turn', 'lx06_route_followup'))
        script = functions + r'''
FOLLOWUP_ENABLED=1
SUPPRESS_DUP_SECONDS=8
NATIVE_ASR_CTL=ctl
LX06_ROUTE_DIALOG=first
LX06_ROUTE_FINAL_MS=1000
LX06_ROUTE_EVENT_MS=1025
listen_count=0
ctl() { printf 'mipns=1 aivs=2 phase=0 sequence=1 dialog=second final=1 finished=1\n'; }
log() { printf '%s\n' "$*"; }
set_state() { printf 'state:%s\n' "$1"; }
clear_busy() { printf 'busy:cleared\n'; }
is_followup_exit_command() { return 1; }
send_text_and_play() {
    printf 'played:%s:%s:%s:%s\n' "$1" "$2" "$LX06_ROUTE_DIALOG" "$LX06_ROUTE_FINAL_MS"
    [ "$1" = "$CURRENT_SESSION_ID" ] && [ "$3" = normal ] && [ "$1" != failed ]
}
wait_native_live_asr() {
    listen_count=$((listen_count+1))
    printf 'native-listen:%s\n' "$listen_count"
    [ "$listen_count" = 1 ] || return 124
    FOLLOWUP_TEXT=什么时候去最合适
}
lx06_route_followup lx06-first 介绍杭州西湖
test -z "$CURRENT_SESSION_ID" && test "$SUPPRESS_DUP_SECONDS" = 8 || exit 91
lx06_route_followup failed 介绍杭州西湖
'''
        result = subprocess.run(['sh', '-c', script], capture_output=True, text=True, timeout=5, check=True)
        self.assertEqual(result.stdout.splitlines(), [
            'played:lx06-first:介绍杭州西湖:first:1000',
            'native-listen:1',
            '[LX06-FOLLOWUP] turn=2 session=lx06-first dialog=second',
            'played:lx06-first:什么时候去最合适:second:',
            'native-listen:2', 'busy:cleared', 'state:IDLE',
            'played:failed:介绍杭州西湖:second:', 'busy:cleared', 'state:IDLE',
        ])

    def test_route_led_changes_from_solid_to_chase_and_restores_native(self):
        client = (ROOT / 'device/native_first_client.sh').read_text()
        common = (ROOT / 'device/lx06_full/common.sh').read_text()
        worker = '\n'.join(re.search(rf'^{name}\(\) \{{.*?^\}}', client, re.M | re.S).group()
                           for name in ('lx06_route_led_worker', 'lx06_stream_play_worker', 'stream_play_worker'))
        for mode, status, final_pixel in (('complete', 0, '17 0'),
                                          ('interrupted', 42, '17 0'),
                                          ('native', 0, 'factory pixel')):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                for directory in ('runtime', 'run', 'stream', 'route-led'):
                    (root / directory).mkdir(mode=0o700)
                (root / 'stream/0001.pcm').write_text('sample')
                for name in ('stream/0001.rdy', 'stream/done', 'rgb', 'effect'):
                    (root / name).touch()
                (root / 'silent.flag').write_text('0\n')
                (root / 'effect').write_text('2\n')
                (root / 'event.log').write_text('selected-dialog\n')
                source = common.replace('/tmp/lx06-full', temp).replace('/tmp/silent.flag', temp + '/silent.flag')
                source = source.replace('/sys/devices/i2c-0/0-003a/led_rgb', temp + '/rgb')
                source = source.replace('/tmp/mico_aivs_lab/event.log', temp + '/event.log')
                source = source.replace(' 1 0 0"', f' 1 {os.getuid()} {os.getgid()}"')
                (root / 'runtime/common.sh').write_text(source)
                script = worker.replace('/tmp/silent.flag', temp + '/silent.flag') + r'''
LX06_FULL_RUNTIME="$FIX/runtime"
LX06_ROUTE_LED_DIR="$FIX/route-led"
DEVICE_TTS_PCM_RATE=24000
log() { printf '%s\n' "$*"; }
monotonic_ms() { echo 100; }
ubus() {
    case "$5" in
        status) cat "$FIX/effect" ;;
        shut) [ "$6" = '{"L":2}' ] || return 1; : > "$FIX/effect"; : > "$FIX/thinking-cleared" ;;
        *) return 1 ;;
    esac
}
jsonfilter() { cat; }
ls() { command ls "$@" | sed -E 's/^(-[rwx-]{9})[@+]/\1/'; }
llm_aplay() {
    for audio do :; done
    cat "$audio" > "$FIX/played"
    attempt=0
    until grep -Eq '^([1-9]|1[0-6]) 0x006000$' "$FIX/rgb"; do
        attempt=$((attempt+1))
        [ "$attempt" -lt 50 ] || return 90
        sleep 0.05
    done
    case "$MODE" in
        native) echo 3 > "$FIX/effect"; echo 'factory pixel' > "$FIX/rgb" ;;
        interrupted) return 42 ;;
    esac
}
if ( . "$LX06_FULL_RUNTIME/common.sh"; full_playback_led_wait_idle other-dialog "$LX06_ROUTE_LED_DIR/stop" 1 ); then
    exit 87
fi
test ! -e "$FIX/thinking-cleared" || exit 86
lx06_route_led_worker "$LX06_ROUTE_LED_DIR" selected-dialog &
led=$!
attempt=0
until grep -qx '17 0x006000' "$FIX/rgb"; do
    attempt=$((attempt+1))
    [ "$attempt" -lt 50 ] || exit 89
    sleep 0.05
done
test -f "$FIX/thinking-cleared" || exit 88
lx06_stream_play_worker "$FIX/stream" &
player=$!
wait "$player"; code=$?
wait "$led"
exit "$code"
'''
                result = subprocess.run(['sh', '-c', script], capture_output=True, text=True, timeout=7,
                                        env={**os.environ, 'FIX': temp, 'MODE': mode})
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertEqual((root / 'played').read_text(), 'sample')
                phases = [result.stdout.index(marker) for marker in (
                    '[LX06-LED] solid green', '[LX06-LED] green chase', '[LX06-LED] native restored')]
                self.assertEqual(phases, sorted(phases))
                self.assertEqual((root / 'rgb').read_text().strip(), final_pixel)
                self.assertFalse((root / 'run/playback-led.active').exists())

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_request_trace_filters_auth_and_keeps_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ctl = root / 'ctl'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', str(NATIVE / 'native_asr_ctl.c'),
                            '-o', str(ctl)], check=True)
            curl = root / 'curl'
            curl.write_text('''#!/bin/sh
printf '> POST /chat/completions HTTP/1.1\\n> Authorization: Bearer fixture-secret\\n< HTTP/1.1 200 OK\\n' >&2
printf 'data: [DONE]\\n'
''')
            curl.chmod(0o700)
            env = dict(os.environ, PATH=f'{temp}:{os.environ["PATH"]}')
            now = subprocess.check_output([str(ctl), 'clock-ms'], text=True).strip()
            result = subprocess.run([str(ctl), 'route-curl', 'dialog', now, now, 'curl', '-q', '-v'],
                                    env=env, capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stdout, 'data: [DONE]\n')
            self.assertEqual(result.stderr.count('[LX06-ROUTE-POST]'), 1)
            self.assertIn('[LX06-ROUTE-HTTP] dialog=dialog status=200', result.stderr)
            self.assertNotIn('fixture-secret', result.stderr)
