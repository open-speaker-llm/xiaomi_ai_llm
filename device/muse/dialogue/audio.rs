//! RX/TX for one independently authorised Muse route. No direct hardware capture.
use super::*;
use crate::voice::dialogue::{self, Duplex};
use std::os::unix::fs::PermissionsExt;
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "echo.rs"]
mod echo;
#[path = "wake.rs"]
mod wake_mail;

const LEASE: &str = "/tmp/native_followup/duplex.lease";
const PLAYING: &str = "/tmp/native_followup/duplex.play";
const PENDING: &str = "/tmp/native_followup/route.pending";
const LED: &str = "/tmp/lx06-full/runtime/common.sh";
const INDICATOR: &str = "/tmp/lx06-full/run/playback-led.active";
// aplay 退出后，扬声器、房间和原厂音频处理链仍可能有尾音。
const ECHO_TAIL: Duration = Duration::from_millis(560);
// 仅在 --native-duplex 构建中启用。沿用原厂处理后的 16 kHz 单声道。
const NATIVE_DUPLEX: bool = false;
const LEAD_MS: usize = 160;
const AEC_START: Duration = Duration::from_millis(LEAD_MS as u64 + 1000);
const MIN_AVAILABLE_KIB: u32 = 18 * 1024;

#[derive(Default)]
struct Overlap {
    enabled: bool,
    frames: u64,
    interruptions: u64,
    recent: VecDeque<Instant>,
}
impl Overlap {
    fn interrupted(&mut self, now: Instant) {
        self.interruptions += 1;
        self.recent
            .retain(|t| now.duration_since(*t) < Duration::from_secs(15));
        self.recent.push_back(now);
        // 可能是连续回授。只在这次通话余下时间回退，不改变云端或设备设置。
        if self.recent.len() >= 3 {
            self.enabled = false;
            println!("DIALOGUE_FALLBACK rapid_interrupts");
        }
    }
}

fn mono_ms() -> R<u64> {
    let mut ts = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut ts) } != 0 {
        return Err("monotonic");
    }
    Ok(ts.tv_sec as u64 * 1000 + ts.tv_nsec as u64 / 1_000_000)
}
fn nonblock(fd: i32) -> R<()> {
    let f = unsafe { libc::fcntl(fd, libc::F_GETFL) };
    if f < 0 || unsafe { libc::fcntl(fd, libc::F_SETFL, f | libc::O_NONBLOCK) } < 0 {
        return Err("pipe_mode");
    }
    Ok(())
}
fn current(path: &str, ino: u64) -> bool {
    fs::symlink_metadata(path)
        .is_ok_and(|m| m.ino() == ino && m.uid() == 0 && m.mode() & 0o077 == 0)
}
fn release(path: &str, ino: &mut Option<u64>) {
    if ino.take().is_some_and(|n| current(path, n)) {
        let _ = fs::remove_file(path);
    }
}
fn marker(path: &str, data: &str) -> R<u64> {
    let mut f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(path)
        .map_err(|_| "occupied")?;
    let ino = f.metadata().map_err(|_| "metadata")?.ino();
    if f.write_all(data.as_bytes()).is_err() {
        release(path, &mut Some(ino));
        return Err("marker");
    }
    Ok(ino)
}
fn scoped_record(p: &str, limit: u64) -> R<Vec<u8>> {
    let mut b = vec![];
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(p)
        .map_err(|_| "route_missing")?;
    let m = f.metadata().map_err(|_| "metadata")?;
    if !m.is_file() || m.uid() != 0 || m.mode() & 0o077 != 0 || m.len() == 0 || m.len() > limit {
        return Err("route_mode");
    }
    f.take(limit + 1)
        .read_to_end(&mut b)
        .map_err(|_| "route_read")?;
    if b.len() as u64 != m.len() {
        return Err("route_changed");
    }
    Ok(b)
}
struct Trigger {
    wake: String,
    event: String,
    at: u64,
}
impl Trigger {
    fn parse(wake: String, event: String, ppid: u32, now: u64) -> R<Self> {
        let (p, t) = wake.split_once(' ').ok_or("wake")?;
        let pid = p.parse::<u32>().map_err(|_| "wake")?;
        let at = t.parse::<u64>().map_err(|_| "wake")?;
        let fields: Vec<_> = event.split(' ').collect();
        if fields.len() != 3
            || pid < 2
            || ppid < 2
            || fields[0] != ppid.to_string()
            || fields[1].is_empty()
            || fields[1].len() >= 80
            || !fields[1]
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
        {
            return Err("event_owner");
        }
        let end = fields[2].parse::<u32>().map_err(|_| "event_time")?;
        if at == 0
            || at > now
            || now - at > 20000
            || (now as u32).wrapping_sub(end) > 4000
            || end.wrapping_sub(at as u32) > 20000
        {
            return Err("stale_wake");
        }
        Ok(Self { wake, event, at })
    }
    fn verify(&self) -> R<()> {
        if CANCELLED.load(Ordering::Relaxed) || Path::new(MUTE).try_exists().unwrap_or(true) {
            return Err("muted_or_cancelled");
        }
        if scoped_record(READY, 80)? != concat!(env!("DIALOGUE_PAYLOAD"), "\n").as_bytes()
            || scoped_record(PENDING, 160)?
                != format!("LX06_MUSE_V1 {}\nmuse\n", self.event).as_bytes()
            || scoped_record(&format!("{DIR}/physical-wake"), 64)?
                != format!("{}\n", self.wake).as_bytes()
            || read_private("dialogue.enabled")? != b"LX06_MUSE_DIALOGUE_V1\n"
        {
            return Err("route_changed");
        }
        Ok(())
    }
}

