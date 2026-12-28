//! LX06 首绑进程。通道 3 对接 C 蓝牙服务，通道 4 对接只允许首次写入的凭据进程。
mod network;
mod session;

use network::{bearer, fetch, text, EDGE};
use serde_json::{json, Value};
use session::Link;
use std::{
    fs,
    path::Path,
    time::{SystemTime, UNIX_EPOCH},
};
use zeroize::Zeroizing;

type R<T> = Result<T, &'static str>;

#[cfg(feature = "sim")]
fn fd(n: i32) -> i32 {
    std::env::var(format!("CHANNEL{n}"))
        .unwrap()
        .parse()
        .unwrap()
}

#[cfg(not(feature = "sim"))]
fn fd(n: i32) -> i32 {
    n
}

fn send(n: i32, data: &[u8]) -> R<()> {
    // data 在同步写入期间有效，每个本地数据包必须一次写完。
    let len = unsafe { libc::write(fd(n), data.as_ptr().cast(), data.len()) };
    if len != data.len() as isize {
        return Err("ipc");
    }
    Ok(())
}

fn read(n: i32, buf: &mut [u8]) -> R<usize> {
    // buf 在同步读取期间独占，长度不超过切片大小。
    let len = unsafe { libc::read(fd(n), buf.as_mut_ptr().cast(), buf.len()) };
    usize::try_from(len).map_err(|_| "channel")
}

fn publish(kind: u8, record: &Value) -> R<()> {
    let mut b = Zeroizing::new(vec![kind]);
    serde_json::to_writer(&mut *b, record).map_err(|_| "encode")?;
    if b.len() > 32769 {
        return Err("size");
    }
    send(4, &b)?;
    let mut ack = [0; 1];
    if read(4, &mut ack)? != 1 || ack != [b'Y'] {
        return Err("vault");
    }
    Ok(())
}

fn reply(mtu: usize, v: Value) -> R<()> {
    let b = serde_json::to_vec(&v).map_err(|_| "json")?;
    let step = (mtu - 3).min(160) - 3;
    let count = b.len().div_ceil(step);
    if count > 255 || b.len() > 8192 {
        return Err("frame");
    }
    for (i, part) in b.chunks(step).enumerate() {
        let mut msg = vec![b'P', 0xfe, i as u8, count as u8];
        msg.extend_from_slice(part);
        send(3, &msg)?;
    }
    Ok(())
}

#[derive(Default)]
struct Frames {
    next: u8,
    total: u8,
    b: Vec<u8>,
}

impl Frames {
    fn accept(&mut self, p: &[u8]) -> R<Option<Value>> {
        if p.len() < 3 || p[0] != 0xfe {
            return serde_json::from_slice(p).map(Some).map_err(|_| "fragment");
        }
        if p[1] == 0 {
            self.next = 0;
            self.total = p[2];
            self.b.clear()
        }
        if p[2] != self.total
            || p[1] != self.next
            || p[1] >= p[2]
            || self.b.len() + p.len() - 3 > 8192
        {
            return Err("frame order");
        }
        self.b.extend_from_slice(&p[3..]);
        self.next += 1;
        if self.next != self.total {
            return Ok(None);
        }
        let v = serde_json::from_slice(&self.b).map_err(|_| "json")?;
        *self = Self::default();
        Ok(Some(v))
    }
}

fn identity(root: &Path) -> R<String> {
    let file = root.join("identity.json");
    if file.try_exists().map_err(|_| "state")? {
        let v: Value = serde_json::from_slice(&fs::read(file).map_err(|_| "identity")?)
            .map_err(|_| "record")?;
        let mac = text(&v, "mac")?;
        if mac.len() != 17
            || !mac.bytes().enumerate().all(|(i, c)| {
                if i % 3 == 2 {
                    c == b':'
                } else {
                    c.is_ascii_hexdigit() && !c.is_ascii_uppercase()
                }
            })
        {
            return Err("mac");
        }
        return Ok(mac.into());
    }
    let mut b = session::random::<6>()?;
    b[0] = (b[0] & 0xfc) | 2;
    let mac = b
        .iter()
        .map(|i| format!("{i:02x}"))
        .collect::<Vec<_>>()
        .join(":");
    publish(b'I', &json!({"mac":mac}))?;
    Ok(mac)
}

