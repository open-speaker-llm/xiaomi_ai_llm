"""LX06 离线测试。所有输入来自官方测试向量。蓝牙和网络均不对外开放。"""

import os
import sys


def local_only(name, args):
    if name.startswith(("socket.", "subprocess.")) or name in (
        "os.system",
        "os.exec",
        "os.posix_spawn",
    ):
        raise PermissionError("offline")


sys.addaudithook(local_only)
import json
import logging
import resource
import threading
import time

import fixture as f
from musegadget import __version__
from musegadget.ble_framing import encode_chunks
from musegadget.identity import Identity
from musegadget.pairing import PairingSession

logging.disable(logging.CRITICAL)
if not __debug__:
    raise SystemExit(2)
if __version__ != "0.1.0":
    raise SystemExit(3)
threading.stack_size(512 * 1024)


def replay(mtu, online):
    h = f.Harness(mtu=mtu, online=online)
    ctl = h.controller
    ctl.start()

    def write(obj, count):
        outgoing = encode_chunks(json.dumps(obj, separators=(",", ":")).encode(), mtu)
        target = len(h.transport.messages) + count
        for packet in outgoing:
            ctl.on_write(packet)
        deadline = time.monotonic() + 4
        while len(h.transport.messages) < target:
            if time.monotonic() > deadline:
                raise RuntimeError("timeout waiting for test messages")
            time.sleep(0.005)
        return h.transport.messages[target - 1]

    try:
        info = write({"action": "get_device_info"}, 1)
        assert info["type"] == "device_info" and info["pairing_policy"] == "confirm_app"
        assert info["pairing_protocol"] == 5 and info["network_ready"] is online
        ready = write(f.hello(), 1)
        assert (
            ready["type"] == "pairing_ready"
            and ready["session_id"] == f.APP["session_id"]
        )
        got = h.mobile.open(write(f.client_finished_record(), 1))
        h.mobile.tx_counter = 1
        assert got["status"] == "pairing_confirmed"
        scan = h.mobile.open(write(h.mobile.seal({"action": "wifi_scan"}), 1))
        assert scan["type"] == "wifi_scan_result" and len(scan["networks"]) == int(
            online
        )
        write(h.mobile.seal(f.PROVISION), 3 if online else 2)
        if online:
            assert h.completed.wait(2) and len(h.saved) == 1
            assert h.saved[0].access_token == f.PROVISION["access_token"]
            assert h.saved[0].refresh_token == f.PROVISION["refresh_token"]
            assert h.statuses() == [
                "pairing_confirmed",
                "wifi_connecting",
                "wifi_connected",
                "auth_ok",
            ]
        else:
            assert h.statuses() == [
                "pairing_confirmed",
                "wifi_connecting",
                "wifi_failed",
            ]
            assert not h.completed.is_set() and not h.saved
        print(
            f"SIMULATED mtu={mtu} network={int(online)} policy=confirm_app status={h.statuses()[-1]} memory_commit={len(h.saved)} persisted=0"
        )
    finally:
        ctl.stop()
        ctl._worker.join(2)
        ctl.on_disconnect()
        h.saved.clear()


def live_core():
    # 使用真实随机源生成本地临时会话，只测试官方 SDK 生成握手响应。输入仍是公开测试向量。
    dev = Identity(f.APP["mac"])
    p = PairingSession(
        node_id=dev.setup_node_id,
        device_id=dev.device_id,
        mac=dev.mac,
        firmware_version=__version__,
    )
    result = p.handle_hello(f.hello())
    assert (
        result["type"] == "pairing_ready"
        and result["session_id"] != f.APP["session_id"]
    )
    p.reset()
    print("FRESH_SESSION status=pairing_ready closed=1")


start = time.monotonic()
live_core()
for mtu in [517, 185, 247, 23]:
    replay(mtu, True)
replay(517, False)
print(
    f"OFFLINE_DONE uid={os.geteuid()} time_ms={int((time.monotonic() - start) * 1000)} peak_rss_kib={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}"
)
