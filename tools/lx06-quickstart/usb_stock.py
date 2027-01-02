"""LX06 原厂备份与还原。只读核对型号基线。只允许写回原厂完整逻辑分区。"""

import argparse
import ctypes as C
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if (Path(__file__).resolve().parent.parent / "lx06-ssh-setup").is_dir():
    sys.path.append(str(Path(__file__).resolve().parent.parent / "lx06-ssh-setup"))

from baseline import PARTITIONS

BLOCK = 65536
BACKEND = {
    "update": "19f37cc129d061512c24bffbbad3a51355d976c12d6091366fe7dfce3c949b30",
    "libusb.dylib": "434156f0dde32368aaf35cb01b710ccee5db4c26b75bf77acefa8450dbe4f4b4",
    "libusb-0.1.4.dylib": "8aa3db0502b8fd0e5691f384157b80a55184f2ddf362776da72ac36d212672f1",
}
CHECKS = {
    "test boot0 = boot0": b"success",
    "test boot0 = boot1": b"failed:",
    "test ${boot_part} = boot0": b"success",
    "test ${board_id} = 3": b"success",
    "upload store boot0 normal 0x600000": b"success",
}


class Stop(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_file(path, size, exact=None):
    require(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_nlink == 1
        and 0 < path.stat().st_size <= size,
        f"{path.name} 路径或大小不符。",
    )
    data = path.read_bytes()
    require(exact is None or sha(data) == exact, f"{path.name} SHA-256 不符。")
    return data


def save(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    require(read_file(path, len(data)) == data, "电脑备份读回不一致。")


def check_boot(usb, wait):
    deadline = time.monotonic() + wait
    if wait:
        print("监听已就绪。请按清单连接数据线，最后接通电源。", flush=True)
    while True:
        count, matched = usb.enumerate(open_target=True)
        require(count > 0, "电脑未报告 USB 设备，请检查访问权限。")
        if matched == 1:
            break
        require(wait and time.monotonic() < deadline, "未识别到唯一目标，已停止。")
        time.sleep(0.015)
    require(
        usb.control(0xC0, 0x20, 0, 0, 4, 200) == bytes.fromhex("00070010")
        and usb.claim(usb.handle, 0) == 0,
        "启动阶段或 USB 接口不符。",
    )
    for check, expected in CHECKS.items():
        packet = check.encode().ljust(64, b"\0")
        require(
            usb.control(0x40, 0x34, 0, 2, packet, 2000) == 64, "USB 检查请求不完整。"
        )
        end = time.monotonic() + 5
        while True:
            reply = usb.read(512, 1500)
            require(
                len(reply) == 512 and time.monotonic() < end, "USB 响应超时或长度不符。"
            )
            if not reply.startswith(b"Continue:34"):
                require(
                    reply.split(b"\0", 1)[0].strip() == expected,
                    "板号、启动槽或设备状态不符。",
                )
                break
            time.sleep(0.015)
    size, digest = PARTITIONS["boot0"]
    boot = bytearray()
    for _ in range(size // BLOCK):
        header = usb.control(0xC0, 0x33, 4096, 16, 16, 5000)
        require(
            len(header) == 16 and int.from_bytes(header[4:8], "little") == BLOCK,
            "boot0 帧头不符。",
        )
        for _ in range(BLOCK // 512):
            packet = usb.read(512, 1500)
            require(len(packet) == 512, "boot0 读取不完整。")
            boot.extend(packet)
    require(len(boot) == size and sha(boot) == digest, "boot0 与支持的原厂固件不符。")
    return boot


# 固件基线只覆盖只读文件系统本体。分区尾部也要完整保存和逐字节核对，
# 但不同设备的尾部空闲区不必与样机一致。
FS_BYTES = 37_501_023
FS_SHA = "bdcac4449491bfaa9b3960ee006fd6e4932a9dae4473736fc808564d5eab7439"
RECORD = "stock-record.json"


def stock_image(data):
    return len(data) == PARTITIONS["system0"][0] and sha(data[:FS_BYTES]) == FS_SHA


def owner_tag(raw):
    # 只使用启动阶段提供的非通用设备标识。不记录序列号原文或 USB 地址。
    value = raw.strip().lower()
    require(
        re.fullmatch(rb"[a-z0-9_.-]{12,126}", value)
        and len(set(value)) >= 6
        and not any(
            x in value
            for x in (
                b"123456",
                b"abcdef",
                b"012345",
                b"amlogic",
                b"default",
                b"unknown",
            )
        ),
        "未取得可区分音箱的 USB 身份。请保留原备份，停止还原并联系维护者。",
    )
    return sha(b"LX06-STOCK-DEVICE-V2\0" + raw)


def make_record(original, owner):
    require(stock_image(original), "原厂文件系统或完整分区长度不匹配。请保留旧备份。")
    require(
        isinstance(owner, str) and re.fullmatch("[0-9a-f]{64}", owner),
        "无法核实这台音箱的身份。请停止还原。",
    )
    return (
        json.dumps(
            {
                "version": 2,
                "model": "LX06",
                "rom": "1.94.14",
                "board": 3,
                "device": owner,
                "boot0": PARTITIONS["boot0"][1],
                "bytes": len(original),
                "system0": sha(original),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("ascii")


def read_record(path, original, registry=None):
    require(
        path.with_name(RECORD).is_file(),
        "缺少 stock-record.json。请找回同一批原厂备份。",
    )
    record = read_file(path.with_name(RECORD), 1024)
    try:
        owner = json.loads(record.decode("ascii"))["device"]
    except (KeyError, TypeError, ValueError):
        raise Stop("备份记录损坏。请找回完整的原厂备份目录。") from None
    require(
        record == make_record(original, owner),
        "文件和备份记录不一致。请找回同一批备份，不要拼接不同目录。",
    )
    if registry is not None:
        check_registry(registry)
        saved = registry / (sha(record) + ".json")
        require(
            saved.is_file() and read_file(saved, 1024) == record,
            "本机没有相符的原厂备份登记。请找回原电脑上的 records 目录。",
        )
    return owner


def check_registry(path):
    require(
        not path.is_symlink()
        and path.is_dir()
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o077,
        "无法核对本机备份登记目录。请检查 records 的归属和权限 700。",
    )


def verified_backup(path, *, allow_readback=False, registry=None):
    allowed = {"system0.bin", "after.bin"} if allow_readback else {"system0.bin"}
    require(
        path.name in allowed and not path.parent.is_symlink(),
        "请使用原始备份目录中的文件。",
    )
    boot_size, boot_hash = PARTITIONS["boot0"]
    boot = read_file(path.with_name("boot0.bin"), boot_size, boot_hash)
    size, legacy_hash = PARTITIONS["system0"]
    original = read_file(path, size)
    require(len(boot) == boot_size and len(original) == size, "逻辑分区长度不符。")
    record = path.with_name(RECORD)
    if registry is not None or record.exists() or record.is_symlink():
        read_record(path, original, registry)
    else:
        # 仅供旧副本离线比对。真实 USB 还原强制要求电脑上的独立登记。
        require(
            sha(original) == legacy_hash,
            "缺少备份记录，且旧版摘要不符。请找回原始备份。",
        )
    return original


def checked_result(folder, before, actual, *, written):
    # 记录核对结果，不输出实例路径、序列号、密钥或分区内容。
    text = (
        f"LX06_STOCK_V1\nwrites={int(written)}\nbytes={len(actual)}\n"
        f"before={sha(before)}\nafter={sha(actual)}\nboot0={PARTITIONS['boot0'][1]}\n"
    )
    try:
        save(folder / "stock-check.txt", text.encode("ascii"))
    except (OSError, Stop):
        print("设备核对已完成，电脑未能保存核对记录。请勿再次写入。")
    print(f"核对通过。system0 共 {len(actual)} 字节，写入 {int(written)} 次。")


def transaction(device, folder, restore=None, confirm=None, *, registry=None):
    """Mac 后端始终绑定电脑登记。保留旧只读副本与离线存储替身的基线核对。"""
    size, legacy_hash = PARTITIONS["system0"]
    if registry is None and hasattr(device, "identity"):
        registry = folder.parent / "records"
    if isinstance(device, MacDevice):
        require(registry == device.registry, "请使用原备份电脑上的登记。")
    owner = None
    if restore is not None:
        require(confirm == "还原原厂", "未确认还原。没有写入，请先核对备份。")
        original = verified_backup(restore, registry=registry)
        if registry is not None or restore.with_name(RECORD).exists():
            owner = read_record(restore, original, registry)
    boot = device.check(300)
    require(sha(boot) == PARTITIONS["boot0"][1], "boot0 摘要不符。请检查固件。")
    if registry is not None or owner is not None:
        if owner is None:
            owner = device.identity
        require(
            owner and owner == device.identity,
            "备份来源与这台音箱不符。请停止并核对原设备。",
        )

    def recheck():
        require(device.check(0) == boot, "boot0 已改变，已停止。请核对设备。")
        require(
            owner is None or device.identity == owner,
            "音箱身份已变化。请停止并检查 USB 连接。",
        )

    save(folder / "boot0.bin", boot)
    before = device.read("before")
    require(len(before) == size, "system0 预读不完整。请停止并核对 USB 连接。")
    recheck()
    print("写入前 system0 SHA-256", sha(before))
    if restore is None:
        if registry is None:
            require(sha(before) == legacy_hash, "旧版原厂基线不符。请停止。")
        else:
            record = make_record(before, owner)
            registry.mkdir(mode=0o700, exist_ok=True)
            check_registry(registry)
            saved = registry / (sha(record) + ".json")
            if saved.exists():
                require(
                    read_file(saved, 1024) == record, "本机登记冲突。请保留原文件。"
                )
            else:
                save(saved, record)
        original = before
    if owner is not None:
        save(folder / RECORD, make_record(original, owner))
    if before == original:
        save(folder / "system0.bin", before)
        checked_result(folder, before, before, written=False)
        print("已核对原厂分区，未执行写入。")
        return
    if registry is not None:
        require(
            verified_backup(restore, registry=registry) == original
            and read_record(restore, original, registry) == owner,
            "预读期间备份发生变化。请停止并核对本机登记。",
        )
    print("即将还原 system0。保持供电和 USB 连接。", flush=True)
    try:
        device.write_original(original)
        after = device.read("after")
        require(len(after) == size and after == original, "还原后完整读回不一致。")
        recheck()
    except (Exception, KeyboardInterrupt) as exc:
        raise Stop("写入结果不确定。保持供电，不要重试或重启。请联系维护者。") from exc
    checked_result(folder, before, after, written=True)
    print("写入后 system0 SHA-256", sha(after))
    print("原厂分区逐字节一致，boot0 复核通过。冷启动与报时待实机验证。")


class MacDevice:
    def __init__(self, source, temp, folder):
        self.temp = temp
        self.folder = folder
        self.registry = source.parent / "records"
        self.identity = None
        for name, digest in BACKEND.items():
            save(temp / name, read_file(source / name, 8 << 20, digest))
        (temp / "update").chmod(0o700)

    def verify(self):
        for name, digest in BACKEND.items():
            read_file(self.temp / name, 8 << 20, digest)

    def check(self, wait):
        self.verify()
        usb = LibUSB(self.temp / "libusb.dylib")
        try:
            boot = check_boot(usb, wait)
            tag = usb.owner()
            require(self.identity in (None, tag), "USB 设备改变。请停止并核对音箱。")
            self.identity = tag
            return boot
        finally:
            usb.close_all()

    def _run(self, args):
        self.verify()
        subprocess.run(
            [str(self.temp / "update"), *args],
            check=True,
            cwd=self.temp,
            env={
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "LC_ALL": "C",
                "DYLD_LIBRARY_PATH": str(self.temp),
            },
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )

    def read(self, phase):
        require(phase in ("before", "after"), "无效阶段。")
        target = self.folder / (phase + ".bin")
        require(not target.exists() and not target.is_symlink(), "读回目标已存在。")
        self._run(["mread", "store", "system0", "normal", "0x2800000", str(target)])
        return read_file(target, PARTITIONS["system0"][0])

    def write_original(self, data):
        require(
            read_record(self.folder / "system0.bin", data, self.registry)
            == self.identity,
            "来源不符，已停止。请检查备份。",
        )
        target = self.temp / "original.bin"
        save(target, data)
        self._run(["partition", "system0", str(target), "normal"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["detect", "verify", "backup", "restore"])
    args = parser.parse_args()
    if args.action == "detect":
        require(
            platform.system() == "Windows", "detect 仅用于 Windows 设备管理器检查。"
        )
        import windows_usb

        try:
            status = windows_usb.watch(windows_usb.WindowsPnP().snapshot)
        except (windows_usb.USBCheckError, OSError, AttributeError):
            raise Stop("Windows 未能读取设备状态。请检查设备管理器。") from None
        if status != "winusb":
            raise SystemExit(2)
        return
    if args.action == "verify":
        source = Path(
            input("输入本机备份 system0.bin 或读回 after.bin 的完整路径 ")
            .strip()
            .strip('"')
        )
        checked = verified_backup(source, allow_readback=True)
        if source.with_name(RECORD).exists():
            print("已核对原厂文件系统、启动分区和本目录备份记录。")
        else:
            print("仅匹配旧版摘要，没有来源记录，不能用于还原。")
        print(f"system0 共 {len(checked)} 字节。未连接音箱，无法确认当前设备身份。")
        return
    require(
        platform.system() == "Darwin" and platform.machine() == "arm64",
        "USB 分区读写仅限 Apple 芯片 Mac。Windows 可使用 detect 和 verify。",
    )
    import fcntl

    os.umask(0o077)
    home = Path.home() / "LX06-private"
    home.mkdir(mode=0o700, exist_ok=True)
    require(
        not home.is_symlink()
        and home.stat().st_uid == os.getuid()
        and not home.stat().st_mode & 0o077,
        "请核对 LX06-private 目录归属和权限 700。",
    )
    with (
        os.fdopen(
            os.open(home / "usb.lock", os.O_RDWR | os.O_NOFOLLOW | os.O_CREAT, 0o600),
            "rb+",
        ) as lock,
        tempfile.TemporaryDirectory(dir=home) as temp,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        folder = Path(tempfile.mkdtemp(prefix="usb-", dir=home))
        device = MacDevice(home / "usb", Path(temp), folder)
        print("私有备份目录", folder)
        restore = confirm = None
        if args.action == "restore":
            restore = Path(input("输入这台音箱的原厂 system0.bin 路径 ").strip())
            confirm = input(
                "风险！会写分区，可能无法开机。仅在核对机型和备份后输入「还原原厂」 "
            )
        transaction(device, folder, restore, confirm, registry=device.registry)


class Descriptor(C.Structure):
    _fields_ = [
        ("length", C.c_uint8),
        ("type", C.c_uint8),
        ("usb", C.c_uint16),
        ("class_", C.c_uint8),
        ("subclass", C.c_uint8),
        ("protocol", C.c_uint8),
        ("packet_size", C.c_uint8),
        ("vid", C.c_uint16),
        ("pid", C.c_uint16),
        ("device", C.c_uint16),
        ("manufacturer", C.c_uint8),
        ("product", C.c_uint8),
        ("serial", C.c_uint8),
        ("configurations", C.c_uint8),
    ]


class LibUSB:
    def __init__(self, library):
        self.ctx = C.c_void_p()
        self.handle = None
        try:
            self.lib = C.CDLL(str(library))
        except OSError:
            raise Stop("无法加载 libusb；检查 Mac 架构和动态库")
        p = C.c_void_p
        u8 = C.c_uint8
        u16 = C.c_uint16

        def api(name, res, *args):
            fn = getattr(self.lib, "libusb_" + name)
            fn.restype = res
            fn.argtypes = args
            return fn

        self.init = api("init", C.c_int, C.POINTER(p))
        self.exit = api("exit", None, p)
        self.list = api("get_device_list", C.c_ssize_t, p, C.POINTER(C.POINTER(p)))
        self.free = api("free_device_list", None, C.POINTER(p), C.c_int)
        self.desc = api("get_device_descriptor", C.c_int, p, C.POINTER(Descriptor))
        self.open = api("open", C.c_int, p, C.POINTER(p))
        self.string = api(
            "get_string_descriptor_ascii", C.c_int, p, u8, C.POINTER(u8), C.c_int
        )
        self.serial_index = 0
        self.close = api("close", None, p)
        self.claim = api("claim_interface", C.c_int, p, C.c_int)
        self.release = api("release_interface", C.c_int, p, C.c_int)
        self.ctrl = api(
            "control_transfer",
            C.c_int,
            p,
            u8,
            u8,
            u16,
            u16,
            C.POINTER(u8),
            u16,
            C.c_uint,
        )
        self.bulk = api(
            "bulk_transfer",
            C.c_int,
            p,
            u8,
            C.POINTER(u8),
            C.c_int,
            C.POINTER(C.c_int),
            C.c_uint,
        )
        if self.init(C.byref(self.ctx)) != 0:
            raise Stop("libusb 初始化失败")

    def enumerate(self, open_target=False):
        found = C.POINTER(C.c_void_p)()
        count = self.list(self.ctx, C.byref(found))
        if count < 0:
            raise Stop("USB 枚举失败")
        try:
            matched = []
            for i in range(count):
                d = Descriptor()
                if self.desc(found[i], C.byref(d)) == 0 and (d.vid, d.pid) == (
                    0x1B8E,
                    0xC003,
                ):
                    matched.append(found[i])
                    self.serial_index = d.serial
            if len(matched) > 1:
                raise Stop("检测到多台匹配设备，停止")
            if open_target and matched:
                h = C.c_void_p()
                rc = self.open(matched[0], C.byref(h))
                if rc < 0:
                    raise Stop("无法打开 USB 设备")
                self.handle = h
            return count, len(matched)
        finally:
            self.free(found, 1)

    def owner(self):
        require(self.serial_index, "USB 未提供设备身份。已停止分区操作，请保留原备份。")
        buf = (C.c_uint8 * 128)()
        n = self.string(self.handle, self.serial_index, buf, len(buf))
        require(0 < n < len(buf) - 1, "USB 身份读取不完整。请停止并检查连接。")
        return owner_tag(bytes(buf[:n]))

    def close_handle(self):
        if self.handle:
            self.release(self.handle, 0)
            self.close(self.handle)
            self.handle = None

    def close_all(self):
        self.close_handle()
        if self.ctx:
            self.exit(self.ctx)
            self.ctx = None

    def control(self, direction, request, value, index, data_or_length, timeout):
        # 只允许核对设备和读取原厂启动分区。
        if direction == 0x40 and request == 0x34:
            try:
                cmd = bytes(data_or_length).split(b"\0", 1)[0].decode("ascii")
            except (TypeError, UnicodeError):
                raise Stop("非法 USB 命令编码")
            require(
                cmd in CHECKS and data_or_length == cmd.encode().ljust(64, b"\0"),
                "拒绝非只读请求。",
            )
        if (direction, request) not in ((0xC0, 0x20), (0x40, 0x34), (0xC0, 0x33)):
            raise Stop("非允许 USB control 请求")
        inbound = bool(direction & 0x80)
        size = data_or_length if inbound else len(data_or_length)
        buf = (
            (C.c_uint8 * size)()
            if inbound
            else (C.c_uint8 * size).from_buffer_copy(data_or_length)
        )
        rc = self.ctrl(
            self.handle, direction, request, value, index, buf, size, timeout
        )
        if rc < 0:
            raise Stop("USB control 传输失败")
        return bytes(buf[:rc]) if inbound else rc

    def read(self, size, timeout):
        buf = (C.c_uint8 * size)()
        n = C.c_int()
        rc = self.bulk(self.handle, 0x81, buf, size, C.byref(n), timeout)
        if rc < 0:
            raise Stop("USB bulk 读取失败")
        return bytes(buf[: n.value])


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        message = str(exc)
        if "请" not in message and "不要" not in message:
            message += " 请停止操作，保持供电并核对备份与连接。"
        raise SystemExit(message) from None
    except (OSError, subprocess.SubprocessError, EOFError, KeyboardInterrupt):
        raise SystemExit("未完成。检查私有目录、固定版本的 USB 工具和连接。") from None
