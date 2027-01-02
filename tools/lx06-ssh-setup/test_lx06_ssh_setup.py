"""硬件隔离测试。只使用临时文件、一次性测试密钥、ssh -G 和模拟登录。"""

import contextlib
import hashlib
import io
import ipaddress
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import baseline
import lx06_ssh as app
import release


HOST = str(ipaddress.IPv4Address(0x0A00002A))  # 合成地址，不建立连接
REAL_RUN = subprocess.run


def run_cli(*args):
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        code = app.main(list(args))
    return code, stream.getvalue()


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lx06 offline ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        changes = mock.patch.dict(os.environ, {"HOME": str(self.root)})
        changes.start()
        self.addCleanup(changes.stop)


class OfflineTests(Isolated):
    def test_without_device_never_runs_programs(self):
        with mock.patch.object(subprocess, "run") as call:
            code, output = run_cli("check", "--model", "LX06", "--firmware", "1.94.41")
        self.assertEqual(3, code)
        self.assertIn("result=outside", output)
        call.assert_not_called()
        self.assertEqual([], list(self.root.iterdir()))

    def test_unknown_board_or_slot_not_assumed(self):
        self.assertEqual("incomplete", baseline.report("LX06", "1.94.14")[0])
        self.assertEqual("incomplete", baseline.report("LX06", "1.94.14", "3")[0])
        self.assertEqual("declared-match", baseline.report("LX06", "1.94.14", "3", "boot0")[0])
        for board, slot in (("2", "boot0"), ("3", "boot1")):
            self.assertEqual("outside", baseline.report("LX06", "1.94.14", board, slot)[0])

    def test_report_omits_user_inputs_and_paths(self):
        poison = "FAKE_SENSITIVE_INPUT"
        status, output = baseline.report(poison, poison, poison, poison, self.root / poison)
        self.assertEqual("outside", status)
        self.assertNotIn(poison, output)
        self.assertNotIn(str(self.root), output)

    def test_backups_are_optional_and_exact(self):
        image = self.root / "example"
        image.write_bytes(b"synthetic")
        table = {"boot0": (9, hashlib.sha256(b"synthetic").hexdigest())}
        with mock.patch.object(baseline, "PARTITIONS", table):
            for data, expected in ((b"synthetic", "same"), (b"synThetic", "different"),
                                   (b"short", "different"), (b"synthetic+", "different")):
                image.write_bytes(data)
                status, output = baseline.report("LX06", "1.94.14", "3", "boot0", image)
                self.assertEqual(expected == "same", status == "declared-match")
                self.assertIn("boot0=" + expected, output)
                self.assertNotIn(str(image), output)

    def test_voice_comparison_uses_only_fixed_paths(self):
        self.assertEqual(8, len(baseline.VOICE_FILES))
        table = {key: hashlib.sha256(key.encode()).hexdigest() for key in baseline.VOICE_FILES}
        for name in table:
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(name.encode())
        (self.root / "other").write_text("ignored")
        with mock.patch.object(baseline, "VOICE_FILES", table):
            status, text = baseline.report("LX06", "1.94.41", "3", "boot0", rootfs=self.root)
            self.assertEqual("outside", status)
            self.assertEqual(8, text.count("=same"))
            self.assertNotIn("ignored", text)
            (self.root / next(iter(table))).unlink()
            status, text = baseline.report("LX06", "1.94.14", "3", "boot0", rootfs=self.root)
            self.assertEqual("outside", status)
            self.assertEqual(1, text.count("=unreadable"))

    def test_links_and_pipes_do_not_get_read(self):
        source = self.root / "original"
        source.write_bytes(b"test")
        (self.root / "link").symlink_to(source)
        (self.root / "nested").symlink_to(self.root, target_is_directory=True)
        os.link(source, self.root / "hardlink")
        os.mkfifo(self.root / "fifo")
        for name in ("link", "nested/original", "hardlink", "fifo", "missing", "../a", "/a", ""):
            self.assertEqual("unreadable", baseline.compare_at(self.root, name, ""))


def dummy_key(path):
    REAL_RUN(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(path)],
             check=True, umask=0o077)
    path.with_name(path.name + ".pub").chmod(0o600)


