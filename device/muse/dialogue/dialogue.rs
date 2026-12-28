//! An ongoing audio-only Muse call. No input or output text is persisted.
use super::*;
use std::collections::VecDeque;
use std::time::Duration;

pub(crate) trait Duplex {
    fn check(&self) -> R<()>;
    // 空音频沿用双音。播完并确认设备仍可用后才能开始收音。
    fn begin(&mut self, greeting: Vec<u8>) -> R<()>;
    fn pump(&mut self, held: bool) -> R<()>;
    fn next_frame(&mut self) -> R<Option<[u8; FRAME]>>;
    fn enqueue(&mut self, data: &[u8]) -> R<()>;
    fn playing(&self) -> bool;
    // 播放中的灯环和静默计时独立于麦克风是否可以上行。
    fn input_paused(&self) -> bool {
        self.playing()
    }
    fn interrupt(&mut self);
    fn speech_started(&mut self) {
        self.interrupt();
    }
    fn shutdown(&mut self);
}
const IDLE: Duration = Duration::from_secs(15);
const BUFFER: usize = 48000 * 12;

// 限制自动扩容后的容量。只在现有空间不足时分配。
pub(crate) fn audio_reserve(len: usize, capacity: usize, incoming: usize) -> Option<usize> {
    let need = len.checked_add(incoming)?;
    if need > BUFFER {
        return None;
    }
    if need <= capacity {
        return Some(0);
    }
    Some((capacity * 2).clamp(need, BUFFER) - len)
}

fn identifier(v: &Value, key: &str) -> Option<String> {
    field(v, key).filter(|s| s.len() <= 128 && !s.contains('\0'))
}
fn exit_phrase(s: &str) -> bool {
    let s = s.trim_matches(|c: char| c.is_whitespace() || "，,。.!！".contains(c));
    let s = s.to_ascii_lowercase().replace(' ', "");
    matches!(
        s.as_str(),
        "退出muse"
            | "结束muse"
            | "关闭muse"
            | "退出缪斯"
            | "结束缪斯"
            | "关闭缪斯"
            | "结束对话"
            | "结束通话"
    )
}
// 只保留近期的去重记录。缓存容量不限制通话的轮数。
#[derive(Default)]
struct RecentIds<const N: usize>(VecDeque<String>);
impl<const N: usize> RecentIds<N> {
    fn contains(&self, id: &str) -> bool {
        self.0.iter().rev().any(|s| s == id)
    }
    fn remember(&mut self, id: String) {
        if self.0.len() == N {
            self.0.pop_front();
        }
        self.0.push_back(id);
    }
}
#[derive(Default)]
struct Turns {
    items: RecentIds<128>,
    stale: RecentIds<256>,
    item: Option<String>,
    provider: Option<String>,
    confirmed: bool,
    blocked: bool,
    continuation: bool,
    waiting: Vec<u8>,
    played: bool,
    turns: usize,
    delivered: usize,
    sent: u64,
    activity: Duration,
    reason: Option<&'static str>,
}
impl Turns {
    fn retire(&mut self) {
        if let Some(old) = self.provider.take() {
            self.stale.remember(old);
        }
        self.waiting = Vec::new();
        self.continuation = false;
    }
    fn push(&mut self, a: &mut impl Duplex, data: &[u8], now: Duration) -> R<()> {
        if !data.iter().any(|b| *b != 0) {
            return Ok(());
        }
        self.activity = now;
        if !self.played {
            self.delivered += 1;
            self.played = true
        }
        a.enqueue(data)
    }
    fn event(&mut self, a: &mut impl Duplex, e: &Value, now: Duration) -> R<()> {
        let kind = text(e, "type")?;
        let item = identifier(e, "item_id");
        match kind {
            "input_audio_buffer.speech_started" => {
                if let Some(ref i) = item {
                    if self.items.contains(i) {
                        return Ok(());
                    }
                    self.items.remember(i.clone());
                }
                a.speech_started();
                self.retire();
                self.item = item;
                self.played = false;
                self.confirmed = false;
                self.blocked = self.item.is_none();
                self.activity = now;
            }
            "input_audio_buffer.speech_stopped" if item.is_some() && item == self.item => {
                self.activity = now;
            }
            "conversation.item.input_audio_transcription.completed"
                if item.is_some() && item == self.item =>
            {
                if e["transcript"].as_str().is_some_and(exit_phrase) {
                    self.reason = Some("spoken_exit");
                }
            }
            "hatch.voice.input_suppressed" if item.is_some() && item == self.item => {
                a.interrupt();
                self.retire();
                self.item = None;
                self.confirmed = false;
                self.blocked = true;
            }
            "hatch.voice.turn_started" => {
                if self.item.is_none()
                    || item.is_none()
                    || identifier(e, "submission_message_id").is_none()
                {
                    return Ok(());
                }
                if self.item != item {
                    // A late turn can announce a previously unseen provider.
                    // Keep only audio already attributed to our primary reply.
                    if !self.confirmed || self.continuation {
                        if self.continuation {
                            a.interrupt();
                        }
                        self.retire();
                    }
                    self.blocked = true;
                    return Ok(());
                }
                self.blocked = false;
                if !self.confirmed {
                    self.confirmed = true;
                    self.turns += 1;
                    self.activity = now;
                    let held = std::mem::take(&mut self.waiting);
                    if !held.is_empty() {
                        self.push(a, &held, now)?;
                    }
                }
            }
            "conversation.item.added"
                if e["item"]["type"] == "session_control"
                    && e["item"]["name"]
                        .as_str()
                        .is_some_and(|s| s.trim().eq_ignore_ascii_case("stop"))
                    && identifier(&e["item"], "call_id").is_some() =>
            {
                self.reason = Some("remote_stop");
            }
            "response.done" | "response.completed" => {
                // A response boundary is not the end of the call.
            }
            _ => {}
        }
        if kind != "continuous_audio_video.delta" || self.sent == 0 {
            return Ok(());
        }
        let Some(id) = identifier(e, "response_id") else {
            return Ok(());
        };
        if self.stale.contains(&id) {
            return Ok(());
        }
        let Some(data) = audio_data(e)? else {
            return Ok(());
        };
        if data.iter().all(|b| *b == 0) {
            return Ok(());
        }
        if self.item.is_none() || (self.blocked && self.provider.as_ref() != Some(&id)) {
            self.stale.remember(id);
            return Ok(());
        }
        if self.provider.as_ref() != Some(&id) {
            let continuation = self.confirmed && self.played;
            if self.provider.is_some() && self.confirmed {
                a.interrupt();
            }
            self.retire();
            self.provider = Some(id);
            self.continuation = continuation;
        }
        if self.confirmed {
            self.push(a, &data, now)?;
        } else {
            let extra = audio_reserve(self.waiting.len(), self.waiting.capacity(), data.len())
                .ok_or("reply_buffer")?;
            self.waiting
                .try_reserve_exact(extra)
                .map_err(|_| "reply_buffer")?;
            self.waiting.extend_from_slice(&data);
        }
        Ok(())
    }
    fn silent(&self, now: Duration, playing: bool) -> bool {
        !playing && now.saturating_sub(self.activity) >= IDLE
    }
}

