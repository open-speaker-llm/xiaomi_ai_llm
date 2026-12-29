"""为已安装 duplex10 的 LX06 构建和管理 V8 纯语音版。固定目标为 SSH 别名 lx06-muse。"""
import argparse
import getpass
import os
from pathlib import Path
import re
import subprocess
import sys
import warnings

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "dialogue/permanent")]
import deploy
import provision_mail
import provision_sdk
from ssh_stream import frame
from speaker_layout import (PUBLIC, PUBLIC_VOICE, MODELS, MODELS_VOICE,
                            installed_kit, launcher_guard, select)

manage = deploy.manage
sha = manage.sha
CONNECT = HERE / "connect.sh"
TOOLS = (
    "speaker_layout.py", "ssh_stream.py", "kit.py", "connect.sh",
    "provision_mail.py", "provision_sdk.py", "pairing/pair.py", "pairing/session.sh",
    "dialogue/permanent/deploy.py", "dialogue/permanent/voice.sh",
    "dialogue/trial/manage.py", "dialogue/trial/guard.sh",
)


def read(path, pin=None):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"缺少常规文件 {path.name}")
    data = path.read_bytes()
    if pin and sha(data) != pin:
        raise ValueError(f"文件校验失败 {path.name}")
    return data


def verify(package):
    manifest = read(package / "install.sha256")
    layout = select(sha(manifest))
    expected = "".join(f"{sha(read(package / name))}  {name}\n"
                       for name in sorted(manage.FILES) if name != "install.sha256")
    if expected.encode() != manifest:
        raise ValueError("语音程序与所选版本的清单不匹配")
    v = manage.prepare(package)[2]
    v.update(OLD_INSTALL=layout.route, OLD_PAYLOAD=layout.payload)
    return v


def pack(work, pair, dest):
    from pairing.pair import PINS, prepare
    package = work / "dialogue/out/persistent"
    layout = select(verify(package)["NEW_INSTALL"])
    if layout is not PUBLIC:
        raise ValueError("新工具只用于公开版。旧设备请保留原安装包和维护工具。")
    prepare(pair, layout=layout)
    entries = {name: read(HERE / name) for name in TOOLS}
    entries["voice-start.sh"] = read(HERE.parent / "doubao/releases/voice-start.sh", PUBLIC.boot)
    entries.update({"voice/" + name: read(package / name) for name in manage.FILES})
    for name, pin in PINS.items():
        entries["pairing/" + name] = read(pair / name, pin)
    dest.mkdir(mode=0o700)
    for name, content in sorted(entries.items()):
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(content)
        path.chmod(0o700 if name == "connect.sh" else 0o600)
    (dest / "SHA256SUMS").write_text("".join(
        f"{sha(content)}  {name}\n" for name, content in sorted(entries.items())))
    check_kit(dest)
    print("KIT_CREATED", dest)


def check_kit(folder):
    from pairing.pair import PINS, prepare
    names = [*TOOLS, *("voice/" + k for k in manage.FILES),
             *("pairing/" + k for k in PINS)]
    layout = installed_kit(folder)
    if layout is not PUBLIC:
        raise ValueError("请用与旧版配套的维护工具")
    base = read(folder / "voice-start.sh", layout.boot)
    names.append("voice-start.sh")
    expected = "".join(f"{sha(read(folder / k))}  {k}\n" for k in sorted(names))
    if expected.encode() != read(folder / "SHA256SUMS"):
        raise ValueError("本地工具包有变动")
    prepare(folder / "pairing", layout=layout)
    verify(folder / "voice")
    assemble(folder, base)


def assemble(folder, base):
    if installed_kit(folder) is not PUBLIC or sha(base) != PUBLIC.boot:
        raise ValueError("公开豆包启动入口不匹配")
    v = verify(folder / "voice")
    v["BOOT"] = PUBLIC.boot
    files, values = deploy.assemble(folder / "voice", base, v)
    if values["AFTER"] != PUBLIC_VOICE:
        raise ValueError("生成的语音入口与公开启动器清单不一致")
    return files, values


def remote(script, data=b"", *, timeout=150):
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    cmd, stream = frame(script, data)
    result = subprocess.run([str(CONNECT), cmd], input=stream,
                            text=False, capture_output=True, timeout=timeout)
    if result.returncode:
        raise SystemExit(f"音箱拒绝操作或 SSH 失败，代码 {result.returncode}。先检查 status。")
    return result.stdout


