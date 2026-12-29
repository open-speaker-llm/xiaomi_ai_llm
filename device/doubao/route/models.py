"""仅对 V8 按需安装的独立构建副本启用多模型。保留旧版固件适配源清单。"""
from pathlib import Path
import sys
from prepare import change, HERE


def between(path, begin, end, body):
    src = path.read_text()
    a = src.index(begin)
    b = src.index(end, a)
    change(path, src[a:b], body)


def prepare(stage, voice):
    device = stage / "device"
    events = device / "native_asr/lx06_route_events.h"
    ctl = device / "native_asr/base_ctl.c"
    client = device / "native_first_client.sh"
    profile = device / "lib/lx06_full_profile.sh"
    change(events, "struct lx06_owner {", (HERE / "models.h").read_text() + "\nstruct lx06_owner {")
    change(events, "char backend[12], web[5];", "char models[7];")
    between(events, '    if (sscanf(record, "LX06_ROUTE_OWNER_V2', '    return route_live_owner(',
            '''    if (sscanf(record, "LX06_ROUTE_OWNER_V2 %u %llu models %6[1-6] %c",
               &owner->pid, &owner->ticks, owner->models, &extra) != 3 ||
        !owner->ticks || !lx06_models_valid(owner->models)) return 0;
''')
    change(events, '!strcmp(reason,"doubao") ? "LX06_DOUBAO_V1" : "LX06_ROUTE_V1"',
           '!strcmp(reason,"doubao") ? "LX06_DOUBAO_V1" : '
           '!strncmp(reason,"LX06_TEXT",9) ? reason : "LX06_ROUTE_V1"')
    change(events, 'if (doubao_invocation(text)) {',
           """if (doubao_invocation(text)) {
        if (!strchr(owner.models, '5')) goto done;""")
    if voice:
        change(events, "if (muse_invocation(text) && muse_enabled()) {",
               """if (muse_invocation(text)) {
        if (!strchr(owner.models, '6') || !muse_enabled()) goto done;""")
    change(events, '    enum lx06_intent intent = lx06_classify(text, owner.backend, !strcmp(owner.web, "auto"));',
           '    const char *tag;\n    enum lx06_intent intent = lx06_pick(text, owner.models, &tag);')
    change(events, 'intent == NAMED ? "named" : intent == WEB ? "web" : "open"', 'tag')
    change(ctl, 'intent == NAMED && !strcmp(backend, "deepseek") && missing_question',
           'intent == NAMED && missing_question')
    change(client, '[ "${LX06_NAMED_PREFIX+x}" = x ] && [ "$BACKEND" = deepseek ] &&',
           '[ "${LX06_NAMED_PREFIX+x}" = x ] &&')
    change(client, '\nllm_web_init\n', '\nLLM_WEB_SEARCH=off\nllm_web_init\n')
    change(client, 'LX06_ROUTE_V1|LX06_DOUBAO_V1', 'LX06_ROUTE_V1|LX06_TEXT[1-4]|LX06_DOUBAO_V1')
    change(client, 'LX06_ROUTE_OWNER_V2 %s %s %s %s\\n\' "$$" "$ticks" "$BACKEND" "$LLM_WEB_SEARCH"',
           'LX06_ROUTE_OWNER_V2 %s %s models %s\\n\' "$$" "$ticks" "$LX06_MODELS"')
    change(client, '''        elif [ "$FOLLOWUP_ENABLED" = 1 ]; then
            lx06_route_followup "lx06-$LX06_ROUTE_DIALOG" "$text"
        else
            lx06_route_play_turn "lx06-$LX06_ROUTE_DIALOG" "$text"''',
           '''        elif [ "$magic" = LX06_ROUTE_V1 ]; then
            lx06_text_turn "$LX06_DEFAULT" "$text" || log '[LX06-TEXT] aborted'
        else
            lx06_text_turn "${magic#LX06_TEXT}" "$text" || log '[LX06-TEXT] aborted' ''')
    change(profile, 'lx06_full_preflight() {', (HERE / "models.sh").read_text() + '\nlx06_full_preflight() {')
    change(profile, '''    lx06_full_file "$LX06_KEY_FILE" || return 1
    [ "$(wc -c < "$LX06_KEY_FILE")" -le 256 ] || return 1''',
           '    [ "${LX06_ROUTE_EVENTS:-0}" = 1 ] && lx06_selected_models || return 1')
    between(profile, '    LLM_API_KEY=$(cat "$LX06_KEY_FILE")', '    for file in "$LX06_FULL_RUN/auth.headers"', '    LLM_API_KEY=\n')
    between(profile, '    LLM_AUTH_HEADER_FILE="$LX06_FULL_RUN/auth.headers"', '    # Hook invocations', '')


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), sys.argv[2] == "models-voice")
