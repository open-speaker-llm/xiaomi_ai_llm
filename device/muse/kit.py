"""为已安装 duplex10 的 LX06 构建和管理第七版。固定目标为 SSH 别名 lx06-muse。"""
import argparse
import getpass
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import warnings

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "dialogue/permanent")]
import deploy
import install
import provision_mail
import provision_sdk
import standby
from speaker_layout import (PUBLIC, LEGACY, PUBLIC_KEYS, PUBLIC_VOICE,
                            installed_kit, launcher_guard, select)

manage = deploy.manage
sha = manage.sha
CONNECT = HERE / "connect.sh"
KEY_PIN = "a8890b0c14af46707089ea725c893c2e948846badb8e2917e7b2ec24d4d5bcac"
KEY_NAME = "lx06-muse-keys"
TOOLS = (
    "speaker_layout.py", "kit.py", "connect.sh", "standby.sh", "standby.py", "install.py",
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
        raise ValueError("语音程序和第七版清单不匹配")
    v = manage.prepare(package)[2]
    v.update(OLD_INSTALL=layout.route, OLD_PAYLOAD=layout.payload)
    return v


def pack(work, pair, dest):
    from pairing.pair import PINS, prepare
    package = work / "dialogue/out/persistent"
    layout = select(verify(package)["NEW_INSTALL"])
    prepare(pair, layout=layout)
    entries = {name: read(HERE / name) for name in TOOLS}
    if layout is PUBLIC:
        entries["voice-start.sh"] = read(HERE.parent / "doubao/releases/voice-start.sh", PUBLIC.boot)
    entries.update({"voice/" + name: read(package / name) for name in manage.FILES})
    entries[KEY_NAME] = read(work / KEY_NAME, KEY_PIN)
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
    names = [*TOOLS, KEY_NAME, *("voice/" + k for k in manage.FILES),
             *("pairing/" + k for k in PINS)]
    layout = installed_kit(folder)
    if layout is PUBLIC:
        read(folder / "voice-start.sh", layout.boot)
        names.append("voice-start.sh")
    expected = "".join(f"{sha(read(folder / k))}  {k}\n" for k in sorted(names))
    if expected.encode() != read(folder / "SHA256SUMS"):
        raise ValueError("本地工具包有变动")
    read(folder / KEY_NAME, KEY_PIN)
    prepare(folder / "pairing", layout=layout)
    verify(folder / "voice")
    if layout is PUBLIC:
        assemble(folder, read(folder / "voice-start.sh", layout.boot))


def assemble(folder, base, legacy=False):
    layout = installed_kit(folder)
    if legacy and layout is PUBLIC:
        raise ValueError("旧版四键程序不能与公开入口混装")
    expected = PUBLIC.boot if layout is PUBLIC else standby.ORIGINAL
    if sha(base) != expected or not base.endswith(b"\nexit 0\n"):
        raise ValueError("duplex10 启动脚本不匹配")
    v = verify(folder / "voice")
    key = read(folder / KEY_NAME, KEY_PIN)
    script = read(folder / "standby.sh", manage.KEYS)
    if layout is PUBLIC:
        if script.count(LEGACY.manager.encode()) != 1:
            raise ValueError("待机脚本缺少管理器校验")
        script = script.replace(LEGACY.manager.encode(), PUBLIC.manager.encode())
    if not legacy:
        match = f"CLIENT={manage.ORIGINAL}\n".encode()
        if script.count(match) != 1:
            raise ValueError("四键客户端校验字段不唯一")
        script = script.replace(match, f"CLIENT={sha(key)}\n".encode())
    boot = base[:-7] + standby.HOOK.replace("@SCRIPT@", sha(script)).encode() + b"exit 0\n"
    if legacy and sha(boot) != manage.BOOT:
        raise ValueError("旧版启动入口不匹配")
    if not legacy:
        v.update(KEYS=sha(script), ORIGINAL=sha(key), BOOT=sha(boot))
    files, v = deploy.assemble(folder / "voice", boot, v)
    if layout is PUBLIC and (v["BOOT"], v["AFTER"]) != (PUBLIC_KEYS, PUBLIC_VOICE):
        raise ValueError("生成的语音入口与公开启动器清单不一致")
    return files, v, script


def remote(script, data=b"", *, stdin=False, timeout=150):
    subprocess.run(["/bin/sh", "-n"], input=script.encode(), check=True)
    if stdin and data:
        raise ValueError("命令与负载共用标准输入")
    cmd = "/bin/sh -s" if stdin else shlex.join(["/bin/sh", "-c", script])
    result = subprocess.run([str(CONNECT), cmd], input=script.encode() if stdin else data,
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
INSPECT = BASE + r"""
s=$(digest "$S")
if [ "$s" = @BASE@ ]; then b="$S"
else
    private "$D" && [ "$(digest "$D/boot.before-muse")" = @BASE@ ] || exit 12
    b=$D/boot.before-muse
fi
key=none
if ! absent "$D"; then
    private "$D" || exit 13
    if ! absent "$D/lx06-muse"; then key=$(digest "$D/lx06-muse"); fi
fi
if absent "$V"; then staged=no; elif private "$V"; then staged=yes; else exit 14; fi
printf '%s %s %s\n' "$s" "$key" "$staged"
cat "$b"
"""


def entry_script(script, layout):
    return (layout.render(script).replace("@LAUNCHER@", launcher_guard(layout))
            .replace("@OLD_INSTALL@", layout.route)
            .replace("@BASE@", layout.boot))


def inspect():
    layout = installed_kit(HERE)
    header, _, base = remote(entry_script(INSPECT, layout)).partition(b"\n")
    if not re.fullmatch(rb"[a-f0-9]{64} (none|[a-f0-9]{64}) (yes|no)", header):
        raise ValueError("音箱状态响应格式异常")
    boot, key, staged = header.decode().split()
    if key not in ("none", manage.ORIGINAL, KEY_PIN):
        raise ValueError("不支持这台音箱的四键客户端")
    files, v, script = assemble(HERE, base, key == manage.ORIGINAL)
    state = {layout.boot: "BASE", v["BOOT"]: "KEYS", v["AFTER"]: "VOICE"}.get(boot)
    if not state or (state != "BASE" and key == "none"):
        raise ValueError("未知启动入口，停止操作")
    return state, key, staged == "yes", files, v, base, script


def keys(action, base, script):
    payload, _ = standby.compose(action, base, script)
    return remote(payload.decode(), stdin=True)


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


def install_voice(state, key, staged, files, v, base, script):
    if state == "VOICE":
        expect(voice("status", files, v), b"VOICE_AUTO_ENABLED")
        return
    if staged and state == "BASE":
        raise ValueError("发现未清理的旧版文件。先执行 uninstall 核对。")
    if state == "BASE":
        if key == "none":
            program = read(HERE / KEY_NAME, KEY_PIN)
            expect(remote(install.CMD.replace("@SHA@", KEY_PIN), program), b"INSTALLED_NO_AUTOSTART")
        expect(keys("check", base, script), b"BASE_VERIFIED_SCRIPT_VERIFIED")
        expect(keys("install", base, script), b"HOOK_INSTALLED_DISABLED")
    status = keys("status", base, script)
    if b"STANDBY_RUNNING" not in status.splitlines():
        expect(keys("enable", base, script), b"BOOT_HOOK_INVOKED")
    for _ in range(12):
        if b"WAITING_FOR_KEYS" in keys("status", base, script).splitlines():
            break
        time.sleep(1)
    else:
        raise ValueError("四键待机未就绪，未切换服务")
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
    check = BASE + MAIL_GUARD + r"""
if absent "$D"; then echo NO_DIRECTORY
elif private "$D" && idle && safe_mail; then echo SAFE_TO_REMOVE
else echo CHECK_MAIL_OR_BUSY; fi
"""
    return entry_script(check, layout)


def uninstall_command(files, layout):
    cmd = BASE + MAIL_GUARD + r"""
private "$D" && idle && [ "$(digest "$S")" = @BASE@ ] &&
    absent "$D/enabled" && absent "$D/standby.sh" && absent "$D/boot.before-muse" &&
    absent /tmp/lx06-route-package && ! pidof lx06-muse >/dev/null &&
    sh "$O/manager.sh" status | grep -qx FULL_READY || exit 33
exec 8<"$M"
flock -n 8 && idle && [ "$(digest "$S")" = @BASE@ ] || exit 34
exec 9<"$D"
flock -n 9 || exit 35
if ! absent "$D/lx06-muse"; then
    [ "$(digest "$D/lx06-muse")" = @KEY@ ] || exit 36
fi
if ! absent "$V"; then
    private "$V" && [ "$(ls -A "$V" | wc -l)" = 4 ] || exit 37
"""
    for name, data in files.items():
        cmd += f'    [ "$(digest "$V/{name}")" = {sha(data)} ] || exit 38\n'
    cmd += "fi\n" + MAIL_CLEANUP + r"""
if ! absent "$V"; then
    rm "$V/voice.sh" "$V/voice.tar.xz" "$V/boot.before" "$V/boot.voice"
    rmdir "$V"
fi
if ! absent "$D/lx06-muse"; then rm "$D/lx06-muse"; fi
sync
absent "$mail" || exit 39
echo PROGRAM_REMOVED_PAIRING_RETAINED
"""
    return entry_script(cmd, layout).replace("@KEY@", KEY_PIN)


def uninstall(state, key, staged, files, v, base, script):
    layout = select(v["NEW_INSTALL"])
    marker = remote(uninstall_check(layout)).strip()
    if marker == b"NO_DIRECTORY" and key == "none" and not staged and state == "BASE":
        print("NO_PROGRAM")
        return
    if marker != b"SAFE_TO_REMOVE":
        raise SystemExit("音箱忙或邮件授权文件不安全。请先核对文件和权限，未开始卸载。")
    if state == "VOICE":
        change("rollback", files, v)
        state = "KEYS"
    if state == "KEYS":
        if staged:
            expect(voice("status", files, v), b"ORIGINAL_BOOT")
        expect(keys("remove", base, script), b"ORIGINAL_BOOT_RESTORED")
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
    state, key, staged, files, v, base, script = info = inspect()
    print("ENTRY", state, "STAGED" if staged else "NO_STAGE", flush=True)
    if action == "status":
        if state != "BASE" and staged:
            show(voice("status", files, v))
        elif state == "KEYS":
            show(keys("status", base, script))
        elif state == "VOICE":
            raise ValueError("开机入口缺少语音包")
        else:
            expect(remote(entry_script(BASE, select(v["NEW_INSTALL"])) + 'sh "$O/manager.sh" status | grep -x FULL_READY\n'), b"FULL_READY")
        return
    if key == manage.ORIGINAL:
        raise ValueError("早期安装仅支持查询，保留原有维护和回退方式")
    if action == "sdk" and state == "BASE" and not staged:
        provision_sdk.CONNECT = CONNECT
        provision_sdk.main([])
    elif action == "install":
        install_voice(*info)
    elif action == "rollback" and state == "VOICE":
        change(action, files, v)
    elif action == "recover" and state == "KEYS" and staged:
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
