"""在本机空目录模拟安装。只使用打包好的菜单、匿名数据和设备命令替身。"""
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build

OUTPUT = None


def unpack(data):
    with tarfile.open(mode="r:", fileobj=io.BytesIO(data)) as items:
        return {item.name: items.extractfile(item).read() for item in items}


def package(name):
    if OUTPUT is None:
        raise unittest.SkipTest("请指定安装包输出目录")
    path = OUTPUT / (build.NAME if name == "full" else "lx06-" + name + ".run")
    data = path.read_bytes()
    size = int(re.search(rb"\nsize=(\d+)\n", data).group(1))
    return path, size, unpack(data[-size:])


# 用真实打包脚本解析模拟的 /proc/meminfo、df（包括设备名换行），不读取宿主机余量。
DISK = r"""
df() {
    case "$2" in
        /tmp) blocks=$test_tmp ;;
        /data) blocks=$test_data ;;
        *) return 1 ;;
    esac
    [ "$blocks" != error ] || return 1
    printf 'Filesystem 1K-blocks Used Available Use%% Mounted on\ntestvolume\n 100000 5000 %s 5%% %s\n' "$blocks" "$2"
}
"""


def mock_resources(data):
    return DISK + data.decode().replace("/proc/meminfo", "./meminfo")


class Preflight(unittest.TestCase):
    def probe(self, mem, tmp=50000, data=10000, stage=None, code=0):
        with tempfile.TemporaryDirectory() as d:
            info = Path(d, "meminfo")
            info.write_text(f"MemAvailable: {mem} kB\n")
            command = ["sh", "-c", mock_resources((OUTPUT / build.PROBE).read_bytes()), "probe"]
            if stage:
                command.append(stage)
            result = subprocess.run(command, cwd=d, capture_output=True, text=True, timeout=5,
                                    env={"test_tmp": str(tmp), "test_data": str(data)})
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            self.assertEqual(list(Path(d).iterdir()), [info])
            return result.stdout + result.stderr

    def test_upload_boundaries(self):
        def cost(name):
            return ((OUTPUT / name).stat().st_size + 4095) // 4096 * 4 + 1024

        full, pair = cost(build.NAME), cost("lx06-pair.run")
        self.assertIn(build.NAME, self.probe(35000 + full, tmp=23001 + full))
        self.assertIn("建议分步", self.probe(35000 + full - 1))
        self.assertIn("建议分步", self.probe(50000, tmp=23000 + full))
        self.assertIn("建议分步", self.probe(34501 + pair, tmp=23001 + pair))
        self.assertIn("暂缓", self.probe(34500 + pair, code=1))
        self.assertIn("暂缓", self.probe(50000, tmp=23000 + pair, code=1))
        self.assertIn("暂缓", self.probe(50000, data=1023, code=1))
        for stage, minimum in (("base", 35000), ("pair", 34501), ("voice", 26001)):
            name = f"lx06-{stage}.run"
            self.assertIn("可上传 " + name, self.probe(minimum + cost(name), stage=stage))
            self.probe(minimum + cost(name) - 1, stage=stage, code=1)

    def test_unknown_resources(self):
        for value in ("", "-1", "50000x", "50000 kB\nMemAvailable: 60000"):
            self.assertIn("无法确认", self.probe(value, code=2))
        self.probe(50000, tmp="error", code=2)
        self.probe(50000, data="unknown", code=2)
        self.probe(50000, stage="invalid", code=2)


