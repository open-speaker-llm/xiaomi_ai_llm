//! Loopback uses the public SDK's responder and the production voice transport.
use super::dialogue::Duplex;
use super::*;
use std::{
    io::{BufRead, BufReader},
    process::{Command, Stdio},
};

#[derive(Default)]
pub(super) struct Device {
    pub(super) live: bool,
    pub(super) starts: usize,
    pub(super) greeting: Vec<u8>,
    pub(super) playing: bool,
    pub(super) stops: usize,
    pub(super) heard: Vec<(u8, usize)>,
    pub(super) held: bool,
    pub(super) interrupted: bool,
    pub(super) holds: usize,
    played_at: Option<Instant>,
    drained: usize,
    allow_overlap: bool,
    overlap_frames: usize,
    mute_at_frame: bool,
    closed: std::rc::Rc<std::cell::Cell<bool>>,
}
impl Duplex for Device {
    fn check(&self) -> R<()> {
        if self.interrupted {
            Err("muted")
        } else {
            Ok(())
        }
    }
    fn begin(&mut self, greeting: Vec<u8>) -> R<()> {
        assert!(!self.live && self.starts == 0);
        self.greeting = greeting;
        self.starts += 1;
        self.live = true;
        Ok(())
    }
    fn pump(&mut self, hold: bool) -> R<()> {
        assert!(self.live);
        self.held = hold;
        self.holds += usize::from(hold);
        if self.playing
            && !self.allow_overlap
            && self
                .played_at
                .is_some_and(|t| t.elapsed() >= Duration::from_millis(160))
        {
            self.playing = false;
            self.drained += 1;
        }
        Ok(())
    }
    fn next_frame(&mut self) -> R<Option<[u8; FRAME]>> {
        assert!(self.live && !self.held && !self.input_paused());
        self.overlap_frames += usize::from(self.playing);
        self.interrupted = self.mute_at_frame;
        Ok(Some([7; FRAME]))
    }
    fn enqueue(&mut self, b: &[u8]) -> R<()> {
        assert!(self.live);
        assert!(b.iter().all(|v| *v == b[0]));
        self.heard.push((b[0], b.len()));
        self.played_at = Some(Instant::now());
        self.playing = true;
        Ok(())
    }
    fn playing(&self) -> bool {
        self.playing
    }
    fn input_paused(&self) -> bool {
        self.playing && !self.allow_overlap
    }
    fn interrupt(&mut self) {
        self.stops += usize::from(self.playing);
        self.playing = false;
    }
    fn shutdown(&mut self) {
        self.closed.set(true);
        self.live = false;
        self.playing = false
    }
}
#[test]
fn encrypted_multiturn_loopback() {
    replay(false);
    replay(true);
}
fn replay(allow_overlap: bool) {
    use crate::wire::Wire;
    let mut child = Command::new(std::env::var("MUSE_TEST_PYTHON").unwrap())
        .args([
            "testwire.py",
            "dialogue",
            if allow_overlap { "greet" } else { "silent" },
        ])
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let socket = TcpStream::connect(("127.0.0.1", line.trim().parse::<u16>().unwrap())).unwrap();
    socket
        .set_read_timeout(Some(Duration::from_secs(4)))
        .unwrap();
    let control = socket.try_clone().unwrap();
    let ws = tungstenite::client("ws://127.0.0.1/test", socket)
        .unwrap()
        .0;
    let mut wire = Wire::handshake(ws).unwrap();
    control
        .set_read_timeout(Some(Duration::from_millis(10)))
        .unwrap();
    drop(control);
    let mut fake = Device {
        allow_overlap,
        ..Device::default()
    };
    let outcome = dialogue::run(&mut wire, &mut fake, "gadget-000001");
    if outcome.is_err() {
        let _ = child.kill();
    }
    let status = child.wait().unwrap();
    assert_eq!(outcome, Ok(()));
    assert!(status.success());
    assert_eq!(fake.starts, 1);
    if allow_overlap {
        assert_eq!(fake.greeting, [vec![42; FRAME], vec![43; FRAME]].concat());
    } else {
        assert!(fake.greeting.is_empty());
    }
    assert!(!fake.live && !fake.playing);
    assert!(fake.holds > 0);
    assert_eq!(fake.heard, [(10, 71000), (20, 1920), (30, 1920)]);
    if allow_overlap {
        assert_eq!(fake.stops, 3);
        assert!(fake.overlap_frames >= 3);
        println!(
            "NATIVE_INTERRUPT_OK count={} overlap_frames={}",
            fake.stops, fake.overlap_frames
        );
    } else {
        assert_eq!(fake.stops, 0);
        assert_eq!(fake.drained, 3);
        assert_eq!(fake.overlap_frames, 0);
    }
}

