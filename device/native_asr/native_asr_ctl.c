#include "control.h"
#include <stdlib.h>
#include <errno.h>
#include <limits.h>
#include <sys/wait.h>
#ifdef NATIVE_LX06_ROUTE_EVENTS
#include "lx06_intent.h"

/* Keep private ASR text off the command line. These modes do not open
 * state, start a capture or issue a network request. */
static int route_input(const char *backend, int search, int inspect) {
    char input[4096];
    size_t n = fread(input, 1, sizeof(input), stdin);
    if (ferror(stdin) || !n || n == sizeof(input) || memchr(input, 0, n)) return 2;
    if (input[n-1] == '\n') n--;
    if (!n) return 2;
    input[n] = 0;
    struct lx06_prompt question = { "", 0, input };
    enum lx06_intent intent = lx06_parse(input, backend, search, &question);
    if (inspect) {
        static const char *const labels[] = { "stock", "open", "named", "web", "watch" };
        return puts(labels[intent]) < 0;
    }
    return printf("%.*s%s", (int)question.format_bytes, question.format, question.body) < 0;
}
#endif

static volatile sig_atomic_t interrupted;
static void interrupt_handler(int sig) { (void)sig; interrupted=1; }
static int positive_number(const char *input,uint32_t *out) {
    if (!input || !*input || *input<'0' || *input>'9') return 0;
    char *end; errno=0; unsigned long value=strtoul(input,&end,10);
    if (errno || *end || !value || value>INT_MAX) return 0;
    *out=(uint32_t)value; return 1;
}

static int route_ms(const char *input, uint32_t *out) {
    if (!input || *input < '0' || *input > '9') return 0;
    char *end;
    errno = 0;
    unsigned long long number = strtoull(input, &end, 10);
    if (errno || *end || number > UINT32_MAX) return 0;
    *out = (uint32_t)number;
    return 1;
}

/* Record only timing and the HTTP status. Verbose curl output can contain the
 * authorization header, so its other lines stay in this private pipe. */
