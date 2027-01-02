"""快装故障注入。仅在临时文件系统运行控制脚本。"""

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import test_lx06_quickstart as fixtures

quick = fixtures.quick
usb = fixtures.usb
TOOL = fixtures.TOOL


class PowerLoss(unittest.TestCase):
    def setUp(self):
        self.sim = fixtures.ChangeTest()
        self.sim.setUp()
        self.addCleanup(self.sim.doCleanups)
        self.root = self.sim.root
        self.q = self.sim.data / "lx06-quick"
        self.retired = self.sim.data / ".lx06-quick-retired"
        self.call = self.sim.execute
        self.put = self.sim.put

    def stop_at(self, point, models, selection):
        self.sim.seed(models)
        script = self.root / "manage.sh"
        text = script.read_text()
        self.assertEqual(text.count(point), 1)
        script.write_text(text.replace(point, "kill -KILL $$\n        " + point))
        try:
            result = subprocess.run(
                ["sh", "manage.sh", "remove", selection],
                cwd=self.root,
                capture_output=True,
                check=False,
                timeout=10,
            )
            self.assertEqual(result.returncode, -9, result.stderr)
        finally:
            script.write_text(text)
        # 冷启动时临时文件系统和旧进程都消失。音箱持久目录不动。
        import shutil

        shutil.rmtree(self.sim.tmp)
        self.sim.tmp.mkdir()
        (self.root / "running").unlink(missing_ok=True)

    def test_full_remove_interrupted_after_rename(self):
        self.stop_at("        finish_retired\n        echo STOCK", "1", "1")
        self.assertTrue(self.retired.exists())
        self.assertIn("RETIRED", self.call("inspect"))
        self.assertEqual(self.call("recover"), "RECOVERED")
        self.assertFalse(self.retired.exists())
        self.assertEqual(self.call("inspect"), "clean NEW NONE EMPTY NONE -")

    def test_muse_half_uninstalled(self):
        self.stop_at('stash "$D" lx06-muse', "156", "6")
        self.assertFalse((self.root / "voice").exists())
        self.assertIn("ROLLBACK", self.call("inspect"))
        self.assertEqual(self.call("recover"), "ROLLED_BACK")
        self.assertEqual(self.call("inspect"), "active VOICE STAGED BOUND READY 156")
        self.assertTrue((self.sim.data / "lx06-muse/pairing.json").is_file())

    def test_no_inactive_hook(self):
        for line in ("# ", "echo ", "false && ", "exit 0\n", "cat <<EOF\n"):
            self.put(
                "rc.local",
                line + str(self.sim.data / "lx06-maintenance/ssh-start.sh") + "\n",
            )
            self.call("inspect", ok=False)

    def test_phone_unconfirmed(self):
        self.sim.seed("16")
        self.put("data/lx06-muse/identity.json")
        self.assertIn("UNCONFIRMED", self.call("inspect"))

    def test_stale_runtime(self):
        self.put("tmp/lx06-full/stopped")
        self.assertIn("REBOOT", self.call("inspect"))

    def result(self, action, *args):
        return subprocess.run(
            ["sh", "manage.sh", action, *args],
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=12,
        )

    def partial(self):
        self.put("data/lx06-quick/maintenance", self.sim.original.decode())
        self.put("data/lx06-quick/selection", "15")
        self.put("data/lx06-full/models", "15")
        self.put("data/lx06-route/manager.sh", "data")
        (self.sim.data / "lx06-doubao").mkdir()
        self.put("data/.voice-new.abcdef/files.tar", "test")
        self.put("data/.voice-new.abcdef/lx06-voice/boot.sh", "boot")
        self.put(
            "base.sha256",
            "".join(
                quick.sha(data.encode()) + "  " + name + "\n"
                for name, data in (
                    ("base.tar", "test"),
                    ("lx06-route/manager.sh", "data"),
                    ("lx06-voice/boot.sh", "boot"),
                )
            ),
        )
        self.put(
            "stage.sh",
            """
. ./guard.sh
for dir in "$F" "$O" "$E" "$B"; do absent "$dir" && mkdir "$dir" || exit 20; done
printf %s "$1" >"$F/models"
echo PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART
""",
        )

    def test_partial_resume(self):
        self.partial()
        self.assertIn("CLEANUP", self.call("inspect"))
        self.assertTrue((self.sim.data / "lx06-route/manager.sh").exists())
        self.call("stage", "6", ok=False)
        self.assertEqual(self.call("stage", "15"), "PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART")
        self.assertFalse((self.sim.data / ".voice-new.abcdef").exists())
        self.assertIn("pending BASE", self.call("inspect"))

    def test_partial_recover_and_foreign(self):
        self.partial()
        for name in (
            "lx06-route/other",
            "lx06-full/api_key",
            ".voice-new.abcdef/.hidden",
            "lx06-doubao/voice.key",
        ):
            with self.subTest(name=name):
                self.put("data/" + name)
                self.call("recover", ok=False)
                (self.sim.data / name).unlink()
        self.put("data/lx06-route/manager.sh", "different")
        self.call("recover", ok=False)
        self.put("data/lx06-route/manager.sh", "data")
        self.assertEqual(self.call("recover"), "RECOVERED")
        self.assertEqual(self.call("inspect"), "pending NEW NONE EMPTY NONE 15")
        self.assertEqual(self.call("stage", "15"), "PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART")

    def test_retired_preserves_unknown_files(self):
        self.stop_at("        finish_retired\n        echo STOCK", "1", "1")
        f = self.retired / "change/lx06-voice/other"
        f.write_text("owner file")
        self.call("recover", ok=False)
        self.assertEqual(f.read_text(), "owner file")
        f.unlink()
        f.symlink_to(self.root)
        self.call("recover", ok=False)
        self.assertTrue(f.is_symlink())
        f.unlink()
        (self.retired / "selection").write_text("6")
        self.call("recover", ok=False)
        self.assertTrue(self.retired.exists())

    def test_interrupted_partial_commit(self):
        self.stop_at('    finish_retired\n    echo "KEPT $rest"', "156", "6")
        self.assertEqual(self.call("recover"), "RECOVERED")
        self.assertIn("START 15", self.call("inspect"))

    def test_pause_before_second_muse_directory(self):
        self.stop_at('stash "$V" lx06-muse-voice-v7', "156", "6")
        self.assertIn("ROLLBACK", self.call("inspect"))
        self.assertEqual(self.call("recover"), "ROLLED_BACK")
        self.assertIn("STAGED BOUND READY 156", self.call("inspect"))

    def backup_fixture(self):
        etc = self.root / "rc.local"
        sp = object.__new__(quick.Speaker)
        sp.guard = (self.root / "guard.sh").read_text()

        def run(script):
            script = script.replace("/etc/rc.local", str(etc)).replace(
                "/data/lx06-stock", str(self.sim.data / "lx06-stock")
            )
            return quick.checked(
                subprocess.run(
                    ["sh", "-c", script],
                    cwd=self.root,
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
            )

        sp.run = run
        return sp, etc

    def test_rc_and_dual_backup(self):
        sp, etc = self.backup_fixture()
        hook = etc.read_bytes()
        stock = b"# synthetic stock\nexit 0\n"
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.object(quick, "RC_SHA", quick.sha(stock)),
            redirect_stdout(io.StringIO()) as out,
        ):
            etc.write_bytes(stock)
            sp.backup()
            etc.write_bytes(b"#!/bin/sh\n/bin/sh " + hook + b"exit 0\n")
            sp.backup()
            sp.backup()
            self.assertIn("含维护入口", out.getvalue())
            self.assertEqual(
                (self.root / "LX06-private/rc.local.original").read_bytes(), stock
            )
            self.assertEqual(
                (self.sim.data / "lx06-stock/rc.local").read_bytes(), stock
            )
            self.assertEqual(
                (self.root / "LX06-private/rc.local.maintenance").read_bytes(),
                etc.read_bytes(),
            )
            self.assertEqual(
                (self.sim.data / "lx06-stock/rc.local.maintenance").read_bytes(),
                etc.read_bytes(),
            )
            etc.write_bytes(b"echo " + hook)
            with self.assertRaisesRegex(quick.Error, "启动文件"):
                sp.backup()

    def test_multiline_rc_backup_keeps_the_whole_file(self):
        # 实测版在原文件上增加 22 行。用无功能的替身检查两端备份的字节范围。
        speaker, source = self.backup_fixture()
        stock = b"# start\n\n# end\nexit 0\n"
        addition = b"".join(f": # fixture {n}\n".encode() for n in range(22))
        maintained = stock.replace(b"# end", addition + b"# end")
        self.assertEqual(len(maintained.splitlines()), 26)
        historical = "c1635bd9481eed26e71dfe69f8c1c26421af59d4bf7e392151f586de79b63e78"
        self.assertIn(historical, speaker.guard)
        speaker.guard = speaker.guard.replace(historical, quick.sha(maintained))
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.object(quick, "RC_SHA", quick.sha(stock)),
            redirect_stdout(io.StringIO()),
        ):
            source.write_bytes(stock)
            speaker.backup()
            source.write_bytes(maintained)
            speaker.backup()
            source.write_bytes(maintained.replace(b"fixture 11", b"fixture 99"))
            with self.assertRaisesRegex(quick.Error, "启动文件"):
                speaker.backup()
        local = self.root / "LX06-private"
        remote = self.sim.data / "lx06-stock"
        self.assertEqual((local / "rc.local.original").read_bytes(), stock)
        self.assertEqual((remote / "rc.local").read_bytes(), stock)
        for folder in (local, remote):
            self.assertEqual((folder / "rc.local.maintenance").read_bytes(), maintained)

    def test_busy_and_space(self):
        self.sim.seed("1")
        self.put("tmp/native_first_busy")
        self.assertIn(b"LX06_ERROR BUSY", self.result("remove", "1").stderr)
        self.assertTrue((self.sim.data / "lx06-full/api_key").exists())
        (self.sim.tmp / "native_first_busy").unlink()
        (self.root / "running").unlink()
        self.put(
            "guard.sh",
            (self.root / "guard.sh").read_text()
            + "\nsample() { ram=1; tmp=1; data=1; }\n",
        )
        self.assertIn(b"LX06_ERROR SPACE", self.result("start").stderr)

    def test_muse_receipt_and_gateway(self):
        self.sim.seed("6")
        (self.q / "active").unlink()
        (self.root / "voice").unlink()
        (self.sim.data / "lx06-muse/pairing.json").unlink()
        self.put(
            "device.sh",
            (self.root / "device.sh")
            .read_text()
            .replace(
                "account=BOUND; stage=STAGED;",
                'if absent "$D/pairing.json"; then account=TOKEN; else account=BOUND; fi',
            ),
        )
        self.put("pair-off.sh", "exit 14\n")
        self.assertIn(b"LX06_ERROR GATEWAY", self.result("pair", "off").stderr)
        self.put("pair-off.sh", "exit 25\n")
        self.assertIn(b"LX06_ERROR BLUETOOTH", self.result("pair", "off").stderr)
        self.put("data/lx06-muse/identity.json")
        body = '. ./guard.sh\necho value >"$D/pairing.json"\necho PAIR_SAVED\n'
        self.put("pair-off.sh", body + "exit 29\n")
        self.assertIn(b"LX06_ERROR PHONE", self.result("pair", "off").stderr)
        self.assertFalse((self.q / "muse-auth").exists())
        status = quick.Status.parse(self.call("inspect"))
        with self.assertRaisesRegex(quick.Error, "手机授权"):
            quick.install(Mock(), status, "6")
        self.call("voice", ok=False)
        (self.sim.data / "lx06-muse/pairing.json").unlink()
        self.put("pair-off.sh", body)
        self.assertIn("PHONE_AUTHORIZED", self.call("pair", "off"))
        self.assertIn("BOUND", self.call("inspect"))
        self.put("data/lx06-muse/rejected.json")
        self.assertIn("UNCONFIRMED", self.call("inspect"))