#[derive(Default)]
struct Fault {
    call: String,
    closed: std::rc::Rc<std::cell::Cell<bool>>,
    admitted: bool,
    uploads: usize,
    finished: bool,
    disconnected: bool,
}
impl Channel for Fault {
    fn open(&mut self, call: &str) -> R<()> {
        assert!(self.call.is_empty());
        self.call = call.to_owned();
        Ok(())
    }
    fn event(&mut self, v: Value) -> R<()> {
        if v["type"] == "input_audio_buffer.append" {
            assert!(self.admitted && !self.closed.get());
            self.uploads += 1;
        }
        Ok(())
    }
    fn poll(&mut self) -> R<Option<Input>> {
        if self.admitted {
            if self.uploads == 0 {
                std::thread::sleep(Duration::from_millis(10));
                return Ok(None);
            }
            return Err("network_lost");
        }
        self.admitted = true;
        let e = json!({"type":"hatch.voice.session","call_id":self.call,"session_id":"local"});
        Ok(Some(Input {
            id: 1,
            status: Some(200),
            data: format!("{e}\n").into_bytes(),
            end: false,
        }))
    }
    fn finish(&mut self, body: Value) -> R<()> {
        assert!(self.closed.get() && !self.finished);
        assert_eq!(body["call_id"], self.call);
        self.finished = true;
        Err("end_unreachable")
    }
    fn close(&mut self) {
        assert!(self.closed.get() && self.finished);
        self.disconnected = true;
    }
}
fn exercise_failure(mute: bool, expected: &'static str, frames: usize) {
    let mut device = Device {
        mute_at_frame: mute,
        ..Device::default()
    };
    let mut wire = Fault {
        closed: device.closed.clone(),
        ..Fault::default()
    };
    assert_eq!(
        dialogue::run(&mut wire, &mut device, "offline"),
        Err(expected)
    );
    assert_eq!(device.starts, 1);
    assert_eq!(wire.uploads, frames);
    assert!(!device.live && !device.playing && wire.disconnected);
}
#[test]
fn mute_between_capture_and_send_discards_frame() {
    exercise_failure(true, "muted", 0);
}
#[test]
fn disconnect_releases_capture_before_failed_hangup() {
    exercise_failure(false, "network_lost", 1);
}

// Real elapsed time through exchange(), with a synthetic player and no audio hardware.
#[test]
#[ignore = "95 seconds of simulated playback with the real monotonic clock"]
fn uninterrupted_playback_then_followup_after_90_seconds() {
    struct LongCall {
        call: String,
        phase: u8,
        played: Option<Instant>,
        uploads: usize,
    }
    impl Channel for LongCall {
        fn open(&mut self, id: &str) -> R<()> {
            self.call = id.to_owned();
            Ok(())
        }
        fn event(&mut self, v: Value) -> R<()> {
            self.uploads += usize::from(v["type"] == "input_audio_buffer.append");
            Ok(())
        }
        fn poll(&mut self) -> R<Option<Input>> {
            let reply = |id: &str, sample: u8| {
                [
                    json!({"type":"input_audio_buffer.speech_started","item_id":id}),
                    json!({"type":"hatch.voice.turn_started","item_id":id,"submission_message_id":id}),
                    json!({"type":"continuous_audio_video.delta","response_id":id,"audio_delta":{"audio_frames":STANDARD.encode([sample; FRAME])}}),
                ].iter().map(|v| format!("{v}\n")).collect::<String>()
            };
            let data = match self.phase {
                0 => format!(
                    "{}\n",
                    json!({"type":"hatch.voice.session","call_id":self.call,"session_id":"local"})
                ),
                1 if self.uploads == 0 => {
                    std::thread::sleep(Duration::from_millis(10));
                    return Ok(None);
                }
                1 => {
                    self.played = Some(Instant::now());
                    reply("first", 1)
                }
                2 if self.played.unwrap().elapsed() < Duration::from_secs(95) => {
                    std::thread::sleep(Duration::from_millis(10));
                    return Ok(None);
                }
                2 => reply("second", 2),
                3 => format!(
                    "{}\n",
                    json!({"type":"conversation.item.added","item":{"type":"session_control","name":"stop","call_id":"done"}})
                ),
                _ => panic!("unexpected poll after stop"),
            };
            self.phase += 1;
            Ok(Some(Input {
                id: 1,
                status: (self.phase == 1).then_some(200),
                data: data.into_bytes(),
                end: false,
            }))
        }
        fn finish(&mut self, v: Value) -> R<()> {
            assert_eq!(v["call_id"], self.call);
            assert_eq!(self.phase, 4);
            Ok(())
        }
        fn close(&mut self) {}
    }
    let mut w = LongCall {
        call: String::new(),
        phase: 0,
        played: None,
        uploads: 0,
    };
    let mut d = Device {
        allow_overlap: true,
        ..Device::default()
    };
    dialogue::run(&mut w, &mut d, "offline").unwrap();
    assert_eq!(d.heard, [(1, FRAME), (2, FRAME)]);
    assert!(w.uploads > 2200 && !d.live && !d.playing);
}
