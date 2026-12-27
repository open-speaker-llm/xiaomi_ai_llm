/* Exercise the firmware-side event publisher with a private FIFO. Supply
 * Linux's process start field from a fixture on hosts without procfs. */
#define CONTROL_DIR "."
#define LX06_ROUTE_FIFO "./events.fifo"
#define NATIVE_BUSY_FILE "./busy"
#include "control.h"
#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
static void note(const char *format, ...) { (void)format; }
#include "failure_gate.h"

static int fixture_open(const char *path, int flags) {
    char expected[64];
    snprintf(expected, sizeof(expected), "/proc/%u/stat", (unsigned)getppid());
    return open(!strcmp(path, expected) ? "./process.stat" : path, flags);
}
#define open fixture_open
#include "lx06_route_events.h"
#undef open

int main(int argc, char **argv) {
    assert(argc == 2);
    unsigned owner = (unsigned)getppid();
    char record[128];
    snprintf(record, sizeof(record), "LX06_ROUTE_OWNER_V2 %u 456 deepseek auto\n", owner);
    assert(failure_publish(LX06_ROUTE_OWNER, record));
    snprintf(record, sizeof(record), "%u (client) S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 456\n", owner);
    assert(failure_publish("./process.stat", record));
    int fd = open(LX06_ROUTE_FIFO, O_RDONLY | O_NONBLOCK);
    assert(fd >= 0);
    lx06_route_offer("lamp", "打开客厅灯", 99997);
    assert(access(LX06_ROUTE_PENDING, F_OK) && !lx06_route_reply("lamp", "已打开"));
    lx06_route_offer("test", argv[1], 99999);
    assert(lx06_route_reply("test", "placeholder"));
    assert(!lx06_route_reply("other", "placeholder"));
    lx06_route_offer("test", argv[1], 99999);
    char event[128] = {0};
    assert(read(fd, event, sizeof(event)) == (ssize_t)strlen("route test\n"));
    assert(!strcmp(event, "route test\n"));
    assert(read(fd, event, sizeof(event)) <= 0);
    close(fd);
    /* The parent consumes the real two-line pending record. */
    return 0;
}
