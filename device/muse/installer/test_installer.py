"""在本机空目录模拟安装。只使用打包好的菜单、匿名数据和设备命令替身。"""
import io
import time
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
    return (DISK + data.decode().replace("/proc/meminfo", "./meminfo")
            .replace("/proc/mounts", '"${sandbox:-.}/mounts"')
            .replace("[ ! -L /data ]", '[ ! -L "${sandbox:-.}/data" ]')
            .replace("[ ! -L /data/lx06-setup ]", '[ ! -L "${sandbox:-.}/data/lx06-setup" ]'))


class Preflight(unittest.TestCase):
    def probe(self, mem, tmp=50000, data=10000, stage=None, code=0, mounts=""):
        with tempfile.TemporaryDirectory() as d:
            volume = Path(d, "mounts")
            volume.write_text(mounts)
            info = Path(d, "meminfo")
            info.write_text(f"MemAvailable: {mem} kB\n")
            script = mock_resources((OUTPUT / build.PROBE).read_bytes())
            command = ["sh", "-s", "--"]
            if stage:
                command.append(stage)
            result = subprocess.run(command, cwd=d, input=script, capture_output=True, text=True, timeout=5,
                                    env={"test_tmp": str(tmp), "test_data": str(data)})
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            self.assertCountEqual(Path(d).iterdir(), [info, volume])
            return result.stdout + result.stderr

    def test_upload_boundaries(self):
        def cost(name):
            return ((OUTPUT / name).stat().st_size + 4095) // 4096 * 4 + 1024

        full, pair = cost(build.NAME), cost("lx06-pair.run")
        self.assertIn(build.NAME, self.probe(35000 + full, tmp=23001 + full))
        self.assertIn("建议分步", self.probe(35000 + full - 1))
        self.assertIn("建议分步", self.probe(50000, tmp=23000 + full))
        base = 35000 + cost("lx06-base.run")
        ready = 34501 + pair
        self.assertIn("建议分步", self.probe(max(base, ready), tmp=23001 + pair))
        manage = cost("lx06-manage.run")
        direct = 35525 + manage
        self.assertIn("暂缓", self.probe(max(base, min(direct, ready)) - 1, code=1))
        self.assertIn("建议分步", self.probe(max(base, min(direct, ready))))
        self.assertIn("选 8 直传", self.probe(50000, tmp=23000 + pair))
        self.assertIn("暂缓", self.probe(35000 + cost("lx06-base.run") - 1, code=1))
        for stage in ("pair", "direct"):
            self.assertIn("可上传 lx06-manage.run",
                          self.probe(35525 + manage, tmp=23001 + manage, stage=stage))
            self.assertIn("暂缓", self.probe(35524 + manage, tmp=23001 + manage, stage=stage, code=1))
            self.assertIn("暂缓", self.probe(50000, tmp=23000 + manage, stage=stage, code=1))
            self.assertIn("暂缓", self.probe(50000, data=1023, stage=stage, code=1))
        self.assertIn("暂缓", self.probe(50000, data=1023, code=1))
        for stage, minimum in (("base", 35000), ("pair", 34501), ("voice", 26001)):
            name = f"lx06-{stage}.run"
            self.assertIn("可上传 " + name, self.probe(minimum + cost(name), stage=stage))
            if stage == "pair" and direct < ready:
                self.assertIn("选 8 直传", self.probe(minimum + cost(name) - 1, stage=stage))
            else:
                self.probe(minimum + cost(name) - 1, stage=stage, code=1)

    def test_persistent_full_upload(self):
        mounted = "ubi0:data /data ubifs rw,noatime 0 0\n"
        normal = self.probe(50000, data=50000, mounts=mounted)
        self.assertIn("到 /tmp/lx06-setup/", normal)
        self.assertIn("到 /data/lx06-setup/", self.probe(50000, data=50000, stage="single", mounts=mounted))
        self.assertIn("省略 single", self.probe(50000, data=50000, stage="single", code=1))
        required = int(re.search(r"/data (\d+)\n建议上传", normal)[1])
        storage = required + ((OUTPUT / build.NAME).stat().st_size + 4095) // 4096 * 4
        self.assertIn("到 /data/lx06-setup/", self.probe(36024, 24025, storage, mounts=mounted))
        for mem, tmp, data in ((36023, 24025, storage), (36024, 24024, storage),
                               (36024, 24025, storage - 1)):
            self.assertIn("暂缓", self.probe(mem, tmp, data, mounts=mounted, code=1))
        for mem in (39438, 39774):
            self.assertIn("到 /data/lx06-setup/", self.probe(mem, data=storage, mounts=mounted))
            self.assertIn("建议分步", self.probe(mem, data=storage - 1, mounts=mounted))
        for volume in ("", mounted * 2, mounted.replace("rw", "ro"),
                       mounted + "extra /data/lx06-setup tmpfs rw 0 0\n",
                       mounted.replace("ubifs", "tmpfs"), mounted.replace("ubifs", "unknown")):
            self.assertIn("建议分步", self.probe(39438, data=50000, mounts=volume))

    def test_unknown_resources(self):
        for value in ("", "-1", "50000x", "50000 kB\nMemAvailable: 60000"):
            self.assertIn("无法确认", self.probe(value, code=2))
        self.probe(50000, tmp="error", code=2)
        self.probe(50000, data="unknown", code=2)
        self.probe(50000, stage="invalid", code=2)