static int route_curl(int argc, char **argv) {
    uint32_t final_ms, event_ms;
    const char *id = argv[2];
    if (argc < 8 || !*id || strlen(id) >= 80 ||
        strspn(id, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") != strlen(id) ||
        !route_ms(argv[3], &final_ms) || !route_ms(argv[4], &event_ms) ||
        strcmp(argv[5], "curl")) return 2;
    int output[2];
    if (pipe(output)) return 1;
    if (fcntl(output[0], F_SETFD, FD_CLOEXEC) || fcntl(output[1], F_SETFD, FD_CLOEXEC)) {
        close(output[0]); close(output[1]); return 1;
    }
    uint32_t curl_ms = now_ms();
    pid_t child = fork();
    if (child < 0) { close(output[0]); close(output[1]); return 1; }
    if (!child) {
        close(output[0]);
        if (dup2(output[1], STDERR_FILENO) < 0) _exit(126);
        close(output[1]);
        execvp("curl", &argv[5]);
        _exit(127);
    }
    close(output[1]);
    FILE *trace = fdopen(output[0], "r");
    if (trace) {
        char line[512];
        int line_start = 1, sent = 0;
        while (fgets(line, sizeof(line), trace)) {
            unsigned status;
            if (line_start && !sent && !strncmp(line, "> POST /", 8) && strstr(line, "/chat/completions ")) {
                uint32_t post_ms = now_ms();
                fprintf(stderr, "[LX06-ROUTE-POST] dialog=%s final_ms=%u event_ms=%u curl_ms=%u post_ms=%u final_to_event_ms=%u final_to_curl_ms=%u final_to_post_ms=%u\n",
                        id, final_ms, event_ms, curl_ms, post_ms, event_ms - final_ms,
                        curl_ms - final_ms, post_ms - final_ms);
                sent = 1;
            } else if (line_start && sent && sscanf(line, "< HTTP/%*s %u", &status) == 1 &&
                       status >= 100 && status <= 599) {
                fprintf(stderr, "[LX06-ROUTE-HTTP] dialog=%s status=%u\n", id, status);
            }
            line_start = strchr(line, '\n') != NULL;
        }
        fclose(trace);
        if (!sent) fprintf(stderr, "[LX06-ROUTE-HTTP] dialog=%s post_observed=0\n", id);
    } else close(output[0]);
    int status;
    pid_t done;
    do { done = waitpid(child, &status, 0); } while (done < 0 && errno == EINTR);
    return done == child && WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

int main(int argc,char **argv) {
#ifdef NATIVE_LX06_ROUTE_EVENTS
    if (argc == 3 && !strcmp(argv[1], "route-text")) return route_input(argv[2], 0, 0);
    if (argc == 4 && !strcmp(argv[1], "route-intent") &&
        (!strcmp(argv[3], "auto") || !strcmp(argv[3], "off")))
        return route_input(argv[2], !strcmp(argv[3], "auto"), 1);
#endif
    if (argc == 2 && !strcmp(argv[1], "clock-ms")) {
        printf("%u\n", now_ms());
        return 0;
    }
    if (argc > 2 && !strcmp(argv[1], "route-curl")) return route_curl(argc, argv);
    if (argc==2 && !strcmp(argv[1],"init")) {
        umask(077); if (mkdir(CONTROL_DIR,0700) && errno!=EEXIST) return 1;
        struct control s={.magic=CONTROL_MAGIC,.version=1};
        int fd=open(CONTROL_FILE,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
        if (fd<0) return 1;
        int ok=write(fd,&s,sizeof(s))==sizeof(s); close(fd); return ok?0:1;
    }
    struct control s; int fd=state_open(&s);
    if (fd<0) { fprintf(stderr,"native ASR control unavailable\n"); return 1; }
    if (argc==2 && !strcmp(argv[1],"status")) {
        printf("mipns=%u aivs=%u phase=%u sequence=%u dialog=%s final=%u finished=%u\n",
               s.mipns_pid,s.aivs_pid,s.phase,s.sequence,s.dialog,s.final_seen,s.finished);
        state_close(fd,NULL); return alive(s.mipns_pid)&&alive(s.aivs_pid)?0:1;
    }
    if (argc!=4 || strcmp(argv[1],"listen")) {
        state_close(fd,NULL); fprintf(stderr,"usage: %s init|status|listen OWNER_PID TIMEOUT_SECONDS\n",argv[0]); return 2;
    }
    uint32_t owner, seconds;
    if (!positive_number(argv[2],&owner) || !positive_number(argv[3],&seconds) || seconds<5 || seconds>30) {
        state_close(fd,NULL); return 2;
    }
    if (!alive(owner) || active(&s) || !alive(s.mipns_pid) || !alive(s.aivs_pid)) {
        state_close(fd,NULL); return 1;
    }
    signal(SIGTERM,interrupt_handler); signal(SIGINT,interrupt_handler);
    uint32_t seq=s.sequence+1; if (!seq) seq=1;
    s.sequence=seq; s.owner=owner; s.deadline=now_ms()+seconds*1000; s.phase=REQUEST;
    s.packet_size=0; s.packet_hash=0; s.final_seen=0; s.finished=0;
    memset(s.dialog,0,sizeof(s.dialog)); memset(s.text,0,sizeof(s.text));
    state_close(fd,&s);
    uint32_t final_at=0;
    for (;;) {
        usleep(40000); fd=state_open(&s); if (fd<0) return 1;
        if (s.sequence!=seq || s.owner!=owner) { state_close(fd,NULL); return 1; }
        /* A real wake owns the microphone now. Keep the cancelled prepare and
         * dialog as a tombstone; never return its already buffered ASR text. */
        if (s.phase==NATIVE_HANDOFF) { state_close(fd,NULL); return 125; }
        if (interrupted || !alive(owner) || s.phase==FAILED) {
            s.phase=FAILED; state_close(fd,&s); return 1;
        }
        if (s.final_seen && !final_at) final_at=now_ms();
        /* Dialog.Finish normally arrives immediately. The two-second grace also
         * handles firmware/cloud variants that omit it after StopCapture. */
        if (s.phase==COMPLETE || (final_at && (uint32_t)(now_ms()-final_at)>2000)) {
            s.phase=IDLE; state_close(fd,&s);
            if (!s.text[0]) return 124;
            printf("%s",s.text); return 0;
        }
        if (!active(&s) || !alive(s.mipns_pid) || !alive(s.aivs_pid)) {
            s.phase=FAILED; state_close(fd,&s); return s.final_seen ? 1 : 124;
        }
        state_close(fd,NULL);
    }
}
