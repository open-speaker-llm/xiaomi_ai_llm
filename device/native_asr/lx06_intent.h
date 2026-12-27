#ifndef NATIVE_LX06_INTENT_H
#define NATIVE_LX06_INTENT_H
#include <string.h>
#include <strings.h>

#define ROUTE_COUNT(array) (sizeof(array) / sizeof((array)[0]))

static int route_prefix(const char *text, const char *prefix) {
    return !strncmp(text, prefix, strlen(prefix));
}

static int route_any(const char *text, const char *const *words, size_t count, int prefix) {
    for (size_t i = 0; i < count; i++) {
        if (prefix ? route_prefix(text, words[i]) : strstr(text, words[i]) != NULL) return 1;
    }
    return 0;
}

enum lx06_intent { STOCK, OPEN, NAMED, WEB, WATCH_FAILURE };

static const char *lx06_skip_separator(const char *text) {
    for (;;) {
        if (*text && strchr(" ,:!?", *text)) text++;
        else if (route_prefix(text, "，") || route_prefix(text, "：") ||
                 route_prefix(text, "！") || route_prefix(text, "？") || route_prefix(text, "。")) text += 3;
        else return text;
    }
}

static int lx06_device_word(const char *text) {
    static const char *const devices[] = {"灯", "空调", "风扇", "加湿器", "电视", "插座", "窗帘", "扫地机"};
    return route_any(text, devices, ROUTE_COUNT(devices), 0);
}

static int lx06_stock_command(const char *text) {
    static const char *const native[] = {
        "现在几点", "现在是什么时间", "几点了", "今天星期几", "今天几号", "今天是几号",
        "打开", "开启", "开一下", "关灯", "开灯", "关掉", "关闭", "关上", "关一下",
        "调高", "调低", "调到", "不要关", "播放", "暂停", "停止", "设置闹钟", "提醒我",
        "调大", "调小", "调节", "下一首", "上一首", "继续播放", "放一首", "放个", "放新闻", "听新闻", "我想听", "我要听",
        "帮我打开", "帮我关闭", "帮我关", "帮我开", "帮我调", "帮我把", "帮我播放", "帮我放",
        "设个闹钟", "定个闹钟", "取消闹钟", "设置提醒", "定时", "倒计时", "音量", "把音量",
        "今天的天气", "今天天气", "明天天气", "天气预报", "现在的时间",
    };
    static const char *const actions[] = {"打开", "开启", "关掉", "关闭", "关上", "调到", "调高", "调低", "开大", "关小"};
    static const char *const status[] = {"关不掉", "打不开", "开了吗", "关了吗", "有没有开", "什么模式"};
    static const char *const combined[] = {"顺便关", "顺便开", "然后关", "然后开", "再把"};
    static const char *const direct[] = {"开", "关", "调", "别开", "别关", "不要开", "不要关"};
    static const char *const disposal[] = {"把", "先把", "将"};
    if (route_any(text, native, ROUTE_COUNT(native), 1)) return 1;
    return lx06_device_word(text) &&
        (route_any(text, status, ROUTE_COUNT(status), 0) ||
         route_any(text, combined, ROUTE_COUNT(combined), 0) ||
         route_any(text, direct, ROUTE_COUNT(direct), 1) ||
         (route_any(text, disposal, ROUTE_COUNT(disposal), 1) &&
          (strstr(text, "开") || strstr(text, "关") || strstr(text, "调"))) ||
         (route_any(text, actions, ROUTE_COUNT(actions), 0) &&
          (strstr(text, "帮我") || strstr(text, "给我"))));
}

static const char *lx06_skip_one(const char *text, const char *const *words, size_t count) {
    for (size_t i = 0; i < count; i++)
        if (route_prefix(text, words[i])) return lx06_skip_separator(text + strlen(words[i]));
    return text;
}

/* Accept a number only with a complete length unit. A length on its own
 * does not establish intent ("一句话的力量", "30秒后关灯"). */
