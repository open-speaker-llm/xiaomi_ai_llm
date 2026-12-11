"""Independent same-boot identity proof checks; synthetic local filesystem only."""
import hashlib
import os
import re
import shlex
import subprocess
import unittest

from test_lx06_full_support import FullSandbox, ROOT, BOOT, TOKEN


class SessionIdentity(unittest.TestCase):
    def setUp(self):
        self.f = FullSandbox()
        self.addCleanup(self.f.close)
        common = self.f.translated((ROOT / 'device/lx06_full/common.sh').read_text())
        common = common.replace('[ ! -L /tmp ]', '[ ! -L "$FIX/tmp" ]').replace('[ ! -L /data ]', '[ ! -L "$FIX/data" ]')
        self.f.put('common.sh', common)
        self.f.manifest(['common.sh'])
        payload = self.f.data / 'lx06-full/payload.sha256'
        payload.write_text('synthetic closed payload\n')
        payload.chmod(0o600)
        self.payload_sha = hashlib.sha256(payload.read_bytes()).hexdigest()
        package = self.f.tmp / 'lx06-full/package.id'
        package.write_text('LX06_FULL_PACKAGE_V1 ' + self.payload_sha + '\n')
        package.chmod(0o600)
        self.core_sha = hashlib.sha256((self.f.runtime / 'manifest.sha256').read_bytes()).hexdigest()

    def run_identity(self, mutation='', suffix='full_session_identity'):
        # Real production full_owner parses a synthetic proc stat for this shell
        # only. A different PID has no stat, so PID substitution cannot pass.
        prelude = f'''
umask 077
. {shlex.quote(str(self.f.runtime / 'common.sh'))}
mkdir "$FIX/proc/$$"
printf '%s (synthetic) S ' "$$" > "$FIX/proc/$$/stat"
n=0; while [ "$n" -lt 18 ]; do printf '0 ' >> "$FIX/proc/$$/stat"; n=$((n+1)); done
printf '1001\n' >> "$FIX/proc/$$/stat"
printf 'LX06_FULL_MANAGER_V1 {BOOT} %s 1001 {TOKEN} {self.core_sha}\n' "$$" > "$RUN/manager.owner"
printf 'LX06_FULL_IDENTITY_V1 {BOOT} %s 1001 {TOKEN} {self.core_sha} {self.payload_sha} LX06 1.94.14 3 boot0\n' "$$" > "$RUN/identity.proof"
'''
        return subprocess.run(['/bin/sh', '-c', prelude + mutation + '\n' + suffix],
                              env=self.f.env, capture_output=True, timeout=8)

    def test_valid_session_never_reads_nand_again(self):
        self.f.tool('fw_env', '#!/bin/sh\necho FORBIDDEN_NAND >> "$FIX/calls"\nexit 9\n')
        result = self.run_identity()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.f.calls(), [])

    def test_publication_requires_this_shell_strong_identity_and_never_overwrites(self):
        result = self.run_identity('rm "$RUN/identity.proof"',
            f'full_publish_identity {self.payload_sha}; rc=$?; [ ! -e "$RUN/identity.proof" ] || exit 99; exit "$rc"')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotEqual(result.returncode, 99)
        result = self.run_identity('rm "$RUN/identity.proof"',
            f'full_identity && full_publish_identity {self.payload_sha} && full_session_identity')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.f.run / 'identity.proof').stat().st_mode & 0o777, 0o600)
        result = self.run_identity('',
            f'full_identity && full_publish_identity {self.payload_sha}')
        self.assertNotEqual(result.returncode, 0)
        result = self.run_identity('rm "$RUN/identity.proof"; ln -s "$RUN/absent" "$RUN/identity.proof"',
            f'full_identity && full_publish_identity {self.payload_sha}')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.f.run / 'identity.proof').is_symlink())
        self.assertFalse((self.f.run / 'absent').exists())

    def test_old_boot_pid_ticks_token_core_and_payload_are_rejected(self):
        changes = {
            'boot': f"sed 's/{BOOT}/00000000-0000-0000-0000-000000000000/'",
            'pid': "awk '{$3=999999; print}'",
            'ticks': "awk '{$4=1002; print}'",
            'token': "awk '{$5=\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"; print}'",
            'core': "awk '{$6=\"" + 'a' * 64 + "\"; print}'",
            'payload': "awk '{$7=\"" + 'b' * 64 + "\"; print}'",
            'board': "awk '{$10=4; print}'",
            'slot': "awk '{$11=\"boot1\"; print}'",
        }
        for name, transform in changes.items():
            with self.subTest(name=name):
                mutation = transform + ' "$RUN/identity.proof" > "$RUN/changed"; mv "$RUN/changed" "$RUN/identity.proof"'
                self.assertNotEqual(self.run_identity(mutation).returncode, 0)

    def test_changed_live_identity_or_root_mount_is_rejected(self):
        for mutation in (
            'export FAKE_MODEL=S12A',
            'export FAKE_FIRMWARE=other',
            'echo "/dev/mtdblock4 / squashfs rw 0 0" > "$FIX/proc/mounts"',
            'echo changed >> "$R/manifest.sha256"',
            'echo changed >> "$DATA/payload.sha256"',
            'echo "88 1 0:88 / $R ro - tmpfs foreign ro" > "$FIX/proc/self/mountinfo"',
            'echo "88 1 0:88 / $DATA ro - tmpfs foreign ro" > "$FIX/proc/self/mountinfo"',
        ):
            with self.subTest(mutation=mutation):
                # Each change remains isolated, including manifest/mount writes.
                case = SessionIdentity(); case.setUp()
                try:
                    self.assertNotEqual(case.run_identity(mutation).returncode, 0)
                finally:
                    case.doCleanups()

    def test_matching_but_dead_or_reused_owner_is_not_authorization(self):
        for transform in ("awk '{$3=999999; print}'", "awk '{$4=1002; print}'"):
            with self.subTest(transform=transform):
                mutation = 'for file in "$RUN/manager.owner" "$RUN/identity.proof"; do ' + transform + ' "$file" > "$RUN/changed"; mv "$RUN/changed" "$file"; done'
                self.assertNotEqual(self.run_identity(mutation).returncode, 0)

    def test_nonprivate_symlink_hardlink_or_extra_fields_refuse(self):
        changes = (
            'chmod 644 "$RUN/identity.proof"',
            'mv "$RUN/identity.proof" "$RUN/foreign"; ln -s "$RUN/foreign" "$RUN/identity.proof"',
            'ln "$RUN/identity.proof" "$RUN/foreign"',
            'printf "extra\\n" >> "$RUN/identity.proof"',
            'rm "$RUN/identity.proof"; ln -s "$RUN/absent" "$RUN/identity.proof"',
        )
        for mutation in changes:
            with self.subTest(mutation=mutation):
                case = SessionIdentity(); case.setUp()
                try:
                    self.assertNotEqual(case.run_identity(mutation).returncode, 0)
                finally:
                    case.doCleanups()