class Archive(unittest.TestCase):
    def test_release_identity(self):
        label = f"持久安装版 V{build.VERSION} 修订 {build.REVISION}"
        self.assertEqual(build.NAME, f"lx06-multimodel-persistent-v{build.VERSION}.run")
        self.assertIn(label, (OUTPUT / build.PROBE).read_text())
        for profile in ("full", "base", "pair", "voice", "manage"):
            path, _, parts = package(profile)
            self.assertEqual(path.name, build.filename(profile))
            self.assertIn(label, unpack(parts["tasks.tar"])["assistant.sh"].decode())
        for doc in ("QUICKSTART.txt", "README.md"):
            text = (HERE / doc).read_text()
            self.assertIn(label, text)
            self.assertIn(build.NAME, text)
            self.assertIn(Path(build.NAME).stem + "-preview.zip", text)

    def test_layout(self):
        path, size, parts = package("full")
        self.assertEqual(set(parts), {"base.tar", "voice.tar", "pair.tar", "tasks.tar"})
        self.assertEqual(path.read_bytes(), build.wrap(parts, probe_sha=build.sha((OUTPUT / build.PROBE).read_bytes())))
        self.assertLess(size, 5 * 1024 * 1024)
        self.assertLess(len(parts["tasks.tar"]), 384 * 1024)
        tasks = unpack(parts["tasks.tar"])
        self.assertTrue({"input", "session", "stream"}.issubset(tasks))
        for name, data in tasks.items():
            if name in ("input", "session", "stream"):
                self.assertEqual(data[18:20], b"\xb7\x00")
            else:
                self.assertEqual(build.shell(data), data)
        self.assertEqual(set(unpack(parts["pair.tar"])), {"radio", "probe.tgz"})
        self.assertEqual(set(unpack(parts["voice.tar"])), {"boot.before", "boot.voice", "voice.sh", "voice.tar.xz"})
        self.assertFalse(any(n.startswith(("keys-", "key-save")) for n in tasks))
        self.assertNotIn("四键", tasks["assistant.sh"].decode())
        voice = unpack(parts["voice.tar"])
        self.assertEqual(voice["boot.before"], unpack(parts["base.tar"])["lx06-voice/voice-start.sh"])
        for data in [voice["boot.voice"], voice["voice.sh"], tasks["voice-status.sh"]]:
            for obsolete in (b"standby.sh", b"WAITING_FOR_KEYS", b"launch_keys", b"pause_keys"):
                self.assertNotIn(obsolete, data)
        self.assertIn(build.sha(parts["voice.tar"]).encode(), tasks["voice-stage.sh"])
        self.assertIn(build.sha(parts["pair.tar"]).encode(), tasks["pair-off.sh"])
        self.assertIn(build.sha(parts["base.tar"]).encode(), tasks["stage.sh"])
        self.assertIn(b"disabled", tasks["gateway.sh"])
        self.assertNotIn(b"GATEWAY_ACTIVE", tasks["gateway.sh"])
        for profile, names in (("base", ["base.tar"]), ("pair", ["pair.tar"]),
                               ("voice", ["voice.tar"]), ("manage", [])):
            small, _, subset = package(profile)
            self.assertEqual(subset, {k: parts[k] for k in ["tasks.tar", *names]})
            direct = (build.direct_args((OUTPUT / "lx06-pair.run").read_bytes(), parts["pair.tar"])
                      if profile == "manage" else "")
            self.assertEqual(small.read_bytes(), build.wrap(
                subset, profile, probe_sha=build.sha((OUTPUT / build.PROBE).read_bytes()), direct=direct))

    def test_dialogue_binary_is_voice_only(self):
        _, _, parts = package("voice")
        voice = unpack(parts["voice.tar"])
        with tarfile.open(fileobj=io.BytesIO(voice["voice.tar.xz"]), mode="r:xz") as package_files:
            self.assertNotIn("lx06-muse", package_files.getnames())
            binary = package_files.extractfile("lx06-muse-dialogue").read()
        self.assertEqual(build.sha(binary), build.kit.PUBLIC.client)
        for marker in (b"/dev/input/event0", b"WAIT_PHYSICAL_TRIGGER", b"wait-once",
                       b"KEYPAD_OK", b"LOCAL_TRIGGER_OK"):
            self.assertFalse(marker in binary, marker.decode())

    def test_native_payload_only(self):
        path, _, parts = package("pair")
        self.assertLess(path.stat().st_size, 1280 * 1024)
        payload = unpack(parts["pair.tar"])
        with tarfile.open(mode="r:gz", fileobj=io.BytesIO(payload["probe.tgz"])) as archive:
            self.assertEqual(archive.getnames(), ["pair-worker"])
            info = archive.getmember("pair-worker")
            self.assertTrue(info.isfile())
            self.assertEqual(info.mode, 0o755)
            worker = archive.extractfile(info).read()
        for binary in (worker, payload["radio"]):
            self.assertEqual(binary[:6], b"\x7fELF\x02\x01")
            self.assertEqual(binary[18:20], b"\xb7\x00")
        self.assertEqual(build.sha(worker), build.pair.WORKER)
        self.assertNotIn(b"pairing.test", worker)
        for name in ("pair-off.sh", "pair-pause.sh"):
            self.assertIn(build.pair.WORKER.encode(), unpack(parts["tasks.tar"])[name])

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
            self.assertEqual(device("inspect"), b"BASE NONE EMPTY DEEPSEEK")
            device("DEEPSEEK", good=False)
            key = data / "lx06-full/api_key"
            self.assertFalse(key.exists())
            device("DEEPSEEK", b"dummy-deepseek-test\n", False)
            self.assertFalse(key.exists())
            device("DEEPSEEK", b"dummy-deepseek-test")
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            device("DEEPSEEK", b"do-not-replace\n", False)
            self.assertEqual(key.read_bytes(), b"dummy-deepseek-test")
            self.assertEqual(device("inspect"), b"BASE NONE EMPTY DOUBAO")
            device("DOUBAO", b"dummy-doubao\n", False)
            device("DOUBAO", b"dummy-doubao")
            self.assertEqual((data / "lx06-doubao/voice.key").read_bytes(), b"dummy-doubao")
            self.assertTrue(device("inspect").endswith(b" START"))
            device("START")
            self.assertTrue(device("inspect").endswith(b" READY"))
            account = data / "lx06-muse"
            account.mkdir(0o700)
            for name in ("sdk_token", "identity.json", "pairing.json"):
                (account / name).write_bytes(b"synthetic")
                (account / name).chmod(0o600)
            self.assertEqual(device("inspect"), b"BASE NONE BOUND READY")
            for name in ("lx06-muse", "standby.sh", "boot.before-muse", "enabled"):
                (account / name).write_bytes(b"earlier")
                device("inspect", good=False)
                self.assertEqual((account / name).read_bytes(), b"earlier")
                (account / name).unlink()
            voice = unpack(parts["voice.tar"])
            target = data / "lx06-muse-voice-v7"
            target.mkdir(0o700)
            for name, contents in voice.items():
                (target / name).write_bytes(contents)
            self.assertEqual(device("inspect"), b"BASE STAGED BOUND READY")
            (data / "lx06-voice/voice-start.sh").write_bytes(voice["boot.voice"])
            self.assertEqual(device("inspect"), b"VOICE STAGED BOUND READY")
            # 直接执行安装包中的启动资格检查。只替换文件根目录、设备命令和属主。
            # 启动前不应需要按键标记、按键程序或按键设备。仍必须有完整账号和原版程序。
            loader = voice["voice.sh"].decode().replace("/tmp/", "./tmp/").replace("/data/", str(data) + "/")
            def eligible(expected):
                r = subprocess.run(["sh", "-c", mocks + loader, "voice", "eligible"], cwd=root,
                                   capture_output=True, timeout=8)
                self.assertEqual(r.returncode, expected, r.stderr)
            eligible(0)
            (account / "pairing.json").chmod(0o644)
            eligible(1)
            (account / "pairing.json").chmod(0o600)
            (target / "boot.before").write_bytes(b"untrusted")
            eligible(1)
            (target / "boot.before").write_bytes(voice["boot.before"])
            eligible(0)
            self.assertEqual(sorted(f.name for f in account.iterdir()),
                             ["identity.json", "pairing.json", "sdk_token"])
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
        header = header[:header.index(". ./cleanup.sh")] + """
test -x ./input && test -x ./session && test -x ./stream && test -s ./assistant.sh && test ! -e pair.tar && echo ONLY_TASKS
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


def direct_parameters():
    path, size, _ = package("manage")
    header = path.read_bytes()[:-size].decode()
    params = re.search(r'manage (\d{8} \d{8} [a-f0-9]{64}) 7<&-', header)
    return params.group(1).split()


class Stream(unittest.TestCase):
    """本机编译同一接收器。只在临时目录解压，绝不执行包内广播程序或 SSH。"""
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.tools = Path(temp.name).resolve()
        path, _, parts = package("pair")
        cls.raw = path.read_bytes()
        cls.payload = parts["pair.tar"]
        cls.files = unpack(cls.payload)
        build.build_stream(cls.tools, cls.payload, native=True)
        session = unpack(package("manage")[2]["tasks.tar"])["pair-off.sh"].decode()
        start = session.index("# 接收器内置")
        end = session.index("mkdir -p bundle/etc bundle/state")
        cls.script = session[start:end]
        if not end < session.index('cp "$D/sdk_token"') < session.index('"$G" stop'):
            raise AssertionError("传输及网关操作顺序异常")
        if "in.tar" in session or "probe.tgz" in session:
            raise AssertionError("出现临时归档")

    def test_blocks_and_end(self):
        with tempfile.TemporaryDirectory() as d:
            for src, args, code in ((self.payload, [], 0), (self.payload[:-1], [], 18),
                                    (self.payload + b"x", [], 18),
                                    (self.raw[:-1], direct_parameters(), 18),
                                    (self.raw + b"x", direct_parameters(), 18),
                                    (self.raw, ["70000", "0", "0" * 64], 18),
                                    (b"!" + self.payload[1:], [], 18)):
                cmd = ["sh", "-c", 'exec "$@" 3>radio', "check", str(self.tools / "stream"), *args]
                r = subprocess.run(cmd, cwd=d, input=src, capture_output=True, timeout=8)
                self.assertEqual(r.returncode, code, r.stderr)
                if not code:
                    self.assertEqual(Path(d, "radio").read_bytes(), self.files["radio"])
                    self.assertEqual(r.stdout, self.files["probe.tgz"])
                elif src.startswith(b"!"):
                    self.assertFalse(Path(d, "radio").stat().st_size or r.stdout)

    def unpack_stream(self, direct, *, damage=False, changed=False, cancel=False):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            shell = r"""
