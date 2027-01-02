"""只查询 Windows PnP 枚举和驱动状态，不打开 USB 接口，不保存实例路径。"""

import ctypes as C
import time

# cfgmgr32.h 和 cfg.h。此 VID/PID 由多种产品共用，不能据此判断型号。
FILTER_USB_PRESENT = 0x001 | 0x100
CR_BUFFER_SMALL = 0x1A
CM_DRP_SERVICE = 5
DN_STARTED = 0x08
DN_HAS_PROBLEM = 0x400
CM_PROB_FAILED_INSTALL = 28
PREFIX = "USB\\VID_1B8E&PID_C003\\"
MESSAGES = {
    "absent": "未发现匹配接口。请检查数据线和连接顺序。短暂枚举也可能漏检。",
    "multiple": "发现多个匹配接口，请只保留待检查的设备。",
    "lost": "曾发现接口，检查时已断开。请检查数据线和供电，重新运行 detect。",
    "disabled": "系统已禁用这个 USB 设备（代码 22）。请在设备管理器核对该设备的启用状态。",
    "failed": "驱动启动失败（代码 10）。请检查设备管理器中的驱动和 USB 连接。",
    "unsigned": "Windows 无法验证驱动签名（代码 52）。请联系厂商获取签名驱动，不要关闭验证。",
    "missing": "已枚举，驱动未安装（代码 28）。请检查 Windows 更新或联系厂商。",
    "problem": "已枚举，驱动未正常启动。请在设备管理器查看设备状态。",
    "other": "已枚举，无法确认使用 WinUSB。请保留现有驱动。",
    "winusb": "已枚举，Windows 报告 WinUSB 正在运行。",
}


class USBCheckError(Exception):
    pass


class WindowsPnP:
    def __init__(self):
        # LOAD_LIBRARY_SEARCH_SYSTEM32。只加载系统组件，拒绝安装目录旁的同名 DLL。
        cfg = C.WinDLL("cfgmgr32.dll", winmode=0x800)
        u = C.c_uint32
        pointer = C.POINTER(u)

        def api(name, *types):
            fn = getattr(cfg, "CM_" + name)
            fn.restype = u
            fn.argtypes = list(types)
            return fn

        self.size = api("Get_Device_ID_List_SizeW", pointer, C.c_wchar_p, u)
        self.ids = api("Get_Device_ID_ListW", C.c_wchar_p, C.POINTER(C.c_wchar), u, u)
        self.locate = api("Locate_DevNodeW", pointer, C.c_wchar_p, u)
        self.status = api("Get_DevNode_Status", pointer, pointer, u, u)
        self.get = api(
            "Get_DevNode_Registry_PropertyW", u, u, pointer, C.c_void_p, pointer, u
        )

    def snapshot(self):
        length = C.c_uint32()
        # 两次调用之间设备数量可能改变。重新申请缓冲区，不读取截断的结果。
        for _ in range(3):
            if (
                self.size(C.byref(length), "USB", FILTER_USB_PRESENT)
                or not 0 < length.value <= 1048576
            ):
                raise USBCheckError
            names = C.create_unicode_buffer(length.value)
            result = self.ids("USB", names, length.value, FILTER_USB_PRESENT)
            if result == CR_BUFFER_SMALL:
                continue
            if result:
                raise USBCheckError
            break
        else:
            raise USBCheckError
        matches = [s for s in names[:].split("\0") if s.upper().startswith(PREFIX)]
        if not matches:
            return "absent"
        if len(matches) != 1:
            return "multiple"
        node, flags, problem = (C.c_uint32() for _ in range(3))
        if self.locate(C.byref(node), matches[0], 0) or self.status(
            C.byref(flags), C.byref(problem), node, 0
        ):
            return "lost"
        if flags.value & DN_HAS_PROBLEM:
            return {
                CM_PROB_FAILED_INSTALL: "missing",
                22: "disabled",
                10: "failed",
                52: "unsigned",
            }.get(problem.value, "problem")
        if not flags.value & DN_STARTED:
            return "problem"
        service = C.create_unicode_buffer(256)
        kind = C.c_uint32()
        size = C.c_uint32(C.sizeof(service))
        result = self.get(
            node, CM_DRP_SERVICE, C.byref(kind), service, C.byref(size), 0
        )
        if (
            not result
            and kind.value == 1
            and C.sizeof(C.c_wchar) * 7 <= size.value <= C.sizeof(service)
            and service.value.casefold() == "winusb"
        ):
            return "winusb"
        return "other"


def watch(snapshot, seconds=60):
    print("准备就绪。请接数据线，最后给音箱上电。监听 60 秒。", flush=True)
    end = time.monotonic() + seconds
    found = "absent"
    settle = None
    while True:
        status = snapshot()
        now = time.monotonic()
        if status != "absent":
            if settle is None:
                settle = now + 3
            found = status
        elif settle is not None:
            found = "lost"
        if (
            found in {"multiple", "winusb"}
            or now >= end
            or (settle is not None and now >= settle)
        ):
            break
        time.sleep(0.05)
    print(MESSAGES[found])
    print("本检查不能确认机型、固件或授权。没有读取分区或修改驱动。")
    print(
        "Windows 缺少经核对的分区读写程序。可用 py -3 usb_stock.py verify 离线核对备份。"
    )
    return found
