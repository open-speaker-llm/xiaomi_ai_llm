use super::*;
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde_json::{json, Value};
use std::{
    fs,
    net::TcpListener,
    os::unix::fs::{symlink, PermissionsExt},
    thread,
};
struct Temp(std::path::PathBuf);
impl Temp {
    fn new(tag: &str) -> Self {
        let path = env::temp_dir().join(format!("doubao-{tag}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

#[test]
fn speaker_audio_is_quiet_and_preserves_sample_order() {
    let pcm = [i16::MIN, -12, 0, 12, i16::MAX].map(i16::to_le_bytes);
    let quiet = scaled_samples(pcm.as_flattened(), 4).collect::<Vec<_>>();
    assert_eq!(
        quiet,
        [-8192i16, -3, 0, 3, 8191]
            .map(i16::to_le_bytes)
            .as_flattened()
    );
    for (first, duration, level) in [(true, 385, 14000), (false, 210, 9200)] {
        let note = ready_chime(first);
        assert_eq!(note.len(), 2 * 24 * duration);
        let peak = note
            .chunks_exact(2)
            .map(|b| i16::from_le_bytes([b[0], b[1]]).unsigned_abs())
            .max()
            .unwrap();
        assert!((level * 9 / 10..=level).contains(&(peak as usize)));
        assert!(note[..65 * 24 * 2].iter().all(|&b| b == 0));
        assert_eq!(&note[note.len() - 2..], &[0, 0]);
    }
}

#[test]
fn key_must_be_private() {
    let d = Temp::new("secret");
    let p = d.0.join("key");
    let path = p.to_str().unwrap();
    fs::write(&p, b"abcdefg\n").unwrap();
    fs::set_permissions(&p, fs::Permissions::from_mode(0o644)).unwrap();
    assert!(secret(path).is_err());
    fs::set_permissions(&p, fs::Permissions::from_mode(0o600)).unwrap();
    assert_eq!(secret(path).unwrap(), "abcdefg");
    let link = d.0.join("link");
    symlink(&p, &link).unwrap();
    assert!(secret(link.to_str().unwrap()).is_err());
    fs::write(&p, b"x\r\nX-Fake: y").unwrap();
    assert!(secret(path).is_err());
}

#[test]
fn no_untrusted_error_text_or_malformed_pcm() {
    for s in [
        "{}",
        r#"{"type":"session.created"}"#,
        r#"{"type":"response.output_audio.delta","delta":"AA=="}"#,
        r#"{"type":"response.output_audio.delta","delta":"***"}"#,
        r#"{"type":"error","message":"private string","status_code":45000003}"#,
        r#"{"type":"response.done","response":{"status":"failed"}}"#,
    ] {
        assert!(!protocol::parse(s).unwrap_err().contains("private"));
    }
    assert_eq!(
        protocol::parse(r#"{"type":"response.canceled"}"#).unwrap(),
        Event::Canceled
    );
}

pub(super) fn pair() -> (
    WebSocket<TcpStream>,
    thread::JoinHandle<WebSocket<TcpStream>>,
) {
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let address = listener.local_addr().unwrap();
    let peer = thread::spawn(move || {
        let s = listener.accept().unwrap().0;
        s.set_read_timeout(Some(3 * SECOND)).unwrap();
        s.set_nodelay(true).unwrap();
        tungstenite::accept(s).unwrap()
    });
    let s = TcpStream::connect(address).unwrap();
    s.set_read_timeout(Some(3 * SECOND)).unwrap();
    s.set_nodelay(true).unwrap();
    let (ws, _) = tungstenite::client(format!("ws://{address}/"), s).unwrap();
    ws.get_ref().set_read_timeout(Some(4 * MS)).unwrap();
    (ws, peer)
}
pub(super) fn msg(ws: &mut WebSocket<TcpStream>) -> Value {
    serde_json::from_str(ws.read().unwrap().to_text().unwrap()).unwrap()
}

#[test]
fn bidirectional_pcm_replay() {
    let dir = Temp::new("replay");
    let input = dir.0.join("input");
    let output = dir.0.join("reply");
    let audio: Vec<u8> = match env::var_os("DOUBAO_TEST_PCM") {
        Some(path) => fs::read(path).unwrap(),
        None => (0..1922).map(|n| (n % 251) as u8).collect(),
    };
    let frame_count = audio.len().div_ceil(FRAME);
    assert!(frame_count >= 4);
    fs::write(&input, &audio).unwrap();
    let (mut client, peer) = pair();
    let server = thread::spawn(move || {
        let mut socket = peer.join().unwrap();
        let create = msg(&mut socket);
        assert_eq!(create["type"], "session.create");
        assert_eq!(create["session"]["model"], "1.2.6.1");
        assert_eq!(
            create["session"]["audio"]["output"]["format"],
            json!({"type":"pcm_s16le","rate":24000})
        );
        assert_eq!(
            create["session"]["audio"]["input"]["format"],
            json!({"type":"pcm","rate":16000})
        );
        send(
            &mut socket,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        let first = Instant::now();
        let mut bytes = Vec::new();
        for i in 0..frame_count {
            let part = msg(&mut socket);
            assert_eq!(part["type"], "input_audio_buffer.append");
            let b = B64.decode(part["audio"].as_str().unwrap()).unwrap();
            assert_eq!(b.len(), FRAME);
            bytes.extend(b);
            if i == 0 {
                socket.send(Message::Ping(vec![42])).unwrap();
                assert_eq!(socket.read().unwrap(), Message::Pong(vec![42]));
            }
        }
        assert!(first.elapsed() >= (frame_count as u32 - 2) * PERIOD);
        eprintln!(
            "REPLAY frames={frame_count} elapsed_ms={}",
            first.elapsed().as_millis()
        );
        assert_eq!(&bytes[..audio.len()], audio);
        assert!(bytes[audio.len()..].iter().all(|b| *b == 0));
        assert_eq!(msg(&mut socket)["type"], "input_audio_buffer.commit");
        for event in [
            json!({"type":"input_audio_buffer.committed"}),
            json!({"type":"response.output_audio.started"}),
            json!({"type":"response.output_audio.delta","delta":B64.encode([1,2,3,4])}),
            json!({"type":"response.output_audio.delta","delta":B64.encode([5,6])}),
            json!({"type":"response.output_audio.done"}),
            json!({"type":"response.done"}),
        ] {
            send(&mut socket, event.to_string()).unwrap();
        }
        loop {
            let m = msg(&mut socket);
            if m["type"] == "session.close" {
                break;
            }
            assert_eq!(m["type"], "input_audio_buffer.append");
        }
        send(&mut socket, r#"{"type":"session.closed"}"#).unwrap();
        let _ = socket.read();
    });
    let mut source = Source::Pcm(File::open(input).unwrap());
    let mut sink = Output::default();
    sink.raw = Some(File::create(&output).unwrap());
    run(
        &mut client,
        "test",
        &mut source,
        &mut sink,
        Conversation::Once,
    )
    .unwrap();
    server.join().unwrap();
    assert_eq!(fs::read(output).unwrap(), [1, 2, 3, 4, 5, 6]);
}

#[test]
fn player_eof_does_not_wait_for_billing_or_session_close() {
    let dir = Temp::new("drain");
    let input = dir.0.join("input");
    let played = dir.0.join("played");
    let drained = dir.0.join("drained");
    fs::write(&input, [7u8; FRAME * 4]).unwrap();
    let mut child = Command::new("sh")
        .args(["-ec", r#"cat > "$1"; : > "$2""#, "test-player"])
        .arg(&played)
        .arg(&drained)
        .stdin(Stdio::piped())
        .spawn()
        .unwrap();
    nonblocking(child.stdin.as_mut().unwrap().as_raw_fd()).unwrap();
    let mut out = Output::default();
    out.player = Some(child);
    let mut source = Source::Pcm(File::open(input).unwrap());
    let (mut client, peer) = pair();
    let server = thread::spawn(move || {
        let mut socket = peer.join().unwrap();
        assert_eq!(msg(&mut socket)["type"], "session.create");
        send(
            &mut socket,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        while msg(&mut socket)["type"] != "input_audio_buffer.commit" {}
        for _ in 0..4 {
            let data = B64.encode([8, 0, 248, 255].repeat(6144));
            send(
                &mut socket,
                json!({"type":"response.output_audio.delta","delta":data}).to_string(),
            )
            .unwrap();
        }
        send(&mut socket, r#"{"type":"response.output_audio.done"}"#).unwrap();
        // Delay the usage event. The player should already have consumed the last sample.
        let deadline = Instant::now() + SECOND;
        while !drained.exists() && Instant::now() < deadline {
            assert_eq!(msg(&mut socket)["type"], "input_audio_buffer.append");
        }
        let early_eof = drained.exists();
        send(&mut socket, r#"{"type":"response.done"}"#).unwrap();
        while msg(&mut socket)["type"] != "session.close" {}
        send(&mut socket, r#"{"type":"session.closed"}"#).unwrap();
        let _ = socket.read();
        early_eof
    });
    run(
        &mut client,
        "test",
        &mut source,
        &mut out,
        Conversation::Once,
    )
    .unwrap();
    assert!(
        server.join().unwrap(),
        "playback pipe still open before response.done"
    );
    assert_eq!(fs::read(played).unwrap(), [2, 0, 254, 255].repeat(6144 * 4));
}

#[test]
fn failed_handshake_never_opens_microphone() {
    let (mut client, peer) = pair();
    let mut socket = peer.join().unwrap();
    send(&mut socket, r#"{"type":"error","error":{"code":"401"}}"#).unwrap();
    let mut source = Source::Speaker(None);
    assert_eq!(
        run(
            &mut client,
            "test",
            &mut source,
            &mut Output::default(),
            Conversation::Once
        ),
        Err("service error")
    );
    assert!(matches!(source, Source::Speaker(None)));
    assert_eq!(msg(&mut socket)["type"], "session.create");
}

#[test]
fn cancellation_aborts_and_closes_session() {
    let d = Temp::new("cancel");
    let input = d.0.join("input");
    fs::write(&input, [7u8; FRAME * 3]).unwrap();
    let (mut client, peer) = pair();
    let server = thread::spawn(move || {
        let mut socket = peer.join().unwrap();
        assert_eq!(msg(&mut socket)["type"], "session.create");
        send(
            &mut socket,
            r#"{"type":"session.created","session":{"id":"cancel"}}"#,
        )
        .unwrap();
        assert_eq!(msg(&mut socket)["type"], "input_audio_buffer.append");
        send(&mut socket, r#"{"type":"response.canceled"}"#).unwrap();
        while msg(&mut socket)["type"] != "session.close" {}
        send(&mut socket, r#"{"type":"session.closed"}"#).unwrap();
        let _ = socket.read();
    });
    let mut src = Source::Pcm(File::open(input).unwrap());
    assert_eq!(
        run(
            &mut client,
            "test",
            &mut src,
            &mut Output::default(),
            Conversation::Once
        ),
        Err("answer canceled")
    );
    server.join().unwrap();
}

#[test]
fn native_adapter_absent_by_default() {
    assert!(lx06::verify().is_err());
}

#[test]
fn one_session_two_answers_then_exit_no_third_answer() {
    let d = Temp::new("many");
    let input = d.0.join("ask");
    let output = d.0.join("reply");
    fs::write(&input, [7u8; FRAME * 4]).unwrap();
    let next = || File::open(&input).unwrap();
    let (mut client, peer) = pair();
    let server = thread::spawn(move || {
        let mut socket = peer.join().unwrap();
        assert_eq!(msg(&mut socket)["type"], "session.create");
        send(
            &mut socket,
            r#"{"type":"session.created","session":{"id":"same"}}"#,
        )
        .unwrap();
        for n in 1..=3u8 {
            if n > 1 {
                assert_eq!(msg(&mut socket)["type"], "input_audio_unmute.commit");
            }
            for _ in 0..4 {
                assert_eq!(msg(&mut socket)["type"], "input_audio_buffer.append");
            }
            assert_eq!(msg(&mut socket)["type"], "input_audio_buffer.commit");
            if n == 3 {
                send(&mut socket, r#"{"type":"conversation.item.input_audio_transcription.completed","transcript":"退出豆包。"}"#).unwrap();
                break;
            }
            for event in [
                json!({"type":"input_audio_buffer.committed"}),
                json!({"type":"response.output_audio.started"}),
                json!({"type":"response.output_audio.delta","delta":B64.encode([n, 0])}),
                json!({"type":"response.output_audio.done"}),
                json!({"type":"response.done"}),
            ] {
                send(&mut socket, event.to_string()).unwrap();
            }
            loop {
                let v = msg(&mut socket);
                if v["type"] == "input_audio_mute.commit" {
                    break;
                }
                assert_eq!(v["type"], "input_audio_buffer.append");
            }
        }
        loop {
            let v = msg(&mut socket);
            if v["type"] == "session.close" {
                break;
            }
            assert_eq!(v["type"], "input_audio_buffer.append");
        }
        send(&mut socket, r#"{"type":"session.closed"}"#).unwrap();
        let _ = socket.read();
    });
    let mut src = Source::Pcm(next());
    let mut sink = Output::default();
    sink.raw = Some(File::create(&output).unwrap());
    let mode = Conversation::Replay(VecDeque::from([next(), next(), next()]));
    run(&mut client, "test", &mut src, &mut sink, mode).unwrap();
    server.join().unwrap();
    assert_eq!(fs::read(output).unwrap(), [1, 0, 2, 0]);
}

#[test]
fn between_turns_rejects_old_audio_closes_and_cancellations() {
    for event in [
        r#"{"type":"session.closed"}"#,
        r#"{"type":"response.output_audio.delta","delta":"AAA="}"#,
        r#"{"type":"response.canceled"}"#,
        r#"{"type":"error","code":500}"#,
    ] {
        let (mut client, peer) = pair();
        let mut server = peer.join().unwrap();
        send(&mut server, r#"{"type":"input_audio_mute.committed"}"#).unwrap();
        send(&mut server, event).unwrap();
        assert!(check_between_turns(&mut client).is_err());
    }
}

// Explicit maintainer test only. Uses two pre-synthesized PCM files, never
// the microphone. Normal cargo test has no credentials and stays offline.
#[test]
#[ignore = "calls the Doubao service and consumes quota"]
fn live_two_turn_pcm() {
    let root = std::path::PathBuf::from(env::var_os("DOUBAO_SYNTH_DIR").unwrap());
    let mut src = Source::Pcm(File::open(root.join("first.pcm")).unwrap());
    let mode = Conversation::Replay(VecDeque::from([File::open(root.join("next.pcm")).unwrap()]));
    let mut out = Output::default();
    out.raw = Some(
        OpenOptions::new()
            .write(true)
            .mode(0o600)
            .create_new(true)
            .open(root.join("reply.pcm"))
            .unwrap(),
    );
    let key = secret(&env::var("DOUBAO_KEY_FILE").unwrap()).unwrap();
    let mut ws = connect(&key).unwrap();
    drop(key);
    run(
        &mut ws,
        "zh_female_vv_jupiter_bigtts",
        &mut src,
        &mut out,
        mode,
    )
    .unwrap();
}