# 原始脚本必须匹配固定摘要才允许传回。只读取固定路径的启动脚本及程序摘要。
BASE = r"""
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
D=/data/lx06-muse
M=/data/lx06-maintenance
O=/data/lx06-route
S=$M/ssh-start.sh
V=/data/lx06-muse-voice-v7
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
private() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ldn "$1"|awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
digest() {
    [ -f "$1" ] && [ ! -L "$1" ] || return 1
    sha256sum "$1" | cut -d' ' -f1
}
idle() {
    absent /tmp/native_followup/duplex.lease && absent /tmp/native_first_busy &&
        absent /tmp/native_followup/route.pending && absent /tmp/lx06-muse-switch &&
        ! pidof lx06-muse-dialogue >/dev/null
}
[ "$(id -u)" = 0 ] && [ "$(micocfg_model)" = LX06 ] &&
    [ "$(uci -c /usr/share/mico get version.version.ROM)" = 1.94.14 ] &&
    awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" && (","$4",")~/,ro,/)}
        END{exit !(n==1 && ok)}' /proc/mounts || exit 10
private "$M" && private "$O" && [ "$(digest "$O/install.sha256")" = @OLD_INSTALL@ ] &&
    (cd "$O" && sha256sum -c install.sha256 >/dev/null) || exit 11
@LAUNCHER@
"""
# 旧目录由旧版维护包管理。不接管、删除或修改旧入口和旧文件。
DIRECT_ONLY = r"""
no_previous_client() {
    absent "$D/lx06-muse" && absent "$D/standby.sh" &&
        absent "$D/boot.before-muse" && absent "$D/enabled" &&
        absent /tmp/lx06-muse-standby && ! pidof lx06-muse >/dev/null
}
if ! absent "$D"; then private "$D" || exit 13; fi
no_previous_client || exit 13
"""
INSPECT = BASE + DIRECT_ONLY + r"""
s=$(digest "$S")
case "$s" in
    @BASE@|@VOICE@) ;;
    *) exit 12 ;;
esac
if absent "$V"; then staged=no; elif private "$V"; then staged=yes; else exit 14; fi
printf '%s %s\n' "$s" "$staged"
"""


def entry_script(script, layout):
    return (layout.render(script).replace("@LAUNCHER@", launcher_guard(layout))
            .replace("@OLD_INSTALL@", layout.route)
            .replace("@BASE@", layout.boot).replace("@VOICE@", MODELS_VOICE if layout is MODELS else PUBLIC_VOICE))


def inspect():
    layout = installed_kit(HERE)
    if layout is not PUBLIC:
        raise ValueError("旧版请用原工具维护")
    files, values = assemble(HERE, read(HERE / "voice-start.sh", PUBLIC.boot))
    header = remote(entry_script(INSPECT, layout)).strip()
    if not re.fullmatch(rb"[a-f0-9]{64} (yes|no)", header):
        raise ValueError("音箱状态响应格式异常")
    boot, staged = header.decode().split()
    state = {PUBLIC.boot: "BASE", PUBLIC_VOICE: "VOICE"}.get(boot)
    if not state or (state == "VOICE" and staged != "yes"):
        raise ValueError("未知启动入口或语音包缺失，停止操作")
    return state, staged == "yes", files, values


def voice(action, files, values):
    cmd, payload = deploy.command(action, files, values)
    return remote(cmd, payload)


def show(data):
    for line in data.decode("ascii", "ignore").splitlines():
        if re.fullmatch(r"(?:[0-9]+ )?[A-Z][A-Z0-9_]{0,48}", line):
            print(line, flush=True)


def expect(result, marker):
    if marker not in result.splitlines():
        raise ValueError("未确认设备状态 " + marker.decode())
    show(result)