class Archive(unittest.TestCase):
    def test_layout(self):
        path, size, parts = package("full")
        self.assertEqual(set(parts), {"base.tar", "keys", "voice.tar", "pair.tar", "tasks.tar"})
        self.assertEqual(path.read_bytes(), build.wrap(parts))
        self.assertLess(size, 13 * 1024 * 1024)
        self.assertLess(len(parts["tasks.tar"]), 256 * 1024)
        tasks = unpack(parts["tasks.tar"])
        self.assertEqual(tasks["input"][18:20], b"\xb7\x00")
        for name, data in tasks.items():
            if name != "input":
                self.assertEqual(build.shell(data), data)
        self.assertEqual(set(unpack(parts["pair.tar"])), {"radio", "probe.tgz"})
        self.assertEqual(set(unpack(parts["voice.tar"])), {"boot.before", "boot.voice", "voice.sh", "voice.tar.xz"})
        self.assertEqual(build.sha(parts["keys"]), build.kit.KEY_PIN)
        self.assertIn(build.sha(parts["voice.tar"]).encode(), tasks["voice-stage.sh"])
        self.assertIn(build.sha(parts["pair.tar"]).encode(), tasks["pair-off.sh"])
        self.assertIn(build.sha(parts["base.tar"]).encode(), tasks["stage.sh"])
        self.assertIn(b"disabled", tasks["gateway.sh"])
        self.assertNotIn(b"GATEWAY_ACTIVE", tasks["gateway.sh"])
        for profile, names in (("base", ["base.tar"]), ("pair", ["pair.tar"]),
                               ("voice", ["keys", "voice.tar"]), ("manage", [])):
            small, _, subset = package(profile)
            self.assertEqual(subset, {k: parts[k] for k in ["tasks.tar", *names]})
            self.assertEqual(small.read_bytes(), build.wrap(subset, profile))

    def test_device_inventory_and_key_writes(self):
        # 回放打包后的检查与写入逻辑。重映射持久目录，原厂程序和服务均由替身应答。
        _, _, parts = package("full")
        template = unpack(parts["tasks.tar"])["device.sh"].decode()
        self.assertNotIn("/data/lx06-maintenance", template)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            data = root / "data"
            data.mkdir(0o700)
            (data / "lx06-doubao").mkdir(0o700)
            (root / "mounts").write_text("/dev/mtdblock4 / squashfs ro 0 0\n")
            with tarfile.open(fileobj=io.BytesIO(parts["base.tar"])) as base:
                for m in base:
                    self.assertTrue(m.isfile() and re.fullmatch(r"lx06-[a-z]+/[a-z0-9.-]+",m.name))
                    f = data / m.name
                    f.parent.mkdir(mode=0o700, exist_ok=True)
                    f.write_bytes(base.extractfile(m).read())
                    f.chmod(m.mode)
            mocks = r"""
id() { echo 0; }
micocfg_model() { echo LX06; }
fw_env() { if [ "$2" = board_id ]; then echo 3; else echo boot0; fi; }
uci() { echo 1.94.14; }
flock() { :; }
sync() { :; }
pidof() { return 1; }
ls() { command ls "$@" | awk '{sub(/[@+]$/, "", $1); $3=0; $4=0; print}'; }
sha256sum() { shasum -a 256 "$@"; }
sh() {
    case "$2" in
      status) test -f ready && echo FULL_READY ;;
      start) touch ready ;;
      *) return 1 ;;
    esac
}
"""
            template = template.replace("/tmp/", "./tmp/").replace("/data/", str(data) + "/")
            template = template.replace("/proc/mounts", "./mounts")
            def device(action, stdin=b"", good=True):
                r = subprocess.run(["sh", "-c", mocks + template, "device", action], cwd=root,
                                   input=stdin, capture_output=True, timeout=8)
                self.assertEqual(r.returncode == 0, good, (action, r.returncode, r.stderr))
                return r.stdout.strip()
            self.assertEqual(device("inspect"), b"BASE NONE NONE EMPTY DEEPSEEK")
            device("DEEPSEEK", good=False)
            key = data / "lx06-full/api_key"
            self.assertFalse(key.exists())
            device("DEEPSEEK", b"dummy-deepseek\n")
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            device("DEEPSEEK", b"do-not-replace\n", False)
            self.assertEqual(key.read_bytes(), b"dummy-deepseek\n")
            self.assertEqual(device("inspect"), b"BASE NONE NONE EMPTY DOUBAO")
            device("DOUBAO", b"dummy-doubao\n")
            self.assertTrue(device("inspect").endswith(b" START"))
            device("START")
            self.assertTrue(device("inspect").endswith(b" READY"))
            (data / "lx06-voice/boot.sh").write_bytes(b"mismatch")
            device("inspect", good=False)

    def test_header_corruption_and_no_tty(self):
        path, _, _ = package("full")
        raw = path.read_bytes()
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "test.run")
            for bad in (raw[:-100], raw[:-1] + b"X", raw + b"X"):
                f.write_bytes(bad)
                r = subprocess.run(["sh", str(f), "--check"], capture_output=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn(b"LX06_PAYLOAD_OK", r.stdout)
        r = subprocess.run(["sh", str(path)], input=b"2\n", capture_output=True)
        self.assertNotEqual(r.returncode, 0)

    def test_header_expands_only_tasks(self):
        path, size, parts = package("full")
        raw = path.read_bytes()
        header = raw[:-size].decode()
        # 在副本中替换机型检查和交互入口。实际执行长度、摘要、流式解包与退出清理。
        first = header.index('[ "$#" = 0 ]')
        last = header.index('work=$(mktemp')
        header = header[:first] + header[last:].replace("/tmp/lx06-setup", "./lx06-setup")
        header = header[:header.index("sh ./assistant.sh")] + """
test -x ./input && test -s ./assistant.sh && test ! -e pair.tar && echo ONLY_TASKS
cd ..
exit 0
"""
        header = header.replace(f"{len(raw):12d}", f"{len(header.encode())+size:12d}")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "test.run")
            f.write_bytes(header.encode() + raw[-size:])
            r = subprocess.run(["sh", str(f)], cwd=d, capture_output=True, timeout=10)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(b"ONLY_TASKS", r.stdout)
            self.assertEqual(list(Path(d).iterdir()), [f])


