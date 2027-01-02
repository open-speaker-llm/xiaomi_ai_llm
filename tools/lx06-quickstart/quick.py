"""小爱音箱 Pro LX06 快装。使用已授权的 OpenSSH 连接，电脑只需 Python 标准库。"""

import argparse
import base64
import getpass
import hashlib
import http.client
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "lx06-ssh-setup"))
from baseline import VOICE_FILES

SERVICES = {"1": "DeepSeek", "5": "豆包实时语音", "6": "Muse"}
RC_SHA = "515018aa94eb4937dade12dc0d69890b352af35a5ab5fb8203f9ed10990ac06f"
MESSAGES = {
    60: "型号、固件、板号、启动槽、挂载方式或原厂语音文件不匹配。请保留原状。",
    61: "内存或空间不足，或无法确认余量。请停止试用程序并重启音箱，再查余量。不要删除系统文件。",
    62: "无法确认已有开机维护入口。请核对原脚本及备份，暂勿继续安装。",
    63: "检测到其他版本、文件异常或设备忙。不会覆盖未知内容。请用原安装工具检查。",
    64: "切换尚未确认。请保持供电，待音箱空闲后查看状态，必要时选「恢复」。",
    65: "安装器正在运行或临时目录不可用。请关闭其他安装窗口，等音箱空闲后重试。",
    66: "传输校验未通过。请核对下载文件后重新运行。",
    255: "SSH 未连接或已中断。请核对网络、端口、登录公钥和主机指纹。保持供电，恢复后先查状态。",
}


TAGS = {
    "MODEL": MESSAGES[60],
    "SPACE": "内存或空间不足，或读不到余量。查看上面的三项余量，停止试用程序，重启后再查。不要删除系统文件。",
    "BUSY": "音箱正在通话或切换服务。请结束对话，等音箱空闲后再试。",
    "MUTED": "音箱已静音。请解除静音再继续。",
    "CONFLICT": "发现其他版本或文件冲突。已保留现场。先用 quick.py status 核对，联系维护者，勿手动删除。",
    "HOOK": "无法确认开机维护入口或原脚本备份。请检查原安装，切勿覆盖启动文件。",
    "RC": "启动文件既非原厂版本，也不是已核对的维护入口。请保留现有备份并联系维护者。",
    "CHANGE": "切换尚未完成。保持供电，等音箱空闲后运行 quick.py status，按提示使用 quick.py recover。",
    "LOCK": "安装窗口被占用。请关闭其他安装器，等它退出后再试。",
    "STALE": "音箱临时目录有上次运行的文件。请先确认没有安装或通话，再正常重启音箱，重新运行快装。",
    "KEY": "Key 或令牌未通过检查。请从所选服务控制台重新复制，检查权限后重试。",
    "NETWORK": "连接服务失败。请检查电脑网络、系统时间与服务可用性，稍后重试。",
    "GATEWAY": "米家网关正在使用蓝牙，或网关状态无法确认。请先检查米家网关和自动化，再断开蓝牙音频后重试。",
    "BLUETOOTH": "蓝牙被占用或广播失败。请断开蓝牙音频，核对米家网关后再试。",
    "PHONE": "Muse 已保存绑定，但未确认手机授权。请在手机检查授权。若仍未确认，请在手机移除该设备，用 quick.py remove 清除本机安装后重新配对。未完成的组合安装需选「全部」。",
    "PAIR": "未收到完整配对结果。请检查手机蓝牙、账号和令牌，先运行 quick.py status，再决定是否重配。",
    "TRANSFER": MESSAGES[66],
    "SERVICE": "语音服务未就绪。请保持供电，确认音箱空闲并解除静音，再运行 quick.py status 查看启动记录。",
    "NOTHING": "没有可自动撤销的操作。请运行 quick.py status，按提示继续安装或检查原厂报时。",
    "ROLLBACK": "卸载中断。请保持供电，在音箱空闲时运行 quick.py recover 恢复卸载前的选择。",
    "RETIRED": "卸载已经提交，仍有待清理文件。请运行 quick.py recover 完成清理。",
    "CLEANUP": "基础安装中断。再次运行快装可核对并清理本次残留，也可先用 quick.py recover 清理。",
    "REBOOT": "检测到临时目录残留。请在音箱空闲时先正常重启，再运行快装。",
}


