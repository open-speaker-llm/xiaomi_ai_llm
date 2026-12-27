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
    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_route_structure_and_named_input_preserve_meaning(self):
        with tempfile.TemporaryDirectory() as temp:
            ctl = Path(temp) / 'ctl'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-DNATIVE_LX06_ROUTE_EVENTS=1',
                            str(NATIVE / 'native_asr_ctl.c'), '-o', str(ctl)], check=True)

            def route(text, mode='route-intent', backend='deepseek'):
                args = [str(ctl), mode, backend] + (['auto'] if mode == 'route-intent' else [])
                result = subprocess.run(args, input=text, capture_output=True, check=True, text=True, timeout=3)
                self.assertEqual(result.stderr, '')
                return result.stdout.rstrip('\n')

            for intro in ('', '请', '小爱同学，', '能不能给我', '麻烦你，'):
                for limit in ('', '一句话', '1句话', '用一句话', '用三句话，', '用30秒'):
                    for action, expected in [('简单介绍西湖', 'open'), ('解释灯泡为什么发热', 'open'),
                                             ('对比北京故宫和沈阳故宫', 'open'), ('关客厅灯', 'stock'),
                                             ('帮我设个闹钟', 'stock'), ('播放今天的新闻', 'stock')]:
                        text = intro + limit + action
                        self.assertEqual(route(text), expected, text)
            for text in ('呼叫DeepSeek把灯关了', '先把空调打开再介绍西湖', '开客厅灯然后告诉我为什么',
                         '我的日程有哪些', '查一下我家有哪些设备', '问问DeepSeek，我的联系人有哪些',
                         '问问DeepSeek，打开台灯', '呼叫DeepSeekPro，关灯'):
                self.assertEqual(route(text), 'stock', text)
            for text in ('请问DeepSeek是什么', '介绍一下DeepSeek', 'DeepSeek 和 Kimi 有什么不同',
                         '帮我写一段提醒大家关灯的话', '用一句话形容断桥残雪'):
                self.assertEqual(route(text), 'open', text)
                self.assertEqual(route(text, 'route-text'), text)
            for text in ('查一下最新消息', '最近有什么新闻', '总结网页https://example.com'):
                self.assertEqual(route(text), 'web', text)
            self.assertEqual(route('西湖边几月赏荷'), 'watch')
            for original, expected in [
                ('呼叫DEEPSEEK让他一句话介绍一下杭州西湖', '一句话介绍一下杭州西湖'),
                ('呼叫DEEPSEEK让他介绍一下北京故宫和沈阳故宫', '介绍一下北京故宫和沈阳故宫'),
                ('小爱同学，用1句话，呼叫DeepSeek用一句话介绍杭州', '用一句话介绍杭州'),
                ('用两句话问问DeepSeek，请他比较两座故宫', '用两句话比较两座故宫'),
                ('呼叫DeepSeek，让它解释DeepSeek的原理', '解释DeepSeek的原理'),
                ('问问DeepSeek，查一下最新新闻', '查一下最新新闻'),
                ('问问DeepSeek，介绍西湖', '介绍西湖'),
            ]:
                self.assertEqual(route(original), 'named', original)
                self.assertEqual(route(original, 'route-text'), expected)
                self.assertEqual(route(original, 'route-text', 'glm'), original)
            for original in ('呼叫DEEPSEEK', '小爱同学，呼叫 DeepSeek。', '问问DeepSeek',
                             'DeepSeek', '呼叫DeepSeek，让他……', '呼叫DeepSeek让它请',
                             '呼叫DeepSeek让他用一句话', '用两句话问问DeepSeek'):
                self.assertEqual(route(original), 'listen', original)
                self.assertEqual(route(original, 'route-text'), '')
                self.assertEqual(route(original, 'route-text', 'glm'), original)
            for first, rest, expected in [
                ('呼叫DEEPSEEK', '让他一句话介绍一下杭州西湖', '一句话介绍一下杭州西湖'),
                ('呼叫DeepSeek让他', '介绍一下故宫', '介绍一下故宫'),
                ('呼叫DeepSeek让它……', '呼叫DeepSeek，介绍杭州', '介绍杭州'),
                ('用两句话问问DeepSeek', '介绍杭州', '用两句话介绍杭州'),
                ('呼叫DeepSeek，让他用一句话', '介绍西湖', '用一句话介绍西湖'),
                ('呼叫DeepSeek，让他用一句话', '用三句话介绍西湖', '用三句话介绍西湖'),
                ('呼叫DeepSeek', 'DeepSeek是什么', 'DeepSeek是什么'),
                ('呼叫DeepSeek', '呼叫DeepSeek', ''),
                ('呼叫DeepSeek', '让他', ''),
                ('呼叫DeepSeek', '打开客厅灯', ''),
                ('呼叫DeepSeek', '请问Kimi，介绍西湖', ''),
            ]:
                self.assertEqual(route(first + '\n' + rest, 'route-join'), expected, (first, rest))
            self.assertEqual(route('请问Kimi，哪里能赏荷', 'route-text', 'kimi'), '哪里能赏荷')
            self.assertEqual(route('小爱同学，问问GLM，比较这两座故宫', 'route-text', 'glm'), '比较这两座故宫')
            self.assertEqual(route('呼叫MiniMax让他讲个故事', 'route-text', 'minimax'), '讲个故事')
            for bad in (b'', b'bad\x00data', b'A'*4096):
                ret = subprocess.run([str(ctl), 'route-text', 'deepseek'], input=bad, capture_output=True)
                self.assertNotEqual(ret.returncode, 0)
                self.assertFalse(ret.stdout)

            # Replay two turns through the actual client entry point with no network or audio.
            script = (ROOT / 'device/native_first_client.sh').read_text()
            play = re.search(r'^lx06_route_play_turn\(\) \{.*?^\}', script, re.M | re.S).group()
            run = play + r'''
LX06_ROUTE_EVENTS=1
BACKEND=deepseek
FOLLOWUP_ENABLED=1
send_text_and_play() { echo "$1:$2"; }
handle_llm_dialog() { echo "single:$2"; }
LX06_ROUTE_FINAL_MS=1000
lx06_route_play_turn sid 呼叫DEEPSEEK让他一句话介绍一下杭州西湖
LX06_ROUTE_FINAL_MS=
lx06_route_play_turn sid 那什么时候去合适
lx06_route_play_turn sid 问问DeepSeek，那里怎么走
FOLLOWUP_ENABLED=0
lx06_route_play_turn new 呼叫DeepSeek让它解释DeepSeek的原理
'''
            result = subprocess.run(['sh', '-c', run], text=True, capture_output=True, check=True,
                                    env={**os.environ, 'NATIVE_ASR_CTL': str(ctl)}, timeout=5)
            self.assertEqual(result.stdout.splitlines(), ['sid:一句话介绍一下杭州西湖', 'sid:那什么时候去合适',
                                                         'sid:那里怎么走', 'single:解释DeepSeek的原理'])

    def test_private_stream_uses_stdin_and_only_traces_the_first_turn(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            header = root / 'auth.headers'
            header.write_text('Authorization: Bearer synthetic-test-token\n')
            header.chmod(0o600)
            # A fetched page can push a single argv item past Linux's limit.
            body = b'{"content":"' + b'page content ' * 12000 + b'"}'
            (root / 'request').write_bytes(body)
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
llm_build_request() { cat "$FIX/request"; }
read_request() {
    case " $* " in *"page content"*|*"synthetic-test-token"*) return 2;; esac
    case " $* " in *" --data-binary @- "*) ;; *) return 3;; esac
    case " $* " in *" -H @$LLM_AUTH_HEADER_FILE "*) ;; *) return 4;; esac
    cmp - "$FIX/request"
}
trace_curl() { read_request "$@" && printf 'traced:%s:%s:%s\n' "$2" "$3" "$4"; }
curl() { read_request "$@" && printf 'plain\n'; }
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
    for (size_t i = 0; i < ROUTE_COUNT(native); i++) assert(lx06_classify(native[i], "deepseek", 1) == STOCK);
    for (size_t i = 0; i < ROUTE_COUNT(open); i++) assert(lx06_classify(open[i], "deepseek", 1) == OPEN);
    assert(lx06_classify("呼叫 DeepSeek", "deepseek", 1) == NAMED);
    assert(lx06_classify("一句话呼叫DEEPSEEK1句话介绍一下西湖", "deepseek", 1) == NAMED);
    assert(lx06_classify("呼叫DEEPSEEK让他用一句话介绍一下", "deepseek", 1) == NAMED);
    assert(lx06_classify("小爱同学，用1句话，呼叫DeepSeek用一句话介绍杭州", "deepseek", 1) == NAMED);
    assert(lx06_classify("呼叫DEEPSEEK1句话介绍一下西湖", "deepseek", 1) == NAMED);
    assert(lx06_classify("呼叫DeepSeek西湖有哪些景点", "deepseek", 1) == NAMED);
    assert(lx06_classify("呼叫DeepSeek让它帮我打开台灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("一句话呼叫DEEPSEEK关灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("呼叫DeepSeek让他播放音乐", "deepseek", 1) == STOCK);
    assert(lx06_classify("呼叫DeepSeek2号音箱", "deepseek", 1) == STOCK);
    assert(lx06_classify("呼叫DeepSeekPro介绍西湖", "deepseek", 1) == STOCK);
    assert(lx06_classify("一句话呼叫DEEPSEEK1句话介绍一下西湖", "glm", 0) == STOCK);
    assert(lx06_classify("用一句话解释DeepSeek的原理", "deepseek", 1) == OPEN);
    assert(lx06_classify("小爱同学，问问DeepSeek，介绍西湖", "deepseek", 1) == NAMED);
    assert(lx06_classify("DeepSeek查一下最新消息", "deepseek", 1) == NAMED);
    assert(lx06_classify("调高 DeepSeek 的音量", "deepseek", 1) == STOCK);
    assert(lx06_classify("问问DeepSeek，开灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("DeepSeek音箱关灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("问问DeepSeek，介绍西湖", "glm", 0) == STOCK);
    assert(lx06_classify("呼叫Kimi，给我讲故事", "kimi", 0) == NAMED);
    assert(lx06_classify("最近三天有什么AI新闻", "deepseek", 1) == WEB);
    assert(lx06_classify("小爱同学，帮我搜一下最近三天的 AI 新闻，只说一条，带上日期和来源。", "deepseek", 1) == WEB);
    assert(lx06_classify("小爱同学，介绍一下杭州西湖，讲三十秒。", "deepseek", 1) == OPEN);
    assert(lx06_classify("小爱同学，打开台灯。", "deepseek", 1) == STOCK);
    assert(lx06_classify("小爱同学，问问 DeepSeek，用一句话介绍西湖。", "deepseek", 1) == NAMED);
    assert(lx06_classify("最近三天有什么AI新闻", "deepseek", 0) == STOCK);
    assert(lx06_classify("播放今天的新闻", "deepseek", 1) == STOCK);
    assert(lx06_classify("听新闻", "deepseek", 1) == STOCK);
    assert(lx06_classify("请问 DeepSeek 解释一下月食", "deepseek", 1) == NAMED);
    assert(lx06_classify("帮我查一下天气", "deepseek", 1) == STOCK);
    assert(lx06_classify("帮我查一下最新的电影票房", "deepseek", 1) == WEB);
    assert(lx06_classify("读一下网页https://example.com", "deepseek", 1) == WEB);
    assert(lx06_classify("西湖边几月赏荷", "deepseek", 1) == WATCH_FAILURE);
    assert(lx06_classify("一句话介绍一下北京故宫", "deepseek", 1) == OPEN);
    assert(lx06_classify("1句话介绍一下北京故宫", "deepseek", 1) == OPEN);
    assert(lx06_classify("小爱同学，麻烦你用三句话简单说说西湖", "deepseek", 1) == OPEN);
    assert(lx06_classify("能不能给我讲讲两座故宫的历史", "deepseek", 1) == OPEN);
    assert(lx06_classify("北京故宫和沈阳故宫有什么不同", "deepseek", 1) == OPEN);
    assert(lx06_classify("杭州西湖有哪些景点", "deepseek", 1) == OPEN);
    assert(lx06_classify("请用一句话告诉我现在几点", "deepseek", 1) == STOCK);
    assert(lx06_classify("请用一句话告诉我今天的天气", "deepseek", 1) == STOCK);
    assert(lx06_classify("用一句话帮我关掉客厅灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("介绍西湖，然后帮我打开客厅灯", "deepseek", 1) == STOCK);
    assert(lx06_classify("一句话的力量", "deepseek", 1) == WATCH_FAILURE);
    assert(lx06_classify("我今天去了西湖", "deepseek", 1) == WATCH_FAILURE);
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
is_followup_reset_command() { return 1; }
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
                # Keep the complete write sequence so we can reconstruct each frame.
                source = source.replace('> /sys/devices/i2c-0/0-003a/led_rgb', '>> ' + temp + '/rgb')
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
    until grep -qx '2 0x00ff00' "$FIX/rgb"; do
        attempt=$((attempt+1))
        [ "$attempt" -lt 50 ] || return 90
        sleep 0.05
    done
    case "$MODE" in
        native) echo 3 > "$FIX/effect"; echo 'factory pixel' >> "$FIX/rgb" ;;
        interrupted) return 42 ;;
        complete)
            # Include the transition from LED 17 back to LED 0.
            until [ "$(grep -cx '0 0x00ff00' "$FIX/rgb")" -ge 2 ]; do
                attempt=$((attempt+1))
                [ "$attempt" -lt 85 ] || return 91
                sleep 0.05
            done ;;
    esac
}
if ( . "$LX06_FULL_RUNTIME/common.sh"; full_playback_led_wait_idle other-dialog "$LX06_ROUTE_LED_DIR/stop" 1 ); then
    exit 87
