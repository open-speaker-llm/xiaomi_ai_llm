//! 原厂 AEC 后的残余回声保护。仅本次通话使用，不记录音频。
use super::FRAME;

// 两路均为 24 kHz、S16_LE。先做 6 点平均，再预加重，减小直流和基频的影响。
const GROUP: usize = 12;
const N: usize = FRAME / GROUP;
const HISTORY: usize = 3 * 4000;

fn feature(bytes: &[u8], last: &mut i32) -> i16 {
    let sum: i32 = bytes
        .chunks_exact(2)
        .map(|b| i16::from_le_bytes([b[0], b[1]]) as i32)
        .sum();
    let avg = sum / (6 * 32);
    let val = avg - *last * 3 / 4;
    *last = avg;
    val as i16
}

#[derive(Default)]
pub(super) struct Reference {
    history: Vec<i16>,
    partial: [u8; GROUP],
    used: usize,
    last: i32,
}
impl Reference {
    // 只接收实际写入播放器管道的字节。非阻塞写入可能切分同一个样本。
    pub(super) fn written(&mut self, mut bytes: &[u8]) {
        while !bytes.is_empty() {
            let n = bytes.len().min(GROUP - self.used);
            self.partial[self.used..self.used + n].copy_from_slice(&bytes[..n]);
            self.used += n;
            bytes = &bytes[n..];
            if self.used == GROUP {
                if self.history.len() == HISTORY {
                    self.history.drain(..N);
                }
                self.history.push(feature(&self.partial, &mut self.last));
                self.used = 0;
            }
        }
    }
    fn matches(&self, data: &[u8; FRAME]) -> bool {
        // 不假设管道、ALSA 和房间的延迟固定。接受任意增益和相位反转。
        let mut mic = [0i16; N];
        let mut last = 0;
        for (m, b) in mic.iter_mut().zip(data.chunks_exact(GROUP)) {
            *m = feature(b, &mut last);
        }
        // 第一项没有前一个样本，计算相关性时略过。每项绝对值 <= 1792。
        let square = |v: i16| i32::from(v).pow(2);
        let power: i32 = mic[1..].iter().copied().map(square).sum();
        if power == 0 || self.history.len() < N {
            return true;
        }
        let mut energy: i32 = self.history[..N - 1].iter().copied().map(square).sum();
        for window in self.history.windows(N) {
            energy += square(window[N - 1]) - square(window[0]);
            if energy == 0 {
                continue;
            }
            let dot: i32 = mic[1..]
                .iter()
                .zip(&window[1..])
                .map(|(&x, &y)| i32::from(x) * i32::from(y))
                .sum();
            // 归一化互相关的平方达到 0.30。用整数避免逐个窗口开方。
            if i64::from(dot).pow(2) * 10 >= i64::from(power) * i64::from(energy) * 3 {
                return true;
            }
        }
        false
    }
}

fn rms(data: &[u8; FRAME]) -> u32 {
    let mut sum = 0i64;
    let mut energy = 0i64;
    for b in data.chunks_exact(2) {
        let v = i64::from(i16::from_le_bytes([b[0], b[1]]));
        sum += v;
        energy += v * v;
    }
    let count = (FRAME / 2) as i64;
    (((energy - sum * sum / count) / count) as u64).isqrt() as u32
}