class NativeSessionRestore(unittest.TestCase):
    def setUp(self):
        self.case = SessionIdentity(); self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.f = self.case.f
        source = (ROOT / 'device/lx06_full/native_asr.sh').read_text().split('\ncase "${1:-status}"')[0]
        source = source.replace('. /tmp/lx06-full/runtime/common.sh', ': # common loaded by fixture')
        # Replace only pinned stock data and paths; firmware/owned/stop control
        # flow remains the production implementation.
        for path, digest in re.findall(r'hash_is (/usr/\S+) ([0-9a-f]{64})', source):
            target = self.f.path / path.lstrip('/')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(('synthetic stock ' + path).encode())
            source = source.replace(digest, hashlib.sha256(target.read_bytes()).hexdigest())
        self.protocol = self.f.tmp / 'native_followup'
        self.protocol.mkdir(mode=0o700)
        owner = self.protocol / 'full-owner'
        owner.write_text('LX06_FULL_PROTOCOL_V1 ' + self.case.core_sha + '\n'); owner.chmod(0o600)
        self.targets = []
        stock_hashes = {'pns': '911e6326b7862f832fc037e04eb2236b1ed38968b417647ae00cbdad0052d0ac',
                        'mico_aivs_lab': 'cc17eb3e7b4981098aa145c88804be57dbd931fb0cf7dd9ea19fafd7a432c819'}
        for name, protocol_name, pid in [('pns', 'pns', 123), ('mico_aivs_lab', 'aivs', 124)]:
            target = self.f.path / 'etc/init.d' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            body = '#!/bin/sh\necho ' + name + ':"$1" >> "$FIX/calls"\n: > "$FIX/proc/' + str(pid) + '/maps"\n'
            stock = self.f.path / ('stock-' + name)
            stock.write_text(body); stock.chmod(0o700)
            source = source.replace(stock_hashes[name], hashlib.sha256(stock.read_bytes()).hexdigest())
            overlay = self.protocol / protocol_name
            overlay.write_text(body + '# LX06_FULL_NATIVE_V1\n'); overlay.chmod(0o700)
            os.link(overlay, target)  # local bind-inode stand-in, never mount(2)
            self.targets.append(target)
            proc = self.f.proc / str(pid); proc.mkdir()
            (proc / 'maps').write_text(str(self.f.runtime / 'native_asr.so') + '\n')
        mounts = self.f.proc / 'mounts'
        mounts.write_text(mounts.read_text() + ''.join('tmpfs ' + str(p) + ' tmpfs rw 0 0\n' for p in self.targets))
        status = self.f.proc / 'asound/card0/pcm3c/sub0/status'
        status.parent.mkdir(parents=True); status.write_text('state: RUNNING\n')
        self.f.tool('pidof', '#!/bin/sh\ncase "$1" in mipns-xiaomi) echo 123;; mico_aivs_lab) echo 124;; *) exit 1;; esac\n')
        self.f.tool('fw_env', '#!/bin/sh\necho FORBIDDEN_NAND >> "$FIX/calls"\nexit 9\n')
        self.f.tool('umount', '''#!/usr/bin/env python3
import os,pathlib,sys
p=pathlib.Path(sys.argv[1]); root=pathlib.Path(os.environ['FIX'])
with (root/'calls').open('a') as f:f.write('unmount:'+p.name+'\\n')
p.unlink();p.write_bytes((root/('stock-'+p.name)).read_bytes());p.chmod(0o700)
m=root/'proc/mounts';m.write_text(''.join(l for l in m.read_text().splitlines(True) if l.split()[1]!=str(p)))
''')
        source = self.f.translated(source).replace('/usr/', str(self.f.path / 'usr') + '/')
        self.native = source

    def restore(self, mutation=''):
        return self.case.run_identity(mutation, self.native + '\nstop_native')

    def test_nand_failure_after_activation_still_restores_owned_native_services(self):
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.f.calls(), ['unmount:pns', 'unmount:mico_aivs_lab',
                                         'mico_aivs_lab:restart', 'pns:restart'])
        self.assertIn(b'NATIVE_RESTORED', result.stdout)

    def test_changed_stock_binary_refuses_before_unmount(self):
        (self.f.path / 'usr/bin/mipns-xiaomi').write_bytes(b'changed')
        self.assertNotEqual(self.restore().returncode, 0)
        self.assertEqual(self.f.calls(), [])

    def test_foreign_native_mount_refuses_before_unmount(self):
        target = self.targets[0]
        target.unlink(); target.write_text('#!/bin/sh\n# foreign\n'); target.chmod(0o700)
        self.assertNotEqual(self.restore().returncode, 0)
        self.assertEqual(self.f.calls(), [])

    def test_expired_manager_proof_cannot_restore(self):
        result = self.restore('rm "$FIX/proc/$$/stat"')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.f.calls(), [])


