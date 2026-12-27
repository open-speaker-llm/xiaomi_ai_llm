mod duplex;
mod lx06;
mod protocol;

use protocol::{Event, FRAME};
use std::{
    collections::VecDeque,
    env,
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    net::{TcpStream, ToSocketAddrs},
    os::unix::{
        fs::{MetadataExt, OpenOptionsExt},
        io::AsRawFd,
    },
    process::{Child, Command, Stdio},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use tungstenite::{
    client::IntoClientRequest, protocol::WebSocketConfig, Error, Message, WebSocket,
};

type Result<T> = std::result::Result<T, &'static str>;
const MS: Duration = Duration::from_millis(1);
const PERIOD: Duration = Duration::from_millis(20);
const SECOND: Duration = Duration::from_secs(1);
const LIMIT: usize = 256 * 1024;
static STOP: AtomicBool = AtomicBool::new(false);
extern "C" fn stop(_: libc::c_int) {
    STOP.store(true, Ordering::Relaxed);
}

fn secret(path: &str) -> Result<String> {
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(|_| "cannot open key")?;
    let m = f.metadata().map_err(|_| "key metadata")?;
    if !m.is_file()
        || m.uid() != unsafe { libc::geteuid() }
        || m.mode() & 0o077 != 0
        || m.nlink() != 1
    {
        return Err("key must be a private, owned regular file (chmod 600)");
    }
    let mut s = String::new();
    f.take(1025)
        .read_to_string(&mut s)
        .map_err(|_| "cannot read key")?;
    let key = s.trim_end_matches(['\r', '\n']);
    if s.len() > 1024 || key.is_empty() || !key.bytes().all(|v| v.is_ascii_graphic()) {
        return Err("invalid key file");
    }
    Ok(key.to_owned())
}

fn connect(key: &str) -> Result<WebSocket<tungstenite::stream::MaybeTlsStream<TcpStream>>> {
    let mut req = protocol::URL.into_client_request().map_err(|_| "request")?;
    let mut header = tungstenite::http::HeaderValue::from_str(key).map_err(|_| "key format")?;
    header.set_sensitive(true);
    req.headers_mut().insert("X-Api-Key", header);
    let host = req.uri().host().ok_or("no host")?;
    let tcp = (host, 443)
        .to_socket_addrs()
        .map_err(|_| "DNS")?
        .take(4)
        .find_map(|a| TcpStream::connect_timeout(&a, 3 * SECOND).ok())
        .ok_or("connect failed")?;
    tcp.set_nodelay(true).map_err(|_| "socket")?;
    tcp.set_read_timeout(Some(6 * SECOND))
        .map_err(|_| "socket")?;
    tcp.set_write_timeout(Some(3 * SECOND))
        .map_err(|_| "socket")?;
    let control = tcp.try_clone().map_err(|_| "socket")?;
    // No HTTP redirects. Never forward a key to another host.
    let cfg = WebSocketConfig {
        max_message_size: Some(LIMIT),
        max_frame_size: Some(LIMIT),
        ..Default::default()
    };
    let (ws, _) = tungstenite::client_tls_with_config(req, tcp, Some(cfg), None).map_err(|e| {
        if let tungstenite::HandshakeError::Failure(Error::Http(r)) = e {
            eprintln!("DOUBAO_HTTP {}", r.status().as_u16());
        }
        "TLS/WebSocket handshake failed"
    })?;
    control
        .set_read_timeout(Some(4 * MS))
        .map_err(|_| "socket timeout")?;
    Ok(ws)
}

enum Source {
    Pcm(File),
    Speaker(Option<lx06::Capture>),
}
enum Conversation {
    Once,
    Chat,
    #[cfg(test)]
    Replay(VecDeque<File>),
}

impl Source {
    fn start(&mut self, chat: bool) -> Result<()> {
        if let Self::Speaker(c) = self {
            *c = Some(lx06::Capture::start(chat)?);
        }
        Ok(())
    }
    fn release(&mut self) {
        if let Self::Speaker(c) = self {
            c.take();
        }
    }
    fn check(&self) -> Result<()> {
        if STOP.load(Ordering::Relaxed) {
            return Err("stopped");
        }
        if let Self::Speaker(Some(c)) = self {
            c.check()?;
        }
        Ok(())
    }
    fn read(&mut self, b: &mut [u8; 1921]) -> Result<Option<usize>> {
        match self {
            Self::Pcm(f) => match f.read(&mut b[..1920]) {
                Ok(n) => Ok(Some(n)),
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => Ok(None),
                _ => Err("read PCM"),
            },
            Self::Speaker(Some(c)) => c.read(b),
            _ => Err("not listening"),
        }
    }
}

fn nonblocking(fd: i32) -> Result<()> {
    // The descriptors belong to this process (a private file or a child pipe).
    unsafe {
        let flags = libc::fcntl(fd, libc::F_GETFL);
        if flags < 0 || libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK) < 0 {
            return Err("nonblocking pipe");
        }
    }
    Ok(())
}

