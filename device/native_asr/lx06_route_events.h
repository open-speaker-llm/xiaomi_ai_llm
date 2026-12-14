#ifndef NATIVE_ASR_LX06_ROUTE_EVENTS_H
#define NATIVE_ASR_LX06_ROUTE_EVENTS_H
#include <strings.h>

#define LX06_ROUTE_OWNER CONTROL_DIR "/route.owner"
#define LX06_ROUTE_PENDING CONTROL_DIR "/route.pending"
#define LX06_PARALLEL_DONE CONTROL_DIR "/parallel-done"
#ifndef LX06_ROUTE_FIFO
#define LX06_ROUTE_FIFO "/tmp/lx06-full/run/events.fifo"
#endif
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
    if (route_any(text, native, ROUTE_COUNT(native), 1)) return 1;
    return lx06_device_word(text) &&
        (route_any(text, status, ROUTE_COUNT(status), 0) ||
         route_any(text, combined, ROUTE_COUNT(combined), 0) ||
         (route_prefix(text, "把") && route_any(text, actions, ROUTE_COUNT(actions), 0)));
}

/* Some ASR finals repeat the requested length before and after the
 * invocation. Only consume it for matching, never rewrite the payload. */
static const char *lx06_after_length(const char *text) {
    static const char *const lengths[] = {"用一句话", "用1句话", "一句话", "1句话"};
    for (size_t i = 0; i < ROUTE_COUNT(lengths); i++)
        if (route_prefix(text, lengths[i])) return lx06_skip_separator(text + strlen(lengths[i]));
    return text;
}

static int lx06_named_stock(const char *request) {
    static const char *const wrappers[] = {"让他", "让它", "让她", "请他", "请它", "请她", "请", "麻烦"};
    for (size_t i = 0; i < ROUTE_COUNT(wrappers); i++) {
        if (route_prefix(request, wrappers[i])) {
            request = lx06_skip_separator(request + strlen(wrappers[i]));
            break;
        }
    }
    request = lx06_after_length(request);
    return route_prefix(request, "音箱") || lx06_stock_command(request);
}

static enum lx06_intent lx06_classify(const char *input, const char *backend, int search) {
    const char *text = lx06_skip_separator(input);
    if (route_prefix(text, "小爱同学")) text = lx06_skip_separator(text + strlen("小爱同学"));
    static const char *const calls[] = {"呼叫", "召唤", "问问", "问一下", "请问", "请", "让"};
    static const char *const names[] = {"deepseek", "kimi", "glm", "minimax"};
    const char *candidate = lx06_after_length(text);
    const char *named = text;
    for (size_t i = 0; i < ROUTE_COUNT(calls); i++) {
        if (route_prefix(candidate, calls[i])) {
            named = lx06_skip_separator(candidate + strlen(calls[i]));
            break;
        }
    }
    for (size_t i = 0; i < ROUTE_COUNT(names); i++) {
        size_t length = strlen(names[i]);
        if (strncasecmp(named, names[i], length)) continue;
        const char *tail = named + length;
        const char *request = lx06_skip_separator(tail);
        static const char *const verbs[] = {"搜","查","讲","说","帮","给","介绍","解释","回答","分析","告诉","请","为什么","什么是","用","让"};
        /* Without punctuation, an explicit call can run straight into
         * Chinese text. Never match an ASCII suffix such as DeepSeekPro. */
        if (*tail && tail == request && lx06_after_length(tail) == tail &&
            !(named != text && (unsigned char)*tail >= 0x80) &&
            !route_any(tail, verbs, ROUTE_COUNT(verbs), 1)) return STOCK;
        if (strcmp(backend, names[i]) || lx06_named_stock(request)) return STOCK;
        return NAMED;
    }
    static const char *const prompts[] = {
        "解释", "解释一下", "用一句话", "介绍", "比较", "对比", "给我写", "帮我写", "帮我想",
        "为什么", "什么是", "怎样理解", "怎么理解", "如何理解", "讲个", "讲一个故事",
    };
    static const char *const questions[] = {"为什么", "是什么意思", "有什么区别", "是什么原理"};
    static const char *const web[] = {"联网搜", "联网查", "上网搜", "上网查", "搜一下", "搜索", "查一下", "查一查",
        "帮我搜", "帮我查", "帮我联网", "帮我上网", "查阅", "阅读网页", "读一下网页", "总结网页"};
    static const char *const realtime[] = {"新闻", "最新消息", "最新动态", "实时价格", "最新价格",
        "实时行情", "今天的股价", "今日股价", "比赛结果", "http://", "https://"};
    if (route_prefix(text, "请问")) text += strlen("请问");
    else if (route_prefix(text, "麻烦")) text += strlen("麻烦");
    else if (route_prefix(text, "请")) text += strlen("请");
    while (*text == ' ') text++;
    if (!*text || lx06_stock_command(text)) return STOCK;
    if (route_any(text, prompts, ROUTE_COUNT(prompts), 1) ||
        route_any(text, questions, ROUTE_COUNT(questions), 0)) return OPEN;
    if (strstr(text, "天气") || strstr(text, "闹钟") || strstr(text, "音量") || strstr(text, "提醒") ||
        strstr(text, "几点") || strstr(text, "播放") || lx06_device_word(text))
        return STOCK;
    if (route_any(text, web, ROUTE_COUNT(web), 1) || route_any(text, realtime, ROUTE_COUNT(realtime), 0))
        return search ? WEB : STOCK;
    return WATCH_FAILURE;
}

