/* Own one client process group, including its curl/TTS/player children. Native
 * Xiaomi services are launched separately and never enter this group. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "../endpoint_probe/native_parent.h"
#ifndef CLIENT_GRACE_MS
#define CLIENT_GRACE_MS 10000
#endif
static volatile sig_atomic_t stopping;
static void stop(int sig) { (void)sig; stopping=1; }
static unsigned long long clock_ms(void) {
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t))return 0;
    return (unsigned long long)t.tv_sec*1000+t.tv_nsec/1000000;
}
/* Observe without reaping: keep the group leader PID reserved until all signals
 * have been sent, so an unrelated reused PID cannot become our target. */
static int exited(pid_t child) {
    siginfo_t info={0};
    if(waitid(P_PID,(id_t)child,&info,WEXITED|WNOHANG|WNOWAIT))return errno==EINTR?0:-1;
    return info.si_pid==child;
}
int main(int argc,char **argv) {
    if(argc<2)return 2;
    signal(SIGTERM,stop);signal(SIGINT,stop);signal(SIGHUP,stop);
    if(!native_bind_parent(getppid()))return 2;
    int ready[2];if(pipe(ready))return 2;
    if(fcntl(ready[0],F_SETFD,FD_CLOEXEC) || fcntl(ready[1],F_SETFD,FD_CLOEXEC))return 2;
    pid_t owner=getpid(),child=fork();if(child<0)return 2;
    if(!child){
        close(ready[0]);signal(SIGTERM,SIG_DFL);signal(SIGINT,SIG_DFL);signal(SIGHUP,SIG_DFL);
        if(setsid()<0 || !native_bind_parent(owner))_exit(126);
        if(write(ready[1],"R",1)!=1)_exit(126);
        close(ready[1]);execvp(argv[1],argv+1);_exit(127);
    }
    close(ready[1]);char result=0;ssize_t got;
    do{got=read(ready[0],&result,1);}while(got<0 && errno==EINTR && !stopping);
    close(ready[0]);int status=0;
    if(got!=1 || result!='R'){
        kill(child,SIGKILL);while(waitpid(child,&status,0)<0 && errno==EINTR){}
        return 1;
    }
    int done=0;
    while(!stopping){done=exited(child);if(done)break;usleep(20000);}
    if(done<0)return 1; /* Unknown ownership: never signal a process group. */
    kill(-child,SIGTERM);
    unsigned long long until=clock_ms()+(done?250:CLIENT_GRACE_MS);
    while(clock_ms()<until){
        if(!done){done=exited(child);if(done<0)return 1;if(done)until=clock_ms()+250;}
        usleep(20000);
    }
    kill(-child,SIGKILL);
    while(waitpid(child,&status,0)<0){if(errno!=EINTR)return 1;}
    return stopping?0:(WIFEXITED(status)?WEXITSTATUS(status):1);
}
