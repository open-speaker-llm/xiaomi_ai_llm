//! LX06 专用语音客户端。配对文件仅在音箱上读取。输出限于固定状态和计数。
use rustls::{
    pki_types::{pem::PemObject, CertificateDer, ServerName},
    ClientConfig, ClientConnection, RootCertStore, StreamOwned,
};
use serde_json::Value;
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    net::{TcpStream, ToSocketAddrs},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
    sync::Arc,
    time::{Duration, Instant},
};
type R<T> = Result<T, &'static str>;
const ROOT: &str = "/data/lx06-muse";
const API: &str = "api.muse.ai";
const EDGE: &str = "hatch.metaaivm.com";
type Secure = StreamOwned<ClientConnection, TcpStream>;
fn read_private(name: &str) -> R<Vec<u8>> {
    let parent = fs::symlink_metadata(ROOT).map_err(|_| "state_dir")?;
    if !parent.is_dir() || parent.uid() != 0 || parent.mode() & 0o077 != 0 {
        return Err("state_mode");
    }
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(Path::new(ROOT).join(name))
        .map_err(|_| "no_state")?;
    let m = f.metadata().map_err(|_| "state_info")?;
    if !m.is_file()
        || m.nlink() != 1
        || m.uid() != 0
        || m.mode() & 0o077 != 0
        || !(1..=32768).contains(&m.len())
    {
        return Err("bad_state");
    }
    let mut buf = Vec::new();
    f.take(32769)
        .read_to_end(&mut buf)
        .map_err(|_| "read_state")?;
    if buf.len() != m.len() as usize {
        return Err("state_changed");
    }
    Ok(buf)
}
fn tls(host: &'static str) -> R<Secure> {
    if ![API, EDGE].contains(&host) {
        return Err("origin");
    }
    secure_connection(host, 443)
}
fn secure_connection(host: &'static str, port: u16) -> R<Secure> {
    let mut roots = RootCertStore::empty();
    let certs = CertificateDer::pem_slice_iter(include_bytes!(env!("MUSE_CA_PEM")))
        .collect::<Result<Vec<_>, _>>()
        .map_err(|_| "ca_parse")?;
    if roots.add_parsable_certificates(certs).0 < 60 {
        return Err("ca_incomplete");
    }
    let cfg = ClientConfig::builder()
        .with_root_certificates(roots)
        .with_no_client_auth();
    let name = ServerName::try_from(host).map_err(|_| "server_name")?;
    let client = ClientConnection::new(Arc::new(cfg), name).map_err(|_| "tls_new")?;
    let mut addresses = (host, port)
        .to_socket_addrs()
        .map_err(|_| "dns")?
        .collect::<Vec<_>>();
    addresses.sort_by_key(|addr| addr.is_ipv6());
    let tcp = addresses
        .iter()
        .take(4)
        .find_map(|addr| TcpStream::connect_timeout(addr, Duration::from_secs(4)).ok())
        .ok_or("connect")?;
    tcp.set_read_timeout(Some(Duration::from_secs(9)))
        .map_err(|_| "read_limit")?;
    tcp.set_write_timeout(Some(Duration::from_secs(5)))
        .map_err(|_| "write_limit")?;
    tcp.set_nodelay(true).map_err(|_| "nodelay")?;
    Ok(StreamOwned::new(client, tcp))
}
fn text<'a>(v: &'a Value, k: &str) -> R<&'a str> {
    v.get(k)
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .ok_or("field")
}
fn bearer(s: &str) -> R<&str> {
    if (1..=8192).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_graphic()) {
        Ok(s)
    } else {
        Err("bad_authorization")
    }
}
fn get(token: &str) -> R<Value> {
    let mut conn = tls(API)?;
    write!(&mut conn,"GET /fetch_vms HTTP/1.0\r\nHost: {API}\r\nAuthorization: Bearer {}\r\nX-API-Version: 1.0.0\r\nUser-Agent: musegadget/0.1.0 (Linux LX06)\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n",bearer(token)?).map_err(|_|"api_tls_or_send")?;
    response(conn)
}
fn response(mut conn: Secure) -> R<Value> {
    conn.flush().map_err(|_| "api_flush")?;
    let mut all = Vec::new();
    let mut buf = [0; 4096];
    let start = Instant::now();
    let mut end = None;
    let mut body_at = None;
    while all.len() < 160 * 1024 && start.elapsed() < Duration::from_secs(17) {
        match conn.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => all.extend_from_slice(&buf[..n]),
            Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof && end == Some(all.len()) => {
                break
            }
            Err(_) => return Err("api_read"),
        }
        if body_at.is_none() {
            let mut h = [httparse::EMPTY_HEADER; 100];
            let mut r = httparse::Response::new(&mut h);
            if let httparse::Status::Complete(i) = r.parse(&all).map_err(|_| "api_headers")? {
                if i > 32768 {
                    return Err("api_oversize");
                }
                match r.code {
                    Some(200) => (),
                    Some(401) => return Err("access_expired"),
                    Some(403) => return Err("reauthorize"),
                    Some(402 | 429) => return Err("quota_or_rate_limit"),
                    _ => return Err("api_status"),
                }
                for h in r.headers.iter() {
                    if h.name.eq_ignore_ascii_case("transfer-encoding")
                        || h.name.eq_ignore_ascii_case("content-encoding")
                    {
                        return Err("api_encoding");
                    }
                    if h.name.eq_ignore_ascii_case("content-length") {
                        if end.is_some() {
                            return Err("api_length");
                        }
                        let n = std::str::from_utf8(h.value)
                            .ok()
                            .and_then(|x| x.parse::<usize>().ok())
                            .filter(|n| *n <= 131072)
                            .ok_or("api_length")?;
                        end = Some(i + n);
                    }
                }
                body_at = Some(i);
            }
        }
        if end.is_some_and(|e| all.len() >= e) {
            break;
        }
    }
    if end.is_some_and(|e| e != all.len())
        || all.len() >= 160 * 1024
        || start.elapsed() >= Duration::from_secs(17)
    {
        return Err("api_incomplete");
    }
    serde_json::from_slice(&all[body_at.ok_or("api_empty")?..]).map_err(|_| "api_json")
}
struct Session {
    node: String,
    id: String,
    token: String,
    owner: String,
}
fn vmid(vm: &Value) -> Option<&str> {
    vm["vm_id"]
        .as_str()
        .filter(|s| !s.is_empty())
        .or_else(|| {
            let url = vm["vm_ws_url"].as_str().or_else(|| vm["vm_url"].as_str())?;
            url.strip_prefix("wss://")?.split_once('.').map(|p| p.0)
        })
        .filter(|s| {
            !s.is_empty()
                && s.len() <= 64
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
        })
}
fn select(list: &Value, pref: Option<&str>) -> R<(String, String, &'static str)> {
    if !list["error_title"].is_null() && list["error_title"] != "" {
        return Err("account_error");
    }
    let vms = list["vm_list"].as_array().ok_or("no_services")?;
    let choices = vms
        .iter()
        .filter(|v| {
            vmid(v).is_some()
                && v["vm_auth_token"].is_string()
                && (v["vm_ws_url"].is_string() || v["vm_url"].is_string())
        })
        .collect::<Vec<_>>();
    let matched = choices
        .iter()
        .filter(|v| pref.is_none() || vmid(v) == pref)
        .collect::<Vec<_>>();
    if matched.len() != 1 {
        return Err("no_unique_match");
    }
    let v = matched[0];
    // 状态可能滞后，只用于诊断和等待灯，不能据此跳过连接或授权收音。
    let state = vm_status(v);
    println!("VM_STATUS={state}");
    Ok((
        vmid(v).ok_or("service_id")?.to_string(),
        bearer(text(v, "vm_auth_token")?)?.to_string(),
        state,
    ))
}
fn vm_status(vm: &Value) -> &'static str {
    match vm["vm_state"].as_str() {
        Some("SUSPENDED") => "SUSPENDED",
        Some("RUNNING") => "RUNNING",
        Some("ACTIVE") => "ACTIVE",
        Some("READY") => "READY",
        Some("STARTING") => "STARTING",
        Some(_) => "OTHER",
        None => "UNKNOWN",
    }
}
#[test]
fn vm_status_is_only_a_fixed_label() {
    assert_eq!(
        vm_status(&serde_json::json!({"vm_state":"SUSPENDED"})),
        "SUSPENDED"
    );
    assert_eq!(
        vm_status(&serde_json::json!({"vm_state":"untrusted\nvalue"})),
        "OTHER"
    );
    assert_eq!(vm_status(&serde_json::json!({})), "UNKNOWN");
}
fn records() -> R<Value> {
    if Path::new(ROOT)
        .join("rejected.json")
        .try_exists()
        .unwrap_or(true)
    {
        return Err("revoked");
    }
    let saved: Value =
        serde_json::from_slice(&read_private("pairing.json")?).map_err(|_| "pairing_json")?;
    let identity: Value =
        serde_json::from_slice(&read_private("identity.json")?).map_err(|_| "identity_json")?;
    let mac = text(&identity, "mac")?.replace(':', "");
    if mac.len() != 12
        || !mac.bytes().all(|b| b.is_ascii_hexdigit())
        || text(&saved, "node_id")? != format!("gadget-{}", &mac[6..])
        || saved["token_type"] != "device"
    {
        return Err("wrong_device");
    }
    if !["", "https://api.muse.ai"].contains(&saved["api_url_v2"].as_str().ok_or("api_url")?)
        || !["", EDGE].contains(&saved["noise_host"].as_str().ok_or("edge_host")?)
    {
        return Err("wrong_host");
    }
    Ok(saved)
}
mod rotation;
fn lookup(can_refresh: bool) -> R<Session> {
    lookup_with_status(can_refresh).map(|(session, _)| session)
}
fn lookup_with_status(can_refresh: bool) -> R<(Session, &'static str)> {
    let mut saved = records()?;
    let list = match get(text(&saved, "access_token")?) {
        Err("access_expired") if can_refresh => {
            saved = rotation::refresh(&saved)?;
            get(text(&saved, "access_token")?)?
        }
        other => other?,
    };
    let (id, token, state) = select(&list, saved["preferred_vm_id"].as_str())?;
    let session = Session {
        node: text(&saved, "node_id")?.to_string(),
        owner: text(&saved, "pairing_id")?.to_string(),
        id,
        token,
    };
    println!("DEVICE_AUTH_OK UNIQUE_SERVICE_OK");
    Ok((session, state))
}
fn main() {
    std::panic::set_hook(Box::new(|_| eprintln!("STOP internal")));
    unsafe {
        libc::umask(0o077);
        libc::setrlimit(
            libc::RLIMIT_CORE,
            &libc::rlimit {
                rlim_cur: 0,
                rlim_max: 0,
            },
        );
        #[cfg(target_os = "linux")]
        libc::prctl(libc::PR_SET_DUMPABLE, 0, 0, 0, 0);
    }
    let result = match std::env::args().nth(1).as_deref() {
        Some("check") => lookup(false).map(|_| ()),
        Some("cue-test") => exclusive().and_then(|_lock| speaker::cue_test()),
        Some("check-link") => check_link(),
        Some("inspect") => speaker::inspect().and_then(|_| speaker::simulate_resampling()),
        #[cfg(not(feature = "voice-only"))]
        Some("wait-once") => one_call(),
        _ => Err("mode"),
    };
    if let Err(code) = result {
        eprintln!("STOP {code}");
        std::process::exit(2)
    }
}

