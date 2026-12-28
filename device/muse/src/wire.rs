//! Muse Link 的语音通道。用 snow 和 rustls，禁用设备注册和远程命令。
//! 消息字段见上游 linux/src/musegadget/noise/{envelope,framing,transport}.py。
use super::*;
use prost::Message as Proto;
use std::collections::HashMap;
use std::io::ErrorKind;
use tungstenite::{
    client::{client_with_config, IntoClientRequest},
    protocol::WebSocketConfig,
    Message, WebSocket,
};

#[derive(Clone, PartialEq, Proto)]
struct Packet {
    #[prost(int64, tag = "1")]
    id: i64,
    #[prost(uint32, tag = "2")]
    index: u32,
    #[prost(uint32, tag = "3")]
    count: u32,
    #[prost(bytes = "vec", tag = "4")]
    data: Vec<u8>,
}
#[derive(Clone, PartialEq, Proto)]
struct Outgoing {
    // 字段 1 省略，使用默认服务。
    #[prost(bytes = "vec", tag = "2")]
    payload: Vec<u8>,
}
#[derive(Clone, PartialEq, Proto)]
struct Incoming {
    #[prost(bytes = "vec", tag = "1")]
    payload: Vec<u8>,
}
#[derive(Clone, PartialEq, Proto)]
struct Header {
    #[prost(string, tag = "1")]
    key: String,
    #[prost(string, tag = "2")]
    value: String,
}
#[derive(Clone, PartialEq, Proto)]
struct Request {
    #[prost(string, tag = "1")]
    verb: String,
    #[prost(string, tag = "2")]
    path: String,
    #[prost(message, repeated, tag = "3")]
    headers: Vec<Header>,
    #[prost(bytes = "vec", tag = "4")]
    body: Vec<u8>,
    #[prost(bool, tag = "5")]
    end: bool,
}
#[derive(Clone, PartialEq, Proto)]
pub struct Response {
    #[prost(int32, tag = "1")]
    pub status: i32,
    #[prost(bytes = "vec", tag = "3")]
    pub body: Vec<u8>,
    #[prost(bool, tag = "4")]
    pub end: bool,
}
#[derive(Clone, PartialEq, Proto)]
struct Chunk {
    #[prost(bytes = "vec", tag = "1")]
    data: Vec<u8>,
    #[prost(bool, tag = "2")]
    end: bool,
}
#[derive(Clone, PartialEq, Proto)]
struct Frame {
    #[prost(int64, tag = "1")]
    id: i64,
    #[prost(message, optional, tag = "2")]
    request: Option<Request>,
    #[prost(message, optional, tag = "3")]
    response: Option<Response>,
    #[prost(message, optional, tag = "4")]
    chunk: Option<Chunk>,
    #[prost(bytes = "vec", optional, tag = "5")]
    reset: Option<Vec<u8>>,
}
pub struct Input {
    pub id: i64,
    pub status: Option<i32>,
    pub data: Vec<u8>,
    pub end: bool,
}
type Segments = HashMap<i64, (u32, u32, Vec<u8>)>;
#[derive(Default)]
struct Decoder {
    partial: Segments,
}
impl Decoder {
    fn feed(&mut self, raw: &[u8]) -> R<Option<Input>> {
        let p = Packet::decode(raw).map_err(|_| "packet")?;
        if p.count == 0 || p.count > 16 || p.index >= p.count || p.data.len() > 65489 {
            return Err("parts");
        }
        let all = if p.count == 1 {
            p.data
        } else {
            if p.index == 0 {
                if self.partial.len() >= 3 || self.partial.contains_key(&p.id) {
                    return Err("overlap");
                }
                self.partial.insert(p.id, (p.count, 0, Vec::new()));
            }
            let x = self.partial.get_mut(&p.id).ok_or("missing_part")?;
            if x.0 != p.count || x.1 != p.index || x.2.len() + p.data.len() > 524288 {
                return Err("part_limit");
            }
            x.2.extend(p.data);
            x.1 += 1;
            if x.1 < x.0 {
                return Ok(None);
            }
            self.partial.remove(&p.id).ok_or("missing")?.2
        };
        let msg = Incoming::decode(all.as_slice()).map_err(|_| "response")?;
        let f = Frame::decode(msg.payload.as_slice()).map_err(|_| "frame")?;
        if f.request.is_some() || f.reset.is_some() || !matches!(f.id, 1 | 2) {
            return Err("stream_reset");
        }
        match (f.response, f.chunk) {
            (Some(r), None) => Ok(Some(Input {
                id: f.id,
                status: Some(r.status),
                data: r.body,
                end: r.end,
            })),
            (None, Some(c)) => Ok(Some(Input {
                id: f.id,
                status: None,
                data: c.data,
                end: c.end,
            })),
            _ => Err("bad_frame"),
        }
    }
}
pub fn random<const N: usize>() -> R<[u8; N]> {
    let mut b = [0u8; N];
    File::open("/dev/urandom")
        .and_then(|mut f| f.read_exact(&mut b))
        .map_err(|_| "rng")?;
    Ok(b)
}
pub fn uuid() -> R<String> {
    let mut b = random::<16>()?;
    b[6] = b[6] & 15 | 64;
    b[8] = b[8] & 63 | 128;
    let s = format!("{:032x}", u128::from_be_bytes(b));
    Ok(format!(
        "{}-{}-{}-{}-{}",
        &s[..8],
        &s[8..12],
        &s[12..16],
        &s[16..20],
        &s[20..]
    ))
}
pub struct Wire<S: Read + Write> {
    ws: WebSocket<S>,
    transport: snow::TransportState,
    decoder: Decoder,
    serial: i64,
}
pub trait Channel {
    fn open(&mut self, call: &str) -> R<()>;
    fn event(&mut self, event: Value) -> R<()>;
    fn poll(&mut self) -> R<Option<Input>>;
    fn finish(&mut self, body: Value) -> R<()>;
    fn close(&mut self);
}
impl<S: Read + Write> Wire<S> {
    pub fn handshake(mut ws: WebSocket<S>) -> R<Self> {
        let builder = snow::Builder::new(
            "Noise_XX_25519_AESGCM_SHA256"
                .parse()
                .map_err(|_| "protocol")?,
        );
        let kp = builder.generate_keypair().map_err(|_| "identity")?;
        let mut hs = builder
            .local_private_key(&kp.private)
            .map_err(|_| "ephemeral")?
            .build_initiator()
            .map_err(|_| "start_noise")?;
        let mut tmp = vec![0; 65535];
        let n = hs.write_message(&[], &mut tmp).map_err(|_| "hello")?;
        ws.send(Message::Binary(tmp[..n].to_vec()))
            .map_err(|_| "handshake_send")?;
        let msg = match ws.read().map_err(|_| "handshake_read")? {
            Message::Binary(b) => b,
            _ => return Err("handshake_type"),
        };
        hs.read_message(&msg, &mut tmp)
            .map_err(|_| "handshake_response")?;
        let n = hs
            .write_message(&[], &mut tmp)
            .map_err(|_| "handshake_commit")?;
        ws.send(Message::Binary(tmp[..n].to_vec()))
            .map_err(|_| "handshake_write")?;
        let transport = hs
            .into_transport_mode()
            .map_err(|_| "handshake_incomplete")?;
        Ok(Self {
            ws,
            transport,
            decoder: Decoder::default(),
            serial: i64::from_be_bytes(random()?),
        })
    }
    fn send(&mut self, frame: Frame) -> R<()> {
        let p = Outgoing {
            payload: frame.encode_to_vec(),
        }
        .encode_to_vec();
        if p.len() > 65489 {
            return Err("send_limit");
        }
        self.serial = self.serial.wrapping_add(1);
        let packet = Packet {
            id: self.serial,
            index: 0,
            count: 1,
            data: p,
        }
        .encode_to_vec();
        let mut encrypted = vec![0; packet.len() + 16];
        let n = self
            .transport
            .write_message(&packet, &mut encrypted)
            .map_err(|_| "encrypt")?;
        encrypted.truncate(n);
        self.ws.send(Message::Binary(encrypted)).map_err(|_| "send")
    }
    fn request(&mut self, id: i64, path: String, ct: &str, body: Vec<u8>, end: bool) -> R<()> {
        let req = Request {
            verb: "POST".into(),
            path,
            body,
            end,
            headers: vec![Header {
                key: "Content-Type".into(),
                value: ct.into(),
            }],
        };
        self.send(Frame {
            id,
            request: Some(req),
            ..Default::default()
        })
    }
    fn chunk(&mut self, data: Vec<u8>, end: bool) -> R<()> {
        self.send(Frame {
            id: 1,
            chunk: Some(Chunk { data, end }),
            ..Default::default()
        })
    }
}
impl<S: Read + Write> Channel for Wire<S> {
    fn open(&mut self, call: &str) -> R<()> {
        self.request(
            1,
            format!("/voice/realtime?call_id={call}"),
            "application/x-ndjson; charset=utf-8",
            vec![],
            false,
        )
    }
    fn event(&mut self, event: Value) -> R<()> {
        let mut bytes = event.to_string().into_bytes();
        bytes.push(b'\n');
        self.chunk(bytes, false)
    }
    fn poll(&mut self) -> R<Option<Input>> {
        let msg = match self.ws.read() {
            Ok(Message::Binary(b)) => b,
            Ok(Message::Ping(_)) => {
                self.ws.flush().map_err(|_| "pong")?;
                return Ok(None);
            }
            Ok(Message::Pong(_)) => return Ok(None),
            Err(tungstenite::Error::Io(e))
                if matches!(
                    e.kind(),
                    ErrorKind::WouldBlock | ErrorKind::TimedOut | ErrorKind::Interrupted
                ) =>
            {
                return Ok(None)
            }
            _ => return Err("ws_ended"),
        };
        if msg.len() > 65535 || msg.len() < 16 {
            return Err("message_size");
        }
        let mut buf = vec![0; msg.len()];
        let n = self
            .transport
            .read_message(&msg, &mut buf)
            .map_err(|_| "decrypt")?;
        self.decoder.feed(&buf[..n])
    }
    fn finish(&mut self, body: Value) -> R<()> {
        self.request(
            2,
            "/voice/end-call".into(),
            "application/json",
            body.to_string().into_bytes(),
            true,
        )?;
        let end = Instant::now() + Duration::from_secs(7);
        let mut bytes = Vec::new();
        let mut ok = false;
        while Instant::now() < end {
            let Some(input) = self.poll()? else { continue };
            if input.id != 2 {
                continue;
            }
            if let Some(status) = input.status {
                ok = (200..300).contains(&status)
            }
            if !ok || bytes.len() + input.data.len() > 65536 {
                return Err("end_http");
            }
            bytes.extend(input.data);
            if input.end {
                let reply: Value = serde_json::from_slice(&bytes).map_err(|_| "end_json")?;
                if reply["ok"] != true || reply["result"]["ok"] != true {
                    return Err("end_refused");
                }
                let _ = self.chunk(Vec::new(), true);
                return Ok(());
            }
        }
        Err("end_timeout")
    }
    fn close(&mut self) {
        let _ = self.ws.close(None);
    }
}
pub fn start(session: &Session) -> R<Wire<Secure>> {
    if !session.owned() {
        return Err("owner_changed");
    }
    let socket = tls(EDGE)?;
    let url = format!(
        "wss://{EDGE}/v1/noise?vm_id={}&app_id=hatch-web",
        session.id
    );
    let mut req = url.into_client_request().map_err(|_| "ws_url")?;
    req.headers_mut().insert(
        "Authorization",
        format!("Bearer {}", bearer(&session.token)?)
            .parse()
            .map_err(|_| "token_header")?,
    );
    req.headers_mut().insert(
        "User-Agent",
        "musegadget/0.1.0 (Linux LX06)"
            .parse()
            .map_err(|_| "agent")?,
    );
    let cfg = WebSocketConfig {
        max_message_size: Some(131072),
        max_frame_size: Some(131072),
        ..Default::default()
    };
    let (ws, _) = client_with_config(req, socket, Some(cfg)).map_err(|e| match e {
        tungstenite::HandshakeError::Failure(tungstenite::Error::Http(r)) => {
            match r.status().as_u16() {
                401 | 403 => "voice_not_admitted",
                402 | 429 => "quota_or_rate_limit",
                status @ 502..=504 => {
                    println!("EDGE_HTTP={status}");
                    "service_unreachable"
                }
                _ => "upgrade_refused",
            }
        }
        _ => "upgrade_failed",
    })?;
    let link = Wire::handshake(ws)?;
    link.ws
        .get_ref()
        .sock
        .set_read_timeout(Some(Duration::from_millis(10)))
        .map_err(|_| "receive_timeout")?;
    Ok(link)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader};
    use std::process::{Command, Stdio};
    #[test]
    fn official_sdk_round_trip() {
        let mut child =
            Command::new(std::env::var("MUSE_TEST_PYTHON").unwrap_or_else(|_| "python3".into()))
                .arg("testwire.py")
                .stdout(Stdio::piped())
                .spawn()
                .unwrap();
        let mut line = String::new();
        BufReader::new(child.stdout.take().unwrap())
            .read_line(&mut line)
            .unwrap();
        let addr = ("127.0.0.1", line.trim().parse::<u16>().unwrap());
        let sock = TcpStream::connect(addr).unwrap();
        sock.set_read_timeout(Some(Duration::from_secs(4))).unwrap();
        let ws = tungstenite::client("ws://127.0.0.1/test", sock).unwrap().0;
        let mut w = Wire::handshake(ws).unwrap();
        let id = uuid().unwrap();
        w.open(&id).unwrap();
        w.event(serde_json::json!({"type":"hatch.voice.call.start","call_id":id}))
            .unwrap();
        w.event(serde_json::json!({"type":"hatch.voice.capability.offer"}))
            .unwrap();
        let mut data = Vec::new();
        use base64::Engine;
        let packet = base64::engine::general_purpose::STANDARD.encode([0u8; 1920]);
        let mut sent = false;
        let deadline = Instant::now() + Duration::from_secs(7);
        while Instant::now() < deadline {
            let Some(input) = w.poll().unwrap() else {
                continue;
            };
            if let Some(code) = input.status {
                assert_eq!(code, 200)
            }
            data.extend(input.data);
            if data.ends_with(b"\n") {
                let event: Value = serde_json::from_slice(&data).unwrap();
                data.clear();
                if event["type"] == "hatch.voice.session" {
                    assert_eq!(event["call_id"], id);
                    for _ in 0..2 {
                        w.event(
                            serde_json::json!({"type":"input_audio_buffer.append","audio":packet}),
                        )
                        .unwrap();
                    }
                }
                if event["type"] == "continuous_audio_video.delta" {
                    let pcm = base64::engine::general_purpose::STANDARD
                        .decode(event["audio_delta"]["audio_frames"].as_str().unwrap())
                        .unwrap();
                    assert_eq!(pcm.len(), 71000);
                    sent = true;
                }
                if event["type"] == "response.done" {
                    break;
                }
            }
        }
        assert!(sent);
        w.finish(serde_json::json!({"call_id":id})).unwrap();
        w.close();
        assert!(child.wait().unwrap().success())
    }
}
#[cfg(test)]
#[test]
fn end_to_end_simulated_voice() {
    use std::io::{BufRead, BufReader};
    use std::process::{Command, Stdio};
    #[derive(Default)]
    struct Sim {
        mic: bool,
        started: bool,
        played: bool,
    }
    impl voice::Audio for Sim {
        fn valid(&self) -> R<()> {
            Ok(())
        }
        fn listen(&mut self) -> R<()> {
            assert!(!self.started);
            self.mic = true;
            self.started = true;
            Ok(())
        }
        fn next(&mut self) -> R<Option<[u8; voice::FRAME]>> {
            assert!(self.mic);
            Ok(Some([1; 1920]))
        }
        fn silence(&mut self) {
            self.mic = false
        }
        fn playback(&mut self, data: &[u8]) -> R<()> {
            assert!(!self.mic);
            assert_eq!(data.len(), 71000);
            self.played = true;
            Ok(())
        }
    }
    let mut child =
        Command::new(std::env::var("MUSE_TEST_PYTHON").unwrap_or_else(|_| "python3".into()))
            .arg("testwire.py")
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let sock = TcpStream::connect(("127.0.0.1", line.trim().parse::<u16>().unwrap())).unwrap();
    sock.set_read_timeout(Some(Duration::from_secs(4))).unwrap();
    let ws = tungstenite::client("ws://127.0.0.1/test", sock).unwrap().0;
    let mut w = Wire::handshake(ws).unwrap();
    w.ws.get_ref()
        .set_read_timeout(Some(Duration::from_millis(10)))
        .unwrap();
    let mut sim = Sim::default();
    voice::run(&mut w, &mut sim, "gadget-000001").unwrap();
    assert!(sim.started && sim.played && !sim.mic);
    assert!(child.wait().unwrap().success())
}