def change(action, files, v):
    job = voice(action, files, v).strip()
    if not re.fullmatch(rb"JOB [1-9][0-9]* /tmp/lx06-voice-change\.[A-Za-z0-9]{6}", job):
        raise ValueError("未确认后台任务，请检查 status")
    # 只看此次任务是否退出。产品状态还要独立核对，不能把 JOB 当作成功。
    pid = job.split()[1].decode("ascii")
    wait = f"""i=0
while kill -0 {pid} 2>/dev/null; do
    i=$((i+1))
    [ "$i" -le 120 ] || exit 31
    sleep 1
done
"""
    remote(wait, timeout=135)
    result = voice("status", files, v)
    if action == "install":
        expect(result, b"VOICE_AUTO_ENABLED")
        if not re.search(rb"(?m)^\d+ VOICE_STANDBY_READY$", result):
            raise ValueError("语音待机未就绪")
    else:
        expect(result, b"ORIGINAL_BOOT")
        if b"FULL_READY" not in result.splitlines():
            raise ValueError("原语音服务未恢复")


def install_voice(state, staged, files, v):
    if state == "VOICE":
        expect(voice("status", files, v), b"VOICE_AUTO_ENABLED")
        return
    if state != "BASE":
        raise ValueError("仅支持从已就绪的公开豆包入口安装")
    if not staged:
        expect(voice("stage", files, v), b"PERSISTENT_STAGED")
    verified = voice("verify", files, v)
    if not re.search(rb"(?m)^\d+ EXPANSION_VERIFIED$", verified):
        raise ValueError("展开测试未通过")
    change("install", files, v)


def sender_file(path):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("请在本机交互终端输入发件地址")
    warnings.simplefilter("error", getpass.GetPassWarning)
    address = getpass.getpass("已在 Muse 验证的 Google 发件地址 ").strip()
    if (len(address) > 254 or
            not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9.-]+", address)):
        raise SystemExit("发件地址格式无效")
    if getpass.getpass("再次输入同一发件地址 ").strip() != address:
        raise SystemExit("两次地址不一致")
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(address)
    except FileExistsError:
        raise SystemExit("地址文件已存在，未覆盖。") from None
    print("SENDER_FILE_CREATED")


def mail_check(v):
    layout = select(v["NEW_INSTALL"])
    cmd = layout.render(provision_mail.CHECK).replace("@BOOT@", v["AFTER"]).replace("@BINARY@", layout.client)
    return cmd


def mail_remove_command(v):
    return mail_check(v) + r"""
exec 9<"$D"
flock -n 9 || exit 15
p=$D/wake-mail.json
[ ! -L "$p" ] && [ -f "$p" ] &&
    [ "$(ls -ln "$p" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ] || exit 16
rm "$p"
sync
[ ! -e "$p" ] && echo MAIL_REMOVED
"""


def mail_remove(v):
    expect(remote(mail_remove_command(v)), b"MAIL_REMOVED")
    print("请在 Google 账号中撤销此应用专用密码。")


# 清理前只取文件类型、链接数和权限，绝不读出授权内容。
MAIL_GUARD = r"""
mail=$D/wake-mail.json
safe_mail() {
    absent "$mail" || {
        [ ! -L "$mail" ] && [ -f "$mail" ] &&
        [ "$(ls -ln "$mail" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ]
    }
}
"""
MAIL_CLEANUP = r"""
safe_mail || exit 39
if ! absent "$mail"; then
    rm "$mail"
    sync
    absent "$mail" || exit 39
    echo MAIL_REMOVED
fi
"""


def uninstall_check(layout):
    check = BASE + DIRECT_ONLY + MAIL_GUARD + r"""
if absent "$D"; then echo NO_DIRECTORY
elif private "$D" && idle && safe_mail; then echo SAFE_TO_REMOVE
else echo CHECK_MAIL_OR_BUSY; fi
"""
    return entry_script(check, layout)


