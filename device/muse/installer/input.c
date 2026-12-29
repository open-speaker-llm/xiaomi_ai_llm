// SPDX-License-Identifier: MIT
// 输入来自真实终端。只向管道交付完整数据，命令行和环境变量不携带密钥。
#define _POSIX_C_SOURCE 200809L
#include <ctype.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/resource.h>
#include <termios.h>
#include <unistd.h>

static volatile sig_atomic_t cancelled;
static void cancel(int sig) { cancelled = sig; }

static int field(const char *prompt, char *out, size_t cap) {
    if (cancelled) return 0;
    fprintf(stderr, "%s（隐藏输入，回车确认，空行取消）\n", prompt);
    size_t size = 0;
    for (;;) {
        char c;
        if (cancelled || read(STDIN_FILENO, &c, 1) != 1) return 0;
        if (c == '\n' || c == '\r') break;
        if (size + 1 >= cap || c < 32 || c > 126) return 0;
        out[size++] = c;
    }
    out[size] = 0;
    return size > 0;
}

static int same(const char *prompt, char *s, size_t n) {
    char copy[512];
    return field(prompt, s, n) && field("请重复输入确认", copy, sizeof copy) && !strcmp(s, copy);
}

static int address(const char *s, int muse) {
    const char *at = strchr(s, '@');
    if (!at || at == s || at - s > 64 || !at[1] || strlen(s) > 254 ||
        !strchr(at + 1, '.') || strstr(s, "..") || strstr(s, ".@") ||
        s[0] == '.' || at[1] == '.' || s[strlen(s)-1] == '.') return 0;
    for (const char *p=s; *p; p++) {
        if (p != at && !isalnum((unsigned char)*p) && !strchr(p < at ? "._+-" : ".-", *p))
            return 0;
    }
    return !muse || !strcmp(at, "@muse.ai");
}

static int collect(const char *kind, char *payload, size_t size) {
    char a[512], b[256], key[80];
    if (!strcmp(kind, "mail")) {
        if (!same("已在 Muse 验证的 Gmail 发件地址", a, sizeof a) || !address(a, 0) ||
            !same("你自己的 Muse 收件地址", b, sizeof b) || !address(b, 1) ||
            !field("Google 16 位应用专用密码，勿输入登录密码", key, sizeof key)) return 0;
        size_t j = 0;
        for (size_t i=0; key[i]; i++) {
            if (key[i] == ' ') continue;
            if (!isalnum((unsigned char)key[i])) return 0;
            key[j++] = key[i];
        }
        if (j != 16) return 0;
        key[j] = 0;
        return snprintf(payload, size, "{\"from\":\"%s\",\"to\":\"%s\",\"key\":\"%s\"}", a,b,key);
    }
    if (!strcmp(kind, "sdk")) {
        if (!field("Muse 设备专用 SDK 令牌", a, sizeof a) || strlen(a) != 48 ||
            strncmp(a,"mgst_",5) || !strchr("AEIMQUYcgkosw048",a[47])) return 0;
        for (size_t i=5; i<47; i++)
            if (!isalnum((unsigned char)a[i]) && a[i]!='_' && a[i]!='-') return 0;
        return snprintf(payload, size, "%s", a);
    }
    const char *prompt = !strcmp(kind,"deepseek") ? "DeepSeek API Key" :
        !strcmp(kind,"minimax") ? "MiniMax API Key" :
        !strcmp(kind,"glm") ? "GLM API Key" :
        !strcmp(kind,"kimi") ? "Kimi API Key" :
        !strcmp(kind,"doubao") ? "豆包实时语音 API Key" : NULL;
    if (!prompt || !same(prompt, a, sizeof a) || strlen(a) < 8 || strchr(a,' ')) return 0;
    // 文字模型的密钥会用于请求头。回车仅结束输入。
    if (strcmp(kind, "doubao")) {
        size_t n = strlen(a);
        if (n < 16 || n > 256) return 0;
        for (size_t i = 0; i < n; i++)
            if (!isalnum((unsigned char)a[i]) && !strchr("_.-", a[i])) return 0;
    }
    return snprintf(payload, size, "%s", a);
}

int main(int argc, char **argv) {
    struct stat st;
    struct termios saved, hidden;
    struct rlimit zero = {0,0};
    if (argc != 2 || setrlimit(RLIMIT_CORE,&zero) || !isatty(STDIN_FILENO) ||
        !isatty(STDERR_FILENO) || fstat(STDOUT_FILENO,&st) || !S_ISFIFO(st.st_mode) ||
        tcgetattr(STDIN_FILENO,&saved)) return 1;
    struct sigaction sa = {0};
    sa.sa_handler = cancel;
    sigemptyset(&sa.sa_mask);
    int signals[] = {SIGHUP, SIGINT, SIGTERM, SIGQUIT, SIGTSTP};
    for (unsigned i=0; i<sizeof(signals)/sizeof(*signals); i++)
        if (sigaction(signals[i], &sa, NULL)) return 1;
    hidden = saved;
    hidden.c_lflag &= ~(ECHO | ECHONL);
    if (tcsetattr(STDIN_FILENO,TCSAFLUSH,&hidden)) return 1;
    char payload[768];
    int len = collect(argv[1], payload, sizeof payload);
    int rc;
    do rc=tcsetattr(STDIN_FILENO,TCSAFLUSH,&saved); while (rc && errno==EINTR);
    if (rc || cancelled || len <= 0 || (size_t)len >= sizeof payload) {
        fputs("已取消或输入不一致、格式错误。未交付密钥。\n",stderr);
        return 1;
    }
    return write(STDOUT_FILENO,payload,(size_t)len) == len ? 0 : 1;
}