// 只在全双工插话时保存正在退出的播放器。通话循环负责回收，不另开线程。
struct Retiring {
    child: Child,
    since: Instant,
    forced: bool,
}
impl Retiring {
    fn start(mut child: Child) -> Option<Self> {
        match child.try_wait() {
            Ok(Some(_)) => return None,
            Ok(None) => unsafe {
                libc::kill(child.id() as i32, libc::SIGTERM);
            },
            Err(_) => {} // 在下次检查时处理等待错误，不向状态不明的进程发信号。
        }
        drop(child.stdin.take());
        Some(Self {
            child,
            since: Instant::now(),
            forced: false,
        })
    }
    fn reaped(&mut self) -> R<bool> {
        match self.child.try_wait() {
            Ok(Some(_)) => return Ok(true),
            Ok(None) => {}
            Err(e) if e.kind() == ErrorKind::Interrupted => return Ok(false),
            Err(_) => return Err("player_wait"),
        }
        let age = self.since.elapsed();
        if !self.forced && age >= MS * 200 {
            self.child.kill().map_err(|_| "player_kill")?;
            self.forced = true;
        } else if self.forced && age > Duration::from_secs(3) {
            return Err("player_stall");
        }
        // kill 返回时仍可能占有音频设备。下一次确认退出后才允许开播。
        Ok(false)
    }
}
impl Drop for Retiring {
    fn drop(&mut self) {
        // 正常路径已回收。通话提前结束时，先释放收音，再收掉尚未退出的子进程。
        if matches!(self.child.try_wait(), Ok(None)) {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}

#[derive(Default)]
struct Output {
    child: Option<Child>,
    retiring: Option<Retiring>,
    first_write: Option<Instant>,
    reference: echo::Reference,
    cancelled_at: Option<Instant>,
    queue: VecDeque<u8>,
    marker: Option<u64>,
    last: Option<Instant>,
    closing: Option<Instant>,
    quiet_since: Option<Instant>,
}
impl Output {
    fn stop_playback(&mut self) {
        self.first_write = None;
        if let Some(c) = self.child.take() {
            stop_process(c)
        }
        self.queue = VecDeque::new();
        self.last = None;
        self.closing = None;
        if self.marker.is_some() {
            self.quiet_since = Some(Instant::now());
        }
    }
    fn barge_in(&mut self) {
        if let Some(child) = self.child.take() {
            debug_assert!(self.retiring.is_none());
            self.retiring = Retiring::start(child);
        }
        // 已取走播放器。沿用原来的队列清空、尾音保护和灯环交接。
        self.cancel();
    }
    fn cancel(&mut self) {
        if self.first_write.is_some() {
            self.cancelled_at = Some(Instant::now());
        }
        self.stop_playback();
        release(PLAYING, &mut self.marker);
        self.quiet_since = None;
    }
    fn gated(&self) -> bool {
        // 下一轮只是在排队时，不应提前暂停上行或再次触发打断。
        self.retiring.is_none()
            && (self.marker.is_some() || self.child.is_some() || !self.queue.is_empty())
    }
    fn reference(&self) -> Option<&echo::Reference> {
        (self.gated() || self.cancelled_at.is_some_and(|t| t.elapsed() < ECHO_TAIL))
            .then_some(&self.reference)
    }
    fn block_input(&self, native: bool) -> bool {
        // 播放前缓冲、原厂回声消除收敛期和播放器退出后的尾音仍需保护。
        self.gated()
            && !(native
                && self.child.is_some()
                && self.first_write.is_some_and(|t| t.elapsed() >= AEC_START))
    }
    fn enqueue(&mut self, data: &[u8]) -> R<()> {
        let extra = dialogue::audio_reserve(self.queue.len(), self.queue.capacity(), data.len())
            .ok_or("playback_buffer")?;
        self.queue
            .try_reserve_exact(extra)
            .map_err(|_| "playback_buffer")?;
        self.queue.extend(data);
        self.last = Some(Instant::now());
        Ok(())
    }
    fn prepend_silence(&mut self) -> R<()> {
        let lead = 48 * LEAD_MS;
        self.queue
            .try_reserve_exact(lead)
            .map_err(|_| "playback_buffer")?;
        for _ in 0..lead {
            self.queue.push_front(0);
        }
        Ok(())
    }
    fn pump(&mut self, native: bool) -> R<()> {
        if self.cancelled_at.is_some_and(|t| t.elapsed() >= ECHO_TAIL) {
            self.cancelled_at = None;
            self.reference = echo::Reference::default();
        }
        if self.marker.is_some_and(|ino| !current(PLAYING, ino)) {
            return Err("playback_indicator_lost");
        }
        if let Some(old) = self.retiring.as_mut() {
            if !old.reaped()? {
                // 只等播放。外层仍会检查静音和会话归属、接收消息、处理麦克风帧。
                return Ok(());
            }
            self.retiring = None;
        }
        if let Some(play) = self.child.as_mut() {
            if let Some(status) = play.try_wait().map_err(|_| "player_wait")? {
                if !status.success() || self.closing.is_none() {
                    return Err("player_exit");
                }
                self.child = None;
                self.first_write = None;
                self.closing = None;
                self.quiet_since = Some(Instant::now());
            }
        }
        if self
            .closing
            .is_some_and(|t| t.elapsed() > Duration::from_secs(3))
        {
            return Err("player_stall");
        }
        if self.closing.is_some() {
            return Ok(());
        }
        if self.child.is_none()
            && self.queue.is_empty()
            && self.quiet_since.is_some_and(|t| t.elapsed() >= ECHO_TAIL)
        {
            release(PLAYING, &mut self.marker);
            self.quiet_since = None;
            self.reference = echo::Reference::default();
            self.queue = VecDeque::new();
        }
        if self.child.is_none() && !self.queue.is_empty() {
            self.quiet_since = None;
            self.cancelled_at = None;
            self.reference = echo::Reference::default();
            if self.marker.is_none() {
                self.marker = Some(marker(PLAYING, "1\n")?);
            }
            self.child = Some(
                Command::new(PLAY)
                    .env_clear()
                    .env("PATH", "/bin:/usr/bin")
                    .args([
                        "-q", "-D", "default", "-t", "raw", "-f", "S16_LE", "-c", "1", "-r",
                        "24000",
                    ])
                    .stdin(Stdio::piped())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                    .map_err(|_| "player")?,
            );
            nonblock(
                self.child
                    .as_mut()
                    .unwrap()
                    .stdin
                    .as_ref()
                    .ok_or("player_pipe")?
                    .as_raw_fd(),
            )?;
            self.prepend_silence()?;
        }
        if let Some(play) = self.child.as_mut() {
            if !self.queue.is_empty() {
                let (first, _) = self.queue.as_slices();
                match play.stdin.as_mut().ok_or("play_pipe")?.write(first) {
                    Ok(0) => return Err("play_closed"),
                    Ok(n) => {
                        self.first_write.get_or_insert_with(Instant::now);
                        if native {
                            self.reference.written(&first[..n]);
                        }
                        self.queue.drain(..n);
                    }
                    Err(e) if e.kind() == ErrorKind::WouldBlock => (),
                    _ => return Err("play_write"),
                }
            } else if self.last.is_some_and(|t| t.elapsed() > MS * 220) {
                play.stdin.take();
                self.closing = Some(Instant::now());
            }
        }
        Ok(())
    }
}
// 等待灯只跟随本次口令。连接失败、提前返回和正常交接都回收进程。
struct WakeLight(Child);
impl WakeLight {
    fn start() -> Option<Self> {
        Command::new("/bin/sh")
            .args([
                "-c",
                include_str!("wake_led.sh"),
                "muse-wait",
                &std::process::id().to_string(),
            ])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map(Self)
            .ok()
    }
}
impl Drop for WakeLight {
    fn drop(&mut self) {
        if matches!(self.0.try_wait(), Ok(None)) {
            unsafe { libc::kill(self.0.id() as libc::pid_t, libc::SIGTERM) };
            wait_worker(&mut self.0);
        }
    }
}

struct Live<'a> {
    session: &'a Session,
    trigger: Trigger,
    path: String,
    sock: UnixDatagram,
    busy: Option<u64>,
    lease: Option<u64>,
    socket_ino: Option<u64>,
    waiting: Option<WakeLight>,
    led: Option<Child>,
    indicator: Option<u64>,
    out: Output,
    overlap: Overlap,
    echo: echo::Guard,
    converter: Resampler,
    frames: VecDeque<u8>,
    renewed: Instant,
    last_block: Instant,
    held: bool,
    discarded: u64,
    pauses: u64,
    last_owner: std::cell::Cell<Instant>,
    closed: bool,
}
impl<'a> Live<'a> {
    fn acquire(session: &'a Session, trigger: Trigger, waiting: Option<WakeLight>) -> R<Self> {
        idle()?;
        trigger.verify()?;
        if !session.owned() || mono_ms()?.saturating_sub(trigger.at) > 40000 {
            return Err("invocation_expired");
        }
        let path = format!("{DIR}/duplex-{}.sock", std::process::id());
        let sock = UnixDatagram::bind(&path).map_err(|_| "socket")?;
        let mut a = Self {
            session,
            trigger,
            path,
            sock,
            busy: None,
            lease: None,
            socket_ino: None,
            waiting,
            led: None,
            indicator: None,
            out: Output::default(),
            echo: echo::Guard::default(),
            overlap: Overlap {
                enabled: NATIVE_DUPLEX,
                ..Default::default()
            },
            converter: Resampler::new(),
            frames: VecDeque::new(),
            renewed: Instant::now(),
            last_block: Instant::now(),
            held: false,
            discarded: 0,
            pauses: 0,
            last_owner: std::cell::Cell::new(Instant::now()),
            closed: false,
        };
        a.socket_ino = Some(
            fs::symlink_metadata(&a.path)
                .map_err(|_| "socket_mode")?
                .ino(),
        );
        fs::set_permissions(&a.path, fs::Permissions::from_mode(0o600))
            .map_err(|_| "socket_mode")?;
        a.sock.set_nonblocking(true).map_err(|_| "socket_mode")?;
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|_| "clock")?
            .as_secs();
        a.busy = Some(marker(BUSY, &format!("{now}\n"))?);
        a.check()?;
        Ok(a)
    }
    fn publish(&mut self) -> R<()> {
        self.check()?;
        let pid = std::process::id();
        let tmp = format!("{LEASE}.{pid}");
        let deadline = (mono_ms()? as u32).wrapping_add(2000);
        let ino = marker(
            &tmp,
            &format!("{pid} {deadline} {} muse\n", self.trigger.wake),
        )?;
        if !self.lease.is_some_and(|n| current(LEASE, n)) || fs::rename(&tmp, LEASE).is_err() {
            release(&tmp, &mut Some(ino));
            return Err("lease_changed");
        }
        self.lease = Some(ino);
        self.renewed = Instant::now();
        Ok(())
    }
    fn led_ok(&mut self) -> R<()> {
        if self
            .led
            .as_mut()
            .ok_or("missing_led")?
            .try_wait()
            .map_err(|_| "led_wait")?
            .is_some()
        {
            return Err("no_indicator");
        }
        Ok(())
    }
    fn finish_indicator(&mut self) {
        // The worker normally releases its own marker. Recover only the exact
        // marker acknowledged for this session if the worker died abruptly.
        if let Some(mut c) = self.led.take() {
            wait_worker(&mut c);
        }
        if !self.indicator.is_some_and(|i| current(INDICATOR, i)) {
            return;
        }
        if let Ok(mut c) = Command::new("/bin/sh")
            .args([
                "-c",
                ". \"$1\" && full_followup_led_finish \"$2\" duplex",
                "muse-led-stop",
                LED,
                &self.trigger.wake,
            ])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            wait_worker(&mut c);
        }
        release(INDICATOR, &mut self.indicator);
    }
}
fn wait_worker(c: &mut Child) {
    for _ in 0..150 {
        if c.try_wait().ok().flatten().is_some() {
            return;
        }
        sleep(MS * 10);
    }
    let _ = c.kill();
    let _ = c.wait();
}
fn check_resources(owned: bool, memory: impl FnOnce() -> R<u32>) -> R<()> {
    if !owned {
        return Err("owner_check_failed");
    }
    let kib = memory()?;
    if kib < MIN_AVAILABLE_KIB {
        println!("DIALOGUE_MEMORY available_kib={kib} limit_kib={MIN_AVAILABLE_KIB}");
        return Err("memory_limit");
    }
    Ok(())
}

