"""LX06 原厂全双工版本。仅使用已校验的固定包，不读取设备凭据。"""
import argparse
import io
import lzma
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "trial"), str(HERE.parents[1])]
import manage
import speaker_layout

sha = manage.sha
CACHE = manage.ROOT / "backups/lx06-muse-dialogue-offline-20261227"
RELEASE = 7
LIVE_VERSION = 6
PACKAGE = CACHE / f"ram-trial/out-native-{RELEASE}/persistent"
SAVED = CACHE / f"voice-install-v{RELEASE}"
PIN = "6b05860d8ab863e924a73a550b36eafe4f211ea8131deb19e5ef11cd934bfabd"
PREVIOUS = {
    "PREVIOUS_BOOT": "f3b542538fe0b032087fa464cae0dbd2388361451fecc652dc89c7be5389b10d",
    "PREVIOUS_LOADER": "8cde03be78ffa670e00b9e757da5ae508bc5d0737178bc2fedd818f2a02f0bb7",
    "PREVIOUS_PACK": "34c07a7dd215c746cb6c87cfa614ac1270dc4ef5dba692919e1e7671b4a54a48",
    "PREVIOUS_INSTALL": "7fa42040f92ec7d99c2eefb7cae11d9858fa0d17010edf359d431584525852e9",
}
LIVE = {
    "LIVE_BOOT": "0681e87a6bfc6dd64f2abd616384b0166d7c5e673249f0a579599d491845da28",
    "LIVE_PACK": "93e1e8f98dd023ef7df07c2fbad40b95d562cce11c1d28e55284c04915db7f0a",
    "LIVE_LOADER": "81b662ac023627efce29d7e1c03256f34171cc495e5a1b290d7f064f2e4e2df0",
    "LIVE_INSTALL": "4ab6dde61d05694c83b10fd3815837af2942e563859d7c9d70db0ad90eca0039",
}
XZ = "0fef99d91061c62336d15b251b392d93a79122c3d78a4460539b03cec0f92983"

# 维护、网关及 SSH 初始化保持原样。只替换语音服务的启动分支。
HOOK = """# LX06_MUSE_NATIVE_DUPLEX_V@RELEASE@
voice=/data/lx06-muse-voice-v@RELEASE@
if valid_dir "$voice" && valid_file "$voice/voice.sh" @LOADER@ &&
    valid_file "$voice/boot.before" @BOOT@ &&
    [ ! -L "$voice/voice.tar.xz" ] && [ -f "$voice/voice.tar.xz" ] &&
    [ "$(sha256sum "$voice/voice.tar.xz" | cut -d' ' -f1)" = @PACK@ ] &&
    /bin/sh "$voice/voice.sh" eligible </dev/null >/dev/null 2>&1; then
    (
        trap "" HUP
        set -C
        exec /bin/sh "$voice/voice.sh" boot </dev/null >/tmp/lx06-voice-boot.log 2>&1
    ) &
    exit 0
fi
"""


def template(s, values):
    for key, value in values.items():
        s = s.replace("@" + key + "@", value)
    if re.search(r"@[A-Z][A-Z0-9_]*@", s):
        raise ValueError("校验字段不完整")
    return s


def archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.mode = 0o700 if name in ("manager.sh", "doubao-voice", "lx06-muse-dialogue",
                                         "voice.sh", "boot.before", "boot.voice") else 0o600
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def boot_before():
    import standby  # 仅原机旧版维护需要
    with tarfile.open(standby.BASE, "r") as tar:
        old = tar.extractfile("lx06-maintenance/ssh-start.sh").read()
    if sha(old) != standby.ORIGINAL or not old.endswith(b"exit 0\n"):
        raise ValueError("原版基线不匹配")
    boot = old[:-7] + standby.HOOK.replace("@SCRIPT@", manage.KEYS).encode() + b"exit 0\n"
    if sha(boot) != manage.BOOT:
        raise ValueError("按键启动文件不匹配")
    return boot


def build():
    _, _, v = manage.prepare(PACKAGE)
    if v["NEW_INSTALL"] != PIN:
        raise ValueError("全双工包与预期摘要不符")
    return assemble(PACKAGE, boot_before(), v)