class ManagerIdentityLifecycle(unittest.TestCase):
    def setUp(self):
        from test_lx06_full_manager import Manager
        self.case = Manager(); self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.f = self.case.f

    def test_initial_nand_failure_never_creates_proof_or_starts_native(self):
        self.f.tool('fw_env', '#!/bin/sh\nexit 9\n')
        result = self.case.run_manager()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.f.calls(), [])
        self.assertFalse((self.f.run / 'identity.proof').exists())

    def test_late_nand_failure_does_not_block_cleanup(self):
        (self.f.path / 'create-native-log.sh').write_text('printf "#!/bin/sh\\nexit 9\\n" > "$FIX/bin/fw_env"\n')
        self.case.run_manager()
        self.assertEqual((self.f.tmp / 'lx06-full/stopped').read_text(), 'RESTORED\n')
        self.assertIn('native:stop', self.f.calls())
        for name in ('manager.owner', 'identity.proof'):
            self.assertFalse((self.f.run / name).exists())

    def test_native_restore_failure_preserves_proof_owner_lock_and_stage(self):
        (self.f.path / 'FAIL_native_stop').touch()
        self.case.run_manager()
        self.assertEqual((self.f.tmp / 'lx06-full/stopped').read_text(), 'RESTORE_FAILED\n')
        self.assertIn('native', (self.f.tmp / 'lx06-full/last-cleanup-errors').read_text().split())
        self.assertIn('model:stop', self.f.calls())
        self.assertTrue((self.f.tmp / 'lx06-full/manager.lock').is_dir())
        for name in ('manager.owner', 'identity.proof'):
            self.assertTrue((self.f.run / name).is_file())

    def test_report_target_conflict_preserves_evidence_and_foreign_file(self):
        foreign = self.f.path / 'foreign-report'; foreign.write_text('preserve')
        (self.f.path / 'create-native-log.sh').write_text('ln -s "$FIX/foreign-report" "$FIX/tmp/lx06-full/last-cleanup-errors"\n')
        self.case.run_manager()
        self.assertEqual((self.f.tmp / 'lx06-full/stopped').read_text(), 'RESTORE_FAILED\n')
        self.assertEqual(foreign.read_text(), 'preserve')
        self.assertTrue((self.f.run / 'manager.owner').is_file())
        self.assertTrue((self.f.run / 'identity.proof').is_file())
        self.assertTrue((self.f.tmp / 'lx06-full/manager.lock').is_dir())


if __name__ == '__main__':
    unittest.main()
