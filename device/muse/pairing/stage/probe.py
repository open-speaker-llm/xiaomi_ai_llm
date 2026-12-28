"""只处理设备配对。标准输出只包含预定义的阶段标记。"""
import sys
import os
import threading
import json
import logging
import fetch

logging.disable(logging.CRITICAL)
threading.stack_size(512 * 1024)
from musegadget import __version__,config,identity
from musegadget.ble_framing import ChunkAssembler
from musegadget.ble_setup import SetupController, ProvisionFailed
from musegadget.pairing import PairingSession


def event(name):
    print(name, file=sys.stderr, flush=True)


def send(packet):
    if os.write(3,packet)!=len(packet):
        raise OSError()


def publish(kind,name):
    record=config.load_json(name)
    if not record or (kind==b"A" and config.pairing_state()[0]!=config.VALID):
        return False
    buf=kind+json.dumps(record,separators=(",",":"),ensure_ascii=True).encode()
    return len(buf)<=32769 and os.write(4,buf)==len(buf) and os.read(4,1)==b'Y'


def reachable():
    return fetch.fetch()[1]==401


class Endpoint:
    limit=23
    def mtu(self):return self.limit
    def send_packets(self,packets):
        for packet in packets:
            if len(packet)>160: raise ValueError()
            send(b"P"+packet)
    def disconnect(self,delay):
        send(b"X")
    def cached_online(self):return True
    def is_online(self):
        try:
            return fetch.available()
        except Exception:
            return False
    def current_connection_entry(self):
        return {"ssid":"Use current connection", "secure":False, "rssi":-40}


def official_provision(dev,token):
    def provision(credentials,commit):
        def durable(save):
            return commit(lambda:save() and publish(b"A",config.PAIRING_FILE))
        try:
            fetch.verify_and_save(credentials,durable,dev.setup_node_id,token)
        except ProvisionFailed as e:
            event("API_DECLINED" if e.status=="auth_failed" else "PERSIST_FAILED")
            raise
        except Exception:
            event("PROVISION_FAILED")
            raise ProvisionFailed("auth_failed") from None
    return provision


def run():
    if config.pairing_state()[0]!=config.GONE:
        raise RuntimeError()
    token=config.sdk_token()
    if not token or not reachable():
        raise RuntimeError()
    event("TOKEN_FORMAT_AND_NETWORK_OK")
    new=not os.path.exists("/state/identity.json")
    dev=identity.load_or_create()
    if new and not publish(b"I",config.IDENTITY_FILE): raise OSError()
    transport=Endpoint()
    session=PairingSession(node_id=dev.setup_node_id,device_id=dev.device_id,
        mac=dev.mac,firmware_version=__version__,sdk_token=token)
    def finish():
        event("SDK_AUTH_OK")
        send(b"F")
    ctl=SetupController(pairing=session,identity=dev,version=__version__,network=transport,
        transport=transport,provision=official_provision(dev,token),on_complete=finish)
    rx=ChunkAssembler()
    assert ctl.device_info()["pairing_policy"]=="confirm_app"
    send(b"R"+dev.ble_name.encode("ascii"))
    active=False
    count=0
    while True:
        inp=os.read(3,520)
        if not inp:break
        if inp==b"D" and not active:
            ctl.on_disconnect()
            rx.reset()
            continue
        if len(inp)<3:break
        transport.limit=int.from_bytes(inp[:2],"little")
        if not 23<=transport.limit<=517:break
        raw=rx.feed(inp[2:])
        if raw is None:continue
        msg=json.loads(raw)
        if not isinstance(msg,dict):break
        action=msg.get("action")
        if action=="get_device_info":send(b"I")
        elif action=="pairing_client_hello" and not active:
            send(b"H")
            active=True
        elif action=="pairing_encrypted" and active:
            count+=1
            if count>15:break
            event("ENCRYPTED_RECORD")
        else:break
        before=session.confirmed
        ctl.handle_message(raw)
        if not before and session.confirmed:event("PHONE_CONFIRMED")
    ctl.on_disconnect()


if __name__=="__main__":
    try:
        run()
    except Exception:
        event("SETUP_CLOSED")
        sys.exit(8)
