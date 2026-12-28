/* 将配对结果一次性写入专用目录，拒绝覆盖。只接受两个固定文件。 */
static int publish_private(int dir, const char *file, const char *tmp, const unsigned char *data, size_t len)
{
    if (len < 12 || len > 32768 || data[0]!='{' || memchr(data,0,len)) return 1;
    int f = openat(dir,tmp,O_WRONLY|O_NOFOLLOW|O_CLOEXEC|O_CREAT|O_EXCL,0600);
    if (f<0) return 1;
    int bad = write(f,data,len)!=(ssize_t)len || fsync(f);
    if (close(f)) bad=1;
    if (!bad && linkat(dir,tmp,dir,file,0)) bad=1;
    if (unlinkat(dir,tmp,0)) bad=1;
    if (fsync(dir)) bad=1;
    return bad;
}
static int vault_main(int fd)
{
    if (prctl(PR_SET_PDEATHSIG,SIGKILL)<0 || getppid()<=1) return 60;
    alarm(160);
    umask(077);
#ifdef MUSE_MOCK
    const char *root="test-store";
#else
    const char *root="/data/lx06-muse";
#endif
    int dir=open(root,O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC|O_RDONLY);
    struct stat st;
    if (dir<0 || fstat(dir,&st) || st.st_uid!=0 || (st.st_mode&077) ||
        !fstatat(dir,"pairing.json",&st,AT_SYMLINK_NOFOLLOW) || errno!=ENOENT) return 61;
    unsigned char record[32770];
    for(int i=0;i<2;i++){
        ssize_t n=recv(fd,record,sizeof record,0);
        if(!n) break;
        if(n<2 || n>32769) return 62;
        int bad=1;
        if(record[0]=='I' && i==0 && n<100)
            bad=publish_private(dir,"identity.json",".identity-new",record+1,n-1);
        else if(record[0]=='A' && !fstatat(dir,"identity.json",&st,AT_SYMLINK_NOFOLLOW) &&
            st.st_uid==0 && S_ISREG(st.st_mode) && !(st.st_mode&077))
            bad=publish_private(dir,"pairing.json",".pair-new",record+1,n-1);
        unsigned char kind=record[0];
        explicit_bzero(record,sizeof record);
        if (send(fd,bad?"!":"Y",1,MSG_NOSIGNAL)!=1 || bad) return 63;
        if(kind=='A') {fprintf(stderr,"DEVICE_RECORD_SAVED\n");break;}
    }
    close(dir);
    close(fd);
    return 0;
}
static int run_children(int *ipc)
{
    int pair[2],vault[2];
    if (socketpair(AF_UNIX,SOCK_SEQPACKET,0,pair) || socketpair(AF_UNIX,SOCK_SEQPACKET,0,vault)) return -1;
    pid_t guard=fork();
    if (guard<0) return -1;
    if (!guard) {
        close(pair[0]);close(pair[1]);close(vault[1]);
        _exit(vault_main(vault[0]));
    }
    close(vault[0]);
    pid_t worker=fork();
    if (worker<0) return -1;
    if (!worker) {
        close(pair[0]);
        if (dup2(pair[1],3)!=3 || dup2(vault[1],4)!=4) _exit(3);
        _exit(run_child());
    }
    close(pair[1]);close(vault[1]);
    *ipc=pair[0];
    return worker;
}
