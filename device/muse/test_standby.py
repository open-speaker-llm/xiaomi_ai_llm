"""开机待机离线检查。只在本机检查脚本和固定版本的备份，不执行启动脚本。"""

import re
import tarfile
import unittest
from unittest.mock import patch

import standby


class TestStandby(unittest.TestCase):
    def test_boot_entry(self):
        with tarfile.open(standby.BASE, "r") as archive:
            old = archive.extractfile("lx06-maintenance/ssh-start.sh").read()
        script = (standby.HERE / "standby.sh").read_bytes()
        hook = standby.HOOK.replace("@SCRIPT@", standby.digest(script)).encode()
        expected = old.removesuffix(b"exit 0\n") + hook + b"exit 0\n"
        self.assertEqual(expected.replace(hook, b""), old)
        self.assertEqual(expected.count(b"LX06_MUSE_STANDBY_V1"), 1)
        for action in standby.ACTIONS:
            remote, sha = standby.compose(action)
            self.assertEqual(sha, standby.digest(expected))
            self.assertNotRegex(remote, rb"@[A-Z]+@")
            self.assertEqual(remote.count(hook), 2)
            self.assertEqual(remote.count(script), 1)
            self.assertIn(b"MODE=" + action.encode() + b"\n", remote)

    def test_unexpected_base_and_action(self):
        with patch.object(standby, "ORIGINAL", "0" * 64), self.assertRaises(ValueError):
            standby.compose("install")
        with self.assertRaises(ValueError):
            standby.compose("reboot")

    def test_only_the_pinned_manual_client(self):
        script = (standby.HERE / "standby.sh").read_text()
        sha = re.search(r"^CLIENT=([0-9a-f]{64})$", script, re.MULTILINE)[1]
        self.assertIn(sha, (standby.HERE / "session.sh").read_text())
        self.assertEqual(
            re.findall(r'^\s*"\$B" ([a-z-]+) ', script, re.MULTILINE), ["wait-once"]
        )
        self.assertNotIn("check-link", script)
        self.assertIn("flock -n 9", script)
        self.assertIn("STOP trigger_timeout", script)
        self.assertIn("quota_or_rate_limit", script)


if __name__ == "__main__":
    unittest.main()
