"""本机运行音频通路。只在临时测试副本中替代硬件、路径和系统用户。"""

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from extend import HERE

# 输入由测试进程逐帧驱动。下半区故意使用不同值，检验只转发语音平面。
SOURCE = r"""
int main(void) {
    char wave[640];
    memset(wave+320,11,320);
    char c;
    while (read(0,&c,1)==1) {
        memset(wave,7,320);
        if (c == 'e' || c == 'n') {
            // 200 Hz 播放回声和 500 Hz 独立近端信号。每 10 ms 都是完整周期。
            for (int i=0;i<160;i++) {
                int period = c == 'e' ? 80 : 32;
                int sample = 1000 * (abs(i % period - period / 2) - period / 4);
                wave[i*2]=(char)sample;
                wave[i*2+1]=(char)(sample>>8);
            }
        }
        for (int i=0;i<4;i++) duplex_forward(wave);
        if (write(1,"y",1)!=1) return 2;
    }
    return 0;
}
"""
COMMON = r"""
RUN=./full/run
full_followup_same_wake() { test "$(cat ./physical-wake)" = "$1"; }
full_playback_led_effects() { test "$(cat case)" != no_led; }
full_playback_led_rgb() { echo "ring $1" >> pixels; }
full_playback_led_pixel() { echo "$1 $2" >> pixels; }
full_followup_led_finish() { echo "off $2" >> pixels; rm -f "$RUN/playback-led.active"; }
"""
PLAY = r"""#!/bin/sh
set -eu
if [ ! -e duplex.lease ]; then
    [ -f full/run/playback-led.active ] && [ ! -e busy ] || exit 1
    [ ! -e player_failure ] || exit 1
    : >player_ready
    count=0
    while [ ! -e simulated_poll ]; do
        [ "$count" -lt 300 ] || exit 1
        sleep 0.01
        count=$((count+1))
    done
    cat >waiting.pcm
    [ ! -e duplex.lease ] && [ ! -e busy ] || exit 1
    : >player_finished
    exit 0
fi
read -r pid state extra < duplex.lease
if [ "$state" = pending ]; then
    cat >opening.pcm
    read -r pid state extra < duplex.lease
    [ "$state" = pending ] || exit 1
    [ "$(cat case)" != bad_cue ] || exit 1
    : >cue_ok
else
    cat >/dev/null
fi
"""


def exercise(work, local):
    voice = work / "voice"
    shutil.copytree(voice / "src", local / "src")
    for f in ("Cargo.lock", "Cargo.toml"):
        shutil.copyfile(voice / f, local / f)
    d = work / "device/doubao"
    headers = (d / "test_pcm.c").read_text().split("static void record(")[0]
    headers = headers.replace('"ready"', '"./full/run/ready"').replace(
        '"pending"', '"./route.pending"'
    )
    subprocess.run(
        [
            "cc",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-unused-function",
            "-I",
            d,
            "-x",
            "c",
            "-",
            "-o",
            local / "source",
        ],
        input=headers + SOURCE,
        text=True,
        check=True,
    )
    private = local / "private"
    private.mkdir()
    (private / "identity.json").write_text('{"mac":"020000000001"}')
    (private / "pairing.json").write_text(
        '{"node_id":"gadget-000001","pairing_id":"offline","token_type":"device","api_url_v2":"","noise_host":""}'
    )
    run = local / "full/run"
    run.mkdir(parents=True)
    (run / "ready").write_text(os.environ["DIALOGUE_PAYLOAD"] + "\n")
    runtime = local / "full/runtime"
    runtime.mkdir()
    with tarfile.open(work / "out/persistent/core.tar.xz") as archive:
        for name in ("native_asr_ctl", "native_asr.so"):
            (runtime / name).write_bytes(archive.extractfile(name).read())
    (runtime / "common.sh").write_text(COMMON)
    (local / "silent").write_text("0\n")
    (local / "meminfo").write_text("MemAvailable: 49152 kB\n")
    (local / "player").write_text(PLAY)
    (local / "player").chmod(0o700)
    for name in (
        "main.rs",
        "speaker.rs",
        "speaker/duplex_audio.rs",
        "speaker/muse_led.sh",
        "speaker/wake_led.sh",
    ):
        p = local / "src" / name
        code = p.read_text()
        for src, dst in (
            ("/tmp/native_followup", "."),
            ("/tmp/native_first_busy", "./busy"),
            ("/tmp/mipns/mute", "./mute"),
            ("/tmp/lx06-full", "./full"),
            ("/tmp/silent.flag", "./silent"),
            ("/data/lx06-muse", "./private"),
            ("/usr/bin/aplay", "./player"),
            ("/proc/meminfo", "./meminfo"),
            (".uid() != 0", f".uid() != {os.geteuid()}"),
            (".uid() == 0", f".uid() == {os.geteuid()}"),
        ):
            code = code.replace(src, dst)
        p.write_text(code)
    module = local / "src/speaker/duplex_audio.rs"
    with module.open("a") as f:
        f.write('\n#[cfg(test)] mod fixture { include!("fixture.rs"); }\n')
    shutil.copyfile(HERE / "fixture.rs", module.parent / "fixture.rs")
    r = subprocess.run(
        [
            "cargo",
            "test",
            "--locked",
            "--offline",
            "speaker::duplex_audio::fixture::local_audio_path",
            "--",
            "--exact",
            "--nocapture",
        ],
        cwd=local,
        check=True,
        timeout=90,
        stdout=subprocess.PIPE,
        text=True,
    )
    print(r.stdout)
    if (r.stdout.count("LOCAL_AUDIO_OK ") != 8
            or "ORANGE_WAIT_NO_CAPTURE_OK" not in r.stdout
            or "LOCAL_WAIT_CUE_NO_CAPTURE_OK" not in r.stdout
            or "WAKE_MAIL_AND_POLL_DURING_CUE_OK" not in r.stdout
            or "WAKE_CANCEL_BOTH_OK" not in r.stdout
            or "MUSE_GREETING_BEFORE_CAPTURE_OK" not in r.stdout
            or "ECHO_CONVERGE_AND_INTERRUPT_OK" not in r.stdout
            or "ECHO_REFERENCE_REJECTED_NEAR_ACCEPTED" not in r.stdout):
        raise ValueError("音频集成测试未全部执行")
    print("LX06_MUSE_AUDIO_LOOP_OK")


if __name__ == "__main__":
    os.umask(0o077)
    w = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(dir=w) as temp:
        exercise(w, Path(temp))
