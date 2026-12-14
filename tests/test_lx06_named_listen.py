"""A named call without a question gets one chance to finish. No mic or network."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def named_fixture():
    client = (ROOT / 'device/native_first_client.sh').read_text()
    functions = ('lx06_route_followup', 'lx06_route_play_turn', 'wait_native_live_asr',
                 'llm_end_beep', 'llm_answer_interrupted', 'native_dialog_compact',
                 'is_followup_exit_command', 'is_followup_reset_command')
    code = '\n'.join(re.search(rf'^{name}\(\) \{{.*?^\}}', client, re.M | re.S).group()
                     for name in functions)
    code = code.replace('/tmp/native_followup/physical-wake', './wake')
    code = code.replace('/tmp/native_followup_text', './recognized')
    code = code.replace('/tmp/native_first_end_beep', './end-beep')
    code = code.replace('/tmp/mipns/mute', './mute')
    return code + r'''
LX06_FULL_RUNTIME=.
LX06_FULL_RUN=
LX06_ROUTE_DIALOG=original
LX06_ROUTE_FINAL_MS=1000
LX06_ROUTE_EVENTS=1
BACKEND=deepseek
SUPPRESS_DUP_SECONDS=8
FOLLOWUP_ENABLED=1
FOLLOWUP_EXIT_ENABLED=1
FOLLOWUP_RESET_ENABLED=1
NATIVE_ASR_LISTEN_TIMEOUT=20
LLM_END_BEEP=1
LED_FEEDBACK_TOKEN_FILE=./led-token
NATIVE_ASR_CTL=mock_ctl
echo 'full_followup_led() { :; }' > common.sh
echo '19 800' > wake
echo 0 > index
log() { echo "$*" >> log; }
monotonic_ms() { echo 1100; }
set_busy() { : > busy; }
clear_busy() { rm -f busy; }
set_state() { echo "$1" >> states; }
finish_llm_playback() { clear_busy; }
end_beep_prepare() { echo single > "$1"; }
llm_aplay() {
    for file in "$@"; do :; done
    cat "$file" >> trace
    if [ "$MODE" = interrupted ]; then echo '19 1250' > wake; fi
}
reset_followup_session() { CURRENT_SESSION_ID=new; echo reset >> trace; }
send_text_and_play() { echo "send:$1:$2" >> trace; }
handle_llm_dialog() { echo "disabled:$2" >> trace; }
mock_ctl() {
    case "$1" in
        route-text) if [ "$MODE" = empty ]; then cat >/dev/null; return 0; fi
                    "$CTL" "$@" ;;
        route-intent|route-join) "$CTL" "$@" ;;
        status) echo "phase=0 dialog=next$(cat index) final=1 finished=1" ;;
        listen)
            test -e busy || return 1
            idx=$(($(cat index)+1)); echo "$idx" > index
            echo "listen:$3" >> trace
            case "$MODE:$idx" in
                full:1) echo 让他一句话介绍一下杭州西湖 ;;
                full:2) echo 几月份去合适 ;;
                partial:1) echo 介绍一下杭州西湖 ;;
                repeated:1) echo 呼叫DeepSeek ;;
                handoff:1) return 125 ;;
                exit:1) echo 结束对话 ;;
                reset:1) echo 换个话题 ;;
                reset:2) echo 介绍长城 ;;
                control:1) echo 开灯 ;;
                *) return 124 ;;
            esac ;;
        *) return 2 ;;
    esac
}
call=呼叫DEEPSEEK
case "$MODE" in
    partial|reset) call=呼叫DeepSeek让他用一句话 ;;
    complete) call=呼叫DeepSeek让他一句话介绍一下杭州西湖 ;;
    topic) call=请问DeepSeek是什么 ;;
    muted) : > mute ;;
    disabled) FOLLOWUP_ENABLED=0 ;;
    empty) call=介绍西湖 ;;
    silent) LLM_END_BEEP=0 ;;
esac
: > trace
if [ "$FOLLOWUP_ENABLED" = 1 ]; then
    lx06_route_followup demo "$call"
    test "$(tail -1 states)" = IDLE && test -z "$CURRENT_SESSION_ID" || exit 71
else
    lx06_route_play_turn demo "$call" || exit 72
fi
test ! -e busy && test ! -e recognized && test -z "$LX06_NAMED_PREFIX" || exit 73
cat trace
'''


CASES = {
    'full': ['single', 'listen:8', 'send:demo:一句话介绍一下杭州西湖',
             'listen:20', 'send:demo:几月份去合适', 'listen:20'],
    'partial': ['single', 'listen:8', 'send:demo:用一句话介绍一下杭州西湖', 'listen:20'],
    'complete': ['send:demo:一句话介绍一下杭州西湖', 'listen:20'],
    'topic': ['send:demo:请问DeepSeek是什么', 'listen:20'],
    'reset': ['single', 'listen:8', 'reset', 'listen:20', 'send:new:介绍长城', 'listen:20'],
    'interrupted': ['single'],
    'muted': [],
    'empty': [],
    'disabled': ['disabled:呼叫DEEPSEEK'],
    'silent': ['listen:8'],
    **{case: ['single', 'listen:8'] for case in ('timeout', 'repeated', 'handoff', 'exit', 'control')},
}


@unittest.skipUnless(shutil.which('cc'), 'C compiler required')
class LX06NamedListenTest(unittest.TestCase):
    def test_named_turn_then_one_capture_or_clean_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctl = root / 'ctl'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-DNATIVE_LX06_ROUTE_EVENTS=1',
                            str(ROOT / 'device/native_asr/native_asr_ctl.c'), '-o', str(ctl)], check=True)
            script = named_fixture()
            for mode, expected in CASES.items():
                with self.subTest(mode=mode):
                    (root / mode).mkdir()
                    result = subprocess.run(['sh', '-c', script], cwd=root / mode, capture_output=True,
                                            env={**os.environ, 'CTL': str(ctl), 'MODE': mode},
                                            text=True, timeout=6)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, '')
                    self.assertEqual(result.stdout.splitlines(), expected)
