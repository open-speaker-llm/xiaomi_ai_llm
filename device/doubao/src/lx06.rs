//! The legacy ASR-only lease and the separate, wake-scoped duplex input.
use super::{protocol, Result};
use sha2::{Digest, Sha256};
use std::os::fd::AsRawFd;
use std::os::unix::fs::PermissionsExt;
use std::{
    fs,
    io::{ErrorKind, Read, Write},
    os::unix::{
        fs::{MetadataExt, OpenOptionsExt},
        net::UnixDatagram,
    },
    process::{self, Child, Command, Stdio},
    time::{Duration, Instant},
};
const DIR: &str = "/tmp/native_followup";
const BUSY: &str = "/tmp/native_first_busy";
const CTL: &str = "/tmp/lx06-full/runtime/native_asr_ctl";
const MUTE: &str = "/tmp/mipns/mute";

const READY: &str = "/tmp/lx06-full/run/ready";
const LEASE: &str = "/tmp/native_followup/duplex.lease";
const PLAY: &str = "/tmp/native_followup/duplex.play";

pub fn check_idle() -> Result<()> {
    if !std::path::Path::new(READY).is_file()
        || [MUTE, BUSY]
            .iter()
            .any(|p| std::path::Path::new(p).try_exists().unwrap_or(true))
    {
        return Err("speaker busy, muted or not ready");
    }
    check_invocation(&wake_record()?)?;
    Ok(())
}

fn check_invocation(current: &Option<Vec<u8>>) -> Result<()> {
    if let Some(expected) = std::env::var_os("LX06_DOUBAO_WAKE") {
        let expected = expected.to_str().ok_or("invalid wake")?;
        if current.as_deref() != Some(format!("{expected}\n").as_bytes()) {
            return Err("wake superseded");
        }
    }
    Ok(())
}

fn verify_file(path: &str, expected: &str) -> Result<()> {
    let mut file = fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(|_| "no LX06 runtime")?;
    let meta = file.metadata().map_err(|_| "runtime metadata")?;
    if !meta.is_file() || meta.uid() != 0 || meta.mode() & 0o077 != 0 || meta.len() > 1024 * 1024 {
        return Err("unsafe runtime");
    }
    let mut sha = Sha256::new();
    std::io::copy(&mut file, &mut sha).map_err(|_| "adapter digest")?;
    if format!("{:x}", sha.finalize()) != expected {
        return Err("wrong LX06 adapter");
    }
    Ok(())
}

pub fn verify() -> Result<()> {
    let adapter = option_env!("LX06_ADAPTER_SHA").ok_or("missing experimental LX06 build")?;
    for path in [
        "/tmp/lx06-full",
        "/tmp/lx06-full/runtime",
        "/tmp/lx06-full/run",
        DIR,
    ] {
        let meta = fs::symlink_metadata(path).map_err(|_| "LX06 route package inactive")?;
        if !meta.is_dir() || meta.mode() & 0o077 != 0 || meta.uid() != 0 {
            return Err("unsafe runtime directory");
        }
    }
    if fs::read_to_string(READY)
        .map_err(|_| "manager not ready")?
        .trim()
        != option_env!("LX06_PAYLOAD_SHA").ok_or("missing payload hash")?
    {
        return Err("unexpected package");
    }
    verify_file("/tmp/lx06-full/runtime/native_asr.so", adapter)?;
    verify_file(CTL, option_env!("LX06_CTL_SHA").ok_or("missing ctl hash")?)?;
    Ok(())
}

pub fn verify_chat() -> Result<()> {
    if std::env::var_os("LX06_DOUBAO_WAKE").is_none() {
        return Err("chat requires a routed physical wake");
    }
    verify_file(
        "/tmp/lx06-full/runtime/common.sh",
        option_env!("LX06_LED_SHA").ok_or("missing chat build")?,
    )
}

pub struct Capture {
    socket: UnixDatagram,
    path: String,
    busy_inode: Option<u64>,
    child: Option<Child>,
    led: Option<Child>,
    chime: Option<Box<super::Output>>,
    pub stop: Option<&'static str>,
    wake: Option<Vec<u8>>,
    received: usize,
    peak: u16,
    renewed: Option<Instant>,
    closing: bool,
}

fn native_stop(text: &str) -> Option<&'static str> {
    let text = protocol::utterance(text);
    if text.is_empty() {
        Some("silence")
    // The LX06 stock recognizer returned this exact four-character final
    // for “退出豆包”. Match it only within an active, routed Doubao chat.
    } else if protocol::exit_phrase(text) || text == "退出淘宝" {
        Some("exit")
    } else {
        None
    }
}

