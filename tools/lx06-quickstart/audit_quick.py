"""检查快装新增文件及最终发布清单。仅检查本地字节，不上传、不解包到磁盘。"""

import argparse
import hashlib
import io
import lzma
import re
import stat
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
# 项目按 V8 构建的程序（含两种语音配置）和随源码提供的固定测试/构建材料。
# 不按文件名、架构或可执行位放行。仓库新增文件没有任何二进制例外。
BUILT = {
    "ettsc": {"93936a6f31986337f9bb001bc3804d4c31d9d2f0d21c58d07313f81334ce49f8"},
    "lx06-full/xzdec": {
        "0fef99d91061c62336d15b251b392d93a79122c3d78a4460539b03cec0f92983"
    },
    "client_supervisor": {
        "a5b006bc97efd2bf9d7c1f5ac33e9dcbfb972673181437468206740de72d570a"
    },
    "native_asr.so": {
        "73148d27052209f1bc6a8fc100d9bca1e25c24a4634c75628c1a13194232b73a",
        "289a6b73cef12e7c84452782028454417152cf9bcaa72a433de10b5ec65610a6",
    },
    "native_asr_ctl": {
        "004e209e5511b64077f782d97d645642e795f267f7bd0e2d50027f14e705aea9",
        "715a5bbac42f13af2a17d28db8d08860fc48d841f610a4d00968f39692bb10c9",
    },
    "lx06-route/doubao-voice": {
        "900ebdf6430966c9a57f155528c9536165ec78f2ec9e7bc1ad9a685f8dbeafce"
    },
    "pair-worker": {"d31491e530f844cf17e356c174fb5f63e6da0e650d932cf5516806f3348deef7"},
    "radio": {"f8edf84eb0e78c440dd93638f9eecbeaf675261420dd3854303df2e1d3de0da4"},
    "session": {"a5745ad687a4b1e724898a6970fc014950ec8bff80a0a577c928ac254c0b1e9c"},
    "doubao.xz": {"ed4967e7308309ba9e85733c6f6e2c1ae7dd4ee27d509d0b5219afa253062ea9"},
    "lx06-muse-dialogue": {
        "8e6e65d95b48fce7f861ff44b205023bdf474c23a451334e7989bae27b8bca0a"
    },
}
SOURCE = {
    "source/sdk/xplat/mg_link_setup/include/mgls_config.h": "9d88764199c1d99969a1a3c81c7e7d5b0ca0f8ef85ed473ac5841828deb27648",
    "source/sdk/xplat/mg_link_setup/include/mg_link_setup.h": "f2ba31f69e73f07bd64709170cbc1d54a0d261d905bc073a378bd921614c05b5",
    "source/sdk/linux/tests/vectors/link_pairing_v5.json": "0d73b82860eba7fd01e073ae9324b65f103fa81e0e03547e64ea58b2dca96488",
    "source/xz-5.8.4.tar.gz": "0014c7886930454fe8bd4228665b51af55eeae560ea135c9c4cd33f55b2591d9",
    "source/device/ettsc/tests/fixtures/tone-24k-mono.mp3": "bafd894949ce913622f0d25a3c50e25aeef965b940dee300d89ea02a69af2023",
}
PRIVATE = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY|openssh-key-v1\x00|PuTTY-User-Key-File-[123]:"
    rb"|(?:mgst_|sk-|github_pat_|gh[pousr]_)[A-Za-z0-9_-]{20,}"
    rb"|(?i:(?:^|[\s\"'{,])(?:serial(?:[_ -]?(?:no|number))?|sn|"
    + "序列号".encode()
    + rb")[\s\"']*[:=][\s\"']*[a-z0-9_-]{6,})"
    rb"|\b[0-9]{4,6}/[A-Z0-9]{6,}\b|\b(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}\b"
    rb"|(?<![\d.])(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\d.])"
    rb"|(?i:/(?:Users|Volumes|home|private/var/folders)/[\w.-]+|[a-z]:[\\/]+(?:Users|Documents and Settings)[\\/]+)",
    re.MULTILINE,
)
UNSAFE = re.compile(
    r"(^|/)(boot[01]|system[01]|ramdisk|rootfs|firmware|recovery)([.-]|$)"
    r"|(^|/)(?:boot|system|uImage|zImage|bootloader|ramfs)(?:$|[.](?:gz|xz|tar))|(^|/)(?:etc/(?:init\.d|dropbear)|usr/(?:bin|lib)|squashfs-root|backups?)/"
    r"|(^|/)\.(?:lx06-)?ssh(/|$)"
    r"|(^|/)(?:ssh_host_(?:[a-z0-9_]+_)?key|dropbear_[a-z0-9_]+_host_key|"
    r"id_(?:rsa|dsa|ecdsa|ed25519)(?:_sk)?)(?:\..*)?$"
    r"|(^|/)(?:rc\.local(?:\..*)?|done-original|host_rsa|authorized_keys|"
    r"known_hosts|serialno|serial|sdk_token|api_key|\.env|mipns-xiaomi|mico_aivs_lab|update|stock-record\.json)$"
    r"|\.(?:img|ubi|ubifs|dtb|dump|bin|raw|squashfs|pem|key|pub|p12|pfx|ppk|der|dll|dylib|exe|o|a|so(?:\.\d+)*)$",
    re.IGNORECASE,
)
MAGIC = (
    b"ANDROID!",
    b"hsqs",
    b"UBI#",
    b"\xd0\r\xfe\xed",
    b"\x27\x05\x19\x56",
    b"\x7fELF",
    b"MZ",
    b"\xcf\xfa\xed\xfe",
    b"PK\x03\x04",
)