impl Duplex for Live<'_> {
    fn check(&self) -> R<()> {
        self.trigger.verify()?;
        if self.closed
            || !self.busy.is_some_and(|n| current(BUSY, n))
            || self.lease.is_some_and(|n| !current(LEASE, n))
            || self.indicator.is_some_and(|n| !current(INDICATOR, n))
        {
            return Err("interrupted");
        }
        if self.last_owner.get().elapsed() > MS * 300 {
            check_resources(self.session.owned(), available)?;
            self.last_owner.set(Instant::now());
        }
        Ok(())
    }
    fn begin(&mut self, mut greeting: Vec<u8>) -> R<()> {
        self.waiting.take();
        self.check()?;
        if self.lease.is_some() || mono_ms()?.saturating_sub(self.trigger.at) > 45000 {
            return Err("stale_wake");
        }
        let pid = std::process::id().to_string();
        self.lease = Some(marker(LEASE, &format!("{pid} pending\n"))?);
        self.led = Some(
            Command::new("/bin/sh")
                .args(["-c", include_str!("muse_led.sh"), "muse-led", &pid])
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|_| "led")?,
        );
        let mut ready = self.led.as_mut().unwrap().stdout.take().ok_or("led_pipe")?;
        nonblock(ready.as_raw_fd())?;
        let t = Instant::now();
        loop {
            self.check()?;
            self.led_ok()?;
            if t.elapsed() > MS * 2500 {
                return Err("led_timeout");
            }
            let mut b = [0];
            match ready.read(&mut b) {
                Ok(1) if b[0] == b'R' => break,
                Err(e) if e.kind() == ErrorKind::WouldBlock => sleep(MS * 10),
                _ => return Err("led_not_ready"),
            }
        }
        let marker = fs::symlink_metadata(INDICATOR).map_err(|_| "missing_indicator")?;
        if !marker.is_file() || marker.nlink() != 1 || !current(INDICATOR, marker.ino()) {
            return Err("indicator_mode");
        }
        self.indicator = Some(marker.ino());
        // 只播放一次开场提示。保留播放器预热和尾音消退时间，期间授权仍为 pending。
        if greeting.is_empty() {
            greeting = ready_chime();
        } else {
            let n = greeting.len();
            let lead = LEAD_MS * 48;
            greeting.resize(lead + n + ECHO_TAIL.as_millis() as usize * 48, 0);
            greeting.copy_within(..n, lead);
            greeting[..lead].fill(0);
        }
        play_checked(&greeting, || self.check())?;
        self.led_ok()?;
        if mono_ms()?.saturating_sub(self.trigger.at) > 45000 {
            return Err("stale_wake");
        }
        self.publish()?;
        self.last_block = Instant::now();
        println!("DIALOGUE_NATIVE enabled={}", u8::from(self.overlap.enabled));
        Ok(())
    }
    fn pump(&mut self, held: bool) -> R<()> {
        self.check()?;
        self.led_ok()?;
        if self.renewed.elapsed() >= MS * 2000 {
            return Err("lease_expired");
        }
        if self.renewed.elapsed() >= MS * 500 {
            self.publish()?
        }
        self.out.pump(self.overlap.enabled)?;
        // 每次切换时排空旧的数据报并重置重采样历史。
        let held = held || self.out.block_input(self.overlap.enabled);
        let discard = held || self.held != held;
        if self.held != held {
            if held {
                self.pauses += 1;
            }
            self.frames.clear();
            self.echo.flush();
            self.converter = Resampler::new();
            self.held = held;
        }
        let mut drained = false;
        for _ in 0..32 {
            let mut b = [0u8; 321];
            match self.sock.recv(&mut b) {
                Ok(320) => {
                    self.last_block = Instant::now();
                    if !discard {
                        self.converter.push(&b[..320], &mut self.frames);
                    } else {
                        self.discarded += 1;
                    }
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => {
                    drained = true;
                    break;
                }
                _ => return Err("capture_packet"),
            }
        }
        if discard && !drained {
            self.held = true;
        }
        if self.last_block.elapsed() > MS * 1500 {
            return Err("capture_stall");
        }
        if self.frames.len() > FRAME * 8 {
            return Err("capture_lag");
        }
        Ok(())
    }
    fn next_frame(&mut self) -> R<Option<[u8; FRAME]>> {
        if self.input_paused() || self.frames.len() < FRAME {
            return Ok(None);
        }
        let mut data = [0u8; FRAME];
        for (b, v) in data.iter_mut().zip(self.frames.drain(..FRAME)) {
            *b = v;
        }
        // 在云端判定开口之前过滤。被抑制的帧由协议层按原节奏发送全零。
        let frame = if self.overlap.enabled || self.out.cancelled_at.is_some() {
            self.echo.filter(data, self.out.reference())
        } else {
            Some(data)
        };
        if self.playing() && frame.is_some() {
            self.overlap.frames += 1;
        }
        Ok(frame)
    }
    fn enqueue(&mut self, data: &[u8]) -> R<()> {
        self.out.enqueue(data)?;
        if self.out.block_input(self.overlap.enabled) {
            self.frames.clear();
            self.echo.flush();
        }
        Ok(())
    }
    fn playing(&self) -> bool {
        self.out.gated()
    }
    fn input_paused(&self) -> bool {
        self.held || self.out.block_input(self.overlap.enabled)
    }
    fn speech_started(&mut self) {
        if self.playing() && !self.input_paused() {
            self.overlap.interrupted(Instant::now());
            // 人已开口。立即停播，保留此时的上行，避免尾音保护吞掉后半句话。
            self.out.barge_in();
            println!(
                "DIALOGUE_BARGE count={} overlap_frames={}",
                self.overlap.interruptions, self.overlap.frames
            );
        } else {
            self.interrupt();
        }
    }
    fn interrupt(&mut self) {
        self.out.stop_playback()
    }
    fn shutdown(&mut self) {
        if self.closed {
            return;
        }
        self.closed = true;
        self.waiting.take();
        release(LEASE, &mut self.lease);
        self.out.cancel();
        drop(self.out.retiring.take());
        self.finish_indicator();
        self.frames.clear();
        self.echo.flush();
        self.echo.report();
        release(&self.path, &mut self.socket_ino);
        release(BUSY, &mut self.busy);
        println!(
            "DIALOGUE_OVERLAP frames={} interrupts={}",
            self.overlap.frames, self.overlap.interruptions
        );
        println!(
            "DIALOGUE_GATE pauses={} discarded_blocks={}",
            self.pauses, self.discarded
        );
    }
}
impl Drop for Live<'_> {
    fn drop(&mut self) {
        self.shutdown()
    }
}

