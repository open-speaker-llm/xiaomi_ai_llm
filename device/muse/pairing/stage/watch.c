/* 只运行固定的离线程序。工作目录和运行库全部来自本次临时目录。 */
#define _GNU_SOURCE
#include <stdio.h>
#include <sys/types.h>
#include <unistd.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/prctl.h>
#include <signal.h>
#include <grp.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
#include <stdbool.h>
static unsigned avail(void)
{
    char l[128];
    unsigned n = 0;
    FILE *f = fopen("/proc/meminfo", "r");
    if (!f)
        return 0;
    while (fgets(l, sizeof l, f))
        if (sscanf(l, "MemAvailable: %u kB", &n) == 1)
            break;
    fclose(f);
    return n;
}
static int run_child(void)
{
    struct rlimit as = {64UL << 20, 64UL << 20}, cpu = {8, 9}, files = {32, 32};
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) < 0 || getppid() <= 1)
        return 50;
    int nullfd = open("/dev/null", O_RDONLY);
    if (nullfd < 0 || dup2(nullfd, 0) != 0)
        return 54;
    if (nullfd > 0)
        close(nullfd);
    if (chroot("bundle") || chdir("/") || setgroups(0, NULL) || setgid(32376) || setuid(32376) ||
        getuid() != 32376 || geteuid() != 32376 || getgid() != 32376)
        return 51;
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || prctl(PR_SET_PDEATHSIG, SIGKILL) < 0 ||
        getppid() <= 1)
        return 52;
    if (setrlimit(RLIMIT_AS, &as) || setrlimit(RLIMIT_CPU, &cpu) ||
        setrlimit(RLIMIT_NOFILE, &files))
        return 53;
    for (int i = 3; i < 256; i++)
        close(i);
    alarm(18);
    char *env[] = {"PYTHONHOME=/","SSL_CERT_FILE=/etc/ca.pem","SSL_CERT_DIR=/etc/empty","MUSEGADGET_STATE_DIR=/state",
                   "PYTHONPATH=/lib:/lib/python312.zip",
                   "PYTHONUTF8=1",
                   "PYTHONDONTWRITEBYTECODE=1",
                   "LC_ALL=C",
                   "OPENSSL_CONF=/no-config",
                   "CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1",
                   "HOME=/nonexistent",
                   NULL};
    char *args[] = {"/loader", "--library-path", "/lib", "/python", "-B", "-S", "-P",
                    "-u",      "/lib/replay.py", NULL};
    execve(args[0], args, env);
    return 55;
}
int main(void)
{
    unsigned start = avail(), low = start;
    if (start < 18100) {
        fprintf(stderr, "MEMORY_GUARD start_kib=%u\n", start);
        return 40;
    }
    pid_t kid = fork();
    if (kid < 0)
        return 41;
    if (!kid)
        _exit(run_child());
    int status = 0, code = 0;
    unsigned loops = 0;
    for (;;) {
        pid_t w = waitpid(kid, &status, WNOHANG);
        if (w == kid)
            break;
        if (w == -1) {
            if (errno == EINTR)
                continue;
            return 42;
        }
        unsigned a = avail();
        if (a < low)
            low = a;
        if (a < 12288 || ++loops >= 1700 || !access("/tmp/native_followup/duplex.lease", F_OK)) {
            kill(kid, SIGKILL);
            waitpid(kid, &status, 0);
            code = 43;
            break;
        }
        usleep(10000);
    }
    printf("WATCH before_kib=%u min_kib=%u guard=%d\n", start, low, code);
    if (code)
        return code;
    if (!WIFEXITED(status)) {
        fprintf(stderr, "TERMINATED sig=%d\n", WTERMSIG(status));
        return 44;
    }
    return WEXITSTATUS(status);
}