set -eu
umask 077
idle() { :; }
radio_free() { :; }
gateway_state() { echo "$after"; }
gateway=disabled
w=/tmp/muse-pair.abc123
sha256sum() { shasum -a 256 "$@"; }
timeout() {
    [ "$1:$2" = -t:120 ] && [ "$cancel" = no ] || return 1
    shift 2
    "$@"
}
"""
            args = direct_parameters() if direct else []
            cmd = ["sh", "-c", shell + self.script + "\necho ACCEPTED", "check", *args]
            env = dict(installer=str(self.tools), PATH="/bin:/usr/bin:/sbin:/usr/sbin",
                       after="active" if changed else "disabled", cancel="yes" if cancel else "no")
            with subprocess.Popen(cmd, cwd=d, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                if direct and not cancel:
                    # 原样回放上传命令的 dd 部分。管道由接收器创建，不连接任何设备。
                    pipe = work / "upload"
                    for _ in range(500):
                        if pipe.is_fifo() or proc.poll() is not None:
                            break
                        time.sleep(0.01)
                    self.assertTrue(pipe.is_fifo())
                    self.assertEqual(pipe.stat().st_mode & 0o777, 0o600)
                    data = self.raw[:-1] + b"!" if damage else self.raw
                    subprocess.run(["dd", "of=upload", "bs=65536"], cwd=d, input=data,
                                   capture_output=True, timeout=10, check=True)
                out, err = proc.communicate(b"" if direct else self.payload, timeout=12)
            self.assertEqual(proc.returncode, 18 if damage or cancel else 20 if changed else 0, err)
            self.assertEqual(b"ACCEPTED" in out, proc.returncode == 0)
            if direct:
                self.assertIn(b"test -p upload && timeout -t 90 dd of=upload bs=65536", err)
            if proc.returncode == 0:
                self.assertEqual({p.name for p in work.iterdir()}, {"bundle", "radio"})
                self.assertEqual((work / "radio").read_bytes(), self.files["radio"])
                self.assertEqual((work / "radio").stat().st_mode & 0o777, 0o700)
                with tarfile.open(mode="r:gz", fileobj=io.BytesIO(self.files["probe.tgz"])) as tar:
                    for item in tar:
                        if item.isfile():
                            self.assertEqual((work / "bundle" / item.name).read_bytes(),
                                             tar.extractfile(item).read())

    def test_local_and_fifo(self):
        self.unpack_stream(False)
        self.unpack_stream(True)

    def test_late_corruption_timeout_and_gateway_change(self):
        self.unpack_stream(True, damage=True)
        self.unpack_stream(True, cancel=True)
        self.unpack_stream(True, changed=True)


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
      DEEPSEEK) take 5; save BASE NONE EMPTY DOUBAO ;;
      DOUBAO) take 5; save BASE NONE EMPTY START ;;
      START) save BASE NONE EMPTY READY ;;
      *) exit 55 ;;
    esac ;;
  stage) take "$base_bytes"; save BASE NONE EMPTY DEEPSEEK ;;
  input) echo test ;;
  gateway)
    if [ "$fail" = drop ]; then echo 'MemAvailable: 34000 kB' > meminfo; fi
    if [ "$fail" = changed ] && grep -q BOUND state; then echo unknown; else echo "$gateway"; fi ;;
  sdk-save) take 5; save BASE NONE TOKEN READY ;;
  pair-off|pair-pause)
    case "$#" in
        1) take "$pair_bytes" ;;
        4) [ "${#1}:${#2}:${#3}" = 8:8:64 ] && take 0 || exit 65 ;;
        *) exit 66 ;;
    esac
    if [ "$fail" = dip ]; then
        echo 'MemAvailable: 18000 kB' > meminfo
        sleep 2
        echo 'MemAvailable: 36000 kB' > meminfo
    fi
    save BASE NONE BOUND READY ;;
  voice-stage) take "$voice_bytes"; save BASE STAGED BOUND READY ;;
  voice-verify) echo '1 EXPANSION_VERIFIED' ;;
  voice-status) case "$(state)" in
      VOICE*) echo VOICE_AUTO_ENABLED
        if [ "$fail" = transient_status ] || [ "$fail" = lost_status ]; then
            n=$(grep -c '^voice-status ' calls)
            # 第一次检查就绪，之后打印入口标记但尚未确认待机。
            if [ "$n" -eq 2 ] || { [ "$n" -gt 2 ] && [ "$fail" = lost_status ]; }; then
                exit 50
            fi
        fi
        if [ "$fail" != unready ]; then echo '1 VOICE_STANDBY_READY'; fi ;;
      *) echo ORIGINAL_BOOT; echo FULL_READY ;;
    esac ;;
  voice-install) save VOICE STAGED BOUND READY; echo 'JOB 9999999 /tmp/lx06-voice-change.abc123' ;;
  voice-rollback|voice-recover) save BASE STAGED BOUND READY; echo 'JOB 9999999 /tmp/lx06-voice-change.abc123' ;;
  mail-save) take 5; touch mail; echo MAIL_CONFIGURED_NO_MESSAGE ;;
  mail-remove) rm mail ;;
  uninstall-check) echo SAFE_TO_REMOVE ;;
  uninstall) rm -f mail; save BASE NONE BOUND READY; echo PROGRAM_REMOVED_PAIRING_RETAINED ;;
  mail-check|sdk-check) : ;;
  *) exit 56 ;;
esac
"""

class DeviceFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        local = tempfile.TemporaryDirectory()
        cls.addClassCleanup(local.cleanup)
        cls.launcher = Path(local.name) / "session"
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(HERE / "session.c"),
                        "-o", str(cls.launcher)], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name).resolve()
        _, _, parts = package("full")
        self.sizes = {k + "_bytes": str(len(parts[v])) for k, v in
                      (("base","base.tar"), ("pair","pair.tar"), ("voice","voice.tar"))}
        for name, data in unpack(parts["tasks.tar"]).items():
            f = self.d / name
            if name == "assistant.sh":
                f.write_bytes(data)
            elif name == "session":
                f.write_bytes(self.launcher.read_bytes())
            elif name == "resources.sh":
                f.write_text(mock_resources(data).replace("./meminfo", '"${sandbox:-.}/meminfo"'))
            elif name == "cleanup.sh":
                f.write_text(data.decode().replace("/tmp", '"$sandbox"')
                             .replace("/data/", '"$sandbox"/data/'))
            else:
                f.write_text("#!/bin/sh\n" + MOCK)
            f.chmod(0o700)
        self.state = self.d / "state"
        self.calls = self.d / "calls"
        self.state.write_text("NEW NONE EMPTY NONE\n")

class Flow(DeviceFixture):
    def run_menu(self, answers, success=True, profile="full", gateway="disabled", mem=50000, fail="",
                 tmp=50000, data=10000):
        (self.d / ".sampling-done").unlink(missing_ok=True)
        (self.d / ".installed").unlink(missing_ok=True)
        self.calls.write_text("")
        path, size, _ = package(profile)
        (self.d / "meminfo").write_text(f"MemAvailable: {mem} kB\n")
        env = dict(self.sizes, PATH="/bin:/usr/bin:/sbin:/usr/sbin", gateway=gateway, fail=fail,
                   test_tmp=str(tmp), test_data=str(data))
        extra = direct_parameters() if profile == "manage" else []
        result = subprocess.run(["sh", "./assistant.sh", str(path), str(size), profile, *extra],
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
        self.state.write_text("BASE NONE EMPTY READY\n")
        for params in ({"mem": 34500}, {"tmp": 23000}, {"data": 1023}):
            calls = self.run_menu("2\nREADY\nSDK", False, profile="pair", **params)
            self.assertNotIn("sdk-", calls)
            self.assertNotIn("gateway", calls)
        self.state.write_text("BASE NONE BOUND READY\n")
        required = 2200 + 300 + 128 + (int(self.sizes["voice_bytes"]) + 1023) // 1024
        for params in ({"mem": 26000}, {"tmp": 12000}, {"data": required - 1}):
            calls = self.run_menu("2\nREADY\nINSTALL", False, profile="voice", **params)
            self.assertNotIn("voice-stage", calls)
        calls = self.run_menu("2\nREADY\nINSTALL", profile="voice", data=required)
        self.assertIn("voice-stage", calls)
        self.assertIn("device inspect", self.run_menu("1", mem=12000))
        self.assertIn("MemAvailable 12000", self.output)
        self.state.write_text("BASE STAGED BOUND READY\n")
        self.assertIn("voice-recover", self.run_menu("7\nRECOVER", profile="manage", mem=24000))

    def test_after_confirmation_and_sampling(self):
        self.state.write_text("BASE NONE TOKEN READY\n")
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
        self.assertNotIn("keys-", calls)
        self.assertNotIn("key-save", calls)
        self.assertIn("voice-rollback", self.run_menu("5\nBACK"))
        self.assertEqual(self.state.read_text().strip(), "BASE STAGED BOUND READY")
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
        self.assertEqual(self.state.read_text().strip(), "BASE NONE BOUND READY")

    def test_small_packages(self):
        self.run_menu("2\nBASE\nKEY\nKEY\nSTART", profile="base")
        self.assertTrue(self.state.read_text().startswith("BASE "))
        calls = self.run_menu("2\nREADY\nSDK\nPAUSE", profile="pair", gateway="active")
        self.assertIn("pair-pause", calls)
        self.assertNotIn("pair-off", calls)
        self.run_menu("2\nREADY\nINSTALL", profile="voice")
        self.assertTrue(self.state.read_text().startswith("VOICE "))
        self.assertNotIn("pair-", self.run_menu("1", profile="manage"))

    def test_direct_pairing(self):
        self.state.write_text("BASE NONE EMPTY READY\n")
        self.assertNotIn("sdk-", self.run_menu("8\nREADY\nSDK", False, profile="manage", mem=35524))
        self.assertNotIn("sdk-", self.run_menu("8\nREADY\nSDK", False, profile="pair"))
        calls = self.run_menu("8\nREADY\nSDK\nPAIR", profile="manage", mem=35525, tmp=23001)
        self.assertRegex(calls, r"pair-off \d{8} \d{8} [a-f0-9]{64}\n")
        self.assertNotIn("voice-", calls)
        self.assertIn("直传配对完成", self.output)
        self.assertFalse((self.d / ".installed").exists())
        self.assertNotIn("pair-", self.run_menu("8", False, profile="manage"))
        self.run_menu("2\nREADY\nINSTALL", profile="voice")
        self.assertTrue(self.state.read_text().startswith("VOICE "))

    def test_direct_gateway_checks(self):
        for gateway, word, fail, ok, action in (
            ("unknown", "PAIR", "", False, None),
            ("disabled", "PAIR", "drop", False, None),
            ("active", "PAIR", "", True, None),
            ("active", "PAUSE", "pair-pause", False, "pair-pause"),
            ("disabled", "PAIR", "changed", False, "pair-off"),
            ("active", "PAUSE", "", True, "pair-pause"),
        ):
            self.state.write_text("BASE NONE TOKEN READY\n")
            calls = self.run_menu("8\nREADY\n" + word, ok, profile="manage", gateway=gateway, fail=fail)
            if action:
                self.assertIn(action, calls)
            else:
                self.assertNotIn("pair-", calls)
            self.assertNotIn("voice-", calls)
            self.assertFalse((self.d / ".installed").exists())

    def test_confirmation_and_reject(self):
        self.assertEqual(self.run_menu(""), "")
        self.assertNotIn("stage", self.run_menu("2\n"))
        self.state.write_text("BASE NONE TOKEN READY\n")
        for gateway, word, ok in (("unknown", "PAIR", False), ("active", "PAIR", True),
                                  ("disabled", "PAUSE", True)):
            calls = self.run_menu("2\nREADY\n" + word, ok, gateway=gateway)
            self.assertNotIn("pair-", calls)
        self.assertNotIn("pair-", self.run_menu("2\nREADY\nPAIR", False, mem=28000))
        self.assertNotIn("voice-stage", self.run_menu("2\nREADY\nPAIR\nINSTALL", False, fail="pair-off"))
        self.assertNotIn("voice-install", self.run_menu("2\nREADY\nPAIR\nINSTALL", False, fail="voice-verify"))
        self.assertIn("voice-recover", self.run_menu("7\nRECOVER"))
        self.state.write_text("VOICE STAGED BOUND READY\n")
        self.assertNotIn("voice-rollback", self.run_menu("6\nREMOVE", False, fail="uninstall-check"))


# 在临时目录执行打包入口和菜单。只替换设备环境、命令和用户身份。
# 仍由入口校验、解包、判断是否完成、删除本次副本并关闭文件描述符。
class Cleanup(DeviceFixture):
    def setUp(self):
        super().setUp()
        self.setup = self.d / "lx06-setup"
        self.setup.mkdir(mode=0o700)
        self.probe = self.setup / build.PROBE
        self.probe.write_bytes((OUTPUT / build.PROBE).read_bytes())
        self.probe.chmod(0o600)
        self.other = self.setup / "other.run"
        self.other.write_bytes(b"untouched")
        self.flash = self.d / "data/lx06-setup"
        self.flash.mkdir(mode=0o700, parents=True)
        (self.d / "mounts").write_text("ubi0:data /data ubifs rw,noatime 0 0\n")

    def install(self, profile, answers, *, success=True, removed=False, fail="", name=None, flash=False):
        src, size, _ = package(profile)
        raw = src.read_bytes()
        header = raw[:-size].decode()
        first = header.index('[ "$#" = 0 ]')
        last = header.index('work=$(mktemp')
        header = header[:first] + r"""
exec 7<"$run"
ls() {
    command ls "$@" | awk '
        $1~/^[0-9]+$/ {sub(/[@+]$/, "", $2); $4=0; print; next}
        {sub(/[@+]$/, "", $1); $3=0; print}'
}
""" + header[last:].replace("/tmp/lx06-setup.", "$sandbox/lx06-setup.")
        header = header.replace(". ./cleanup.sh", r"""
for f in *.sh input session; do cp "$sandbox/$f" "$f"; done
ln -s "$sandbox/state" state
. ./cleanup.sh""")
        header = header.replace("cleanup_upload ", r"""
case "$fail" in
    swap) cp -p "$run" "$run.new"; mv "$run.new" "$run" ;;
    edit) printf X >>"$run" ;;
    linked) ln "$run" "$run.other" ;;
    redirect) mv "$run" "$run.old"; ln -s "$run.old" "$run" ;;
    signal) kill -TERM "$$" ;;
esac
cleanup_upload """)
        header = header.replace(f"{len(raw):12d}", f"{len(header.encode())+size:12d}")
        path = (self.flash if flash else self.setup) / (name or src.name)
        if flash and path.exists():
            self.assertEqual(path.read_bytes(), header.encode() + raw[-size:])
        else:
            path.write_bytes(header.encode() + raw[-size:])
        self.upload_bytes = path.stat().st_size
        path.chmod(0o600)
        (self.d / "meminfo").write_text("MemAvailable: 50000 kB\n")
        result = subprocess.run(["sh", "./" + path.name], cwd=path.parent,
                                env=dict(self.sizes, sandbox=str(self.d), test_tmp="50000",
                                         test_data="10000", gateway="disabled", fail=fail),
                                input=answers + "\n", capture_output=True, text=True, timeout=18)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, success, output[-500:])
        self.assertEqual(path.exists(), not removed, output[-500:])
        self.assertEqual("已自动清理" in output, removed)
        self.assertEqual(self.other.read_bytes(), b"untouched")
        self.assertFalse(list(self.d.glob("lx06-setup.??????")))
        return output

    def test_manual_base_cleanup(self):
        self.install("base", "9\nCLEAN", success=False)
        self.state.write_text("BASE NONE EMPTY START\n")
        self.install("base", "9\nCLEAN", success=False)
        self.state.write_text("BASE NONE EMPTY READY\n")
        self.install("base", "2")
        self.install("base", "9\n")
        self.install("manage", "9\nCLEAN", success=False)
        self.install("base", "9\nCLEAN", fail="edit")
        self.install("base", "9\nCLEAN", removed=True)
        self.assertTrue(self.probe.exists())
        self.install("manage", "8\nREADY\nSDK\nPAIR")
        self.assertTrue(self.probe.exists())
        self.assertTrue(self.state.read_text().startswith("BASE NONE BOUND"))

    def test_check_again_before_cleanup(self):
        self.state.write_text("BASE NONE BOUND READY\n")
        result = self.install("full", "2\nREADY\nINSTALL", fail="transient_status", removed=True)
        self.assertIn("VOICE_STANDBY_READY", result)
        self.assertEqual(result.count("VOICE_AUTO_ENABLED"), 1)

    def test_keep_package_if_final_check_still_fails(self):
        self.state.write_text("BASE NONE BOUND READY\n")
        self.install("full", "2\nREADY\nINSTALL", fail="lost_status", success=False)
        self.assertTrue(self.probe.exists())

    def test_complete(self):
        amount = (OUTPUT / build.PROBE).stat().st_size
        out = self.install("full", "2\nBASE\nKEY\nKEY\nSTART\nREADY\nSDK\nPAIR\nINSTALL", removed=True)
        self.assertFalse(self.probe.exists())
        self.assertIn("当前余量", out.split("已自动清理")[-1])
        self.assertIn(f"共 {self.upload_bytes + amount} 字节", out)

    def test_flash_resume_and_cleanup(self):
        # 只上传一次。模拟验证开机后重进菜单，首次退出时原包不变。
        start = self.install("full", "2\nBASE\nKEY\nKEY\nSTART\n", flash=True)
        self.assertIn("完整包暂存在", start)
        self.assertIn("BASE", self.state.read_text())
        result = self.install("full", "2\nREADY\nSDK\nPAIR\nINSTALL", flash=True, removed=True)
        self.assertIn(f"共 {self.upload_bytes} 字节", result)
        self.assertTrue(self.probe.exists())

    def test_flash_refusal(self):
        for profile, name in (("base", None), ("full", "renamed.run")):
            self.install(profile, "1", name=name, flash=True, success=False)
        self.flash.chmod(0o755)
        self.install("full", "1", flash=True, success=False)
        self.flash.chmod(0o700)
        (self.d / "mounts").write_text("fake /data tmpfs rw 0 0\n")
        self.install("full", "1", flash=True, success=False)
        self.assertFalse(self.calls.exists())

    def test_each_step_only(self):
        self.install("base", "2\nBASE\nKEY\nKEY\nSTART", removed=True)
        self.assertTrue(self.probe.exists())
        self.install("pair", "2\nREADY\nSDK\nPAIR", removed=True)
        self.assertTrue(self.probe.exists())
        self.install("voice", "2\nREADY\nINSTALL", removed=True)
        self.assertFalse(self.probe.exists())
        self.install("manage", "1")
        self.install("manage", "5\nBACK")
        self.install("manage", "2\nINSTALL")

    def test_keep_on_cancel_failure_or_no_action(self):
        self.install("full", "1")
        self.install("full", "2\nBASE\nKEY\nKEY\nSTART\nREADY\nSDK\n")
        self.install("pair", "2\nREADY\nPAIR", fail="pair-off", success=False)
        self.install("pair", "2\nREADY\nPAIR", fail="changed", success=False)
        self.install("pair", "2\nREADY")
        self.install("voice", "2\nREADY\nINSTALL", fail="voice-verify", success=False)
        self.install("voice", "2\nINSTALL", fail="unready", success=False)
        self.install("full", "2")
        self.assertTrue(self.probe.exists())

    def test_keep_if_upload_changes(self):
        for failure in ("swap", "edit", "linked", "redirect", "signal"):
            with self.subTest(failure=failure):
                self.state.write_text("BASE NONE TOKEN READY\n")
                self.install("pair", "2\nREADY\nPAIR", fail=failure, success=failure != "signal")
                # 隔离下一轮的测试副本，避免跟随上一轮模拟的链接。
                (self.setup / "lx06-pair.run").unlink()
        self.assertTrue(self.probe.exists())

    def test_unsafe_directory_and_probe_link(self):
        self.state.write_text("BASE NONE BOUND READY\n")
        self.setup.chmod(0o755)
        self.install("voice", "2\nREADY\nINSTALL")
        self.assertTrue(self.probe.exists())
        self.setup.chmod(0o700)
        self.state.write_text("BASE NONE BOUND READY\n")
        original = self.setup / "keep.sh"
        self.probe.rename(original)
        self.probe.symlink_to(original)
        self.install("voice", "2\nREADY\nINSTALL", removed=True)
        self.assertTrue(self.probe.is_symlink())
        self.assertEqual(original.read_bytes(), (OUTPUT / build.PROBE).read_bytes())

    def test_only_known_names_and_matching_probe(self):
        self.state.write_text("BASE NONE BOUND READY\n")
        self.install("voice", "2\nREADY\nINSTALL", name="renamed.run")
        self.assertTrue(self.probe.exists())
        self.state.write_text("BASE NONE BOUND READY\n")
        self.probe.write_bytes(b"another version")
        self.install("voice", "2\nREADY\nINSTALL", removed=True)
        self.assertEqual(self.probe.read_bytes(), b"another version")


if __name__ == "__main__":
    OUTPUT = Path(sys.argv.pop(1)).resolve()
    unittest.main(verbosity=2)
