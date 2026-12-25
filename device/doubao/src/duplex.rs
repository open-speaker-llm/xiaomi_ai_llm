//! Continuous 16 kHz uplink. Normal endpoint detection stays on the server.
//! The server detects speech during its answer and sends a new item id.
use super::{
    protocol, receive, send, Event, Instant, Ordering, Output, Read, Result, WebSocket, Write,
    FRAME, MS, SECOND, STOP,
};
use std::time::Duration;
#[path = "exit_watch.rs"]
mod exit_watch;
use exit_watch::{Action, Pending};

// Bound queued audio, not the duration of a reply. 120 s at 24 kHz mono.
pub(super) const QUEUE_LIMIT: usize = 120 * 48000;
const IDLE: Duration = Duration::from_secs(15);
const DIVISOR: i16 = 1;

pub(super) trait Input {
    fn check_live(&mut self) -> Result<()>;
    fn block(&mut self, dst: &mut [u8; 320]) -> Result<bool>;
    fn set_playing(&mut self, playing: bool) -> Result<()>;
    // Revoke PCM delivery while retaining wake/mute and LED ownership.
    fn stop_capture(&mut self, _playing: bool) -> Result<()> {
        Ok(())
    }
    #[cfg(test)]
    fn ended(&mut self, _reason: &'static str) {}
}

#[derive(Debug, PartialEq)]
enum Effect {
    Ignore,
    Activity,
    Exit,
    Farewell,
}

#[derive(Default)]
struct Reply {
    question: Option<String>,
    pending: Option<Pending>,
    intent: Option<protocol::Intent>,
    text_seen: bool,
    played: bool,
    streaming: bool,
    playing: bool,
    clipped: bool,
    barges: usize,
    peak_queue: usize,
}

impl Reply {
    fn cancel(&mut self, out: &mut Output, mic: &mut impl Input, barge: bool) -> Result<()> {
        self.streaming = false;
        if self.playing && barge {
            self.barges += 1;
            eprintln!(
                "DOUBAO_BARGE index={} queued_bytes={} received_bytes={}",
                self.barges,
                out.queued.len(),
                out.bytes
            );
        }
        out.cancel();
        if self.playing {
            self.playing = false;
            mic.set_playing(false)?;
        }
        Ok(())
    }
    fn finish_asr(&mut self, outcome: &'static str) {
        if let Some(pending) = self.pending.take() {
            pending.log(outcome);
        }
    }
    fn event(&mut self, event: Event, out: &mut Output, mic: &mut impl Input) -> Result<Effect> {
        match event {
            Event::SpeechStart(id) => {
                if self.question.as_ref() != Some(&id) {
                    if self.playing || self.streaming {
                        self.cancel(out, mic, true)?;
                    }
                    self.finish_asr("superseded");
                    self.intent = None;
                    self.text_seen = false;
                    self.played = false;
                    self.question = Some(id);
                    self.pending = Some(Pending::new(Instant::now()));
                    self.clipped = false;
                    eprintln!("DOUBAO_SPEECH_START");
                }
            }
            Event::SpeechProgress { item, fragment } => {
                if item.is_some() && item != self.question {
                    return Ok(Effect::Ignore);
                }
                if let Some(pending) = &mut self.pending {
                    // Unattributed updates may not arm a fallback.
                    pending.delta(item.and(fragment), Instant::now());
                } else {
                    return Ok(Effect::Ignore);
                }
            }
            Event::SpeechFinal {
                item,
                intent,
                empty,
            } => {
                if item.is_some() && self.question.is_some() && item != self.question {
                    return Ok(Effect::Ignore);
                }
                self.finish_asr("final");
                // Full commands and attributed soundalikes are immediate.
                let current = item.is_some() && item == self.question;
                let source = match intent {
                    protocol::Intent::Exit => Some("direct"),
                    protocol::Intent::ExitAfterAck => Some("after_ack"),
                    protocol::Intent::Soundalike if current => Some("soundalike"),
                    _ => None,
                };
                if let Some(source) = source {
                    eprintln!("DOUBAO_ASR_FINAL command=exit source={source}");
                    return Ok(Effect::Exit);
                }
                let candidate = current && intent == protocol::Intent::CheckFarewell;
                self.intent = current.then_some(intent);
                eprintln!(
                    "DOUBAO_ASR_FINAL command=none empty={empty} check_close={}",
                    candidate
                );
            }
            Event::ReplyTextDone { question, farewell } => {
                if self.question.as_ref() != Some(&question) || self.text_seen {
                    return Ok(Effect::Ignore);
                }
                self.text_seen = true;
                let candidate = self.intent == Some(protocol::Intent::CheckFarewell);
                let goodbye = farewell != protocol::Farewell::None;
                if candidate || goodbye {
                    eprintln!("DOUBAO_EXIT_CONFIRM request={candidate} farewell={goodbye}");
                }
                if candidate && goodbye {
                    return Ok(Effect::Exit);
                }
                if farewell == protocol::Farewell::Clear
                    && self.intent != Some(protocol::Intent::Mention)
                {
                    return Ok(Effect::Farewell);
                }
                return Ok(Effect::Ignore);
            }
            Event::Committed => {
                if let Some(pending) = &mut self.pending {
                    pending.committed();
                }
                return Ok(Effect::Ignore);
            }
            Event::Started(id) => {
                // The subsequent audio deltas have no id. Only accept them
                // after a matching header, including after an interruption.
                self.streaming = id.is_some() && id == self.question && !self.clipped;
                if !self.streaming {
                    return Ok(Effect::Ignore);
                }
                self.finish_asr("reply");
                if out.audio_done {
                    if out.player.as_ref().is_some_and(|p| p.stdin.is_none()) {
                        self.cancel(out, mic, false)?;
                        self.streaming = true;
                    }
                    out.audio_done = false;
                }
            }
            Event::Audio(data) if self.streaming => {
                if out.queued.len() + data.len() > QUEUE_LIMIT {
                    // Never block input on a very long answer. Retain the
                    // buffered prefix and let the user interrupt as usual.
                    eprintln!("DOUBAO_QUEUE_LIMIT buffered_bytes={}", out.queued.len());
                    self.clipped = true;
                    self.streaming = false;
                    out.audio_done = true;
                } else {
                    out.push_scaled(&data, DIVISOR)?;
                    self.peak_queue = self.peak_queue.max(out.queued.len());
                    if !self.playing {
                        self.playing = true;
                        mic.set_playing(true)?;
                        eprintln!("DOUBAO_AUDIO_FIRST");
                    }
                }
            }
            Event::AudioDone | Event::Done if self.streaming => {
                self.streaming = false;
                out.audio_done = true;
            }
            Event::Canceled => {
                self.text_seen = true;
                self.cancel(out, mic, false)?;
            }
            Event::Closed | Event::Ready => return Err("unexpected duplex transition"),
            _ => return Ok(Effect::Ignore),
        }
        Ok(Effect::Activity)
    }
    // Close the pipe on the last byte but keep servicing both directions
    // until ALSA drains. A new speech item can still cancel this child.
    fn pump(&mut self, out: &mut Output, mic: &mut impl Input) -> Result<()> {
        out.pump()?;
        if self.playing && out.audio_done && out.queued.is_empty() {
            if let Some(player) = out.player.as_mut() {
                let Some(status) = player.try_wait().map_err(|_| "aplay wait")? else {
                    return Ok(());
                };
                if !status.success() {
                    return Err("aplay exit");
                }
                out.player = None;
            }
            eprintln!("DOUBAO_PLAYED bytes={}", out.bytes);
            self.played = true;
            self.cancel(out, mic, false)?;
        }
        Ok(())
    }
}

// The text can arrive before, during or after playback. Cut the uplink once,
// accept only the current answer's audio, and never re-enter the input loop.
fn finish_farewell<S: Read + Write>(
    ws: &mut WebSocket<S>,
    mic: &mut impl Input,
    out: &mut Output,
    reply: &mut Reply,
) -> Result<()> {
    reply.finish_asr("farewell");
    if reply.played && !reply.playing {
        eprintln!("DOUBAO_FAREWELL already_played");
        return Ok(());
    }
    mic.stop_capture(reply.playing)?;
    eprintln!("DOUBAO_FAREWELL capture_stopped");
    let start = Instant::now();
    loop {
        check_stop()?;
        mic.check_live()?;
        if start.elapsed() >= 5 * SECOND || (!reply.playing && start.elapsed() >= 1200 * MS) {
            eprintln!("DOUBAO_FAREWELL timeout");
            break;
        }
        if !out.audio_done {
            match receive(ws)? {
                Event::Started(id) if id.as_ref() == reply.question.as_ref() => {
                    reply.streaming = true;
                }
                Event::Audio(data) if reply.streaming => {
                    reply.event(Event::Audio(data), out, mic)?;
                }
                Event::AudioDone | Event::Done => out.audio_done = true,
                Event::Started(_) | Event::Canceled | Event::Closed | Event::SpeechStart(_) => {
                    break
                }
                _ => (),
            }
        } else {
            std::thread::sleep(4 * MS);
        }
        if reply.playing {
            reply.pump(out, mic)?;
        }
        if !reply.playing && (out.audio_done || reply.played) {
            break;
        }
    }
    Ok(())
}

fn check_stop() -> Result<()> {
    if STOP.load(Ordering::Relaxed) {
        return Err("stopped");
    }
    Ok(())
}

fn stream<S: Read + Write>(
    ws: &mut WebSocket<S>,
    mic: &mut impl Input,
    out: &mut Output,
) -> Result<()> {
    let start = Instant::now();
    let mut last_pcm = start;
    let mut active = start;
    let mut response = Reply::default();
    let mut frame = [0u8; FRAME];
    let mut half = false;
    let (mut frames, mut overlap) = (0u64, 0u64);
    let mut progress = start;
    let reason = loop {
        check_stop()?;
        mic.check_live()?;
        if active.elapsed() >= IDLE && !response.playing {
            break "silence";
        }
        if last_pcm.elapsed() > 1500 * MS {
            return Err("duplex input stalled");
        }
        // Read up to one 20 ms frame per pass to bound downlink latency.
        let mut block = [0u8; 320];
        let mut sent_frame = false;
        for _ in 0..2 {
            if !mic.block(&mut block)? {
                break;
            }
            last_pcm = Instant::now();
            if half {
                frame[320..].copy_from_slice(&block);
                mic.check_live()?;
                send(ws, protocol::append(&frame))?;
                sent_frame = true;
                if let Some(pending) = &mut response.pending {
                    pending.frame(&frame);
                }
                frames += 1;
                overlap += u64::from(response.playing);
                half = false;
                if frames == 1 {
                    eprintln!("DOUBAO_MIC_FIRST")
                }
                break;
            }
            frame[..320].copy_from_slice(&block);
            half = true;
        }
        let event = receive(ws)?;
        let drained = event == Event::Idle;
        match response.event(event, out, mic)? {
            Effect::Exit => break "exit",
            Effect::Farewell => {
                finish_farewell(ws, mic, out, &mut response)?;
                break "exit";
            }
            Effect::Activity => {
                active = Instant::now();
                progress = active;
            }
            Effect::Ignore => {}
        }
        // Process queued ASR corrections and finals before considering a timer.
        if sent_frame && drained && !response.playing {
            if let Some(pending) = &mut response.pending {
                match pending.action(Instant::now()) {
                    Action::Wait => {}
                    Action::Exit => {
                        response.finish_asr("stable_exit");
                        break "exit";
                    }
                    Action::RequestFinal => {
                        check_stop()?;
                        mic.check_live()?;
                        send(ws, protocol::COMMIT)?;
                        pending.log("request_final");
                    }
                }
            }
        }
        if response.playing {
            let backlog = out.queued.len();
            response.pump(out, mic)?;
            if out.queued.len() < backlog || !response.playing {
                progress = Instant::now()
            }
            if progress.elapsed() > 10 * SECOND {
                return Err("duplex playback stalled");
            }
            active = Instant::now();
        }
    };
    response.finish_asr(reason);
    response.cancel(out, mic, false)?;
    #[cfg(test)]
    mic.ended(reason);
    eprintln!("DOUBAO_DUPLEX_END reason={reason} ms={} frames={frames} during_playback={overlap} barges={} max_queue_bytes={}",start.elapsed().as_millis(),response.barges,response.peak_queue);
    Ok(())
}

pub(super) fn run<S: Read + Write, I: Input>(
    ws: &mut WebSocket<S>,
    voice: &str,
    open: impl FnOnce() -> Result<I>,
    out: &mut Output,
) -> Result<()> {
    send(ws, protocol::create(voice, true))?;
    let deadline = Instant::now() + 8 * SECOND;
    loop {
        check_stop()?;
        if Instant::now() >= deadline {
            return Err("session.create timeout");
        }
        match receive(ws)? {
            Event::Ready => break,
            Event::Other | Event::Idle => (),
            _ => return Err("expected session.created"),
        }
    }
    eprintln!(
        "DOUBAO_READY duplex idle_seconds={} divisor={DIVISOR}",
        IDLE.as_secs()
    );
    let mut mic = open()?;
    let result = stream(ws, &mut mic, out);
    // Revoke the audio path and stop playback before any blocking network close.
    out.cancel();
    drop(mic);
    // The local input has already been revoked. A missing acknowledgement
    // must never reopen it or delay returning control indefinitely.
    let mut acknowledged = false;
    if send(ws, protocol::CLOSE).is_ok() {
        let until = Instant::now() + 750 * MS;
        while Instant::now() < until {
            match receive(ws) {
                Ok(Event::Closed) => {
                    acknowledged = true;
                    break;
                }
                Err(_) => break,
                _ => (),
            }
        }
    }
    let _ = ws.close(None);
    eprintln!("DOUBAO_SESSION_CLOSE acknowledged={acknowledged}");
    match result {
        Err("speaker muted") => eprintln!("DOUBAO_DUPLEX_END reason=mute"),
        Err("new physical wake") => eprintln!("DOUBAO_DUPLEX_END reason=wake"),
        other => return other,
    }
    Ok(())
}

#[cfg(test)]
#[path = "duplex_test.rs"]
mod tests;