class Messages(unittest.TestCase):
    def test_known_tags_no_private_output(self):
        for tag in quick.TAGS:
            result = subprocess.CompletedProcess(
                [], 1, stdout=b"", stderr=b"hidden\nLX06_ERROR " + tag.encode() + b"\n"
            )
            with self.assertRaises(quick.Error) as err:
                quick.checked(result)
            self.assertEqual(str(err.exception), quick.TAGS[tag])
        with self.assertRaises(quick.Error) as err:
            quick.checked(
                subprocess.CompletedProcess(
                    [], 1, stderr=b"hidden\nLX06_ERROR KEY extra"
                )
            )
        self.assertNotIn("hidden", str(err.exception))

    def test_separate_network_and_key(self):
        with patch.object(quick.http.client, "HTTPSConnection") as connection:
            client = connection.return_value
            client.getresponse.return_value.status = 403
            with self.assertRaisesRegex(quick.Error, "控制台"):
                quick.authorize("5", "dummy")
            client.request.side_effect = TimeoutError
            with self.assertRaisesRegex(quick.Error, "网络"):
                quick.authorize("1", "dummy")

    def test_incomplete_states_cannot_install(self):
        for state in (
            "clean NEW NONE EMPTY REBOOT -",
            "clean NEW NONE EMPTY RETIRED -",
            "active BASE NONE EMPTY ROLLBACK 156",
            "active VOICE STAGED UNCONFIRMED READY 6",
        ):
            speaker = Mock()
            s = quick.Status.parse(state)
            self.assertFalse(s.complete())
            with self.assertRaises(quick.Error):
                quick.install(speaker, s, "6")
            self.assertEqual(speaker.mock_calls, [])