def validate_name(name, allowed=False):
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != name
        or "\\" in name
        or ":" in name
        or PRIVATE.search(name.encode())
        or (UNSAFE.search(name) and not allowed)
    ):
        raise ValueError("路径疑似包含固件、备份、个人信息或未经审核的程序")


def scan(name, data, *, bundle=False, depth=0):
    digest = hashlib.sha256(data).hexdigest()
    approved = bundle and depth > 0 and digest in BUILT.get(name, ())
    validate_name(name, approved)
    if depth > 6:
        raise ValueError("归档嵌套过深")
    if approved or (bundle and depth == 0 and SOURCE.get(name) == digest):
        return
    if bundle and name.endswith((".tar", ".tar.xz", ".tgz")):
        if depth == 0 and name not in {
            "tasks.tar",
            "base.tar",
            "voice.tar",
            "pair.tar",
        }:
            raise ValueError("未审核的附加归档")
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            seen = set()
            for member in tar:
                if not member.isfile() or member.name in seen or member.size > 32 << 20:
                    raise ValueError("归档成员异常")
                seen.add(member.name)
                scan(
                    member.name,
                    tar.extractfile(member).read(),
                    bundle=True,
                    depth=depth + 1,
                )
        return
    if bundle and name.endswith(".xz") and data.startswith(b"\xfd7zXZ\0"):
        scan(name, lzma.decompress(data), bundle=True, depth=depth + 1)
        return
    if data.startswith(MAGIC) or b"\x00" in data:
        raise ValueError("出现镜像或未经核对的二进制文件")
    if PRIVATE.search(data):
        raise ValueError("疑似含有私钥、凭据、设备标识、内网地址或开发机路径")
    if name.endswith(".sha256") or name == "SHA256SUMS":
        for line in data.decode().splitlines():
            fields = line.split(maxsplit=1)
            if len(fields) != 2 or not re.fullmatch("[a-f0-9]{64}", fields[0]):
                raise ValueError("摘要清单格式异常")
            member = fields[1].removeprefix("*")
            validate_name(member, bundle and depth > 0 and member in BUILT)


def bundle_files(files):
    expected = b"".join(
        hashlib.sha256(data).hexdigest().encode() + b"  " + name.encode() + b"\n"
        for name, data in sorted(files.items())
        if name != "SHA256SUMS"
    )
    if not expected or files.get("SHA256SUMS") != expected:
        raise ValueError("打包清单与实际文件不符")
    for index, (name, data) in enumerate(sorted(files.items()), 1):
        try:
            scan(name, data, bundle=True)
        except ValueError as exc:
            raise ValueError(f"打包清单第 {index} 项未通过。{exc}") from None


def scan_zip(path):
    files = {}
    with zipfile.ZipFile(path) as z:
        for member in z.infolist():
            name = member.filename.removeprefix(path.stem + "/")
            if (
                name == member.filename
                or name in files
                or member.file_size > 40 << 20
                or not stat.S_ISREG(member.external_attr >> 16)
            ):
                raise ValueError("ZIP 目录或文件类型异常")
            files[name] = z.read(member)
    bundle_files(files)
    return len(files)


def new_files(base):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    # 同时检查工作区与暂存区，防止暂存后替换文件绕过检查。
    count = 0
    for cached in (False, True):
        # 旧文档可能含既有地址示例。对修改的文件另查新增行，不打印命中内容。
        changes = git(
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--diff-filter=M",
            "-U0",
            *(["--cached"] if cached else []),
            base,
            "--",
        )
        for line in changes.splitlines():
            if line.startswith(b"Binary files ") or (
                line.startswith(b"+") and PRIVATE.search(line[1:])
            ):
                raise ValueError("既有文件的新增内容可能含有敏感信息或二进制")
        names = git(
            "diff",
            "--no-renames",
            "--diff-filter=A",
            "--name-only",
            "-z",
            *(["--cached"] if cached else []),
            base,
            "--",
        )
        if not cached:
            names += git("ls-files", "-z", "--others", "--exclude-standard")
        for raw in sorted(set(names.split(b"\0")) - {b""}):
            name = raw.decode()
            if cached:
                if not git("ls-files", "-s", "--", name).startswith(b"100"):
                    raise ValueError("暂存区有非常规文件")
                data = git("show", ":" + name)
            else:
                path = ROOT / name
                if path.is_symlink() or not path.is_file():
                    raise ValueError("新增路径不是普通文件")
                data = path.read_bytes()
                count += 1
            scan(name, data)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="30913e5", help="快装分支开始前的提交")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    print("新增文件扫描通过", new_files(args.base))
    if args.zip:
        print("打包清单扫描通过", scan_zip(args.zip))
