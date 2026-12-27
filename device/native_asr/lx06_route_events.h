#ifndef NATIVE_ASR_LX06_ROUTE_EVENTS_H
#define NATIVE_ASR_LX06_ROUTE_EVENTS_H
#include "lx06_intent.h"

#define LX06_ROUTE_OWNER CONTROL_DIR "/route.owner"
#define LX06_ROUTE_PENDING CONTROL_DIR "/route.pending"
#define LX06_PARALLEL_DONE CONTROL_DIR "/parallel-done"
#ifndef LX06_ROUTE_FIFO
#define LX06_ROUTE_FIFO "/tmp/lx06-full/run/events.fifo"
#endif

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
    if (!lx06_device_word(command) ||
        (!lx06_stock_command(command) && !lx06_stock_command(lx06_action(command)))) return;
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