class OwnerRestore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.registry = self.root / "records"
        self.device = fixtures.Storage(b"stock-B")
        self.device.identity = usb.owner_tag(b"synthetic-device-one")
        for change in (
            patch.dict(
                usb.PARTITIONS,
                {"boot0": (4, usb.sha(b"boot")), "system0": (7, usb.sha(b"stock-A"))},
            ),
            patch.object(usb, "FS_BYTES", 5),
            patch.object(usb, "FS_SHA", usb.sha(b"stock")),
        ):
            change.start()
            self.addCleanup(change.stop)
        self.source = self.run_device("backup", backup=True) / "system0.bin"
        self.record = self.source.with_name(usb.RECORD)
        self.device.events.clear()
        self.device.current = b"changed"

    def run_device(self, name, backup=False, confirm="还原原厂"):
        work = self.root / name
        work.mkdir()
        with redirect_stdout(io.StringIO()):
            usb.transaction(
                self.device,
                work,
                None if backup else self.source,
                confirm,
                registry=self.registry,
            )
        return work

    def test_own_tail_and_offline_after(self):
        out = self.run_device("restore")
        self.assertEqual(self.device.current, b"stock-B")
        self.assertEqual(
            self.device.events, ["check", "before", "check", "write", "after", "check"]
        )
        (out / "after.bin").write_bytes(self.device.current)
        self.assertEqual(
            usb.verified_backup(out / "after.bin", allow_readback=True), b"stock-B"
        )
        self.device.events.clear()
        self.run_device("again")
        self.assertNotIn("write", self.device.events)

    def test_record_change_missing_and_forged(self):
        with self.assertRaises(usb.Stop):
            self.run_device("cancel", confirm="")
        saved = self.record.read_bytes()
        self.record.unlink()
        with self.assertRaises(usb.Stop):
            self.run_device("missing")
        self.record.write_bytes(saved)
        self.source.write_bytes(b"stock-C")
        with self.assertRaises(usb.Stop):
            self.run_device("content")
        self.record.write_bytes(usb.make_record(b"stock-C", self.device.identity))
        with self.assertRaisesRegex(usb.Stop, "登记"):
            self.run_device("forged")
        self.assertEqual(self.device.events, [])

    def test_other_device_missing_or_changed_during_preflight(self):
        current = self.device.identity
        self.device.identity = usb.owner_tag(b"synthetic-device-two")
        with self.assertRaisesRegex(usb.Stop, "来源"):
            self.run_device("different")
        self.device.identity = None
        with self.assertRaises(usb.Stop):
            self.run_device("no-id")
        self.device.identity = current

        def read(phase):
            self.device.identity = usb.sha(b"different")
            return b"changed"

        self.device.read = read
        with self.assertRaisesRegex(usb.Stop, "身份"):
            self.run_device("switched")
        self.assertNotIn("write", self.device.events)

    def test_wrong_filesystem_and_short_read(self):
        with self.assertRaises(usb.Stop):
            self.run_device("not-stock", backup=True)
        self.assertFalse((self.root / "not-stock/system0.bin").exists())
        self.device.current = b"short"
        with self.assertRaises(usb.Stop):
            self.run_device("short")
        self.assertNotIn("write", self.device.events)
        for value in (b"", b"0" * 20, b"1234567890ab", b"default-device"):
            with self.assertRaises(usb.Stop):
                usb.owner_tag(value)

    def test_no_second_write_on_bad_readback(self):
        self.device.corrupt = True
        with self.assertRaisesRegex(usb.Stop, "不确定"):
            self.run_device("failed")
        self.assertEqual(self.device.events.count("write"), 1)

    def test_windows_diagnostics(self):
        windows = fixtures.windows_usb
        for code, state in [(10, "failed"), (22, "disabled"), (52, "unsigned")]:
            mock = fixtures.WindowsUSBTest().make(
                [windows.PREFIX + "fixture"], 0x400, code
            )
            self.assertEqual(mock.snapshot(), state)
        with (
            patch.object(windows.time, "sleep"),
            redirect_stdout(io.StringIO()),
            patch.object(windows.time, "monotonic", side_effect=[1, 2, 6]),
        ):
            self.assertEqual(
                windows.watch(Mock(side_effect=["missing", "absent"])), "lost"
            )


