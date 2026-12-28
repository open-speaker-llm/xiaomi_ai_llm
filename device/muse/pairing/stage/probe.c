#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <poll.h>
#include <errno.h>
#include <time.h>
#include <grp.h>
#include <unistd.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <bluetooth/bluetooth.h>
#include <bluetooth/l2cap.h>
#include <bluetooth/uuid.h>
#include <bluetooth/hci.h>
#include "src/shared/mainloop.h"
#include "src/shared/timeout.h"
#include "src/shared/att.h"
#include "src/shared/queue.h"
#include "src/shared/gatt-db.h"
#include "src/shared/gatt-server.h"
#include "mg_link_setup.h"

#include <sys/resource.h>
#include <sys/prctl.h>
#include <sys/stat.h>
struct context {
    struct bt_gatt_server *server;
    char name[30];
    uint16_t tx_handle;
    bool subscribed, armed, stop;
    unsigned rx, tx;
    uint64_t deadline, next_notify;
    uint8_t value[160];
    size_t length;
    int ipc;
};
static unsigned avail(void)
{
    char l[128];
    unsigned n = 0;
    FILE *f = fopen("/proc/meminfo", "r");
    if (!f)
        return 0;
    while (fgets(l, sizeof l, f))
        if (sscanf(l, "MemAvailable: %u kB", &n) == 1)
            break;
    fclose(f);
    return n;
}
static int run_child(void)
{
    struct rlimit as = {64UL << 20, 64UL << 20}, cpu = {8, 9}, files = {32, 32};
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) < 0 || getppid() <= 1)
        return 50;
    int nullfd = open("/dev/null", O_RDONLY);
    if (nullfd < 0 || dup2(nullfd, 0) != 0)
        return 54;
    if (nullfd > 0)
        close(nullfd);
    if (chroot("bundle") || chdir("/") || setgroups(0, NULL) || setgid(32376) || setuid(32376) ||
        getuid() != 32376 || geteuid() != 32376 || getgid() != 32376)
        return 51;
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || prctl(PR_SET_PDEATHSIG, SIGKILL) < 0 ||
        getppid() <= 1)
        return 52;
    if (setrlimit(RLIMIT_AS, &as) || setrlimit(RLIMIT_CPU, &cpu) ||
        setrlimit(RLIMIT_NOFILE, &files))
        return 53;
    for (int i = 5; i < 256; i++)
        close(i);
    alarm(165);
    char *env[] = {"PYTHONHOME=/","SSL_CERT_FILE=/etc/ca.pem","SSL_CERT_DIR=/etc/empty","MUSEGADGET_STATE_DIR=/state",
                   "PYTHONPATH=/lib:/lib/python312.zip",
                   "PYTHONUTF8=1",
                   "PYTHONDONTWRITEBYTECODE=1",
                   "LC_ALL=C",
                   "OPENSSL_CONF=/no-config",
                   "CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1",
                   "HOME=/nonexistent",
                   NULL};
    char *args[] = {"/loader", "--library-path", "/lib", "/python", "-B", "-S", "-P",
                    "-u",      "/lib/probe.py",  NULL};
    execve(args[0], args, env);
    return 55;
}
static uint64_t now_ms(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t))
        _exit(90);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static bool tick(void *p)
{
    struct context *s = p;
    uint64_t now = now_ms();
    if (s->stop || now >= s->deadline || avail()<14336) {
        mainloop_quit();
        return false;
    }
    if (now < s->next_notify)
        return true;
    uint8_t msg[165];
    ssize_t n = recv(s->ipc, msg, sizeof msg, MSG_DONTWAIT);
    if (n < 0 && (errno == EAGAIN || errno == EINTR))
        return true;
    if (n <= 0) {
        mainloop_quit();
        return false;
    }
    switch (msg[0]) {
    case 'P':
        if (!s->subscribed || s->tx >= 240 || n < 2 || n > 161) {
            s->stop = true;
            break;
        }
        if (!bt_gatt_server_send_notification(s->server, s->tx_handle, msg + 1, n - 1, false)) {
            s->stop = true;
            break;
        }
        memcpy(s->value, msg + 1, n - 1);
        s->length = n - 1;
        s->tx++;
        s->next_notify = now + 32;
        fprintf(stderr, "NOTIFY_BYTES=%zd\n", n - 1);
        break;
    case 'I':
        fprintf(stderr, "LINK_GET_DEVICE_INFO\n");
        break;
    case 'H':
        fprintf(stderr, "LINK_CLIENT_HELLO\n");
        s->armed = true;
        break;
    case 'F':
        fprintf(stderr, "AUTH_COMPLETED\n");
        s->deadline=now+1500;
        break;
    case 'X':
        s->deadline=now+600;
        break;
    case 'E':
        fprintf(stderr, "ENCRYPTED_STOP_NO_CONSENT\n");
        s->stop = true;
        break;
    default:
        s->stop = true;
    }
    return true;
}
static void disconnected(int err, void *p)
{
    (void)err;
    (void)p;
    mainloop_quit();
}
static void read_part(struct gatt_db_attribute *a, unsigned id, uint16_t off, const void *src,
                      size_t n)
{
    if (off > n)
        gatt_db_attribute_read_result(a, id, BT_ATT_ERROR_INVALID_OFFSET, NULL, 0);
    else
        gatt_db_attribute_read_result(a, id, 0, (const uint8_t *)src + off, n - off);
}
#define READ_FN(name)                                                                              \
    static void name(struct gatt_db_attribute *a, unsigned id, uint16_t off, uint8_t op,           \
                     struct bt_att *att, void *p)
