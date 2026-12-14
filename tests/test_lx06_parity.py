"""LX06 route-only capabilities. No speaker, network or personal credentials."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from .test_native_web import JSONFILTER
else:
    from test_native_web import JSONFILTER

ROOT = Path(__file__).resolve().parents[1]
CLIENT = (ROOT / 'device/native_first_client.sh').read_text()
PROFILE = ROOT / 'device/lib/lx06_full_profile.sh'
NATIVE = ROOT / 'device/native_asr'
spec = importlib.util.spec_from_file_location('lx06_pack', ROOT / 'tools/lx06-route/build_package.py')
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)


def functions(*names):
    return '\n'.join(re.search(rf'^{name}\(\) \{{.*?^\}}', CLIENT, re.M | re.S).group() for name in names)


class LX06Parity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shim = self.root / 'jsonfilter'
        shim.write_text('#!' + sys.executable + '\n' + JSONFILTER)
        shim.chmod(0o700)
        self.env = dict(os.environ, PATH=tmp.name + ':' + os.environ['PATH'])

    def run_shell(self, script):
        return subprocess.run(['sh', '-c', script], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=10)

    def test_backend_config_is_pinned_with_separate_keys(self):
        for provider, (base, model) in pack.BACKENDS.items():
            with self.subTest(provider=provider):
                web = 'auto' if provider == 'deepseek' else 'off'
                config = pack.route_profile(provider, web, True, True).decode()
                (self.root / 'capabilities.json').write_text(json.dumps(dict(backend=provider, web_search=web)))
                code = '. ' + shlex.quote(str(PROFILE)) + '\n' + config + '\nLX06_FULL_RUNTIME=.\n'
                result = self.run_shell(code + '''
lx06_route_backend || exit 1
echo "$LX06_KEY_FILE $NATIVE_ENDPOINT_ENABLED $LLM_WEB_SPECULATIVE $FOLLOWUP_ENABLED $LLM_END_BEEP"
LLM_API_BASE=https://example.invalid
if lx06_route_backend; then exit 99; fi
''')
                self.assertEqual(result.returncode, 0, result.stderr)
                suffix = '' if provider == 'deepseek' else '.' + provider
                self.assertEqual(result.stdout.strip(), f'/data/lx06-full/api_key{suffix} 0 0 1 1')
                self.assertIn(f'LLM_MODEL={model}\n', config)
                self.assertIn(f'LLM_API_BASE={base}\n', config)
                (self.root / 'capabilities.json').write_text('{}')
                self.assertNotEqual(self.run_shell(code + 'lx06_route_backend').returncode, 0)

    def test_invalid_web_combinations_rejected(self):
        for provider in ['kimi', 'glm', 'minimax']:
            with self.assertRaises(ValueError):
                pack.route_profile(provider, 'auto', False, True)
        config = pack.route_profile('deepseek', 'off', False, True)
        self.assertIn(b'LLM_WEB_SEARCH=off\n', config)
        self.assertIn(b'LLM_END_BEEP=0\n', config)

    def test_reset_opens_a_fresh_session_exit_stops_sending(self):
        code = functions('lx06_route_followup', 'lx06_route_play_turn', 'is_followup_exit_command',
                         'is_followup_reset_command', 'new_llm_session_id', 'reset_followup_session')
        code = code.replace('/tmp/native_followup/physical-wake', './wake')
        code += r"""
