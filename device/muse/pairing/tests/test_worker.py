"""固定 SDK 的手机端夹具与 Rust 进程经本机套接字互通。不打开蓝牙、不访问外网。"""

import contextlib
import hashlib
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

root = Path(__file__).resolve().parents[1]
if not __debug__:
    raise SystemExit("请勿关闭测试断言")

sys.path.insert(0, str(root / "replay"))
import fixture as f
import test_pairing as ref
from cryptography.hazmat.primitives.asymmetric import ec
from musegadget import config, pairing
from musegadget.ble_framing import ChunkAssembler, encode_chunks


def ban(name, args):
    if name in (
        "socket.connect",
        "socket.bind",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.sendto",
    ):
        raise PermissionError("local only")


sys.addaudithook(ban)


def server(sock, mode, first):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(lab / ("wrong.test.pem" if mode == "cert" else "pairing.test.pem")))
    try:
        with ctx.wrap_socket(sock, server_side=True) as tls:
            tls.settimeout(4)
            data = b""
            while b"\r\n\r\n" not in data:
                b = tls.recv(4096)
                if not b:
                    raise ValueError("empty")
                data += b
            assert data.startswith(b"GET /fetch_vms HTTP/1.0")
            assert (b"Authorization: Bearer device-access\r\n" in data) == (not first)
            code = 401 if first or mode == "denied" else 200
            body = (
                b""
                if code == 401
                else b'{"vm_list":[{"vm_auth_token":"simulated","vm_ws_url":"wss://local.test"}]}'
            )
            if not first and mode == "no_vm":
                body = b'{"vm_list":[]}'
            tls.sendall(
                (
                    "HTTP/1.0 %d Result\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
                    % (code, len(body))
                ).encode()
                + body
            )
    except (ssl.SSLError, BrokenPipeError, ConnectionResetError):
        if mode != "cert":
            raise


def phone(info, ready):
    vector = f.APP
    assert (
        info["pairing_protocol"] == 5
        and info["pairing_policy"] == "confirm_app"
        and ready["firmware_version"] == info["version"]
    )
    assert info["node_id"] == ready["node_id"] and info["mac"] == ready["mac"]
    params = dict(
        community=True,
        auth_epoch=0,
        policy=info["pairing_policy"],
        device_id=info["device_id"],
        node_id=info["node_id"],
        mac=info["mac"],
        firmware_version=info["version"],
        mobile_pub=vector["mobile_pub"],
        mobile_nonce=vector["mobile_nonce"],
        device_nonce=ready["device_nonce"],
        device_pub=ready["device_pub"],
    )
    h = hashlib.sha256(pairing.build_transcript(**params).encode()).digest()
    assert ready["transcript_hash"] == ref.b64(h)
    sk = ec.derive_private_key(int(vector["mobile_private_scalar_hex"], 16), ec.SECP256R1())
    pub = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), ref.unb64(ready["device_pub"])
    )
    tx, rx, sid = pairing.derive_session_keys(
        sk.exchange(ec.ECDH(), pub),
        ref.unb64(vector["mobile_nonce"]),
        ref.unb64(ready["device_nonce"]),
        h,
    )
    assert ready["session_id"] == ref.b64(sid)
    return ref.Mobile(
        dict(mobile_tx_key_hex=tx.hex(), mobile_rx_key_hex=rx.hex(), session_id=ref.b64(sid))
    )


