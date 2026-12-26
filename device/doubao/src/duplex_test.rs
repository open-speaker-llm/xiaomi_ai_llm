use super::*;
use crate::tests::{msg, pair};
use serde_json::json;
use std::process::{Command, Stdio};
use std::{env, fs};

#[derive(Default)]
struct Fake {
    transitions: Vec<bool>,
}
impl Input for Fake {
    fn check_live(&mut self) -> Result<()> {
        Ok(())
    }
    fn block(&mut self, _: &mut [u8; 320]) -> Result<bool> {
        Ok(false)
    }
    fn set_playing(&mut self, on: bool) -> Result<()> {
        self.transitions.push(on);
        Ok(())
    }
}
fn player() -> Output {
    let mut out = Output::default();
    let child = Command::new("cat")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .spawn()
        .unwrap();
    super::super::nonblocking(std::os::fd::AsRawFd::as_raw_fd(
        child.stdin.as_ref().unwrap(),
    ))
    .unwrap();
    out.player = Some(child);
    out
}
#[test]
fn long_reply_barge_drops_pipe_and_stale_deltas() {
    let mut mic = Fake::default();
    let mut reply = Reply::default();
    let mut out = player();
    let a = "a".to_string();
    let b = "b".to_string();
    reply
        .event(Event::SpeechStart(a.clone()), &mut out, &mut mic)
        .unwrap();
    reply
        .event(Event::Started(Some(a.clone())), &mut out, &mut mic)
        .unwrap();
    for _ in 0..65 {
        reply
            .event(Event::Audio(vec![9; 48000]), &mut out, &mut mic)
            .unwrap();
    }
    assert_eq!(out.queued.len(), 65 * 48000);
    reply.event(Event::Done, &mut out, &mut mic).unwrap();
    reply.pump(&mut out, &mut mic).unwrap();
    assert!(reply.playing);
    reply
        .event(Event::SpeechStart(b.clone()), &mut out, &mut mic)
        .unwrap();
    assert!(out.player.is_none() && out.queued.is_empty() && !out.audio_done);
    assert_eq!(reply.barges, 1);
    for e in [
        Event::Audio(vec![0; 200]),
        Event::Started(Some(a)),
        Event::Audio(vec![5; 300]),
        Event::AudioDone,
        Event::Done,
    ] {
        reply.event(e, &mut out, &mut mic).unwrap();
    }
    assert_eq!(out.bytes, 0);
    out = player();
    reply
        .event(Event::Started(Some(b)), &mut out, &mut mic)
        .unwrap();
    reply
        .event(Event::Audio(vec![19; 160]), &mut out, &mut mic)
        .unwrap();
    assert_eq!(out.bytes, 160);
    reply.event(Event::Canceled, &mut out, &mut mic).unwrap();
    assert_eq!(mic.transitions, [true, false, true, false]);
}

struct ClockedInput {
    next: Instant,
    mute: Option<Instant>,
}
impl Input for ClockedInput {
    fn check_live(&mut self) -> Result<()> {
        if self.mute.is_some_and(|t| Instant::now() >= t) {
            Err("speaker muted")
        } else {
            Ok(())
        }
    }
    fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool> {
        if Instant::now() < self.next {
            return Ok(false);
        }
        dst.fill(0);
        self.next += 10 * MS;
        Ok(true)
    }
    fn set_playing(&mut self, _: bool) -> Result<()> {
        Ok(())
    }
}

