/* A disabled preview leaves even an exact phrase to the original router. */
#ifndef MUSE_DIALOGUE_FLAG
#define MUSE_DIALOGUE_FLAG "/data/lx06-muse/dialogue.enabled"
#endif
static int muse_enabled(void) {
    static const char value[]="LX06_MUSE_DIALOGUE_V1\n";
    struct stat st;
    char buf[sizeof(value)];
    int fd=open(MUSE_DIALOGUE_FLAG,O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    if (fd<0) return 0;
    int ok=!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==geteuid() &&
        st.st_nlink==1 && (st.st_mode&0777)==0600 && st.st_size==(off_t)sizeof(value)-1 &&
        read(fd,buf,sizeof(buf))==(ssize_t)sizeof(value)-1 && !memcmp(buf,value,sizeof(value)-1);
    close(fd);
    return ok;
}
