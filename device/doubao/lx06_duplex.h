/* LX06, 1.94.14. Each successful post-AGC DNN call emits two planes of
 * 160 int16 samples. The first is processed speech. Never save a ring or
 * open another capture device. Only an active routed session can receive. */
#define DUPLEX_LEASE CONTROL_DIR "/duplex.lease"
#ifndef DUPLEX_READY
#define DUPLEX_READY "/tmp/lx06-full/run/ready"
#endif

static int duplex_record(const char *path, char *buf, size_t limit) {
    int fd = open(path, O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (fd < 0) return 0;
    struct stat sb;
    int ok = !fstat(fd,&sb) && S_ISREG(sb.st_mode) && sb.st_uid == geteuid() &&
             !(sb.st_mode & 077) && sb.st_size > 0 && (size_t)sb.st_size < limit &&
             read(fd,buf,(size_t)sb.st_size) == sb.st_size;
    if (ok) buf[sb.st_size] = 0;
    close(fd);
    return ok;
}

static void duplex_forward(const void *out) {
    char lease[96], wake[48], route[160], extra;
    unsigned owner, deadline, pid;
    unsigned long long when;
    if (!duplex_record(DUPLEX_LEASE,lease,sizeof(lease)) ||
        sscanf(lease,"%u %u %u %llu %c",&owner,&deadline,&pid,&when,&extra)!=4 ||
        pid!=(unsigned)getpid() || !when) return;
    int32_t left = (int32_t)(deadline-now_ms());
    if (left<=0 || left>2000 || !alive(owner) || access(NATIVE_BUSY_FILE,F_OK) ||
        access(DUPLEX_READY,F_OK) || !duplex_record(LX06_ROUTE_PENDING,route,sizeof(route)) ||
        strncmp(route,"LX06_DOUBAO_V1 ",15) || !strstr(route,"\ndoubao\n")) return;
    struct sockaddr_un addr = {.sun_family=AF_UNIX};
    int len = snprintf(addr.sun_path,sizeof(addr.sun_path),
                       CONTROL_DIR "/duplex-%u.sock",owner);
    struct stat sb;
    if (len<=0 || (size_t)len>=sizeof(addr.sun_path) ||
        lstat(addr.sun_path,&sb) || !S_ISSOCK(sb.st_mode) ||
        sb.st_uid!=geteuid() || (sb.st_mode&077)) return;
    char expected[48];
    snprintf(expected,sizeof(expected),"%u %llu\n",pid,when);
    if (!duplex_record(CONTROL_DIR "/physical-wake",wake,sizeof(wake)) ||
        strcmp(wake,expected) || !access(DOUBAO_MUTE,F_OK) || errno!=ENOENT) return;
    int fd = socket(AF_UNIX,SOCK_DGRAM,0);
    if (fd>=0) {
        (void)sendto(fd,out,320,MSG_DONTWAIT,(struct sockaddr *)&addr,sizeof(addr));
        close(fd);
    }
}

#ifndef DUPLEX_LOCAL_TEST
typedef int (*duplex_process)(void *,void *,int,void *,int *);
static duplex_process duplex_original;
__attribute__((constructor)) static void duplex_init(void) {
    duplex_original=(duplex_process)dlsym(RTLD_NEXT,"xaudio_wrapper_dnn");
}

int xaudio_wrapper_dnn(void *h,void *in,int n,void *out,int *length) {
    if (!duplex_original) return -1;
    int ret=duplex_original(h,in,n,out,length);
    int saved=errno;
    if (role==1 && !ret && out && length && n==640 && *length==640) {
        /* One metadata-only startup health check. No sample read when idle. */
        static int ready;
        if (!__atomic_load_n(&ready,__ATOMIC_RELAXED) &&
            !__atomic_exchange_n(&ready,1,__ATOMIC_RELAXED))
            note("DOUBAO_DNN ready block=640 mono=320");
        duplex_forward(out);
    }
    errno=saved;
    return ret;
}
#endif
