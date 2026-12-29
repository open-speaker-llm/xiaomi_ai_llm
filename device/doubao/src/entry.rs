//! V8 Doubao entry. Only a successfully drained cue can open the PCM gate.
//! The ring can be busy with the ROM, and never grants permission to listen.
use super::{Capture, Result, LEASE};
use crate::{ready_chime, Output, STOP};
use std::{
    fs,
    process::{self, Command, Stdio},
    sync::atomic::Ordering,
    thread,
    time::{Duration, Instant},
};

fn sound_enabled() -> Result<()> {
    match fs::read("/tmp/silent.flag").as_deref() {
        Ok(b"0" | b"0\n") => Ok(()),
        _ => Err("speaker silent or unavailable"),
    }
}

fn play_cue(
    mut out: Output,
    deadline: Instant,
    mut check: impl FnMut() -> Result<()>,
) -> Result<()> {
    check()?;
    out.push_scaled(&ready_chime(true), 1)?;
    out.audio_done = true;
    loop {
        check()?;
        if Instant::now() >= deadline {
            return Err("entry cue timeout");
        }
        out.pump()?;
        let player = out.player.as_mut().ok_or("missing entry cue")?;
        if let Some(status) = player.try_wait().map_err(|_| "entry cue status")? {
            if !status.success() || !out.queued.is_empty() || player.stdin.is_some() {
                return Err("entry cue failed");
            }
            return check();
        }
        thread::sleep(Duration::from_millis(5));
    }
}

impl Capture {
    fn entry_active(&self) -> Result<()> {
        if STOP.load(Ordering::Relaxed) {
            return Err("stopped");
        }
        self.check()?;
        sound_enabled()?;
        let pending = format!("{} pending\n", process::id());
        if fs::read(LEASE).as_deref().ok() != Some(pending.as_bytes()) {
            return Err("pending lease lost");
        }
        Ok(())
    }

    pub(super) fn start_after_cue(mut self) -> Result<Self> {
        let start = Instant::now();
        // Keep the lease non-numeric until aplay succeeds. Drop kills a stalled
        // player and clears the pending lease on mute, takeover or failure.
        eprintln!("DOUBAO_CHIME start notes=2");
        play_cue(Output::default(), start + Duration::from_secs(3), || {
            self.entry_active()
        })?;
        self.publish_lease(true)?;
        eprintln!(
            "DOUBAO_CHIME done elapsed_ms={}",
            start.elapsed().as_millis()
        );
        // No delayed green command. One worker renders the current play marker,
        // even when the ROM only releases the ring in the middle of an answer.
        self.led = Command::new("/bin/sh")
            .args([
                "-c",
                include_str!("../route/duplex_led.sh"),
                "duplex-led",
                &process::id().to_string(),
            ])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .spawn()
            .map_err(|_| eprintln!("DOUBAO_LED launch_failed"))
            .ok();
        Ok(self)
    }

    pub(super) fn check_indicator(&mut self) -> Result<()> {
        // Do not depend on the LED worker to enforce the stock silent switch.
        sound_enabled()?;
        if let Some(worker) = &mut self.led {
            if let Ok(Some(_)) = worker.try_wait() {
                self.led = None;
                eprintln!("DOUBAO_LED released");
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::fd::AsRawFd;

    // Drive the real non-blocking PCM writer against a local child, never ALSA.
    fn player(command: &str) -> Output {
        let child = Command::new("/bin/sh")
            .args(["-c", command])
            .stdin(Stdio::piped())
            .spawn()
            .unwrap();
        crate::nonblocking(child.stdin.as_ref().unwrap().as_raw_fd()).unwrap();
        let mut output = Output::default();
        output.player = Some(child);
        output
    }

    #[test]
    fn waits_for_both_notes_and_player_exit_without_led() {
        let start = Instant::now();
        let output = player("bytes=$(wc -c); test \"$bytes\" -eq 18480 || exit 7; sleep 0.08");
        play_cue(output, start + Duration::from_secs(3), || Ok(())).unwrap();
        assert!(start.elapsed() >= Duration::from_millis(75));
    }

    #[test]
    fn player_failure_or_stall_cannot_open_input() {
        let result = play_cue(
            player("cat >/dev/null; exit 7"),
            Instant::now() + Duration::from_secs(3),
            || Ok(()),
        );
        assert_eq!(result, Err("entry cue failed"));
        let result = play_cue(
            player("exec sleep 8"),
            Instant::now() + Duration::from_millis(80),
            || Ok(()),
        );
        assert_eq!(result, Err("entry cue timeout"));
    }

    #[test]
    fn cancellation_during_the_cue_stops_the_player() {
        for reason in [
            "speaker muted",
            "new physical wake",
            "pending lease lost",
            "stopped",
        ] {
            let mut polls = 0;
            let output = player("exec sleep 8");
            let result = play_cue(output, Instant::now() + Duration::from_secs(3), || {
                polls += 1;
                if polls == 3 {
                    return Err(reason);
                }
                Ok(())
            });
            assert_eq!(result, Err(reason));
            assert_eq!(polls, 3);
        }
    }
}