fn wake_record() -> Result<Option<Vec<u8>>> {
    match fs::read(format!("{DIR}/physical-wake")) {
        Ok(v) => Ok(Some(v)),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
        _ => Err("wake status unavailable"),
    }
}

impl Capture {
    fn acquire(prefix: &str) -> Result<Self> {
        check_idle()?;
        let meta = fs::symlink_metadata(DIR).map_err(|_| "LX06 route package inactive")?;
        if !meta.is_dir() || meta.mode() & 0o077 != 0 || meta.uid() != 0 {
            return Err("unsafe control directory");
        }
        let path = format!("{DIR}/{prefix}-{}.sock", process::id());
        let wake = wake_record()?;
        check_invocation(&wake)?;
        let socket = UnixDatagram::bind(&path).map_err(|_| "bind PCM socket")?;
        let mut c = Self {
            path,
            socket,
            wake,
            busy_inode: None,
            child: None,
            led: None,
            chime: None,
            stop: None,
            received: 0,
            peak: 0,
            renewed: None,
            closing: false,
        };
        fs::set_permissions(&c.path, fs::Permissions::from_mode(0o600))
            .map_err(|_| "socket permissions")?;
        c.socket.set_nonblocking(true).map_err(|_| "socket mode")?;
        let mut f = fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .mode(0o600)
            .open(BUSY)
            .map_err(|_| "speaker already busy")?;
        c.busy_inode = Some(f.metadata().map_err(|_| "busy metadata")?.ino());
        let epoch = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_err(|_| "clock")?
            .as_secs();
        writeln!(f, "{epoch}").map_err(|_| "busy marker")?;
        c.check()?;
        Ok(c)
    }
    pub fn start(chat: bool) -> Result<Self> {
        let mut c = Self::acquire("doubao")?;
        c.child = Some(
            Command::new(CTL)
                .args(["listen-pcm", &process::id().to_string(), "12"])
                .stdin(Stdio::null())
                // Only this child can return the native final. Use it locally
                // to terminate a chat, never as model input.
                .stdout(if chat { Stdio::piped() } else { Stdio::null() })
                .spawn()
                .map_err(|_| "start native listen")?,
        );
        if chat {
            if let Some(listener) = c.child.as_ref() {
                c.led = Command::new("/bin/sh")
                    .args([
                        "-c",
                        include_str!("../route/led.sh"),
                        "doubao-led",
                        &listener.id().to_string(),
                    ])
                    .stdin(Stdio::piped())
                    .spawn()
                    .ok();
            }
        }
        eprintln!("DOUBAO_LISTEN max_seconds=12");
        Ok(c)
    }
    pub fn duplex() -> Result<Self> {
        let mut c = Self::acquire("duplex")?;
        let _ = fs::remove_file(PLAY);
        // The LED worker can check its owner. The PCM forwarder requires
        // four numeric fields and will reject this pending record.
        c.publish_lease(false)?;
        if !LEGACY {
            return c.start_after_cue();
        }
        c.led = Some(
            Command::new("/bin/sh")
                .args([
                    "-c",
                    include_str!("../releases/duplex10-led.sh"),
                    "duplex-led",
                    &process::id().to_string(),
                ])
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .spawn()
                .map_err(|_| "start duplex LED")?,
        );
        let mut pipe = c
            .led
            .as_mut()
            .and_then(|child| child.stdout.take())
            .ok_or("LED readiness pipe")?;
        super::nonblocking(pipe.as_raw_fd())?;
        let start = Instant::now();
        let mut ack = [0u8; 1];
        loop {
            c.check()?;
            if super::STOP.load(super::Ordering::Relaxed) {
                return Err("stopped");
            }
            if start.elapsed() > Duration::from_millis(2500) {
                return Err("native LED still busy");
            }
            match pipe.read(&mut ack) {
                Ok(1) if ack[0] == b'R' => break,
                Err(e) if e.kind() == ErrorKind::WouldBlock => {
                    std::thread::sleep(Duration::from_millis(8))
                }
                _ => return Err("listening LED unavailable"),
            }
        }
        c.check()?;
        // Start capture and the same rising pair as the original entry cue.
        // Never drain aplay synchronously here. Speech can overlap the cue.
        let pcm = super::ready_chime(true);
        c.publish_lease(true)?;
        let mut chime = Box::<super::Output>::default();
        chime.push_scaled(&pcm, 1)?;
        chime.audio_done = true;
        chime.pump()?;
        c.chime = Some(chime);
        eprintln!(
            "DOUBAO_CHIME entry notes=2 ready_ms={}",
            start.elapsed().as_millis()
        );
        Ok(c)
    }
    fn publish_lease(&mut self, live: bool) -> Result<()> {
        let wake = self.wake.as_deref().ok_or("no physical wake")?;
        check_invocation(&self.wake)?;
        let mut ts = libc::timespec {
            tv_sec: 0,
            tv_nsec: 0,
        };
        if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut ts) } != 0 {
            return Err("monotonic clock");
        }
        let deadline = (ts.tv_sec as u32)
            .wrapping_mul(1000)
            .wrapping_add(ts.tv_nsec as u32 / 1_000_000)
            .wrapping_add(2000);
        let tmp = format!("{LEASE}.{}", process::id());
        let mut f = fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .mode(0o600)
            .open(&tmp)
            .map_err(|_| "create duplex lease")?;
        let record = if live {
            write!(f, "{} {deadline} ", process::id()).and_then(|_| f.write_all(wake))
        } else {
            writeln!(f, "{} pending", process::id())
        };
        if record.and_then(|_| fs::rename(&tmp, LEASE)).is_err() {
            let _ = fs::remove_file(&tmp);
            return Err("publish duplex lease");
        }
        self.renewed = Some(Instant::now());
        Ok(())
    }
    pub fn playing(&mut self, player: u32) {
        if let Some(mut pipe) = self.led.as_mut().and_then(|l| l.stdin.take()) {
            let _ = writeln!(pipe, "{player}");
        }
    }
    pub fn check(&self) -> Result<()> {
        if std::path::Path::new(MUTE)
            .try_exists()
            .map_err(|_| "mute status unavailable")?
        {
            return Err("speaker muted");
        }
        if self.wake != wake_record()? {
            return Err("new physical wake");
        }
        if !std::path::Path::new(READY).is_file()
            || fs::symlink_metadata(BUSY).ok().map(|m| m.ino()) != self.busy_inode
        {
            return Err("route ownership lost");
        }
        Ok(())
    }
    // None: wait for the next callback, Some(0): end of the owned turn.
    pub fn read(&mut self, b: &mut [u8; 1921]) -> Result<Option<usize>> {
        if let Some(child) = self.child.as_mut() {
            if let Some(status) = child.try_wait().map_err(|_| "native listen status")? {
                if child.stdout.is_some() && status.code() == Some(124) {
                    self.stop = Some("timeout");
                    self.child = None;
                    return Ok(Some(0));
                }
                if !status.success() {
                    return Err(match status.code() {
                        Some(125) => "native handoff",
                        Some(124) => "native timeout or incomplete capture",
                        _ => "native listen stopped",
                    });
                }
                if let Some(pipe) = child.stdout.take() {
                    let mut text = String::new();
                    pipe.take(4096)
                        .read_to_string(&mut text)
                        .map_err(|_| "native final")?;
                    self.stop = native_stop(&text);
                }
                self.child = None;
                if self.stop.is_some() {
                    return Ok(Some(0));
                }
            }
        }
        match self.socket.recv(b) {
            Ok(1920) => {
                if self.received == 0 {
                    eprintln!("DOUBAO_MIC_FIRST");
                }
                for sample in b[..1920].chunks_exact(2) {
                    self.peak = self
                        .peak
                        .max(i16::from_le_bytes([sample[0], sample[1]]).unsigned_abs());
                }
                self.received += 1920;
                Ok(Some(1920))
            }
            Err(e) if e.kind() == ErrorKind::WouldBlock => {
                if self.child.is_some() {
                    Ok(None)
                } else if self.received == 0 {
                    Err("no LX06 PCM")
                } else if self.peak == 0 {
                    Err("silent LX06 PCM")
                } else {
                    Ok(Some(0))
                }
            }
            _ => Err("unexpected LX06 PCM block"),
        }
    }
}
impl super::duplex::Input for Capture {
    fn stop_capture(&mut self, playing: bool) -> Result<()> {
        // A pending lease keeps the LED worker alive but has no numeric
        // deadline/wake tuple. The native PCM forwarder rejects it.
        self.publish_lease(false)?;
        if !playing {
            self.set_playing(true)?;
        }
        self.closing = true;
        Ok(())
    }
    fn check_live(&mut self) -> Result<()> {
        self.check()?;
        if !LEGACY {
            self.check_indicator()?;
        } else if self
            .led
            .as_mut()
            .ok_or("no duplex LED")?
            .try_wait()
            .map_err(|_| "LED status")?
            .is_some()
        {
            return Err("listening LED released");
        }
        if self.closing {
            return Ok(());
        }
        if let Some(chime) = self.chime.as_mut() {
            chime.pump()?;
            if let Some(status) = chime
                .player
                .as_mut()
                .ok_or("missing entry cue")?
                .try_wait()
                .map_err(|_| "entry cue status")?
            {
                if !status.success() || !chime.queued.is_empty() {
                    return Err("entry cue failed");
                }
                self.chime.take();
                eprintln!("DOUBAO_CHIME done");
            }
        }
        let age = self.renewed.ok_or("not in duplex")?.elapsed();
        if age >= Duration::from_secs(2) {
            return Err("duplex lease expired");
        }
        if age >= Duration::from_millis(500) {
            self.publish_lease(true)?;
        }
        Ok(())
    }
    fn set_playing(&mut self, playing: bool) -> Result<()> {
        if self.closing {
            // Drop releases the marker and LED together, without flashing
            // the listening light at the end of the farewell.
            return Ok(());
        }
        if playing {
            self.chime.take();
            fs::OpenOptions::new()
                .create_new(true)
                .write(true)
                .mode(0o600)
                .open(PLAY)
                .map_err(|_| "playback marker")?;
        } else {
            let _ = fs::remove_file(PLAY);
        }
        Ok(())
    }
    fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool> {
        let mut packet = [0u8; 321];
        match self.socket.recv(&mut packet) {
            Ok(320) => {
                dst.copy_from_slice(&packet[..320]);
                for sample in dst.chunks_exact(2) {
                    self.peak = self
                        .peak
                        .max(i16::from_le_bytes([sample[0], sample[1]]).unsigned_abs());
                }
                self.received += 320;
                Ok(true)
            }
            Err(e) if e.kind() == ErrorKind::WouldBlock => Ok(false),
            _ => Err("invalid duplex PCM"),
        }
    }
}
impl Drop for Capture {
    fn drop(&mut self) {
        if self.renewed.is_some()
            && fs::read_to_string(LEASE)
                .is_ok_and(|s| s.starts_with(&format!("{} ", process::id())))
        {
            let _ = fs::remove_file(LEASE);
            let _ = fs::remove_file(PLAY);
        }
        self.chime.take();
        eprintln!(
            "DOUBAO_MIC samples={} peak={}",
            self.received / 2,
            self.peak
        );
        if let Some(mut child) = self.child.take() {
            // Allow the controller to release its lease before forcing a stop.
            if child.try_wait().ok().flatten().is_none() {
                unsafe {
                    libc::kill(child.id() as libc::pid_t, libc::SIGTERM);
                }
                for _ in 0..10 {
                    if child.try_wait().ok().flatten().is_some() {
                        break;
                    }
                    std::thread::sleep(std::time::Duration::from_millis(10));
                }
                let _ = child.kill();
            }
            let _ = child.wait();
        }
        let _ = fs::remove_file(&self.path);
        if let Some(mut led) = self.led.take() {
            // EOF also releases the worker when there is no answer to play.
            led.stdin.take();
            for _ in 0..100 {
                if led.try_wait().ok().flatten().is_some() {
                    break;
                }
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
            let _ = led.kill();
            let _ = led.wait();
        }
        if let Some(inode) = self.busy_inode {
            if fs::symlink_metadata(BUSY).is_ok_and(|m| m.ino() == inode) {
                let _ = fs::remove_file(BUSY);
            }
        }
    }
}

#[cfg(test)]
#[test]
fn chat_stop_only_from_final() {
    assert_eq!(native_stop("  "), Some("silence"));
    for t in ["退出豆包。", " 结束对话！", "再见", "不聊了"] {
        assert_eq!(native_stop(t), Some("exit"));
    }
    for t in [
        "不要退出豆包",
        "如何退出豆包？",
        "手机怎么退出淘宝",
        "退出淘宝账号需要哪些步骤",
        "再见用英语怎么说",
        "那第二个呢",
    ] {
        assert_eq!(native_stop(t), None);
    }
    assert_eq!(native_stop("退出淘宝"), Some("exit"));
    assert_eq!(native_stop("退出淘宝。"), Some("exit"));
}

// The archived duplex10 kit pins its original LED-first handshake.
const LEGACY: bool = option_env!("LX06_DUPLEX10_LEGACY").is_some();
#[path = "entry.rs"]
mod entry;
