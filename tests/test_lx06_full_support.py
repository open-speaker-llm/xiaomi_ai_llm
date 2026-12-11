"""Isolated full-package fixtures; no speaker/network/private-key access.

Only device paths and external utilities are translated. Capability checks and
main control flow remain the implementation under review, never success stubs.
"""
import hashlib
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOT = '11111111-2222-3333-4444-555555555555'
TOKEN = '0123456789abcdef' * 2
SECRET = 'FULL_SYNTHETIC_SECRET_1234567890'


class FullSandbox:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lx06-full-review-')
        self.path = Path(self.temp.name).resolve()
        self.bin = self.path / 'bin'
        self.tmp = self.path / 'tmp'
        self.data = self.path / 'data'
        self.proc = self.path / 'proc'
        self.runtime = self.tmp / 'lx06-full/runtime'
        self.run = self.tmp / 'lx06-full/run'
        for p in (self.bin, self.runtime, self.run, self.data / 'lx06-full',
                  self.proc / 'sys/kernel/random', self.proc / 'self'):
            p.mkdir(mode=0o700, parents=True, exist_ok=True)
        for p in (self.tmp, self.tmp / 'lx06-full', self.data):
            p.chmod(0o700)
        (self.proc / 'sys/kernel/random/boot_id').write_text(BOOT + '\n')
        (self.proc / 'mounts').write_text('/dev/mtdblock4 / squashfs ro,noatime 0 0\n')
        (self.proc / 'self/mountinfo').write_text('')
        (self.proc / 'meminfo').write_text('MemTotal: 131072 kB\nMemAvailable: 65536 kB\nMemFree: 32768 kB\n')
        (self.proc / 'uptime').write_text('1000.0 0\n')
        self.env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'],
                        FIX=str(self.path), DEVICE_PROFILE='',
                        CONFIG_FILE=str(self.runtime / 'full.env'))
        self.tool('id', '#!/bin/sh\n[ "$1" = -u ] && echo 0 || /usr/bin/id "$@"\n')
        # The host uid differs from the speaker. Preserve real mode/nlink while
        # adapting only the numeric owner columns to the target root fixture.
        self.tool('ls', '''#!/usr/bin/env python3
import subprocess,sys
p=subprocess.run(['/bin/ls',*sys.argv[1:]],capture_output=True,text=True)
for line in p.stdout.splitlines():
 a=line.split()
 if a and len(a)>4 and a[0][0] in 'dl-':
  a[0]=a[0].rstrip('@+'); a[2]=a[3]='0'; print(' '.join(a))
 else: print(line)
sys.stderr.write(p.stderr);sys.exit(p.returncode)
''')
        self.tool('micocfg_model', '#!/bin/sh\necho "${FAKE_MODEL:-LX06}"\n')
        self.tool('uci', '#!/bin/sh\necho "${FAKE_FIRMWARE:-1.94.14}"\n')
        self.tool('fw_env', '''#!/bin/sh
case "$2" in board_id) echo "${FAKE_BOARD:-3}";; boot_part) echo "${FAKE_SLOT:-boot0}";; *) exit 1;; esac
''')
        self.tool('df', '''#!/bin/sh
[ "${FAKE_DF_FAIL:-0}" = 0 ] || exit 1
printf 'Filesystem 1K-blocks Used Available Use%% Mounted on\n/dev/ubi0_0 13760 1000 %s 8%% /data\n' "${FAKE_DATA_KB:-10000}"
''')
        self.tool('wc', '#!/bin/sh\n/usr/bin/wc "$@" | awk \'{$1=$1;print}\'\n')
        self.tool('timeout', '#!/bin/sh\n[ "$1" = -t ] || exit 91\nshift 2\nexec "$@"\n')
        for name in ('mount', 'umount', 'killall', 'amixer', 'aplay', 'arecord',
                     'insmod', 'rmmod', 'mknod', 'i2cset', 'curl', 'ubus'):
            self.tool(name, '#!/bin/sh\nprintf "FORBIDDEN:' + name + '\\n" >> "$FIX/calls"\nexit 97\n')

    def close(self):
        self.temp.cleanup()

    def tool(self, name, body):
        p = self.bin / name
        p.write_text(body)
        p.chmod(0o700)
        return p

    def translated(self, source):
        # One simultaneous pass avoids replacing /tmp inside our host temp path.
        import re
        paths = {'/tmp/': str(self.tmp) + '/', '/data/': str(self.data) + '/',
                 '/proc/': str(self.proc) + '/', '/etc/': str(self.path / 'etc') + '/',
                 '/sys/': str(self.path / 'sys') + '/',
                 '/bin/wakeup.sh': str(self.path / 'wakeup.sh')}
        result = re.sub('|'.join(re.escape(k) for k in paths), lambda m: paths[m.group()], source)
        # /tmp is a host symlink on macOS; the target's ancestor check must
        # inspect the isolated target directory, not the host OS layout.
        return result.replace('[ ! -L /tmp ]', '[ ! -L "' + str(self.tmp) + '" ]').replace(
            '[ ! -L /data ]', '[ ! -L "' + str(self.data) + '" ]')

    def put(self, name, data, mode=0o600):
        p = self.runtime / name
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        p.chmod(mode)
        return p

    def manifest(self, names):
        raw = ''.join(hashlib.sha256((self.runtime / n).read_bytes()).hexdigest() + '  ' + n + '\n' for n in names)
        self.put('manifest.sha256', raw)
        marker = self.run / 'verified'
        marker.write_text('LX06_FULL_V1\n' + BOOT + '\n' + TOKEN + '\n' + hashlib.sha256(raw.encode()).hexdigest() + '\n')
        marker.chmod(0o600)

    def cli(self, args=(), timeout=10):
        return subprocess.run(['/bin/sh', str(self.runtime / 'native_first_client.sh'), *args],
                              env=self.env, capture_output=True, timeout=timeout)

    def calls(self):
        p = self.path / 'calls'
        return p.read_text().splitlines() if p.exists() else []
