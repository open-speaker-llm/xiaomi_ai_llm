#!/usr/bin/env python3
"""Build the ROM 1.94.14 route package from locally verified inputs."""

import argparse
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import stat
import tarfile


ROOT = Path(__file__).resolve().parents[2]
ABI_RECEIPT_SHA = '537a82396aab8021036563b7e1d42eb5ff9919c17181bb1cf01588dcd92f3629'
ABI_LOG_SHA = '20aae8457918679321a165b47a25c36e3a2d05e4736e168e47513fabc67fdb80'
ETTSC_SHA = '4bb4513765a49a9ae656334cc756a223d2ef3fa0f04641ccd887814d25b3ba8c'
# Same locked sources with Rust's local Cargo source paths remapped. This
# candidate is restricted to the pinned trial and the public duplex builds.
TRIAL_ETTSC_SHA = '93936a6f31986337f9bb001bc3804d4c31d9d2f0d21c58d07313f81334ce49f8'
DECODER_SHA = '0fef99d91061c62336d15b251b392d93a79122c3d78a4460539b03cec0f92983'
# SHA-256 of install.sha256 from the full receipt + log build (both voice flags).
# This covers the manager, compressed runtime, decoder and payload manifest.
TRIAL_MANIFEST_SHA = '28a681e5f5fa4db25182c01f9f447b90b5f2e9ea37a80c3ccbafb92ff6a22b13'
# Both sets were exercised on the target ABI. This digest covers every runtime
# member except the separately pinned, independently rebuilt ettsc executable.
# A different adapter, route, native library or profile needs new ABI evidence.
# 单独固定预览版。旧版的实机记录不覆盖按需分流的新增代码。
MODEL_ROUTES = {
    'models-base': 'cb0860d0653953abaf4421d88d14ef096f62acb4c6a338d38bc351677b088766',
    'models-voice': 'cdb92bae5f3f87cd252e60f60ab8edadf06de63463597dc1a4fed0fdfda65fdb',
}
PUBLIC_ROUTES = {
    'duplex10': 'd4c9a2cfd63e94824758dcadef43a96d3fc2ff003b7c2300d844793ac8ea9d25',
    'muse-v7': 'ad0f3219bb07a88b916dcf1e5a353dc78884de22e753f95a112d366a3bc03d7f',
}
COMPONENTS = ('client_supervisor', 'native_asr.so', 'native_asr_ctl')
SOURCES = {
    'native_first_client.sh': 'device/native_first_client.sh',
    'lx06_full_profile.sh': 'device/lib/lx06_full_profile.sh',
    'common.sh': 'device/lx06_full/common.sh',
    'native_asr.sh': 'device/lx06_full/native_asr.sh',
}
EXECUTABLE = {'native_first_client.sh', 'native_asr_ctl', 'client_supervisor', 'ettsc'}
BACKENDS = {
    'deepseek': ('https://api.deepseek.com', 'deepseek-flash'),
    'glm': ('https://open.bigmodel.cn/api/paas/v4', 'glm-5.3-flash'),
    'kimi': ('https://api.moonshot.cn/v1', 'kimi-k2.6'),
    'minimax': ('https://api.minimaxi.com/v1', 'MiniMax-M2.7'),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    mode = path.lstat()
    if not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1:
        raise ValueError(f'regular file required: {path}')
    return path.read_bytes()


def verified(path, expected):
    data = read(path)
    if sha(data) != expected:
        raise ValueError(f'verified input digest differs: {path}')
    return data


def manifest(files):
    return ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()


def archive(files):
    output = io.BytesIO()
    if any(Path(name).is_absolute() or '..' in Path(name).parts for name in files):
        raise ValueError('unsafe package member')
    directories = sorted({str(parent) for name in files for parent in Path(name).parents if parent != Path('.')})
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for directory in directories:
            member = tarfile.TarInfo(directory)
            member.type = tarfile.DIRTYPE
            member.mode = 0o700
            tar.addfile(member)
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o700 if name in EXECUTABLE else 0o600
            tar.addfile(member, io.BytesIO(data))
    filters = [
        {'id': lzma.FILTER_ARM},
        {'id': lzma.FILTER_LZMA2, 'preset': 9, 'dict_size': 1024 * 1024},
    ]
    return lzma.compress(output.getvalue(), check=lzma.CHECK_CRC32, filters=filters)


def compact_inputs(path, ettsc, decoder):
    core = read(path / 'core.tar.xz')
    if read(path / 'xzdec') != decoder:
        raise ValueError('the shared decoder differs from the verified input')
    with tarfile.open(fileobj=io.BytesIO(core), mode='r:xz') as tar:
        matches = [member for member in tar.getmembers() if member.name == 'ettsc']
        if len(matches) != 1 or not matches[0].isreg() or matches[0].size != len(ettsc):
            raise ValueError('the shared runtime must contain exactly one verified ettsc')
        with tar.extractfile(matches[0]) as shared_ettsc:
            if shared_ettsc.read() != ettsc:
                raise ValueError('the shared ettsc differs from the verified input')
    return manifest({'core.tar.xz': core, 'xzdec': decoder})


def check_public(profile, core, shared, ettsc, decoder):
    if profile in MODEL_ROUTES:
        if sha(manifest(core)) != MODEL_ROUTES[profile]:
            raise ValueError('preview runtime mismatch ' + profile + ' ' + sha(manifest(core)))
    elif profile not in PUBLIC_ROUTES or sha(manifest(core)) != PUBLIC_ROUTES[profile]:
        raise ValueError('not a previously verified LX06 route ABI')
    if sha(ettsc) != TRIAL_ETTSC_SHA or sha(decoder) != DECODER_SHA:
        raise ValueError('public executable mismatch')
    if read(shared / 'core.tar.xz') != archive({'ettsc': ettsc}):
        raise ValueError('public shared runtime must contain only the pinned ettsc')
    if read(shared / 'xzdec') != decoder:
        raise ValueError('public shared decoder mismatch')


def route_profile(backend, search, followup, cues):
    if search not in ('off', 'auto') or (search == 'auto' and backend != 'deepseek'):
        raise ValueError('--web-search auto requires --backend deepseek')
    base, model = BACKENDS[backend]
    settings = {
        'BACKEND': backend, 'LLM_API_BASE': base, 'LLM_MODEL': model,
        'NATIVE_ENDPOINT_ENABLED': '0', 'FOLLOWUP_ENABLED': str(int(followup)),
        'SYSTEM1_FOLLOWUP_ENABLED': '0', 'AIVS_GUARD_ENABLED': '0', 'AIVS_EARLY_GUARD_ENABLED': '0',
        'FREEZE_NATIVE_PLAYER_ON_FALLBACK': '0', 'DEVICE_TTS_PERSISTENT': '0',
        'DEVICE_TTS_EARLY_START': '0', 'DEVICE_TTS_PREWARM': '0', 'LLM_WEB_SEARCH': search,
        'LLM_ROUTE_BEEP': str(int(cues)), 'LLM_END_BEEP': str(int(cues and followup)),
    }
    profile = read(ROOT / 'device/profiles/lx06-1.94.14-full.env').decode().splitlines()
    seen = set()
    for index, line in enumerate(profile):
        name = line.partition('=')[0]
        if name in settings:
            if name in seen:
                raise ValueError(f'duplicate profile setting: {name}')
            profile[index] = f'{name}={settings[name]}'
            seen.add(name)
    if seen != settings.keys():
        raise ValueError('incomplete route profile template')
    # Avoid a second, speculative completion on this memory-constrained model.
    return ('\n'.join(profile) + '\nLLM_WEB_SPECULATIVE=0\nLX06_ROUTE_EVENTS=1\n').encode()


def build(args):
    if args.output.exists() or args.output.is_symlink():
        raise ValueError('output directory already exists')
    reproduce = getattr(args, 'reproduce_trial', False)
    public = getattr(args, 'public_route', None)
    if public is not None:
        if reproduce or args.abi_receipt or args.abi_log or not args.shared_runtime:
            raise ValueError('public builds require a separate minimal shared runtime only')
    elif reproduce:
        if args.abi_receipt or args.abi_log or args.shared_runtime:
            raise ValueError('trial reproduction cannot take private evidence or a shared runtime')
        args.native_followup = args.voice_cues = True
    else:
        if not args.abi_receipt or not args.abi_log:
            raise ValueError('provide both --abi-receipt and --abi-log, or use --reproduce-trial')
        abi = json.loads(verified(args.abi_receipt, ABI_RECEIPT_SHA))
        verified(args.abi_log, ABI_LOG_SHA)
        if abi['json_abi_target'] is not True or abi['evidence_sha256'] != ABI_LOG_SHA:
            raise ValueError('verified LX06 JSON ABI proof required')
    ettsc = read(args.ettsc)
    trial_binary = sha(ettsc) == TRIAL_ETTSC_SHA
    if public is None and ((trial_binary and args.shared_runtime) or (not trial_binary and sha(ettsc) != ETTSC_SHA)):
        raise ValueError(f'verified input digest differs: {args.ettsc}')
    decoder = verified(args.decoder, DECODER_SHA)
    binaries = {name: read(args.components / name) for name in COMPONENTS}
    if read(args.components / 'route-components.sha256') != manifest(binaries):
        raise ValueError('route component digests differ')

    core = {name: read(ROOT / source) for name, source in SOURCES.items()}
    core.update(binaries)
    core['full.env'] = route_profile(args.backend, args.web_search, args.native_followup, args.voice_cues)
    core['capabilities.json'] = (json.dumps({
        'format': 1, 'mode': 'route-only', 'verified': {'json_abi': True},
        'native_followup': args.native_followup,
        'backend': args.backend, 'web_search': args.web_search,
        'native_library_sha256': sha(core['native_asr.so']),
    }) + '\n').encode()
    if public is not None:
        check_public(public, core, args.shared_runtime, ettsc, decoder)
    core['ettsc'] = ettsc
    core['manifest.sha256'] = manifest(core)

    if args.shared_runtime:
        package = {'shared.sha256': compact_inputs(args.shared_runtime, ettsc, decoder)}
        del core['ettsc']
        package_path = b'/data/lx06-route'
    else:
        package = {'xzdec': decoder}
        package_path = b'/tmp/lx06-route-package'
    package['core.tar.xz'] = archive(core)
    package['payload.sha256'] = manifest(package)
    template = read(ROOT / 'device/lx06_full/manager.sh')
    if template.count(b'\nKEY_NAME=api_key\n') != 1:
        raise ValueError('missing key selection in manager')
    if public in MODEL_ROUTES:
        template = template.replace(b'\nKEY_NAME=api_key\n', b'\nKEY_NAME=models\n')
    elif args.backend != 'deepseek':
        template = template.replace(b'\nKEY_NAME=api_key\n', f'\nKEY_NAME=api_key.{args.backend}\n'.encode())
    if template.count(b'@PAYLOAD_SHA@') != 1 or template.count(b'\nPACKAGE=$DATA\n') != 1:
        raise ValueError('manager template is invalid')
    template = template.replace(b'@PAYLOAD_SHA@', sha(package['payload.sha256']).encode())
    package['manager.sh'] = template.replace(b'\nPACKAGE=$DATA\n', b'\nPACKAGE=' + package_path + b'\n')
    package['install.sha256'] = manifest(package)
    if public is None and (reproduce or trial_binary) and sha(package['install.sha256']) != TRIAL_MANIFEST_SHA:
        raise ValueError('trial differs from the verified package; check source and toolchain versions')
    args.output.mkdir(mode=0o700)
    for name, data in package.items():
        mode = 0o700 if name in {'xzdec', 'manager.sh'} else 0o600
        fd = os.open(args.output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
    print(f'LX06 package for {package_path.decode()}: {sum(map(len, package.values()))} bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--components', type=Path, required=True)
    parser.add_argument('--public-route', choices=tuple(PUBLIC_ROUTES) + tuple(MODEL_ROUTES))
    parser.add_argument('--abi-receipt', type=Path)
    parser.add_argument('--abi-log', type=Path)
    parser.add_argument('--reproduce-trial', action='store_true',
                        help='only emit a byte-for-byte match of the pinned temporary package')
    parser.add_argument('--ettsc', type=Path, required=True)
    parser.add_argument('--decoder', type=Path, required=True)
    parser.add_argument('--shared-runtime', type=Path, help='use an existing verified shared runtime for the compact /data package')
    parser.add_argument('--native-followup', action='store_true')
    parser.add_argument('--voice-cues', action='store_true')
    parser.add_argument('--backend', choices=tuple(BACKENDS), default='deepseek')
    parser.add_argument('--web-search', choices=('off', 'auto'), default='off',
                        help='enable DeepSeek search and page reading (extra API usage)')
    try:
        build(parser.parse_args())
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
