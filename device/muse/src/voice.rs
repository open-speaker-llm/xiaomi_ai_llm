//! 限一次问答。收到匹配的会话标识后才开始收音。静音、挂断、超时和服务拒绝都会停止。
use super::*;
use crate::wire::{uuid, Channel, Input};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::json;
use std::time::{SystemTime, UNIX_EPOCH};

pub const FRAME: usize = 1920;
const ANSWER_LIMIT: usize = 48000 * 15;
#[cfg(any(test, not(feature = "voice-only")))]
pub trait Audio {
    fn valid(&self) -> R<()>;
    fn listen(&mut self) -> R<()>;
    fn next(&mut self) -> R<Option<[u8; FRAME]>>;
    fn silence(&mut self);
    fn playback(&mut self, data: &[u8]) -> R<()>;
}
fn millis() -> R<u64> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .map_err(|_| "time")
}
fn utc(ms: u64) -> R<String> {
    let t = (ms / 1000) as i64;
    let mut tm = unsafe { std::mem::zeroed::<libc::tm>() };
    if unsafe { libc::gmtime_r(&t, &mut tm) }.is_null() {
        return Err("date");
    }
    Ok(format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:03}+00:00",
        1900 + tm.tm_year,
        tm.tm_mon + 1,
        tm.tm_mday,
        tm.tm_hour,
        tm.tm_min,
        tm.tm_sec,
        ms % 1000
    ))
}
fn field(v: &Value, key: &str) -> Option<String> {
    v.get(key)
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty() && s.len() <= 256)
        .map(String::from)
}
fn audio_data(e: &Value) -> R<Option<Vec<u8>>> {
    let encoded = match text(e, "type")? {
        "response.output_audio.delta" | "response.audio.delta" => text(e, "delta")?,
        "continuous_audio_video.delta" => {
            let d = &e["audio_delta"];
            if d.is_null() {
                return Ok(None);
            }
            let fmt = &d["format"];
            if (!fmt.is_null()
                && (fmt["rate"] != 24000
                    || !matches!(fmt["type"].as_str(), None | Some("audio/pcm" | ""))))
                || (!d["num_channels"].is_null() && d["num_channels"] != 1)
            {
                return Err("audio_format");
            }
            text(d, "audio_frames")?
        }
        _ => return Ok(None),
    };
    if encoded.len() > 256000 {
        return Err("delta_size");
    }
    let pcm = STANDARD.decode(encoded).map_err(|_| "audio_encoding")?;
    if pcm.len() % 2 != 0 {
        return Err("pcm_size");
    }
    Ok(Some(pcm))
}