class LocalIdentityTests(Isolated):
    def setUp(self):
        super().setUp()
        self.folder = app.profile("desk", create=True)
        dummy_key(self.folder / "owner")
        dummy_key(self.root / "speaker")
        self.public = self.root / "speaker.pub"
        self.fp = app.public_identity(self.public.read_bytes())[1]

    def bind(self, port=2222):
        with contextlib.redirect_stdout(io.StringIO()):
            app.bind("desk", HOST, port, self.public, self.fp)

    def test_real_generation_and_non_overwrite(self):
        def generate(args, **kwargs):
            if args[0] == "ssh-keygen" and "-t" in args:
                args = args + ["-N", ""]  # 测试环境明确使用一次性无口令密钥
            return REAL_RUN(args, **kwargs)

        with mock.patch.object(subprocess, "run", side_effect=generate):
            code, text = run_cli("init", "--name", "new")
            self.assertEqual(0, code, text)
            self.assertEqual(2, run_cli("init", "--name", "new")[0])
        folder = app.profile("new")
        self.assertNotEqual(app.owner_identity(self.folder), app.owner_identity(folder))
        self.assertEqual(0o700, folder.stat().st_mode & 0o777)
        for name in ("owner", "owner.pub"):
            self.assertEqual(0o600, (folder / name).stat().st_mode & 0o777)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn(str(self.root), text)

    def test_unsafe_profile_rejected(self):
        for name in ("", ".", "..", "../name", "part/name", "a space", "-oOption"):
            with self.assertRaises(app.SetupError):
                app.profile(name)
        link = self.folder.parent / "other"
        link.symlink_to(self.folder)
        with self.assertRaises(app.SetupError):
            app.profile("other")
        self.folder.chmod(0o755)
        with self.assertRaises(app.SetupError):
            app.profile("desk")

    def test_invalid_key_rejected(self):
        for data in (b"", b"plain", self.public.read_bytes() * 2, b"ssh-rsa !!!\n",
                     b"ssh-rsa YWJj\n", b"command=abc " + self.public.read_bytes()):
            with self.assertRaises(app.SetupError):
                app.public_identity(data)

    def test_wrong_fingerprint_and_user_key_cannot_be_bound(self):
        with self.assertRaises(app.SetupError):
            app.bind("desk", HOST, 22, self.public, "SHA256:wrong")
        with self.assertRaises(app.SetupError):
            app.bind("desk", HOST, 22, self.folder / "owner.pub", app.owner_identity(self.folder)[1])
        self.assertFalse((self.folder / "known_hosts").exists())

    def test_only_private_ipv4_and_valid_ports(self):
        for value in (0x7F000001, 0xFFFFFFFF, 0xCB007105, 0, 0xA9FE0001):
            with self.assertRaises(app.SetupError):
                app.endpoint(str(ipaddress.IPv4Address(value)), 22)
        for value in ("example.org", "::1", "root@host", "host -oProxyCommand=bad"):
            with self.assertRaises(app.SetupError):
                app.endpoint(value, 22)
        for port in (-2, 0, 65536):
            with self.assertRaises(app.SetupError):
                app.endpoint(HOST, port)

    def test_pin_permissions_format_and_overwrite(self):
        self.bind()
        record = self.folder / "known_hosts"
        self.assertEqual(0o600, record.stat().st_mode & 0o777)
        self.assertEqual(3, len(record.read_bytes().split()))
        self.assertEqual((HOST, 2222), app.pinned_target(self.folder))
        before = record.read_bytes()
        with self.assertRaises(app.SetupError):
            self.bind(22)
        self.assertEqual(before, record.read_bytes())
        record.write_bytes(before + before)
        with self.assertRaises(app.SetupError):
            app.pinned_target(self.folder)

    def test_standard_port_no_brackets(self):
        self.bind(22)
        self.assertEqual((HOST, 22), app.pinned_target(self.folder))
        self.assertTrue((self.folder / "known_hosts").read_text().startswith(HOST + " "))

    def test_bad_key_mode_or_symlink_prevents_verification(self):
        self.bind()
        owner = self.folder / "owner"
        owner.chmod(0o644)
        with mock.patch.object(subprocess, "run") as call:
            with self.assertRaises(app.SetupError):
                app.verify("desk")
            owner.unlink()
            owner.symlink_to(self.root / "speaker")
            with self.assertRaises(app.SetupError):
                app.verify("desk")
            call.assert_not_called()

    def test_openssh_config_only_and_no_implicit_keys(self):
        self.bind()
        for legacy in (True, False):
            args = app.ssh_args(HOST, 2222, legacy)
            self.assertEqual(legacy, "HostKeyAlgorithms=+ssh-rsa" in args)
            config = REAL_RUN(["ssh", "-G", *args[1:]], cwd=self.folder,
                              capture_output=True, text=True, check=True).stdout.splitlines()
            self.assertEqual(["identityfile ./owner"], [x for x in config if x.startswith("identityfile ")])
            self.assertIn("userknownhostsfile ./known_hosts", config)
            self.assertIn("preferredauthentications publickey", config)
            self.assertIn("identityagent none", config)
            self.assertTrue(set(config) & {"stricthostkeychecking yes", "stricthostkeychecking true"})

    def simulated(self, stdout, returncode=0, stderr=b""):
        calls = []

        def invoke(args, **kwargs):
            if args[0] == "ssh-keygen":
                return REAL_RUN(args, **kwargs)
            self.assertEqual("ssh", args[0])
            calls.append(args)
            return subprocess.CompletedProcess(args, returncode, stdout, stderr)

        with mock.patch.object(subprocess, "run", side_effect=invoke):
            code, text = run_cli("verify", "--name", "desk")
        self.assertEqual(1, len(calls))
        self.assertEqual(app.IDENTITY_CHECK, calls[0][-1])
        self.assertNotIn("SECRET_TEST", text)
        return code, text

    def test_verify_requires_complete_identity(self):
        self.bind()
        good = b"0\nLX06\n1.94.14\n3\nboot0\nmtdblock4-ro\n"
        self.assertEqual(0, self.simulated(good)[0])
        for field in good.splitlines():
            self.assertEqual(2, self.simulated(good.replace(field, b"SECRET_TEST", 1))[0])
        self.assertEqual(2, self.simulated(good + b"SECRET_TEST")[0])

    def test_shell_probe_parses_only_one_readonly_root(self):
        # 在本机以合成数据执行固定的只读命令，模拟 fw_env 输出没有换行的情形。
        mocks = """
id() { echo 0; }
micocfg_model() { echo LX06; }
uci() { echo 1.94.14; }
fw_env() {
    case "$2" in
        board_id) printf 3 ;;
        boot_part) printf boot0 ;;
        *) return 1 ;;
    esac
}
"""
        program = mocks + app.IDENTITY_CHECK.replace("/proc/mounts", "./mounts")
        valid = "/dev/mtdblock4 / squashfs ro,noatime 0 0\n"
        for mounts in (valid, valid * 2, valid.replace("ro,", "rw,"),
                       valid.replace("ro,", "ro,rw,"), valid.replace("block4", "block5")):
            (self.root / "mounts").write_text(mounts)
            result = REAL_RUN(["sh", "-c", program], cwd=self.root, capture_output=True, check=True)
            self.assertEqual(mounts == valid, result.stdout.endswith(b"mtdblock4-ro\n"))

    def test_failed_login_does_not_retry_or_leak_diagnostics(self):
        self.bind()
        for reason in (b"Host key verification failed.", b"Permission denied", b"Connection refused"):
            code, text = self.simulated(b"SECRET_TEST", 255, reason + b" SECRET_TEST")
            self.assertEqual(2, code)
            self.assertNotIn(HOST, text)