mod wire;
impl Session {
    fn owned(&self) -> bool {
        records().is_ok_and(|v| v["pairing_id"] == self.owner && v["node_id"] == self.node)
    }
}
mod resume;
mod speaker;
mod voice;
fn exclusive() -> R<File> {
    let lock = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
        .open(ROOT)
        .map_err(|_| "directory")?;
    use std::os::fd::AsRawFd;
    if unsafe { libc::flock(lock.as_raw_fd(), libc::LOCK_NB | libc::LOCK_EX) } != 0 {
        return Err("already_armed");
    }
    speaker::signals();
    Ok(lock)
}
fn check_link() -> R<()> {
    use wire::Channel;
    let _lock = exclusive()?;
    speaker::inspect()?;
    let session = lookup(false)?;
    let mut connection = resume::connect(&session)?;
    connection.close();
    println!("TRANSPORT_AUTH_OK NO_CALL");
    Ok(())
}
#[cfg(not(feature = "voice-only"))]
fn one_call() -> R<()> {
    let _lock = exclusive()?;
    speaker::wait()?;
    let pressed = Instant::now();
    let session = lookup(true)?;
    speaker::inspect()?;
    let mut connection = resume::connect(&session)?;
    if pressed.elapsed() > Duration::from_secs(30) {
        return Err("trigger_expired");
    }
    let mut local = speaker::Speaker::acquire(&session)?;
    voice::run(&mut connection, &mut local, &session.node)
}

#[cfg(test)]
mod simulation;