#[derive(Default)]
pub(super) struct Guard {
    near: u32,
    pending: Option<[u8; FRAME]>,
    open: bool,
    quiet: u64,
    matched: u64,
    candidates: u64,
    passed: u64,
}
impl Guard {
    pub(super) fn flush(&mut self) {
        self.pending = None;
        self.open = false;
    }
    pub(super) fn filter(
        &mut self,
        data: [u8; FRAME],
        playback: Option<&Reference>,
    ) -> Option<[u8; FRAME]> {
        let level = rms(&data);
        let Some(reference) = playback else {
            // 只用未播放时的音量估计近端说话声，不能让回声自己降低门槛。
            if level >= 128 {
                self.near = level.max(self.near * 63 / 64);
            }
            if self.open {
                // 插话后的尾音保护刚结束。保持一帧延迟直到下次暂停，避免漏字。
                return self.pending.replace(data);
            }
            self.flush();
            return Some(data);
        };
        // 起始需连续两帧独立人声。确认后允许较轻的音节，仍逐帧检查参考。
        let threshold = (self.near / 3).clamp(128, 2048);
        let mut out = self.pending.take();
        if level < if self.open { threshold / 2 } else { threshold } {
            self.quiet += 1;
        } else if reference.matches(&data) {
            self.matched += 1;
        } else {
            self.candidates += 1;
            self.pending = Some(data);
        }
        if !self.open && self.pending.is_none() {
            out = None;
        }
        self.open = self.pending.is_some() && out.is_some();
        self.passed += u64::from(out.is_some());
        out
    }
    pub(super) fn report(&self) {
        println!(
            "DIALOGUE_ECHO quiet={} matched={} candidates={} passed={}",
            self.quiet, self.matched, self.candidates, self.passed
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pcm(mut signal: impl FnMut(usize) -> i16) -> [u8; FRAME] {
        let mut data = [0; FRAME];
        for (i, b) in data.chunks_exact_mut(2).enumerate() {
            b.copy_from_slice(&signal(i).to_le_bytes());
        }
        data
    }
    fn voice(i: usize, hz: f64) -> i16 {
        let t = i as f64 / 24000.0;
        let phase = std::f64::consts::TAU * (hz * t + 190.0 * t * t);
        (8400.0 * (phase.sin() + 0.5 * (phase * 2.0).sin() + 0.24 * (phase * 5.0).sin())) as i16
    }
    #[test]
    fn split_writes_delay_attenuation_and_inverted_multitap_echo() {
        let mut reference = Reference::default();
        let mut guard = Guard::default();
        for i in 0..100 {
            let data = pcm(|k| voice(960 * i + k, 191.0));
            for chunk in data.chunks(173) {
                reference.written(chunk);
            }
        }
        assert!(reference.history.len() <= HISTORY);
        assert_eq!(reference.used, 0);
        for lag in [0, 377, 11333, 35369, 59041] {
            let base = 99 * 960 - lag;
            let echo = pcm(|k| -voice(base + k, 191.0) / 4 + voice(base + k - 117, 191.0) / 12);
            assert!(guard.filter(echo, Some(&reference)).is_none());
        }
        assert_eq!(guard.matched, 5);
    }
    #[test]
    fn mixed_interruption_preserves_onset_and_rejects_echo_tail() {
        let mut reference = Reference::default();
        let reply = pcm(|i| voice(i, 203.0));
        reference.written(&reply);
        let mut guard = Guard::default();
        let human = pcm(|i| voice(i, 359.0));
        assert_eq!(guard.filter(human, None), Some(human));
        let near = |n| pcm(|i| voice(i + n, 359.0) + voice(i, 203.0) / 6);
        assert!(guard.filter(near(0), Some(&reference)).is_none());
        assert_eq!(guard.filter(near(960), Some(&reference)), Some(near(0)));
        assert_eq!(guard.filter(reply, Some(&reference)), Some(near(960)));
        assert!(guard.filter(reply, Some(&reference)).is_none());
        assert_eq!((guard.matched, guard.passed), (2, 2));
    }
    #[test]
    fn quiet_residue_dc_spike_and_pause_do_not_open_gate() {
        let mut reference = Reference::default();
        reference.written(&pcm(|i| voice(i, 187.0)));
        let near = pcm(|i| voice(i, 341.0));
        let mut guard = Guard::default();
        guard.filter(near, None);
        let weak = pcm(|i| voice(i, 446.0) / 8 + 12000);
        for data in [near, weak, weak, pcm(|_| 32000), near] {
            assert!(guard.filter(data, Some(&reference)).is_none());
        }
        assert_eq!(guard.quiet, 3);
        guard.flush();
        assert!(guard.filter(near, Some(&reference)).is_none());
        assert_eq!(guard.filter([0; FRAME], None), Some([0; FRAME]));
        assert_eq!(guard.passed, 0);
    }
    #[test]
    fn full_scale_energy_and_empty_reference_fail_safe() {
        let mut reference = Reference::default();
        let data = pcm(|i| if (i / 6) % 2 == 0 { i16::MIN } else { i16::MAX });
        assert!(reference.matches(&data));
        reference.written(&data);
        assert!(reference.matches(&data));
        assert!(rms(&data) >= 32767);
    }
}