#[derive(Default)]
struct Output {
    player: Option<Child>,
    queued: VecDeque<u8>,
    raw: Option<File>,
    bytes: usize,
    audio_done: bool,
    #[cfg(test)]
    simulated_player: Option<std::path::PathBuf>,
}

// Attenuate only the test streams. Never touch the user's ALSA mixer.
fn scaled_samples(pcm: &[u8], divisor: i16) -> impl Iterator<Item = u8> + '_ {
    pcm.chunks_exact(2)
        .flat_map(move |b| (i16::from_le_bytes([b[0], b[1]]) / divisor).to_le_bytes())
}

fn ready_chime(first: bool) -> Vec<u8> {
    // Short rising pair on entry, just its softer upper note on follow-up.
    // Leave a quiet lead for ALSA. Smooth attack and decay avoid a sharp click.
    let mut pcm = vec![0; 24 * 65 * 2];
    let notes: &[f32] = if first { &[659.25, 880.0] } else { &[880.0] };
    let level = if first { 14000.0 } else { 9200.0 };
    let length = 24 * 145;
    for (index, freq) in notes.iter().enumerate() {
        if index > 0 {
            pcm.resize(pcm.len() + 24 * 30 * 2, 0);
        }
        for i in 0..length {
            let rise = (i as f32 / 288.0).min(1.0);
            let decay = 1.0 - i as f32 / (length - 1) as f32;
            let phase = std::f32::consts::TAU * freq * i as f32 / 24000.0;
            let sample = phase.sin() * rise * decay.sqrt() * level;
            pcm.extend_from_slice(&(sample as i16).to_le_bytes());
        }
    }
    pcm
}

impl Output {
    fn command(&self) -> Command {
        #[cfg(test)]
        if let Some(path) = &self.simulated_player {
            let mut cmd = Command::new("python3");
            cmd.args([
                "-c",
                r#"import sys, time
with open(sys.argv[1], 'ab', buffering=0) as sink:
    while chunk := sys.stdin.buffer.read(960):
        sink.write(chunk)
        time.sleep(len(chunk)/48000)
"#,
            ])
            .arg(path);
            return cmd;
        }
        let mut cmd = Command::new("aplay");
        cmd.args([
            "-q", "-D", "default", "-t", "raw", "-f", "S16_LE", "-c", "1", "-r", "24000",
        ]);
        cmd
    }
    fn cancel(&mut self) {
        self.queued.clear();
        if let Some(mut p) = self.player.take() {
            let _ = p.kill();
            let _ = p.wait();
        }
        self.bytes = 0;
        self.audio_done = false;
    }
    fn push(&mut self, b: &[u8]) -> Result<()> {
        self.push_scaled(b, 4)
    }
    fn answer(&mut self, source: &mut Source, data: &[u8]) -> Result<()> {
        let first = self.bytes == 0;
        self.push(data)?;
        if first {
            if let (Source::Speaker(Some(c)), Some(player)) = (source, &self.player) {
                c.playing(player.id());
            }
        }
        Ok(())
    }
    fn push_scaled(&mut self, b: &[u8], divisor: i16) -> Result<()> {
        if self.audio_done {
            return Err("audio after end of turn");
        }
        if self.raw.is_some() && self.bytes + b.len() > 48000 * 60 {
            return Err("audio duration limit");
        }
        if let Some(raw) = &mut self.raw {
            raw.write_all(b).map_err(|_| "save output")?;
        } else {
            if self.queued.len() + b.len() > duplex::QUEUE_LIMIT {
                return Err("playback queue full");
            }
            if self.player.is_none() {
                self.player = Some(
                    self.command()
                        .stdin(Stdio::piped())
                        .spawn()
                        .map_err(|_| "start aplay")?,
                );
                let pipe = self
                    .player
                    .as_ref()
                    .unwrap()
                    .stdin
                    .as_ref()
                    .ok_or("aplay pipe")?;
                nonblocking(pipe.as_raw_fd())?;
            }
            if divisor == 1 {
                self.queued.extend(b);
            } else {
                self.queued.extend(scaled_samples(b, divisor));
            }
        }
        self.bytes += b.len();
        Ok(())
    }
    fn pump(&mut self) -> Result<()> {
        if let Some(child) = &mut self.player {
            if !self.queued.is_empty() {
                let chunk = self.queued.as_slices().0;
                match child.stdin.as_mut().ok_or("player closed")?.write(chunk) {
                    Ok(0) => return Err("aplay stalled"),
                    Ok(n) => {
                        self.queued.drain(..n);
                    }
                    Err(e) if e.kind() == io::ErrorKind::WouldBlock => (),
                    Err(_) => return Err("aplay failed"),
                }
            }
            // Do not keep aplay waiting for a partial period while the server
            // sends usage metadata and closes the session.
            if self.audio_done && self.queued.is_empty() {
                child.stdin.take();
            }
        }
        Ok(())
    }
    fn finish(&mut self, source: &Source) -> Result<()> {
        self.audio_done = true;
        let deadline = Instant::now() + (12 + self.queued.len() as u32 / 48000) * SECOND;
        while self.player.is_some() {
            source.check()?;
            if Instant::now() >= deadline {
                return Err("aplay drain timeout");
            }
            self.pump()?;
            if self.queued.is_empty() {
                let child = self.player.as_mut().unwrap();
                if let Some(status) = child.try_wait().map_err(|_| "aplay wait")? {
                    self.player = None;
                    if !status.success() {
                        return Err("aplay exit");
                    }
                }
            }
            std::thread::sleep(5 * MS);
        }
        Ok(())
    }
}
impl Drop for Output {
    fn drop(&mut self) {
        self.cancel();
    }
}

