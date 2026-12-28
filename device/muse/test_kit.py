"""用本地构建包和虚拟启动入口回放安装，禁止测试连接音箱。"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit

FOLDER = None

BASE = b"""#!/bin/sh
valid_file() { return 1; }
valid_dir() { return 1; }
valid_dir /data/lx06-maintenance || exit 1
/bin/sh "$core"
route=/data/lx06-route
exit 0
"""


class Kit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOLDER is None:
            raise unittest.SkipTest("需传入独立构建包")
        kit.check_kit(FOLDER)
        # 仅在测试中替换模拟基线的摘要。安装代码仍使用固定的真实摘要。
        cls.enterClassContext(patch.object(kit.standby, "ORIGINAL", kit.sha(BASE)))
        cls.enterClassContext(patch.object(kit, "HERE", FOLDER))
        cls.files, cls.v, cls.script = kit.assemble(FOLDER, BASE)
        cls.info = ("BASE", "none", False, cls.files, cls.v, BASE, cls.script)

    def setUp(self):
        self.remote_patch = patch.object(kit, "remote", side_effect=AssertionError("禁止联网"))
        self.remote_patch.start()
        self.addCleanup(self.remote_patch.stop)

    def test_syntax_and_preservation(self):
        self.assertEqual(kit.sha(self.files["boot.voice"]), self.v["AFTER"])
        self.assertIn(b'/bin/sh "$core"\n', self.files["boot.voice"])
        for action in kit.standby.ACTIONS:
            _, digest = kit.standby.compose(action, BASE, self.script)
            self.assertEqual(self.v["BOOT"], digest)
        for action in ("stage", "verify", "install", "rollback", "recover", "status"):
            kit.deploy.command(action, self.files, self.v)

    def test_mismatch(self):
        with self.assertRaises(ValueError):
            kit.assemble(FOLDER, BASE + b"\n")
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
            if "INSTALLED_NO_AUTOSTART" in cmd:
                self.assertEqual(kit.sha(data), kit.KEY_PIN)
                return b"INSTALLED_NO_AUTOSTART"
            if "MODE=" in cmd and "MUSE_STANDBY_FILE" in cmd:
                mode = cmd.split("MODE=", 1)[1].splitlines()[0]
                calls.append(mode)
                return {"check": b"BASE_VERIFIED_SCRIPT_VERIFIED", "install": b"HOOK_INSTALLED_DISABLED",
                        "enable": b"BOOT_HOOK_INVOKED", "remove": b"ORIGINAL_BOOT_RESTORED",
                        "status": (b"WAITING_FOR_KEYS" if "enable" in calls else b"STANDBY_STOPPED")}[mode]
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
            if "PROGRAM_REMOVED_CREDENTIALS_RETAINED" in cmd:
                self.assertNotIn("pairing.json", cmd)
                self.assertNotIn("wake-mail.json", cmd)
                return b"PROGRAM_REMOVED_CREDENTIALS_RETAINED"
            self.fail("未知操作")

        with patch.object(kit, "remote", side_effect=simulate):
            kit.install_voice(*self.info)
            kit.uninstall("VOICE", kit.KEY_PIN, True, *self.info[3:])
        self.assertEqual(calls, ["check", "install", "status", "enable", "status",
                                 "stage", "verify", "job-install", "job-rollback", "remove"])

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