fn replay_clocked(mute: bool) {
    let (mut ws, peer) = pair();
    ws.get_mut().set_read_timeout(Some(4 * MS)).unwrap();
    let server = std::thread::spawn(move || {
        let mut remote = peer.join().unwrap();
        assert_eq!(msg(&mut remote)["type"], "session.create");
        send(
            &mut remote,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        let mut frames = 0;
        loop {
            let m = msg(&mut remote);
            if m["type"] == "session.close" {
                send(&mut remote, r#"{"type":"session.closed"}"#).unwrap();
                break;
            }
            assert_eq!(m["type"], "input_audio_buffer.append");
            frames += 1;
            if !mute && frames == 1 {
                send(&mut remote,json!({"type":"conversation.item.input_audio_transcription.started","item_id":"a"}).to_string()).unwrap();
            }
            if !mute && frames <= 700 && frames % 50 == 0 {
                send(&mut remote,json!({"type":"conversation.item.input_audio_transcription.delta","item_id":"a"}).to_string()).unwrap();
            }
            assert!(frames < 1550, "silence did not stop input");
        }
        frames
    });
    let result = run(
        &mut ws,
        "test",
        || {
            Ok(ClockedInput {
                next: Instant::now(),
                mute: mute.then(|| Instant::now() + 150 * MS),
            })
        },
        &mut Output::default(),
    );
    let frames = server.join().unwrap();
    if mute {
        result.unwrap();
        assert!((3..12).contains(&frames));
    } else {
        result.unwrap();
        assert!((1445..1456).contains(&frames));
    }
}
#[test]
fn mute_stops_uplink_and_closes_session() {
    replay_clocked(true);
}

#[test]
fn spoken_exit_releases_capture_before_close_and_ignores_late_audio() {
    use std::sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    };
    struct Live(Arc<AtomicBool>);
    impl Input for Live {
        fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool> {
            dst.fill(0);
            Ok(true)
        }
        fn set_playing(&mut self, playing: bool) -> Result<()> {
            assert!(!playing, "no farewell after a local stop");
            Ok(())
        }
        fn check_live(&mut self) -> Result<()> {
            Ok(())
        }
    }
    impl Drop for Live {
        fn drop(&mut self) {
            self.0.store(true, Ordering::SeqCst);
        }
    }
    let released = Arc::new(AtomicBool::new(false));
    let observe = Arc::clone(&released);
    let (mut ws, peer) = pair();
    ws.get_mut().set_read_timeout(Some(4 * MS)).unwrap();
    let server = std::thread::spawn(move || {
        let mut remote = peer.join().unwrap();
        assert_eq!(msg(&mut remote)["type"], "session.create");
        send(
            &mut remote,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        for (kind, text) in [
            ("started", ""),
            ("delta", "退出豆包"),
            ("completed", "请不要退出豆包"),
            ("started", ""),
            ("completed", "退出，豆包。"),
        ] {
            assert_eq!(msg(&mut remote)["type"], "input_audio_buffer.append");
            let e = json!({"type":format!("conversation.item.input_audio_transcription.{kind}"),
                         "text":text, "delta":text,"item_id":"test"});
            send(&mut remote, e.to_string()).unwrap();
        }
        loop {
            let m = msg(&mut remote);
            if m["type"] == "session.close" {
                break;
            }
            assert_eq!(m["type"], "input_audio_buffer.append");
        }
        assert!(observe.load(Ordering::SeqCst));
        send(
            &mut remote,
            r#"{"type":"response.output_audio.started","question_id":"test"}"#,
        )
        .unwrap();
        send(
            &mut remote,
            r#"{"type":"response.output_audio.delta","delta":"AAA="}"#,
        )
        .unwrap();
        send(&mut remote, r#"{"type":"session.closed"}"#).unwrap();
        assert!(matches!(remote.read(), Ok(tungstenite::Message::Close(_))));
    });
    run(
        &mut ws,
        "test",
        || Ok(Live(released)),
        &mut Output::default(),
    )
    .unwrap();
    server.join().unwrap();
}
#[test]
#[ignore = "29 second real-time loopback, no service or microphone"]
fn fourteen_seconds_speaking_then_fifteen_seconds_quiet() {
    replay_clocked(false);
}

#[test]
fn queue_limit_does_not_end_capture_or_prevent_interrupt() {
    let mut mic = Fake::default();
    let mut reply = Reply::default();
    let mut out = player();
    for e in [
        Event::SpeechStart("a".into()),
        Event::Started(Some("a".into())),
        Event::Audio(vec![3; QUEUE_LIMIT]),
        Event::Audio(vec![2; 2400]),
    ] {
        reply.event(e, &mut out, &mut mic).unwrap();
    }
    assert!(reply.playing && reply.clipped);
    assert_eq!(out.queued.len(), QUEUE_LIMIT);
    reply
        .event(Event::SpeechStart("b".into()), &mut out, &mut mic)
        .unwrap();
    assert!(!reply.clipped && !reply.playing && out.queued.is_empty());
}
#[test]
fn parser_matches_only_whole_finals() {
    let final_exit = |event| {
        matches!(
            event,
            Event::SpeechFinal {
                intent: protocol::Intent::Exit | protocol::Intent::ExitAfterAck,
                ..
            }
        )
    };
    for (kind, text, exit) in [
        ("delta", "退出豆包", false),
        ("completed", "怎么退出豆包？", false),
        ("completed", "别退出豆包", false),
        ("completed", "退出豆包。", true),
        ("completed", "退出，豆包。", true),
        ("completed", "退 出 豆 包！", true),
        ("completed", "豆包，退出。", true),
        ("completed", "请退出豆包。", true),
        ("completed", "退出豆包吧。", true),
        ("completed", "退出豆包模式。", true),
        ("completed", "退出豆包。退出豆包。", true),
        ("completed", "退出豆宝", true),
        ("completed", "好的，先退出。", true),
        ("completed", "嗯，好，那就退出豆包吧！", true),
        ("completed", "请帮我退出豆包。", true),
        ("completed", "退出豆包啊。", true),
        ("completed", "豆包，先退出吧。", true),
        ("completed", "退出逗包。", true),
        ("completed", "好的，不聊了。", true),
        ("completed", "退出豆。", false),
        ("completed", "不聊", false),
        ("completed", "好的，先不要退出豆包。", false),
        ("completed", "那就先退出豆包再打开。", false),
        ("completed", "帮我解释“退出豆包”", false),
        ("completed", "退出淘宝", false),
        ("completed", "推出豆包", false),
        ("completed", "我先退出游戏", false),
        ("completed", "再见，豆包。", true),
        ("completed", "结束对话吧。", true),
        ("completed", "请不要退出豆包", false),
        ("completed", "我刚才说退出豆包怎么没反应", false),
        ("completed", "退出豆包后怎么再打开？", false),
        ("completed", "退出，豆包，这两个词是什么意思", false),
        ("completed", "你能退出豆包吗？", false),
        ("completed", "退出淘宝账号", false),
        ("completed", "再见怎么翻译", false),
        ("completed", "我不想结束对话", false),
    ] {
        let event = serde_json::json!({"type":format!("conversation.item.input_audio_transcription.{kind}"), "text":text});
        assert_eq!(
            final_exit(protocol::parse(&event.to_string()).unwrap()),
            exit,
            "kind={kind}, fixture={text}"
        );
    }
    let mut event = json!({"type":"conversation.item.input_audio_transcription.completed",
        "text":"  ", "transcript":"退出豆包"});
    assert!(final_exit(protocol::parse(&event.to_string()).unwrap()));
    event["text"] = json!("请不要退出豆包");
    assert!(!final_exit(protocol::parse(&event.to_string()).unwrap()));
}

#[test]
fn exit_after_an_answer_requires_a_complete_command() {
    // Synthetic examples only. No conversation text or recorded audio.
    for (phrase, should_exit) in [
        ("好，我记住了。退出豆包！", true),
        ("嗯，好的，知道了，退出豆包。", true),
        ("我记下了，那就请退出豆包吧。", true),
        ("明白了，谢谢你，结束对话。", true),
        ("谢谢，先关闭豆包。", true),
        ("好的，我记住了。", false),
        ("我记住了，先不要退出豆包。", false),
        ("知道了，你刚才是说退出豆包？", false),
        ("我记住了，怎么退出豆包？", false),
        ("我记住了，退出豆包后提醒我。", false),
        ("我记住了，“退出豆包”。", false),
        ("我记住了，退出淘宝。", false),
        ("我记住了，退出。", false),
        ("好的，请解释一下，退出豆包。", false),
        ("我会说谢谢，退出豆包。", false),
        ("谢谢，退出豆包是什么意思？", false),
    ] {
        let mut reply = Reply::default();
        let mut out = Output::default();
        out.raw = Some(fs::File::create("/dev/null").unwrap());
        let mut mic = Fake::default();
        for ev in [
            Event::SpeechStart("first".into()),
            asr_event("first", "completed", "请只回答水果"),
            Event::Started(Some("first".into())),
            Event::Audio(vec![0; 320]),
            Event::AudioDone,
        ] {
            assert_eq!(
                reply.event(ev, &mut out, &mut mic).unwrap(),
                Effect::Activity
            );
        }
        reply.pump(&mut out, &mut mic).unwrap();
        assert_eq!(mic.transitions, [true, false]);
        for ev in [
            Event::SpeechStart("next".into()),
            asr_event("next", "delta", "好"),
            asr_event("next", "delta", "退出豆包"),
        ] {
            assert_eq!(
                reply.event(ev, &mut out, &mut mic).unwrap(),
                Effect::Activity
            );
        }
        let pending = reply.pending.as_mut().unwrap();
        quiet(pending, 70);
        assert_eq!(pending.action(Instant::now() + 1300 * MS), Action::Wait);
        let end = reply
            .event(asr_event("next", "completed", phrase), &mut out, &mut mic)
            .unwrap();
        assert_eq!(end == Effect::Exit, should_exit, "{phrase}");
        assert!(reply.pending.is_none());
    }
}

#[test]
fn only_duplex_requests_second_pass_and_exit_hotwords() {
    let create = |duplex| {
        serde_json::from_str::<serde_json::Value>(&protocol::create("voice", duplex)).unwrap()
    };
    assert!(create(false)["session"].get("extension").is_none());
    let request = create(true);
    let extra = &request["session"]["extension"]["asr"]["extra"];
    assert_eq!(extra["enable_asr_twopass"], true);
    let context: serde_json::Value =
        serde_json::from_str(extra["context"].as_str().unwrap()).unwrap();
    assert_eq!(context["hotwords"][0]["word"], "退出豆包");
}

fn reply_text(id: &str, text: &str) -> Event {
    protocol::parse(
        &json!({"type":"response.output_text.done",
        "question_id":id,"text":text})
        .to_string(),
    )
    .unwrap()
}

#[test]
fn clear_farewell_closes_without_an_asr_command() {
    let mut reply = Reply::default();
    let mut mic = Fake::default();
    let mut out = Output::default();
    let mut handle = |event| reply.event(event, &mut out, &mut mic).unwrap();
    // The observed order is a non-command final, then text, then audio.
    handle(Event::SpeechStart("q".into()));
    handle(asr_event("q", "completed", "嗯，好啊。"));
    assert_eq!(handle(reply_text("q", "好的，再见。")), Effect::Farewell);
    assert_eq!(handle(reply_text("q", "好的，再见。")), Effect::Ignore);
    for phrase in [
        "再见",
        "拜拜啦",
        "好的，先退出。",
        "好嘞，下次再聊！",
        "好的，那我先退出啦，有需要随时叫我！",
        "祝你今天开心，再见！",
    ] {
        handle(Event::SpeechStart(phrase.into()));
        assert_eq!(
            handle(reply_text(phrase, phrase)),
            Effect::Farewell,
            "{phrase}"
        );
    }
    for phrase in [
        "再见的英语是 goodbye。",
        "《再见》是一首歌",
        "我没有退出",
        "确定要退出吗？",
        "好的，有需要随时找我。",
        "退出后还能重新打开。",
        "他说，再见。",
        "今天学习的词是，再见。",
        "再见面的时候再问我吧。",
        "你可以说“再见”。",
        "今天的天气不错。",
    ] {
        handle(Event::SpeechStart(phrase.into()));
        assert_eq!(
            handle(reply_text(phrase, phrase)),
            Effect::Ignore,
            "{phrase}"
        );
    }
}

#[test]
fn a_quote_or_explicit_negative_blocks_assistant_exit() {
    let mut r = Reply::default();
    let mut out = Output::default();
    let mut mic = Fake::default();
    let mut handle = |event| r.event(event, &mut out, &mut mic).unwrap();
    let bye = "好的，先退出。";
    handle(Event::SpeechStart("no_final".into()));
    handle(asr_event("no_final", "delta", "退出豆包"));
    assert_eq!(handle(reply_text("no_final", bye)), Effect::Farewell);
    handle(Event::SpeechStart("missing_id".into()));
    handle(asr_event("", "completed", "退出淘宝"));
    assert_eq!(handle(reply_text("missing_id", bye)), Effect::Farewell);
    for (id, question) in [
        ("1", "请说好的先退出"),
        ("2", "我不要退出豆包"),
        ("3", "退出淘宝账号"),
        ("4", "怎么退出豆包"),
        ("5", "请把再见翻译成英语"),
        ("6", "帮我翻译一下退出豆包"),
        ("7", "我记住了，退出豆包后怎么唤醒"),
        ("8", "千万不要，退出豆包"),
        ("9", "刚刚我说过，退出豆包。"),
        ("10", "请复述退出豆包"),
        ("11", "你知道如何退出豆包吗"),
        ("12", "我不是要结束本次对话"),
        ("13", "请解释一下“退出豆包”"),
        ("14", "退出淘宝，然后再重新登录"),
        ("15", "我想了解退出豆包的操作步骤"),
        ("16", "请说再见"),
        ("17", "退出豆包以后我还能继续问你吗"),
    ] {
        handle(Event::SpeechStart(id.into()));
        assert_eq!(
            handle(asr_event(id, "completed", question)),
            Effect::Activity
        );
        assert_eq!(handle(reply_text(id, bye)), Effect::Ignore);
    }
    assert_eq!(handle(reply_text("5", "退出豆包")), Effect::Ignore);
}

#[test]
fn compound_stop_requires_a_corresponding_farewell() {
    let mut reply = Reply::default();
    let mut out = Output::default();
    let mut mic = Fake::default();
    let mut send = |event| reply.event(event, &mut out, &mut mic).unwrap();
    let phrase = "今天就聊到这里，退出豆包，下次再聊。";
    let bye = "好的，那我先退出啦，有需要随时叫我！";
    for (id, response) in [
        ("a", "退出豆包后可以再次唤醒。"),
        ("b", "我没有退出。"),
        ("c", "确定要退出吗？"),
        ("d", "再见的英语是 goodbye。"),
        ("e", "好的。"),
    ] {
        send(Event::SpeechStart(id.into()));
        assert_eq!(send(asr_event(id, "completed", phrase)), Effect::Activity);
        assert_eq!(send(reply_text(id, response)), Effect::Ignore);
        assert_eq!(send(reply_text(id, bye)), Effect::Ignore);
    }
    send(Event::SpeechStart("cancel".into()));
    send(asr_event("cancel", "completed", phrase));
    send(Event::Canceled);
    assert_eq!(send(reply_text("cancel", bye)), Effect::Ignore);
    send(Event::SpeechStart("revised".into()));
    send(asr_event("revised", "completed", phrase));
    send(asr_event("revised", "completed", "请不要退出豆包"));
    assert_eq!(send(reply_text("revised", bye)), Effect::Ignore);
    send(Event::SpeechStart("last".into()));
    send(asr_event("last", "completed", phrase));
    send(Event::SpeechStart("new".into()));
    assert_eq!(send(reply_text("last", bye)), Effect::Ignore);
    assert_eq!(send(reply_text("new", bye)), Effect::Farewell);
    for (id, question, response) in [
        ("1", phrase, bye),
        ("2", "嗯，这个我清楚了，咱们退出豆包吧。", "好的，再见！"),
        ("3", "行，麻烦你现在退出豆包，谢谢。", "好的，先退出。"),
        ("4", "非常感谢，退出豆包了，拜拜。", "好嘞，下次再聊！"),
    ] {
        send(Event::SpeechStart(id.into()));
        assert_eq!(send(asr_event(id, "completed", question)), Effect::Activity);
        assert_eq!(send(reply_text("old", response)), Effect::Ignore);
        assert_eq!(send(reply_text("", response)), Effect::Ignore);
        assert_eq!(send(reply_text(id, response)), Effect::Exit, "{id}");
    }
}

#[test]
fn farewell_playback_never_reopens_uplink() {
    #[derive(Default)]
    struct Probe {
        stopped: bool,
        mute: bool,
        reason: Option<&'static str>,
        plays: Vec<bool>,
    }
    impl Input for Probe {
        fn check_live(&mut self) -> Result<()> {
            if self.mute && self.stopped {
                Err("speaker muted")
            } else {
                Ok(())
            }
        }
        fn stop_capture(&mut self, playing: bool) -> Result<()> {
            assert!(!self.stopped);
            assert_eq!(playing, self.plays.last().copied().unwrap_or(false));
            self.stopped = true;
            Ok(())
        }
        fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool> {
            assert!(!self.stopped, "no more PCM reads after the sign-off");
            dst.fill(0);
            Ok(true)
        }
        fn set_playing(&mut self, on: bool) -> Result<()> {
            self.plays.push(on);
            Ok(())
        }
        fn ended(&mut self, reason: &'static str) {
            self.reason = Some(reason)
        }
    }
    for order in [
        "text_first",
        "audio_first",
        "text_last",
        "no_audio",
        "muted",
        "new_wake",
    ] {
        let (mut ws, server) = pair();
        let mut remote = server.join().unwrap();
        let mut mic = Probe {
            mute: order == "muted",
            ..Probe::default()
        };
        let mut out = Output::default();
        let path = env::temp_dir().join(format!("lx06-goodbye-{}-{order}", std::process::id()));
        fs::File::create_new(&path).unwrap();
        out.simulated_player = Some(path.clone());
        let mut push = |v: serde_json::Value| send(&mut remote, v.to_string()).unwrap();
        let start =
            json!({"type":"conversation.item.input_audio_transcription.started","item_id":"q"});
        let header = json!({"type":"response.output_audio.started","question_id":"q"});
        let data = json!({"type":"response.output_audio.delta","delta":"AQI="});
        let done = json!({"type":"response.output_audio.done"});
        let bye =
            json!({"type":"response.output_text.done","question_id":"q","text":"好的，再见！"});
        push(start);
        push(
            json!({"type":"conversation.item.input_audio_transcription.completed","item_id":"q","text":"嗯好的"}),
        );
        if order == "audio_first" || order == "text_last" {
            push(header.clone());
            push(data.clone());
        }
        if order == "text_last" {
            push(done.clone());
            // Let a synchronous sink fully drain before the text arrives.
            out.simulated_player = None;
            out.raw = Some(fs::File::create(&path).unwrap());
        }
        push(bye);
        if order == "new_wake" {
            push(
                json!({"type":"conversation.item.input_audio_transcription.started","item_id":"new"}),
            );
        }
        if order == "text_first" {
            push(header);
        }
        if matches!(order, "text_first" | "audio_first") {
            push(data);
            push(done);
        }
        let t = Instant::now();
        let result = stream(&mut ws, &mut mic, &mut out);
        let pcm = fs::read(&path).unwrap();
        fs::remove_file(path).unwrap();
        if order == "muted" {
            assert_eq!(result, Err("speaker muted"));
            continue;
        }
        result.unwrap();
        assert_eq!(mic.reason, Some("exit"));
        assert!(mic.stopped || order == "text_last");
        assert!(t.elapsed() < 2 * SECOND);
        match order {
            "text_first" | "text_last" => assert_eq!(pcm, [1, 2]),
            "audio_first" => assert_eq!(pcm, [1, 2, 1, 2]),
            _ => assert!(pcm.is_empty()),
        }
    }
}

#[test]
fn standalone_soundalike_exits_on_current_final_even_during_playback() {
    for phrase in [
        "推出豆包",
        "退出都包",
        "退出淘宝",
        "请推出豆宝吧",
        "明白了，推出豆包",
    ] {
        let mut r = Reply::default();
        let mut out = Output::default();
        out.raw = Some(fs::File::create("/dev/null").unwrap());
        let mut mic = Fake::default();
        let mut handle = |event| r.event(event, &mut out, &mut mic).unwrap();
        handle(Event::SpeechStart("first".into()));
        handle(Event::Started(Some("first".into())));
        handle(Event::Audio(vec![0; 320]));
        handle(Event::SpeechStart("stop".into()));
        assert_ne!(handle(asr_event("stop", "delta", phrase)), Effect::Exit);
        assert_ne!(
            handle(asr_event("first", "completed", phrase)),
            Effect::Exit
        );
        assert_ne!(handle(asr_event("", "completed", phrase)), Effect::Exit);
        assert_eq!(handle(asr_event("stop", "completed", phrase)), Effect::Exit);
        assert_eq!(mic.transitions, [true, false]);
    }
}

#[test]
fn unrelated_mentions_and_other_app_instructions_do_not_exit() {
    let mut r = Reply::default();
    let mut out = Output::default();
    let mut mic = Fake::default();
    r.event(Event::SpeechStart("q".into()), &mut out, &mut mic)
        .unwrap();
    for phrase in [
        "明天会推出豆包吗",
        "请不要退出淘宝",
        "怎么退出淘宝",
        "退出淘宝账号",
        "退出淘宝再打开",
        "是谁推出豆包",
        "不是让你退出都包",
        "别推出豆宝",
        "我说的是推出豆包",
        "请帮我退出淘宝登录",
        "记住了不要退出豆包",
    ] {
        assert_eq!(
            r.event(asr_event("q", "completed", phrase), &mut out, &mut mic)
                .unwrap(),
            Effect::Activity,
            "{phrase}"
        );
    }
}

// Opt-in synthetic service test. No hardware capture, speaker or system mixer.
// Each generated question is scheduled from actual reply onset, so the second
// starts before response.done even on a slow connection.
struct Simulation {
    ended: Option<&'static str>,
    expect_farewell: bool,
    stopped: bool,
    phrases: [Vec<u8>; 3],
    start: Instant,
    next: Instant,
    due: Option<Instant>,
    index: usize,
    offset: usize,
    playing: bool,
    overlap: usize,
    replies: usize,
    path: std::path::PathBuf,
}
impl Input for &mut Simulation {
    fn stop_capture(&mut self, _: bool) -> Result<()> {
        assert!(!self.stopped);
        self.stopped = true;
        Ok(())
    }
    fn ended(&mut self, reason: &'static str) {
        self.ended = Some(reason);
    }
    fn check_live(&mut self) -> Result<()> {
        if self.start.elapsed() > 35 * SECOND {
            return Err("simulation timeout");
        }
        Ok(())
    }
    fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool> {
        assert!(!self.stopped);
        let now = Instant::now();
        if now < self.next {
            return Ok(false);
        }
        self.next += 10 * MS;
        if self.index < 3 && self.due.is_some_and(|t| now >= t) {
            if self.index == 1 && self.playing {
                self.overlap += 1;
            }
            let data = &self.phrases[self.index];
            let n = (data.len() - self.offset).min(dst.len());
            dst[..n].copy_from_slice(&data[self.offset..self.offset + n]);
            self.offset += n;
            if self.offset >= data.len() {
                self.index += 1;
                self.offset = 0;
                self.due = None;
            }
        }
        Ok(true)
    }
    fn set_playing(&mut self, on: bool) -> Result<()> {
        self.playing = on;
        if on {
            self.replies += 1;
            if self.replies > 2 + usize::from(self.expect_farewell) {
                return Err("unexpected third answer");
            }
            self.due = Some(
                Instant::now()
                    + if self.replies == 1 {
                        900 * MS
                    } else {
                        1700 * MS
                    },
            );
        } else if self.replies == 1 {
            // Keep the first response length so playback can be checked separately.
            eprintln!(
                "SYNTH_FIRST_BYTES={}",
                fs::metadata(&self.path).unwrap().len()
            );
        }
        Ok(())
    }
}

#[test]
#[ignore = "synthetic speech only, calls Doubao and consumes quota"]
fn synthetic_duplex() {
    let root = std::path::PathBuf::from(env::var("DOUBAO_SYNTH_DIR").unwrap());
    let phrases = ["long", "cut", "quit"].map(|p| fs::read(root.join(format!("{p}.pcm"))).unwrap());
    for phrase in &phrases {
        assert!(
            phrase.len() >= FRAME && phrase.len() % 2 == 0 && phrase.iter().any(|b| *b != 0),
            "missing synthetic speech"
        );
    }
    let k = super::super::secret(&env::var("DOUBAO_KEY_FILE").unwrap()).unwrap();
    let mut ws = super::super::connect(&k).unwrap();
    drop(k);
    let path = root.join(format!("reply-{}.pcm", std::process::id()));
    let mut out = Output::default();
    fs::File::create_new(&path).unwrap();
    out.simulated_player = Some(path.clone());
    let t = Instant::now();
    let mut sim = Simulation {
        ended: None,
        expect_farewell: env::var("DOUBAO_EXPECT_FAREWELL").is_ok_and(|s| s == "1"),
        stopped: false,
        phrases,
        start: t,
        next: t,
        due: Some(t + 300 * MS),
        index: 0,
        offset: 0,
        playing: false,
        overlap: 0,
        replies: 0,
        path,
    };
    run(
        &mut ws,
        "zh_female_vv_jupiter_bigtts",
        || {
            sim.next = Instant::now();
            Ok(&mut sim)
        },
        &mut out,
    )
    .unwrap();
    assert_eq!(sim.index, 3);
    assert_eq!(sim.ended, Some("exit"));
    assert!((11..300).contains(&sim.overlap));
    assert_eq!(sim.replies, 2 + usize::from(sim.expect_farewell));
    assert_eq!(sim.stopped, sim.expect_farewell);
    assert!(sim.start.elapsed() < 30 * SECOND);
    eprintln!(
        "SYNTHETIC_OK interrupted_ms={} pid={}",
        sim.overlap * 10,
        std::process::id()
    );
}

// Replay the terminal speech-start gap without a real service or microphone.
// The synthetic ASR stream revises the same item, as in the Seeduplex trace.
#[test]
fn missing_final_still_closes_on_stable_exit() {
    let (mut ws, peer) = pair();
    let server = std::thread::spawn(move || {
        let mut remote = peer.join().unwrap();
        assert_eq!(msg(&mut remote)["type"], "session.create");
        send(
            &mut remote,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        for (kind, delta) in [
            ("started", ""),
            ("delta", "退出"),
            ("delta", "退出豆"),
            ("delta", "退出豆包"),
            ("delta", "退出豆包。"),
            ("delta", "退出豆包"),
        ] {
            assert_eq!(msg(&mut remote)["type"], "input_audio_buffer.append");
            send(
                &mut remote,
                json!({
                    "type":format!("conversation.item.input_audio_transcription.{kind}"),
                    "item_id":"quit", "delta":delta
                })
                .to_string(),
            )
            .unwrap();
        }
        for n in 0..130 {
            let m = msg(&mut remote);
            if m["type"] == "session.close" {
                assert!(
                    n >= 35,
                    "a single interim result must not stop a conversation"
                );
                send(&mut remote, r#"{"type":"session.closed"}"#).unwrap();
                return true;
            }
            assert_eq!(m["type"], "input_audio_buffer.append");
        }
        false
    });
    let result = run(
        &mut ws,
        "test",
        || {
            Ok(ClockedInput {
                next: Instant::now(),
                mute: None,
            })
        },
        &mut Output::default(),
    );
    assert!(
        server.join().unwrap(),
        "a stable explicit exit was ignored without completed"
    );
    result.unwrap();
}

fn asr_event(id: &str, kind: &str, text: &str) -> Event {
    protocol::parse(
        &json!({
            "type":format!("conversation.item.input_audio_transcription.{kind}"),
            "item_id":id,"delta":text,"text":text
        })
        .to_string(),
    )
    .unwrap()
}

fn quiet(p: &mut Pending, n: usize) {
    for _ in 0..n {
        p.frame(&[0; FRAME]);
    }
}

#[test]
fn only_stable_named_exit_with_fresh_quiet_audio() {
    let t = Instant::now();
    for seq in [
        vec!["退出", "退出豆", "退出豆包", "退出豆包。", "退出豆包"],
        vec!["退", "出", "豆包"],
        vec!["请", "退出", "豆包", "吧"],
        vec!["退出，豆包。"],
    ] {
        let mut p = Pending::new(t);
        for text in seq {
            let Event::SpeechProgress { fragment, .. } = asr_event("a", "delta", text) else {
                panic!()
            };
            p.delta(fragment, t);
        }
        // Slow network and source stalls alone do not prove end of speech.
        assert_eq!(p.action(t + 3 * SECOND), Action::Wait);
        quiet(&mut p, 39);
        assert_eq!(p.action(t + 1100 * MS), Action::Wait);
        quiet(&mut p, 1);
        assert_eq!(p.action(t + 1099 * MS), Action::Wait);
        assert_eq!(p.action(t + 1100 * MS), Action::Exit);
    }
}

#[test]
fn correction_question_or_continuation_disarms_the_exit() {
    let t = Instant::now();
    for seq in [
        vec!["退出豆包", "退出豆包后怎么再打开"],
        vec!["退出豆包", "退出豆"],
        vec!["退出豆包", "吗"],
        vec!["请不要", "退出豆包"],
        vec!["别退出豆包"],
        vec!["你能退出豆包吗？"],
        vec!["怎么", "退出", "豆包"],
        vec!["退出豆包", ""],
        vec!["再见"],
        vec!["退出"],
    ] {
        let mut p = Pending::new(t);
        for text in seq {
            let Event::SpeechProgress { fragment, .. } = asr_event("a", "delta", text) else {
                panic!()
            };
            p.delta(fragment, t);
        }
        quiet(&mut p, 120);
        assert_ne!(p.action(t + 3 * SECOND), Action::Exit);
    }
    let mut p = Pending::new(t);
    p.delta(Some("退出豆包"), t);
    quiet(&mut p, 14);
    for _ in 0..80 {
        p.frame(&[0x42; FRAME]);
    }
    assert_eq!(p.action(t + 2 * SECOND), Action::Wait);
    quiet(&mut p, 100);
    assert_eq!(p.action(t + 4 * SECOND), Action::Wait);
}

#[test]
fn one_request_for_a_stalled_onset_does_not_imply_exit() {
    let t = Instant::now();
    for prefix in [None, Some("退出豆")] {
        let mut p = Pending::new(t);
        if prefix.is_some() {
            p.delta(prefix, t);
        }
        quiet(&mut p, 74);
        assert_eq!(p.action(t + 2 * SECOND), Action::Wait);
        quiet(&mut p, 1);
        assert_eq!(p.action(t + 2 * SECOND), Action::RequestFinal);
        assert_eq!(p.action(t + 5 * SECOND), Action::Wait);
    }
    let mut p = Pending::new(t);
    p.committed();
    quiet(&mut p, 100);
    assert_eq!(p.action(t + 3 * SECOND), Action::Wait);
}

#[test]
fn new_item_final_or_response_clears_pending_exit() {
    let mut r = Reply::default();
    let mut out = Output::default();
    let mut mic = Fake::default();
    macro_rules! event {
        ($ev:expr) => {
            r.event($ev, &mut out, &mut mic).unwrap()
        };
    }
    event!(Event::SpeechStart("a".into()));
    event!(asr_event("a", "delta", "退出豆包"));
    event!(Event::SpeechStart("b".into()));
    assert_eq!(event!(asr_event("a", "delta", "退出豆包")), Effect::Ignore);
    assert_eq!(
        event!(asr_event("a", "completed", "退出豆包")),
        Effect::Ignore
    );
    let p = r.pending.as_mut().unwrap();
    quiet(p, 60);
    assert_eq!(p.action(Instant::now() + 1300 * MS), Action::Wait);
    event!(asr_event("b", "delta", "退出豆包"));
    assert_eq!(
        event!(asr_event("b", "completed", "我没说退出豆包")),
        Effect::Activity
    );
    assert!(r.pending.is_none());
    assert_eq!(event!(asr_event("b", "delta", "退出豆包")), Effect::Ignore);
    event!(Event::SpeechStart("c".into()));
    event!(asr_event("c", "delta", "退出豆包"));
    event!(Event::Started(Some("c".into())));
    assert!(r.pending.is_none());
    event!(Event::SpeechStart("d".into()));
    assert_eq!(
        event!(asr_event("d", "completed", "退出豆包")),
        Effect::Exit
    );
}

#[test]
fn stalled_start_requests_one_final_then_accepts_real_exit() {
    let (mut ws, peer) = pair();
    let server = std::thread::spawn(move || {
        let mut remote = peer.join().unwrap();
        assert_eq!(msg(&mut remote)["type"], "session.create");
        send(
            &mut remote,
            r#"{"type":"session.created","session":{"id":"test"}}"#,
        )
        .unwrap();
        send(
            &mut remote,
            r#"{"type":"conversation.item.input_audio_transcription.started","item_id":"z"}"#,
        )
        .unwrap();
        let mut requested = false;
        for n in 0..180 {
            let m = msg(&mut remote);
            match m["type"].as_str().unwrap() {
                "input_audio_buffer.append" => {}
                "input_audio_buffer.commit" => {
                    assert!(!requested && n >= 75);
                    requested = true;
                    send(&mut remote, r#"{"type":"input_audio_buffer.committed"}"#).unwrap();
                    send(&mut remote,r#"{"type":"conversation.item.input_audio_transcription.completed","item_id":"z","text":"退出豆包。"}"#).unwrap();
                }
                "session.close" => {
                    assert!(requested);
                    send(&mut remote, r#"{"type":"session.closed"}"#).unwrap();
                    return;
                }
                _ => panic!("unexpected event"),
            }
        }
        panic!("no close after requested final");
    });
    run(
        &mut ws,
        "test",
        || {
            Ok(ClockedInput {
                next: Instant::now(),
                mute: None,
            })
        },
        &mut Output::default(),
    )
    .unwrap();
    server.join().unwrap();
}