class Audit(unittest.TestCase):
    def test_bad_names_content_and_manifest(self):
        import audit_quick as audit

        for name in (
            "boot.img",
            "system0",
            "firmware.tar",
            "etc/init.d/done",
            "done-original",
            "usr/bin/foreign",
            "host_rsa",
            "id_ed25519",
            "rc.local",
            "vendor.dll",
            "key.pem",
            "boot0.gz",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit.scan(name, b"test")
            with self.assertRaises(ValueError):
                audit.scan(
                    "SHA256SUMS", (quick.sha(b"test") + "  " + name + "\n").encode()
                )
        for data in (
            b"hsqs" + bytes(24),
            b"ANDROID!" + bytes(20),
            b"\x7fELFdata",
            b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----",
            b"serial" + b"=synthetic1234",
            b"SN" + b": ABCD56789",
            b"mgst_" + b"T" * 43,
            b"/Us" + b"ers/someone/proj",
            b"/Vol" + b"umes/Drive/work",
            b"/ho" + b"me/test/files",
            b"C:" + b"\\Users\\Example\\files",
            *(
                b".".join(str(i).encode() for i in octets)
                for octets in [(192, 168, 1, 20), (10, 0, 0, 1), (172, 30, 5, 4)]
            ),
        ):
            with self.subTest(prefix=data[:3]), self.assertRaises(ValueError):
                audit.scan("safe.txt", data)
        with self.assertRaises(ValueError):
            audit.scan("session", b"\x7fELFabc", bundle=True, depth=1)
        with self.assertRaises(ValueError):
            audit.bundle_files({"SHA256SUMS": b"", "extra": b"extra"})

    def test_external_key_files_are_not_release_inputs(self):
        import zipfile

        import audit_quick as audit

        release = fixtures.release
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 模拟用户运行后的私有目录，不读取本机已有密钥。
            private = root / "home/.lx06-ssh/demo"
            private.mkdir(parents=True)
            secret = b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----\nsynthetic"
            (private / "owner").write_bytes(secret)
            (private / "owner.pub").write_bytes(b"synthetic public material")
            files = {"README.txt": "电脑上生成的登录密钥留在私有目录。".encode()}
            files["SHA256SUMS"] = release.manifest(files)
            with (
                patch.object(Path, "home", return_value=root / "home"),
                redirect_stdout(io.StringIO()),
            ):
                release.package(files, root / "dist")
                (archive,) = (root / "dist").glob("*.zip")
                self.assertEqual(audit.scan_zip(archive), 2)
            with zipfile.ZipFile(archive) as packed:
                self.assertCountEqual(
                    packed.namelist(), [archive.stem + "/" + n for n in files]
                )
            self.assertEqual((private / "owner").read_bytes(), secret)
            with self.assertRaises(ValueError):
                audit.scan("copy.txt", secret, bundle=True)

    def test_ssh_key_artifacts_not_allowed_in_manifests(self):
        import audit_quick as audit

        for name in (
            "config/ssh_host_ed25519_key",
            "config/ssh_host_rsa_key.pub",
            "dropbear_rsa_host_key",
            "dropbear_ecdsa_host_key",
            ".lx06-ssh/example/owner",
            "auth/owner.pub",
            "id_ecdsa",
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    audit.scan(name, b"synthetic")
                with self.assertRaises(ValueError):
                    audit.scan(
                        "SHA256SUMS", fixtures.release.manifest({name: b"synthetic"})
                    )

    def test_nested_binary(self):
        import audit_quick as audit

        release = fixtures.release
        for data in (b"\x7fELFforeign", b"hsqs-firmware"):
            tar = release.archive({"session": data}, set())
            files = {"tasks.tar": tar}
            files["SHA256SUMS"] = release.manifest(files)
            with self.assertRaises(ValueError):
                audit.bundle_files(files)