def device_error(code, output=b""):
    # 只识别完整标签。不要展示原始 SSH 输出、未识别参数或凭据。
    for raw in (output or b"").splitlines():
        if re.fullmatch(rb"LX06_ERROR [A-Z_]+", raw):
            tag = raw.split()[1].decode("ascii")
            if tag in TAGS:
                return TAGS[tag]
    return MESSAGES.get(code, TAGS["SERVICE"])


BOOT_MESSAGES = {
    "BOOT_MISSING": "语音启动脚本缺失或路径异常。",
    "BOOT_MISMATCH": "语音启动脚本校验不符，已跳过。",
    "INVALID_SELECTION": "服务选择记录异常，请核对安装。",
    "VOICE_EXIT": "语音脚本启动失败。",
    "NOT_READY": "启动后约 3 分钟仍未观察到语音就绪。",
    "MUTED": "观察结束时仍处于静音，解除静音后再查状态。",
    "MAINTENANCE_EXIT": "维护脚本异常退出。",
}


class Error(Exception):
    pass


def require(test, message):
    if not test:
        raise Error(message)


def show_boot_log(value):
    if not value:
        print("没有保存的启动错误。请另行确认语音。")
        return
    for line in value.splitlines():
        if line == "LEGACY":
            print("原快装入口未启用日志。可执行 quick.py enable-log。")
            continue
        match = re.fullmatch(r"([0-9]{1,11}) ([A-Z_]+)", line)
        require(
            match and match[2] in BOOT_MESSAGES,
            "启动记录异常。请保留原文件，联系维护者。",
        )
        print(f"历史启动记录（设备时间戳 {match[1]}）", BOOT_MESSAGES[match[2]])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def select(value):
    require(
        value and all(c in SERVICES for c in value) and len(value) == len(set(value)),
        "请输入不重复的编号 1、5、6。",
    )
    return "".join(c for c in SERVICES if c in value)


def titles(value):
    return "、".join(SERVICES[c] for c in select(value))


@dataclass(frozen=True)
class Space:
    ram: int
    tmp: int
    data: int

    def route(self, models, size):
        # V8 分步安装。内存紧时直接让 stage.sh 接收 /data 下的临时归档，不再存第二份。
        kib = (size + 4095) // 4096 * 4
        # Muse 但无豆包时，V8 在基础阶段删除约 1.2 MiB 的豆包程序。
        minimum = 4900
        if "6" in models:
            minimum = 7000 if "5" in models else 5750
        tmp = 24025 if "6" in models else 12001
        ram = 35525 if "6" in models else 35000
        require(
            self.ram >= ram and self.tmp >= tmp and self.data >= minimum, MESSAGES[61]
        )
        return "/tmp" if self.ram >= ram + kib and self.tmp >= tmp + kib else "/data"


