"""仅连接 Muse 官方 API，保留证书、主机名和响应校验，禁用重定向。"""
import socket
import ssl
import json
import time
import re
from musegadget import config, server_hosts
from musegadget.ble_setup import ProvisionFailed

HOST=b"api.muse.ai"
CTX=ssl.create_default_context(cafile="/etc/ca.pem")
CTX.minimum_version=ssl.TLSVersion.TLSv1_2
assert CTX.check_hostname and CTX.verify_mode == ssl.CERT_REQUIRED


def fetch(access_token=None):
    headers=b""
    if access_token is not None:
        if not re.fullmatch(r'[!-~]{1,8192}',access_token):raise ValueError()
        headers=b"Authorization: Bearer "+access_token.encode("ascii")+b"\r\n"
    with socket.create_connection((HOST,443),timeout=5.0) as sock:
        with CTX.wrap_socket(sock,server_hostname=HOST) as s:
            s.sendall(b"GET /fetch_vms HTTP/1.0\r\nHost: "+HOST+
              b"\r\nUser-Agent: musegadget/0.1.0 (Linux LX06)\r\nX-API-Version: 1.0.0\r\nAccept-Encoding: identity\r\nConnection: close\r\n"+headers+b"\r\n")
            with s.makefile('rb') as r:
                line=r.readline(1024).split()
                if len(line)<2 or line[0] not in (b"HTTP/1.1",b"HTTP/1.0"):raise ValueError()
                status=int(line[1])
                if status!=200 or not access_token:return [],status
                length=None
                for _ in range(120):
                    line=r.readline(8193)
                    if line==b'\r\n':break
                    if not line.endswith(b'\r\n') or len(line)>8192:raise ValueError()
                    key,sep,val=line.partition(b":")
                    if not sep or key.strip().lower() in (b"content-encoding",b"transfer-encoding"):raise ValueError()
                    if key.strip().lower()==b"content-length":
                        if length is not None or not val.strip().isdigit():raise ValueError()
                        length=int(val)
                else:raise ValueError()
                if length is not None and not 0<length<=131072:raise ValueError()
                data=r.read(length if length is not None else 131073)
                if len(data)>131072 or (length is not None and len(data)!=length):raise ValueError()
    payload=json.loads(data)
    if not isinstance(payload,dict) or payload.get("error_title") or payload.get("backend_error_code"):return [],status
    result=payload.get("vm_list")
    if not isinstance(result,list):return [],status
    return [v for v in result if isinstance(v,dict) and (v.get("vm_ws_url") or v.get("vm_url")) and v.get("vm_auth_token")],status


def available():
    try:
        with socket.create_connection((HOST,443),timeout=3):return True
    except OSError:
        return False


def verify_and_save(credentials,commit,node_id,sdk_token):
    if credentials.api_url_v2 not in ("","https://api.muse.ai") or not server_hosts.noise_allowed(credentials.noise_host):
        raise ProvisionFailed("error_invalid_host")
    vms,status=fetch(credentials.access_token)
    if status!=200 or not vms:raise ProvisionFailed("auth_failed")
    record={k:getattr(credentials,k) for k in ("access_token","refresh_token","username","api_url","api_url_v2","noise_host")}
    record.update(token_type="device",node_id=node_id,access_token_saved_at=int(time.time()),sdk_token_hint=config.sdk_token_hint(sdk_token))
    if credentials.preferred_vm_id:record["preferred_vm_id"]=credentials.preferred_vm_id
    def save():
        try:config.save_pairing(record,replacing=None)
        except (OSError,config.PairedMeanwhile):return False
        return True
    if not commit(save):raise ProvisionFailed("error_storage")
