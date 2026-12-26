"""Exercise the staged recognizer and the real shell event loop without any device."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def main(stage, ctl):
    for text, expected in {
        "打开豆包": "doubao", "呼叫豆包": "doubao",
        "小爱同学，打开豆包。": "doubao", "小爱同学, 呼叫 豆包！": "doubao",
        "呼叫 DeepSeek": "listen", "打开客厅灯": "stock",
        "现在几点": "stock", "介绍一下豆包": "open", "今天最新新闻": "web",
        "豆包": None, "打开豆包机": None, "不要打开豆包": None,
        "帮我呼叫豆包": None, "呼叫豆包，打开灯": None, "小爱同学，呼叫豆包电话": None,
    }.items():
        label = subprocess.check_output([ctl, "route-intent", "deepseek", "auto"],
                                        input=text, text=True).strip()
        if label != expected and (expected or label == "doubao"):
            raise AssertionError((text, label, expected))
    client = (stage / "device/native_first_client.sh").read_text()
    handler = client[client.index("lx06_doubao_turn() {"):client.index("lx06_route_loop() {")]
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                        "-I", stage / "device/native_asr", Path(__file__).with_name("test_event.c"),
                        "-lpthread", "-o", base / "publish"], check=True)
        os.mkfifo(base / "events.fifo", 0o600)
        for src, dst in (("/tmp/native_followup/", "./"), ("/proc/uptime", "./uptime"),
                         ("/data/lx06-route/", "./"), ("/data/lx06-doubao", "."),
                         ("/tmp/native_first_busy", "./busy"), ("/tmp/mipns/mute", "./mute")):
            handler = handler.replace(src, dst)
        (base / "voice.key").write_text("offline")
        (base / "uptime").write_text("100.00 0")
        (base / "physical-wake").write_text("11 99200\n")
        fake = base / "doubao-voice"
        fake.write_text('''#!/bin/sh
test "$1" = lx06-duplex && test "$2" = ./voice.key &&
test "$LX06_DOUBAO_WAKE" = "11 99200" || exit 2
echo called >> calls
''')
        fake.chmod(0o700)
        exercise = r'''
set -eu
LOG_FILE=./log
FOLLOWUP_ENABLED=1
LX06_DOUBAO_SHA=verified
NATIVE_ASR_CTL=ctl
ctl() { echo 100000; }
pidof() { echo 11; }
lx06_full_file() { test -f "$1"; }
lx06_full_dir() { test -d "$1"; }
lx06_full_digest() { echo verified; }
log() { :; }
lx06_route_followup() { echo normal >> calls; }
send_event() {
    printf '%s %s test %s\n%s\n' "$1" "$$" "$2" "$3" > route.pending
    lx06_route_handle test
    lx06_route_handle test
    test ! -e route.pending
}
for command in 打开豆包 小爱同学，呼叫豆包。; do
    ./publish "$command"
    lx06_route_handle test
    lx06_route_handle test
    test ! -e route.pending
done
send_event LX06_ROUTE_V1 99999 doubao
send_event LX06_DOUBAO_V1 99999 unexpected
send_event LX06_DOUBAO_V1 95000 doubao
touch mute
send_event LX06_DOUBAO_V1 99999 doubao
rm mute
touch busy
send_event LX06_DOUBAO_V1 99999 doubao
rm busy
echo "11 99999" > physical-wake
send_event LX06_DOUBAO_V1 99998 doubao
echo "11 99200" > physical-wake
LX06_DOUBAO_SHA=wrong
send_event LX06_DOUBAO_V1 99999 doubao
'''
        subprocess.run(["sh", "-c", handler + "\n" + exercise], cwd=base, check=True, timeout=10)
        if (base / "calls").read_text().splitlines() != ["called", "called", "normal"]:
            raise AssertionError("unexpected route or repeated microphone start")
    print("LX06_DOUBAO_ROUTE_OK")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