@dataclass(frozen=True)
class Status:
    hook: str
    kind: str
    stage: str
    account: str
    need: str
    models: str

    @classmethod
    def parse(cls, value):
        items = value.split()
        require(len(items) == 6, MESSAGES[63])
        s = cls(*items)
        require(
            s.hook in ("clean", "pending", "active")
            and s.kind in ("NEW", "BASE", "VOICE")
            and s.stage in ("NONE", "STAGED")
            and s.account in ("EMPTY", "TOKEN", "BOUND", "UNCONFIRMED")
            and s.need
            in (
                "NONE",
                "DEEPSEEK",
                "DOUBAO",
                "START",
                "READY",
                "RESTART",
                "CLEANUP",
                "REBOOT",
                "RETIRED",
                "ROLLBACK",
            ),
            MESSAGES[63],
        )
        if s.kind == "NEW":
            require(
                (s.hook == "clean" and s.models == "-")
                or (s.hook == "pending" and s.models == select(s.models)),
                MESSAGES[63],
            )
        else:
            require(s.models == select(s.models) and s.hook != "clean", MESSAGES[63])
        return s

    def complete(self):
        return (
            self.hook == "active"
            and self.need == "READY"
            and (
                self.kind == "VOICE" and self.account == "BOUND"
                if "6" in self.models
                else self.kind == "BASE"
            )
        )

    def show(self):
        if self.need in ("CLEANUP", "REBOOT", "RETIRED", "ROLLBACK"):
            print(TAGS[self.need])
            return
        if self.account == "UNCONFIRMED":
            print(TAGS["PHONE"])
        if self.kind == "NEW":
            print(
                "尚未安装。"
                if self.models == "-"
                else "等待续装 " + titles(self.models)
            )
            return
        print("已选", titles(self.models))
        print(
            "开机入口已启用，程序就绪。请用语音核对。"
            if self.complete()
            else "安装或启动尚未完成。请保持供电。"
        )


