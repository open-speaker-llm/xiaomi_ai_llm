//! 仅在 WebSocket 升级返回 502、503、504 时，按 Linux SDK 请求唤醒原实例。
//! 不重试通话。唤醒和重连都发生在调用语音接口、取得音频控制权之前。
use super::*;
use std::time::{SystemTime, UNIX_EPOCH};
const HOLD: &str = ".wake-after";
pub(crate) fn now() -> R<u64> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|t| t.as_secs())
        .map_err(|_| "clock")
}
fn permit() -> R<()> {
    if Path::new(ROOT)
        .join(HOLD)
        .try_exists()
        .map_err(|_| "wake_state")?
    {
        let buf = read_private(HOLD)?;
        let until = std::str::from_utf8(&buf)
            .ok()
            .and_then(|s| s.parse::<u64>().ok())
            .ok_or("wake_state")?;
        if now()? < until {
            return Err("wake_cooldown");
        }
    }
    Ok(())
}
// 只写下次允许请求的时间。进程共用安装目录的独占锁。中途退出时保留较长的等待时间。
fn hold(seconds: u64) -> R<()> {
    let until = now()?.checked_add(seconds).ok_or("clock")?;
    let tmp = Path::new(ROOT).join(".next-wake");
    let mut f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(&tmp)
        .map_err(|_| "wake_state")?;
    write!(f, "{until}")
        .and_then(|_| f.sync_all())
        .map_err(|_| "wake_state")?;
    drop(f);
    fs::rename(&tmp, Path::new(ROOT).join(HOLD)).map_err(|_| "wake_state")
}
fn status(mut conn: impl Read) -> R<u16> {
    let mut buf = [0u8; 16384];
    let mut n = 0;
    let t = Instant::now();
    while n < buf.len() && t.elapsed() < Duration::from_secs(10) {
        let r = conn.read(&mut buf[n..]).map_err(|_| "wake_transport")?;
        if r == 0 {
            break;
        }
        n += r;
        let mut headers = [httparse::EMPTY_HEADER; 96];
        let mut resp = httparse::Response::new(&mut headers);
        if resp
            .parse(&buf[..n])
            .map_err(|_| "wake_headers")?
            .is_complete()
        {
            return resp.code.ok_or("wake_headers");
        }
    }
    Err("wake_incomplete")
}
fn decision(code: u16) -> (u64, R<()>) {
    match code {
        200..=299 => (40, Ok(())),
        401 | 403 | 404 => (750, Err("wake_not_available")),
        402 | 429 | 503 => (3600, Err("wake_limited")),
        _ => (90, Err("wake_refused")),
    }
}
fn request(mut conn: impl Write, token: &str, vm: &str) -> R<()> {
    let body = serde_json::json!({"vm_id":vm}).to_string();
    let token = bearer(token)?;
    write!(&mut conn, "POST /vm/wake HTTP/1.1\r\nHost: {API}\r\nAuthorization: Bearer {token}\r\nX-API-Version: 1.0.0\r\nContent-Type: application/json\r\nContent-Length: {}\r\nUser-Agent: musegadget/0.1.0 (Linux LX06)\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n{body}",body.len()).map_err(|_|"wake_transport")?;
    conn.flush().map_err(|_| "wake_transport")
}
fn wake(s: &Session, verify: &impl Fn() -> R<()>) -> R<()> {
    verify()?;
    permit()?;
    let saved = records()?;
    let token = bearer(text(&saved, "access_token")?)?;
    let mut conn = tls(API)?;
    speaker::idle()?;
    verify()?;
    if !s.owned() || records()? != saved {
        return Err("owner_changed");
    }
    hold(3600)?;
    request(&mut conn, token, &s.id)?;
    let code = status(conn)?;
    println!("WAKE_HTTP={code}");
    let (seconds, result) = decision(code);
    hold(seconds)?;
    result
}
fn recover<T>(mut open: impl FnMut(u64) -> R<T>, wake: impl FnOnce() -> R<()>) -> R<T> {
    match open(0) {
        Err("service_unreachable") => wake()?,
        other => return other,
    }
    for delay in [2, 4, 8] {
        match open(delay) {
            Err("service_unreachable") => (),
            other => return other,
        }
    }
    Err("service_unreachable")
}
pub fn connect(s: &Session) -> R<wire::Wire<Secure>> {
    connect_checked(s, || Ok(()), || {})
}
pub fn connect_checked(
    s: &Session,
    verify: impl Fn() -> R<()>,
    on_wake: impl FnOnce(),
) -> R<wire::Wire<Secure>> {
    let start = Instant::now();
    recover(
        |delay| {
            verify()?;
            if delay == 0 {
                return wire::start(s);
            }
            if start.elapsed() + Duration::from_secs(delay) > Duration::from_secs(25) {
                return Err("resume_timeout");
            }
            println!("RESUME_WAIT_S={delay}");
            for _ in 0..delay * 4 {
                std::thread::sleep(Duration::from_millis(250));
                verify()?;
            }
            speaker::idle()?;
            if !s.owned() {
                return Err("owner_changed");
            }
            let new = lookup(false)?;
            if new.id != s.id || new.owner != s.owner || new.node != s.node {
                return Err("owner_changed");
            }
            verify()?;
            wire::start(&new)
        },
        || {
            verify()?;
            on_wake();
            wake(s, &verify)
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn wake_request_and_refusal() {
        let mut buf = Vec::new();
        request(&mut buf, "test-secret", "test-vm").unwrap();
        let s = String::from_utf8(buf).unwrap();
        let (head, body) = s.split_once("\r\n\r\n").unwrap();
        assert!(head.starts_with("POST /vm/wake HTTP/1.1\r\nHost: api.muse.ai\r\n"));
        assert!(head.contains("Authorization: Bearer test-secret\r\n"));
        assert!(head.contains("X-API-Version: 1.0.0\r\n"));
        assert!(head.contains(&format!("Content-Length: {}\r\n", body.len())));
        assert_eq!(body, r#"{"vm_id":"test-vm"}"#);
        assert!(request(Vec::new(), "bad\r\ntoken", "test-vm").is_err());
        for code in [401, 403, 404] {
            let r: R<()> = recover(
                |d| {
                    assert_eq!(d, 0);
                    Err("service_unreachable")
                },
                || decision(code).1,
            );
            assert_eq!(r, Err("wake_not_available"));
        }
    }
    #[test]
    fn only_upgrade_errors_resume_once() {
        let mut delays = vec![];
        let mut wakes = 0;
        let r = recover(
            |d| {
                delays.push(d);
                if d == 4 {
                    Ok(1)
                } else {
                    Err("service_unreachable")
                }
            },
            || {
                wakes += 1;
                Ok(())
            },
        );
        assert_eq!(r, Ok(1));
        assert_eq!(delays, [0, 2, 4]);
        assert_eq!(wakes, 1);
        for e in [
            "voice_not_admitted",
            "quota_or_rate_limit",
            "upgrade_failed",
            "owner_changed",
        ] {
            let r: R<()> = recover(|_| Err(e), || panic!());
            assert_eq!(r, Err(e));
        }
    }
    #[test]
    fn failed_wake_never_retries() {
        let mut attempts = 0;
        let r: R<()> = recover(
            |_| {
                attempts += 1;
                Err("service_unreachable")
            },
            || decision(429).1,
        );
        assert_eq!(r, Err("wake_limited"));
        assert_eq!(attempts, 1);
        assert!(decision(404).0 >= 600);
        assert!(decision(503).0 >= 3600);
        assert_eq!(decision(200).1, Ok(()));
        assert!(decision(302).1.is_err());
        assert_eq!(status(&b"HTTP/1.1 204 No Content\r\n\r\n"[..]), Ok(204));
        assert!(status(&b"HTTP/1.1 200 OK\r\n"[..]).is_err());
    }
}
