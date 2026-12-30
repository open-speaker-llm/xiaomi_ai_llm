"""用本地构建包和虚拟启动入口回放安装，禁止测试连接音箱。"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit
from speaker_layout import LEGACY

FOLDER = None

BASE = b"""#!/bin/sh
valid_file() { return 1; }
valid_dir() { return 1; }
valid_dir /data/lx06-maintenance || exit 1
/bin/sh "$core"
route=/data/lx06-route
exit 0
"""


# Mac 的 ls 可能附加扩展属性标记，临时目录的组也可能与当前用户不同。
# 在隔离的测试目录里把机主身份映射为音箱上的 root，保留真实类型、权限和链接数。
SIMULATE_OWNER = """
sha256sum() { shasum -a 256 "$@"; }
ls() { command ls "$@" | awk '{sub(/[@+]$/, "", $1); $3=0; $4=0; print}'; }
"""


class Transport(unittest.TestCase):
    def replay(self, cmd, stream, code=0):
        self.assertLessEqual(len(cmd.encode()), 512)
        with tempfile.TemporaryDirectory() as d:
            # 只在本地执行测试脚本。临时脚本使用独立目录，所有退出路径都应清理。
            result = subprocess.run(["/bin/sh", "-c", cmd.replace("/tmp/lx06-script", "./lx06-script")],
                                    input=stream, cwd=d, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(list(Path(d).iterdir()), [])
            return result.stdout

    def test_stream_boundaries_and_status(self):
        payload = bytes(range(256)) * 1000
        script = "# 中文脚本 ' $() " + "长" * 4000 + "\ncat\n"
        cmd, stream = kit.frame(script, payload)
        self.assertNotIn("中文脚本", cmd)
        self.assertEqual(self.replay(cmd, stream), payload)
        self.assertEqual(self.replay(*kit.frame("printf ready\n")), b"ready")
        self.replay(*kit.frame("exit 23\n"), code=23)

    def test_damaged_script_is_not_executed(self):
        cmd, stream = kit.frame("echo unexpected\n")
        for broken in (stream[:-1], stream.replace(b"u", b"x"), b""):
            self.assertEqual(self.replay(cmd, broken, 61), b"")


class Kit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOLDER is None:
            raise unittest.SkipTest("需传入独立构建包")
        kit.check_kit(FOLDER)
        # 仅在测试中替换模拟基线的摘要。安装代码仍使用固定的真实摘要。
        cls.base = (FOLDER / "voice-start.sh").read_bytes()
        cls.enterClassContext(patch.object(kit, "HERE", FOLDER))
        cls.files, cls.v = kit.assemble(FOLDER, cls.base)
        cls.info = ("BASE", False, cls.files, cls.v)

    def setUp(self):
        self.remote_patch = patch.object(kit, "remote", side_effect=AssertionError("禁止联网"))
        self.remote_patch.start()
        self.addCleanup(self.remote_patch.stop)

    def test_pairing_command_budget(self):
        from pairing import pair
        for layout in (kit.PUBLIC, LEGACY):
            for mode in ("--gateway-off", "--pause-gateway-once"):
                args = ["pair.py", str(FOLDER / "pairing"), mode]
                script, archive = pair.prepare(FOLDER / "pairing", mode.endswith("once"), layout)
                with patch.object(sys, "argv", args), patch.object(pair, "installed_kit", return_value=layout), \
                     patch.object(pair.subprocess, "run") as invoke:
                    invoke.return_value.returncode = 0
                    pair.main()
                connect, cmd = invoke.call_args.args[0]
                self.assertTrue(connect.endswith("/connect.sh"))
                self.assertLessEqual(len(cmd.encode()), 512)
                self.assertNotIn("gateway_state", cmd)
                self.assertEqual(invoke.call_args.kwargs["input"], script.encode() + archive)
                self.assertIn(kit.sha(archive), script)

    def test_syntax_and_preservation(self):
        self.assertEqual(kit.sha(self.files["boot.voice"]), self.v["AFTER"])
        self.assertIn(b'/bin/sh "$route/manager.sh" boot', self.files["boot.voice"])
        self.assertNotIn(b"ssh-start.sh", self.files["voice.sh"])
        self.assertEqual(self.files["boot.before"], self.base)
        for name in ("standby.sh", "standby.py", "install.py", "lx06-muse-keys"):
            self.assertFalse((FOLDER / name).exists())
        for action in ("stage", "verify", "install", "rollback", "recover", "status"):
            cmd, _ = kit.deploy.command(action, self.files, self.v)
            self.assertNotIn("standby.sh", cmd)

    def test_base_resume_and_bound_voice(self):
        for pin, staged, expected in ((kit.PUBLIC.boot, "no", "BASE"),
                                      (kit.PUBLIC.boot, "yes", "BASE"),
                                      (kit.PUBLIC_VOICE, "yes", "VOICE")):
            with patch.object(kit, "remote", return_value=f"{pin} {staged}\n".encode()):
                self.assertEqual(kit.inspect()[:2], (expected, staged == "yes"))
        with patch.object(kit, "remote", return_value=f"{kit.PUBLIC_VOICE} no\n".encode()):
            with self.assertRaises(ValueError):
                kit.inspect()

    def test_entry_selection(self):
        from pairing.pair import prepare
        from speaker_layout import PUBLIC_LAUNCHER
        layout = kit.installed_kit(FOLDER)
        opposite = LEGACY
        inspect = kit.entry_script(kit.INSPECT, layout)
        pair, _ = prepare(FOLDER / "pairing", layout=layout)
        for command in (inspect, pair):
            self.assertIn(layout.directory, command)
            self.assertIn(layout.route, command)
            self.assertIn(layout.boot, command)
            self.assertIn(PUBLIC_LAUNCHER, command)
            self.assertNotIn(opposite.directory, command)
            self.assertNotIn("@LAUNCHER@", command)
        launcher = (Path(__file__).resolve().parent.parent / "doubao/releases/boot.sh").read_bytes()
        self.assertEqual(kit.sha(launcher), PUBLIC_LAUNCHER)
        # 仅在副本中映射临时目录和机主身份，绝不执行设备服务。
        script = launcher.decode().replace('root=/data/lx06-voice', 'root=./voice')
        script = script.replace('exec /bin/sh "$entry"', 'echo ACCEPTED')
        script = SIMULATE_OWNER + script.replace('$(id -u)', '0')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "voice")
            folder.mkdir(0o700)
            entry = folder / "voice-start.sh"
            for value in (self.base, self.files["boot.before"], self.files["boot.voice"], b"bad"):
                entry.write_bytes(value)
                entry.chmod(0o700)
                result = subprocess.run(["sh", "-c", script], cwd=tmp, capture_output=True)
                self.assertEqual(result.returncode == 0, value != b"bad", result.stderr)
                self.assertEqual(result.stdout == b"ACCEPTED\n", value != b"bad")

    def test_mail_cleanup_files(self):
        guard = SIMULATE_OWNER + kit.MAIL_GUARD
        script = ('set -eu; D=.; absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }; '
                  'sync() { :; }; ' + guard + kit.MAIL_CLEANUP)
        for kind in ("absent", "regular", "permissive", "symlink", "hardlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                paired = Path(tmp, "pairing.json")
                paired.write_bytes(b"retained")
                paired.chmod(0o600)
                mail = Path(tmp, "wake-mail.json")
                if kind == "symlink":
                    mail.symlink_to(paired)
                elif kind == "hardlink":
                    mail.hardlink_to(paired)
                elif kind != "absent":
                    mail.write_bytes(b"fixture")
                    mail.chmod(0o600 if kind == "regular" else 0o644)
                result = subprocess.run(["sh", "-c", script], cwd=tmp, capture_output=True)
                unsafe = kind not in ("absent", "regular")
                self.assertEqual(result.returncode, 39 if unsafe else 0, result.stderr)
                self.assertEqual(mail.exists(), unsafe)
                self.assertEqual(result.stdout, b"MAIL_REMOVED\n" if kind == "regular" else b"")
                self.assertEqual(paired.read_bytes(), b"retained")

    def test_unsafe_prevents_rollback(self):
        with patch.object(kit, "remote", return_value=b"CHECK_MAIL_OR_BUSY") as invoke:
            with self.assertRaises(SystemExit):
                kit.uninstall("VOICE", True, self.files, self.v)
            invoke.assert_called_once()

    def test_mismatch(self):
        with self.assertRaises(ValueError):
            kit.assemble(FOLDER, self.base + b"\n")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "install.sha256")
            path.write_bytes(b"extra")
            with self.assertRaises(ValueError):
                kit.verify(Path(temp))
            path.unlink()
            path.symlink_to(FOLDER / "voice/install.sha256")
            with self.assertRaises(ValueError):
                kit.verify(Path(temp))

    def test_unknown_or_stale(self):
        for bad in (b"not a digest", b"0"*64 + b" none no", kit.sha(BASE).encode()+b" "+b"1"*64+b" yes"):
            with patch.object(kit, "remote", return_value=bad + b"\n" + BASE):
                with self.assertRaises(ValueError):
                    kit.inspect()

    def test_job_alone_is_not_success(self):
        for value in (b"JOB bad", b"JOB 45 /tmp/lx06-voice-change.test12"):
            with patch.object(kit, "voice", side_effect=[value, b"VOICE_AUTO_ENABLED\n"]), \
                 patch.object(kit, "remote", return_value=b""):
                with self.assertRaises(ValueError):
                    kit.change("install", self.files, self.v)

    def test_first_install_rollback_remove(self):
        calls = []

        def simulate(cmd, data=b"", **kwargs):
            subprocess.run(["/bin/sh", "-n"], input=cmd.encode(), check=True)
            self.assertNotIn("MUSE_STANDBY_FILE", cmd)
            self.assertNotIn("INSTALLED_NO_AUTOSTART", cmd)
            if "PERSISTENT_STAGED" in cmd:
                self.assertTrue(data)
                calls.append("stage")
                return b"PERSISTENT_STAGED"
            if "action=verify\n" in cmd:
                calls.append("verify")
                return b"9 EXPANSION_VERIFIED"
            for op in ("install", "rollback"):
                if "action=" + op + "\n" in cmd:
                    calls.append("job-" + op)
                    return b"JOB 44 /tmp/lx06-voice-change.test12"
            if cmd.startswith("i=0"):
                return b""
            if "action=status\n" in cmd:
                if "job-rollback" in calls:
                    return b"ORIGINAL_BOOT\nFULL_READY\n"
                return b"VOICE_AUTO_ENABLED\n9 VOICE_STANDBY_READY\n"
            if "SAFE_TO_REMOVE" in cmd:
                return b"SAFE_TO_REMOVE"
            if "PROGRAM_REMOVED_PAIRING_RETAINED" in cmd:
                self.assertNotIn("pairing.json", cmd)
                self.assertIn("wake-mail.json", cmd)
                self.assertLess(cmd.index("flock -n 9"), cmd.index('rm "$mail"'))
                return b"MAIL_REMOVED\nPROGRAM_REMOVED_PAIRING_RETAINED"
            self.fail("未知操作")

        with patch.object(kit, "remote", side_effect=simulate):
            kit.install_voice(*self.info)
            kit.uninstall("VOICE", True, self.files, self.v)
        self.assertEqual(calls, ["stage", "verify", "job-install", "job-rollback"])

    def test_resume_staged_without_installing_files(self):
        with patch.object(kit, "voice", return_value=b"1 EXPANSION_VERIFIED") as voice, \
             patch.object(kit, "change") as change:
            kit.install_voice("BASE", True, self.files, self.v)
        voice.assert_called_once_with("verify", self.files, self.v)
        change.assert_called_once_with("install", self.files, self.v)

    def test_sender_is_private_and_exclusive(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(sys.stdin, "isatty", return_value=True), \
             patch.object(sys.stdout, "isatty", return_value=True), \
             patch.object(kit.getpass, "getpass", return_value="owner" + chr(64) + "example.invalid"):
            path = Path(temp, "mail-sender")
            with patch.object(kit.provision_mail, "SENDER", path):
                kit.sender_file(path)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertTrue(kit.provision_mail.pinned_sender().endswith(".invalid"))
                with self.assertRaises(SystemExit):
                    kit.sender_file(path)

    def test_mail_cleanup_separate(self):
        with patch.object(kit, "remote", return_value=b"MAIL_REMOVED") as invoke:
            kit.mail_remove(self.v)
        script = invoke.call_args.args[0]
        self.assertIn('flock -n 9', script)
        self.assertIn('p=$D/wake-mail.json', script)
        self.assertNotIn("pairing.json", script)
        self.assertNotIn("sdk_token", script)
        subprocess.run(["sh", "-n"], input=script.encode(), check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("请提供本地生成的工具包目录")
    FOLDER = Path(sys.argv.pop()).resolve()
    unittest.main(verbosity=2)
