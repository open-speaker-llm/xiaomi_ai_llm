"""只生成可由公开源码复现的 LX06 语音合成和解压文件。"""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_package import DECODER_SHA, TRIAL_ETTSC_SHA, archive, manifest, verified


def write(folder, speech, decoder):
    ettsc = verified(speech, TRIAL_ETTSC_SHA)
    xzdec = verified(decoder, DECODER_SHA)
    files = {"ettsc": ettsc, "shared/core.tar.xz": archive({"ettsc": ettsc}),
             "shared/xzdec": xzdec}
    folder.mkdir(mode=0o700)
    (folder / "shared").mkdir(mode=0o700)
    for name, data in files.items():
        with (folder / name).open("xb") as f:
            f.write(data)
        (folder / name).chmod(0o700 if name == "shared/xzdec" else 0o600)
    (folder / "SHA256SUMS").write_bytes(manifest(files))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("ettsc", type=Path)
    parser.add_argument("xzdec", type=Path)
    args = parser.parse_args()
    write(args.out, args.ettsc, args.xzdec)
