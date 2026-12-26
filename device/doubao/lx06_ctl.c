/* Keep the original listen command and all other manager operations intact.
 * Only the PCM consumer can use a normally completed, empty transcription. */
#define main original_ctl
#include "base_ctl.c"
#undef main

int main(int argc, char **argv) {
    if (argc != 4 || strcmp(argv[1], "listen-pcm"))
        return original_ctl(argc, argv);

    uint32_t owner;
    if (!positive_number(argv[2], &owner) || owner != (uint32_t)getppid())
        return 2;
    struct control s;
    int fd = state_open(&s);
    if (fd < 0) return 1;
    uint32_t seq = s.sequence + 1;
    if (!seq) seq = 1;
    state_close(fd, NULL);

    argv[1] = "listen";
    int rc = original_ctl(argc, argv);
    // 124 also means timeout. Require the exact completed lease, not just EOF.
    if (rc != 124 || interrupted) return rc;
    fd = state_open(&s);
    if (fd < 0) return 1;
    int empty = s.owner == owner && s.sequence == seq && s.phase == IDLE &&
                s.final_seen && s.finished && !s.text[0] &&
                (int32_t)(s.deadline - now_ms()) > 0;
    state_close(fd, NULL);
    if (empty) {
        fputs("DOUBAO_NATIVE_EMPTY_FINAL\n", stderr);
        return 0;
    }
    return rc;
}
