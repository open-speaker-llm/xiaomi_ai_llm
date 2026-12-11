"""Full client preflight exercised with intact checks and synthetic package."""
import hashlib
import os
import shlex
import subprocess
import unittest
from test_lx06_full_support import FullSandbox, ROOT, BOOT, TOKEN, SECRET

class FullPreflight(unittest.TestCase):
    def setUp(self):
        self.f=FullSandbox();self.addCleanup(self.f.close)
        self.f.tool('awk', '#!/bin/sh\nfor arg do case "$arg" in "$FIX"/proc/*/stat) echo 1001; exit 0;; esac; done\nexec /usr/bin/awk "$@"\n')
        def convert(s):
            return self.f.translated(s).replace('[ ! -L /tmp ]', '[ ! -L '+str(self.f.tmp)+' ]').replace('[ ! -L /data ]','[ ! -L '+str(self.f.data)+' ]')
        self.convert=convert
        # Stop after the real shared history baseline, before hardware setup.
        source=convert((ROOT/'device/native_first_client.sh').read_text())
        checkpoint='init_native_result_state\nset_state "INIT"'
        self.assertEqual(source.count(checkpoint),1)
        source=source.replace(checkpoint,'init_native_result_state\nexit 93\nset_state "INIT"')
        self.f.put('native_first_client.sh',source,0o700)
        self.f.put('full.env',convert((ROOT/'device/profiles/lx06-1.94.14-full.env').read_text()))
        self.f.put('lx06_full_profile.sh',convert((ROOT/'device/lib/lx06_full_profile.sh').read_text()))
        for n in ('native_asr.sh','native_asr_ctl','aivs_speech_guard','ettsc','native_endpoint/manager.sh'):
            self.f.put(n,'#!/bin/sh\nprintf "asset:'+n+':%s\\n" "$*" >> "$FIX/calls"\nexit 0\n',0o700)
        self.names=['native_first_client.sh','full.env','lx06_full_profile.sh','native_asr.sh','native_asr_ctl','aivs_speech_guard','ettsc','native_endpoint/manager.sh']
        self.f.put('capabilities.json', '{"fixture":true}\n')
        self.f.put('native_asr.so', b'synthetic ELF placeholder')
        self.f.put('common.sh', convert((ROOT/'device/lx06_full/common.sh').read_text()))
        self.names += ['capabilities.json', 'native_asr.so', 'common.sh']
        key=self.f.data/'lx06-full/api_key';key.write_text(SECRET);key.chmod(0o600)
        payload=self.f.data/'lx06-full/payload.sha256';payload.write_text('synthetic payload\n');payload.chmod(0o600)
        payload_sha=hashlib.sha256(payload.read_bytes()).hexdigest()
        package=self.f.tmp/'lx06-full/package.id';package.write_text('LX06_FULL_PACKAGE_V1 '+payload_sha+'\n');package.chmod(0o600)
        original_manifest=self.f.manifest
        def fixture_manifest(names):
            original_manifest(names)
            core=hashlib.sha256((self.f.runtime/'manifest.sha256').read_bytes()).hexdigest()
            owner=self.f.run/'manager.owner';owner.write_text(f'LX06_FULL_MANAGER_V1 {BOOT} {os.getpid()} 1001 {TOKEN} {core}\n');owner.chmod(0o600)
            proof=self.f.run/'identity.proof';proof.write_text(f'LX06_FULL_IDENTITY_V1 {BOOT} {os.getpid()} 1001 {TOKEN} {core} {payload_sha} LX06 1.94.14 3 boot0\n');proof.chmod(0o600)
        self.f.manifest=fixture_manifest
        self.f.manifest(self.names)

    def helper(self, tail='lx06_full_preflight; rc=$?; printf "rc=%s verified=%s\\n" "$rc" "$LX06_FULL_VERIFIED"; exit "$rc"'):
        source=(self.f.runtime/'native_first_client.sh').read_text()
        cut='\nif [ "${DEVICE_PROFILE:-}" = lx06_1_94_14_full ]; then\n    for full_dir '
        self.assertTrue(cut in source, 'full preflight boundary missing')
        code=source.split(cut)[0]+'\n. '+shlex.quote(str(self.f.runtime/'lx06_full_profile.sh'))+'\n'+tail+'\n'
        return subprocess.run(['/bin/sh','-c',code],env=self.f.env,capture_output=True,timeout=8)

    def assert_rejected(self):
        self.f.env['LX06_FULL_VERIFIED']='1'
        r=self.f.cli()
        self.assertEqual(r.returncode,2,r.stdout+r.stderr)
        self.assertFalse((self.f.run/'client.lock').exists())
        self.assertFalse((self.f.run/'auth.headers').exists())
        self.assertFalse((self.f.run/'client.log').exists())
        self.assertEqual(self.f.calls(),[])
        self.assertNotIn(SECRET,(r.stdout+r.stderr).decode())

    def test_intact_baseline_passes_real_preflight_without_side_effects(self):
        r=self.helper();self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertIn(b'verified=1',r.stdout);self.assertEqual(self.f.calls(),[]);self.assertFalse((self.f.run/'client.lock').exists())

    def test_client_preflight_uses_bound_proof_without_reading_nand(self):
        self.f.tool('fw_env', '#!/bin/sh\necho FORBIDDEN_NAND >> "$FIX/calls"\nexit 9\n')
        r=self.helper();self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual(self.f.calls(),[])

    def test_missing_marker_cannot_be_bypassed_with_environment_flag(self):
        (self.f.run/'verified').unlink();self.assert_rejected()

    def test_wrong_identity_firmware_board_slot(self):
        for field,value in [('FAKE_MODEL','S12A'),('FAKE_FIRMWARE','1.94.15')]:
            with self.subTest(field=field):
                self.f.env[field]=value;self.assert_rejected();del self.f.env[field]
        proof=self.f.run/'identity.proof';original=proof.read_text()
        # Board/slot are now bound to the successful same-boot activation proof,
        # not re-read from NAND during client preflight.
        for value in (original.replace(' 3 boot0', ' 2 boot0'), original.replace(' 3 boot0', ' 3 boot1')):
            proof.write_text(value);self.assert_rejected()
        proof.write_text(original)

    def test_wrong_or_writable_root(self):
        for root in ['/dev/mtdblock5 / squashfs ro 0 0\n','/dev/mtdblock4 / squashfs rw 0 0\n','/dev/mtdblock4 / ext4 ro 0 0\n']:
            with self.subTest(root=root):(self.f.proc/'mounts').write_text(root);self.assert_rejected()

    def test_marker_old_boot_bad_token_extra_line_and_manifest_digest(self):
        p=self.f.run/'verified';original=p.read_text()
        variants=[original.replace(BOOT,'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'),original.replace('0123456789abcdef'*2,'bad'),original+'extra\n',original[:-65]+'0'*64+'\n']
        for v in variants:
            with self.subTest(marker=v[:20]):p.write_text(v);self.assert_rejected()

    def test_marker_symlink_and_wrong_permissions(self):
        p=self.f.run/'verified';p.chmod(0o644);self.assert_rejected();p.chmod(0o600)
        target=self.f.path/'foreign';p.rename(target);p.symlink_to(target);self.assert_rejected();self.assertTrue(target.exists())

    def test_tampered_asset_and_missing_required_asset(self):
        p=self.f.runtime/'ettsc';old=p.read_bytes();p.write_bytes(old+b'# changed\n');self.assert_rejected();p.write_bytes(old)
        self.f.manifest([n for n in self.names if n!='ettsc']);self.assert_rejected()

    def test_manifest_duplicate_and_path_traversal(self):
        p=self.f.runtime/'manifest.sha256';original=p.read_text()
        for extra in [original.splitlines()[0]+'\n','0'*64+'  ../foreign\n','0'*64+'  /tmp/foreign\n']:
            p.write_text(original+extra)
            m=self.f.run/'verified';lines=m.read_text().splitlines();lines[3]=hashlib.sha256(p.read_bytes()).hexdigest();m.write_text('\n'.join(lines)+'\n')
            self.assert_rejected()

    def test_full_profile_does_not_expose_legacy_stop_or_diagnostic_commands(self):
        for command in ('stop','status','tts_test','lx06_once','parse_test','bogus'):
            with self.subTest(command=command):
                r=self.f.cli([command]);self.assertEqual(r.returncode,2);self.assertEqual(self.f.calls(),[]);self.assertFalse((self.f.run/'client.lock').exists())

    def test_capability_and_combined_library_must_be_manifest_members(self):
        for name in ('capabilities.json', 'native_asr.so', 'common.sh'):
            with self.subTest(name=name):
                self.f.manifest([n for n in self.names if n != name])
                self.assert_rejected()

    def test_retired_provider_file_is_not_sourced_and_cleanup_still_runs(self):
        self.f.put('lx06_input.sh', 'echo FORBIDDEN_PROVIDER_SOURCE >> "$FIX/calls"; exit 9\n')
        self.f.manifest(self.names)
        r = self.f.cli()
        self.assertEqual(r.returncode, 93, r.stdout + r.stderr)
        self.assertFalse((self.f.run/'auth.headers').exists())
        self.assertFalse((self.f.run/'client.lock').exists())
        self.assertEqual(self.f.calls(), [])
        self.assertNotIn(SECRET, (r.stdout + r.stderr).decode())

    def test_existing_lock_preserved(self):
        p=self.f.run/'client.lock';p.mkdir(mode=0o700);(p/'foreign').write_text('preserve')
        r=self.f.cli();self.assertEqual(r.returncode,2,r.stdout+r.stderr);self.assertEqual((p/'foreign').read_text(),'preserve');self.assertFalse((self.f.run/'auth.headers').exists());self.assertEqual(self.f.calls(),[])

    def test_shared_baseline_checkpoint_cleans_private_header_and_lock(self):
        r=self.f.cli();self.assertEqual(r.returncode,93,r.stdout+r.stderr);self.assertTrue((self.f.run/'client.log').exists());self.assertFalse((self.f.run/'auth.headers').exists());self.assertFalse((self.f.run/'client.lock').exists());self.assertFalse(any(x.startswith('FORBIDDEN') for x in self.f.calls()),self.f.calls());self.assertNotIn(SECRET,(self.f.run/'client.log').read_text())

    def test_retired_provider_functions_are_not_called_during_startup_or_cleanup(self):
        p=self.f.runtime/'native_first_client.sh'
        source=p.read_text()
        guards='\n'.join(name+'() { echo FORBIDDEN_PROVIDER_CALL >> "$FIX/calls"; exit 97; }'
            for name in ('lx06_input_init','lx06_input_poll','lx06_input_cleanup',
                         'lx06_full_input_init','lx06_full_refresh_input'))
        source=source.replace('\nif [ "${DEVICE_PROFILE:-}" = lx06_1_94_14_full ]; then\n    for full_dir ',
            '\n'+guards+'\nif [ "${DEVICE_PROFILE:-}" = lx06_1_94_14_full ]; then\n    for full_dir ')
        p.write_text(source);self.f.manifest(self.names)
        r=self.f.cli()
        self.assertEqual(r.returncode,93,r.stdout+r.stderr)
        logged=(self.f.run/'client.log').read_text()
        self.assertNotIn(SECRET,logged+(r.stdout+r.stderr).decode())
        self.assertFalse((self.f.run/'auth.headers').exists())
        self.assertFalse((self.f.run/'client.lock').exists())
        self.assertFalse(any(x.startswith('FORBIDDEN') for x in self.f.calls()))
