"""用合成 ASR 文本、真实 C 事件队列、shell 调度和本地空程序检验入口。"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

YES = [
    "打开Muse",
    "小爱同学，打开 Muse。",
    "小爱同学, 呼叫 MUSE！",
    "打开缪斯",
    "呼叫 缪斯",
    "打开 muse",
    "打开 MuSe",
]
NO = [
    "Muse",
    "缪斯",
    "打开慕斯",
    "不要打开 Muse",
    "打开 Museum",
    "介绍一下 Muse",
    "Muse 是什么",
    "打开 Muse 吗",
    "打开 Muse？",
    "打开 Muse 再关灯",
    "小爱同学，打开 Muse，三加五",
    "呼叫 Muse 电话",
    "帮我打开 Muse",
    "退出 Muse",
    "打开客厅灯",
    "今天的天气",
    "呼叫豆包",
]


def check(stage, ctl):
    for command in YES + NO:
        label = subprocess.check_output(
            [ctl, "route-intent", "deepseek", "auto"], input=command, text=True
        ).strip()
        if (label == "muse") != (command in YES):
            raise AssertionError((command, label))
    client = (stage / "device/native_first_client.sh").read_text()
    handler = client[
        client.index("lx06_doubao_turn() {") : client.index("lx06_route_loop() {")
    ]
    for src, dst in [
        ("/tmp/native_followup/", "./"),
        ("/proc/uptime", "./uptime"),
        ("/data/lx06-route/", "./"),
        ("/data/lx06-muse", "."),
        ("/tmp/native_first_busy", "./busy"),
        ("/tmp/mipns/mute", "./mute"),
    ]:
        handler = handler.replace(src, dst)
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        # 不假定原系统怎样回答。只检查它不会收到 Muse 的专用事件。
        fixture = Path("route/test_event.c").read_text()
        anchor = '    assert(lx06_route_reply("test", "placeholder"));'
        assert fixture.count(anchor) == 1
        disabled = r"""
    if (getenv("EXPECT_DISABLED")) {
        assert(!muse_enabled());
        int p = open(LX06_ROUTE_PENDING,O_RDONLY);
        if (p >= 0) {
            char head[14] = {0};
            assert(read(p,head,13)==13 && strcmp(head,"LX06_MUSE_V1 "));
            close(p);
            assert(!unlink(LX06_ROUTE_PENDING));
        } else assert(errno==ENOENT);
        close(fd);
        return 0;
    }
"""
        (base / "event.c").write_text(fixture.replace(anchor, disabled + anchor))
        subprocess.run(
            [
                "cc",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-unused-function",
                "-I",
                stage / "device/native_asr",
                '-DMUSE_DIALOGUE_FLAG="./dialogue.enabled"',
                base / "event.c",
                "-lpthread",
                "-o",
                base / "publish",
            ],
            check=True,
        )
        os.mkfifo(base / "events.fifo", 0o600)
        fake = base / "lx06-muse-dialogue"
        fake.write_text("""#!/bin/sh
test "$1" = dialogue && test "$LX06_MUSE_WAKE" = "11 99200" && test "$LX06_MUSE_EVENT" = "$PPID test 99999" || exit 2
echo muse >>calls
""")
        fake.chmod(0o700)
        exercise = r"""
set -eu
umask 077
LOG_FILE=./log
FOLLOWUP_ENABLED=1
LX06_MUSE_SHA=verified
NATIVE_ASR_CTL=ctl
ctl(){ echo 100000; }
pidof(){ echo 11; }
lx06_full_file(){ test -f "$1"; }
lx06_full_dir(){ test -d "$1"; }
lx06_full_digest(){ echo verified; }
log(){ :; }
lx06_route_followup(){ echo normal >>calls; }
send_event(){
    printf '%s %s test %s\n%s\n' "$1" "$$" "$2" "$3" >route.pending
    lx06_route_handle test
    lx06_route_handle test
    test ! -e route.pending
}
echo '11 99200' >physical-wake
echo '100.00 0' >uptime
send_event LX06_MUSE_V1 99999 muse
EXPECT_DISABLED=1 ./publish '打开 Muse'
echo wrong >dialogue.enabled
EXPECT_DISABLED=1 ./publish '打开 Muse'
echo LX06_MUSE_DIALOGUE_V1 >dialogue.enabled
chmod 0644 dialogue.enabled
EXPECT_DISABLED=1 ./publish '打开 Muse'
chmod 0600 dialogue.enabled
mv dialogue.enabled flag
ln -s flag dialogue.enabled
EXPECT_DISABLED=1 ./publish '打开 Muse'
unlink dialogue.enabled
mv flag dialogue.enabled
for cmd in '小爱同学，打开 Muse。' '打开缪斯';do
    ./publish "$cmd"
    lx06_route_handle test
    lx06_route_handle test
    test ! -e route.pending
done
send_event LX06_ROUTE_V1 99999 muse
send_event LX06_MUSE_V1 99999 wrong
send_event LX06_MUSE_V1 95000 muse
for f in mute busy duplex.lease; do
    touch "$f"; send_event LX06_MUSE_V1 99999 muse; rm "$f"
done
echo "11 79900" >physical-wake
send_event LX06_MUSE_V1 99999 muse
echo "11 99200" >physical-wake
LX06_MUSE_SHA=wrong
send_event LX06_MUSE_V1 99999 muse
"""
        subprocess.run(
            ["/bin/sh", "-c", handler + "\n" + exercise],
            cwd=base,
            check=True,
            timeout=8,
        )
        assert (base / "calls").read_text().splitlines() == ["muse", "muse", "normal"]
    print(f"LX06_MUSE_ROUTE_OK yes={len(YES)} no={len(NO)} disabled=4")


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
