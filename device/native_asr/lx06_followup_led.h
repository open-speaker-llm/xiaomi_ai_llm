#ifndef LX06_FOLLOWUP_LED_H
#define LX06_FOLLOWUP_LED_H

/* ROM 1.94.14 mipns launches the listening LED through the command-line
 * client. Once queued, even a quick shut can leave a blue frame. Match
 * only that fixed command during our software wake. The shell paints
 * steady green and clears it on completion. */
static int lx06_followup_blue(const char *command) {
    static const char prefix[] = "ubus -t 1 call led show '{\"L\":1,\"pos\":";
    if (role != 1 || !command || strncmp(command,prefix,sizeof(prefix)-1)) return 0;
    const char *pos = command + sizeof(prefix)-1;
    /* Positions 0..17 and the stock no-direction sentinel 18. */
    if (*pos < '0' || *pos > '9') return 0;
    if (*pos == '1' && pos[1] >= '0' && pos[1] <= '8') pos++;
    if (strcmp(pos+1,"}'")) return 0;

    struct control s;
    int fd=state_open(&s);
    if (fd<0) return 0;
    int ours = s.mipns_pid==(uint32_t)getpid() && s.phase>=TRIGGERED && s.phase<=BOUND &&
               !s.final_seen && !s.finished && active(&s) && !access(NATIVE_BUSY_FILE,F_OK);
    state_close(fd,NULL);
    if (ours) note("LX06_FOLLOWUP_GREEN seq=%u native_blue_skipped=1",s.sequence);
    return ours;
}

int system(const char *command) {
    if (lx06_followup_blue(command)) return 0;
    int (*fn)(const char *)=dlsym(RTLD_NEXT,"system");
    if (!fn) { errno=ENOSYS; return -1; }
    return fn(command);
}
FILE *popen(const char *command,const char *mode) {
    FILE *(*fn)(const char *,const char *)=dlsym(RTLD_NEXT,"popen");
    if (!fn) { errno=ENOSYS; return NULL; }
    /* Keep the native empty output stream and pclose lifecycle intact. */
    return fn(lx06_followup_blue(command) ? ":" : command,mode);
}
#endif