FOLLOWUP_ENABLED=1
FOLLOWUP_RESET_ENABLED=1
FOLLOWUP_EXIT_ENABLED=1
BACKEND=deepseek
LX06_ROUTE_DIALOG=original
LX06_ROUTE_FINAL_MS=1
NATIVE_ASR_CTL=ctl
ctl() { echo 'phase=0 dialog=current final=1 finished=1'; }
send_text_and_play() { echo "sent:$1:$2"; }
play_native_dialog_prompt() { echo prompt; return "${prompt_rc:-0}"; }
cancel_followup_vad_prearm() { :; }
finish_llm_playback() { echo cleaned; }
clear_busy() { :; }
log() { :; }
set_state() { echo "state=$1"; }
wait_native_live_asr() {
    n=$((n+1))
    case "$n" in
        1) FOLLOWUP_TEXT=换个话题。 ;;
        2) FOLLOWUP_TEXT=介绍西湖 ;;
        3) FOLLOWUP_TEXT=结束对话 ;;
        *) return 124 ;;
    esac
}
n=0
lx06_route_followup previous 介绍西湖
n=0
prompt_rc=1
lx06_route_followup other 介绍黄山
"""
        result = self.run_shell(code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        lines = result.stdout.splitlines()
        self.assertRegex(lines[2], r'^sent:native_first_deepseek_\d+_\d+_\d+:介绍西湖$')
        self.assertEqual(lines[:2], ['sent:previous:介绍西湖', 'prompt'])
        self.assertEqual(lines[3:], ['state=IDLE', 'sent:other:介绍黄山', 'prompt', 'cleaned', 'state=IDLE'])

    def test_completed_parallel_control_rejoins_the_end_cue_and_followup(self):
        code = functions('lx06_route_followup', 'llm_finish_answer_audio',
                         'llm_answer_interrupted', 'llm_end_beep')
        common = (ROOT / 'device/lx06_full/common.sh').read_text()
        for path, local in [('/tmp/native_followup/', './'), ('/tmp/mipns/mute', './mute'),
                            ('/tmp/silent.flag', './silent.flag'), ('/tmp/native_first_end_beep.', './cue.')]:
            code, common = code.replace(path, local), common.replace(path, local)
        (self.root / 'common.sh').write_text(common)
        code += r"""
LX06_FULL_RUNTIME=.
LX06_ROUTE_DIALOG=first
LX06_ROUTE_EVENTS=1
LLM_END_BEEP=1
FOLLOWUP_ENABLED=1
echo 0 > silent.flag
echo '12 3000000' > physical-wake
echo '12 3117804' > parallel-done
log() { :; }
clear_busy() { :; }
set_state() { echo "$1"; }
cancel_followup_vad_prearm() { :; }
finish_llm_playback() { :; }
end_beep_prepare() { echo tone > "$1"; }
monotonic_ms() { echo 3162580; }
jsonfilter() { cat; }
ubus() {
    [ "$5" = status ] || return 1
    case "$MODE" in
        busy) echo 3 ;;
        unknown) return 1 ;;
        wake_during_check) echo '12 3162600' > physical-wake ;;
    esac
    return 0
}
llm_aplay() {
    echo cue >> result
    if [ "$MODE" = wake_during_cue ]; then echo '12 3162900' > physical-wake; fi
}
wait_native_live_asr() {
    echo "listen cue=$LLM_END_BEEP_PLAYED" >> result
    return 124
}
lx06_route_play_turn() {
    local LLM_ANSWER_WAKE_MS=3093162
    echo '12 3117804' > physical-wake
    case "$MODE" in
        missing) rm parallel-done ;;
        stale) echo '12 3117805' > physical-wake ;;
        muted) : > mute ;;
        disabled) LLM_END_BEEP=0 ;;
    esac
    llm_finish_answer_audio now
}
lx06_route_followup s1 test
"""
        for mode, expected in [('complete', ['cue', 'listen cue=1']), ('disabled', ['listen cue=0']),
                               ('missing', []), ('stale', []), ('busy', []), ('unknown', []),
                               ('wake_during_check', []), ('wake_during_cue', ['cue']), ('muted', [])]:
            with self.subTest(mode=mode):
                self.env['MODE'] = mode
                (self.root / 'result').write_text('')
                result = self.run_shell(code)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), 'IDLE')
                self.assertEqual((self.root / 'result').read_text().splitlines(), expected)

    def test_new_physical_wake_keeps_playback_and_owns_microphone(self):
        code = functions('lx06_route_followup', 'finish_llm_playback')
        code = code.replace('/tmp/native_followup/physical-wake', './wake')
        result = self.run_shell(code + r"""
