#ifndef LX06_MUSE_INVOCATION_H
#define LX06_MUSE_INVOCATION_H
#include "invocation.h"

/* Only an entire, affirmative final ASR command may open a call. */
static int muse_invocation(const char *input) {
    const char *p = lx06_skip_separator(input);
    if (route_prefix(p, "小爱同学"))
        p = lx06_skip_separator(p + strlen("小爱同学"));
    if (route_prefix(p, "打开")) p += strlen("打开");
    else if (route_prefix(p, "呼叫")) p += strlen("呼叫");
    else return 0;
    while (*p == ' ') p++;
    if (route_prefix(p, "缪斯")) p += strlen("缪斯");
    else {
        const char *word = "muse";
        while (*word) {
            if (*p != *word && *p != *word - ('a' - 'A')) return 0;
            word++; p++;
        }
    }
    /* Do not turn "打开 Muse？" or a longer query into a voice request. */
    while (*p) {
        if (strchr(" .!,", *p)) p++;
        else if (route_prefix(p, "。") || route_prefix(p, "！") || route_prefix(p, "，")) p += 3;
        else return 0;
    }
    return 1;
}
#endif
