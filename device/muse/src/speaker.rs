//! 语音版使用已授权的对话通路。按键触发仅供旧版客户端使用。
//! 不修改豆包、不打开硬件采集设备、不保存录音和转写。
use super::*;
#[cfg(not(feature = "voice-only"))]
use crate::voice::Audio;
use crate::voice::FRAME;
use sha2::{Digest, Sha256};
use std::collections::VecDeque;
use std::io::ErrorKind;
use std::os::unix::{io::AsRawFd, net::UnixDatagram};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::sleep;

const DIR: &str = "/tmp/native_followup";
const BUSY: &str = "/tmp/native_first_busy";
const MUTE: &str = "/tmp/mipns/mute";
const READY: &str = "/tmp/lx06-full/run/ready";
const CTL: &str = "/tmp/lx06-full/runtime/native_asr_ctl";
const PLAY: &str = "/usr/bin/aplay";
const MS: Duration = Duration::from_millis(1);
static CANCELLED: AtomicBool = AtomicBool::new(false);
extern "C" fn cancel(_: libc::c_int) {
    CANCELLED.store(true, Ordering::Relaxed);
}
pub fn signals() {
    unsafe {
        for sig in [libc::SIGTERM, libc::SIGINT, libc::SIGHUP] {
            libc::signal(sig, cancel as *const () as libc::sighandler_t);
        }
    }
}
fn stop_guard() -> R<()> {
    if CANCELLED.load(Ordering::Relaxed) {
        return Err("cancelled");
    }
    if Path::new(MUTE).try_exists().unwrap_or(true) {
        return Err("muted");
    }
    if !Path::new(READY).is_file()
        || Path::new("/tmp/native_followup/duplex.lease")
            .try_exists()
            .unwrap_or(true)
    {
        return Err("speaker_busy");
    }
    Ok(())
}
fn available() -> R<u32> {
    let buf = fs::read_to_string("/proc/meminfo").map_err(|_| "memory")?;
    buf.lines()
        .find(|s| s.starts_with("MemAvailable:"))
        .and_then(|s| s.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .ok_or("memory")
}
fn check_hash(path: &str, expected: &str) -> R<()> {
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(|_| "control")?;
    let m = f.metadata().map_err(|_| "metadata")?;
    if !m.is_file() || m.uid() != 0 || m.mode() & 0o077 != 0 || m.len() > 1048576 {
        return Err("control_mode");
    }
    let mut sum = Sha256::new();
    std::io::copy(&mut f.take(1048577), &mut sum).map_err(|_| "read_control")?;
    if format!("{:x}", sum.finalize()) != expected {
        return Err("wrong_audio_adapter");
    }
    Ok(())
}
fn wake() -> R<Option<Vec<u8>>> {
    match fs::read(format!("{DIR}/physical-wake")) {
        Ok(b) if b.len() <= 64 => Ok(Some(b)),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
        _ => Err("physical_wake"),
    }
}
pub(super) fn idle() -> R<()> {
    stop_guard()?;
    if available()? < 22528 || Path::new(BUSY).try_exists().unwrap_or(true) {
        return Err("busy_or_memory");
    }
    for path in [
        DIR,
        "/tmp/lx06-full",
        "/tmp/lx06-full/run",
        "/tmp/lx06-full/runtime",
    ] {
        let m = fs::symlink_metadata(path).map_err(|_| "no_audio_runtime")?;
        if !m.is_dir() || m.uid() != 0 || m.mode() & 0o077 != 0 {
            return Err("directory");
        }
    }
    check_hash(
        CTL,
        "cd35f78f7d26efe518d80cfa867b69fbca9675206e08699624203172bc1f3097",
    )?;
    check_hash(
        "/tmp/lx06-full/runtime/native_asr.so",
        "710fb49165e9c44e58640704e0e1ab723f54c1d861dd1502a725d8af8fc92058",
    )?;
    if !Path::new(PLAY).is_file() {
        return Err("no_aplay");
    }
    Ok(())
}
// LX06 板号 3 的设备树。114 在这台设备上是播放键。
#[cfg(not(feature = "voice-only"))]
const MINUS: u16 = 115;
#[cfg(not(feature = "voice-only"))]
const PLUS: u16 = 139;
#[cfg(not(feature = "voice-only"))]
const KEYS: [u16; 4] = [102, PLUS, 114, MINUS];
#[cfg(not(feature = "voice-only"))]
fn layout(names: &[u8], codes: &[u8]) -> bool {
    names == b"mute\0vol+\0play\0vol-\0"
        && codes.len() == 4 * KEYS.len()
        && codes
            .chunks_exact(4)
            .zip(KEYS)
            .all(|(b, k)| b == u32::from(k).to_be_bytes())
}
#[cfg(not(feature = "voice-only"))]
fn has_bit(bits: &[u64; 12], code: u16) -> bool {
    bits[usize::from(code / 64)] & (1u64 << (code % 64)) != 0
}
#[cfg(not(feature = "voice-only"))]
struct Keys(File);
#[cfg(not(feature = "voice-only"))]
impl Keys {
    fn open() -> R<Self> {
        let dt = Path::new("/proc/device-tree/adc_keypad");
        let names = fs::read(dt.join("key_name")).map_err(|_| "keymap")?;
        let codes = fs::read(dt.join("key_code")).map_err(|_| "keymap")?;
        if !layout(&names, &codes) {
            return Err("wrong_keymap");
        }
        let f = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_NOFOLLOW)
            .open("/dev/input/event0")
            .map_err(|_| "keypad")?;
        let mut name = [0u8; 128];
        let mut bits = [0u64; 12];
        // Linux evdev EVIOCGNAME、EVIOCGBIT(EV_KEY) 和 EVIOCGKEY。
        let a = unsafe { libc::ioctl(f.as_raw_fd(), 0x80804506u32 as _, name.as_mut_ptr()) };
        let b = unsafe { libc::ioctl(f.as_raw_fd(), 0x80604521u32 as _, bits.as_mut_ptr()) };
        if a < 0
            || b < 0
            || !name.starts_with(b"adc_keypad\x00")
            || !KEYS.iter().all(|&k| has_bit(&bits, k))
        {
            return Err("wrong_keypad");
        }
        Ok(Self(f))
    }
    fn pressed(&self) -> R<bool> {
        let mut keys = [0u64; 12];
        let r = unsafe { libc::ioctl(self.0.as_raw_fd(), 0x80604518u32 as _, keys.as_mut_ptr()) };
        if r < 0 {
            return Err("key_state");
        }
        Ok(KEYS.iter().any(|&k| has_bit(&keys, k)))
    }
    // 本机是 aarch64-linux-musl。直接取 evdev 队列，短按也不会被轮询间隔吞掉。
    fn next(&mut self) -> R<Option<[u8; 24]>> {
        let mut event = [0; 24];
        match self.0.read(&mut event) {
            Ok(24) => Ok(Some(event)),
            Err(e) if e.kind() == ErrorKind::WouldBlock => Ok(None),
            _ => Err("key_read"),
        }
    }
}
#[cfg(not(feature = "voice-only"))]
#[derive(Default)]
struct Combo {
    stage: usize,
    held: Option<u16>,
    at: Option<Duration>,
}
#[cfg(not(feature = "voice-only"))]
impl Combo {
    fn event(&mut self, now: Duration, event: &[u8; 24]) -> R<bool> {
        let kind = u16::from_le_bytes([event[16], event[17]]);
        let code = u16::from_le_bytes([event[18], event[19]]);
        if (kind, code) == (0, 3) {
            return Err("key_overrun");
        }
        if kind != 1 {
            return Ok(false);
        }
        let value = i32::from_le_bytes(event[20..24].try_into().unwrap());
        if self
            .at
            .is_some_and(|t| now.saturating_sub(t) > Duration::from_secs(10))
        {
            *self = Self::default();
        }
        let seq = [MINUS, PLUS, MINUS, PLUS];
        match value {
            2 if self.held == Some(code) => {} // 长按的自动重复不算新的一次。
            1 if self.held.is_none() && code == seq[self.stage] => {
                self.at.get_or_insert(now);
                self.held = Some(code);
            }
            0 if self.held == Some(code) => {
                self.held = None;
                self.stage += 1;
                println!("KEY_STEP={}", self.stage);
                if self.stage == seq.len() {
                    *self = Self::default();
                    return Ok(true);
                }
            }
            _ => {
                if value == 1 && (code == MINUS || code == PLUS) {
                    println!("KEY_SEQUENCE_RESET");
                }
                *self = Self::default();
            }
        }
        Ok(false)
    }
}
pub fn inspect() -> R<()> {
    idle()?;
    #[cfg(not(feature = "voice-only"))]
    {
        Keys::open()?.pressed()?;
        println!("CONTROL_OK KEYPAD_OK PLAYBACK_BINARY_OK");
    }
    #[cfg(feature = "voice-only")]
    println!("CONTROL_OK PLAYBACK_BINARY_OK");
    Ok(())
}
#[cfg(not(feature = "voice-only"))]
pub fn wait() -> R<()> {
    idle()?;
    let mut keys = Keys::open()?;
    if keys.pressed()? {
        return Err("release_keys");
    }
    let mut c = Combo::default();
    let t = Instant::now();
    println!("WAIT_PHYSICAL_TRIGGER");
    while t.elapsed() < Duration::from_secs(180) {
        stop_guard()?;
        let Some(event) = keys.next()? else {
            sleep(MS * 25);
            continue;
        };
        if c.event(t.elapsed(), &event)? {
            sleep(MS * 150);
            if keys.pressed()? {
                return Err("release_keys");
            }
            idle()?;
            println!("LOCAL_TRIGGER_OK");
            return Ok(());
        }
    }
    Err("trigger_timeout")
}