LX06_ROUTE_DIALOG=first
clear_busy() { :; }
set_state() { echo "$1"; }
log() { :; }
restore_llm_master_volume() { :; }
begin_native_queue_drain() { echo drained; }
resume_native_player() { echo resumed; }
wait_native_live_asr() { echo microphone-taken; return 1; }
lx06_route_play_turn() {
    echo playing
    echo '123 1010' > wake
    finish_llm_playback
    echo finished
}
echo '123 1000' > wake
lx06_route_followup first 介绍西湖
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ['playing', 'finished', 'IDLE'])

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_atomic_fallback_and_parallel_native_delivery(self):
        # Use a local process-stat fixture on macOS. Owner, expiry, FIFO, and
        # pending-file checks run unmodified, with a real live PID.
        header = (NATIVE / 'lx06_route_events.h').read_text()
        (self.root / 'route.h').write_text(header.replace('/proc/%u/stat', './stat_%u'))
        (self.root / 'route.c').write_text(r'''
#define CONTROL_DIR "."
#define NATIVE_BUSY_FILE "./busy"
#define LX06_ROUTE_FIFO "./fifo"
#include "control.h"
#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
static void note(const char *fmt, ...) { (void)fmt; }
#include "failure_gate.h"
#include "route.h"
static void create_owner(int ticks) {
    char name[48], value[128];
    snprintf(name, sizeof(name), "./stat_%u", (unsigned)getpid());
    snprintf(value, sizeof(value), "123 (native client) S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 %d 0\n", ticks);
    assert(failure_publish(name, value));
    snprintf(value, sizeof(value), "LX06_ROUTE_OWNER_V2 %u %d deepseek auto\n", (unsigned)getpid(), ticks);
    assert(failure_publish(LX06_ROUTE_OWNER, value));
}
int main(void) {
    umask(077);
    assert(!mkfifo(LX06_ROUTE_FIFO, 0600));
    create_owner(4);
    const char *fail = "这个问题我还不会，我再学习一下";
    lx06_route_offer("clock", "现在几点了", now_ms());
    assert(!lx06_route_reply("clock", fail));
    const char *history[] = {
        "这可把我难住了，看来要更努力学习了", "被难住了诶，看来我还要再学习一下",
        "这个问题把我难住了，我会继续努力的", "这个问题我暂时还回答不上，需要再学习一下"
    };
    for (size_t i = 0; i < ROUTE_COUNT(history); ++i) {
        char id[32];
        snprintf(id, sizeof(id), "history_%u", (unsigned)i);
        lx06_route_offer(id, "人类可能实现AGI吗", now_ms());
        assert(lx06_route_reply(id, history[i]) && !unlink(LX06_ROUTE_PENDING));
    }
    lx06_route_offer("normal", "西湖几月赏荷", now_ms());
    assert(!lx06_route_reply("normal", "七月最合适"));
    assert(!lx06_route_reply("normal", fail));
    lx06_route_offer("finished", "西湖几月赏荷", now_ms());
    assert(!lx06_route_reply("finished", NULL));
    assert(!lx06_route_reply("finished", fail));
    lx06_route_offer("late", "西湖边几月赏荷", now_ms()-9000);
    assert(!lx06_route_reply("late", fail));
    lx06_route_offer("empty", "西湖边几月赏荷", now_ms());
    lx06_route_offer("empty", "", now_ms());
    assert(!lx06_route_reply("empty", fail));
    lx06_route_offer("old", "西湖边几月赏荷", now_ms());
    create_owner(7);
    assert(!lx06_route_reply("old", fail));
    lx06_route_offer("older", "西湖边几月赏荷", now_ms());
    lx06_route_offer("new", "西湖边能划船吗", now_ms());
    assert(!lx06_route_reply("older", fail));
    assert(lx06_route_reply("new", fail));
    assert(lx06_route_reply("new", fail));
    FILE *pending = fopen(LX06_ROUTE_PENDING, "r");
    char buf[512]; assert(pending && fgets(buf,sizeof(buf),pending) && strstr(buf," new "));
    assert(fgets(buf,sizeof(buf),pending) && !strcmp(buf,"西湖边能划船吗\n"));
    fclose(pending);
    const char *wake = CONTROL_DIR "/physical-wake";
    assert(failure_publish(wake, "12 3117804\n"));
    lx06_route_offer("switch", "关灯", now_ms());
    lx06_parallel_end("wrong", 1);
    assert(access(LX06_PARALLEL_DONE, F_OK) != 0);
    assert(!lx06_route_reply("switch", "好的"));
    assert(failure_publish(wake, "12 3200000\n"));
    lx06_route_offer("switch", "关灯", now_ms()); /* duplicate after a newer wake */
    lx06_parallel_end("switch", 1);
    FILE *finished = fopen(LX06_PARALLEL_DONE, "r");
    assert(finished && fgets(buf,sizeof(buf),finished) && !strcmp(buf,"12 3117804\n"));
    fclose(finished);
    assert(!unlink(LX06_PARALLEL_DONE));
    lx06_parallel_end("switch", 1);
    lx06_route_offer("media", "打开电视", now_ms());
    lx06_parallel_end("media", 0);
    lx06_parallel_end("media", 1);
    assert(access(LX06_PARALLEL_DONE, F_OK) != 0);
    lx06_route_offer("parallel", "打开客厅灯", now_ms());
    lx06_route_offer("parallel2", "为什么天空是蓝色", now_ms());
    lx06_route_offer("parallel3", "西湖几月赏荷", now_ms());
    assert(!lx06_route_reply("parallel", "好的"));
    assert(!lx06_route_reply("parallel2", "好的"));
    lx06_parallel_end("parallel", 1);
    lx06_parallel_end("parallel3", 1);
    assert(access(LX06_PARALLEL_DONE, F_OK) != 0);
    assert(!unlink(wake));
    assert(!unlink(LX06_ROUTE_PENDING));
    assert(!lx06_route_reply("parallel3", fail));
    assert(lx06_route_reply("new", "late duplicate"));
    lx06_route_offer("named", "问问DeepSeek，介绍西湖", now_ms());
    assert(lx06_route_reply("named", "小爱答案"));
    assert(!unlink(LX06_ROUTE_PENDING));
    const char *spoken[] = {"一句话呼叫DEEPSEEK1句话介绍一下西湖", "呼叫DEEPSEEK让他用一句话介绍一下"};
    for (unsigned i = 0; i < ROUTE_COUNT(spoken); i++) {
        char id[32], buf[256];
        snprintf(id, sizeof(id), "spoken_%u", i);
        lx06_route_offer(id, spoken[i], now_ms());
        assert(lx06_route_reply(id, "原厂答案"));
        FILE *pending = fopen(LX06_ROUTE_PENDING, "r");
        assert(pending && fgets(buf, sizeof(buf), pending) && fgets(buf, sizeof(buf), pending));
        buf[strcspn(buf, "\n")] = 0;
        assert(!strcmp(spoken[i], buf));
        fclose(pending);
        assert(!unlink(LX06_ROUTE_PENDING));
    }
    lx06_route_offer("news", "最近三天有什么AI新闻", now_ms());
    assert(lx06_route_reply("news", NULL));
    assert(!unlink(LX06_ROUTE_PENDING));
    assert(!unlink(LX06_ROUTE_FIFO));
    lx06_route_offer("nodelivery", "西湖几月赏荷", now_ms());
    assert(!lx06_route_reply("nodelivery", fail));
    assert(access(LX06_ROUTE_PENDING, F_OK) != 0);
}
''')
        subprocess.run(['cc', '-I', str(NATIVE), '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                        'route.c', '-lpthread', '-o', 'verify'], cwd=self.root, check=True)
        subprocess.run(['./verify'], cwd=self.root, check=True, timeout=5)
