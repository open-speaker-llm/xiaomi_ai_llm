"""只用模拟地址和进程验证本机授权入口。不会访问设备或网络。"""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import provision_mail as mail


def mailbox(name, domain):
    return "@".join((name, domain))


class Setup(unittest.TestCase):
    def setUp(self):
        self.sender = mailbox("sender", "unit.example")
        self.receiver = mailbox("fixture", "muse.ai")
        self.key = " ".join(c * 4 for c in "abcd")

    def test_ssh_arguments_never_contain_input(self):
        ready = subprocess.CompletedProcess([], 0, b"MAIL_SETUP_READY\n", b"")
        saved = subprocess.CompletedProcess([], 0, b"MAIL_CONFIGURED_NO_MESSAGE\n", b"")
        sender, receiver, key = self.sender, self.receiver, self.key
        out = io.StringIO()
        with patch("subprocess.run", side_effect=[ready, saved]) as run, redirect_stdout(out):
            mail.remote()
            mail.configure(sender, receiver, key)
        check, setup = run.call_args_list
        self.assertEqual(check.kwargs["input"], b"")
        self.assertNotIn("mail-setup", check.args[0][-1])
        self.assertIn("mail-setup", setup.args[0][-1])
        self.assertEqual(json.loads(setup.kwargs["input"]),
                         {"from": sender, "to": receiver, "key": key.replace(" ", "")})
        for s in [sender, receiver, key, key.replace(" ", "")]:
            self.assertNotIn(s, str(setup.args) + out.getvalue())

    def test_reject_other_recipients_or_invalid_key_before_connection(self):
        with patch("subprocess.run") as run:
            for target in [
                mailbox("x", "test.example"),
                self.receiver + "\r\nBcc:" + self.sender,
                self.receiver + ".example",
                self.receiver + "," + self.receiver,
                mailbox("a..b", "muse.ai"),
            ]:
                with self.assertRaises(SystemExit):
                    mail.configure(self.sender, target, self.key)
            with self.assertRaises(SystemExit):
                mail.configure(self.sender, self.receiver, "invalid")
            run.assert_not_called()

    def test_does_not_repeat_server_error(self):
        raw = b"unexpected error from " + self.receiver.encode("ascii")
        fail = subprocess.CompletedProcess([], 2, raw, raw + b"\nSTOP mail_auth\n")
        with patch("subprocess.run", return_value=fail), self.assertRaises(SystemExit) as err:
            mail.configure(self.sender, self.receiver, self.key)
        self.assertNotIn(self.receiver, str(err.exception))
        self.assertNotIn("fixture", str(err.exception))
        self.assertIn("Gmail", str(err.exception))

    def test_sender_must_be_a_private_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "pin"
            file.write_text(self.sender)
            with patch.object(mail, "SENDER", file):
                os.chmod(file, 0o600)
                self.assertEqual(mail.pinned_sender(), self.sender)
                os.chmod(file, 0o644)
                with self.assertRaises(SystemExit):
                    mail.pinned_sender()


if __name__ == "__main__":
    unittest.main()
