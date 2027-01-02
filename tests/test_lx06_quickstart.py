"""仅使用合成文件和设备替身。测试不连接 USB、音箱或云。"""

import io
import itertools
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/lx06-quickstart"
sys.path.insert(0, str(TOOL))
import package as release
import quick
import usb_stock as usb


class Storage:
    def __init__(self, current=b"edited"):
        self.current = current
        self.events = []
        self.corrupt = False

    def check(self, wait):
        self.events.append("check")
        return b"boot"

    def read(self, phase):
        self.events.append(phase)
        return b"broken" if self.corrupt and phase == "after" else self.current

    def write_original(self, data):
        self.events.append("write")
        self.current = data


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.run_dir = self.home / "run"
        self.run_dir.mkdir()
        self.backup = self.home / "system0.bin"
        self.backup.write_bytes(b"origin")
        (self.home / "boot0.bin").write_bytes(b"boot")
        self.d = Storage()
        adjust = patch.dict(
            usb.PARTITIONS,
            {"system0": (6, usb.sha(b"origin")), "boot0": (4, usb.sha(b"boot"))},
        )
        adjust.start()
        self.addCleanup(adjust.stop)

    def restore(self, confirm="还原原厂"):
        with redirect_stdout(io.StringIO()):
            usb.transaction(self.d, self.run_dir, self.backup, confirm)

    def test_precheck_restore_readback_boot(self):
        self.restore()
        self.assertEqual(
            self.d.events, ["check", "before", "check", "write", "after", "check"]
        )
        self.assertEqual(self.d.current, b"origin")

    def test_already_original(self):
        self.d.current = b"origin"
        self.restore()
        self.assertNotIn("write", self.d.events)
        self.assertEqual((self.run_dir / "system0.bin").read_bytes(), b"origin")

    def test_no_confirmation_mismatch_short_read(self):
        with self.assertRaises(usb.Stop):
            self.restore("")
        self.backup.write_bytes(b"edited")
        with self.assertRaises(usb.Stop):
            self.restore()
        self.assertEqual(self.d.events, [])
        self.backup.write_bytes(b"origin")
        self.d.current = b""
        with self.assertRaises(usb.Stop):
            self.restore()
        self.assertNotIn("write", self.d.events)

    def test_corrupt_readback_never_retries(self):
        self.d.corrupt = True
        with self.assertRaisesRegex(usb.Stop, "不确定"):
            self.restore()
        self.assertEqual(self.d.events.count("write"), 1)

    def test_board_mismatch_before_write(self):
        self.d.check = lambda wait: b"other"
        with self.assertRaises(usb.Stop):
            self.restore()
        self.assertEqual(self.d.events, [])

    def test_changed_boot_between_reads(self):
        self.d.check = Mock(side_effect=[b"boot", b"other"])
        with self.assertRaisesRegex(usb.Stop, "boot0"):
            self.restore()
        self.assertNotIn("write", self.d.events)

    def test_usb_rejects_other_commands_without_transport(self):
        link = object.__new__(usb.LibUSB)
        for request, data in [(0x34, b"unexpected"), (0x32, b"")]:
            with self.assertRaises(usb.Stop):
                link.control(0x40, request, 0, 2, data, 1)


def choices():
    for k in (1, 2, 3):
        for ids in itertools.combinations("156", k):
            yield "".join(ids)


