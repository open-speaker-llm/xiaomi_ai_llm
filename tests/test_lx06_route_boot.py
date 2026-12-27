"""Exercise the persistent LX06 boot gate without a microphone or a speaker."""
import subprocess
import unittest

if __package__:
    from .test_lx06_full_support import FullSandbox, ROOT
else:
    from test_lx06_full_support import FullSandbox, ROOT


class RouteBoot(unittest.TestCase):
    def setUp(self):
        self.f = FullSandbox()
        self.addCleanup(self.f.close)
        (self.f.tmp / 'mipns').mkdir()
        (self.f.proc / 'asound/card0/pcm3c/sub0').mkdir(parents=True)
        template = (ROOT / 'device/lx06_full/manager.sh').read_text()
        # Use the packaged mode and real boot code. Only stub the two endpoints
        # that would otherwise inspect a live supervisor or launch the service.
        self.code = self.f.translated(template.split('case "${1:-status}" in')[0]
                                     .replace('PACKAGE=$DATA\n', 'PACKAGE=/data/lx06-route\n'))

    def simulate(self, sample, *, ready=True, prefix=''):
        code = self.code + r'''
tick=0
mute="$FIX/tmp/mipns/mute"
pcm="$FIX/proc/asound/card0/pcm3c/sub0/status"
pidof() {
    case "$1" in mipns-xiaomi) echo "$pns";; mico_aivs_lab) echo "$aivs";; esac
}
manager_pid() { return 1; }
run_service() { echo "START $tick"; }
sleep() {
    tick=$((tick+1))
    [ "$tick" -le 110 ] || exit 99
    sample
}
sample() {
    pns=25; aivs=41; ptr=$((tick*16000)); state=RUNNING; owner=25
''' + sample + r'''
    printf "state: %s\nowner_pid   : %s\nappl_ptr    : %s\n" "$state" "$owner" "$ptr" > "$pcm"
}
sample
''' + prefix + '\nboot_service\n'
        result = subprocess.run(['/bin/sh', '-c', code], env=self.f.env, timeout=6,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if ready else 1, result)
        return result.stdout.strip()

    def test_muted_longer_than_stock_timeout_then_open_and_stabilize(self):
        out = self.simulate('''
    case "$tick" in
        0) : > "$mute";;
        52) [ -f "$mute" ] || exit 98; rm "$mute";;
    esac''')
        self.assertEqual(out, 'START 53')

    def test_short_running_startup_then_mute_does_not_trigger_restart(self):
        out = self.simulate('''
    case "$tick" in
        1) : > "$mute";;
        4) rm "$mute"; state=PREPARED;;
    esac''')
        self.assertEqual(out, 'START 6')

    def test_restarts_and_stalled_frames_invalidate_previous_sample(self):
        out = self.simulate('''
    case "$tick" in
        0) pns=24; owner=24;;
        1) aivs=40;;
        2|3) ptr=16000;;
        4) owner=24;;
    esac''')
        self.assertEqual(out, 'START 6')

    def test_unmuted_faults_still_time_out(self):
        for fault in ['ptr=0', 'ptr=bad', 'state=PREPARED', 'owner=12', 'pns="25 26"',
                      'echo "MemAvailable: 34000 kB" > "$FIX/proc/meminfo"']:
            with self.subTest(fault=fault):
                self.assertEqual(self.simulate(fault, ready=False), 'BOOT_STOCK_NOT_READY')

    def test_live_manager_is_not_restarted_while_muted(self):
        self.assertEqual(self.simulate(': > "$mute"', prefix='''
manager_pid() { return 0; }
status_service() { echo ACTIVE; }'''), 'ACTIVE')

    def test_other_package_modes_cannot_use_boot(self):
        self.assertEqual(self.simulate(':', ready=False, prefix='PACKAGE_TAG=LX06_FULL_PACKAGE_V1'), '')
