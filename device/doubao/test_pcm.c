// Local PCM only. No speaker, credentials, files outside a private test dir.
#define CONTROL_DIR "."
#define DOUBAO_MUTE "mute"
#include "../native_asr/control.h"
#include "lx06_pcm.h"
#include <assert.h>
#include <errno.h>
#include <stdlib.h>
#define NATIVE_BUSY_FILE "busy"
#define DUPLEX_READY "ready"
#define LX06_ROUTE_PENDING "pending"
#define DUPLEX_LOCAL_TEST 1
#include "lx06_duplex.h"

static void record(const char *path,const char *value) {
    int fd=open(path,O_WRONLY|O_CREAT|O_TRUNC,0600);
    assert(fd>=0 && write(fd,value,strlen(value))==(ssize_t)strlen(value));
    close(fd);
}

static void duplex_test(void) {
    int fd=socket(AF_UNIX,SOCK_DGRAM,0);
    unsigned pid=(unsigned)getpid();
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    snprintf(addr.sun_path,sizeof(addr.sun_path),"./duplex-%u.sock",pid);
    assert(fd>=0 && !bind(fd,(struct sockaddr *)&addr,sizeof(addr)));
    char wave[640],got[640],lease[96],wake[48];
    memset(wave,7,320);
    memset(wave+320,11,320);
    for (int i=0;i<=11;i++) {
        assert(!chmod(addr.sun_path,i==3?0644:0600));
        snprintf(lease,sizeof(lease),"%u %u %u 100\n",i==6?0:pid,
                 now_ms()+(i==1?-1:i==9?5000:1500),pid+(i==2));
        snprintf(wake,sizeof(wake),"%u %d\n",pid,i==4?101:100);
        if (!i) {
            duplex_forward(wave);
            assert(recv(fd,got,sizeof(got),MSG_DONTWAIT)<0 && errno==EAGAIN);
            snprintf(lease,sizeof(lease),"%u pending\n",pid);
        }
        record(DUPLEX_LEASE,lease);
        if (i==5) record(DOUBAO_MUTE,"1");
        if (i==6) assert(!unlink(DOUBAO_MUTE));
        if (i==7) assert(!unlink(NATIVE_BUSY_FILE)); else record(NATIVE_BUSY_FILE,"1");
        if (i==10) assert(!unlink(DUPLEX_READY)); else record(DUPLEX_READY,"1");
        record(CONTROL_DIR "/physical-wake",wake);
        record(LX06_ROUTE_PENDING,i==8?"LX06_ROUTE_V1 23 test 1\ndoubao\n":
                                       "LX06_DOUBAO_V1 23 test 1\ndoubao\n");
        duplex_forward(wave);
        int n=(int)recv(fd,got,sizeof(got),MSG_DONTWAIT);
        if(i==11) assert(n==320 && !memcmp(got,wave,320));
        else assert(n<0 && errno==EAGAIN);
    }
    close(fd);
    assert(!unlink(addr.sun_path));
    assert(!unlink(DUPLEX_LEASE));
    assert(!unlink(CONTROL_DIR "/physical-wake"));
    assert(!unlink(DUPLEX_READY));
    assert(!unlink(NATIVE_BUSY_FILE));
    assert(!unlink(LX06_ROUTE_PENDING));
    puts("LX06_DUPLEX_GATE_OK");
}

int main(void) {
    int listener = socket(AF_UNIX, SOCK_DGRAM, 0);
    assert(listener >= 0);
    struct sockaddr_un addr = {.sun_family=AF_UNIX};
    snprintf(addr.sun_path, sizeof(addr.sun_path), "./doubao-%u.sock", (unsigned)getpid());
    assert(!bind(listener,(struct sockaddr *)&addr,sizeof(addr)));
    assert(!chmod(addr.sun_path,0600));
    int fd = open(CONTROL_FILE,O_CREAT|O_EXCL|O_RDWR,0600);
    assert(fd>=0);
    struct control s={.magic=CONTROL_MAGIC,.version=1,.owner=getpid(),.mipns_pid=getpid(),
                      .sequence=1,.phase=BOUND,.deadline=now_ms()+10000};
    char pcm[1920], got[1920];
    memset(pcm,27,sizeof(pcm));
    for (int i=0;i<10;i++) {
        struct control test=s;
        if(i==1) test.phase=NATIVE_HANDOFF;
        if(i==2) test.deadline=now_ms()-1;
        if(i==3) test.mipns_pid++;
        if(i==4) test.phase=RESULT;
        if(i==5) test.owner=0;
        if(i==6) assert(!close(open(DOUBAO_MUTE,O_CREAT|O_EXCL|O_WRONLY,0600)));
        if(i==7) assert(!flock(fd,LOCK_EX));
        if(i==9) test.phase=PREPARED;
        assert(pwrite(fd,&test,sizeof(test),0)==sizeof(test));
        doubao_forward(pcm,i==8?1919:1920);
        int n=(int)recv(listener,got,sizeof(got),MSG_DONTWAIT);
        if(i==0 || i==9) assert(n==1920 && !memcmp(pcm,got,1920));
        else assert(n<0 && errno==EAGAIN);
        if(i==6) assert(!unlink(DOUBAO_MUTE));
        if(i==7) assert(!flock(fd,LOCK_UN));
    }
    close(fd);
    close(listener);
    assert(!unlink(CONTROL_FILE));
    assert(!unlink(addr.sun_path));
    puts("LX06_PCM_GATE_OK");
    duplex_test();
}
