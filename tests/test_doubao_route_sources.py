"""Verify the persistent LX06 source bundle without Git, private inputs or a device."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTE = Path('device/doubao/route')
MANIFEST = ROUTE.parent / 'releases/duplex10-route.sha256'


class DoubaoRouteSourcesTest(unittest.TestCase):
    def test_source_only_build_and_digest_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'source'
            stage = Path(tmp) / 'stage'
            inputs = [Path(line.split('  ', 1)[1])
                      for line in (ROOT / MANIFEST).read_text().splitlines()]
            for name in [*inputs, MANIFEST, ROUTE / 'prepare.py', ROUTE / 'invocation.h',
                         ROUTE / 'dispatch.sh']:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)

            command = [sys.executable, str(root / ROUTE / 'prepare.py')]
            subprocess.run([*command, 'stage', stage], check=True)
            subprocess.run([*command, 'prepare', stage], check=True)
            client = Path('device/native_first_client.sh')
            self.assertIn('lx06_doubao_turn()', (stage / client).read_text())
            self.assertEqual((root / client).read_bytes(), (ROOT / client).read_bytes())
            modified = Path('device/native_asr/lx06_intent.h')
            (root / modified).write_text('changed')
            result = subprocess.run([*command, 'stage', Path(tmp) / 'bad'],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(f'LX06 route input mismatch: {modified}', result.stderr)
            self.assertFalse((Path(tmp) / 'bad' / modified).exists())