// 窗函数低通滤波器，16 kHz 单声道转 24 kHz，跨输入块保留历史。
struct Resampler {
    history: [i16; 24],
    taps: [[f64; 24]; 3],
    pos: usize,
    parity: bool,
}
impl Resampler {
    fn new() -> Self {
        let mut taps = [[0.; 24]; 3];
        for (phase, row) in taps.iter_mut().enumerate() {
            for (k, t) in row.iter_mut().enumerate() {
                let x = k as f64 - 12.0 + phase as f64 / 3.0;
                let p = std::f64::consts::PI * x;
                let kernel = if x.abs() < 1e-8 {
                    0.92
                } else {
                    (p * 0.92).sin() / p
                };
                *t = kernel * (0.5 + 0.5 * (p / 12.0).cos());
            }
            let gain: f64 = row.iter().sum();
            for v in row {
                *v /= gain
            }
        }
        Self {
            history: [0; 24],
            taps,
            pos: 0,
            parity: false,
        }
    }
    fn push(&mut self, b: &[u8], out: &mut VecDeque<u8>) {
        for chunk in b.chunks_exact(2) {
            self.history[self.pos] = i16::from_le_bytes([chunk[0], chunk[1]]);
            let phases: &[usize] = if self.parity { &[1] } else { &[0, 2] };
            for &p in phases {
                let v = self.taps[p].iter().enumerate().fold(0., |a, (i, t)| {
                    a + *t * self.history[(self.pos + 24 - i) % 24] as f64
                });
                out.extend((v.round().clamp(-32768., 32767.) as i16).to_le_bytes());
            }
            self.pos = (self.pos + 1) % 24;
            self.parity = !self.parity
        }
    }
}
pub fn simulate_resampling() -> R<()> {
    let mut converter = Resampler::new();
    let mut out = VecDeque::new();
    let mut source = Vec::new();
    for x in 0..960 {
        let v = if x % 16 < 8 { 1500i16 } else { -1500 };
        source.extend(v.to_le_bytes())
    }
    for _ in 0..2 {
        converter.push(&source, &mut out)
    }
    if out.len() != 3 * FRAME || out.iter().all(|v| *v == 0) {
        return Err("resample");
    }
    println!("RESAMPLE_16K_24K_OK");
    Ok(())
}
fn stop_process(mut child: Child) {
    if child.try_wait().ok().flatten().is_none() {
        unsafe {
            libc::kill(child.id() as i32, libc::SIGTERM);
        }
        for _ in 0..20 {
            if child.try_wait().ok().flatten().is_some() {
                return;
            }
            sleep(10 * MS);
        }
        let _ = child.kill();
    }
    let _ = child.wait();
}
#[cfg(not(feature = "voice-only"))]
pub struct Speaker<'a> {
    session: &'a Session,
    path: String,
    sock: UnixDatagram,
    busy: Option<u64>,
    wake: Option<Vec<u8>>,
    mic: Option<Child>,
    queue: VecDeque<u8>,
    converter: Resampler,
    count: usize,
    owner_check: std::cell::Cell<Instant>,
    audio_deadline: Option<Instant>,
    closed: bool,
}
#[cfg(not(feature = "voice-only"))]
impl<'a> Speaker<'a> {
    pub fn acquire(session: &'a Session) -> R<Self> {
        idle()?;
        if !session.owned() {
            return Err("owner_changed");
        }
        let before = wake()?;
        let path = format!("{DIR}/doubao-{}.sock", std::process::id());
        let sock = UnixDatagram::bind(&path).map_err(|_| "socket")?;
        let mut s = Self {
            session,
            path,
            sock,
            busy: None,
            wake: before,
            mic: None,
            queue: VecDeque::new(),
            converter: Resampler::new(),
            count: 0,
            owner_check: std::cell::Cell::new(Instant::now()),
            audio_deadline: None,
            closed: false,
        };
        s.sock.set_nonblocking(true).map_err(|_| "socket_mode")?;
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&s.path, fs::Permissions::from_mode(0o600))
            .map_err(|_| "socket_mode")?;
        let mut f = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(BUSY)
            .map_err(|_| "in_use")?;
        s.busy = Some(f.metadata().map_err(|_| "inode")?.ino());
        writeln!(
            f,
            "{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "time")?
                .as_secs()
        )
        .map_err(|_| "busy_lock")?;
        s.valid()?;
        Ok(s)
    }
    fn play(&self, data: &[u8]) -> R<()> {
        play_checked(data, || self.valid())
    }
}