MOCK = r"""
set -eu
op=$(basename "$0" .sh)
echo "$op $*" >> calls
set -- "$@" unused
state() { cat state; }
save() { echo "$*" > state; }
[ "$op" != "$fail" ] || exit 25
take() { [ "$(wc -c | awk '{print $1}')" = "$1" ]; }
case "$op" in
  device) case "$1" in
      inspect) state ;;
      DEEPSEEK) take 5; save BASE NONE NONE EMPTY DOUBAO ;;
      DOUBAO) take 5; save BASE NONE NONE EMPTY START ;;
      START) save BASE NONE NONE EMPTY READY ;;
      *) exit 55 ;;
    esac ;;
  stage) take "$base_bytes"; save BASE NONE NONE EMPTY DEEPSEEK ;;
  input) echo test ;;
  gateway)
    if [ "$fail" = drop ]; then echo 'MemAvailable: 34000 kB' > meminfo; fi
    echo "$gateway" ;;
  sdk-save) take 5; save BASE NONE NONE TOKEN READY ;;
  pair-off|pair-pause)
    take "$pair_bytes"
    if [ "$fail" = dip ]; then
        echo 'MemAvailable: 18000 kB' > meminfo
        sleep 2
        echo 'MemAvailable: 36000 kB' > meminfo
    fi
    save BASE NONE NONE BOUND READY ;;
  key-save) take "$key_bytes"; save BASE NONE PRESENT BOUND READY ;;
  keys-install) save KEYS NONE PRESENT BOUND READY ;;
  keys-status) echo STANDBY_RUNNING; echo WAITING_FOR_KEYS ;;
  voice-stage) take "$voice_bytes"; save KEYS STAGED PRESENT BOUND READY ;;
  voice-verify) echo '1 EXPANSION_VERIFIED' ;;
  voice-status) case "$(state)" in
      VOICE*) echo VOICE_AUTO_ENABLED; echo '1 VOICE_STANDBY_READY' ;;
      *) echo ORIGINAL_BOOT; echo FULL_READY ;;
    esac ;;
  voice-install) save VOICE STAGED PRESENT BOUND READY; echo 'JOB 9999999 /tmp/lx06-voice-change.abc123' ;;
  voice-rollback|voice-recover) save KEYS STAGED PRESENT BOUND READY; echo 'JOB 9999999 /tmp/lx06-voice-change.abc123' ;;
  mail-save) take 5; touch mail; echo MAIL_CONFIGURED_NO_MESSAGE ;;
  mail-remove) rm mail ;;
  uninstall-check) echo SAFE_TO_REMOVE ;;
  uninstall) rm -f mail; save BASE NONE NONE BOUND READY; echo PROGRAM_REMOVED_PAIRING_RETAINED ;;
  mail-check|sdk-check|keys-check|keys-remove|keys-enable) : ;;
  *) exit 56 ;;
esac
"""