class PackagingTests(Isolated):
    def test_source_only_and_reproducible(self):
        folder = self.root / "source"
        folder.mkdir()
        for name in release.FILES:
            shutil.copyfile(HERE / name, folder / name)
        first = release.build(folder)
        sentinel = os.urandom(32).hex().encode()
        for ignored in ("owner", ".env", "private.dylib", "firmware.img", "record.log"):
            (folder / ignored).write_bytes(sentinel)
        second = release.build(folder)
        self.assertTrue(first == second, "夹带私有文件导致打包结果发生变化")
        with zipfile.ZipFile(io.BytesIO(second)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual([release.NAME + "/" + x for x in release.FILES], archive.namelist())
            for name in archive.namelist():
                self.assertFalse(sentinel in archive.read(name), name)

    def test_bad_source_rejected_before_output(self):
        for name in release.FILES:
            (self.root / name).write_bytes(b"example")
        target = self.root / "baseline.py"
        for bad in (b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----", b"ssh-rsa " + b"A" * 64,
                    HOST.encode(), b"\0binary", b"/Users" + b"/someone/folder"):
            target.write_bytes(bad)
            with self.assertRaises(release.ReleaseError):
                release.publish_local(self.root, self.root / "out")
            self.assertFalse((self.root / "out").exists())
        target.unlink()
        target.symlink_to(self.root / "LICENSE")
        with self.assertRaises(OSError):
            release.build(self.root)

    def test_checksum_and_no_overwrite(self):
        path = release.publish_local(HERE, self.root / "release")
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(sha + "  " + path.name + "\n", Path(str(path) + ".sha256").read_text())
        with self.assertRaises(FileExistsError):
            release.publish_local(HERE, path.parent)


if __name__ == "__main__":
    unittest.main()