fi
test ! -e "$FIX/thinking-cleared" || exit 86
lx06_route_led_worker "$LX06_ROUTE_LED_DIR" selected-dialog &
led=$!
trap ': > "$LX06_ROUTE_LED_DIR/stop"; wait "$led" 2>/dev/null || :' EXIT
attempt=0
until grep -qx '17 0x00c800' "$FIX/rgb"; do
    attempt=$((attempt+1))
    [ "$attempt" -lt 50 ] || exit 89
    sleep 0.05
done
test -f "$FIX/thinking-cleared" || exit 88
lx06_stream_play_worker "$FIX/stream" &
player=$!
wait "$player"; code=$?
wait "$led"
trap - EXIT
exit "$code"
'''
                result = subprocess.run(['sh', '-c', script], capture_output=True, text=True, timeout=7,
                                        env={**os.environ, 'FIX': temp, 'MODE': mode})
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertEqual((root / 'played').read_text(), 'sample')
                phases = [result.stdout.index(marker) for marker in (
                    '[LX06-LED] solid green', '[LX06-LED] green chase', '[LX06-LED] native restored')]
                self.assertEqual(phases, sorted(phases))
                writes = (root / 'rgb').read_text().splitlines()
                self.assertEqual(writes[:18], [f'{i} 0x00c800' for i in range(18)])
                self.assertEqual(writes[-1], final_pixel)
                ring = [0] * 18
                heads = []
                for line in writes[18:]:
                    if line == 'factory pixel':
                        break
                    index, rgb = line.split()
                    pixel = int(index)
                    ring[pixel] = int(rgb, 0)
                    if ring[pixel] == 0x00ff00:
                        self.assertEqual(pixel, len(heads) % 18)
                        heads.append(pixel)
                        expected = [0] * 18
                        for offset, green in enumerate((255, 128, 64)):
                            expected[(pixel - offset) % 18] = green << 8
                        self.assertEqual(ring, expected)
                self.assertGreaterEqual(len(heads), 19 if mode == 'complete' else 3)
                if mode != 'native':
                    self.assertEqual(ring, [0] * 18)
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