#[derive(Default)]
struct Reply {
    http: bool,
    ready: bool,
    ended: bool,
    done: bool,
    held: bool,
    session: Option<String>,
    thread: Option<String>,
    item: Option<String>,
    confirmed: bool,
    answer: Vec<u8>,
    pending: Vec<u8>,
    #[cfg(any(test, not(feature = "voice-only")))]
    lines: Vec<u8>,
    last_sound: Option<Instant>,
    sent: u32,
    speech: bool,
}
impl Reply {
    #[cfg(any(test, not(feature = "voice-only")))]
    fn receive(&mut self, incoming: Input, id: &str) -> R<()> {
        if incoming.id != 1 {
            return Err("stream_id");
        }
        if let Some(status) = incoming.status {
            if self.http {
                return Err("second_status");
            }
            match status {
                200..=299 => self.http = true,
                402 | 429 => return Err("quota_or_rate_limit"),
                401 | 403 => return Err("voice_not_admitted"),
                _ => return Err("voice_http"),
            }
        }
        if !self.http || self.lines.len() + incoming.data.len() > 524288 {
            return Err("voice_framing");
        }
        self.lines.extend(incoming.data);
        while let Some(n) = self.lines.iter().position(|b| *b == b'\n') {
            let b: Vec<_> = self.lines.drain(..=n).collect();
            if b.iter().all(u8::is_ascii_whitespace) {
                continue;
            }
            self.event(
                &serde_json::from_slice(&b).map_err(|_| "invalid_event")?,
                id,
            )?;
        }
        if incoming.end {
            if !self.lines.is_empty() {
                return Err("truncated_event");
            }
            self.ended = true
        }
        Ok(())
    }
    fn event(&mut self, e: &Value, id: &str) -> R<()> {
        let kind = text(e, "type")?;
        if kind == "error" || kind == "hatch.voice.error" {
            return Err(match e["error"]["code"].as_str().or(e["code"].as_str()) {
                Some(
                    "out_of_credits"
                    | "insufficient_credits"
                    | "usage_limit_exceeded"
                    | "quota_exceeded"
                    | "rate_limit_exceeded",
                ) => "quota_or_rate_limit",
                _ => "voice_error",
            });
        }
        if kind == "hatch.voice.session" {
            if self.ready || e["call_id"] != id {
                return Err("session_mismatch");
            }
            self.session = field(e, "session_id");
            self.thread = field(e, "thread_id");
            if self.session.is_none() || (!e["thread_id"].is_null() && self.thread.is_none()) {
                return Err("session_invalid");
            }
            self.ready = true;
            return Ok(());
        }
        if !self.ready {
            return Ok(());
        }
        match kind {
            "hatch.voice.switch_input_hold" => {
                self.held = e["held"].as_bool().ok_or("invalid_hold")?
            }
            "input_audio_buffer.speech_started" => {
                let item = field(e, "item_id");
                if item.is_some() && self.item == item {
                    return Ok(());
                }
                self.item = item;
                self.speech = true;
                self.confirmed = false;
                self.answer.clear();
                self.pending.clear();
                self.last_sound = None;
                self.done = false;
            }
            "hatch.voice.turn_started" => {
                if self.item.is_some() && self.item != field(e, "item_id") {
                    return Err("other_turn");
                }
                if field(e, "submission_message_id").is_some() {
                    self.confirmed = true;
                    if !self.pending.is_empty() {
                        self.answer.append(&mut self.pending);
                        self.last_sound = Some(Instant::now())
                    }
                }
            }
            "hatch.voice.input_suppressed" => return Err("input_suppressed"),
            "conversation.item.added"
                if e["item"]["type"] == "session_control" && e["item"]["name"] == "stop" =>
            {
                self.ended = true
            }
            "response.done" | "response.completed" => {
                if matches!(
                    e["response"]["status"].as_str(),
                    Some("failed" | "cancelled" | "incomplete")
                ) {
                    return Err("reply_not_complete");
                }
                if !self.answer.is_empty() {
                    self.done = true
                }
            }
            _ => {}
        }
        if self.sent == 0 {
            return Ok(());
        }
        if let Some(pcm) = audio_data(e)? {
            let nonzero = pcm.iter().any(|b| *b != 0);
            if !nonzero && self.answer.is_empty() && self.pending.is_empty() {
                return Ok(());
            }
            if self.answer.len() + self.pending.len() + pcm.len() > ANSWER_LIMIT {
                return Err("answer_too_long");
            }
            if self.speech && (!self.confirmed || self.item.is_none()) {
                if self.item.is_some() {
                    self.pending.extend(pcm)
                }
            } else {
                if nonzero {
                    self.last_sound = Some(Instant::now())
                }
                self.answer.extend(pcm)
            }
        }
        Ok(())
    }
}
#[cfg(any(test, not(feature = "voice-only")))]
fn exchange(
    w: &mut impl Channel,
    a: &mut impl Audio,
    reply: &mut Reply,
    id: &str,
    node: &str,
) -> R<()> {
    w.event(json!({"type":"hatch.voice.call.start","call_id":id,"device_id":node,"call_media_type":"audio","proactive_greeting_enabled":false,"screen":false}))?;
    w.event(json!({"type":"hatch.voice.capability.offer","end_call_stop":1}))?;
    let start = Instant::now();
    let mut next = start;
    let mut live = None;
    let mut ended = false;
    let silence = STANDARD.encode([0u8; FRAME]);
    loop {
        a.valid()?;
        if start.elapsed() >= Duration::from_secs(36) {
            return Err("call_limit");
        }
        if let Some(pkt) = w.poll()? {
            reply.receive(pkt, id)?
        }
        if reply.ended {
            break;
        }
        if !reply.ready {
            if start.elapsed() >= Duration::from_secs(16) {
                return Err("ready_timeout");
            }
            continue;
        }
        if reply.held && live.is_none() {
            continue;
        }
        if live.is_none() {
            println!("VOICE_SESSION_READY");
            a.valid()?;
            a.listen()?;
            next = Instant::now();
            live = Some(next);
        }
        if reply.last_sound.is_some() || !reply.pending.is_empty() || reply.held {
            a.silence();
            ended = true
        }
        if let Some(last) = reply.last_sound {
            if last.elapsed() > Duration::from_millis(if reply.done { 400 } else { 2200 }) {
                break;
            }
        }
        if live.is_some_and(|v| v.elapsed() > Duration::from_secs(24)) {
            break;
        }
        if Instant::now() < next || reply.held {
            continue;
        }
        if live.is_some_and(|v| v.elapsed() > Duration::from_secs(8)) {
            a.silence();
            ended = true
        }
        let packet = if ended { None } else { a.next()? };
        let encoded = if let Some(data) = packet {
            reply.sent += 1;
            STANDARD.encode(data)
        } else {
            silence.clone()
        };
        a.valid()?;
        w.event(json!({"type":"input_audio_buffer.append","audio":encoded,"send_timestamp_ms":millis()?}))?;
        next = (next + Duration::from_millis(40)).max(Instant::now());
    }
    if !reply.ready || reply.sent == 0 {
        return Err("no_input");
    }
    if reply.answer.is_empty() || reply.last_sound.is_none() {
        return Err("no_verified_audio");
    }
    Ok(())
}
#[cfg(any(test, not(feature = "voice-only")))]
pub fn run(w: &mut impl Channel, a: &mut impl Audio, node: &str) -> R<()> {
    let call = uuid()?;
    let started = millis()?;
    a.valid()?;
    w.open(&call)?;
    let mut reply = Reply::default();
    let result = exchange(w, a, &mut reply, &call, node);
    a.silence();
    let mut end = json!({"call_id":call,"call_started_at":utc(started)?,"call_ended_at":utc(millis()?.max(started+1))?});
    if let Some(t) = &reply.thread {
        end["thread_id"] = json!(t)
    }
    let ack = w.finish(end);
    w.close();
    println!(
        "INPUT_FRAMES={} REPLY_BYTES={} END_ACK={}",
        reply.sent,
        reply.answer.len(),
        u8::from(ack.is_ok())
    );
    result?;
    ack?;
    a.valid()?;
    a.playback(&reply.answer)?;
    println!("PLAYBACK_DONE");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn identity_before_audio() {
        let mut r = Reply::default();
        let e = json!({"type":"hatch.voice.session","call_id":"a","session_id":"s"});
        assert!(r.event(&e, "b").is_err());
        assert!(!r.ready);
        r.event(&e, "a").unwrap();
        assert!(r.ready);
        assert!(r.event(&e, "a").is_err());
    }
    #[test]
    fn suppressed_reply_is_never_played() {
        let mut r = Reply {
            ready: true,
            sent: 2,
            ..Default::default()
        };
        r.event(
            &json!({"type":"input_audio_buffer.speech_started","item_id":"i"}),
            "x",
        )
        .unwrap();
        r.event(&json!({"type":"response.audio.delta","delta":"AQI="}), "x")
            .unwrap();
        assert!(r.answer.is_empty());
        assert_eq!(r.pending.len(), 2);
        assert_eq!(
            r.event(
                &json!({"type":"hatch.voice.input_suppressed","item_id":"i"}),
                "x"
            ),
            Err("input_suppressed")
        );
    }
    #[test]
    fn refuse_quota() {
        let mut r = Reply::default();
        assert_eq!(
            r.event(
                &json!({"type":"error","error":{"code":"out_of_credits"}}),
                "c"
            ),
            Err("quota_or_rate_limit")
        );
        assert_eq!(
            r.receive(
                Input {
                    id: 1,
                    status: Some(402),
                    end: true,
                    data: vec![]
                },
                "c"
            ),
            Err("quota_or_rate_limit")
        );
    }
    #[test]
    fn reject_stereo() {
        assert!(audio_data(&json!({"type":"continuous_audio_video.delta","audio_delta":{"num_channels":2,"audio_frames":"AQI="}})).is_err());
    }
    #[test]
    fn timestamps() {
        assert_eq!(utc(1_000).unwrap(), "1970-01-01T00:00:01.000+00:00");
    }
}
