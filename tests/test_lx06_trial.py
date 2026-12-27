"""Run the trial installer against an isolated speaker. Never open an SSH connection."""

import argparse
import importlib.util
import io
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import unittest
from unittest.mock import patch

from test_lx06_full_support import FullSandbox, ROOT, SECRET


TOOLS = ROOT / 'tools/lx06-route'


def module(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / (name + '.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


pkg = module('build_package')
with patch.dict(sys.modules, build_package=pkg):
    bundle = module('bundle_trial')


class Trial(unittest.TestCase):
    def setUp(self):
        f = self.f = FullSandbox()
        self.addCleanup(f.close)
        self.speaker = f.tmp / 'lx06-route-package'
        self.full = f.tmp / 'lx06-full'
        self.key = f.data / 'lx06-full/api_key'
        shutil.rmtree(self.full)
        self.key.parent.rmdir()
        self.work = f.path / 'trial folder'
        self.work.mkdir()
        self.raw = f.path / 'package'
        self.raw.mkdir()
        payload = {'xzdec': b'decoder', 'core.tar.xz': pkg.archive({'fake': b'core'})}
        payload['payload.sha256'] = pkg.manifest(payload)
        tag = 'LX06_ROUTE_PACKAGE_V1 ' + pkg.sha(payload['payload.sha256'])
        payload['manager.sh'] = f'''#!/bin/sh
set -e
cd "$FIX/tmp"
case "$1" in
    start)
        mkdir -p lx06-full/manager.lock
        echo "{tag}" > lx06-full/package.id
        rm -f lx06-full/stopped
        echo START_REQUESTED ;;
    status)
        [ -d lx06-full/manager.lock ] || exit 1
        echo FULL_READY ;;
    stop)
        [ ! -f "$FIX/fail-stop" ] || exit 1
        rmdir lx06-full/manager.lock
        echo RESTORED > lx06-full/stopped ;;
esac
'''.encode()
        payload['install.sha256'] = pkg.manifest(payload)
        for name, data in payload.items():
            (self.raw / name).write_bytes(data)
        self.pin = pkg.sha(payload['install.sha256'])
        with patch.object(bundle, 'TRIAL_MANIFEST_SHA', self.pin):
            for name, data in bundle.installer(self.raw).items():
                (self.work / name).write_bytes(data)

        # Translate the device paths only inside the SSH boundary. Command stdin
        # is either the tar stream or a synthetic key, never actual credentials.
        f.tool('ssh', r'''#!/usr/bin/env python3
import os, re, sys
from pathlib import Path
fix = Path(os.environ['FIX'])
assert sys.argv[-2] == 'speaker'
assert len(sys.argv[-1].encode()) < 8192
with (fix / 'argv').open('a') as fp:
    fp.write(repr(sys.argv) + '\n')
cmd = re.sub(r'/(tmp|data|proc)/', lambda m: str(fix) + m.group(), sys.argv[-1])
cmd = cmd.replace('[ ! -L /tmp ]', '[ ! -L "$FIX/tmp" ]').replace(
    '[ ! -L /data ]', '[ ! -L "$FIX/data" ]')
if os.environ.get('TRUNCATE') and cmd.startswith('set -- stage') or (
        os.environ.get('TRUNCATE_CHECK') and cmd.startswith('set -- check')):
    sys.stdin.buffer.read()
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
os.execl('/bin/sh', 'sh', '-c', cmd)
''')
        loader = (ROOT / 'device/lx06_full/native_asr.sh').read_text()
        for var, path in re.findall(r'^(PNS|AIVS)=(/etc/init.d/\S+)', loader, re.M):
            loader = loader.replace(f'"${var}"', path)
        stock = dict(re.findall(r'hash_is (/\S+) ([0-9a-f]{64})', loader))
        self.assertEqual(len(stock), 8)
        real = shutil.which('sha256sum') or 'shasum -a 256'
        cases = ''.join(f'  {path}) echo "{digest}  $1";;\n' for path, digest in stock.items())
        f.tool('sha256sum', '''#!/bin/sh
case "$1" in
  "${MISSING_FILE:-missing}") exit 1;;
  "${CHANGED_FILE:-changed}") echo "bad  $1";;
''' + cases + '  *) exec ' + real + ' "$@";;\nesac\n')

    def run_helper(self, action, success=True, secret=SECRET, host='speaker', **env):
        run = subprocess.run(['bash', 'install.sh', action, host, '2222'], cwd=self.work,
                             env=dict(self.f.env, **env), input=secret + '\n', text=True,
                             capture_output=True, timeout=20)
        result = run.stdout + run.stderr
        self.assertNotIn(SECRET, result)
        if (self.f.path / 'argv').exists():
            self.assertNotIn(SECRET, (self.f.path / 'argv').read_text())
        self.assertEqual(run.returncode == 0, success, result)
        return result

    def test_mismatch_or_missing_space_writes_nothing(self):
        for name, value in [('FAKE_FIRMWARE', '1.94.13'), ('FAKE_SLOT', 'boot1'),
                            ('FAKE_BOARD', '2'), ('FAKE_MODEL', 'S12A'), ('FAKE_DATA_KB', '0')]:
            with self.subTest(name=name):
                out = self.run_helper('install', False, **{name: value})
                self.assertIn(value, out)
        (self.f.proc / 'mounts').write_text('/dev/mtdblock4 / squashfs rw 0 0\n')
        self.assertIn('rw', self.run_helper('install', False))
        self.assertFalse(self.speaker.exists())
        self.assertFalse(self.key.parent.exists())

    def test_offline_or_corrupt_never_contacts_device(self):
        self.run_helper('verify')
        self.run_helper('install', False, host='-oProxyCommand=foo')
        (self.work / 'trial.tar').write_bytes(b'bad')
        self.run_helper('install', False)
        self.assertFalse((self.f.path / 'argv').exists())

    def test_stock_mismatch_before_key_or_upload(self):
        for name, path in [('CHANGED_FILE', '/usr/bin/mico_aivs_lab'),
                           ('MISSING_FILE', '/etc/init.d/pns')]:
            out = self.run_helper('install', False, **{name: path})
            self.assertIn(path, out)
            self.assertFalse(self.speaker.exists())
            self.assertFalse(self.key.parent.exists())
        self.assertIn("清单不完整", self.run_helper('install', False, TRUNCATE_CHECK='1'))
        (self.work / 'stock.sha256').write_text('invalid')
        self.assertIn('stock.sha256', self.run_helper('install', False))
        self.assertFalse(self.speaker.exists())
        self.assertFalse(self.key.parent.exists())

    def test_read_only_firmware_report(self):
        with (self.f.proc / 'mounts').open('a') as mounts:
            mounts.write('tmpfs /etc/init.d/mico_aivs_lab tmpfs rw 0 0\n')
        for rom in ['1.94.13', '1.94.14', SECRET]:
            report = subprocess.run(
                ['sh', '-s'], input=(TOOLS / 'lx06-compare.sh').read_text().replace(
                    '/proc/mounts', str(self.f.proc / 'mounts')),
                env=dict(self.f.env, FAKE_FIRMWARE=rom, FAKE_BOARD=SECRET, FAKE_SLOT=SECRET,
                         CHANGED_FILE='/usr/bin/mico_aivs_lab', MISSING_FILE='/etc/init.d/pns'),
                capture_output=True, text=True, check=True)
            self.assertNotIn(SECRET, report.stdout + report.stderr)
            self.assertIn('rom=' + ('other' if rom == SECRET else rom), report.stdout)
            self.assertEqual(report.stdout.count('=same'), 5)
            self.assertIn('/usr/bin/mico_aivs_lab=different', report.stdout)
            self.assertIn('/etc/init.d/mico_aivs_lab=mounted', report.stdout)
            self.assertIn('pns=unreadable', report.stdout)
            self.assertNotIn('/data/', report.stdout)
            self.assertFalse(self.speaker.exists())
            self.assertFalse(self.key.parent.exists())
            self.assertEqual(self.f.calls(), [])

    def test_check_read_only_and_invalid_key(self):
        self.run_helper('check')
        self.run_helper('install', False, secret='short')
        self.assertFalse(self.key.parent.exists())
        self.assertFalse(self.speaker.exists())

    def test_foreign_package_and_low_memory(self):
        self.speaker.mkdir(mode=0o700)
        (self.speaker / 'private').write_text('keep')
        self.run_helper('install', False)
        self.run_helper('clean', False)
        self.assertEqual((self.speaker / 'private').read_text(), 'keep')
        shutil.rmtree(self.speaker)
        (self.f.proc / 'meminfo').write_text('MemAvailable: 34999 kB\n')
        self.assertIn('35000', self.run_helper('install', False))
        self.assertFalse(self.speaker.exists())
        self.assertFalse(self.key.parent.exists())

    def test_incomplete_upload_removes_only_its_own_files(self):
        self.run_helper('install', False, TRUNCATE='yes')
        self.assertFalse(self.key.parent.exists())
        self.assertFalse(self.speaker.exists())

    def test_install_stop_and_remove_key(self):
        self.assertIn('FULL_READY', self.run_helper('install'))
        self.assertEqual(self.key.read_text(), SECRET)
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
        self.run_helper('status')
        self.run_helper('clean', False)
        (self.f.path / 'fail-stop').touch()
        self.run_helper('stop', False)
        self.assertTrue(self.key.exists())
        (self.f.path / 'fail-stop').unlink()
        self.run_helper('stop')
        self.run_helper('clean')
        self.assertFalse(self.speaker.exists())
        self.assertFalse(self.key.exists())

    def test_existing_key_is_preserved(self):
        self.key.parent.mkdir(mode=0o700)
        self.key.write_text(SECRET)
        self.key.chmod(0o600)
        self.run_helper('install', secret='')
        self.run_helper('stop')
        self.run_helper('clean')
        self.assertEqual(self.key.read_text(), SECRET)

    def test_changed_key_and_different_package_are_not_removed(self):
        self.run_helper('install')
        self.run_helper('stop')
        self.key.write_text('different-key-123456')
        self.run_helper('clean', False)
        self.assertEqual(self.key.read_text(), 'different-key-123456')
        (self.speaker / 'manager.sh').write_text('exit 0')
        self.run_helper('stop', False)
        self.assertTrue(self.speaker.exists())

    def test_refuse_symlinks(self):
        self.speaker.symlink_to(self.work)
        self.run_helper('install', False)
        self.speaker.unlink()
        self.key.parent.symlink_to(self.work)
        self.run_helper('install', False)
        self.assertFalse((self.work / 'api_key').exists())

    def test_bundle_has_closed_device_file_list_and_rejects_tampering(self):
        (self.raw / 'api_key').write_text(SECRET)
        with patch.object(bundle, 'TRIAL_MANIFEST_SHA', self.pin):
            archive = bundle.installer(self.raw)['trial.tar']
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                self.assertEqual(set(tar.getnames()), set(bundle.PAYLOAD) | {'install.sha256'})
            (self.raw / 'manager.sh').write_text('exit 0')
            with self.assertRaises(ValueError):
                bundle.installer(self.raw)

    def test_public_reproduction_cannot_publish_changed_build(self):
        files = {name: name.encode() for name in pkg.COMPONENTS}
        files['route-components.sha256'] = pkg.manifest(files)
        for name, data in files.items():
            (self.raw / name).write_bytes(data)
        args = argparse.Namespace(output=self.f.path / 'new', reproduce_trial=True, backend="deepseek", web_search="off",
                                  abi_receipt=None, abi_log=None, shared_runtime=None,
                                  components=self.raw, ettsc=self.raw / 'xzdec', decoder=self.raw / 'xzdec')
        with patch.object(pkg, 'ETTSC_SHA', pkg.sha(b'decoder')), \
                patch.object(pkg, 'DECODER_SHA', pkg.sha(b'decoder')):
            with self.assertRaisesRegex(ValueError, 'trial differs'):
                pkg.build(args)
        self.assertFalse(args.output.exists())
        args.reproduce_trial = False
        with self.assertRaisesRegex(ValueError, 'abi-receipt'):
            pkg.build(args)