// 先给原厂播放器 240 毫秒建立输出，再送两声确认音。保持原厂音量。
fn ready_chime() -> Vec<u8> {
    let mut pcm = vec![0u8; 240 * 48];
    for freq in [720., 960.] {
        let n = 240 * 24;
        for i in 0..n {
            let attack = (i as f64 / 400.).min(1.);
            let release = ((n - 1 - i) as f64 / 1200.).min(1.);
            let v = (std::f64::consts::TAU * freq * i as f64 / 24000.).sin();
            pcm.extend_from_slice(&((11500. * attack * release * v) as i16).to_le_bytes());
        }
        pcm.resize(pcm.len() + 48 * 85, 0);
    }
    pcm
}
pub fn cue_test() -> R<()> {
    idle()?;
    let before = wake()?;
    play_checked(&ready_chime(), || {
        stop_guard()?;
        if wake()? != before || Path::new(BUSY).try_exists().unwrap_or(true) {
            return Err("interrupted");
        }
        Ok(())
    })?;
    println!("CUE_DONE NO_CALL");
    Ok(())
}
fn play_checked(data: &[u8], check: impl Fn() -> R<()>) -> R<()> {
    play_checked_started(data, check, || Ok(()))
}
fn play_checked_started(
    data: &[u8],
    check: impl Fn() -> R<()>,
    started: impl Fn() -> R<()>,
) -> R<()> {
    check()?;
    let mut child = Command::new(PLAY)
        .env_clear()
        .env("PATH", "/bin:/usr/bin")
        .args([
            "-q", "-D", "default", "-t", "raw", "-f", "S16_LE", "-c", "1", "-r", "24000",
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "player")?;
    let result = (|| {
        let mut out = child.stdin.take().ok_or("play_pipe")?;
        let fd = out.as_raw_fd();
        let flags = unsafe { libc::fcntl(fd, libc::F_GETFL) };
        if flags < 0 || unsafe { libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK) } < 0 {
            return Err("play_flags");
        }
        let deadline = Instant::now() + Duration::from_millis((data.len() / 48) as u64 + 2500);
        let mut sent = 0;
        while sent < data.len() {
            check()?;
            if Instant::now() > deadline {
                return Err("play_timeout");
            }
            match out.write(&data[sent..]) {
                Ok(0) => return Err("play_closed"),
                Ok(n) => {
                    if sent == 0 {
                        started()?;
                    }
                    sent += n;
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => sleep(MS * 10),
                Err(_) => return Err("play_write"),
            }
        }
        drop(out);
        loop {
            check()?;
            if Instant::now() > deadline {
                return Err("play_timeout");
            }
            if let Some(status) = child.try_wait().map_err(|_| "play_wait")? {
                return if status.success() {
                    Ok(())
                } else {
                    Err("play_exit")
                };
            }
            sleep(MS * 10)
        }
    })();
    if result.is_err() {
        stop_process(child)
    }
    result
}
#[cfg(not(feature = "voice-only"))]
impl Audio for Speaker<'_> {
    fn valid(&self) -> R<()> {
        stop_guard()?;
        if self.wake != wake()? || self.busy != fs::symlink_metadata(BUSY).ok().map(|m| m.ino()) {
            return Err("interrupted");
        }
        if self.owner_check.get().elapsed() >= MS * 300 {
            if !self.session.owned() {
                return Err("owner_changed");
            }
            if available()? < 18432 {
                return Err("memory_limit");
            }
            self.owner_check.set(Instant::now());
        }
        Ok(())
    }
    fn listen(&mut self) -> R<()> {
        self.valid()?;
        if self.closed || self.audio_deadline.is_some() {
            return Err("one_turn_only");
        }
        self.play(&ready_chime())?;
        println!("CUE_DONE");
        self.valid()?;
        self.mic = Some(
            Command::new(CTL)
                .args(["listen-pcm", &std::process::id().to_string(), "7"])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|_| "mic_start")?,
        );
        self.audio_deadline = Some(Instant::now() + Duration::from_secs(7));
        println!("CAPTURE_START");
        Ok(())
    }
    fn next(&mut self) -> R<Option<[u8; FRAME]>> {
        self.valid()?;
        if self.closed {
            return Ok(None);
        }
        if self.audio_deadline.is_none_or(|d| Instant::now() >= d) {
            self.silence();
            return if self.count == 0 {
                Err("no_capture")
            } else {
                Ok(None)
            };
        }
        if let Some(m) = self.mic.as_mut() {
            if let Some(result) = m.try_wait().map_err(|_| "native_wait")? {
                self.mic = None;
                if !result.success() {
                    return Err("native_ended");
                }
            }
        }
        let mut b = [0u8; 1921];
        while self.queue.len() < FRAME {
            match self.sock.recv(&mut b) {
                Ok(1920) => {
                    if self.count >= 116 {
                        return Err("input_limit");
                    }
                    self.converter.push(&b[..1920], &mut self.queue);
                    self.count += 1;
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => break,
                _ => return Err("capture_packet"),
            }
        }
        if self.mic.is_none() && self.queue.is_empty() {
            self.silence();
            return if self.count == 0 {
                Err("no_capture")
            } else {
                Ok(None)
            };
        }
        if self.queue.len() < FRAME && self.mic.is_some() {
            return Ok(None);
        }
        let mut out = [0u8; FRAME];
        for (dst, src) in out
            .iter_mut()
            .zip(self.queue.drain(..FRAME.min(self.queue.len())))
        {
            *dst = src
        }
        Ok(Some(out))
    }
    fn silence(&mut self) {
        if let Some(child) = self.mic.take() {
            stop_process(child)
        }
        if !self.closed && self.audio_deadline.is_some() {
            println!("CAPTURE_STOP BLOCKS={}", self.count)
        }
        self.queue.clear();
        self.closed = true;
    }
    fn playback(&mut self, data: &[u8]) -> R<()> {
        if !self.closed || self.mic.is_some() {
            return Err("mic_still_active");
        }
        // 避免很短的回答在播放器刚启动时丢失开头。
        let mut padded = vec![0u8; 240 * 48];
        padded.extend_from_slice(data);
        padded.resize(padded.len() + 48 * 85, 0);
        self.play(&padded)
    }
}
#[cfg(not(feature = "voice-only"))]
impl Drop for Speaker<'_> {
    fn drop(&mut self) {
        self.silence();
        let _ = fs::remove_file(&self.path);
        if let Some(ino) = self.busy {
            if fs::symlink_metadata(BUSY).is_ok_and(|m| m.ino() == ino) {
                let _ = fs::remove_file(BUSY);
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(not(feature = "voice-only"))]
    fn ev(kind: u16, code: u16, value: i32) -> [u8; 24] {
        let mut event = [0; 24];
        event[16..18].copy_from_slice(&kind.to_le_bytes());
        event[18..20].copy_from_slice(&code.to_le_bytes());
        event[20..].copy_from_slice(&value.to_le_bytes());
        event
    }
    #[test]
    #[cfg(not(feature = "voice-only"))]
    fn lx06_layout_and_timed_key_events() {
        let names = b"mute\0vol+\0play\0vol-\0";
        let codes = [0, 0, 0, 102, 0, 0, 0, 139, 0, 0, 0, 114, 0, 0, 0, 115];
        assert!(layout(names, &codes));
        assert!(!layout(b"mute\0vol-\0play\0vol+\0", &codes));
        assert!(!layout(names, &codes[..12]));
        let mut c = Combo::default();
        for (t, k, v) in [
            (0, 115, 1),
            (132, 115, 0),
            (840, 139, 1),
            (972, 139, 0),
            (5344, 115, 1),
            (5508, 115, 0),
            (5956, 139, 1),
            (6148, 139, 0),
        ] {
            assert_eq!(c.event(MS * t, &ev(1, k, v)), Ok(t == 6148));
        }
        let mut bits = [0u64; 12];
        bits[1] = 1 << 51;
        bits[2] = 1 << 11;
        assert!(has_bit(&bits, MINUS) && has_bit(&bits, PLUS) && !has_bit(&bits, 114));
    }
    #[test]
    #[cfg(not(feature = "voice-only"))]
    fn require_deliberate_sequence() {
        let mut c = Combo::default();
        for (i, (k, v)) in [
            (115, 1),
            (115, 2),
            (115, 0),
            (139, 1),
            (139, 0),
            (115, 1),
            (115, 0),
            (139, 1),
            (139, 0),
        ]
        .into_iter()
        .enumerate()
        {
            let t = MS * (i as u32) * 950;
            assert_eq!(c.event(t, &ev(1, k, v)), Ok(i == 8));
            assert_eq!(c.event(t, &ev(0, 0, 0)), Ok(false));
        }
        for (i, k) in [115, 139, 115, 139].into_iter().enumerate() {
            let t = MS * (i as u32) * 4000;
            assert_eq!(c.event(t, &ev(1, k, 1)), Ok(false));
            assert_eq!(c.event(t + MS, &ev(1, k, 0)), Ok(false));
        }
    }
    #[test]
    #[cfg(not(feature = "voice-only"))]
    fn missed_release_wrong_key_and_dropped_events() {
        for seq in [
            [115, 139, 115, 139],
            [115, 139, 102, 139],
            [139, 115, 139, 115],
            [115, 115, 139, 139],
            [114, 115, 114, 115],
        ] {
            let mut c = Combo::default();
            for (i, k) in seq.into_iter().enumerate() {
                assert_eq!(c.event(MS, &ev(1, k, 1)), Ok(false));
                if i != 0 || seq != [115, 139, 115, 139] {
                    assert_eq!(c.event(MS, &ev(1, k, 0)), Ok(false));
                }
            }
            assert_eq!(c.event(MS, &ev(0, 3, 0)), Err("key_overrun"));
        }
    }
    #[test]
    fn chime_shape() {
        let samples = ready_chime();
        assert_eq!(samples.len(), 890 * 48);
        assert!(samples[..240 * 48].iter().all(|x| *x == 0));
        for tone in samples[240 * 48..].chunks_exact(325 * 48) {
            assert!(tone[240 * 48..].iter().all(|x| *x == 0));
            let peak = tone
                .chunks_exact(2)
                .map(|b| i16::from_le_bytes([b[0], b[1]]).unsigned_abs())
                .max()
                .unwrap();
            assert!((11000..=11500).contains(&peak));
        }
    }
    #[test]
    fn resample() {
        simulate_resampling().unwrap();
        let mut r = Resampler::new();
        let mut out = VecDeque::new();
        for _ in 0..10 {
            r.push(&[0; 1920], &mut out)
        }
        assert_eq!(out.len(), FRAME * 15);
        assert!(out.iter().all(|v| *v == 0));
    }
}