static const char *lx06_after_length(const char *text) {
    const char *p = route_prefix(text, "用") ? text + strlen("用") : text;
    const char *start = p;
    static const char *const units[] = {"句话", "个字", "秒钟", "秒", "分钟"};
    for (unsigned i = 0; i < 6; i++) {
        if (*p >= '0' && *p <= '9') p++;
        else if ((unsigned char)*p >= 0xe0 && (unsigned char)*p < 0xf0 && p[1] && p[2]) {
            char digit[4] = {p[0], p[1], p[2], 0};
            if (!strstr("零一二两三四五六七八九十百千", digit)) break;
            p += 3;
        } else break;
    }
    if (p == start) return text;
    while (*p == ' ') p++;
    const char *end = lx06_skip_one(p, units, ROUTE_COUNT(units));
    return end == p ? text : end;
}

static const char *lx06_polite(const char *text) {
    static const char *const prefixes[] = {
        "能不能", "可以帮我", "可不可以", "麻烦你", "麻烦", "请问", "请你", "请", "帮我", "给我"
    };
    for (unsigned i = 0; i < 3; i++) {
        const char *next = lx06_skip_one(text, prefixes, ROUTE_COUNT(prefixes));
        if (next == text) break;
        text = next;
    }
    return text;
}

/* Strip presentation requests for classification only. Both named and
 * ordinary queries pass the resulting action through the same native guard. */
static const char *lx06_action(const char *text) {
    static const char *const style[] = {
        "简单地", "简单的", "简单", "简短地", "简短", "简要地", "简要", "详细地", "详细", "告诉我"
    };
    for (unsigned i = 0; i < 4; i++) {
        const char *next = lx06_polite(lx06_after_length(lx06_polite(text)));
        next = lx06_skip_one(next, style, ROUTE_COUNT(style));
        if (text == next) break;
        text = next;
    }
    return text;
}

static int lx06_native_request(const char *text) {
    /* Personal and household records must not enter the broad question or
     * search branches, including queries starting with a model name. */
    static const char *const personal[] = {
        "我的日程", "我的提醒", "我的快递", "我的闹钟", "我的设备", "通讯录", "联系人", "我家", "家里的设备"
    };
    if (route_any(text, personal, ROUTE_COUNT(personal), 0)) return 1;
    if (lx06_stock_command(text)) return 1;
    static const char *const joins[] = {"然后", "顺便", "同时", "再帮我", "并且", "，", ","};
    for (size_t i = 0; i < ROUTE_COUNT(joins); i++) {
        const char *p = text;
        while ((p = strstr(p, joins[i]))) {
            p += strlen(joins[i]);
            const char *clause = lx06_skip_separator(p);
            if (lx06_stock_command(clause) || lx06_stock_command(lx06_action(clause))) return 1;
        }
    }
    return 0;
}

/* The ASR queue always carries the original final. Only the client builds
 * the model input, using the very same invocation boundaries. */
struct lx06_prompt {
    const char *format;
    size_t format_bytes;
    const char *body;
};

static const char *lx06_after_link(const char *text) {
    static const char *const links[] = {"让他", "让它", "让她", "请他", "请它", "请她"};
    return lx06_skip_one(text, links, ROUTE_COUNT(links));
}