// 只在本次通话获准后、开放麦克风前接收一段问候。
// 它没有用户发言标识，不能作为普通回复进入多轮对话的队列。
#[derive(Default)]
struct Greeting {
    admitted: Duration,
    last_sound: Option<Duration>,
    provider: Option<String>,
    pcm: Vec<u8>,
    rejected: bool,
}
impl Greeting {
    const WAIT: Duration = Duration::from_millis(1600);
    const GAP: Duration = Duration::from_millis(360);
    const MAX_PCM: usize = 4 * 48000;
    fn finished(&self, now: Duration) -> bool {
        let elapsed = now.saturating_sub(self.admitted);
        self.rejected
            || elapsed >= Duration::from_secs(6)
            || match self.last_sound {
                Some(last) => now.saturating_sub(last) >= Self::GAP,
                None => elapsed >= Self::WAIT,
            }
    }
    fn collect(&mut self, e: &Value, now: Duration) -> R<()> {
        if self.finished(now) {
            return Ok(());
        }
        let Some(data) = audio_data(e)? else {
            return Ok(());
        };
        let silent = data.iter().all(|&v| v == 0);
        if silent && self.last_sound.is_none() {
            return Ok(());
        }
        let provider = identifier(e, "response_id");
        if self.last_sound.is_some() && self.provider != provider {
            return Ok(());
        }
        if self.pcm.len() + data.len() > Self::MAX_PCM {
            self.pcm = Vec::new();
            self.rejected = true;
            return Ok(());
        }
        if !silent {
            self.provider = provider;
            self.last_sound = Some(now);
        }
        self.pcm.extend_from_slice(&data);
        Ok(())
    }
}