static int route_live_owner(uint32_t pid, unsigned long long expected) {
    char path[48], stat_line[512];
    if (!alive(pid)) return 0;
    snprintf(path, sizeof(path), "/proc/%u/stat", pid);
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return 0;
    ssize_t n = read(fd, stat_line, sizeof(stat_line) - 1);
    close(fd);
    if (n <= 0) return 0;
    stat_line[n] = 0;
    if (native_process_stat_exited(stat_line) != 0) return 0;
    char *field = strrchr(stat_line, ')') + 2;
    for (int i = 0; i < 19; i++) {
        field = strchr(field, ' ');
        if (!field) return 0;
        field++;
    }
    unsigned long long start;
    return sscanf(field, "%llu", &start) == 1 && start == expected;
}

struct lx06_owner {
    uint32_t pid;
    unsigned long long ticks;
    char backend[12], web[5];
};

static int route_owner(struct lx06_owner *owner) {
    char record[96], extra;
    struct stat st;
    int fd = open(LX06_ROUTE_OWNER, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    int valid = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid() &&
                st.st_nlink == 1 && (st.st_mode & 0777) == 0600 && st.st_size > 0 &&
                st.st_size < (off_t)sizeof(record);
    ssize_t n = valid ? read(fd, record, sizeof(record) - 1) : -1;
    close(fd);
    if (n <= 0 || n != st.st_size) return 0;
    record[n] = 0;
    if (sscanf(record, "LX06_ROUTE_OWNER_V2 %u %llu %11s %4s %c", &owner->pid, &owner->ticks,
               owner->backend, owner->web, &extra) != 4 || !owner->ticks) return 0;
    if (strcmp(owner->web, "off") && (strcmp(owner->web, "auto") || strcmp(owner->backend, "deepseek"))) return 0;
    if (strcmp(owner->backend, "deepseek") && strcmp(owner->backend, "glm") &&
        strcmp(owner->backend, "kimi") && strcmp(owner->backend, "minimax")) return 0;
    return route_live_owner(owner->pid, owner->ticks);
}

/* Only one outstanding native turn. Reuse the same atomic delivery for
 * explicit routing and late fallback. The caller holds failure_lock. */
static int lx06_commit_locked(const char *id, const char *text, uint32_t final_ms,
                              uint32_t owner, const char *reason) {
    char record[4352], event[112];
    struct stat st;
    size_t length = strlen(text);
    if (!lstat(LX06_ROUTE_PENDING, &st) || errno != ENOENT) return 0;
    int committed = 0;
    // RDWR avoids SIGPIPE on client teardown. An undelivered notification can
    // still be recovered from the committed record after a timed read.
    int fd = open(LX06_ROUTE_FIFO, O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return 0;
    if (!fstat(fd, &st) && S_ISFIFO(st.st_mode) && st.st_uid == geteuid() &&
        (st.st_mode & 0777) == 0600) {
        int head = snprintf(record, sizeof(record), "LX06_ROUTE_V1 %u %s %u\n", owner, id, final_ms);
        if (head > 0 && (size_t)head + length + 2 <= sizeof(record)) {
            for (size_t i = 0; i < length; i++) {
                unsigned char byte = (unsigned char)text[i];
                record[head + i] = byte < 32 || byte == 127 ? ' ' : (char)byte;
            }
            record[head + length] = '\n';
            record[head + length + 1] = 0;
            if (failure_publish(LX06_ROUTE_PENDING, record)) {
                snprintf(direct_blocked[direct_cursor++ % ROUTE_COUNT(direct_blocked)], 80, "%s", id);
                int size = snprintf(event, sizeof(event), "route %s\n", id);
                int notified = size > 0 && (size_t)size < sizeof(event) && write(fd, event, (size_t)size) == size;
                committed = 1;
                note("LX06_ROUTE_FINAL dialog=%s final_ms=%u notified=%d reason=%s", id, final_ms, notified, reason);
            }
        }
    }
    close(fd);
    return committed;
}

static struct {
    char id[80], query[4096];
    uint32_t ms, pid;
    unsigned long long ticks;
} lx06_waiting;

/* A parallel home-control request stays with the firmware. Remember the
 * wake that produced its final, never the wake current at a late Finish. */
static struct {
    char id[80], wake[48];
} lx06_parallel;

static void lx06_parallel_start(const char *id, const char *text) {
    if (!strcmp(lx06_parallel.id,id)) return; /* duplicate ASR final */
    strcpy(lx06_parallel.id,id);
    lx06_parallel.wake[0] = 0;
    const char *command = lx06_skip_separator(text);
    if (route_prefix(command,"小爱同学"))
        command = lx06_skip_separator(command + strlen("小爱同学"));
    if (!lx06_device_word(command) || !lx06_stock_command(command)) return;
    int fd = open(CONTROL_DIR "/physical-wake",O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    if (fd < 0) return;
    char record[sizeof(lx06_parallel.wake)];
    ssize_t n = read(fd,record,sizeof(record));
    close(fd);
    if (n <= 0 || (size_t)n >= sizeof(record) || record[n-1] != '\n') return;
    record[n] = 0;
    unsigned pid;
    unsigned long long stamp;
    char extra;
    if (sscanf(record,"%u %llu %c",&pid,&stamp,&extra) == 2 && pid && stamp)
        snprintf(lx06_parallel.wake,sizeof(lx06_parallel.wake),"%u %llu\n",pid,stamp);
}

static void lx06_parallel_end(const char *id, int finished) {
    if (!failure_id_valid(id)) return;
    pthread_mutex_lock(&failure_lock);
    if (*lx06_parallel.wake && !strcmp(id,lx06_parallel.id)) {
        if (finished && !access(LX06_ROUTE_PENDING,F_OK) &&
            failure_publish(LX06_PARALLEL_DONE,lx06_parallel.wake))
            note("LX06_PARALLEL_DONE dialog=%s",id);
        lx06_parallel.wake[0] = 0;
    }
    pthread_mutex_unlock(&failure_lock);
}

static void lx06_route_offer(const char *id, const char *text, uint32_t final_ms) {
    struct lx06_owner owner;
    struct stat st;
    pthread_mutex_lock(&failure_lock);
    memset(&lx06_waiting, 0, sizeof(lx06_waiting));
    if (!failure_id_valid(id) || !*text || strlen(text) >= 4096) goto done;
    for (unsigned i = 0; i < ROUTE_COUNT(direct_blocked); i++)
        if (!strcmp(id, direct_blocked[i])) goto done;
    /* A second wake during playback belongs to stock, even if its Speak
     * arrives after playback. Never arm fallback for that new dialog. */
    if (!lstat(LX06_ROUTE_PENDING, &st)) {
        lx06_parallel_start(id,text);
        note("LX06_NATIVE_PARALLEL dialog=%s", id);
        goto done;
    }
    if (errno != ENOENT || !route_owner(&owner)) goto done;
    enum lx06_intent intent = lx06_classify(text, owner.backend, !strcmp(owner.web, "auto"));
    if (intent == STOCK) goto done;
    if (intent == WATCH_FAILURE) {
        strcpy(lx06_waiting.id, id);
        strcpy(lx06_waiting.query, text);
        lx06_waiting.ms = final_ms;
        lx06_waiting.pid = owner.pid;
        lx06_waiting.ticks = owner.ticks;
        goto done;
    }
    lx06_commit_locked(id, text, final_ms, owner.pid,
                       intent == NAMED ? "named" : intent == WEB ? "web" : "open");
done:
    pthread_mutex_unlock(&failure_lock);
}

/* Only the first matching text reply may trigger a late takeover. Never
 * replace native control errors, media, or a continuation of a valid reply. */
static int lx06_route_reply(const char *id, const char *speech) {
    static const char *const failures[] = {
        "我还不会", "这个我不会", "我也不知道", "我不知道", "我暂时不会", "我暂时无法回答",
        "我还不支持", "这个问题我还不会", "我没听懂", "我没有听懂", "我没明白", "我回答不上",
        "我还在学习", "这可难倒我了", "你把我难住了", "这个问题难住我了", "被难住了", "这可把我难住了",
        "这个问题把我难住了", "这个问题把我问住了", "你把我问住了", "被问住了", "这个问题我回答不上",
        "这个问题我暂时还回答不上", "这个问题我暂时回答不上", "我需要再学习", "我得再学习",
        "暂时还不支持", "暂时无法回答", "我没找到相关的新闻", "我暂时还不会", "这个我还不会"
    };
    struct lx06_owner owner;
    int block = 0;
    if (!failure_id_valid(id)) return 0;
    pthread_mutex_lock(&failure_lock);
    for (unsigned i = 0; i < ROUTE_COUNT(direct_blocked); i++) {
        if (!strcmp(id, direct_blocked[i])) { block = 1; goto done; }
    }
    if (strcmp(id, lx06_waiting.id)) goto done;
    if (speech && *speech && strlen(speech) <= 8192 && now_ms() - lx06_waiting.ms < 8000 &&
        route_any(lx06_skip_separator(speech), failures, ROUTE_COUNT(failures), 1) &&
        route_owner(&owner) && owner.pid == lx06_waiting.pid && owner.ticks == lx06_waiting.ticks)
        block = lx06_commit_locked(id, lx06_waiting.query, lx06_waiting.ms, owner.pid, "fallback");
    memset(&lx06_waiting, 0, sizeof(lx06_waiting));
done:
    pthread_mutex_unlock(&failure_lock);
    return block;
}

#endif