fn receive<S: Read + Write>(ws: &mut WebSocket<S>) -> Result<Event> {
    match ws.read() {
        Ok(Message::Text(s)) => protocol::parse(&s),
        Ok(Message::Ping(_)) => {
            ws.flush().map_err(|_| "pong")?;
            Ok(Event::Other)
        }
        Ok(Message::Pong(_)) => Ok(Event::Other),
        Err(Error::Io(e))
            if matches!(
                e.kind(),
                io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut | io::ErrorKind::Interrupted
            ) =>
        {
            Ok(Event::Idle)
        }
        _ => Err("WebSocket closed or invalid frame"),
    }
}

// While the player drains, a disconnected or cancelled server must not
// cause another microphone window. Never consume old audio as a new turn.
fn check_between_turns<S: Read + Write>(ws: &mut WebSocket<S>) -> Result<()> {
    for _ in 0..32 {
        match receive(ws)? {
            Event::Idle => return Ok(()),
            Event::Other => (),
            _ => return Err("unexpected event between turns"),
        }
    }
    Err("too many pending events")
}

fn send<S: Read + Write>(ws: &mut WebSocket<S>, s: impl Into<String>) -> Result<()> {
    ws.send(Message::Text(s.into()))
        .map_err(|_| "WebSocket write")
}

