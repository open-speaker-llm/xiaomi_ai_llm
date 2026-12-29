"""Run the public LX06 owner checks in an isolated source-only distribution."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile


TOOL = Path(__file__).resolve().parents[1] / "tools" / "lx06-ssh-setup"


class LX06PublicKitTests(unittest.TestCase):
    def test_archive_is_self_contained(self):
        with tempfile.TemporaryDirectory(prefix="lx06-public-") as workspace:
            root = Path(workspace)
            dist = root / "dist"
            env = {"HOME": workspace, "PATH": os.environ["PATH"], "LC_ALL": "C",
                   "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1"}
            subprocess.run([sys.executable, "-B", str(TOOL / "release.py"), "--out", str(dist)],
                           cwd=root, env=env, check=True, timeout=30, stdout=subprocess.DEVNULL)
            archive, = dist.glob("*.zip")
            checksum, name = archive.with_suffix(".zip.sha256").read_text().split()
            self.assertEqual((checksum, name), (hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name))
            files = {"LICENSE", ".gitignore", "README.md", "baseline.py", "lx06_ssh.py",
                     "test_lx06_ssh_setup.py", "release.py"}
            with zipfile.ZipFile(archive) as source:
                self.assertCountEqual(source.namelist(), [archive.stem + "/" + name for name in files])
                source.extractall(root)
            subprocess.run([sys.executable, "-B", "-m", "unittest", "-q", "test_lx06_ssh_setup"],
                           env=env, cwd=root / archive.stem, timeout=90, check=True)


if __name__ == "__main__":
    unittest.main()
