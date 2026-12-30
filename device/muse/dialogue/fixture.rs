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

fn wait_for_orange() -> WakeLight {
    fs::write("pixels", "").unwrap();
    let worker = WakeLight::start().unwrap();
    let t = Instant::now();
    loop {
        assert!(!Path::new(LEASE).exists() && !Path::new(BUSY).exists());
        let pixels = fs::read_to_string("pixels").unwrap();
        if pixels.contains("1 0x003cc8") {
            assert!(pixels.contains("16 0x000920\n17 0x001a58\n0 0x003cc8"));
            // 本机 AW20054 的 led_rgb 按 0xBBGGRR 排列。红色在最低字节。
            assert!(!pixels.contains("0xc83c00"));
            assert!(!pixels.contains("0x00c800"));
            return worker;
        }
        assert!(t.elapsed() < MS * 1800, "没有看到橙色跑马灯 {pixels}");
        sleep(MS * 10);
    }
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
        std::env::set_var("LX06_MUSE_EVENT", &event);
        let t = Trigger::parse(wake, event, parent, ms).unwrap();
        let waiting = if case == "native" {
            // 连接失败时回收等待灯。若此时静音，灯环也应自行退出。
            drop(wait_for_orange());
            assert!(!Path::new(INDICATOR).exists());
            let mut lamp = wait_for_orange();
            fs::write(MUTE, "1").unwrap();
            wait_worker(&mut lamp.0);
            assert!(lamp.0.wait().unwrap().success());
            fs::remove_file(MUTE).unwrap();
            assert!(!Path::new(INDICATOR).exists());
            let lamp = wait_for_orange();
            assert!(!socket.exists());
            let prompt = include_bytes!("wake_wait.pcm");
            let check = || {
                assert!(
                    !socket.exists() && !Path::new(LEASE).exists() && !Path::new(BUSY).exists()
                );
                t.verify()
            };
            // 播放器故意等待模拟的发信和查询，再读完整段音频。串行实现会超时。
            let wait_for_player = || {
                let started = Instant::now();
                while !Path::new("player_ready").exists() {
                    assert!(started.elapsed() < MS * 2000);
                    sleep(MS * 5);
                }
                assert!(!Path::new("player_finished").exists());
            };
            for mute in [false, true] {
                let result: R<()> = wake_mail::with_cue(&check, |begin, alive| {
                    begin()?;
                    wait_for_player();
                    if mute {
                        fs::write(MUTE, "1").unwrap();
                        alive()?;
                    }
                    Err("mail_auth")
                });
                if mute {
                    assert_eq!(result, Err("muted_or_cancelled"));
                    fs::remove_file(MUTE).unwrap();
                } else {
                    assert_eq!(result, Err("mail_auth"));
                }
                assert!(!Path::new("player_finished").exists());
                fs::remove_file("player_ready").unwrap();
            }
            fs::write("player_failure", "1").unwrap();
            assert!(wake_mail::with_cue(&check, |begin, _| begin()).is_err());
            fs::remove_file("player_failure").unwrap();
            assert!(!Path::new("player_finished").exists());
            println!("WAKE_CANCEL_BOTH_OK");
            wake_mail::with_cue(&check, |begin, alive| {
                begin()?;
                wait_for_player();
                alive()?;
                assert_eq!(begin(), Err("duplicate_cue"));
                assert!(!Path::new("player_finished").exists());
                fs::write("simulated_poll", "ready").unwrap();
                Ok(())
            })
            .unwrap();
            assert!(Path::new("player_finished").exists());
            println!("WAKE_MAIL_AND_POLL_DURING_CUE_OK");
            assert_eq!(fs::read("waiting.pcm").unwrap(), prompt.as_slice());
            println!("LOCAL_WAIT_CUE_NO_CAPTURE_OK");
            send_pcm(&mut source);
            println!("ORANGE_WAIT_NO_CAPTURE_OK");
            Some(lamp)
        } else {
            None
        };
        let mut device = Live::acquire(&s, t, waiting).unwrap();
        assert_eq!(device.overlap.enabled, NATIVE_DUPLEX);
        device.overlap.enabled = case == "native";
        send_pcm(&mut source);
        assert!(device.sock.recv(&mut [0; 320]).is_err());
        if case == "no_led" || case == "bad_cue" {
            assert!(device.begin(Vec::new()).is_err(), "{case}");
            assert!(fs::read_to_string(LEASE).unwrap().ends_with(" pending\n"));
            send_pcm(&mut source);
            assert!(device.sock.recv(&mut [0; 320]).is_err());
        } else {
            let greeting = if case == "native" {
                vec![42; FRAME]
            } else {
                Vec::new()
            };
            device
                .begin(greeting)
                .unwrap_or_else(|reason| panic!("{case} {reason}"));
            let opening = fs::read("opening.pcm").unwrap();
            if case == "native" {
                let pixels = fs::read_to_string("pixels").unwrap();
                assert!(pixels.contains("off muse-wait\nring 0x00c800"));
                let lead = LEAD_MS * 48;
                assert!(opening[..lead].iter().all(|&v| v == 0));
                assert_eq!(opening[lead..lead + FRAME], [42; FRAME]);
                assert_eq!(
                    opening[lead + FRAME..],
                    vec![0; ECHO_TAIL.as_millis() as usize * 48]
                );
                println!("MUSE_GREETING_BEFORE_CAPTURE_OK");
            } else {
                assert_eq!(opening, ready_chime());
            }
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