#define WRITE_FN(name)                                                                             \
    static void name(struct gatt_db_attribute *a, unsigned id, uint16_t off, const uint8_t *v,     \
                     size_t n, uint8_t op, struct bt_att *att, void *p)
READ_FN(read_name)
{
    (void)op;
    (void)att;
    const char *name = ((struct context *)p)->name;
    read_part(a, id, off, name, strlen(name));
}
READ_FN(read_tx)
{
    (void)op;
    (void)att;

    struct context *s = p;
    read_part(a, id, off, s->value, s->length);
}
READ_FN(read_ccc)
{
    (void)op;
    (void)att;
    const uint8_t val[2] = {((struct context *)p)->subscribed, 0};
    read_part(a, id, off, val, 2);
}
WRITE_FN(write_ccc)
{
    (void)att;
    struct context *s = p;
    if (off || n != 2 || v[1] || v[0] > 1 || op != BT_ATT_OP_WRITE_REQ) {
        gatt_db_attribute_write_result(a, id, BT_ATT_ERROR_VALUE_NOT_ALLOWED);
        return;
    }
    s->subscribed = v[0] != 0;
    fprintf(stderr, "NOTIFY=%u\n", s->subscribed ? 1u : 0u);
    gatt_db_attribute_write_result(a, id, 0);
}
WRITE_FN(write_rx)
{
    struct context *s = p;
    uint16_t mtu = bt_att_get_mtu(att);
    if (off || !n || n > 512 || n + 3 > mtu || !s->subscribed || s->rx >= 320 ||
        (op != BT_ATT_OP_WRITE_REQ && op != BT_ATT_OP_WRITE_CMD)) {
        gatt_db_attribute_write_result(a, id, BT_ATT_ERROR_WRITE_NOT_PERMITTED);
        return;
    }
    s->rx++;
    if (s->rx == 1)
        fprintf(stderr, "GATT_MTU=%u\n", (unsigned)mtu);

    uint8_t msg[514] = {(uint8_t)mtu, (uint8_t)(mtu >> 8)};
    memcpy(msg + 2, v, n);
    bool sent = send(s->ipc, msg, n + 2, MSG_DONTWAIT | MSG_NOSIGNAL) == (ssize_t)n + 2;
    if (!sent)
        s->stop = true;
    gatt_db_attribute_write_result(a, id, sent ? 0 : BT_ATT_ERROR_WRITE_NOT_PERMITTED);
}
static bool populate(struct context *s, struct gatt_db *db)
{
    bt_uuid_t uuid;
    bt_uuid16_create(&uuid, 0x1800);
    struct gatt_db_attribute *service = gatt_db_add_service(db, &uuid, true, 3);
    bt_uuid16_create(&uuid, 0x2a00);
    if (!service ||
        !gatt_db_service_add_characteristic(service, &uuid, BT_ATT_PERM_READ,
                                            BT_GATT_CHRC_PROP_READ, read_name, NULL, s) ||
        !gatt_db_service_set_active(service, true))
        return false;
    if (bt_string_to_uuid(&uuid, MGLS_SERVICE_UUID) < 0)
        return false;
    service = gatt_db_add_service(db, &uuid, true, 6);
    if (!service || bt_string_to_uuid(&uuid, MGLS_RX_UUID) < 0 ||
        !gatt_db_service_add_characteristic(
            service, &uuid, BT_ATT_PERM_WRITE,
            BT_GATT_CHRC_PROP_WRITE | BT_GATT_CHRC_PROP_WRITE_WITHOUT_RESP, NULL, write_rx, s))
        return false;
    if (bt_string_to_uuid(&uuid, MGLS_TX_UUID) < 0)
        return false;
    struct gatt_db_attribute *tx = gatt_db_service_add_characteristic(
        service, &uuid, BT_ATT_PERM_READ, BT_GATT_CHRC_PROP_READ | BT_GATT_CHRC_PROP_NOTIFY,
        read_tx, NULL, s);
    if (!tx)
        return false;
    s->tx_handle = gatt_db_attribute_get_handle(tx);
    bt_uuid16_create(&uuid, 0x2902);
    return gatt_db_service_add_descriptor(service, &uuid, BT_ATT_PERM_READ | BT_ATT_PERM_WRITE,
                                          read_ccc, write_ccc, s) &&
           gatt_db_service_set_active(service, true);
}
static int serve(int fd, struct context *s)
{
    mainloop_init();
    struct bt_att *att = bt_att_new(fd, false);
    if (!att || !bt_att_set_close_on_unref(att, true) ||
        !bt_att_register_disconnect(att, disconnected, s, NULL))
        return 32;
    struct gatt_db *db = gatt_db_new();
    if (!db || !populate(s, db))
        return 33;
    s->server = bt_gatt_server_new(db, att, 517, 0);
    if (!s->server || !timeout_add(12, tick, s, NULL))
        return 34;
    int rc = mainloop_run();
    fprintf(stderr, "GATT_DONE rx=%u tx=%u\n", s->rx, s->tx);
    bt_gatt_server_unref(s->server);
    gatt_db_unref(db);
    bt_att_unref(att);
    return rc ? 35 : 0;
}
static int bind_att(void)
{
    int fd = socket(AF_BLUETOOTH, SOCK_SEQPACKET | SOCK_CLOEXEC, BTPROTO_L2CAP);
    if (fd < 0)
        return -1;
    struct sockaddr_l2 addr = {
        .l2_family = AF_BLUETOOTH, .l2_bdaddr_type = BDADDR_LE_PUBLIC, .l2_cid = htobs(BT_ATT_CID)};
    if (bind(fd, (struct sockaddr *)&addr, sizeof addr) < 0 || listen(fd, 1) < 0) {
        close(fd);
        return -1;
    }
    return fd;
}
static int drop_privileges(void)
{
    if (geteuid() != 0)
        return 0;
    return setgroups(0, NULL) || setgid(32376) || setuid(32376) || getuid() != 32376 ||
           geteuid() != 32376;
}
static void print_hex(const uint8_t *v, size_t n)
{
    for (size_t i = 0; i < n; i++)
        printf("%02x", v[i]);
}

