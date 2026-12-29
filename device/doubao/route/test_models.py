"""Exercise the final model-aware C publisher, normalizer and shell dispatcher offline."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROVIDERS = ("deepseek", "minimax", "glm", "kimi")


def exercise(stage, voice, base):
    native = stage / "device/native_asr"
    fixture = (HERE / "test_event.c").read_text()
    fixture = fixture.replace("456 deepseek auto\\n\", owner", "456 models %s\\n\", owner, getenv(\"MODELS\")")
    fixture = fixture.split('    assert(lx06_route_reply("test", "placeholder"));')[0] + "    close(fd);\n}\n"
    (base / "event.c").write_text(fixture)
    flags = ["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", native]
    subprocess.run([*flags, '-DMUSE_DIALOGUE_FLAG="./dialogue.enabled"', "event.c",
                    "-lpthread", "-o", "publish"], cwd=base, check=True)
    subprocess.run([*flags, "-DNATIVE_LX06_ROUTE_EVENTS=1", '-DCONTROL_DIR="."',
                    native / "native_asr_ctl.c", "-o", "ctl"], cwd=base, check=True)
    os.mkfifo(base / "events.fifo", 0o600)
    (base / "dialogue.enabled").write_text("LX06_MUSE_DIALOGUE_V1\n")
    (base / "dialogue.enabled").chmod(0o600)

    def event(models, text, want):
        for name in ("route.owner", "process.stat", "route.pending"):
            (base / name).unlink(missing_ok=True)
        subprocess.run(["./publish", text], cwd=base, env={**os.environ, "MODELS": models}, check=True)
        path = base / "route.pending"
        actual = path.read_text().split()[0] if path.exists() else None
        assert actual == want, (models, text, actual, want)

    # All non-empty subsets. A disabled model must never receive a named call.
    for mask in range(1, 64):
        models = "".join(str(i + 1) for i in range(6) if mask & (1 << i))
        default = next((k for k in models if k in "1234"), None)
        event(models, "介绍一下月球", f"LX06_TEXT{default}" if default else None)
        event(models, "呼叫豆包", "LX06_DOUBAO_V1" if "5" in models else None)
        event(models, "打开 Muse", "LX06_MUSE_V1" if voice and "6" in models else None)
        for i, name in enumerate(PROVIDERS, 1):
            event(models, "呼叫 " + name + "，介绍一下月球", f"LX06_TEXT{i}" if str(i) in models else None)
    for i, name in enumerate(PROVIDERS, 1):
        event("642135", "呼叫 " + name, f"LX06_TEXT{i}")
        event("6", "呼叫 " + name, None)
        event("52" if i != 2 else "15", "呼叫 " + name + "，介绍一下月球", None)
        assert subprocess.check_output(["./ctl", "route-intent", name, "off"], cwd=base,
                                       input="呼叫 " + name, text=True).strip() == "listen"
    for selection in ("6", "5", "65", "55", "1234567", "0"):
        event(selection, "介绍一下月球", None)
    event("6312", "介绍一下月球", "LX06_TEXT3")
    event("615", "呼叫豆包", "LX06_DOUBAO_V1")
    event("6", "打开豆包", None)
    event("6", "打开 Muse", "LX06_MUSE_V1" if voice else None)
    event("15", "打开 Muse", None)
    event("123456", "现在几点", None)

    # No actual key, network, GPIO, microphone or playback. The real shell
    # scopes each header to the matching provider and reloads it per turn.
    lib = (stage / "device/lib/lx06_full_profile.sh").read_text().replace("/data/lx06-full", ".")
    client = (stage / "device/native_first_client.sh").read_text()
    handler = client[client.index("lx06_route_handle() {"):client.index("lx06_route_loop() {")]
    handler = handler.replace("/tmp/native_followup/", "./")
    cmd = r'''
set -eu
. ./profile
lx06_full_file() { test -f "$1" && test ! -L "$1"; }
log() { :; }
llm_web_init() { test "$BACKEND" = deepseek; }
LX06_FULL_RUN=.
printf 6 >models
lx06_selected_models
test -z "$LX06_DEFAULT"
if lx06_text_turn 1 question; then exit 9; fi
LX06_FULL_RUN=.
FOLLOWUP_ENABLED=1
NATIVE_ASR_CTL=stamp
stamp() { echo 100000; }
lx06_route_followup() {
    test "$BACKEND" = "$provider" && test "$LLM_API_BASE" = "$url" &&
    test "$(cat "$LLM_AUTH_HEADER_FILE")" = "Authorization: Bearer $value" &&
    echo hit >>hits
}
printf 4312 >models
for n in 1 2 3 4; do printf 'test-provider-key-%s' "$n" >"$(lx06_text_file "$n")"; done
lx06_selected_models
test "$LX06_DEFAULT" = 4
for n in 1 2 3 4 1; do
    case "$n" in
        1) provider=deepseek url=https://api.deepseek.com;;
        2) provider=minimax url=https://api.minimaxi.com/v1;;
        3) provider=glm url=https://open.bigmodel.cn/api/paas/v4;;
        4) provider=kimi url=https://api.moonshot.cn/v1;;
    esac
    value=$(cat "$(lx06_text_file "$n")")
    printf 'LX06_TEXT%s %s test 99999\nquestion\n' "$n" "$$" >route.pending
    lx06_route_handle test
    test ! -e auth.headers && test ! -e route.pending
    printf 'test-replacement-key' >api_key
done
test "$(wc -l <hits)" -eq 5
'''
    (base / "profile").write_text(lib)
    subprocess.run(["sh", "-c", handler + cmd], cwd=base, timeout=12, check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        exercise(Path(sys.argv[1]), sys.argv[2] == "models-voice", Path(d))
    print("LX06_SELECTABLE_MODELS_OK")
