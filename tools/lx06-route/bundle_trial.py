#!/usr/bin/env python3
"""Bundle only the pinned LX06 trial, installer and redistribution materials."""

import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import zipfile

from build_package import ROOT, TRIAL_MANIFEST_SHA, manifest, read, sha, verified


HERE = Path(__file__).resolve().parent
XZ_SHA = '0014c7886930454fe8bd4228665b51af55eeae560ea135c9c4cd33f55b2591d9'
PAYLOAD = ('core.tar.xz', 'xzdec', 'payload.sha256', 'manager.sh')
TARGET = 'aarch64-unknown-linux-musl'


def installer(package):
    index = verified(package / 'install.sha256', TRIAL_MANIFEST_SHA)
    parts = {name: read(package / name) for name in PAYLOAD}
    if manifest(parts) != index:
        raise ValueError('files differ from the pinned trial manifest')
    parts['install.sha256'] = index
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(parts.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o700 if name in ('manager.sh', 'xzdec') else 0o600
            tar.addfile(info, io.BytesIO(data))
    payload = stream.getvalue()
    # Cover both the upload + unpack peak and the installed + expanded runtime.
    with tarfile.open(fileobj=io.BytesIO(parts['core.tar.xz']), mode='r:xz') as core:
        expanded = sum(m.size for m in core)
    space_kib = (len(payload) + max(len(payload), expanded) + 1023) // 1024
    device = read(HERE / 'trial/device.sh').replace(b'@INSTALL_SHA@', sha(index).encode())
    # Keep the command short for the stock SSH server. Only the fixed
    # comparison manifest goes through stdin during the read-only check.
    rows = re.findall(rb'^compare_file (/\S+) ([0-9a-f]{64})$',
                      read(HERE / 'lx06-compare.sh'), re.M)
    if len(rows) != 8 or len(dict(rows)) != 8:
        raise ValueError('expected eight stock files')
    stock = b''.join(digest + b'  ' + path + b'\n' for path, digest in rows)
    device = device.replace(b'@PAYLOAD_SHA@', sha(parts['payload.sha256']).encode())
    device = device.replace(b'@TAR_SHA@', sha(payload).encode()).replace(b'@SPACE_KIB@', str(space_kib).encode())
    host = read(HERE / 'trial/install.sh').replace(b'@DEVICE_SHA@', sha(device).encode())
    host = host.replace(b'@STOCK_SHA@', sha(stock).encode())
    host = host.replace(b'@TAR_SHA@', sha(payload).encode())
    return {'install.sh': host, 'device.sh': device, 'trial.tar': payload,
            'stock.sha256': stock, 'README.md': read(HERE / 'trial/README.md')}


def materials(xz_source):
    # Explicitly exclude target/, credentials, local logs and unrelated device files.
    yield 'LICENSE', read(ROOT / 'LICENSE')
    yield 'source/xz-5.8.4.tar.gz', verified(xz_source, XZ_SHA)
    yield 'source/build_xz_decoder.sh', read(HERE / 'build_xz_decoder.sh')
    sources = read(HERE / 'trial/ettsc-sources.sha256')
    yield 'source/ettsc-sources.sha256', sources
    for line in sources.decode().splitlines():
        digest, name = line.split('  ')
        if not name.startswith('device/ettsc/') or '..' in Path(name).parts:
            raise ValueError('unexpected source path')
        yield 'source/' + name, verified(ROOT / name, digest)

    # Keep the dependency notices without including Cargo's local metadata.
    meta = json.loads(subprocess.check_output([
        'cargo', 'metadata', '--format-version', '1', '--locked', '--offline',
        '--filter-platform', TARGET], cwd=ROOT / 'device/ettsc'))
    licenses = []
    for dep in sorted(meta['packages'], key=lambda item: item['id']):
        if not dep['source']:
            continue  # project code and the patched minimp3 are included above
        crate = dep['name'] + '-' + dep['version']
        base = Path(dep['manifest_path']).parent
        notices = [p for p in base.iterdir() if p.is_file() and
                   p.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE'))]
        if dep['name'] == 'minimp3-sys':
            notices.append(base / 'minimp3/LICENSE')
        if not notices:
            raise ValueError('missing license notice: ' + crate)
        licenses.append(f"{crate}  {dep['license']}")
        for path in sorted(notices):
            yield f'licenses/{crate}/{path.relative_to(base).as_posix()}', path.read_bytes()
    yield 'licenses/crates.txt', ('\n'.join(licenses) + '\n').encode()


def bundle(package, xz_source, output):
    files = installer(package)
    files.update(materials(xz_source))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in sorted(files.items()):
            item = zipfile.ZipInfo('lx06-trial/' + name)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
    data = buffer.getvalue()
    with output.open('xb') as out:
        out.write(data)
    print(f'{sha(data)}  {output.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('xz_source', type=Path)
    parser.add_argument('output', type=Path)
    try:
        bundle(**vars(parser.parse_args()))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'{exc}\n')