def variant(source, public):
    """从共享的服务切换脚本中选择公开版或原机旧版，禁止嵌套或遗漏结束标记。"""
    active = None
    output = []
    for line in source.splitlines(keepends=True):
        tag = line.strip()
        if tag in ("# @legacy", "# @public"):
            if active is not None and (tag, active) != ("# @public", "# @legacy"):
                raise ValueError("语音模板分支嵌套")
            active = tag
        elif tag == "# @end":
            if active is None:
                raise ValueError("语音模板缺少分支")
            active = None
        elif active is None or (active == "# @public") == public:
            output.append(line)
    if active is not None:
        raise ValueError("语音模板分支未结束")
    return "".join(output)


def compress(data):
    packed = lzma.compress(data, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32,
                           filters=[{"id": lzma.FILTER_ARM},
                                    {"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 1048576}])
    if lzma.decompress(packed) != data:
        raise ValueError("压缩包验证失败")
    return packed


def assemble(package, boot, v):
    """只接受与运行清单一致的程序和基础启动入口。"""
    if sha(boot) != v["BOOT"]:
        raise ValueError("启动入口和待机校验值不符")
    contents = {f: (package / f).read_bytes() for f in manage.FILES}
    layout = speaker_layout.select(v["NEW_INSTALL"])
    optional = {}
    if layout is speaker_layout.MODELS:
        binary = contents.pop("doubao-voice")
        optional["doubao.xz"] = compress(binary)
        contents["install.sha256"] = contents["install.sha256"].replace(
            f"{sha(binary)}  doubao-voice\n".encode(), b"")
        v.update(ADDON=sha(optional["doubao.xz"]), DOUBAO=sha(binary),
                 CORE_INSTALL=sha(contents["install.sha256"]))
    packed = compress(archive(contents))
    v.update(PACK=sha(packed), XZ=XZ, **PREVIOUS, **LIVE, RELEASE=str(RELEASE), LIVE_VERSION=str(LIVE_VERSION))
    common = (manage.HERE / "guard.sh").read_text()
    prefix = "#!/bin/sh\n" + common[common.index("set -u\n"):common.index("base() {")]
    public = layout is not speaker_layout.LEGACY
    end = "keys_wait() {" if public else "preflight() {"
    prefix += common[common.index("preview() {"):common.index(end)]
    prefix += common[common.index("disarm() {"):common.index("restore() {")]
    service = variant((HERE / "voice.sh").read_text(), public)
    if layout is speaker_layout.MODELS:
        prefix += speaker_layout.optional_doubao()
        prefix += (HERE / "models.sh").read_text()
        prefix = prefix.replace("@NEW_INSTALL@", "@CORE_INSTALL@")
        service = service.replace("@NEW_INSTALL@", "@CORE_INSTALL@").replace(
            '[ -x "$dest/doubao-voice" ]', 'unpack_doubao "$dest"')
        service = service.replace('private "$V" && hash_is "$OFF"',
                                  'private "$V" && model_file "$V/doubao.xz" @ADDON@ && hash_is "$OFF"')
    loader = template(layout.render(prefix + service), v).encode()
    v["LOADER"] = sha(loader)
    anchor = b"route=/data/lx06-route\n"
    if boot.count(anchor) != 1:
        raise ValueError("启动入口不唯一")
    after = boot.replace(anchor, template(HOOK, v).encode() + anchor)
    v["AFTER"] = sha(after)
    files = {**optional, "voice.tar.xz": packed, "voice.sh": loader, "boot.before": boot, "boot.voice": after}
    for code in [loader, boot, after]:
        subprocess.run(["/bin/sh", "-n"], input=code, check=True)
    return files, v


PREFIX = r"""
V=/data/lx06-muse-voice-v@RELEASE@
S=/data/lx06-maintenance/ssh-start.sh
M=/data/lx06-maintenance
O=/data/lx06-route
T=/tmp/lx06-muse-switch
LOG=/tmp/lx06-voice-install.log
files_ok() {
    private "$1" && hash_is "$1/boot.before" @BOOT@ && hash_is "$1/boot.voice" @AFTER@ &&
       hash_is "$1/voice.sh" @LOADER@ && hash_is "$1/voice.tar.xz" @PACK@ &&
       [ "$(ls -ln "$1/voice.sh" | awk '{print $1,$2,$3,$4}')" = '-rwx------ 1 0 0' ] &&
       sh -n "$1/voice.sh" && sh -n "$1/boot.voice" && sh -n "$1/boot.before"
}
private "$M" && private "$O" && hash_is "$O/install.sha256" @OLD_INSTALL@ &&
    (cd "$O" && sha256sum -c install.sha256 >/dev/null) &&
    awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
        END{exit !(n==1 && ok)}' /proc/mounts || exit 11
"""

STAGE = r"""
absent "$T" && absent "$V" && absent /tmp/native_first_busy &&
    absent /tmp/native_followup/duplex.lease || exit 12
if hash_is "$S" @BOOT@; then
    absent "$N" && sh "$O/manager.sh" status | grep -qx FULL_READY || exit 12
    current=@BOOT@
    reserve=2200
# @legacy
elif hash_is "$S" @PREVIOUS_BOOT@; then
    old=/data/lx06-muse-voice-v4
    private "$old" && hash_is "$old/voice.sh" @PREVIOUS_LOADER@ &&
        hash_is "$old/voice.tar.xz" @PREVIOUS_PACK@ &&
        sh "$old/voice.sh" status | grep -q ' VOICE_STANDBY_READY$' || exit 12
    current=@PREVIOUS_BOOT@
    reserve=1100
# @end
else exit 12; fi
exec 8<"$M"
flock -n 8 || exit 13
[ "$(df -k /data | awk 'END{print $4}')" -gt "$((reserve+@SIZE_KIB@))" ] || exit 14
d=$(mktemp -d /data/.muse-voice.XXXXXX)
private "$d" || exit 15
f=$(mktemp /tmp/.muse-voice.XXXXXX)
clear_stage() {
    rm -f "$f"
    if private "$d"; then
        rm -f "$d/voice.sh" "$d/boot.before" "$d/boot.voice" "$d/voice.tar.xz"
        rmdir "$d"
    fi
}
trap clear_stage EXIT
cat >"$f"
hash_is "$f" @UPLOAD@ && tar -xf "$f" -C "$d" && files_ok "$d" &&
    [ "$(df -k /data | awk 'END{print $4}')" -gt "$reserve" ] &&
    hash_is "$S" "$current" && absent "$V" || exit 16
mv "$d" "$V"
sync
files_ok "$V" && echo PERSISTENT_STAGED || exit 17
df -k /data
"""
RUN = r"""
files_ok "$V" || exit 18
case "$action" in
  verify|install) hash_is "$S" @BOOT@ || exit 19 ;;
  verify-upgrade|upgrade) hash_is "$S" @PREVIOUS_BOOT@ || exit 19 ;;
  rollback|boot-test) hash_is "$S" @AFTER@ || exit 20 ;;
  recover) hash_is "$S" @BOOT@ && private "$T" || exit 21 ;;
esac
case "$action" in
  verify|verify-upgrade) sh "$V/voice.sh" "$action" @AFTER@ ;;
  install|rollback|recover|upgrade)
    log=$(mktemp /tmp/lx06-voice-change.XXXXXX)
    (trap '' HUP; exec /bin/sh "$V/voice.sh" "$action" @AFTER@) </dev/null >"$log" 2>&1 &
    echo "JOB $! $log" ;;
  status)
    if hash_is "$S" @AFTER@; then
        echo VOICE_AUTO_ENABLED
        sh "$V/voice.sh" status @AFTER@
        mail=/data/lx06-muse/wake-mail.json
        if absent "$mail"; then echo MAIL_NOT_SET
        elif [ ! -L "$mail" ] && [ -f "$mail" ] && [ -s "$mail" ] &&
            [ "$(ls -ln "$mail" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ]; then
            echo MAIL_PRIVATE_OK
        else echo MAIL_FILE_UNSAFE; fi
    elif hash_is "$S" @BOOT@; then
        echo ORIGINAL_BOOT
        sh "$O/manager.sh" status | grep -x FULL_READY
    else exit 22; fi
# @legacy
    sh /data/lx06-muse/standby.sh status | grep -E '^(STANDBY_RUNNING|STANDBY_STOPPED|WAITING_FOR_KEYS|MUTED)$' || :
# @end
    if [ ! -e /tmp/native_followup/duplex.lease ] && [ ! -e /tmp/native_first_busy ] &&
        [ ! -e /tmp/native_followup/route.pending ] && ! pidof lx06-muse-dialogue >/dev/null; then
        echo MUSE_IDLE_NO_LEASE
    fi
    awk '/MemAvailable:/{print $1,$2}' /proc/meminfo
    df -k /data ;;
  boot-test)
    # 已运行时只检查幂等性。没有执行维护、OTA 或 SSH 入口。
    sh "$V/voice.sh" status @AFTER@
    before=$(cat "$R/run/client.pid")
    sh "$V/voice.sh" boot
    [ "$before" = "$(cat "$R/run/client.pid")" ] && echo BOOT_REENTRY_NO_DUPLICATE || exit 23 ;;
esac
"""


def compact_loader(files, values):
    """只在切换时使用。保留原安装包和回退包，移走内存中重复的文件。"""
    loader = files["voice.sh"].decode()
    with tarfile.open(fileobj=io.BytesIO(lzma.decompress(files["voice.tar.xz"]))) as voice:
        with tarfile.open(fileobj=io.BytesIO(voice.extractfile("core.tar.xz").read())) as core:
            values = dict(values, RUNTIME_LIST=sha(core.extractfile("manifest.sha256").read()))

    def change(original, replacement):
        nonlocal loader
        if loader.count(original) != 1:
            raise ValueError("切换入口与原版不匹配")
        loader = loader.replace(original, replacement)

    change("\nundo_upgrade() {", "\n" + template((HERE / "compact.sh").read_text(), values) + "\nundo_upgrade() {")
    change('        previous_package "$T/previous" || exit 82',
           '        complete_previous || exit 82')
    change('    previous_package "$N" && { ready "$N"',
           '    release_new_copy || exit 87\n    previous_package "$N" && { ready "$N"')
    change('    mv "$T/new" "$N" && stock_ready upgrade && start_runtime ' + values["NEW_INSTALL"],
           '    finish_upgrade\n}\nfinish_upgrade() {\n'
           '    mv "$T/new" "$N" && release_duplicates && stock_ready upgrade && start_runtime ' +
           values["NEW_INSTALL"])
    change('        arm && online || return 76', '        arm && online && complete_previous || return 76')
    change('    upgrade|verify-upgrade) upgrade', '    resume-upgrade) resume_upgrade || exit $? ;;\n'
           '    upgrade|verify-upgrade) upgrade')
    return loader


def verify_archives(values):
    for version, prefix in ((4, "PREVIOUS"), (LIVE_VERSION, "LIVE")):
        saved = CACHE / f"voice-install-v{version}"
        for name, pin in (("boot.before", "BOOT"), ("boot.voice", prefix + "_BOOT"),
                          ("voice.sh", prefix + "_LOADER"), ("voice.tar.xz", prefix + "_PACK")):
            f = saved / name
            if f.is_symlink() or sha(f.read_bytes()) != values[pin]:
                raise ValueError(f"本机第{version}版归档不符")
        data = lzma.decompress((saved / "voice.tar.xz").read_bytes())
        old = CACHE / f"ram-trial/out-native-{version}/persistent"
        if sha((old / "install.sha256").read_bytes()) != values[prefix + "_INSTALL"]:
            raise ValueError("旧版安装清单不符")
        if archive({f: (old / f).read_bytes() for f in manage.FILES}) != data:
            raise ValueError("归档内容与旧版程序不符")


def command(action, files, values):
    payload = archive(files) if action in ("stage", "replace-live", "check-live") else b""
    header = manage.HEADER.split("valid() {")[0]
    running = ("check-live", "replace-live", "upgrade", "verify-upgrade")
    if action in ("status", "boot-test", *running):
        # 核对实际只读根分区和运行中的程序。强身份由同一次启动的管理进程持有。
        # fw_env 读取下一次启动参数可能因连续内存不足而失败。
        first = header.index('[ "$(fw_env -g board_id)"')
        last = header.index('[ "$(uci -c /usr/share/mico')
        header = header[:first] + header[last:]
    layout = speaker_layout.select(values["NEW_INSTALL"])
    public = layout is not speaker_layout.LEGACY
    if public and action in (*running, "resume-upgrade"):
        raise ValueError("旧版原地升级不适用于公开语音入口")
    script = header + layout.render(PREFIX)
    if public:
        script += speaker_layout.launcher_guard(layout)
    if action in running:
        script += r"""
private "$N" && { hash_is "$N/install.sha256" @LIVE_INSTALL@ ||
    hash_is "$N/install.sha256" @PREVIOUS_INSTALL@; } &&
    (cd "$N" && sha256sum -c install.sha256 >/dev/null) &&
    hash_is "$N/payload.sha256" @NEW_PAYLOAD@ &&
    awk 'NR==1{ok=(NF==11 && $1=="LX06_FULL_IDENTITY_V1" && $8=="LX06" &&
        $9=="1.94.14" && $10=="3" && $11=="boot0")}END{exit !(NR==1 && ok)}' "$R/run/identity.proof" &&
    sh "$N/manager.sh" status | grep -qx FULL_READY || exit 30
"""
    if action == "stage":
        script += variant(STAGE, public)
    elif action in ("replace-live", "check-live"):
        verify_archives(values)
        script += "action=" + action + "\n" + (HERE / "replace_live.sh").read_text()
    elif action in ("resume-upgrade", "upgrade"):
        payload = compact_loader(files, values).encode()
        subprocess.run(["/bin/sh", "-n"], input=payload, check=True)
        script += "action=" + action + "\n"
        script += r"""
files_ok "$V" && hash_is "$S" @PREVIOUS_BOOT@ || exit 19
helper=$(mktemp /tmp/.lx06-voice-job.XXXXXX)
trap 'rm -f "$helper"' EXIT
cat >"$helper"
hash_is "$helper" @UPLOAD@ && sh -n "$helper" || exit 24
log=$(mktemp /tmp/lx06-voice-change.XXXXXX)
trap - EXIT
(
    trap '' HUP
    trap 'rm -f "$helper"' EXIT
    /bin/sh "$helper" "$action" @AFTER@
) </dev/null >"$log" 2>&1 &
echo "JOB $! $log"
"""
    elif action in ("install", "rollback", "recover", "verify", "boot-test", "status",
                    "verify-upgrade"):
        script += "action=" + action + "\n" + variant(RUN, public)
    else:
        raise ValueError("无效操作")
    if layout is speaker_layout.MODELS:
        script = script.replace('files_ok() {', 'files_ok() {\n    model_file "$1/doubao.xz" @ADDON@ || return 1')
        if action == "stage":
            # 解压与取舍只发生在临时私有目录中。选用后每次开机都复核可选文件。
            script = script.replace('tar -xf "$f" -C "$d" && files_ok', 'tar -xf "$f" -C "$d" && '
                                    '{ model_has_doubao || rm "$d/doubao.xz"; } && files_ok')
            script = script.replace('rm -f "$d/voice.sh"', 'rm -f "$d/doubao.xz" "$d/voice.sh"')
    script = template(script, dict(values, UPLOAD=sha(payload), SIZE_KIB=str(300 + len(payload)//1024)))
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    return script, payload


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "stage", "verify", "install", "status",
                                           "rollback", "recover", "boot-test", "verify-upgrade", "upgrade",
                                           "resume-upgrade", "check-live", "replace-live"))
    args = parser.parse_args()
    files, v = build()
    print("BOOT", v["AFTER"], "PACK_BYTES", len(files["voice.tar.xz"]), flush=True)
    if args.action == "build":
        SAVED.mkdir(mode=0o700, exist_ok=True)
        for name, payload in files.items():
            path = SAVED / name
            if path.exists():
                if path.read_bytes() != payload:
                    raise ValueError("本机已有不同版本 " + name)
            else:
                with path.open("xb") as f:
                    f.write(payload)
        print("LOCAL_VERIFIED")
        return
    if any((SAVED / k).read_bytes() != data for k, data in files.items()):
        raise ValueError("本地版本与本次验证不一致")
    script, data = command(args.action, files, v)
    ret = subprocess.run([str(manage.CONNECT), shlex.join(["/bin/sh", "-c", script])],
                         input=data, timeout=150)
    raise SystemExit(ret.returncode)


if __name__ == "__main__":
    main()