def authorize(number, key):
    """只联系固定的服务端。不跟随跳转。不发起语音通话。"""
    if number == "6":
        return  # SDK 令牌由手机和配对程序验证，不能冒充设备访问令牌。
    deep = number == "1"
    conn = http.client.HTTPSConnection(
        "api.deepseek.com" if deep else "openspeech.bytedance.com", timeout=12
    )
    msg = SERVICES[number] + " " + TAGS["KEY"]

    def check_reply(reply):
        if reply.status == 429 or reply.status >= 500:
            raise Error(
                SERVICES[number] + " 暂时繁忙或请求过多。请检查额度，稍后重试。"
            )
        if reply.status in (401, 403):
            raise Error(msg)

    try:
        if deep:
            conn.request(
                "GET", "/user/balance", headers={"Authorization": "Bearer " + key}
            )
            reply = conn.getresponse()
            check_reply(reply)
            require(reply.status == 200, msg)
            body = json.loads(reply.read(65536))
            require(
                isinstance(body, dict) and body.get("is_available") is True,
                "DeepSeek 账户不可用。请检查余额和服务状态后重试。",
            )
        else:
            nonce = base64.b64encode(os.urandom(16)).decode()
            conn.request(
                "GET",
                "/api/v3/duplex/realtime/dialogue",
                headers={
                    "X-Api-Key": key,
                    "Upgrade": "websocket",
                    "Connection": "Upgrade",
                    "Sec-WebSocket-Key": nonce,
                    "Sec-WebSocket-Version": "13",
                },
            )
            reply = conn.getresponse()
            check_reply(reply)
            magic = (nonce + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
            accept = base64.b64encode(hashlib.sha1(magic).digest()).decode()
            require(
                reply.status == 101
                and reply.getheader("Sec-WebSocket-Accept") == accept,
                msg,
            )
    except (OSError, ValueError, http.client.HTTPException):
        raise Error(SERVICES[number] + " " + TAGS["NETWORK"]) from None
    finally:
        conn.close()


def credential(number):
    patterns = {
        "1": r"[A-Za-z0-9_.-]{16,256}",
        "5": r"[!-~]{8,511}",
        "6": r"mgst_[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]",
    }
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass(
                SERVICES[number]
                + (" SDK 令牌" if number == "6" else " API Key")
                + "（隐藏输入） "
            )
        except getpass.GetPassWarning:
            raise Error(
                "此窗口不能隐藏输入。请在系统终端或 PowerShell 中运行。"
            ) from None
    require(
        re.fullmatch(patterns[number], value),
        SERVICES[number] + " 凭据格式不正确，未写入。请从控制台完整复制后重试。",
    )
    authorize(number, value)
    return value.encode()


def package():
    files = {}
    names = {
        "guard.sh",
        "manage.sh",
        "tasks.tar",
        "base.tar",
        "pair.tar",
        "voice.tar",
        "baseline.py",
        "quick.py",
        "usb_stock.py",
        "windows_usb.py",
    }
    for line in (HERE / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name in names:
            p = HERE / name
            require(
                not p.is_symlink() and p.is_file() and name not in files, MESSAGES[66]
            )
            data = p.read_bytes()
            require(sha(data) == digest, MESSAGES[66])
            files[name] = data
    require(names == files.keys(), MESSAGES[66])
    with tarfile.open(fileobj=io.BytesIO(files["tasks.tar"])) as tar:
        files["list"] = sha(tar.extractfile("tasks.sha256").read())
    return files


def ssh_args(host, port=None, identity=None, hosts=None):
    require(
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}", host),
        "请输入音箱局域网 IP 或已有 SSH 别名。",
    )
    args = [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "PreferredAuthentications=publickey",
        "-o",
        "VerifyHostKeyDNS=no",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ControlPath=none",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        "HostKeyAlgorithms=+ssh-rsa",
        "-o",
        "PubkeyAcceptedKeyTypes=+ssh-rsa",
        "-l",
        "root",
    ]
    if port is not None:
        require(1 <= port <= 65535, "端口填写错误。请核对原有登录配置。")
        args.extend(["-p", str(port)])
    if identity:
        args.extend(
            [
                "-o",
                "IdentitiesOnly=yes",
                "-i",
                str(Path(identity).expanduser().resolve()),
            ]
        )
    if hosts:
        path = Path(hosts).expanduser().resolve().as_posix()
        require(
            not any(c in path for c in '"%\n\r'), "主机指纹文件路径含不支持的字符。"
        )
        args.extend(["-o", f'UserKnownHostsFile="{path}"'])
    return args + [host]


def checked(result):
    if result.returncode:
        raise Error(device_error(result.returncode, result.stderr))
    return result.stdout


class Speaker:
    def __init__(self, ssh, files):
        self.staging = False
        self.ssh = ssh
        self.files = files
        self.guard = files["guard.sh"].decode() + "\ntarget || fail MODEL 60\n"
        for name, digest in VOICE_FILES.items():
            self.guard += (
                f"awk '$2==\"/{name}\"{{bad=1}} END{{exit bad}}' /proc/mounts && "
                f'[ "$(digest /{name})" = {digest} ] || fail MODEL 60\n'
            )

    def command(self, script):
        return [*self.ssh, "sh -c " + shlex.quote(script)]

    def run(self, script, data=b"", timeout=180):
        return checked(
            subprocess.run(
                self.command(script),
                input=data,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        )

    def probe(self):
        result = self.run(self.guard + 'sample; echo "$ram $tmp $data"').split()
        require(
            len(result) == 3 and all(x.isdigit() and len(x) < 10 for x in result),
            MESSAGES[61],
        )
        self.space = Space(*map(int, result))
        print(
            f"当前余量（KiB） MemAvailable {self.space.ram}，/tmp {self.space.tmp}，/data {self.space.data}"
        )
        return self.space

    @contextmanager
    def session(self):
        space = self.probe()
        require(space.tmp >= 1024 and space.ram >= 4096, MESSAGES[61])
        # 安装器仅持有一把独立锁。连接断开后释放并清理本次临时目录。
        lease = (
            self.guard
            + """
exec 7</tmp
flock -n 7 || exit 65
w=$(mktemp -d /tmp/lx06-quick.XXXXXX) || exit 65
trap 'rm -rf "$w"' EXIT
trap 'exit 1' HUP INT TERM
echo "$w"
cat >/dev/null
"""
        )
        with subprocess.Popen(
            self.command(lease),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as lock:
            try:
                work = lock.stdout.readline().strip().decode("ascii")
                if not work:
                    raise Error(device_error(lock.wait(timeout=8)))
                require(
                    re.fullmatch(r"/tmp/lx06-quick\.[A-Za-z0-9]{6}", work), MESSAGES[65]
                )
                self.lock = lock
                self.cd = f"private {work} && cd {work} || exit 65\n"
                tasks = self.files["tasks.tar"]
                self.run(
                    self.guard
                    + self.cd
                    + f"""
cat >tasks.tar
[ "$(digest tasks.tar)" = {sha(tasks)} ] || fail TRANSFER 66
tar -xf tasks.tar && rm tasks.tar || fail TRANSFER 66
""",
                    tasks,
                )
                self.cd += f'[ "$(digest tasks.sha256)" = {self.files["list"]} ] && sha256sum -c tasks.sha256 >/dev/null || fail TRANSFER 66\n'
                yield self
            finally:
                lock.stdin.close()
                try:
                    lock.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    lock.kill()

    def task(self, action, data=b"", *, pair=False):
        require(self.lock.poll() is None, MESSAGES[255])
        script = (
            self.guard + self.cd + "exec sh ./manage.sh " + shlex.join(action.split())
        )
        if action.startswith(("key ", "replace ")) or action == "sdk":
            data += b"\n"
        if not pair:
            return self.run(script, data).decode("utf-8").strip()
        # 配对期间同时读取标签和广播，其他原始输出不落盘、不回显。
        script += " 2>&1"
        with subprocess.Popen(
            self.command(script),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                proc.stdin.write(data)
                proc.stdin.close()
                saved = confirmed = False
                label = b""
                for line in proc.stdout:
                    if re.fullmatch(
                        rb"PAIR_(WINDOW|REFRESH) MuseGadget-?[A-F0-9]{6}", line.strip()
                    ):
                        print(
                            "手机选择",
                            line.split()[1].decode(),
                            "，网络选 Use current connection。",
                            flush=True,
                        )
                    elif line.strip() == b"PAIR_SAVED":
                        saved = True
                    elif line.strip() == b"PHONE_AUTHORIZED":
                        confirmed = True
                    elif not label and re.fullmatch(
                        rb"LX06_ERROR [A-Z_]+", line.strip()
                    ):
                        label = line.strip()
                rc = proc.wait()
                if rc or not (saved and confirmed):
                    if label or rc == 255:
                        raise Error(device_error(rc, label))
                    raise Error(TAGS["PHONE" if saved else "PAIR"])
            except BaseException:
                if proc.poll() is None:
                    proc.terminate()
                raise

    def status(self):
        return Status.parse(self.task("inspect"))

    def stage(self, models):
        content = self.files["base.tar"]
        route = self.probe().route(models, len(content))
        self.staging = True
        print("基础安装包暂存位置", route)
        if route == "/data":
            result = self.task("stage " + models, content)
        else:
            script = (
                self.guard
                + self.cd
                + f"""
cat >base.tar
[ "$(digest base.tar)" = {sha(content)} ] || fail TRANSFER 66
trap 'rm -f base.tar' EXIT
sh ./manage.sh stage {select(models)} <base.tar
"""
            )
            result = self.run(script, content).decode().strip()
        require(result == "PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART", MESSAGES[63])

    def backup(self):
        backup = self.run(
            self.guard
            + f"""
[ -f /etc/rc.local ] && [ ! -L /etc/rc.local ] &&
    {{ [ "$(digest /etc/rc.local)" = {RC_SHA} ] || active_rc; }} || fail RC 62
cat /etc/rc.local
"""
        )
        require(0 < len(backup) <= 16384, TAGS["RC"])
        expected = sha(backup)
        factory = expected == RC_SHA
        filename = "rc.local" if factory else "rc.local.maintenance"
        local = Path.home() / "LX06-private"
        local.mkdir(mode=0o700, exist_ok=True)
        require(
            not local.is_symlink() and local.is_dir(),
            "备份路径异常。请检查个人目录下的 LX06-private 文件夹。",
        )
        if os.name == "posix":
            require(
                local.stat().st_uid == os.getuid() and not local.stat().st_mode & 0o077,
                "请将个人备份目录权限设为 700。",
            )
        path = local / ("rc.local.original" if factory else filename)
        if not path.exists() and not path.is_symlink():
            with tempfile.TemporaryDirectory(dir=local) as temp:
                staged = Path(temp) / "original"
                with staged.open("xb") as f:
                    f.write(backup)
                    f.flush()
                    os.fsync(f.fileno())
                require(staged.read_bytes() == backup, MESSAGES[66])
                os.link(staged, path)
        require(
            not path.is_symlink()
            and path.is_file()
            and path.stat().st_nlink == 1
            and path.stat().st_size == len(backup)
            and path.read_bytes() == backup,
            "请核对电脑上已有的 rc.local 备份。",
        )
        self.run(
            self.guard
            + f"""
d=/data/lx06-stock
absent "$d" && mkdir -m 700 "$d"
private "$d" && [ "$(digest /etc/rc.local)" = {expected} ] || exit 63
if absent "$d/{filename}"; then
    copy=$(mktemp "$d/.original.XXXXXX") || exit 63
    trap 'rm -f "$copy"' EXIT
    cat /etc/rc.local >"$copy" && chmod 600 "$copy" &&
        [ "$(digest "$copy")" = {expected} ] && cmp -s "$copy" /etc/rc.local &&
        ln "$copy" "$d/{filename}" && rm "$copy" || exit 63
    trap - EXIT
    sync
fi
regular "$d/{filename}" -rw------- && [ "$(digest "$d/{filename}")" = {expected} ] &&
    cmp -s "$d/{filename}" /etc/rc.local || exit 63
"""
        )
        require(not path.is_symlink() and path.read_bytes() == backup, MESSAGES[66])
        print(
            "已核对原厂启动文件的两份备份。"
            if factory
            else "已核对含维护入口的两份备份。它不是原厂文件。原厂备份保持不变。"
        )
        print(
            "电脑", path.name, "音箱 /data/lx06-stock/" + filename, "SHA-256", expected
        )


def bind(speaker):
    print("请打开手机 Muse → 设置 → 设备 → 开发者模式 → 允许社区设备，断开蓝牙音频。")
    gateway = speaker.task("gateway")
    require(gateway in ("active", "disabled"), TAGS["GATEWAY"])
    if gateway == "active":
        print("配对会暂停米家网关。门锁远控和自动化可能中断十多分钟。")
        require(
            input("允许本次暂停并恢复网关，请输入「暂停」 ") == "暂停", "已取消配对。"
        )
    else:
        input("手机准备好后按回车开始配对。")
    try:
        speaker.task(
            "pair " + ("pause" if gateway == "active" else "off"),
            speaker.files["pair.tar"],
            pair=True,
        )
    finally:
        print("请关闭「允许社区设备」，检查米家网关和相关设备。")
    require(
        speaker.task("gateway") == gateway and speaker.status().account == "BOUND",
        "网关或绑定状态不符。请先检查米家网关，再运行 quick.py status 核对手机授权。",
    )


def install(speaker, status, models):
    if status.need in ("RETIRED", "ROLLBACK", "REBOOT"):
        raise Error(TAGS[status.need])
    require(status.account != "UNCONFIRMED", TAGS["PHONE"])
    if status.need == "CLEANUP":
        require(status.models == models, MESSAGES[63])
        require(speaker.task("recover") == "RECOVERED", MESSAGES[64])
        speaker.probe()
        status = speaker.status()
        require(status.need != "REBOOT", TAGS["REBOOT"])
        require(
            status.kind == "NEW" and status.need == "NONE" and status.models == models,
            MESSAGES[63],
        )
    if status.models != "-":
        require(
            models == status.models,
            "已有其他选择。请先卸载不再使用的服务。要新增服务，请备份后全量卸载再重装。",
        )
    if status.complete():
        print("相同服务已经就绪。保留原有配置和绑定。")
        return
    if status.kind == "NEW":
        speaker.space.route(models, len(speaker.files["base.tar"]))
    # 先核验所有缺失凭据，再改变基础安装。重试时跳过已保存的凭据。
    required = []
    if (status.kind == "NEW" or status.need == "DEEPSEEK") and "1" in models:
        required.append("1")
    if (
        status.kind == "NEW" or status.need in ("DEEPSEEK", "DOUBAO")
    ) and "5" in models:
        required.append("5")
    if "6" in models and status.account == "EMPTY":
        required.append("6")
    secrets = {n: credential(n) for n in required}
    if status.kind == "NEW":
        speaker.stage(models)
        status = speaker.status()
    for n, name in (("1", "DEEPSEEK"), ("5", "DOUBAO")):
        if status.need == name:
            require(
                speaker.task("key " + name, secrets.pop(n)) == "KEY_STORED",
                MESSAGES[63],
            )
            status = speaker.status()
    if status.need == "RESTART":
        require(
            status.hook == "pending",
            "原有 Muse 服务未就绪。请检查手机授权、静音和网关状态。原有安装保持不变。",
        )
        require(speaker.task("restart") == "FULL_READY", MESSAGES[64])
        status = speaker.status()
    if status.need == "START":
        require(speaker.task("start") == "FULL_READY", MESSAGES[64])
        status = speaker.status()
    require(status.need == "READY", MESSAGES[64])
    if "6" in models and status.kind == "BASE":
        if status.account == "EMPTY":
            require(
                speaker.task("sdk", secrets.pop("6")) == "SDK_READY",
                "未确认令牌是否保存。请先运行 quick.py status 再续装。",
            )
            status = speaker.status()
        if status.account == "TOKEN":
            bind(speaker)
            status = speaker.status()
        require(status.account == "BOUND", TAGS["PHONE"])
        body = speaker.files["voice.tar"] if status.stage == "NONE" else b""
        require(speaker.task("voice", body) == "VOICE_READY", MESSAGES[64])
    require(
        speaker.task("enable") == "ACTIVE" and speaker.status().complete(), MESSAGES[64]
    )
    print("安装完成。开机入口已核对。请清空剪贴板，先请小爱报时，再试", titles(models))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="install",
        choices=[
            "install",
            "status",
            "remove",
            "recover",
            "backup",
            "key",
            "enable-log",
        ],
    )
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--identity")
    parser.add_argument("--known-hosts")
    args = parser.parse_args()
    files = package()
    host = args.host or input("输入音箱 IP 或已有 SSH 别名 ").strip()
    speaker = Speaker(ssh_args(host, args.port, args.identity, args.known_hosts), files)
    if args.action == "backup":
        speaker.backup()
        return
    with speaker.session():
        if args.action == "recover":
            require(
                input(
                    "核对并清理中断的暂存或已提交的卸载，或撤销未完成的切换。输入「恢复」继续 "
                )
                == "恢复",
                "已取消。",
            )
            require(
                speaker.task("recover") in ("RECOVERED", "ROLLED_BACK"), MESSAGES[64]
            )
        if args.action == "status":
            show_boot_log(speaker.task("logs"))
        status = speaker.status()
        if args.action in ("status", "recover"):
            status.show()
            return
        if status.need in ("RETIRED", "ROLLBACK", "REBOOT"):
            raise Error(TAGS[status.need])
        if args.action == "install" and status.account == "UNCONFIRMED":
            raise Error(TAGS["PHONE"])
        status.show()
        if args.action == "enable-log":
            require(status.complete(), "请先确认快装服务已就绪。")
            require(
                input("仅更新已核对的旧快装语音入口。输入「启用日志」继续 ")
                == "启用日志",
                "已取消。",
            )
            require(speaker.task("enable-log") == "LOG_ENABLED", MESSAGES[62])
            print("已启用开机故障日志。下次开机生效。")
        elif args.action == "install":
            models = status.models
            if models == "-":
                models = select(
                    input(
                        "1 DeepSeek，5 豆包实时语音，6 Muse。连写可多选，例如 156。请输入编号 "
                    )
                )
            if not status.complete():
                print(
                    "即将安装",
                    titles(models),
                    "。小爱会短暂停止。管理员可读取凭据。语音和文字可能上传并计费。",
                )
                require(
                    input(
                        "请确认已备份、音箱空闲、已解除静音，在场人员知情。输入「安装」继续 "
                    )
                    == "安装",
                    "已取消。",
                )
            try:
                install(speaker, status, models)
            except (
                Error,
                OSError,
                EOFError,
                KeyboardInterrupt,
                subprocess.SubprocessError,
            ):
                if speaker.staging or status.hook == "pending":
                    try:
                        if speaker.task("suspend") == "RESTORED":
                            print(
                                "已停止未完成的基础服务。保留续装进度，请检查小爱报时。"
                            )
                    except (Error, OSError, subprocess.SubprocessError):
                        print("未确认恢复结果。保持供电，先查询状态并检查小爱报时。")
                raise
        elif args.action == "key":
            number = select(
                input("输入要更换凭据的一项编号。已创建身份的 Muse 不能换令牌。 ")
            )
            require(
                len(number) == 1
                and number in status.models
                and (number != "6" or status.account == "TOKEN"),
                "请只选一项已安装的服务。创建 Muse 身份后不能直接换令牌。",
            )
            require(
                speaker.task("replace " + number, credential(number)) == "KEY_STORED",
                MESSAGES[63],
            )
            print("凭据已更新，请清空剪贴板。")
        elif args.action == "remove" and status.kind != "NEW":
            print(
                "1 DeepSeek，5 豆包，6 Muse。移除 Muse 会删除本机绑定。移除全部将恢复原厂语音。"
            )
            if status.hook == "pending":
                print("安装尚未完成。要清除本机配对并重新安装，请选「全部」。")
            choice = input("输入要卸载的编号，或输入「全部」 ")
            remove = status.models if choice == "全部" else select(choice)
            require(
                set(remove) <= set(status.models),
                "包含未安装的服务。请核对上面的编号后重试。",
            )
            require(
                status.hook == "active" or remove == status.models,
                "安装未完成。要清除本次安装，请选择「全部」。",
            )
            require(
                input("确认卸载 " + titles(remove) + "，请输入「卸载」 ") == "卸载",
                "已取消。",
            )
            rest = "".join(c for c in status.models if c not in remove)
            require(
                speaker.task("remove " + remove)
                == ("KEPT " + rest if rest else "STOCK"),
                MESSAGES[64],
            )
            after = speaker.status()
            require(
                (after.complete() and after.models == rest)
                if rest
                else after.kind == "NEW",
                MESSAGES[64],
            )
            print(
                "已保留 " + titles(rest)
                if rest
                else "已撤销语音入口。请测试小爱报时。system0 未改变。"
            )
        speaker.probe()


if __name__ == "__main__":
    try:
        main()
    except Error as exc:
        raise SystemExit(str(exc)) from None
    except subprocess.TimeoutExpired:
        raise SystemExit(
            "连接超时。请保持供电，检查网络，重连后运行 quick.py status 核对进度。"
        ) from None
    except (
        KeyboardInterrupt,
        EOFError,
        OSError,
        ValueError,
        KeyError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ):
        raise SystemExit(
            "操作中断或文件异常。保持供电，检查网络、安装包、Python 和 OpenSSH。重新运行 status 核对。"
        ) from None