def uninstall_command(files, layout):
    cmd = BASE + DIRECT_ONLY + MAIL_GUARD + r"""
private "$D" && idle && [ "$(digest "$S")" = @BASE@ ] &&
    absent /tmp/lx06-route-package && ! pidof lx06-muse >/dev/null &&
    sh "$O/manager.sh" status | grep -qx FULL_READY || exit 33
exec 8<"$M"
flock -n 8 && idle && [ "$(digest "$S")" = @BASE@ ] || exit 34
exec 9<"$D"
flock -n 9 || exit 35
no_previous_client || exit 36
if ! absent "$V"; then
"""
    if layout is MODELS:
        cmd += '    count=4; if model_has_doubao; then count=5; fi\n'
        cmd += '    private "$V" && [ "$(ls -A "$V" | wc -l)" -eq "$count" ] || exit 37\n'
    else:
        cmd += '    private "$V" && [ "$(ls -A "$V" | wc -l)" = 4 ] || exit 37\n'
    for name, data in files.items():
        if layout is MODELS and name == "doubao.xz":
            cmd += f'    model_file "$V/doubao.xz" {sha(data)} || exit 38\n'
            continue
        cmd += f'    [ "$(digest "$V/{name}")" = {sha(data)} ] || exit 38\n'
    cmd += "fi\n" + MAIL_CLEANUP + r"""
if ! absent "$V"; then
"""
    if layout is MODELS:
        cmd += '    if model_has_doubao; then rm "$V/doubao.xz"; fi\n'
    cmd += r"""    rm "$V/voice.sh" "$V/voice.tar.xz" "$V/boot.before" "$V/boot.voice"
    rmdir "$V"
fi
sync
absent "$mail" || exit 39
echo PROGRAM_REMOVED_PAIRING_RETAINED
"""
    return entry_script(cmd, layout)


def uninstall(state, staged, files, v):
    layout = select(v["NEW_INSTALL"])
    marker = remote(uninstall_check(layout)).strip()
    if marker == b"NO_DIRECTORY" and not staged and state == "BASE":
        print("NO_PROGRAM")
        return
    if marker != b"SAFE_TO_REMOVE":
        raise SystemExit("音箱忙或邮件授权文件不安全。请先核对文件和权限，未开始卸载。")
    if state == "VOICE":
        change("rollback", files, v)
    result = remote(uninstall_command(files, layout))
    expect(result, b"PROGRAM_REMOVED_PAIRING_RETAINED")
    if b"MAIL_REMOVED" in result.splitlines():
        print("音箱已清除邮件授权。请在 Google 账号中撤销该应用专用密码。")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("pack", help="从本机的构建目录生成新工具包")
    for arg in ("work", "pair", "dest"):
        p.add_argument(arg, type=Path)
    for name in ("verify", "status", "sdk", "install", "rollback", "recover", "uninstall",
                 "mail-disable"):
        sub.add_parser(name)
    for name in ("sender", "mail"):
        sub.add_parser(name).add_argument("sender_file", type=Path)
    args = parser.parse_args()
    action = args.action
    if action == "pack":
        pack(args.work, args.pair, args.dest)
        return
    check_kit(HERE)
    if action == "sender":
        if args.sender_file.resolve().is_relative_to(HERE):
            raise ValueError("请将发件地址保存在工具包之外")
        sender_file(args.sender_file)
        return
    if action == "verify":
        print("KIT_OK")
        return
    state, staged, files, v = info = inspect()
    print("ENTRY", state, "STAGED" if staged else "NO_STAGE", flush=True)
    if action == "status":
        if staged:
            show(voice("status", files, v))
        else:
            expect(remote(entry_script(BASE, select(v["NEW_INSTALL"])) + 'sh "$O/manager.sh" status | grep -x FULL_READY\n'), b"FULL_READY")
        return
    if action == "sdk" and state == "BASE" and not staged:
        provision_sdk.CONNECT = CONNECT
        provision_sdk.main([])
    elif action == "install":
        install_voice(*info)
    elif action == "rollback" and state == "VOICE":
        change(action, files, v)
    elif action == "recover" and state == "BASE" and staged:
        change(action, files, v)
    elif action == "uninstall":
        uninstall(*info)
    elif action == "mail" and state == "VOICE":
        provision_mail.CONNECT = CONNECT
        layout = select(v["NEW_INSTALL"])
        provision_mail.BOOT = v["AFTER"]
        provision_mail.BINARY = layout.client
        provision_mail.CHECK = layout.render(provision_mail.CHECK)
        provision_mail.SENDER = args.sender_file
        provision_mail.main([])
    elif action == "mail-disable" and state == "VOICE":
        mail_remove(v)
    else:
        raise ValueError("当前安装状态不适用此操作")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError, subprocess.SubprocessError):
        raise SystemExit("操作中断。请先检查本机文件和音箱状态，不要发送密码或截图。") from None
