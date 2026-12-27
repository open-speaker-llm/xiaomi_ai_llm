#ifndef LX06_DOUBAO_INVOCATION_H
#define LX06_DOUBAO_INVOCATION_H
#include "lx06_intent.h"

/* Classify a complete ASR final only. A mention, a longer object or a
 * command with an appended question must not open a microphone. */
static int doubao_invocation(const char *input) {
    const char *p = lx06_skip_separator(input);
    if (route_prefix(p, "小爱同学"))
        p = lx06_skip_separator(p + strlen("小爱同学"));
    if (route_prefix(p, "打开")) p += strlen("打开");
    else if (route_prefix(p, "呼叫")) p += strlen("呼叫");
    else return 0;
    while (*p == ' ') ++p;
    if (!route_prefix(p, "豆包")) return 0;
    p += strlen("豆包");
    while (*p) {
        const char *next = lx06_skip_separator(p);
        if (next == p && *p != '.') return 0;
        p = next == p ? p + 1 : next;
    }
    return 1;
}
#endif