class Checks(unittest.TestCase):
    def test_selection_and_storage_boundaries(self):
        self.assertEqual(quick.select("651"), "156")
        for bad in ("", "55", "15 ", "0", "16;", "2"):
            with self.assertRaises(quick.Error):
                quick.select(bad)
        self.assertEqual(quick.Space(46000, 37000, 9000).route("156", 2170880), "/tmp")
        self.assertEqual(quick.Space(36000, 24025, 7300).route("6", 2170880), "/data")
        self.assertEqual(quick.Space(35000, 12001, 5800).route("1", 2170880), "/data")
        for mem, tmp, data in (
            (34999, 30000, 9000),
            (46000, 24024, 9000),
            (46000, 30000, 5700),
        ):
            with self.assertRaises(quick.Error):
                quick.Space(mem, tmp, data).route("16", 2170880)

    def test_target_and_flash_mount(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            text = (
                (TOOL / "guard.sh")
                .read_text()
                .replace("/proc/mounts", str(root / "mounts"))
            )
            text = text.replace("[ ! -L /tmp ]", "[ ! -L . ]")
            override = """
id() { echo 0; }
uname() { echo aarch64; }
micocfg_model() { echo "$model"; }
uci() { echo "$rom"; }
fw_env() { if [ "$2" = board_id ]; then echo "$board"; else echo "$slot"; fi; }
ls() { echo "drwxr-xr-x 1 0"; }
target
"""
            mount = "/dev/mtdblock4 / squashfs ro 0 0\nubi0:data /data ubifs rw 0 0\n"
            for args, change in [
                ({}, mount),
                ({"rom": "1.94.13"}, mount),
                ({"board": "2"}, mount),
                ({"model": "S12A"}, mount),
                ({"slot": "boot1"}, mount),
                ({}, mount.replace(" ro ", " rw ")),
                ({}, mount.replace("ubifs", "tmpfs")),
                ({}, mount + "tmpfs /data/lx06-voice tmpfs rw 0 0\n"),
            ]:
                (root / "mounts").write_text(change)
                env = {"model": "LX06", "rom": "1.94.14", "slot": "boot0", "board": "3"}
                env.update(args)
                result = subprocess.run(
                    ["sh", "-c", text + override], env=env, check=False
                )
                self.assertEqual(result.returncode == 0, not args and change == mount)

    def test_transport_and_package(self):
        with self.assertRaises(quick.Error):
            quick.ssh_args("-oProxyCommand=test")
        self.assertIn("StrictHostKeyChecking=yes", quick.ssh_args("speaker"))
        for name in (
            "../a",
            "/tmp/a",
            "x.key",
            "a.img",
            "system0.bin",
            "saved/identity.json",
            "authorized_keys",
            "user/id_ed25519",
            "keys/known_hosts",
            "auth.headers",
            "saved/sdk_token",
            "lib.dylib",
            ".env",
            "foo\\bar",
        ):
            with self.assertRaises(ValueError):
                release.inspect(name, b"abc")
        with self.assertRaises(ValueError):
            release.inspect("ok", b"sk-" + b"0" * 32)

    def test_credential_refusal_no_write(self):
        speaker = Mock()
        speaker.files = {"base.tar": b"a"}
        with (
            patch.object(quick, "credential", side_effect=quick.Error("取消")),
            self.assertRaises(quick.Error),
        ):
            quick.install(
                speaker, quick.Status.parse("clean NEW NONE EMPTY NONE -"), "156"
            )
        speaker.stage.assert_not_called()
        speaker.task.assert_not_called()
        with patch.object(quick.http.client, "HTTPSConnection") as client:
            client.return_value.getresponse.return_value.status = 401
            for number in "15":
                with self.assertRaises(quick.Error):
                    quick.authorize(number, "placeholder")
            self.assertEqual(client.return_value.request.call_count, 2)

    def test_credential_hiding_and_syntax(self):
        with (
            patch.object(quick.getpass, "getpass", return_value="short"),
            patch.object(quick, "authorize") as validate,
        ):
            for number in "156":
                with self.assertRaises(quick.Error):
                    quick.credential(number)
            validate.assert_not_called()

    def test_resume_after_lost_connection(self):
        speaker = Mock()
        speaker.task.side_effect = ["KEY_STORED", "FULL_READY", "ACTIVE"]
        speaker.status.side_effect = [
            quick.Status.parse(s)
            for s in (
                "pending BASE NONE EMPTY START 15",
                "pending BASE NONE EMPTY READY 15",
                "active BASE NONE EMPTY READY 15",
            )
        ]
        with (
            patch.object(quick, "credential", return_value=b"example") as credential,
            redirect_stdout(io.StringIO()),
        ):
            quick.install(
                speaker, quick.Status.parse("pending BASE NONE EMPTY DOUBAO 15"), "15"
            )
        credential.assert_called_once_with("5")
        speaker.stage.assert_not_called()

    def test_resume_staged_muse_and_protect_active_installation(self):
        speaker = Mock()
        speaker.task.side_effect = ["FULL_READY", "VOICE_READY", "ACTIVE"]
        done = quick.Status.parse("active VOICE STAGED BOUND READY 6")
        speaker.status.side_effect = [
            quick.Status.parse("pending BASE STAGED BOUND READY 6"),
            done,
        ]
        with patch.object(quick, "credential") as ask, redirect_stdout(io.StringIO()):
            quick.install(
                speaker, quick.Status.parse("pending VOICE STAGED BOUND RESTART 6"), "6"
            )
            self.assertEqual(speaker.task.call_args_list[0].args, ("restart",))
            self.assertEqual(speaker.task.call_args_list[1].args, ("voice", b""))
            speaker.reset_mock()
            with self.assertRaises(quick.Error):
                quick.install(
                    speaker,
                    quick.Status.parse("active VOICE STAGED BOUND RESTART 6"),
                    "6",
                )
            speaker.task.assert_not_called()
            ask.assert_not_called()

    def test_partial_upload_keeps_previous_choice(self):
        status = quick.Status.parse("pending NEW NONE EMPTY NONE 56")
        speaker = Mock()
        with self.assertRaises(quick.Error):
            quick.install(speaker, status, "1")
        speaker.stage.assert_not_called()

    def test_all_model_combinations_and_second_install(self):
        for models in choices():
            speaker = Mock()
            speaker.files = {"base.tar": b"a", "voice.tar": b"v", "pair.tar": b"p"}
            speaker.space = quick.Space(45000, 31000, 8000)

            def state(
                kind="BASE",
                account="EMPTY",
                need="READY",
                hook="pending",
                models=models,
            ):
                return quick.Status(hook, kind, "NONE", account, need, models)

            steps = []
            replies = []
            for name, n in [("DEEPSEEK", "1"), ("DOUBAO", "5")]:
                if n in models:
                    steps.append(state(need=name))
                    replies.append("KEY_STORED")
            steps.extend([state(need="START"), state()])
            replies.append("FULL_READY")
            if "6" in models:
                steps.extend(
                    [
                        state(account="TOKEN"),
                        state(account="BOUND"),
                        state(account="BOUND"),
                    ]
                )
                replies.extend(
                    ["SDK_READY", "disabled", None, "disabled", "VOICE_READY"]
                )
                done = state("VOICE", "BOUND", hook="active")
            else:
                done = state(hook="active")
            speaker.task.side_effect = replies + ["ACTIVE"]
            speaker.status.side_effect = steps + [done]
            with (
                self.subTest(models=models),
                patch.object(quick, "credential", return_value=b"sample") as ask,
                patch("builtins.input", return_value=""),
                redirect_stdout(io.StringIO()),
            ):
                quick.install(
                    speaker, quick.Status.parse("clean NEW NONE EMPTY NONE -"), models
                )
                quick.install(speaker, done, models)
                speaker.stage.assert_called_once_with(models)
                self.assertEqual([c.args[0] for c in ask.call_args_list], list(models))


# 运行真实快装控制脚本。把设备目录、守护进程、音箱身份和 V8 的 ARM 程序换成本地替身。
class ChangeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data = self.root / "data"
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.data.mkdir()
        guard = (TOOL / "guard.sh").read_text()

        def substitute(s):
            return re.sub(r"/(data|tmp)/", lambda m: str(self.root) + m[0], s)

        guard = substitute(guard)
        guard = guard.replace("/etc/rc.local", str(self.root / "rc.local"))
        self.original = b"#!/bin/sh\nexit 0\n"
        guard = guard.replace(
            "d5bfb61d0c4792eaba38646f6e7651cc9fb573a1eb3f473218ca2f184f3a2b34",
            quick.sha(self.original),
        )
        guard += """
target() { :; }
sync() { :; }
private() { [ -d "$1" ] && [ ! -L "$1" ]; }
regular() { [ -f "$1" ] && [ ! -L "$1" ]; }
sample() { ram=45000; tmp=40000; data=9200; }
pidof() { return 1; }
sha256sum() { shasum -a 256 "$@"; }
"""
        self.put("guard.sh", guard)
        manager = substitute((TOOL / "manage.sh").read_text()).replace(
            str(self.tmp) + "/lx06-voice-change", "/tmp/lx06-voice-change"
        )
        self.put("manage.sh", manager)
        self.put("rc.local", str(self.data) + "/lx06-maintenance/ssh-start.sh\n")
        self.put("data/lx06-maintenance/ssh-start.sh", self.original.decode())
        self.put("data/lx06-maintenance/enabled", "lx06-maintenance-v1\n")
        self.put(
            "device.sh",
            """
. ./guard.sh
if absent "$F/models"; then echo 'NEW NONE EMPTY NONE -'; exit; fi
kind=BASE; account=EMPTY; stage=NONE
if ! absent "$D"; then account=BOUND; stage=STAGED; fi
if [ -f voice ]; then kind=VOICE; fi
need=READY; if [ ! -e running ]; then need=START; fi
echo "$kind $stage $account $need $(cat "$F/models")"
""",
        )
        self.put("voice-status.sh", "echo '123 VOICE_STANDBY_READY'\n")
        self.put(
            "session",
            """#!/bin/sh
case "$1" in
    start) touch running;;
    rollback) rm voice; echo 'JOB 999999 /tmp/lx06-voice-change.abcdef';;
    install) touch voice; echo 'JOB 999999 /tmp/lx06-voice-change.abcdef';;
esac
""",
        )
        (self.root / "session").chmod(0o700)

    def put(self, name, value="x"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def seed(self, models):
        self.put("data/lx06-quick/maintenance", self.original.decode())
        self.put("data/lx06-quick/selection", models)
        self.put("data/lx06-full/models", models)
        self.put("data/lx06-voice/voice-start.sh")
        (self.data / "lx06-doubao").mkdir()
        self.put(
            "data/lx06-route/manager.sh",
            """
. ./guard.sh
case "$1" in
    stop) rm running; mkdir -p "$PWD/tmp/lx06-full"; echo RESTORED >"$PWD/tmp/lx06-full/stopped";;
    start) [ ! -e fail ] || exit 1; touch running;;
    status) [ -e running ] && echo FULL_READY;;
esac
""",
        )
        self.put("running")
        if "1" in models:
            self.put("data/lx06-full/api_key")
        if "5" in models:
            self.put("data/lx06-doubao/voice.key")
            self.put("data/lx06-route/doubao-voice")
        if "6" in models:
            self.put("voice")
            self.put("data/lx06-muse/pairing.json")
            self.put("data/lx06-muse-voice-v7/voice.sh")
            if "5" in models:
                self.put("data/lx06-muse-voice-v7/doubao.xz")
        self.assertEqual(self.execute("enable"), "ACTIVE")

    def execute(self, *args, ok=True):
        p = subprocess.run(
            ["sh", "manage.sh", *args],
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        self.assertEqual(p.returncode == 0, ok, (p.returncode, p.stdout, p.stderr))
        return p.stdout.strip()

    def test_independent_then_full_removal(self):
        self.seed("156")
        self.assertEqual(self.execute("remove", "5"), "KEPT 16")
        self.assertFalse((self.data / "lx06-doubao/voice.key").exists())
        self.assertFalse((self.data / "lx06-muse-voice-v7/doubao.xz").exists())
        self.assertTrue((self.data / "lx06-muse/pairing.json").exists())
        self.assertEqual(self.execute("remove", "1"), "KEPT 6")
        self.assertFalse((self.data / "lx06-full/api_key").exists())
        self.assertEqual(self.execute("remove", "6"), "STOCK")
        self.assertEqual(
            (self.data / "lx06-maintenance/ssh-start.sh").read_bytes(), self.original
        )
        self.assertFalse((self.root / "running").exists())

    def test_resume_manager_after_staging(self):
        self.seed("16")
        (self.root / "voice").unlink()
        (self.root / "running").unlink()
        self.assertEqual(self.execute("inspect"), "active BASE STAGED BOUND START 16")
        self.assertEqual(self.execute("start"), "FULL_READY")
        self.assertTrue((self.root / "running").is_file())

    def test_disconnect_before_key_terminator(self):
        self.seed("1")
        result = subprocess.run(
            ["sh", "manage.sh", "replace", "1"],
            cwd=self.root,
            input=b"synthetic-incomplete",
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 66)
        self.assertEqual((self.data / "lx06-full/api_key").read_text(), "x")

    def test_remove_muse_only(self):
        self.seed("156")
        self.assertEqual(self.execute("remove", "6"), "KEPT 15")
        self.assertFalse((self.data / "lx06-muse").exists())
        self.assertTrue((self.data / "lx06-doubao/voice.key").exists())

    def test_interrupted_remove_rollback(self):
        self.seed("15")
        self.put("fail")
        self.execute("remove", "1", ok=False)
        self.assertTrue((self.data / "lx06-quick/change/api_key").exists())
        (self.root / "fail").unlink()
        self.assertEqual(self.execute("recover"), "ROLLED_BACK")
        self.assertTrue((self.data / "lx06-full/api_key").exists())
        self.assertEqual(self.execute("inspect"), "active BASE NONE EMPTY READY 15")

    def test_foreign_file_and_unknown_hook(self):
        self.seed("1")
        self.put("data/lx06-full/other")
        self.execute("remove", "1", ok=False)
        self.assertTrue((self.root / "running").exists())
        self.put("data/lx06-maintenance/ssh-start.sh", "changed")
        self.execute("inspect", ok=False)
