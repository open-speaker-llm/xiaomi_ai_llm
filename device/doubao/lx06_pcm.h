/* Included only by the experimental LX06 build. The normal ASR-only callback
 * still receives every buffer. No capture file, waiting lock or network I/O. */
#include <sys/socket.h>
#include <sys/un.h>
#ifndef DOUBAO_MUTE
#define DOUBAO_MUTE "/tmp/mipns/mute"
#endif

static void doubao_forward(const void *pcm, unsigned bytes) {
    if (!pcm || bytes != 1920) return;
    struct stat sb;
    struct control s;
    int fd = open(CONTROL_FILE, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return;
    if (fstat(fd, &sb) || !S_ISREG(sb.st_mode) || sb.st_uid != geteuid() ||
        sb.st_size != sizeof(s) || flock(fd, LOCK_SH | LOCK_NB) ||
        pread(fd, &s, sizeof(s), 0) != sizeof(s) ||
        s.magic != CONTROL_MAGIC || s.version != 1 || s.mipns_pid != (uint32_t)getpid() ||
        (s.phase != PREPARED && s.phase != BOUND) || !active(&s) ||
        access(DOUBAO_MUTE,F_OK)==0 || errno!=ENOENT) goto end;

    // Only a private socket named for this specific listen owner's PID.
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    int len = snprintf(addr.sun_path, sizeof(addr.sun_path),
                       CONTROL_DIR "/doubao-%u.sock", s.owner);
    if (len <= 0 || (size_t)len >= sizeof(addr.sun_path) ||
        lstat(addr.sun_path, &sb) || !S_ISSOCK(sb.st_mode) ||
        sb.st_uid != geteuid() || (sb.st_mode & 077)) goto end;
    int out = socket(AF_UNIX, SOCK_DGRAM, 0);
    if (out >= 0) {
        (void)sendto(out, pcm, bytes, MSG_DONTWAIT, (struct sockaddr *)&addr, sizeof(addr));
        close(out);
    }
end:
    close(fd);
}