#[derive(Default)]
struct State {
    turns: Turns,
    admission: Reply,
    greeting: Greeting,
    started: bool,
    lines: Vec<u8>,
}
impl State {
    fn receive(&mut self, pkt: Input, call: &str, a: &mut impl Duplex, now: Duration) -> R<()> {
        if pkt.id != 1 {
            return Err("stream_id");
        }
        if let Some(status) = pkt.status {
            if self.admission.http {
                return Err("second_status");
            }
            match status {
                200..=299 => self.admission.http = true,
                401 | 403 => return Err("voice_not_admitted"),
                402 | 429 => return Err("quota_or_rate_limit"),
                _ => return Err("voice_http"),
            }
        }
        if !self.admission.http || self.lines.len() + pkt.data.len() > 524288 {
            return Err("voice_framing");
        }
        // 完整事件直接借用接收包。仅跨包的半行需要缓存，拼完立即释放。
        for part in pkt.data.split_inclusive(|&b| b == b'\n') {
            if !part.ends_with(b"\n") {
                self.lines.extend_from_slice(part);
                break;
            }
            let mut prefix = std::mem::take(&mut self.lines);
            let raw = if prefix.is_empty() {
                part
            } else {
                prefix.extend_from_slice(part);
                &prefix[..]
            };
            if raw.iter().all(u8::is_ascii_whitespace) {
                continue;
            }
            let e: Value = serde_json::from_slice(raw).map_err(|_| "invalid_event")?;
            drop(prefix);
            let kind = text(&e, "type")?;
            match kind {
                "hatch.voice.session"
                | "error"
                | "hatch.voice.error"
                | "hatch.voice.switch_input_hold" => {
                    if kind == "hatch.voice.switch_input_hold" && !self.admission.ready {
                        return Err("early_hold");
                    }
                    self.admission.event(&e, call)?;
                    if kind == "hatch.voice.session" {
                        self.greeting.admitted = now;
                    }
                    if self.started && self.admission.held {
                        a.pump(true)?;
                    }
                }
                _ if !self.admission.ready => {
                    if kind == "conversation.item.added"
                        || audio_data(&e)?.is_some_and(|p| p.iter().any(|b| *b != 0))
                    {
                        return Err("media_before_session");
                    }
                }
                _ if !self.started && kind != "conversation.item.added" => {
                    if (e["call_id"].is_null() || e["call_id"] == call)
                        && (e["session_id"].is_null()
                            || e["session_id"].as_str() == self.admission.session.as_deref())
                    {
                        self.greeting.collect(&e, now)?;
                    }
                }
                _ => {
                    self.turns.event(a, &e, now)?;
                    if self.turns.reason.is_some() {
                        return Ok(());
                    }
                }
            }
        }
        if pkt.end {
            if !self.lines.is_empty() {
                return Err("truncated_event");
            }
            if !self.admission.ready {
                return Err("not_admitted");
            }
            self.turns.reason = Some("remote_end");
        }
        Ok(())
    }
    fn exchange(
        &mut self,
        w: &mut impl Channel,
        a: &mut impl Duplex,
        call: &str,
        node: &str,
    ) -> R<()> {
        w.event(json!({"type":"hatch.voice.call.start","call_id":call,"device_id":node,"call_media_type":"audio","proactive_greeting_enabled":true,"screen":false}))?;
        w.event(json!({"type":"hatch.voice.capability.offer","end_call_stop":1}))?;
        let zero = STANDARD.encode([0u8; FRAME]);
        let clock = Instant::now();
        let mut next = Duration::ZERO;
        loop {
            a.check()?;
            if let Some(pkt) = w.poll()? {
                self.receive(pkt, call, a, clock.elapsed())?;
            }
            if self.turns.reason.is_some() {
                return Ok(());
            }
            if !self.started {
                if (!self.admission.ready || self.admission.held)
                    && clock.elapsed() > Duration::from_secs(16)
                {
                    return Err("ready_timeout");
                }
                if !self.admission.ready
                    || self.admission.held
                    || !self.greeting.finished(clock.elapsed())
                {
                    continue;
                }
                a.check()?;
                if let Some(id) = self.greeting.provider.take() {
                    self.turns.stale.remember(id);
                }
                let pcm = std::mem::take(&mut self.greeting.pcm);
                let spoken = !pcm.is_empty();
                a.begin(pcm)?;
                println!("DIALOGUE_GREETING spoken={}", u8::from(spoken));
                self.started = true;
                self.turns.activity = clock.elapsed();
                next = self.turns.activity;
                println!("DIALOGUE_READY");
            }
            a.pump(self.admission.held)?;
            let now = clock.elapsed();
            if a.playing() {
                self.turns.activity = now
            }
            if self.turns.silent(now, a.playing()) {
                self.turns.reason = Some("silence");
                return Ok(());
            }
            if self.admission.held || a.input_paused() {
                // 服务端暂停及本地保护期间不补发积压的采集帧。
                next = now;
                continue;
            }
            if now < next {
                continue;
            }
            let encoded = match a.next_frame()? {
                Some(b) => {
                    self.turns.sent += 1;
                    STANDARD.encode(b)
                }
                None => zero.clone(),
            };
            a.check()?;
            w.event(json!({"type":"input_audio_buffer.append","audio":encoded,"send_timestamp_ms":millis()?}))?;
            next = (next + Duration::from_millis(40)).max(now);
        }
    }
}
pub(crate) fn run(w: &mut impl Channel, a: &mut impl Duplex, node: &str) -> R<()> {
    let id = uuid()?;
    let start = millis()?;
    a.check()?;
    w.open(&id)?;
    let mut s = State::default();
    let result = s.exchange(w, a, &id, node);
    a.shutdown();
    let mut end = json!({"call_id":id,"call_started_at":utc(start)?,"call_ended_at":utc(millis()?.max(start+1))?});
    if let Some(t) = s.admission.thread {
        end["thread_id"] = json!(t)
    }
    let ack = w.finish(end);
    w.close();
    println!(
        "DIALOGUE_END turns={} replies={} frames={} reason={} end_ack={}",
        s.turns.turns,
        s.turns.delivered,
        s.turns.sent,
        s.turns.reason.unwrap_or("stopped"),
        u8::from(ack.is_ok())
    );
    result?;
    ack
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::voice::sim::Device;
    const T: Duration = Duration::from_millis(20);
    fn begin(id: &str) -> Value {
        json!({"type":"input_audio_buffer.speech_started","item_id":id})
    }
    fn turn(id: &str) -> Value {
        json!({"type":"hatch.voice.turn_started","item_id":id,"submission_message_id":"s"})
    }
    fn audio(id: &str, val: u8) -> Value {
        json!({"type":"continuous_audio_video.delta","response_id":id,"audio_delta":{"audio_frames":STANDARD.encode([val;FRAME])}})
    }
    fn session(data: Value, code: i32) -> Input {
        Input {
            id: 1,
            status: Some(code),
            data: format!("{data}\n").into_bytes(),
            end: false,
        }
    }
    #[test]
    fn greeting_has_a_short_window_and_silence_does_not_extend_it() {
        let mut g = Greeting {
            admitted: T,
            ..Default::default()
        };
        let expiry = T + Greeting::WAIT;
        g.collect(&audio("silent", 0), expiry - T).unwrap();
        assert!(!g.finished(expiry - T));
        assert!(g.finished(expiry));
        g.collect(&audio("late", 1), expiry).unwrap();
        assert!(g.pcm.is_empty());
    }
    #[test]
    fn one_greeting_cannot_claim_a_user_turn_or_another_session() {
        let mut state = State::default();
        let mut dev = Device::default();
        let admitted = json!({"type":"hatch.voice.session","call_id":"ok","session_id":"s"});
        let mut wrong = audio("foreign", 8);
        wrong["session_id"] = json!("wrong");
        let mut wrong_call = audio("foreign", 9);
        wrong_call["call_id"] = json!("other");
        let mut pkt = session(admitted, 200);
        for e in [
            wrong,
            wrong_call,
            begin("unexpected"),
            turn("unexpected"),
            audio("a", 2),
            audio("b", 9),
            audio("a", 3),
        ] {
            writeln!(pkt.data, "{e}").unwrap();
        }
        state.receive(pkt, "ok", &mut dev, T).unwrap();
        assert_eq!(
            state.greeting.pcm,
            [vec![2; FRAME], vec![3; FRAME]].concat()
        );
        assert!(!state.greeting.finished(T + Greeting::GAP - T));
        assert!(state.greeting.finished(T + Greeting::GAP));
        assert_eq!(
            (state.turns.sent, state.turns.turns, state.turns.delivered),
            (0, 0, 0)
        );
        assert!(state.turns.item.is_none() && !dev.live && dev.heard.is_empty());
    }
    #[test]
    fn oversized_greeting_is_discarded_instead_of_playing_a_fragment() {
        let mut g = Greeting::default();
        let e = audio("open", 1);
        for _ in 0..=Greeting::MAX_PCM / FRAME {
            g.collect(&e, T).unwrap();
        }
        assert!(g.finished(T) && g.pcm.capacity() == 0);
    }
    #[test]
    fn only_incomplete_lines_are_retained() {
        let packet = |data: &[u8], end| Input {
            id: 1,
            status: None,
            data: data.to_vec(),
            end,
        };
        let mut state = State {
            started: true,
            ..State::default()
        };
        state.admission.http = true;
        state.admission.ready = true;
        state.turns.sent = 1;
        let mut dev = Device::default();
        dev.begin(Vec::new()).unwrap();
        let setup = format!("\r\n{}\n{}\n", begin("i"), turn("i"));
        let line = format!("{}\r\n", audio("r", 7));
        let cut = line.len() / 2;
        let first = setup + &line[..cut];
        state
            .receive(packet(first.as_bytes(), false), "ok", &mut dev, T)
            .unwrap();
        assert_eq!(state.lines, line.as_bytes()[..cut]);
        assert!(dev.heard.is_empty());
        let rest = format!("{}\n{line}", &line[cut..]);
        state
            .receive(packet(rest.as_bytes(), false), "ok", &mut dev, T)
            .unwrap();
        assert_eq!(dev.heard, [(7, FRAME), (7, FRAME)]);
        assert_eq!(state.lines.capacity(), 0);
        assert_eq!(
            state.receive(packet(b"{", true), "ok", &mut dev, T),
            Err("truncated_event")
        );
    }
    #[test]
    fn pending_audio_releases_storage_on_retire() {
        let mut turns = Turns::default();
        let mut dev = Device::default();
        turns.sent = 1;
        turns.event(&mut dev, &begin("i"), T).unwrap();
        let e = audio("r", 7);
        for _ in 0..300 {
            turns.event(&mut dev, &e, T).unwrap();
        }
        assert_eq!(turns.waiting.capacity(), BUFFER);
        assert_eq!(turns.event(&mut dev, &e, T), Err("reply_buffer"));
        assert!(dev.heard.is_empty());
        turns.retire();
        assert_eq!(turns.waiting.capacity(), 0);
    }
    #[test]
    fn quota_bad_admission_and_unconfirmed_audio() {
        let mut dev = Device::default();
        let mut state = State::default();
        assert_eq!(
            state.receive(session(json!({}), 402), "ok", &mut dev, T),
            Err("quota_or_rate_limit")
        );
        assert_eq!(
            state.receive(
                session(
                    json!({"type":"hatch.voice.session","call_id":"wrong","session_id":"s"}),
                    200
                ),
                "ok",
                &mut dev,
                T
            ),
            Err("session_mismatch")
        );
        assert_eq!(
            State::default().receive(session(audio("x", 1), 200), "ok", &mut dev, T),
            Err("media_before_session")
        );
        assert!(!dev.live && dev.heard.is_empty());
    }
    #[test]
    fn suppressed_or_stale_audio_and_events_cannot_reopen_playback() {
        let mut dev = Device::default();
        dev.begin(Vec::new()).unwrap();
        let mut turns = Turns {
            sent: 1,
            ..Default::default()
        };
        for e in [
            begin("1"),
            audio("a", 11),
            json!({"type":"hatch.voice.input_suppressed","item_id":"1"}),
            turn("1"),
            audio("a", 22),
            begin("2"),
            audio("b", 33),
            turn("1"),
            turn("2"),
            audio("b", 44),
        ] {
            turns.event(&mut dev, &e, T).unwrap();
        }
        assert!(dev.heard.is_empty());
        turns.event(&mut dev, &audio("c", 55), T).unwrap();
        turns.event(&mut dev, &begin("1"), T).unwrap();
        turns.event(&mut dev, &audio("a", 66), T).unwrap();
        assert_eq!(dev.heard, [(55, FRAME)]);
        assert!(dev.playing);
    }
    #[test]
    fn late_foreign_turn_cannot_substitute_new_provider_audio() {
        let mut dev = Device::default();
        dev.begin(Vec::new()).unwrap();
        let mut state = Turns {
            sent: 1,
            ..Default::default()
        };
        for e in [
            begin("1"),
            turn("1"),
            audio("a", 1),
            begin("2"),
            turn("2"),
            audio("b", 2),
            turn("1"),
            audio("foreign", 99),
            audio("b", 3),
            turn("2"),
            audio("foreign", 99),
            audio("next", 4),
            turn("1"),
            audio("next", 99),
        ] {
            state.event(&mut dev, &e, T).unwrap();
        }
        assert_eq!(dev.heard, [(1, FRAME), (2, FRAME), (3, FRAME), (4, FRAME)]);
        assert!(!dev.playing);
    }
    #[test]
    fn exact_exit_only_for_current_final() {
        let mut dev = Device::default();
        let mut turns = Turns::default();
        turns.event(&mut dev, &begin("2"), T).unwrap();
        for (ev, id, phrase) in [
            ("completed", "1", "退出 Muse"),
            ("delta", "2", "退出 Muse"),
            ("completed", "2", "不要退出 Muse"),
            ("completed", "2", "如何退出 Muse"),
            ("completed", "2", "退出 Muse 吗？"),
        ] {
            turns.event(&mut dev,&json!({"type":format!("conversation.item.input_audio_transcription.{ev}"),"item_id":id,"transcript":phrase}),T).unwrap();
            assert!(turns.reason.is_none());
        }
        for phrase in ["结束通话", "退出缪斯。", "退出 MUSE", "结束对话！"] {
            assert!(exit_phrase(phrase));
        }
        turns.event(&mut dev,&json!({"type":"conversation.item.input_audio_transcription.completed","item_id":"2","transcript":"退出 Muse。"}),T).unwrap();
        assert_eq!(turns.reason, Some("spoken_exit"));
    }
    #[test]
    fn only_inactivity_ends_a_healthy_call() {
        let mut t = Turns::default();
        for seconds in [0, 90, 1800, 86400] {
            let now = Duration::from_secs(seconds);
            assert!(!t.silent(now, true));
            t.activity = now;
            assert!(!t.silent(now + IDLE - T, false));
            assert!(t.silent(now + IDLE, false));
        }
    }
    #[test]
    fn long_conversation_keeps_bounded_history_and_rejects_late_audio() {
        let mut t = Turns {
            sent: 1,
            ..Default::default()
        };
        let mut d = Device::default();
        d.begin(Vec::new()).unwrap();
        for n in 0..1024 {
            let now = Duration::from_secs(n * 6);
            let id = n.to_string();
            t.event(&mut d, &begin(&id), now).unwrap();
            t.event(&mut d, &turn(&id), now).unwrap();
            t.event(&mut d, &audio(&id, 7), now).unwrap();
            assert!(!t.silent(now + T, false));
        }
        assert_eq!((t.items.0.len(), t.stale.0.len()), (128, 256));
        let now = Duration::from_secs(6144);
        t.event(&mut d, &begin("1022"), now).unwrap();
        t.event(&mut d, &audio("1022", 9), now).unwrap();
        assert_eq!(t.item.as_deref(), Some("1023"));
        assert_eq!((t.turns, t.delivered, d.heard.len()), (1024, 1024, 1024));
        assert!(d.playing && t.reason.is_none());
    }
    #[test]
    fn only_session_control_stops_call() {
        let mut t = Turns::default();
        let mut d = Device::default();
        for e in [
            json!({"type":"response.done"}),
            json!({"type":"response.completed"}),
            json!({"type":"conversation.item.added","item":{"type":"unrelated","name":"stop","call_id":"x"}}),
        ] {
            t.event(&mut d, &e, T).unwrap();
            assert!(t.reason.is_none());
        }
        t.event(&mut d,&json!({"type":"conversation.item.added","item":{"type":"session_control","name":"stop","call_id":"control"}}),T).unwrap();
        assert_eq!(t.reason, Some("remote_stop"));
    }
    #[test]
    fn zero_keepalives_do_not_refresh_playback() {
        let mut dev = Device::default();
        dev.begin(Vec::new()).unwrap();
        let mut turns = Turns {
            sent: 1,
            ..Default::default()
        };
        for e in [
            begin("1"),
            turn("1"),
            audio("x", 7),
            audio("x", 0),
            audio("x", 0),
        ] {
            turns.event(&mut dev, &e, T).unwrap();
        }
        assert_eq!(dev.heard, [(7, FRAME)]);
    }
}