def case(mtu, mode="ok"):
    with tempfile.TemporaryDirectory(dir=root) as temp, contextlib.ExitStack() as pool:
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1"}
        state = Path(temp) / "state"
        state.mkdir(mode=0o700)
        token = "mgst_" + ref.b64(os.urandom(32))
        (state / "sdk_token").write_text(token)
        if mode == "bound":
            (state / "pairing.json").write_text("{}")
        if mode == "offline":
            env["OFFLINE_SIM"] = "yes"

        def pair(d=False):
            sockets = socket.socketpair(
                socket.AF_UNIX, socket.SOCK_DGRAM if d else socket.SOCK_STREAM
            )
            for s in sockets:
                pool.callback(s.close)
            sockets[0].settimeout(4)
            return sockets

        ipc, ic = pair(True)
        vault, vc = pair(True)
        sockets = [pair() for _ in range(3)]
        child = [ic, vc, *(c for p, c in sockets)]
        for name, s in zip(["CHANNEL3", "CHANNEL4", "TLS0", "TLS1", "TLS2"], child):
            env[name] = str(s.fileno())
        cmd = [str(lab / "target/debug/lx06-pair-worker")]
        p = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            cwd=temp,
            env=env,
            pass_fds=tuple(s.fileno() for s in child),
        )
        for s in child:
            s.close()

        def done():
            if p.poll() is None:
                p.kill()
            p.wait()

        pool.callback(done)
        if mode == "bound":
            assert p.wait(4) == 8
            return
        th = threading.Thread(target=server, args=(sockets[0][0], mode, True), daemon=True)
        th.start()
        if mode == "cert":
            assert p.wait(4) == 8
            th.join(2)
            return

        def take(sock):
            try:
                return sock.recv(32770)
            except socket.timeout:
                if p.poll() is not None:
                    print("子进程退出", p.returncode)
                raise

        rec = take(vault)
        assert rec[:1] == b"I"
        mac = json.loads(rec[1:])["mac"]
        vault.send(b"Y")
        assert take(ipc) == b"RMuseGadget" + mac.replace(":", "")[-6:].upper().encode()

        def write(obj):
            for part in encode_chunks(json.dumps(obj, separators=(",", ":")).encode(), mtu):
                ipc.send(struct.pack("<H", mtu) + part)

        count = [0]

        def recv():
            frag = ChunkAssembler()
            while True:
                data = take(ipc)
                if data in [b"I", b"H"]:
                    continue
                assert data[0] == ord("P") and len(data) <= min(160, mtu - 3) + 1
                v = frag.feed(data[1:])
                if v is not None:
                    return json.loads(v)

        write({"action": "get_device_info"})
        info = recv()
        assert info["mac"] == mac
        write(f.hello())
        mobile = phone(info, recv())

        def secure_recv():
            v = recv()
            assert int(v["counter"]) == count[0]
            count[0] += 1
            return mobile.open(v)

        if mode == "missing_consent":
            write(mobile.seal({"action": "wifi_scan"}))
            assert p.wait(4) == 8
            no_record(vault)
            return
        write(mobile.seal({"action": "pairing_client_finished"}))
        confirmed = secure_recv()
        assert confirmed == {"status": "pairing_confirmed", "type": "status", "sdk_token": token}
        write(mobile.seal({"action": "wifi_scan"}))
        got = secure_recv()
        assert got["networks"] == [{"ssid": "Use current connection", "secure": False, "rssi": -40}]
        prov = {**f.PROVISION, "ssid": "Use current connection", "preferred_vm_id": "vm-sample"}
        if mode == "host":
            prov["noise_host"] = "example.invalid"
        write(mobile.seal(prov))
        if mode == "host":
            assert secure_recv()["status"] == "error_invalid_host"
        else:
            assert secure_recv()["status"] == "wifi_connecting"
            if mode == "offline":
                assert secure_recv()["status"] == "wifi_failed"
            else:
                assert secure_recv()["status"] == "wifi_connected"
                server(sockets[2][0], mode, False)
                if mode in ("denied", "no_vm"):
                    assert secure_recv()["status"] == "auth_failed"
                    assert take(ipc) == b"X"
                else:
                    assert take(ipc) == b"K"
                    if mode == "disconnect":
                        ipc.send(b"D")
                        assert p.wait(4) == 8
                        no_record(vault)
                        return
                    ipc.send(b"k")
                    record = take(vault)
                    assert record[0:1] == b"A"
                    stored = json.loads(record[1:])
                    assert config.pairing_problem(stored) is None
                    assert (
                        "ssid" not in stored
                        and "password" not in stored
                        and "sdk_token" not in stored
                    )
                    assert (
                        stored["node_id"] == info["node_id"]
                        and stored["access_token"] == prov["access_token"]
                        and stored["refresh_token"] == prov["refresh_token"]
                    )
                    assert (
                        stored["preferred_vm_id"] == "vm-sample"
                        and stored["token_type"] == "device"
                        and len(stored["pairing_id"]) == 32
                    )
                    if mode == "storage":
                        vault.send(b"!")
                        assert secure_recv()["status"] == "error_storage"
                        assert take(ipc) == b"X"
                    else:
                        vault.send(b"Y")
                        assert secure_recv()["status"] == "auth_ok"
                        assert take(ipc) == b"F"
        try:
            ipc.send(b"")
        except (ConnectionRefusedError, BrokenPipeError, OSError):
            pass
        p.wait(timeout=4)
        th.join(1)
        err = p.stderr.read()
        if mode in ("ok", "offline", "host"):
            assert p.returncode == 0, (p.returncode, err[-150:])
        if mode in ("storage", "denied", "no_vm"):
            assert p.returncode == 8
        assert not any(
            x in err
            for x in (token.encode(), prov["access_token"].encode(), prov["refresh_token"].encode())
        )
        no_record(vault)


def no_record(vault):
    vault.setblocking(False)
    try:
        assert not vault.recv(100)
    except (ConnectionResetError, BlockingIOError):
        pass


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=root) as directory:
        lab = Path(directory)
        subprocess.run(
            [sys.executable, "-I", str(root / "tests/fixtures_tls.py")], cwd=lab, check=True
        )
        subprocess.run(
            ["cargo", "build", "--offline", "--locked", "--features", "sim"],
            cwd=root / "native",
            env={
                **os.environ,
                "MUSE_CA_PEM": str(lab / "offline-ca.pem"),
                "CARGO_TARGET_DIR": str(lab / "target"),
            },
            check=True,
        )
        for size in [23, 185, 247, 517]:
            case(size)
            print("NATIVE_PAIR_OK mtu", size)
        for m in (
            "offline",
            "denied",
            "no_vm",
            "storage",
            "host",
            "cert",
            "bound",
            "disconnect",
            "missing_consent",
        ):
            case(185, m)
            print("NATIVE_PAIR_GUARD_OK", m)
