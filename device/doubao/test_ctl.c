/* Exercise the actual staged controller against private, simulated turns. */
#include "control.h"
#include <assert.h>
#include <sys/wait.h>

static int simulate(const char *mode, unsigned phase, unsigned finished,
                    int expire, int supersede) {
    struct control s = {
        .magic = CONTROL_MAGIC, .version = 1, .mipns_pid = getpid(),
        .aivs_pid = getpid(), .sequence = 7
    };
    int fd = open(CONTROL_FILE, O_CREAT | O_EXCL | O_RDWR, 0600);
    assert(fd >= 0 && write(fd, &s, sizeof(s)) == sizeof(s));
    close(fd);
    char owner[32];
    snprintf(owner, sizeof(owner), "%u", (unsigned)getpid());
    pid_t pid = fork();
    assert(pid >= 0);
    if (!pid) {
        execl("./ctl", "ctl", mode, owner, "5", (char *)NULL);
        _exit(127);
    }
    for (int n = 0; ; ++n) {
        assert(n < 300);
        usleep(5000);
        fd = state_open(&s);
        assert(fd >= 0);
        if (s.phase == REQUEST) break;
        state_close(fd, NULL);
    }
    assert(s.owner == (uint32_t)getpid() && s.sequence == 8);
    s.phase = phase;
    s.final_seen = (phase == COMPLETE);
    s.finished = finished;
    if (expire) s.deadline = now_ms() - 1;
    if (supersede) ++s.sequence;
    state_close(fd, &s);
    int status;
    assert(waitpid(pid, &status, 0) == pid && WIFEXITED(status));
    assert(!unlink(CONTROL_FILE));
    return WEXITSTATUS(status);
}

int main(void) {
    assert(simulate("listen", COMPLETE, 1, 0, 0) == 124);
    assert(simulate("listen-pcm", COMPLETE, 1, 0, 0) == 0);
    assert(simulate("listen-pcm", COMPLETE, 0, 0, 0) == 124);
    assert(simulate("listen-pcm", COMPLETE, 1, 1, 0) == 124);
    assert(simulate("listen-pcm", BOUND, 0, 1, 0) == 124);
    assert(simulate("listen-pcm", NATIVE_HANDOFF, 0, 0, 0) == 125);
    assert(simulate("listen-pcm", COMPLETE, 1, 0, 1) == 1);
    assert(simulate("listen-pcm", FAILED, 0, 0, 0) == 1);
    puts("LX06_CTL_GATE_OK");
}
