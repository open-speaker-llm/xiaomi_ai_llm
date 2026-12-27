/* No microphone, shell commands or networking. Use a private, empty directory. */
#define CONTROL_DIR "."
#define NATIVE_BUSY_FILE "./busy"
#include "control.h"
#include <assert.h>
#include <stdlib.h>
static int role=1;
static const char *sent;
static int fake_system(const char *cmd) { sent=cmd; return 7; }
static FILE *fake_popen(const char *cmd,const char *mode) {
    assert(!strcmp(mode,"r")); sent=cmd; return stdin;
}
#define note(...) ((void)0)
#define dlsym(handle,name) (!strcmp(name,"system") ? (void *)fake_system : (void *)fake_popen)
#define system test_system
#define popen test_popen
#include "lx06_followup_led.h"

static void publish(struct control *s) {
    int fd=open(CONTROL_FILE,O_CREAT|O_TRUNC|O_WRONLY,0600);
    assert(fd>=0 && write(fd,s,sizeof(*s))==sizeof(*s));
    close(fd);
}
int main(void) {
    const char *cmd="ubus -t 1 call led show '{\"L\":1,\"pos\":12}'";
    struct control s={.magic=CONTROL_MAGIC,.version=1,.sequence=17,.owner=(uint32_t)getpid(),
        .mipns_pid=(uint32_t)getpid(),.deadline=now_ms()+8000,.phase=BOUND};
    int fd=open(NATIVE_BUSY_FILE,O_CREAT|O_WRONLY,0600);
    assert(fd>=0);
    close(fd);
    for (int phase=IDLE;phase<=NATIVE_HANDOFF;phase++) {
        int owned=phase>=TRIGGERED && phase<=BOUND;
        s.phase=phase;
        publish(&s);
        sent=NULL;
        assert(test_system(cmd)==(owned ? 0 : 7));
        assert(sent==(owned ? NULL : cmd));
        assert(test_popen(cmd,"r")==stdin && !strcmp(sent,owned ? ":" : cmd));
    }
    s.phase=BOUND;
    publish(&s);
    char command[100];
    for (int pos=-1; pos<=20; pos++) {
        snprintf(command,sizeof(command),"ubus -t 1 call led show '{\"L\":1,\"pos\":%d}'",pos);
        assert(lx06_followup_blue(command)==(pos>=0 && pos<=18));
    }
    const char *other[]={
        "ubus -t 1 call led shut '{\"L\":1}'", "ubus -t 1 call led show '{\"L\":2,\"pos\":12}'",
        "ubus -t 1 call led show '{\"L\":1,\"pos\":12}' &", "/bin/shut_led 1", "ubus call led status"
    };
    assert(!lx06_followup_blue(NULL));
    for (size_t i=0; i<sizeof(other)/sizeof(other[0]); i++)
        assert(test_system(other[i])==7 && sent==other[i]);
    role=2;
    assert(!lx06_followup_blue(cmd));
    role=1;
    s.final_seen=1; publish(&s);
    assert(!lx06_followup_blue(cmd));
    s.final_seen=0; s.deadline=now_ms()-10; publish(&s);
    assert(!lx06_followup_blue(cmd));
    s.deadline=now_ms()+5000; publish(&s);
    assert(!unlink(NATIVE_BUSY_FILE));
    assert(!lx06_followup_blue(cmd));
    assert(!unlink(CONTROL_FILE));
    return 0;
}