fn credentials(m: &Value, node: &str, sdk: &str) -> R<Value> {
    if m["token_type"] != "device" || !m["ssid"].is_string() || !m["password"].is_string() {
        return Err("missing");
    }
    let access = bearer(text(m, "access_token")?)?;
    let refresh = text(m, "refresh_token")?;
    if refresh.trim().is_empty() {
        return Err("invalid");
    }
    let opt = |k: &str| m[k].as_str().unwrap_or_default();
    if ["api_url", "api_url_v2", "noise_host"]
        .iter()
        .any(|k| m.get(k).is_some_and(|v| !v.is_string()))
        || !matches!(
            opt("api_url"),
            "" | "https://api.muse.ai" | "https://hatch-api.meta.ai"
        )
        || !matches!(opt("api_url_v2"), "" | "https://api.muse.ai")
        || !matches!(opt("noise_host"), "" | EDGE)
    {
        return Err("host");
    }
    let mut rec = json!({
        "access_token": access, "refresh_token": refresh, "token_type": "device",
        "username": opt("username"), "api_url": opt("api_url"),
        "api_url_v2": opt("api_url_v2"), "noise_host": opt("noise_host"),
        "sdk_token_hint": sdk.get(..12).ok_or("sdk")?, "node_id": node,
    });
    let vm = opt("preferred_vm_id");
    if !vm.is_empty() && vm.len() <= 64 && vm.bytes().all(|c| c.is_ascii_graphic()) {
        rec["preferred_vm_id"] = json!(vm)
    }
    Ok(rec)
}

fn verify(m: &Value) -> R<()> {
    let v = fetch(Some(text(m, "access_token")?))?;
    // 兼容服务端用空字符串、零值或 false 表示成功。
    if ["error_title", "backend_error_code"].iter().any(|name| {
        let field = &v[*name];
        !(field.is_null() || field == "" || field == 0 || field == false)
    }) {
        return Err("auth");
    }
    v["vm_list"]
        .as_array()
        .and_then(|list| {
            list.iter().find(|v| {
                text(v, "vm_auth_token").is_ok()
                    && (text(v, "vm_url").is_ok() || text(v, "vm_ws_url").is_ok())
            })
        })
        .ok_or("no_vm")?;
    Ok(())
}

fn status(s: &mut Link, mtu: usize, name: &str) -> R<()> {
    reply(mtu, s.seal(&json!({"type":"status","status":name}))?)
}

fn run() -> R<()> {
    #[cfg(feature = "sim")]
    let root = Path::new("state");
    #[cfg(not(feature = "sim"))]
    let root = Path::new("/state");
    if root
        .join("pairing.json")
        .try_exists()
        .map_err(|_| "state")?
    {
        return Err("bound");
    }
    let token = Zeroizing::new(fs::read_to_string(root.join("sdk_token")).map_err(|_| "sdk")?);
    let sdk = token.trim();
    if sdk.len() != 48
        || !sdk.starts_with("mgst_")
        || !sdk
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
        || !b"AEIMQUYcgkosw048".contains(&sdk.as_bytes()[47])
    {
        return Err("format");
    }
    if !matches!(fetch(None), Err("access_expired")) {
        return Err("unreachable");
    }
    let mac = identity(root)?;
    let m = mac.replace(':', "");
    let node = format!("gadget-{}", &m[6..]);
    send(
        3,
        format!("RMuseGadget{}", m[6..].to_ascii_uppercase()).as_bytes(),
    )?;
    let mut frames = Frames::default();
    let mut link = None;
    let mut buf = [0; 521];
    loop {
        let len = read(3, &mut buf)?;
        if len == 0 {
            return Ok(());
        }
        if &buf[..len] == b"D" && link.is_none() {
            frames = Frames::default();
            continue;
        }
        if !(3..=514).contains(&len) {
            return Err("frame size");
        }
        let mtu = u16::from_le_bytes([buf[0], buf[1]]) as usize;
        if !(23..=517).contains(&mtu) || len > mtu - 1 {
            return Err("mtu");
        }
        let Some(v) = frames.accept(&buf[2..len])? else {
            continue;
        };
        match text(&v, "action")? {
            "get_device_info" => {
                send(3, b"I")?;
                reply(
                    mtu,
                    json!({
                        "type":"device_info", "node_id":node, "version":"0.1.0",
                        "device_id":format!("hatch-link:{mac}"), "mac":mac, "model":"hatch_link",
                        "pairing_protocol":5, "pairing_auth":"none", "pairing_auth_epoch":0,
                        "pairing_policy":"confirm_app", "build_sha":"", "network_ready":true
                    }),
                )?;
            }
            "pairing_client_hello" if link.is_none() => {
                send(3, b"H")?;
                let (s, ans) = Link::hello(&v, &mac, &node)?;
                link = Some(s);
                reply(mtu, ans)?;
            }
            "pairing_encrypted" => {
                let s = link.as_mut().ok_or("no session")?;
                let before = s.confirmed();
                let msg = s.open(&v)?;
                if !before {
                    eprintln!("PHONE_CONFIRMED");
                    reply(
                        mtu,
                        s.seal(&json!({
                            "type":"status", "status":"pairing_confirmed", "sdk_token":sdk
                        }))?,
                    )?;
                    continue;
                }
                match text(&msg, "action")? {
                    "wifi_scan" => reply(
                        mtu,
                        s.seal(&json!({
                            "type":"wifi_scan_result",
                            "networks":[{"ssid":"Use current connection","secure":false,"rssi":-40}]
                        }))?,
                    )?,
                    "provision_v2" => {
                        if provision(s, mtu, &msg, &node, sdk)? {
                            // 此会话只能提交一次。蓝牙进程负责发送完最后的通知再关闭。
                            return send(3, b"F");
                        }
                    }
                    _ => status(s, mtu, "error_unknown_action")?,
                }
            }
            _ => return Err("request"),
        }
    }
}

