// SPDX-License-Identifier: MIT
// Run only the installer tasks which can start a persistent voice manager.
// The supervisor handles SIGHUP itself. Ignoring it in a parent shell does not
// keep it out of the SSH terminal's foreground process group.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const char *script, *arg = NULL;
    if (!strcmp(argv[1], "start")) {
        script = "./device.sh";
        arg = "START";
    } else if (!strcmp(argv[1], "install")) {
        script = "./voice-install.sh";
    } else if (!strcmp(argv[1], "rollback")) {
        script = "./voice-rollback.sh";
    } else if (!strcmp(argv[1], "recover")) {
        script = "./voice-recover.sh";
    } else {
        return 2;
    }

    // A shell may already have made us a group leader. Only the new child
    // calls setsid. Preserve the task's status pipe and exit code for the menu.
    pid_t child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        if (setsid() < 0) _exit(125);
        int fd = open("/dev/null", O_RDONLY);
        if (fd < 0 || dup2(fd, STDIN_FILENO) < 0) _exit(125);
        if (fd != STDIN_FILENO) close(fd);
        execl("/bin/sh", "sh", script, arg, (char *)NULL);
        _exit(126);
    }
    int status;
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR) return 1;
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
