"""真实伪终端和匿名管道。输入均为测试字符串，不连接音箱或任何服务。"""
import json
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import tempfile
import termios
import unittest


class Prompt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.program = str(Path(scratch.name) / "input")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        str(Path(__file__).with_name("input.c")), "-o", cls.program], check=True)

    def prompt(self, kind, fields, ok=True):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        before = termios.tcgetattr(slave)
        screen = b""
        with subprocess.Popen([self.program, kind], stdin=slave, stdout=subprocess.PIPE,
                              stderr=slave) as p:
            try:
                for value in fields:
                    line = b""
                    while b"\n" not in line:
                        self.assertTrue(select.select([master], [], [], 2)[0], "缺少终端提示")
                        line += os.read(master, 4096)
                    screen += line
                    self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
                    if value is None:
                        p.send_signal(signal.SIGINT)
                    else:
                        os.write(master, value.encode() + b"\n")
                data, _ = p.communicate(timeout=3)
            finally:
                if p.poll() is None:
                    p.kill()
        while select.select([master], [], [], 0.02)[0]:
            screen += os.read(master, 4096)
        self.assertEqual(termios.tcgetattr(slave), before)
        for value in fields:
            if value:
                self.assertNotIn(value.encode(), screen)
        self.assertEqual(p.returncode == 0, ok)
        if not ok:
            self.assertEqual(data, b"")
        return data

    def test_keys(self):
        fake = "test-credential-only"
        for name in ("deepseek", "doubao"):
            self.assertEqual(self.prompt(name, [fake, fake]), fake.encode())
            self.prompt(name, [fake, "different"], False)

    def test_deepseek_uses_full_profile_format(self):
        for n in (16, 256):
            fake = "ab-CD_0." * (n // 8)
            self.assertEqual(self.prompt("deepseek", [fake, fake]), fake.encode())
        for fake in ("k" * 15, "k" * 257, "k" * 16 + "/"):
            self.prompt("deepseek", [fake, fake], False)

    def test_interrupt_and_blank(self):
        self.prompt("sdk", [None], False)
        self.prompt("sdk", [""], False)
        self.prompt("doubao", ["first-value", None], False)

    def test_other_providers(self):
        for provider in ("minimax", "glm", "kimi"):
            key = "test-" + provider + ".abc_123456789"
            self.assertEqual(self.prompt(provider, [key, key]), key.encode())
            self.prompt(provider, [key, key + "B"], False)
            self.prompt(provider, [key + ":", key + ":"], False)

    def test_sdk(self):
        sdk = "mgst_" + "a" * 42 + "A"
        self.assertEqual(self.prompt("sdk", [sdk]), sdk.encode())
        self.prompt("sdk", [sdk + "a"], False)

    def test_mail(self):
        sender = "test" + chr(64) + "example.invalid"
        dest = "test" + chr(64) + "muse.ai"
        values = [sender, sender, dest, dest, "a1b2 " * 4]
        reply = json.loads(self.prompt("mail", values))
        self.assertEqual(reply, {"from": sender, "to": dest, "key": "a1b2" * 4})
        self.prompt("mail", [sender, sender, sender, sender], False)
        self.prompt("mail", values[:-1] + ["short"], False)

    def test_requires_terminal_and_pipe(self):
        p = subprocess.run([self.program, "sdk"], input=b"not-a-secret\n", capture_output=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(p.stdout)
        master, slave = pty.openpty()
        try:
            p = subprocess.run([self.program, "deepseek"], stdin=slave, stdout=slave,
                               stderr=slave, timeout=2)
            self.assertNotEqual(p.returncode, 0)
        finally:
            os.close(master)
            os.close(slave)


if __name__ == "__main__":
    unittest.main(verbosity=2)