pub(crate) fn call() -> R<()> {
    let trigger = Trigger::parse(
        std::env::var("LX06_MUSE_WAKE").map_err(|_| "missing_wake")?,
        std::env::var("LX06_MUSE_EVENT").map_err(|_| "missing_event")?,
        unsafe { libc::getppid() } as u32,
        mono_ms()?,
    )?;
    trigger.verify()?;
    let _lock = exclusive()?;
    idle()?;
    check_hash(LED, env!("DIALOGUE_LED"))?;
    let (s, state) = lookup_with_status(true)?;
    trigger.verify()?;
    let mut waiting = match state {
        "SUSPENDED" | "STARTING" => WakeLight::start(),
        _ => None,
    };
    let verify = || {
        trigger.verify()?;
        if mono_ms()?.saturating_sub(trigger.at) > 40000 {
            return Err("invocation_expired");
        }
        Ok(())
    };
    let (s, mut w) = if matches!(state, "SUSPENDED" | "STARTING") && mail::configured()? {
        wake_mail::start(&s, state, &verify)?
    } else {
        let link = resume::connect_checked(&s, verify, || {
            if waiting.is_none() {
                waiting = WakeLight::start();
            }
        })?;
        (s, link)
    };
    println!("DIALOGUE_LINK_OK");
    let mut local = Live::acquire(&s, trigger, waiting)?;
    dialogue::run(&mut w, &mut local, &s.node)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn routed_parent_fresh_wake_and_event_required() {
        let parse = |w: &str, e: &str| Trigger::parse(w.into(), e.into(), 12, 100_000);
        assert!(parse("11 98000", "12 turn_1 99500").is_ok());
        for (w, e) in [
            ("11 98000", "13 id 99500"),
            ("11 100100", "12 id 99500"),
            ("11 70000", "12 id 99500"),
            ("11 98000", "12 x/123 99500"),
            ("11 98000", "12 id 97000"),
            ("11 93000", "12 id 94000"),
            ("11 98000", "12 id 100010"),
        ] {
            assert!(parse(w, e).is_err());
        }
        let wrap = (1u64 << 32) - 100;
        assert!(Trigger::parse(format!("11 {wrap}"), "12 id 20".into(), 12, wrap + 240).is_ok());
    }
    #[test]
    fn four_10ms_blocks_per_frame() {
        let mut resampler = Resampler::new();
        let mut queue = VecDeque::new();
        for _ in 0..2250 {
            for _ in 0..4 {
                resampler.push(&[7; 320], &mut queue);
            }
            assert_eq!(queue.len(), FRAME);
            queue.clear();
        }
    }
    #[test]
    fn output_cannot_grow_without_bound() {
        let mut o = Output::default();
        for _ in 0..300 {
            o.enqueue(&[1; FRAME]).unwrap();
        }
        assert_eq!(o.queue.len(), 12 * 48000);
        assert_eq!(o.queue.capacity(), 12 * 48000);
        assert_eq!(o.enqueue(&[1, 1]), Err("playback_buffer"));
        o.prepend_silence().unwrap();
        let lead = 48 * LEAD_MS;
        assert_eq!(o.queue.len(), 12 * 48000 + lead);
        assert!(o.queue.drain(..lead).all(|b| b == 0));
        assert!(o.queue.iter().all(|&b| b == 1));
        o.cancel();
        assert_eq!(o.queue.capacity(), 0);
    }

    #[test]
    fn drained_output_releases_capacity_after_echo_tail() {
        let mut o = Output::default();
        o.enqueue(&[1; FRAME]).unwrap();
        o.queue.clear();
        o.quiet_since = Some(Instant::now() - ECHO_TAIL);
        o.pump(true).unwrap();
        assert_eq!(o.queue.capacity(), 0);
    }

    #[test]
    fn owner_and_memory_failures_are_distinct() {
        assert_eq!(
            check_resources(false, || unreachable!()),
            Err("owner_check_failed")
        );
        assert_eq!(check_resources(true, || Err("memory")), Err("memory"));
        assert_eq!(check_resources(true, || Ok(18431)), Err("memory_limit"));
        assert_eq!(check_resources(true, || Ok(18432)), Ok(()));
    }

    #[test]
    fn rapid_interrupts_fall_back_for_this_call_only() {
        let mut guard = Overlap {
            enabled: true,
            ..Default::default()
        };
        let now = Instant::now();
        for s in [0, 4, 20, 25] {
            guard.interrupted(now + Duration::from_secs(s));
            assert!(guard.enabled);
        }
        guard.interrupted(now + Duration::from_secs(29));
        assert!(!guard.enabled);
    }

    #[test]
    fn next_reply_waits_for_the_old_player_but_capture_does_not() {
        // 用忽略 TERM 的本地子进程模拟慢退出。就绪信号确保处理器已安装。
        let mut child = std::process::Command::new("/bin/sh")
            .args(["-c", "trap '' TERM; printf R; exec sleep 10"])
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .spawn()
            .unwrap();
        let mut ready = [0; 1];
        std::io::Read::read_exact(&mut child.stdout.take().unwrap(), &mut ready).unwrap();
        assert_eq!(ready, *b"R");
        let mut output = Output {
            child: Some(child),
            first_write: Some(Instant::now()),
            ..Output::default()
        };
        output.enqueue(&[1; FRAME]).unwrap();
        output.barge_in();
        assert!(output.child.is_none() && output.queue.is_empty());
        assert!(output.cancelled_at.is_some());
        output.enqueue(&[2; FRAME]).unwrap();
        assert!(!output.block_input(true) && !output.gated());
        output.barge_in();
        assert!(output.queue.is_empty() && output.retiring.is_some());
        // 模拟已等 200 毫秒。发出强制停止后仍须等到确认退出才释放播放器。
        let old = output.retiring.as_mut().unwrap();
        assert!(old.child.stdin.is_none());
        old.since = Instant::now() - MS * 201;
        assert!(!old.reaped().unwrap() && old.forced);
        let limit = Instant::now() + Duration::from_secs(2);
        while output.retiring.is_some() {
            assert!(Instant::now() < limit);
            output.pump(true).unwrap();
            sleep(MS);
        }
        output.enqueue(&[3; FRAME]).unwrap();
        assert!(output.gated() && output.block_input(true));
        output.cancel();
    }
}
