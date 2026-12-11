#ifndef NATIVE_ASR_LX06_ROUTE_EVENTS_H
#define NATIVE_ASR_LX06_ROUTE_EVENTS_H

#define LX06_ROUTE_OWNER CONTROL_DIR "/route.owner"
#define LX06_ROUTE_PENDING CONTROL_DIR "/route.pending"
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

static int lx06_open_question(const char *text) {
    static const char *const native[] = {
        "现在几点", "现在是什么时间", "几点了", "今天星期几", "今天几号", "今天是几号",
        "打开", "开启", "开一下", "关灯", "开灯", "关掉", "关闭", "关上", "关一下",
        "调高", "调低", "调到", "不要关", "播放", "暂停", "停止", "设置闹钟", "提醒我",
    };
    static const char *const devices[] = {"灯", "空调", "风扇", "加湿器", "电视", "插座", "窗帘", "扫地机"};
    static const char *const actions[] = {"打开", "开启", "关掉", "关闭", "关上", "调到", "调高", "调低", "开大", "关小"};
    static const char *const status[] = {"关不掉", "打不开", "开了吗", "关了吗", "有没有开", "什么模式"};
    static const char *const combined[] = {"顺便关", "顺便开", "然后关", "然后开", "再把"};
    static const char *const prompts[] = {
        "解释", "解释一下", "用一句话", "介绍", "比较", "对比", "给我写", "帮我写", "帮我想",
        "为什么", "什么是", "怎样理解", "怎么理解", "如何理解", "讲个", "讲一个故事",
    };
    static const char *const questions[] = {"为什么", "是什么意思", "有什么区别", "是什么原理"};
    while (*text == ' ') text++;
    if (route_prefix(text, "请问")) text += strlen("请问");
    else if (route_prefix(text, "麻烦")) text += strlen("麻烦");
    else if (route_prefix(text, "请")) text += strlen("请");
    while (*text == ' ') text++;
    if (route_any(text, native, ROUTE_COUNT(native), 1)) return 0;
    if (route_any(text, devices, ROUTE_COUNT(devices), 0)) {
        if (route_any(text, status, ROUTE_COUNT(status), 0) ||
            route_any(text, combined, ROUTE_COUNT(combined), 0) ||
            (route_prefix(text, "把") && route_any(text, actions, ROUTE_COUNT(actions), 0))) return 0;
    }
    return route_any(text, prompts, ROUTE_COUNT(prompts), 1) ||
           route_any(text, questions, ROUTE_COUNT(questions), 0);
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

static uint32_t route_owner(void) {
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
    unsigned pid;
    unsigned long long ticks;
    if (sscanf(record, "LX06_ROUTE_OWNER_V1 %u %llu %c", &pid, &ticks, &extra) != 2 ||
        !ticks || !route_live_owner(pid, ticks)) return 0;
    return pid;
}

static void lx06_route_offer(const char *id, const char *text, uint32_t final_ms) {
    char record[4352], event[112];
    struct stat st;
    size_t length = strlen(text);
    if (!failure_id_valid(id) || !length || length >= 4096 || !lx06_open_question(text)) return;

    pthread_mutex_lock(&failure_lock);
    for (unsigned i = 0; i < ROUTE_COUNT(direct_blocked); i++) {
        if (!strcmp(id, direct_blocked[i])) goto done;
    }
    // One outstanding turn. The client removes this record after handling it.
    if (!lstat(LX06_ROUTE_PENDING, &st) || errno != ENOENT) goto done;
    uint32_t owner = route_owner();
    if (!owner) goto done;
    // RDWR avoids SIGPIPE on client teardown. An undelivered notification can
    // still be recovered from the committed record after a timed read.
    int fd = open(LX06_ROUTE_FIFO, O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) goto done;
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
                note("LX06_ROUTE_FINAL dialog=%s final_ms=%u notified=%d", id, final_ms, notified);
            }
        }
    }
    close(fd);
done:
    pthread_mutex_unlock(&failure_lock);
}

#endif
