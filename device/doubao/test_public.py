"""用临时目录回放公开首装，不访问设备。参数为共享输入目录和豆包输出目录。"""
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_public as stage

sys.path.insert(0, str(stage.ROOT / "tools/lx06-route"))
import build_package as pkg

PATHS = None


class PublicStage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PATHS is None:
            raise unittest.SkipTest("需要公开构建的两个输出目录")
        cls.data = stage.bundle(*PATHS)
        cls.command = stage.command(cls.data)

    def simulate(self, root, data, stock="same"):
        # 使用真实 tar、文件权限和摘要检查。替身只提供硬件、容量和锁。
        body = self.command.replace('/data', './data').replace('/tmp/', './tmp/')
        body = body.replace('mktemp -d ./data/', 'mktemp -d ./')
        body = body[:body.index('[ "$(id -u)"')] + r'''
id() { echo 0; }
flock() { :; }
sync() { :; }
df() { echo disk 102400 0 102400; }
sha256sum() { shasum -a 256 "$@"; }
''' + body[body.index('[ "$(id -u)"'):]
        # 不在主机上运行固件命令。保留输出的完整逐行比较。
        start = body.index("compare_stock() {")
        end = body.index("result=$(compare_stock)")
        expected = body.split('[ "$result" = \x27', 1)[1].split("\x27 ]", 1)[0]
        self.assertEqual(expected.count("=same"), 8)
        body = body[:start] + "compare_stock() { echo '" + expected.replace(
            "=same", "=" + stock, 1) + "'; }\n" + body[end:]
        return subprocess.run(["sh", "-c", body], cwd=root, input=data,
                              capture_output=True, timeout=15)

    def test_files_and_repeat(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp, 'data')
            dest.mkdir()
            first = self.simulate(temp, self.data)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), [
                "lx06-doubao", "lx06-full", "lx06-route", "lx06-voice"])
            self.assertEqual({p.name for p in (dest / "lx06-full").iterdir()}, {"core.tar.xz", "xzdec"})
            with tarfile.open(dest / "lx06-full/core.tar.xz") as core:
                self.assertEqual(core.getnames(), ["ettsc"])
                self.assertEqual(pkg.sha(core.extractfile("ettsc").read()), pkg.TRIAL_ETTSC_SHA)
            self.assertEqual(self.simulate(temp, self.data).returncode, 14)
            self.assertEqual((dest / "lx06-voice/boot.sh").stat().st_mode & 0o777, 0o700)

    def test_stock_or_transfer_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp, 'data')
            dest.mkdir()
            self.assertEqual(self.simulate(temp, self.data, "different").returncode, 12)
            self.assertEqual(self.simulate(temp, self.data[:-1]).returncode, 17)
            self.assertEqual(list(dest.iterdir()), [])

    def test_no_private_material(self):
        with tarfile.open(fileobj=io.BytesIO(self.data)) as tar:
            expected = {"lx06-route/" + name for name in stage.ROUTE}
            expected.update({"lx06-full/xzdec", "lx06-full/core.tar.xz",
                             "lx06-voice/boot.sh", "lx06-voice/voice-start.sh"})
            self.assertEqual(set(tar.getnames()), expected)
            self.assertTrue(all(item.isfile() for item in tar))

    def test_abi_and_shared_are_pinned(self):
        inputs, out = PATHS
        with tarfile.open(out / "persistent/core.tar.xz") as tar:
            core = {n: tar.extractfile(n).read() for n in tar.getnames() if n != "manifest.sha256"}
        args = (inputs / "shared", pkg.read(inputs / "ettsc"), pkg.read(inputs / "shared/xzdec"))
        pkg.check_public("duplex10", core, *args)
        with self.assertRaises(ValueError):
            pkg.check_public("muse-v7", core, *args)
        with self.assertRaises(ValueError):
            pkg.check_public("duplex10", dict(core, extra=b"unverified"), *args)
        with tempfile.TemporaryDirectory() as temp:
            shared = Path(temp)
            (shared / "core.tar.xz").write_bytes(pkg.archive({"ettsc": args[1], "extra": b"test"}))
            with self.assertRaises(ValueError):
                pkg.check_public("duplex10", core, shared, *args[1:])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("请传入共享输入目录和豆包公开输出目录")
    PATHS = tuple(Path(p).resolve() for p in sys.argv[1:])
    del sys.argv[1:]
    unittest.main(verbosity=2)