static enum lx06_intent lx06_parse(const char *input, const char *backend, int search,
                                    struct lx06_prompt *prompt) {
    const char *text = lx06_skip_separator(input);
    if (route_prefix(text, "小爱同学")) text = lx06_skip_separator(text + strlen("小爱同学"));
    static const char *const calls[] = {"呼叫", "召唤", "问问", "问一下", "请问", "请", "让"};
    static const char *const names[] = {"deepseek", "kimi", "glm", "minimax"};
    const char *format = lx06_polite(text);
    const char *candidate = lx06_after_length(format);
    const char *named = lx06_skip_one(candidate, calls, ROUTE_COUNT(calls));
    for (size_t i = 0; i < ROUTE_COUNT(names); i++) {
        size_t length = strlen(names[i]);
        if (strncasecmp(named, names[i], length)) continue;
        const char *tail = named + length;
        const char *request = lx06_skip_separator(tail);
        /* In "请问 DeepSeek 是什么" the name is the subject. Do not
         * discard it when there is no call verb or vocative punctuation. */
        const char *subject = tail;
        while (*subject == ' ') subject++;
        static const char *const predicates[] = {"是", "的", "和", "与", "跟", "有", "比", "怎么"};
        if (named == candidate && route_any(subject, predicates, ROUTE_COUNT(predicates), 1)) break;
        static const char *const verbs[] = {"搜","查","讲","说","帮","给","介绍","解释","回答","分析","告诉","请","为什么","什么是","用","让"};
        /* Never interpret a product suffix or another backend as a call. */
        if (*tail && tail == request && lx06_after_length(tail) == tail &&
            !(named != text && (unsigned char)*tail >= 0x80) &&
            !route_any(tail, verbs, ROUTE_COUNT(verbs), 1)) return STOCK;
        const char *body = lx06_after_link(request);
        const char *action = lx06_action(body);
        if (strcmp(backend, names[i]) || route_prefix(action, "音箱") ||
            lx06_stock_command(body) || lx06_native_request(action)) return STOCK;
        if (prompt) {
            const char *after_polite = lx06_polite(body);
            prompt->format = format;
            prompt->format_bytes = lx06_after_length(after_polite) == after_polite
                ? (size_t)(candidate - format) : 0;
            prompt->body = body;
        }
        return NAMED;
    }

    const char *action = lx06_action(text);
    if (!*action || lx06_stock_command(text) || lx06_native_request(action)) return STOCK;
    static const char *const prompts[] = {
        "解释", "介绍", "比较", "对比", "分析", "概括", "形容", "描述", "说出", "讲讲", "说说", "讲一讲", "说一说",
        "写一", "写个", "写篇", "讲个", "讲一个故事", "简述", "为什么", "什么是", "怎样理解", "怎么理解", "如何理解"
    };
    static const char *const questions[] = {"为什么", "是什么意思", "有什么区别", "是什么原理", "有什么不同", "是怎么形成的"};
    static const char *const web[] = {"联网搜", "联网查", "上网搜", "上网查", "搜一下", "搜索", "查一下", "查一查",
        "查阅", "阅读网页", "读一下网页", "总结网页"};
    static const char *const realtime[] = {"新闻", "最新消息", "最新动态", "实时价格", "最新价格",
        "实时行情", "今天的股价", "今日股价", "比赛结果", "http://", "https://"};
    if (route_any(action, prompts, ROUTE_COUNT(prompts), 1) ||
        (route_prefix(action, "总结") && !route_prefix(action, "总结网页")) ||
        route_any(action, questions, ROUTE_COUNT(questions), 0) ||
        route_prefix(text, "给我写") || route_prefix(text, "帮我写") || route_prefix(text, "帮我想")) return OPEN;
    if (strstr(action, "天气") || strstr(action, "闹钟") || strstr(action, "音量") || strstr(action, "提醒") ||
        strstr(action, "几点") || strstr(action, "播放") || lx06_device_word(action)) return STOCK;
    if (route_any(action, web, ROUTE_COUNT(web), 1) || route_any(action, realtime, ROUTE_COUNT(realtime), 0))
        return search ? WEB : STOCK;
    /* Subject-first questions are less specific. Give native services and
     * time-sensitive searches priority over these structures. */
    static const char *const inquiry[] = {"有哪些", "是怎么", "是怎样", "有何区别", "有何不同", "哪个更", "有什么", "是什么", "是哪个", "是谁", "在哪里"};
    if (route_any(action, inquiry, ROUTE_COUNT(inquiry), 0)) return OPEN;
    return WATCH_FAILURE;
}

static inline enum lx06_intent lx06_classify(const char *input, const char *backend, int search) {
    return lx06_parse(input, backend, search, NULL);
}
#endif