// 账号查询可能耗时。只有原连接的 GATT 事件循环仍在服务同一手机，才允许写入。
// 该确认只在本地通道传递，不能由手机用 BLE 写入伪造。
fn still_connected() -> R<()> {
    send(3, b"K")?;
    let mut channel = libc::pollfd {
        fd: fd(3),
        events: libc::POLLIN,
        revents: 0,
    };
    // channel 指向一个有效的 pollfd，在调用完成前一直有效。
    let n = unsafe { libc::poll(&mut channel, 1, 5000) };
    let mut ack = [0; 2];
    if n != 1 || channel.revents != libc::POLLIN || read(3, &mut ack)? != 1 || ack[0] != b'k' {
        return Err("disconnected");
    }
    Ok(())
}

fn provision(s: &mut Link, mtu: usize, msg: &Value, node: &str, sdk: &str) -> R<bool> {
    let mut rec = match credentials(msg, node, sdk) {
        Ok(r) => r,
        Err(e) => {
            status(
                s,
                mtu,
                if e == "host" {
                    "error_invalid_host"
                } else {
                    "error_missing_credentials"
                },
            )?;
            return Ok(false);
        }
    };
    status(s, mtu, "wifi_connecting")?;
    if !network::online() {
        status(s, mtu, "wifi_failed")?;
        return Ok(false);
    }
    status(s, mtu, "wifi_connected")?;
    if verify(&rec).is_err() {
        status(s, mtu, "auth_failed")?;
        send(3, b"X")?;
        return Err("auth");
    }
    rec["pairing_id"] = json!(format!(
        "{:032x}",
        u128::from_be_bytes(session::random::<16>()?)
    ));
    rec["access_token_saved_at"] = json!(SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| "clock")?
        .as_secs());
    s.valid()?;
    still_connected()?;
    s.valid()?;
    if publish(b'A', &rec).is_err() {
        status(s, mtu, "error_storage")?;
        send(3, b"X")?;
        return Err("storage");
    }
    status(s, mtu, "auth_ok")?;
    eprintln!("SDK_AUTH_OK");
    Ok(true)
}

fn main() {
    if run().is_err() {
        eprintln!("SETUP_CLOSED");
        std::process::exit(8);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fragments_complete_and_reset() {
        let mut f = Frames::default();
        assert_eq!(f.accept(&[0xfe, 0, 2, b'{']), Ok(None));
        assert_eq!(f.accept(&[0xfe, 1, 2, b'}']), Ok(Some(json!({}))));
        assert_eq!(f.accept(b"[]"), Ok(Some(json!([]))));
        assert!(f.accept(&[0xfe, 1, 2, b'}']).is_err());
    }

    #[test]
    fn fragments_must_be_ordered_and_bounded() {
        for invalid in [[0xfe, 0, 0], [0xfe, 2, 3], [0xfe, 1, 2]] {
            let mut f = Frames::default();
            f.accept(&[0xfe, 0, 3, b'[']).unwrap();
            assert!(f.accept(&invalid).is_err());
        }
        let mut f = Frames::default();
        let mut chunk = vec![0xfe, 0, 2];
        chunk.resize(8192 + 3, b' ');
        assert_eq!(f.accept(&chunk), Ok(None));
        assert_eq!(f.accept(&[0xfe, 1, 2, b'0']), Err("frame order"));
    }

    fn sample() -> Value {
        json!({
            "ssid": "Use current connection", "password": "discard-this",
            "access_token": "access", "refresh_token": "refresh", "token_type": "device"
        })
    }

    #[test]
    fn credentials_omit_network_and_full_sdk_token() {
        let rec = credentials(&sample(), "synthetic", "test-data-123456").unwrap();
        assert!(rec.get("ssid").is_none() && rec.get("password").is_none());
        assert_eq!(rec["sdk_token_hint"], "test-data-12");
        assert!(rec.get("sdk_token").is_none());
    }

    #[test]
    fn credentials_reject_unexpected_origins_and_invalid_tokens() {
        for (field, value) in [
            ("api_url", json!("https://api.muse.ai.example.invalid")),
            ("api_url_v2", json!(42)),
            ("noise_host", json!("another.example.invalid")),
            ("access_token", json!("a\r\nb")),
            ("token_type", json!("user")),
            ("refresh_token", json!("  ")),
        ] {
            let mut input = sample();
            input[field] = value;
            assert!(credentials(&input, "synthetic", "test-data-123456").is_err());
        }
    }
}
