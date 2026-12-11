"""Manager boundary and unwind tests with real shell checks and private artifacts.

Native service executables are synthetic; this does not claim device acceptance.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from test_lx06_full_support import FullSandbox, ROOT

spec = importlib.util.spec_from_file_location('full_package', ROOT/'tools/lx06-route/build_package.py')
pkg = importlib.util.module_from_spec(spec);spec.loader.exec_module(pkg)

class Manager(unittest.TestCase):
    def setUp(self):
        self.f=FullSandbox();self.addCleanup(self.f.close)
        self.data=self.f.data/'lx06-full'
        shutil.rmtree(self.f.tmp/'lx06-full')
        self.f.tool('awk', '#!/bin/sh\nfor arg do case "$arg" in "$FIX"/proc/*/stat) echo 1001;exit 0;; esac; done\nexec /usr/bin/awk "$@"\n')
        self.f.tool('jsonfilter', '''#!/usr/bin/env python3
import json,sys
v=json.load(open(sys.argv[sys.argv.index('-i')+1]))
for k in sys.argv[sys.argv.index('-e')+1].split('.')[1:]:v=v[k]
print('true' if v is True else v)
''')
        self.f.tool('hexdump', '#!/bin/sh\nprintf 0123456789abcdef0123456789abcdef\n')
        self.f.tool('micocfg_model', '#!/bin/sh\necho "${FAKE_MODEL:-LX06}"\n')
        common=self.f.translated((ROOT/'device/lx06_full/common.sh').read_text()).encode()
        service='''#!/bin/sh
echo SERVICE_NAME:$1 >> "$FIX/calls"
if [ "$1" = stop ] && [ -f "$FIX/FAIL_SERVICE_NAME_stop" ]; then exit 9; fi
if [ "$1" = start ] && [ -f "$FIX/create-native-log.sh" ]; then . "$FIX/create-native-log.sh"; fi
[ "$1" != start ] || exit 7
'''
        core={'common.sh':common,'native_asr.so':b'fake library',
              'native_asr.sh':service.replace('SERVICE_NAME','native').encode(),
              'native_endpoint/manager.sh':service.replace('SERVICE_NAME','endpoint').encode(),
              'native_endpoint/native_wake_pool':b'synthetic controller',
              'native_endpoint/native_resident_session':b'synthetic resident',
              'model.sh':b'#!/bin/sh\necho model:$1 >> "$FIX/calls"\nexit 0\n'}
        core['capabilities.json']=json.dumps({'verified':{'json_abi':True,'callback_registration':True,'pcm_frames':True},'native_library_sha256':pkg.sha(core['native_asr.so'])}).encode()
        core['manifest.sha256']=pkg.manifest(core)
        files={'core.tar.xz':pkg.archive(core),'model.squashfs':b'synthetic read-only model image',
               'xzdec':b'#!/bin/sh\nexec xz -dc "$@"\n',
               'cache_release':b'#!/bin/sh\necho cache >> "$FIX/cache-calls"\nexit "${CACHE_FAIL:-0}"\n'}
        for name,content in files.items():
            p=self.data/name;p.write_bytes(content);p.chmod(0o700 if name in ('xzdec','cache_release') else 0o600)
        digest=pkg.manifest(files);(self.data/'payload.sha256').write_bytes(digest);(self.data/'payload.sha256').chmod(0o600)
        (self.data/'api_key').write_text('SYNTHETIC_TEST_SECRET');(self.data/'api_key').chmod(0o600)
        template=self.f.translated((ROOT/'device/lx06_full/manager.sh').read_text())
        self.manager=self.data/'manager.sh';self.manager.write_text(template.replace('@PAYLOAD_SHA@',pkg.sha(digest)))

    def native_log_setup(self, extra=''):
        source=self.f.path/'synthetic-events';source.write_bytes(b'SYNTHETIC_METADATA\n'*3000)
        hook='cp "$FIX/synthetic-events" "$FIX/tmp/native_followup/events.log"\nchmod 600 "$FIX/tmp/native_followup/events.log"\n'+extra
        (self.f.path/'create-native-log.sh').write_text(hook)
        return source.read_bytes()

    def test_cleanup_preserves_only_bounded_owned_native_metadata(self):
        data=self.native_log_setup();r=self.run_manager();self.assertNotEqual(r.returncode,0)
        saved=self.f.run/'native-last.log';self.assertEqual(saved.read_bytes(),data[-32768:]);self.assertEqual(saved.stat().st_mode&0o777,0o600)
        self.assertEqual((self.f.tmp/'lx06-full/stopped').read_text(),'RESTORED\n');self.assertFalse((self.f.tmp/'native_followup').exists())

    def test_cleanup_rejects_unowned_native_log_sources_and_existing_target(self):
        variants={
            'writable':'chmod 644 "$FIX/tmp/native_followup/events.log"\n',
            'symlink':'mv "$FIX/tmp/native_followup/events.log" "$FIX/foreign-log"\nln -s "$FIX/foreign-log" "$FIX/tmp/native_followup/events.log"\n',
            'hardlink':'ln "$FIX/tmp/native_followup/events.log" "$FIX/foreign-log"\n',
            'target':'echo preserve > "$FIX/tmp/lx06-full/run/native-last.log"\n',
            'target-symlink':'ln -s "$FIX/absent-foreign-target" "$FIX/tmp/lx06-full/run/native-last.log"\n',
            'mounted':'echo "88 1 0:88 / $FIX/tmp/native_followup ro - tmpfs foreign ro" > "$FIX/proc/self/mountinfo"\n',
        }
        for name,hook in variants.items():
            with self.subTest(variant=name):
                case=Manager();case.setUp()
                try:
                    case.native_log_setup(hook);r=case.run_manager();self.assertNotEqual(r.returncode,0)
                    self.assertEqual((case.f.tmp/'lx06-full/stopped').read_text(),'RESTORE_FAILED\n')
                    self.assertTrue((case.f.tmp/'native_followup').exists())
                    saved=case.f.run/'native-last.log'
                    if name=='target':self.assertEqual(saved.read_text(),'preserve\n')
                    elif name=='target-symlink':self.assertTrue(saved.is_symlink());self.assertFalse((case.f.path/'absent-foreign-target').exists())
                    else:self.assertFalse(saved.exists())
                finally:case.doCleanups()

    def test_native_log_tail_failure_preserves_source_and_denies_restored(self):
        data=self.native_log_setup()
        self.f.tool('tail', '#!/bin/sh\ncase "$3" in */native_followup/events.log) exit 9;; esac\nexec /usr/bin/tail "$@"\n')
        self.run_manager();self.assertEqual((self.f.tmp/'lx06-full/stopped').read_text(),'RESTORE_FAILED\n')
        self.assertEqual((self.f.tmp/'native_followup/events.log').read_bytes(),data)

    def cache_calls(self):
        p=self.f.path/'cache-calls'
        return p.read_text().splitlines() if p.exists() else []

    def test_unverified_cache_tool_never_executes_or_starts_native(self):
        p=self.data/'cache_release';original=p.read_bytes()
        for variant in ('missing','changed','mode','symlink'):
            with self.subTest(variant=variant):
                if p.exists() or p.is_symlink():p.unlink()
                if variant=='symlink':
                    external=self.f.path/'foreign-helper';external.write_bytes(original);external.chmod(0o700);p.symlink_to(external)
                elif variant!='missing':
                    p.write_bytes(original+(b'# changed\n' if variant=='changed' else b''));p.chmod(0o600 if variant=='mode' else 0o700)
                r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.cache_calls(),[]);self.assertEqual(self.f.calls(),[])
                self.assertFalse((self.f.tmp/'lx06-full').exists())

    def test_cache_failure_refuses_before_prepare_and_native(self):
        self.f.env['CACHE_FAIL']='1';r=self.run_manager();self.assertNotEqual(r.returncode,0)
        self.assertEqual(self.cache_calls(),['cache']);self.assertEqual(self.f.calls(),[]);self.assertFalse((self.f.tmp/'lx06-full').exists())

    def test_cache_timeout_is_bounded_and_refuses_before_prepare(self):
        self.f.tool('timeout', '#!/bin/sh\n[ "$1:$2" = -t:3 ] || exit 99\necho timeout3 >> "$FIX/cache-calls"\nexit 124\n')
        r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.cache_calls(),['timeout3']);self.assertEqual(self.f.calls(),[]);self.assertFalse((self.f.tmp/'lx06-full').exists())

    def run_manager(self):
        return subprocess.run(['/bin/sh',str(self.manager),'run'],env=self.f.env,capture_output=True,timeout=15)

    def test_native_start_failure_restores_and_removes_owned_protocols(self):
        r=self.run_manager();self.assertNotEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual(self.f.calls(),['model:start','native:start','native:stop','model:stop']);self.assertEqual(self.cache_calls(),['cache'])
        self.assertEqual((self.f.tmp/'lx06-full/stopped').read_text(),'RESTORED\n')
        self.assertFalse((self.f.run/'verified').exists())
        for name in ('native_followup','xiaomi_native_wake_probe','xiaomi_neural_shadow'):
            self.assertFalse((self.f.tmp/name).exists())
        self.assertNotIn(b'SYNTHETIC_TEST_SECRET',r.stdout+r.stderr)

    def test_corrupted_archive_rejected_before_paths_created(self):
        with (self.data/'core.tar.xz').open('ab') as f:f.write(b'changed')
        r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[]);self.assertEqual(self.cache_calls(),[])
        self.assertFalse((self.f.tmp/'lx06-full').exists())

    def test_wrong_device_never_prepares(self):
        self.f.env['FAKE_MODEL']='S12A'
        r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[]);self.assertEqual(self.cache_calls(),['cache'])
        self.assertFalse((self.f.tmp/'lx06-full').exists())

    def test_low_resources_and_unreadable_memory_refuse_before_mutation(self):
        for mem in (12287,8000,0):
            (self.f.proc/'meminfo').write_text(f'MemAvailable: {mem} kB\nMemFree: 32768 kB\n')
            r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[])
            self.assertFalse((self.f.tmp/'lx06-full').exists())
        (self.f.proc/'meminfo').write_text('unavailable\n')
        r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[])

    def test_low_or_missing_free_memory_refuses_before_mutation(self):
        for tail in ('MemFree: 4095 kB\n','MemFree: 0 kB\n','', 'MemFree: unknown kB\n'):
            (self.f.proc/'meminfo').write_text('MemAvailable: 65536 kB\n'+tail)
            r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[])
            self.assertFalse((self.f.tmp/'lx06-full').exists())

    def test_foreign_protocol_and_manager_paths_preserved(self):
        for name in ('native_followup','lx06-full'):
            p=self.f.tmp/name;p.mkdir(mode=0o700);(p/'foreign').write_text('preserve')
            r=self.run_manager();self.assertNotEqual(r.returncode,0);self.assertEqual(self.f.calls(),[])
            self.assertEqual((p/'foreign').read_text(),'preserve');shutil.rmtree(p)

    def test_restored_generation_can_retry_without_reusing_old_state(self):
        for _ in range(2):
            r=self.run_manager();self.assertNotEqual(r.returncode,0)
            self.assertEqual((self.f.tmp/'lx06-full/stopped').read_text(),'RESTORED\n')
        self.assertEqual(self.f.calls().count('native:start'),2)
        self.assertTrue((self.f.tmp/'lx06-full/previous').is_dir())

    def directory_failure_then_retry(self, previous=False):
        if previous:
            self.run_manager()
            self.assertEqual((self.f.tmp/'lx06-full/stopped').read_text(),'RESTORED\n')
        before=self.f.calls().count('native:start')
        # Fail the last creation after earlier mkdir operands have succeeded.
        # This models partial ENOSPC/EIO without touching the actual device.
        self.f.tool('mkdir', '''#!/bin/sh
for arg do
    case "$arg" in */lx06-full/endpoint-stage) exit 1;; esac
    /bin/mkdir "$arg" || exit "$?"
done
''')
        failed=self.run_manager()
        self.assertNotEqual(failed.returncode,0,failed.stdout+failed.stderr)
        self.assertEqual(self.f.calls().count('native:start'),before)
        root=self.f.tmp/'lx06-full'
        self.assertFalse((root/'manager.lock').exists(), 'prepare failure must release its own lock')
        self.assertEqual((root/'stopped').read_text(),'RESTORED\n')
        (self.f.bin/'mkdir').unlink()
        retry=self.run_manager()
        # The test package deliberately fails native start. Reaching it proves
        # retry recovered past the prior directory failure, without fake success.
        self.assertNotEqual(retry.returncode,0,retry.stdout+retry.stderr)
        self.assertEqual(self.f.calls().count('native:start'),before+1)
        self.assertEqual((root/'stopped').read_text(),'RESTORED\n')

    def test_fresh_prepare_directory_failure_releases_lock_and_allows_retry(self):
        self.directory_failure_then_retry()

    def test_previous_generation_directory_failure_releases_lock_and_allows_retry(self):
        self.directory_failure_then_retry(previous=True)

    def test_fresh_lock_creation_failure_does_not_strand_package_root(self):
        self.f.tool('mkdir', '''#!/bin/sh
for arg do case "$arg" in */lx06-full/manager.lock) exit 1;; esac; done
exec /bin/mkdir "$@"
''')
        failed=self.run_manager()
        self.assertNotEqual(failed.returncode,0,failed.stdout+failed.stderr)
        self.assertEqual(self.f.calls(),[])
        root=self.f.tmp/'lx06-full'
        if root.exists():
            self.assertTrue((root/'stopped').exists(), 'a partially created package root must be removed or marked safely retryable')
            self.assertEqual((root/'stopped').read_text(),'RESTORED\n')
        (self.f.bin/'mkdir').unlink()
        retry=self.run_manager()
        self.assertNotEqual(retry.returncode,0,retry.stdout+retry.stderr)
        self.assertEqual(self.f.calls().count('native:start'),1)

if __name__=='__main__':unittest.main()
