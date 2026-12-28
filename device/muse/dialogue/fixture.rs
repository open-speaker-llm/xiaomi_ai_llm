// 仅在独立的本机测试副本中编译。数据从 C 的转发函数经 Unix 套接字进入 Live。
use super::*;

fn send_pcm(source: &mut Child) {
    send_kind(source, b'x');
}
fn send_kind(source: &mut Child, kind: u8) {
    source.stdin.as_mut().unwrap().write_all(&[kind]).unwrap();
    let mut ack = [0];
    source
        .stdout
        .as_mut()
        .unwrap()
        .read_exact(&mut ack)
        .unwrap();
    assert_eq!(ack, *b"y");
}

#[test]
fn local_audio_path() {
    let mut source = Command::new("./source")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let s = Session {
        node: "gadget-000001".into(),
        owner: "offline".into(),
        id: String::new(),
        token: String::new(),
    };
    let dir = Path::new(".");
    let wake_file = dir.join("physical-wake");
    let parent = std::process::id();
    let socket = dir.join(format!("duplex-{parent}.sock"));
    for case in [
        "no_led", "bad_cue", "mute", "wake", "disabled", "led_lost", "expired", "native",
    ] {
        let ms = mono_ms().unwrap();
        let wake = format!("{} {ms}", source.id());
        let event = format!("{parent} local {}", ms as u32);
        fs::write("case", case).unwrap();
        fs::write(&wake_file, format!("{wake}\n")).unwrap();
        fs::write(PENDING, format!("LX06_MUSE_V1 {event}\nmuse\n")).unwrap();
        fs::write("private/dialogue.enabled", "LX06_MUSE_DIALOGUE_V1\n").unwrap();
        std::env::set_var("LX06_MUSE_WAKE", &wake);
        let t = Trigger::parse(wake, event, parent, ms).unwrap();
        let mut device = Live::acquire(&s, t).unwrap();
        assert_eq!(device.overlap.enabled, NATIVE_DUPLEX);
        device.overlap.enabled = case == "native";
        send_pcm(&mut source);
        assert!(device.sock.recv(&mut [0; 320]).is_err());
        if case == "no_led" || case == "bad_cue" {
            assert!(device.begin().is_err(), "{case}");
            assert!(fs::read_to_string(LEASE).unwrap().ends_with(" pending\n"));
            send_pcm(&mut source);
            assert!(device.sock.recv(&mut [0; 320]).is_err());
        } else {
            device
                .begin()
                .unwrap_or_else(|reason| panic!("{case} {reason}"));
            assert!(dir.join("cue_ok").is_file());
            fs::remove_file("cue_ok").unwrap();
            assert!(fs::read_to_string(LEASE).unwrap().ends_with(" muse\n"));
            send_pcm(&mut source);
            device.pump(false).unwrap();
            let frame = device.next_frame().unwrap().unwrap();
            assert!(frame[100..].iter().all(|byte| *byte == 7));
            assert!(device.next_frame().unwrap().is_none());
            send_pcm(&mut source);
            device.pump(true).unwrap();
            assert!(device.next_frame().unwrap().is_none());
            device.pump(false).unwrap();
            // 模拟播放前残留的麦克风帧和音箱自身的回声，均不得发往云端。
            send_pcm(&mut source);
            device.pump(false).unwrap();
            device.enqueue(&frame).unwrap();
            assert!(
                device.next_frame().unwrap().is_none(),
                "播放前的残留音频未丢弃"
            );
            send_pcm(&mut source);
            device.pump(false).unwrap();
            assert!(device.playing() && Path::new(PLAYING).is_file());
            assert!(device.next_frame().unwrap().is_none(), "播放时回声进入上行");
            if case == "native" {
                // 用与 C 端同频的合成波模拟扬声器回采，包含不同增益和延迟。
                let mut reply = [0u8; FRAME];
                for (i, sample) in reply.chunks_exact_mut(2).enumerate() {
                    let v = ((i as i16 % 120 - 60).abs() - 30) * 400;
                    sample.copy_from_slice(&v.to_le_bytes());
                }
                let started = device.out.first_write.unwrap();
                while started.elapsed() < AEC_START + MS * 320 {
                    sleep(MS * 40);
                    send_kind(&mut source, b'e');
                    device.enqueue(&reply).unwrap();
                    device.pump(false).unwrap();
                    assert!(device.next_frame().unwrap().is_none(), "同源回声被放行");
                }
                assert!(device.playing() && !device.input_paused());
                assert_eq!(device.overlap.frames, 0);
                send_kind(&mut source, b'n');
                device.pump(false).unwrap();
                assert!(device.next_frame().unwrap().is_none());
                device.pump(true).unwrap();
                assert!(device.next_frame().unwrap().is_none());
                device.pump(false).unwrap();
                send_kind(&mut source, b'n');
                device.pump(false).unwrap();
                assert!(device.next_frame().unwrap().is_none(), "暂停前的声音被补发");
                send_kind(&mut source, b'n');
                device.pump(false).unwrap();
                device.enqueue(&reply).unwrap();
                let captured = device.next_frame().unwrap().unwrap();
                assert!(captured[100..].iter().any(|byte| *byte != 0));
                assert_eq!(device.overlap.frames, 1);
                send_kind(&mut source, b'n');
                device.pump(false).unwrap();
                device.speech_started();
                assert!(!device.playing() && !Path::new(PLAYING).exists());
                assert_eq!(device.overlap.interruptions, 1);
                assert!(device.next_frame().unwrap().is_some(), "打断后的人声丢失");
                for prev_near in [true, false, false] {
                    send_kind(&mut source, b'e');
                    device.pump(false).unwrap();
                    assert_eq!(
                        device.next_frame().unwrap().is_some(),
                        prev_near,
                        "打断后尾音"
                    );
                }
                println!("ECHO_REFERENCE_REJECTED_NEAR_ACCEPTED");
                // 下一次播放重新进入保护期，保护期内静音立即终止。
                device.enqueue(&frame).unwrap();
                device.pump(false).unwrap();
                assert!(device.input_paused());
                println!("ECHO_CONVERGE_AND_INTERRUPT_OK");
            } else if case == "mute" {
                let began = Instant::now();
                while device.playing() {
                    sleep(MS * 20);
                    send_pcm(&mut source);
                    device.pump(false).unwrap();
                    assert!(device.next_frame().unwrap().is_none(), "尾音进入上行");
                    assert!(began.elapsed() < MS * 2500);
                }
                assert!(began.elapsed() >= MS * 700);
                device.pump(false).unwrap();
                send_pcm(&mut source);
                device.pump(false).unwrap();
                assert!(device.next_frame().unwrap().is_some());
                println!("ECHO_BLOCKED_RESUMED");
            } else {
                device.interrupt();
                assert!(device.next_frame().unwrap().is_none());
            }
            match case {
                "mute" | "native" => fs::write(MUTE, "1").unwrap(),
                "wake" => fs::write(&wake_file, "12 20\n").unwrap(),
                "disabled" => fs::remove_file("private/dialogue.enabled").unwrap(),
                "led_lost" => {
                    let led = device.led.as_mut().unwrap();
                    led.kill().unwrap();
                    led.wait().unwrap();
                }
                "expired" => device.renewed -= Duration::from_secs(3),
                _ => unreachable!(),
            }
            assert!(device.pump(false).is_err(), "{case}");
        }
        device.shutdown();
        device.shutdown();
        for path in [
            Path::new(LEASE),
            Path::new(PLAYING),
            Path::new(BUSY),
            Path::new(INDICATOR),
            &socket,
        ] {
            assert!(!path.exists(), "{case} {:?}", path);
        }
        if case == "mute" || case == "native" {
            fs::remove_file(MUTE).unwrap()
        }
        println!("LOCAL_AUDIO_OK {case}");
    }
    source.stdin.take();
    assert!(source.wait().unwrap().success());
}
