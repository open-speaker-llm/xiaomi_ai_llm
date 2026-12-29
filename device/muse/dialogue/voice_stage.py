"""在测试目录生成独立的语音客户端和校验清单，不写音箱。"""

import hashlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from extend import HERE, change
from prepare import sha


def muse_led(script):
    return script.replace("LX06_DOUBAO_WAKE", "LX06_MUSE_WAKE").replace(
        "DOUBAO_LED", "MUSE_LED"
    )


def test_indicator(work, common, led):
    # 用完整的运行时脚本回放灯环，所有硬件操作都由文件替代。
    mock = work / "led-mock"
    runtime = mock / "device/lx06_full"
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "common.sh").write_bytes(common)
    route = work / "device/doubao/route"
    shutil.copyfile(route / "led.sh", mock / "led.sh")
    (mock / "duplex_led.sh").write_text(led)
    before, after = (route / "test_led.py").read_text().split("step=0")
    replay = (
        before
        + "step=0"
        + muse_led(after).replace("LX06_DUPLEX_LED_OK", "LX06_MUSE_DUPLEX_LED_OK")
    )
    (mock / "replay.py").write_text(replay)
    subprocess.run([sys.executable, mock / "replay.py", mock], check=True, timeout=30)


def stage(work):
    package = work / "out/persistent"
    base = HERE.parent
    dest = work / "voice"
    dest.mkdir(mode=0o700, exist_ok=True)
    for name in ("Cargo.toml", "Cargo.lock", "testwire.py", "build.sh"):
        shutil.copyfile(base / name, dest / name)
    src = dest / "src"
    shutil.copytree(base / "src", src, dirs_exist_ok=True)
    with tarfile.open(package / "core.tar.xz", "r:xz") as archive:
        common = archive.extractfile("common.sh").read()
        digests = {
            n: hashlib.sha256(archive.extractfile(n).read()).hexdigest()
            for n in ("native_asr.so", "native_asr_ctl", "common.sh")
        }
    if digests["native_asr.so"] != (work / "out/adapter.sha256").read_text().strip():
        raise ValueError("转发模块与构建不匹配")
    change(
        src / "main.rs",
        '        Some("check-link") => check_link(),',
        '        Some("dialogue") => speaker::duplex_audio::call(),\n'
        '        Some("mail-setup") => mail::setup(),\n'
        '        Some("mail-check") => mail::check(),\n'
        '        Some("check-link") => check_link(),',
    )
    change(src / "main.rs", "mod resume;", "mod mail;\nmod resume;")
    shutil.copyfile(HERE / "mail.rs", src / "mail.rs")
    change(
        src / "speaker.rs",
        "cd35f78f7d26efe518d80cfa867b69fbca9675206e08699624203172bc1f3097",
        digests["native_asr_ctl"],
    )
    change(
        src / "speaker.rs",
        "710fb49165e9c44e58640704e0e1ab723f54c1d861dd1502a725d8af8fc92058",
        digests["native_asr.so"],
    )
    for target, submodule, source in (
        ("speaker", "duplex_audio", "audio"),
        ("voice", "dialogue", "dialogue"),
    ):
        sub = src / target
        sub.mkdir(exist_ok=True)
        shutil.copyfile(HERE / (source + ".rs"), sub / (submodule + ".rs"))
        with (src / (target + ".rs")).open("a") as out:
            out.write(f"\npub(crate) mod {submodule};\n")
    shutil.copyfile(HERE / "echo.rs", src / "speaker/echo.rs")
    shutil.copyfile(HERE / "wake.rs", src / "speaker/wake.rs")
    shutil.copyfile(HERE / "wake_wait.pcm", src / "speaker/wake_wait.pcm")
    # Muse retains its tested one-byte LED handshake, including for older archives.
    frozen = work / "device/doubao/releases/duplex10-led.sh"
    led = muse_led((frozen if frozen.exists() else work / "device/doubao/route/duplex_led.sh").read_text())
    test_indicator(work, common, led)
    (src / "speaker/muse_led.sh").write_text(led)
    shutil.copyfile(HERE / "wake_led.sh", src / "speaker/wake_led.sh")
    (work / "hash.env").write_text(
        "export DIALOGUE_LED="
        + digests["common.sh"]
        + "\nexport DIALOGUE_PAYLOAD="
        + sha(package / "payload.sha256")
        + "\n"
    )
    shutil.copyfile(HERE / "sim.rs", src / "voice/sim.rs")
    with (src / "voice.rs").open("a") as f:
        f.write("\n#[cfg(test)] mod sim;\n")
    shutil.copyfile(HERE / "turns.py", dest / "turns.py")
    change(
        dest / "testwire.py",
        "        n = 0",
        """        import sys
        if len(sys.argv)>1 and sys.argv[1]=='dialogue':
            from turns import simulate
            assert first['proactive_greeting_enabled'] is True
            simulate(read,emit,event,call_id,sys.argv[2]=='greet')
            return
        n = 0""",
    )


def seal(work):
    out = work / "out"
    p = out / "persistent"
    binary = p / "lx06-muse-dialogue"
    manager = p / "manager.sh"
    if "LX06_MUSE_SHA=" in manager.read_text():
        original = work / "manager.base"
        if sha(original) != (work / "manager.before").read_text().strip():
            raise ValueError("测试入口基线已变化")
        shutil.copyfile(original, manager)
    else:
        shutil.copyfile(manager, work / "manager.base")
        (work / "manager.before").write_text(sha(manager))
    change(
        manager,
        "    LX06_DOUBAO_SHA=",
        f"    LX06_MUSE_SHA={sha(binary)} LX06_DOUBAO_SHA=",
    )
    files = sorted(f for f in p.iterdir() if f.name != "install.sha256")
    (p / "install.sha256").write_text("".join(f"{sha(f)}  {f.name}\n" for f in files))
    all_files = [out / "adapter.sha256", *sorted(p.iterdir())]
    (out / "SHA256SUMS").write_text(
        "".join(f"{sha(f)}  {f.relative_to(out)}\n" for f in all_files)
    )


if __name__ == "__main__":
    {"stage": stage, "seal": seal}[sys.argv[1]](Path(sys.argv[2]))
