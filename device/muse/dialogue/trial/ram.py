"""复制并构建内存试用版。原按键、豆包和连续对话预览源码均保持不变。"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREVIEW = HERE.parent
ROOT = PREVIEW.parents[2]
RAM = "/tmp/lx06-route-package"


def edit(path, before, after, count=1):
    text = path.read_text()
    if text.count(before) != count:
        raise ValueError(f"源文件不匹配 {path.name} {before!r}")
    path.write_text(text.replace(before, after))


def stage_sources(work, native):
    copy = work / "source/device/muse"
    copy.mkdir(mode=0o700, parents=True)
    for name in ["Cargo.toml", "Cargo.lock", "build.sh", "testwire.py"]:
        shutil.copyfile(PREVIEW.parent/name,copy/name)
    shutil.copytree(PREVIEW.parent/"src",copy/"src")
    d=copy/"dialogue"
    shutil.copytree(PREVIEW,d,ignore=shutil.ignore_patterns("trial", "__pycache__"))
    if native:
        edit(d/"audio.rs","const NATIVE_DUPLEX: bool = false;", "const NATIVE_DUPLEX: bool = true;")
    edit(d/"enabled.h","/data/lx06-muse/dialogue.enabled",RAM+"/dialogue.enabled")
    edit(d/"dispatch.sh",'$home/dialogue.enabled',RAM+'/dialogue.enabled',2)
    edit(d/"audio.rs",'read_private("dialogue.enabled")?',f'scoped_record("{RAM}/dialogue.enabled", 32)?')
    edit(d/"test_live.py",'("/tmp/lx06-full", "./full"),',f'("{RAM}", "./private"),\n            ("/tmp/lx06-full", "./full"),')
    edit(d/"test_route.py","/data/lx06-route/",RAM+"/")
    edit(d/"extend.py","def extend_doubao(stage):",f'''    change(client, "/data/lx06-route/doubao-voice", "{RAM}/doubao-voice")
    change(client, "/data/lx06-route/lx06-muse-dialogue", "{RAM}/lx06-muse-dialogue")


def extend_doubao(stage):
    change(stage / "device/doubao/route/test_route.py", "/data/lx06-route/", "{RAM}/")''')
    edit(d/"voice_stage.py",'    files = sorted(f for f in p.iterdir()',f'''    change(manager, "PACKAGE=/data/lx06-route\\n", "PACKAGE={RAM}\\n")
    change(manager, "RUNTIME_FILES=$PACKAGE\\n", "RUNTIME_FILES=$DATA\\n")
    files = sorted(f for f in p.iterdir()''')
    return d


def build(work, native=True):
    d = stage_sources(work, native)
    edit(d/"replay.sh",'root=$(cd "$here/../../.." && pwd)','root=$RAM_ROOT')
    edit(d/"replay.sh",'work=$(mktemp -d /private/tmp/lx06-muse-replay.XXXXXXXX)','work=$RAM_WORK')
    import os
    subprocess.run(["sh",d/"replay.sh"],check=True,env=dict(os.environ,RAM_ROOT=str(ROOT),RAM_WORK=str(work)))


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--native-duplex", action="store_true", default=True)
    mode.add_argument("--half-duplex", action="store_false", dest="native_duplex")
    args=parser.parse_args()
    build(args.work.resolve(), args.native_duplex)