fn turn<S: Read + Write>(
    ws: &mut WebSocket<S>,
    source: &mut Source,
    out: &mut Output,
    chat: bool,
) -> Result<Option<&'static str>> {
    source.start(chat)?;
    let start = Instant::now();
    let mut next = start;
    let mut data = VecDeque::new();
    let mut eof = false;
    let mut committed = false;
    let mut frames = 0;
    let mut ended = None;
    let mut done = false;
    let mut early = Vec::new();
    let mut audio_end = false;
    let mut last_data = start;
    loop {
        let now = Instant::now();
        source.check()?;
        out.pump()?;
        if now - start > 75 * SECOND {
            return Err("session timeout");
        }
        if !eof && data.len() < FRAME * 48 {
            let mut b = [0; 1921];
            match source.read(&mut b)? {
                Some(0) => {
                    if let Source::Speaker(Some(c)) = source {
                        if c.stop.is_some() {
                            return Ok(c.stop);
                        }
                    }
                    eof = true;
                    if data.len() % 2 != 0 {
                        return Err("truncated sample");
                    }
                    if !early.is_empty() {
                        out.answer(source, &early)?;
                        early.clear();
                        out.audio_done = audio_end;
                    }
                }
                Some(n) => {
                    data.extend(&b[..n]);
                    last_data = now;
                }
                None if now - last_data > 3 * SECOND => return Err("PCM input stalled"),
                None => (),
            }
        }
        if now >= next {
            if now - next > 250 * MS {
                return Err("audio clock stalled");
            }
            let mut pcm = [0; FRAME];
            if data.len() >= FRAME || (eof && !data.is_empty()) {
                for sample in &mut pcm[..data.len().min(FRAME)] {
                    *sample = data.pop_front().unwrap();
                }
                frames += 1;
            } else if eof && ended.is_none() {
                if frames == 0 {
                    return Err("empty PCM");
                }
                if !committed && out.bytes == 0 {
                    send(ws, protocol::COMMIT)?;
                }
                ended = Some(now);
            }
            // Keep the transport alive during initial capture and after EOF.
            send(ws, protocol::append(&pcm))?;
            next = std::cmp::max(next + PERIOD, now + 15 * MS);
        }
        if let Some(end) = ended {
            if done && out.bytes > 0 {
                eprintln!("DOUBAO_TURN frames={frames} playback_bytes={}", out.bytes);
                return Ok(None);
            }
            if now - end > 20 * SECOND && out.bytes == 0 {
                return Err("no audio reply");
            }
        }
        match receive(ws)? {
            Event::Committed => committed = true,
            Event::Started(_) => {
                done = false;
            }
            Event::Audio(b) => {
                if chat && frames == 0 {
                    return Err("unexpected audio before question");
                }
                if out.bytes == 0 && early.is_empty() {
                    eprintln!(
                        "DOUBAO_FIRST_AUDIO elapsed_ms={}",
                        start.elapsed().as_millis()
                    );
                }
                if chat && !eof {
                    // No speaker output until native capture has ended. This
                    // also lets an exit command discard an early response.
                    if audio_end || early.len() + b.len() > 48000 * 8 {
                        return Err("invalid early audio");
                    }
                    early.extend(b);
                } else {
                    out.answer(source, &b)?;
                }
            }
            event @ (Event::AudioDone | Event::Done) => {
                audio_end = !early.is_empty() || out.bytes > 0;
                if out.bytes > 0 {
                    out.audio_done = true;
                }
                if matches!(event, Event::Done) {
                    done = true;
                }
            }
            Event::SpeechFinal {
                intent: protocol::Intent::Exit | protocol::Intent::ExitAfterAck,
                ..
            } if chat => return Ok(Some("exit")),
            // Never treat a cancelled answer as the next prompt.
            Event::Canceled => return Err("answer canceled"),
            Event::Closed | Event::Ready => return Err("unexpected session transition"),
            _ => (),
        }
    }
}

fn rounds<S: Read + Write>(
    ws: &mut WebSocket<S>,
    source: &mut Source,
    out: &mut Output,
    conversation: &mut Conversation,
) -> Result<()> {
    let chat = !matches!(conversation, Conversation::Once);
    let mut number = 0u32;
    loop {
        source.check()?;
        if number != 0 {
            check_between_turns(ws)?;
        }
        if matches!(source, Source::Speaker(None)) {
            lx06::check_idle()?;
            let mut chime = Output::default();
            chime.push_scaled(&ready_chime(number == 0), 1)?;
            chime.finish(source)?;
            lx06::check_idle()?;
            if number != 0 {
                check_between_turns(ws)?;
            }
        }
        if number != 0 {
            send(ws, protocol::UNMUTE)?;
        }
        number += 1;
        eprintln!("DOUBAO_ROUND index={number}");
        if let Some(reason) = turn(ws, source, out, chat)? {
            out.cancel();
            source.release();
            eprintln!("DOUBAO_END reason={reason}");
            return Ok(());
        }
        // Keep one server-side context. No new input while playback drains
        // or the speaker is announcing the next listening window.
        if chat {
            send(ws, protocol::MUTE)?;
        }
        out.finish(source)?;
        source.check()?;
        if matches!(source, Source::Speaker(_)) {
            eprintln!("DOUBAO_PLAYED index={number}");
        }
        source.release();
        match conversation {
            Conversation::Once => return Ok(()),
            Conversation::Chat => (),
            #[cfg(test)]
            Conversation::Replay(files) => match files.pop_front() {
                None => return Ok(()),
                Some(f) => *source = Source::Pcm(f),
            },
        }
        out.bytes = 0;
        out.audio_done = false;
    }
}

