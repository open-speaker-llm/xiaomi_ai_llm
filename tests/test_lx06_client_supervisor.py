"""Real process-group ownership; no speaker, credentials or native services."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Supervisor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='lx06-supervisor-')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.exe = self.path / 'supervisor'
        subprocess.run(['cc', '-Os', '-Wall', '-Wextra', '-Werror',
                        '-DCLIENT_GRACE_MS=200', str(ROOT/'device/lx06_full/client_supervisor.c'),
                        '-o', str(self.exe)], check=True, capture_output=True)

    def test_normal_exit_status_preserved(self):
        for rc in (0, 7):
            with self.subTest(rc=rc):
                p = subprocess.run([str(self.exe), '/bin/sh', '-c', f'exit {rc}'], timeout=5)
                self.assertEqual(p.returncode, rc)

    def test_stop_reaps_own_group_and_leaves_unrelated_child(self):
        beat = self.path/'heartbeat'
        grandchild = self.path/'grandchild.sh'
        grandchild.write_text('trap "" TERM\nwhile :; do echo x >> "$1"; sleep 0.02; done\n')
        leader = self.path/'leader.sh'
        leader.write_text('trap "" TERM\n/bin/sh "$1" "$2" &\nwait\n')
        p = subprocess.Popen([str(self.exe), '/bin/sh', str(leader), str(grandchild), str(beat)])
        other = subprocess.Popen(['sleep', '60'])
        try:
            for _ in range(150):
                if beat.exists() and beat.stat().st_size: break
                time.sleep(.02)
            self.assertTrue(beat.exists())
            p.terminate()
            self.assertEqual(p.wait(timeout=5), 0)
            before = beat.read_bytes(); time.sleep(.15)
            self.assertEqual(beat.read_bytes(), before)
            self.assertIsNone(other.poll())
        finally:
            if p.poll() is None: p.kill(); p.wait()
            other.terminate(); other.wait()

if __name__ == '__main__': unittest.main()