/* 测试版本只连接本进程内的虚拟中央设备。 */
#ifdef LOCAL_CHECK
#include "fixture.h"
static int expect_ack(int fd, const void *buf, size_t n, unsigned code)
{
    uint8_t b[520];
    if (send(fd, buf, n, MSG_NOSIGNAL) != (ssize_t)n)
        return 1;
    return recv(fd, b, sizeof b, 0) < 1 || b[0] != code;
}
static int inquiry(int fd, const char *input, const char *label)
{
    uint8_t msg[520] = {0x12, 6, 0, 0xfe, 0, 1}, reply[2050] = {0};
    size_t len = strlen(input), got = 0;
    if (len > 500)
        return 1;
    memcpy(msg + 6, input, len);
    if (expect_ack(fd, msg, len + 6, 0x13))
        return 2;
    for (int i = 0; i < 20; i++) {
        ssize_t n = recv(fd, msg, sizeof msg, 0);
        if (n <= 6 || msg[0] != 0x1b || msg[1] != 8 || msg[2] || msg[3] != 0xfe || msg[4] != i ||
            got + n - 6 >= sizeof reply)
            return 3;
        memcpy(reply + got, msg + 6, n - 6);
        got += n - 6;
        if (i + 1 == msg[5])
            return strstr((char *)reply, label) ? 0 : 4;
    }
    return 5;
}
static int central(int fd)
{
    alarm(9);
    if (expect_ack(fd, "\x02\x05\x02", 3, 3) || expect_ack(fd, "\x12\x09\x00\x01\x00", 5, 0x13))
        return 71;
    if (inquiry(fd, "{\"action\":\"get_device_info\"}", "\"pairing_policy\":\"confirm_app\""))
        return 72;
    if (inquiry(fd, TEST_HELLO, "\"type\":\"pairing_ready\""))
        return 73;
    fprintf(stderr, "GATT_LINUX_LOOPBACK_OK\n");
    return 0;
}
static int run(struct context *s)
{
    int pair[2];
    if (drop_privileges() || socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair))
        return 40;
    pid_t pid = fork();
    if (pid < 0)
        return 41;
    if (!pid) {
        close(pair[0]);
        close(s->ipc);
        _exit(central(pair[1]));
    }
    close(pair[1]);
    s->deadline = now_ms() + 6500;
    int rc = serve(pair[0], s), status = 0;
    if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status))
        return 42;
    return WEXITSTATUS(status) ? WEXITSTATUS(status) : rc;
}
#else
/* 只订阅本机 HCI Command Complete 事件。仅报告设置广播的四种标准命令的状态。 */
static int adv_status_fd(void) {
    int fd=socket(AF_BLUETOOTH,SOCK_RAW|SOCK_CLOEXEC|SOCK_NONBLOCK,BTPROTO_HCI);
    if(fd<0)return -1;
    struct sockaddr_hci sa={.hci_family=AF_BLUETOOTH,.hci_dev=0,.hci_channel=HCI_CHANNEL_RAW};
    struct hci_filter filter={.type_mask=1u<<HCI_EVENT_PKT,.event_mask={1u<<EVT_CMD_COMPLETE,0}};
    if (setsockopt(fd,SOL_HCI,HCI_FILTER,&filter,sizeof filter) || bind(fd,(struct sockaddr*)&sa,sizeof sa)){
        close(fd);
        return -1;
    }
    return fd;
}
static void status_event(int fd) {
    unsigned char r[7]={0};
    if(recv(fd,r,sizeof r,0)!=7 || r[0]!=HCI_EVENT_PKT || r[1]!=EVT_CMD_COMPLETE || r[5]!=0x20)return;
    if(r[4]==6 || r[4]==8 || r[4]==9 || r[4]==10)
        fprintf(stderr,"ADV_RESULT code=%u status=%u\n",r[4],r[6]);
}
static int run(struct context *s)
{
    fprintf(stderr,"WAIT_RADIO name=%s\n", s->name);
    uint64_t deadline=now_ms()+35000;
    while(access("begin",F_OK)){
        if(!access("abort",F_OK))return 0;
        if(avail()<14336 || now_ms()>=deadline)return 60;
        usleep(100000);
    }
    if (access("mesh-stopped",F_OK))return 61;
    int mon=adv_status_fd();
    if (mon<0)fprintf(stderr,"ADV_EVENTS_NONE\n");
    int fd = bind_att();
    if (fd < 0 || drop_privileges())
        return 43;
    /* 官方 Linux 设备只使用 Link 配对服务。 */
    const uint8_t ad[] = {2, 1, 6, 17, 7, MGLS_SERVICE_UUID_LE, 4, 255, 255, 255, 0};
    printf("%s ", s->name);
    print_hex(ad, sizeof ad);
    size_t n = strlen(s->name);
    printf(" %02x09", (unsigned)n + 1);
    print_hex((uint8_t *)s->name, n);
    puts("");
    uint64_t end = now_ms() + 98000;
    unsigned attempt = 0;
    while (now_ms() < end && attempt < 3) {
        if (avail() < 14336 || !access("/tmp/native_followup/duplex.lease", F_OK))
            return 44;
        struct pollfd fds[] = {{.fd = fd, .events = POLLIN}, {.fd = s->ipc, .events = POLLIN}, {.fd=mon,.events=POLLIN}};
        int rc = poll(fds, 3, 250);
        if (rc == 0)
            continue;
        if (rc < 0 || fds[1].revents)
            return 45;
        if (fds[2].revents&POLLIN)status_event(mon);
        if (!(fds[0].revents&POLLIN))continue;
        if (mon>=0){close(mon);mon=-1;}
        int client = accept4(fd, NULL, NULL, SOCK_CLOEXEC);
        if (client < 0)
            return 46;
        fprintf(stderr, "PHONE_CONNECTED attempt=%u\n", ++attempt);
        s->deadline = end;
        pid_t pid = fork();
        if (pid < 0)
            return 47;
        if (!pid) {
            close(fd);
            if (prctl(PR_SET_PDEATHSIG, SIGKILL) < 0 || getppid() <= 1)
                return 48;
            alarm(102);
            int result = serve(client, s);
            _exit(result ? result : ((s->armed || s->rx) ? 100 : 0));
        }
        close(client);
        int status = 0;
        if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status))
            return 49;
        if (WEXITSTATUS(status) == 100)
            break;
        if (WEXITSTATUS(status))
            return WEXITSTATUS(status);
        if (send(s->ipc, "D", 1, MSG_NOSIGNAL) != 1)
            return 50;
    }
    close(fd);
    return 0;
}
#endif
#include "vault.h"
int main(void)
{
    setbuf(stdout, NULL);
    setbuf(stderr, NULL);
    alarm(160);
    if (avail() < 19500)
        return 40;
    int ipc;
    pid_t worker=run_children(&ipc);
    if(worker<0)return 2;
    struct context s = {.ipc = ipc};
    char first[30] = {0};
    int rc = 4;
    struct pollfd poller = {.fd = ipc, .events = POLLIN};
    for (int i = 0; i < 700; i++) {
        if (avail() < 14336)
            break;
        int pr = poll(&poller, 1, 20);
        if (pr == 0)
            continue;
        if (pr < 0)
            break;
        ssize_t n = recv(ipc, first, sizeof first, 0);
        if (n != 17 || memcmp(first, "RMuseGadget", 11))
            break;
        memcpy(s.name, first + 1, 16);
        fprintf(stderr, "LINUX_SDK_READY\n");
        rc = run(&s);
        break;
    }
    close(ipc);
    int status = 0;
    if (waitpid(worker, &status, 0) != worker || !WIFEXITED(status) || WEXITSTATUS(status)) {
        fprintf(stderr, "WORKER_STATUS=%d\n", status);
        if (!rc)
            rc = 5;
    }
    return rc;
}