fn run<S: Read + Write>(
    ws: &mut WebSocket<S>,
    voice: &str,
    source: &mut Source,
    out: &mut Output,
    mut conversation: Conversation,
) -> Result<()> {
    send(ws, protocol::create(voice, false))?;
    let deadline = Instant::now() + 8 * SECOND;
    loop {
        source.check()?;
        if Instant::now() >= deadline {
            return Err("session.create timeout");
        }
        match receive(ws)? {
            Event::Ready => break,
            Event::Other | Event::Idle => (),
            _ => return Err("expected session.created"),
        }
    }
    eprintln!("DOUBAO_READY");
    let result = rounds(ws, source, out, &mut conversation);
    if result.is_err() {
        out.cancel();
        source.release();
    }
    let closed = send(ws, protocol::CLOSE).and_then(|_| {
        let until = Instant::now() + 2 * SECOND;
        while Instant::now() < until {
            if result.is_ok() {
                source.check()?;
                out.pump()?;
            }
            if receive(ws)? == Event::Closed {
                return Ok(());
            }
        }
        Err("session.close timeout")
    });
    let _ = ws.close(None);
    result?;
    closed
}

fn cli() -> Result<()> {
    let args = env::args().skip(1).collect::<Vec<_>>();
    let usage =
        "usage: doubao-voice pcm KEY_FILE INPUT.s16le OUTPUT.s16le | lx06 KEY_FILE | selftest";
    if args == ["selftest"] {
        return selftest();
    }
    if !matches!(args.as_slice(), [m,_] if m=="lx06" || m=="lx06-chat" || m=="lx06-duplex")
        && !matches!(args.as_slice(), [m,_,_,_] if m=="pcm")
    {
        return Err(usage);
    }
    let key = secret(&args[1])?;
    let mut output = Output::default();
    let mut source = match args.as_slice() {
        [mode, _, input, path] if mode == "pcm" => {
            let mut f = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NONBLOCK | libc::O_NOFOLLOW)
                .open(input)
                .map_err(|_| "open PCM")?;
            let mut prefix = [0; 4];
            if f.read(&mut prefix).map_err(|_| "PCM header")? == 4
                && matches!(&prefix, b"RIFF" | b"FORM" | b"OggS" | b"fLaC")
            {
                return Err("expected headerless PCM");
            }
            io::Seek::rewind(&mut f).map_err(|_| "PCM seek")?;
            let meta = f.metadata().map_err(|_| "PCM metadata")?;
            if !meta.is_file() || meta.len() == 0 || meta.len() > 32000 * 30 || meta.len() % 2 != 0
            {
                return Err("expected raw 16k mono s16le, 0-30 seconds");
            }
            if meta.ino()
                == std::fs::metadata(&args[1])
                    .map_err(|_| "key metadata")?
                    .ino()
            {
                return Err("key cannot be audio input");
            }
            output.raw = Some(
                OpenOptions::new()
                    .write(true)
                    .mode(0o600)
                    .create_new(true)
                    .open(path)
                    .map_err(|_| "output must be new")?,
            );
            Source::Pcm(f)
        }
        [mode, _]
            if (mode == "lx06" || mode == "lx06-chat" || mode == "lx06-duplex")
                && cfg!(all(target_arch = "aarch64", target_os = "linux")) =>
        {
            lx06::verify()?;
            if mode != "lx06" {
                lx06::verify_chat()?;
            }
            lx06::check_idle()?;
            Source::Speaker(None)
        }
        _ => return Err(usage),
    };
    let voice = env::var("DOUBAO_VOICE").unwrap_or_else(|_| "zh_female_vv_jupiter_bigtts".into());
    let result = connect(&key).and_then(|mut ws| {
        drop(key);
        if args[0] == "lx06-duplex" {
            return duplex::run(&mut ws, &voice, lx06::Capture::duplex, &mut output);
        }
        let mode = if args[0] == "lx06-chat" {
            Conversation::Chat
        } else {
            Conversation::Once
        };
        run(&mut ws, &voice, &mut source, &mut output, mode)
    });
    if result.is_err() {
        if let Some(f) = &output.raw {
            let _ = f.set_len(0);
        }
    }
    result
}

fn selftest() -> Result<()> {
    let frame = [0u8; FRAME];
    let v: serde_json::Value =
        serde_json::from_str(&protocol::append(&frame)).map_err(|_| "JSON")?;
    let echo = serde_json::json!({"type":"response.output_audio.delta","delta":v["audio"]});
    if protocol::parse(&echo.to_string())? != Event::Audio(frame.to_vec()) {
        return Err("PCM loop");
    }
    eprintln!("DOUBAO_SELFTEST_OK local_codec_only");
    Ok(())
}

fn main() {
    unsafe {
        for sig in [libc::SIGINT, libc::SIGTERM, libc::SIGHUP] {
            libc::signal(sig, stop as *const () as libc::sighandler_t);
        }
    }
    if let Err(reason) = cli() {
        eprintln!("DOUBAO_FAILED {reason}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests;
