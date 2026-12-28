//! 固定服务端与 CA。测试构建只接受本机预先连接的 Unix 套接字。
use crate::R;
use rustls::{
    pki_types::{pem::PemObject, CertificateDer, ServerName},
    ClientConfig, ClientConnection, RootCertStore, StreamOwned,
};
use serde_json::Value;
#[cfg(not(feature = "sim"))]
use std::net::{TcpStream, ToSocketAddrs};
use std::{
    io::{Read, Write},
    sync::Arc,
    time::{Duration, Instant},
};

pub(crate) const API: &str = "api.muse.ai";
pub(crate) const EDGE: &str = "hatch.metaaivm.com";
type Secure = StreamOwned<ClientConnection, Transport>;

#[cfg(not(feature = "sim"))]
type Transport = TcpStream;
#[cfg(feature = "sim")]
type Transport = std::os::unix::net::UnixStream;
#[cfg(not(feature = "sim"))]
fn dial(host: &'static str, port: u16) -> R<Transport> {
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

    Ok(tcp)
}

#[cfg(feature = "sim")]
fn dial(_: &str, _: u16) -> R<Transport> {
    use std::os::fd::FromRawFd;
    use std::sync::atomic::{AtomicUsize, Ordering};
    static N: AtomicUsize = AtomicUsize::new(0);
    let i = N.fetch_add(1, Ordering::SeqCst);
    if std::env::var("OFFLINE_SIM").is_ok() && i == 1 {
        return Err("offline");
    }
    let fd = std::env::var(format!("TLS{i}"))
        .map_err(|_| "mock")?
        .parse()
        .map_err(|_| "fd")?;
    // 测试进程按顺序传递每个独占的套接字描述符，每个描述符只接管一次。
    Ok(unsafe { Transport::from_raw_fd(fd) })
}

pub(crate) fn online() -> bool {
    dial(API, 443).is_ok()
}

fn tls() -> R<Secure> {
    #[cfg(not(feature = "sim"))]
    let host = API;
    #[cfg(feature = "sim")]
    let host = "pairing.test";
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

    Ok(StreamOwned::new(client, dial(host, 443)?))
}

pub(crate) fn fetch(token: Option<&str>) -> R<Value> {
    let mut conn = tls()?;
    let extra = zeroize::Zeroizing::new(match token {
        None => String::new(),
        Some(t) => format!("Authorization: Bearer {}\r\n", bearer(t)?),
    });
    write!(
        conn,
        "GET /fetch_vms HTTP/1.0\r\nHost: {API}\r\n{}\
        X-API-Version: 1.0.0\r\nUser-Agent: musegadget/0.1.0 (Linux LX06)\r\n\
        Accept-Encoding: identity\r\nConnection: close\r\n\r\n",
        extra.as_str()
    )
    .map_err(|_| "request")?;
    response(conn)
}

pub(crate) fn text<'a>(v: &'a Value, k: &str) -> R<&'a str> {
    v.get(k)
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
        .ok_or("field")
}

pub(crate) fn bearer(s: &str) -> R<&str> {
    if (1..=8192).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_graphic()) {
        Ok(s)
    } else {
        Err("bad_authorization")
    }
}

fn response(mut conn: Secure) -> R<Value> {
    conn.flush().map_err(|_| "api_flush")?;
    let mut all = zeroize::Zeroizing::new(Vec::new());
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
    let body = &all[body_at.ok_or("api_empty")?..];
    if body.is_empty() || body.len() > 131072 {
        return Err("api_length");
    }
    serde_json::from_slice(body).map_err(|_| "api_json")
}
