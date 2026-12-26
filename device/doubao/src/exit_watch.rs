//! A missing ASR final must not turn a clear stop into another 15 s of audio.
//! Only retain a prefix of a fixed command, counters and a monotonic timestamp.
use super::{protocol::EXIT_COMMANDS, Instant, MS};

#[derive(Debug, PartialEq)]
pub(super) enum Action {
    Wait,
    RequestFinal,
    Exit,
}

pub(super) struct Pending {
    prefix: Option<&'static str>,
    updated: Instant,
    deltas: usize,
    quiet_frames: usize,
    requested: bool,
    committed: bool,
}

impl Pending {
    pub(super) fn new(now: Instant) -> Self {
        Self {
            prefix: Some(""),
            updated: now,
            deltas: 0,
            quiet_frames: 0,
            requested: false,
            committed: false,
        }
    }

    pub(super) fn delta(&mut self, fragment: Option<&'static str>, now: Instant) {
        self.updated = now;
        self.deltas += 1;
        self.quiet_frames = 0;
        // Seeduplex revises whole partials. Also allow literal split pieces,
        // but never re-arm on an exit suffix following unrelated words.
        self.prefix = self.prefix.zip(fragment).and_then(|(prev, part)| {
            if part.is_empty() {
                return Some(prev);
            }
            if (part.starts_with(prev) || prev.starts_with(part))
                && EXIT_COMMANDS.iter().any(|cmd| cmd.starts_with(part))
            {
                return Some(part);
            }
            EXIT_COMMANDS.iter().find_map(|cmd| {
                let rest = cmd.strip_prefix(prev)?;
                rest.starts_with(part)
                    .then(|| &cmd[..prev.len() + part.len()])
            })
        });
    }

    pub(super) fn frame(&mut self, pcm: &[u8; super::FRAME]) {
        // 20 ms of post-DNN S16_LE. A transport stall is never quiet audio.
        // RMS below ~-40 dBFS only gates the fallback, never normal ASR.
        let energy: i64 = pcm
            .chunks_exact(2)
            .map(|b| {
                let s = i64::from(i16::from_le_bytes([b[0], b[1]]));
                s * s
            })
            .sum();
        if energy < 320 * 320 * (pcm.len() / 2) as i64 {
            self.quiet_frames += 1;
        } else {
            // A continuation after a pause invalidates an old candidate even
            // if the subsequent transcription is lost.
            if self.quiet_frames >= 10 && self.is_exit() {
                self.prefix = None;
            }
            self.quiet_frames = 0;
        }
    }

    fn is_exit(&self) -> bool {
        self.prefix.is_some_and(|p| EXIT_COMMANDS.contains(&p))
    }

    pub(super) fn committed(&mut self) {
        self.committed = true;
    }

    pub(super) fn action(&mut self, now: Instant) -> Action {
        let age = now.duration_since(self.updated);
        if self.is_exit() && self.quiet_frames >= 40 && age >= 1100 * MS {
            return Action::Exit;
        }
        // If only the speech onset or an unfinished command arrived, ask the
        // service to decide once. An onset or a prefix alone can never exit.
        if !self.requested
            && !self.committed
            && !self.is_exit()
            && (self.deltas == 0
                || matches!(self.prefix, Some("退出" | "退出豆" | "请退出" | "请退出豆")))
            && self.quiet_frames >= 75
            && age >= 2 * super::SECOND
        {
            self.requested = true;
            return Action::RequestFinal;
        }
        Action::Wait
    }

    pub(super) fn log(&self, outcome: &'static str) {
        eprintln!("DOUBAO_ASR_WATCH outcome={outcome} deltas={} exit_candidate={} quiet_ms={} requested={} committed={}",
            self.deltas, self.is_exit(), self.quiet_frames * 20, self.requested, self.committed);
    }
}