class Flow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)
        _, _, parts = package("full")
        self.sizes = {k + "_bytes": str(len(parts[v])) for k, v in
                      (("base","base.tar"), ("pair","pair.tar"), ("voice","voice.tar"), ("key","keys"))}
        for name, data in unpack(parts["tasks.tar"]).items():
            f = self.d / name
            if name == "assistant.sh":
                f.write_bytes(data)
            elif name == "resources.sh":
                f.write_text(mock_resources(data))
            else:
                f.write_text("#!/bin/sh\n" + MOCK)
            f.chmod(0o700)
        self.state = self.d / "state"
        self.calls = self.d / "calls"
        self.state.write_text("NEW NONE NONE EMPTY NONE\n")

    def run_menu(self, answers, success=True, profile="full", gateway="disabled", mem=50000, fail="",
                 tmp=50000, data=10000):
        (self.d / ".sampling-done").unlink(missing_ok=True)
        self.calls.write_text("")
        path, size, _ = package(profile)
        (self.d / "meminfo").write_text(f"MemAvailable: {mem} kB\n")
        env = dict(self.sizes, PATH="/bin:/usr/bin:/sbin:/usr/sbin", gateway=gateway, fail=fail,
                   test_tmp=str(tmp), test_data=str(data))
        result = subprocess.run(["sh", "./assistant.sh", str(path), str(size), profile],
                                cwd=self.d, input=answers + "\n", text=True,
                                env=env, capture_output=True, timeout=15)
        self.assertEqual(result.returncode == 0, success, (result.stderr, result.stdout[-300:]))
        self.output = result.stdout + result.stderr
        return self.calls.read_text()

    def test_reject_before_changes(self):
        for params in ({"mem": 34999}, {"tmp": 23000}, {"data": 3000}, {"mem": "invalid"}):
            calls = self.run_menu("2\nBASE", False, **params)
            self.assertNotIn("stage", calls)
            self.assertNotIn("input", calls)
        self.state.write_text("BASE NONE NONE EMPTY READY\n")
        for params in ({"mem": 34500}, {"tmp": 23000}, {"data": 1023}):
            calls = self.run_menu("2\nREADY\nSDK", False, profile="pair", **params)
            self.assertNotIn("sdk-", calls)
            self.assertNotIn("gateway", calls)
        self.state.write_text("BASE NONE NONE BOUND READY\n")
        for params in ({"mem": 26000}, {"tmp": 12000}, {"data": 4608}):
            calls = self.run_menu("2\nREADY\nINSTALL", False, profile="voice", **params)
            self.assertNotIn("key-save", calls)
        self.assertIn("device inspect", self.run_menu("1", mem=12000))
        self.assertIn("MemAvailable 12000", self.output)
        self.state.write_text("KEYS STAGED PRESENT BOUND READY\n")
        self.assertIn("voice-recover", self.run_menu("7\nRECOVER", profile="manage", mem=24000))

    def test_after_confirmation_and_sampling(self):
        self.state.write_text("BASE NONE NONE TOKEN READY\n")
        answers = "2\nREADY\nPAIR"
        calls = self.run_menu(answers, False, fail="drop", mem=34501, tmp=23001)
        self.assertIn("gateway", calls)
        self.assertNotIn("pair-off", calls)
        self.assertIn("安装期间采样", self.output)
        self.assertIn("pair-off", self.run_menu(answers, profile="pair", fail="dip", mem=34501, tmp=23001))
        self.assertIn("最低 MemAvailable 18000 KiB", self.output)

    def test_new_and_restore(self):
        calls = self.run_menu("2\nBASE\nKEY\nKEY\nSTART\nREADY\nSDK\nPAIR\nINSTALL")
        self.assertIn("pair-off", calls)
        self.assertNotIn("pair-pause", calls)
        self.assertNotIn("mail-save", calls)
        self.assertTrue(self.state.read_text().startswith("VOICE "))
        self.assertNotIn("voice-install", self.run_menu("2"))
        self.assertIn("voice-rollback", self.run_menu("5\nBACK"))
        calls = self.run_menu("2\nINSTALL", profile="manage")
        self.assertIn("voice-install", calls)
        self.assertNotIn("voice-stage", calls)
        self.assertNotIn("pair-", calls)
        self.run_menu("3\nMAIL")
        self.assertTrue((self.d / "mail").exists())
        self.run_menu("4\nCLEAR")
        self.assertFalse((self.d / "mail").exists())
        self.run_menu("3\nMAIL")
        self.run_menu("6\nREMOVE")
        self.assertFalse((self.d / "mail").exists())
        self.assertEqual(self.state.read_text().strip(), "BASE NONE NONE BOUND READY")

    def test_small_packages(self):
        self.run_menu("2\nBASE\nKEY\nKEY\nSTART", profile="base")
        self.assertTrue(self.state.read_text().startswith("BASE "))
        calls = self.run_menu("2\nREADY\nSDK\nPAUSE", profile="pair", gateway="active")
        self.assertIn("pair-pause", calls)
        self.assertNotIn("pair-off", calls)
        self.run_menu("2\nREADY\nINSTALL", profile="voice")
        self.assertTrue(self.state.read_text().startswith("VOICE "))
        self.assertNotIn("pair-", self.run_menu("1", profile="manage"))

    def test_confirmation_and_reject(self):
        self.assertEqual(self.run_menu(""), "")
        self.assertNotIn("stage", self.run_menu("2\n"))
        self.state.write_text("BASE NONE NONE TOKEN READY\n")
        for gateway, word, ok in (("unknown", "PAIR", False), ("active", "PAIR", True),
                                  ("disabled", "PAUSE", True)):
            calls = self.run_menu("2\nREADY\n" + word, ok, gateway=gateway)
            self.assertNotIn("pair-", calls)
        self.assertNotIn("pair-", self.run_menu("2\nREADY\nPAIR", False, mem=28000))
        self.assertNotIn("key-save", self.run_menu("2\nREADY\nPAIR\nINSTALL", False, fail="pair-off"))
        self.assertNotIn("voice-install", self.run_menu("2\nREADY\nPAIR\nINSTALL", False, fail="voice-verify"))
        self.assertIn("voice-recover", self.run_menu("7\nRECOVER"))
        self.state.write_text("VOICE STAGED PRESENT BOUND READY\n")
        self.assertNotIn("voice-rollback", self.run_menu("6\nREMOVE", False, fail="uninstall-check"))


if __name__ == "__main__":
    OUTPUT = Path(sys.argv.pop(1)).resolve()
    unittest.main(verbosity=2)
