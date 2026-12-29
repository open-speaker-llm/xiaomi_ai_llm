//! 原厂 AEC 后的残余回声保护。仅本次通话使用，不记录音频。
use super::FRAME;

// 两路均为 24 kHz、S16_LE。先做 6 点平均，再预加重，减小直流和基频的影响。
const GROUP: usize = 12;
const N: usize = FRAME / GROUP;
const HISTORY: usize = 3 * 4000;

// 只在电平明显高于较弱的残余声时启用跨帧判断。轻声仍可通过单帧检查。
const STRONG: u32 = 1536;

fn feature(sum: i32, last: &mut i32) -> i16 {
    let avg = sum / (6 * 32);
    let val = avg - *last * 3 / 4;
    *last = avg;
    val as i16
}

// Borderline 只能和紧邻的 Clear 一起确认。两帧 Borderline 不能互相放行。
#[derive(PartialEq, Eq, Debug)]
enum Evidence {
    Quiet,
    Echo,
    Borderline,
    Clear,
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
                let sum = self
                    .partial
                    .chunks_exact(2)
                    .map(|b| i32::from(i16::from_le_bytes([b[0], b[1]])))
                    .sum();
                self.history.push(feature(sum, &mut self.last));
                self.used = 0;
            }
        }
    }

    // 扫描最近三秒。无须预设播放器延时，允许回声衰减和反相。
    fn matches(&self, mic: &Features, previous: Option<&Features>, cautious: bool) -> bool {
        self.compare(mic, previous, cautious, if cautious { 2 } else { 3 }, None) != Evidence::Clear
    }

    // 回看已确认插话前的弱音。明显相同的帧和延时一致的连续回声都不能补发。
    fn masks_onset(&self, mic: &Features, previous: Option<&Features>) -> bool {
        self.compare(mic, previous, true, 7, None) != Evidence::Clear
    }

    // 同一延迟处的前一帧也相似时，宁可拦住这一次。允许偏移一个特征点。
    fn aligned(before: &Features, history: &[i16]) -> bool {
        before.power > 0
            && history.windows(N).any(|w| {
                let e = power(&w[1..]);
                e > 0 && before.projection(w).pow(2) * 8 >= i64::from(before.power) * i64::from(e)
            })
    }

    fn compare(
        &self,
        mic: &Features,
        previous: Option<&Features>,
        cautious: bool,
        single: i64,
        review: Option<&Features>,
    ) -> Evidence {
        if mic.power == 0 || self.history.len() < N {
            return Evidence::Echo;
        }
        let mut result = Evidence::Clear;
        let mut energy = power(&self.history[..N - 1]);
        for (pos, window) in self.history.windows(N).enumerate() {
            energy += square(window[N - 1]) - square(window[0]);
            if energy == 0 {
                continue;
            }
            let projection = mic.projection(window);
            let dot_sq = projection.pow(2);
            let scale = i64::from(mic.power) * i64::from(energy);
            // dot_sq / scale 是归一化相关系数的平方。弱信号沿用 0.30。
            // 首帧或刚有强回声时收紧到 0.20。复核起音时单帧强匹配线为 0.70。
            let Some(prev) = previous.filter(|_| pos + 1 >= N) else {
                if dot_sq * 10 < scale * single {
                    continue;
                }
                // 仅复核弱音在一秒以前的局部相似。强相似、近期播放、参考缺失均拦截。
                // 继续扫描整个窗口。较旧的一次偶合不能盖过后面的真实回声。
                let Some(before) = review else {
                    return Evidence::Echo;
                };
                if dot_sq * 2 >= scale
                    || self.history.len() - (pos + N) < HISTORY / 3
                    || pos + 1 < N
                    || Self::aligned(before, &self.history[pos.saturating_sub(N + 1)..=pos])
                {
                    return Evidence::Echo;
                }
                result = Evidence::Borderline;
                continue;
            };
            // 高度相似 (>= 0.70) 直接拦截。部分相似 (>= 0.28) 需前一帧
            // 也在相同延时处匹配 (>= 0.20)，避免相近音高在别处偶然对上。
            if dot_sq * 10 >= scale * 7 {
                return Evidence::Echo;
            }
            if dot_sq * 25 < scale * 7 || prev.power == 0 {
                continue;
            }
            // 前一帧比当前帧早 N 个特征，允许前后各偏差 0.25 毫秒。
            let start = pos.saturating_sub(N + 1);
            for prior in self.history[start..=pos].windows(N) {
                let prior_energy = i64::from(power(&prior[1..]));
                if prior_energy == 0 {
                    continue;
                }
                let prior_projection = prev.projection(prior);
                if prior_projection.pow(2) * 5 < i64::from(prev.power) * prior_energy {
                    continue;
                }
                // 用点积绝对值除以参考能量估算增益，交叉相乘比较。
                // 相邻帧的增益相差超过两倍时，只有近期出现过强回声才拦截。
                let a = projection * prior_energy;
                let b = prior_projection * i64::from(energy);
                if cautious || a.max(b) <= 2 * a.min(b) {
                    return Evidence::Echo;
                }
            }
        }
        result
    }
}

fn square(v: i16) -> i32 {
    i32::from(v).pow(2)
}
fn power(samples: &[i16]) -> i32 {
    samples.iter().copied().map(square).sum()
}

struct Features {
    values: [i16; N],
    power: i32,
    level: u32,
    usable: bool,
    low_band: bool,
    spike: bool,
}
impl Features {
    fn new(data: &[u8; FRAME]) -> Self {
        let mut values = [0; N];
        let mut last = 0;
        let (mut low, mut high) = (i16::MAX, i16::MIN);
        let (mut sum, mut energy, mut grouped) = (0i64, 0i64, 0i64);
        for (value, bytes) in values.iter_mut().zip(data.chunks_exact(GROUP)) {
            let mut group = 0;
            for b in bytes.chunks_exact(2) {
                let v = i16::from_le_bytes([b[0], b[1]]);
                low = low.min(v);
                high = high.max(v);
                group += i32::from(v);
                energy += i64::from(v).pow(2);
            }
            sum += i64::from(group);
            grouped += i64::from(group).pow(2);
            *value = feature(group, &mut last);
        }
        // 去除直流。六点平均保留的能量不到原信号的 1/6 时，4 kHz 特征
        // 不足以判断高频残响，不能仅凭匹配失败就放行。
        let count = (FRAME / 2) as i64;
        energy -= sum * sum / count;
        grouped -= sum * sum / N as i64;
        Self {
            power: power(&values[1..]),
            values,
            level: ((energy / count) as u64).isqrt() as u32,
            usable: grouped >= energy,
            // 恢复弱起音时要求后面的元音保留至少 5/6 的能量。
            low_band: grouped >= 5 * energy,
            // 峰峰值超过有效值的 16 倍，按孤立脉冲处理。
            spike: (i64::from(high) - i64::from(low)).pow(2) * count > 256 * energy,
        }
    }

    // 复核时每个 10 ms 子段的有效值至少达到整帧的一半，排除半帧播放声。
    fn steady(&self, data: &[u8; FRAME]) -> bool {
        if !self.low_band || self.spike || self.level >= STRONG {
            return false;
        }
        self.even(data, 2)
    }
    fn even(&self, data: &[u8; FRAME], max_ratio: i64) -> bool {
        let n = (FRAME / 8) as i64;
        data.chunks_exact(FRAME / 4).all(|s| {
            let (mut sum, mut energy) = (0i64, 0i64);
            for w in s.chunks_exact(2) {
                let v = i64::from(i16::from_le_bytes([w[0], w[1]]));
                sum += v;
                energy += v * v;
            }
            max_ratio.pow(2) * (energy - sum * sum / n) >= n * i64::from(self.level).pow(2)
        })
    }

    fn projection(&self, window: &[i16]) -> i64 {
        // 首项没有上一组样本，略过。特征绝对值 <= 1792，159 项点积
        // 的平方再乘 25 也在 i64 内。
        let dot: i32 = self.values[1..]
            .iter()
            .zip(&window[1..])
            .map(|(&x, &y)| i32::from(x) * i32::from(y))
            .sum();
        i64::from(dot).abs()
    }
}

// 两个 40 毫秒的槽位。确认前保存紧邻的弱音，确认后只存已放行的帧。
// 两个阶段复用同一块内存。每次调用最多输出一帧，不能加速、重复或乱序。
#[derive(Default)]
struct Onset {
    frames: std::collections::VecDeque<[u8; FRAME]>,
    sending: bool,
    selected: u64,
    delivered: u64,
    prefix_left: usize,
}

impl Onset {
    fn clear(&mut self) {
        self.frames.clear();
        self.sending = false;
        self.prefix_left = 0;
    }

    fn remember(&mut self, data: [u8; FRAME], mic: &Features) {
        // 不保留近静音、强声和单个尖峰。
        if !(48..STRONG).contains(&mic.level) || mic.power == 0 || mic.spike {
            self.frames.clear();
            return;
        }
        if self.frames.is_empty() {
            self.frames.reserve_exact(2);
        } else if self.frames.len() == 2 {
            self.frames.pop_front();
        }
        self.frames.push_back(data);
    }

    // 若第一帧的大部分能量都在最后 10 毫秒，向前只补一帧，避免带上起音前的背景声。
    fn late_attack(data: &[u8; FRAME], level: u32) -> bool {
        let (mut sum, mut energy) = (0i64, 0i64);
        for b in data[FRAME * 3 / 4..].chunks_exact(2) {
            let v = i64::from(i16::from_le_bytes([b[0], b[1]]));
            sum += v;
            energy += v * v;
        }
        let n = (FRAME / 8) as i64;
        3 * (energy - sum * sum / n) >= 8 * n * i64::from(level).pow(2)
    }

    fn confirm(
        &mut self,
        reference: &Reference,
        data: &[u8; FRAME],
        first: &Features,
        second: &Features,
        echo_peak: u32,
    ) {
        if self.frames.is_empty() {
            return;
        }
        // 只有两帧低频特征都清楚且高于近期回声，才允许带回更早的辅音。
        let peak = first.level.max(second.level);
        let lower = first.level.min(second.level);
        if reference.history.len() < 2 * N
            || !first.low_band
            || !second.low_band
            || lower <= echo_peak
            || first.level > second.level * 2
        {
            self.clear();
            return;
        }
        // 紧邻元音的帧可稍强。更早一帧须明显偏弱，音量骤升时舍弃。
        let earlier = (self.frames.len() == 2).then(|| Features::new(&self.frames[0]));
        let last = Features::new(&self.frames[self.frames.len() - 1]);
        if last.level * 4 > peak * 3 || reference.masks_onset(&last, earlier.as_ref()) {
            self.clear();
            return;
        }
        if let Some(prev) = earlier {
            if prev.level * 3 > peak
                || second.level > first.level * 3
                || Self::late_attack(data, first.level)
                || reference.masks_onset(&prev, None)
            {
                self.frames.pop_front();
            }
        }
        self.sending = true;
        self.prefix_left = self.frames.len();
        self.selected += self.prefix_left as u64;
    }

    fn output(&mut self, next: Option<[u8; FRAME]>) -> Option<[u8; FRAME]> {
        if !self.sending {
            return next;
        }
        let oldest = self.frames.pop_front();
        if self.prefix_left > 0 {
            self.prefix_left -= 1;
            self.delivered += 1;
        }
        if let Some(data) = next {
            self.frames.push_back(data);
        }
        self.sending = !self.frames.is_empty();
        oldest
    }
}

#[derive(Default)]
pub(super) struct Guard {
    onset: Onset,
    near: u32,
    echo_peak: u32,
    previous: Option<Features>,
    pending: Option<[u8; FRAME]>,
    open: bool,
    retry: bool, // 只指向起音队列的最后一帧。下一帧必须重新判定。
    quiet: u64,
    matched: u64,
    candidates: u64,
    passed: u64,
}
impl Guard {
    fn reset_reference(&mut self) {
        self.retry = false;
        self.previous = None;
        self.echo_peak = 0;
    }
    pub(super) fn flush(&mut self) {
        self.reset_reference();
        self.pending = None;
        self.open = false;
        self.onset.clear();
    }
    // 只放宽尚未确认的弱起音。通话已放行、近期回声较响或首帧时维持原判定。
    fn classify(
        &self,
        data: &[u8; FRAME],
        mic: &Features,
        reference: &Reference,
        threshold: u32,
    ) -> Evidence {
        if !mic.usable {
            return Evidence::Quiet;
        }
        let level = mic.level;
        let minimum = if self.open { threshold / 2 } else { threshold };
        let weaker = level < minimum;
        let review = self.previous.as_ref().filter(|_| {
            !self.open
                && !self.onset.sending
                && reference.history.len() >= 2 * N
                && self.echo_peak * 4 < threshold * 3
                && level >= 128
                && level * 4 >= threshold * 3
                && mic.steady(data)
        });
        if weaker {
            // 低于原门槛的相邻帧须达到门槛的 3/4，且通过更严格的单帧回声检查。
            return if review.is_some() && !reference.matches(mic, None, true) {
                Evidence::Borderline
            } else {
                Evidence::Quiet
            };
        }
        if review.is_some() {
            return reference.compare(mic, None, false, 3, review);
        }
        // 两帧都含有低于本帧有效值 1/4 的 10 ms 子段时，防止断续的播放残响触发插话。
        let uneven = !self.open
            && self
                .pending
                .as_ref()
                .zip(self.previous.as_ref())
                .is_some_and(|(bytes, p)| !mic.even(data, 4) && !p.even(bytes, 4));
        let cautious = self.previous.is_none() || self.echo_peak >= STRONG || uneven;
        let previous = self.previous.as_ref().filter(|prev| {
            // 播放恢复时电平可能突然翻倍，此时仍按单帧严格检查。
            let jump = !self.open && self.pending.is_some() && level > 2 * prev.level;
            !uneven && level >= STRONG.max(self.echo_peak) && !jump
        });
        if reference.matches(mic, previous, cautious) {
            Evidence::Echo
        } else {
            Evidence::Clear
        }
    }

    pub(super) fn filter(
        &mut self,
        data: [u8; FRAME],
        playback: Option<&Reference>,
    ) -> Option<[u8; FRAME]> {
        let mic = Features::new(&data);
        let level = mic.level;
        let Some(reference) = playback else {
            // 只用未播放时的音量估计近端说话声，不能让回声自己降低门槛。
            if level >= 128 {
                self.near = level.max(self.near * 63 / 64);
            }
            self.reset_reference();
            // 尾音保护结束时只续发已确认的声音。未确认的起音和单帧候选一律丢弃。
            if !self.onset.sending {
                self.onset.clear();
            }
            let next = if self.open {
                self.pending.replace(data)
            } else {
                self.pending = None;
                Some(data)
            };
            return self.onset.output(next);
        };
        // 起始门槛取近端峰值的 1/4。连续两帧通过后允许较轻的音节。
        let threshold = (self.near / 4).clamp(128, 2048);
        // 只用未放行期间拦下的疑似回声估计峰值，每 40 毫秒衰减 1/16。
        self.echo_peak = self.echo_peak * 15 / 16;
        let decision = self.classify(&data, &mic, reference, threshold);
        let retry = std::mem::take(&mut self.retry);
        let mut out = self.pending.take();
        let can_remember = reference.history.len() >= 2 * N && self.echo_peak < threshold;
        // 复核只用相邻两帧。电平相差不能超过两倍，两帧都必须有稳定的低频声音。
        let pair = |p: &Features| p.level <= level * 2 && level <= p.level * 2;
        let confirm = match decision {
            Evidence::Clear => true,
            Evidence::Borderline => out
                .as_ref()
                .zip(self.previous.as_ref())
                .is_some_and(|(bytes, p)| pair(p) && p.steady(bytes)),
            _ => false,
        };
        if confirm {
            self.candidates += 1;
            self.pending = Some(data);
            // 前帧待复核时 out 为空。当前帧必须独立通过，不能用两帧弱证据开门。
            if retry
                && out.is_none()
                && !self.open
                && !self.onset.sending
                && mic.steady(&data)
                // 首帧可疑时，后一帧低至 0.20 的近期或同延迟回声也足以否决补发。
                && self.previous.as_ref().is_some_and(|p| pair(p)
                   && reference.compare(&mic,None,true,2,Some(p))!=Evidence::Echo)
            {
                out = self.onset.frames.pop_back();
                self.onset.clear();
            }
        } else {
            self.retry = decision == Evidence::Borderline && out.is_none();
            if decision == Evidence::Quiet
                || (decision == Evidence::Borderline && level < threshold)
            {
                self.quiet += 1;
            } else {
                if !self.open {
                    self.echo_peak = self.echo_peak.max(level);
                }
                self.matched += 1;
            }
        }
        if !self.open && !self.onset.sending {
            if let (Some(frame), Some(first), true) = (&out, &self.previous, self.pending.is_some())
            {
                self.onset
                    .confirm(reference, frame, first, &mic, self.echo_peak);
            } else if self.pending.is_none() {
                if out.is_some() || !can_remember {
                    self.onset.clear();
                }
                if can_remember {
                    self.onset.remember(data, &mic);
                }
            }
        }
        if !self.open && self.pending.is_none() {
            out = None;
        }
        self.previous = Some(mic);
        self.open = self.pending.is_some() && out.is_some();
        let out = self.onset.output(out);
        self.passed += u64::from(out.is_some());
        out
    }
    pub(super) fn report(&self) {
        println!(
            "DIALOGUE_ECHO quiet={} matched={} candidates={} passed={}",
            self.quiet, self.matched, self.candidates, self.passed
        );
        println!(
            "DIALOGUE_ONSET selected={} delivered={}",
            self.onset.selected, self.onset.delivered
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
        assert!(reference.matches(&Features::new(&data), None, false));
        reference.written(&data);
        assert!(reference.matches(&Features::new(&data), None, false));
        assert!(Features::new(&data).level >= 32767);
    }

    // 两段音高分别都与播放声部分相似。只有顺序、延迟也吻合时才应拦截。
    fn phrases(gap: bool) -> (Reference, [u8; FRAME], [u8; FRAME]) {
        let mut reference = Reference::default();
        reference.written(&[0; FRAME * 2]);
        reference.written(&pcm(|i| voice(i, 310.0) + voice(i, 351.0)));
        if gap {
            reference.written(&[0; FRAME * 2]);
        }
        reference.written(&pcm(|i| voice(i, 450.0) + voice(i, 492.0)));
        let a = pcm(|i| voice(i, 310.0));
        let b = pcm(|i| voice(i, 450.0));
        (reference, a, b)
    }

    #[test]
    fn unrelated_partial_matches_preserve_the_first_syllable() {
        let (reference, a, b) = phrases(true);
        for data in [a, b] {
            assert!(reference.matches(&Features::new(&data), None, false));
        }
        let mut guard = Guard::default();
        assert!(guard.filter([0; FRAME], Some(&reference)).is_none());
        assert!(guard.filter(a, Some(&reference)).is_none());
        assert_eq!(guard.filter(b, Some(&reference)), Some(a));
        assert_eq!(guard.filter([0; FRAME], None), Some(b));
        assert!(guard.previous.is_none());
        assert_eq!(guard.echo_peak, 0);
    }

    #[test]
    fn consecutive_partial_echo_discards_both_frames() {
        let (reference, a, b) = phrases(false);
        let mut guard = Guard::default();
        for data in [[0; FRAME], a, b] {
            assert!(guard.filter(data, Some(&reference)).is_none());
        }
        assert_eq!((guard.candidates, guard.matched, guard.passed), (1, 1, 0));
        assert!(guard.echo_peak > STRONG);
        guard.flush();
        assert!(guard.previous.is_none() && guard.pending.is_none());
        assert_eq!(guard.echo_peak, 0);
        assert!(guard.filter(a, Some(&reference)).is_none());
        assert_eq!(guard.matched, 2);
    }

    #[test]
    fn inconsistent_gain_is_not_enough_to_block_a_strong_onset() {
        let (reference, a, _) = phrases(false);
        let b = pcm(|i| voice(i, 450.0) / 3);
        let previous = Features::new(&a);
        let current = Features::new(&b);
        assert!(!reference.matches(&current, Some(&previous), false));
        assert!(reference.matches(&current, Some(&previous), true));
        let mut guard = Guard::default();
        assert!(guard.filter([0; FRAME], Some(&reference)).is_none());
        assert!(guard.filter(a, Some(&reference)).is_none());
        assert_eq!(guard.filter(b, Some(&reference)), Some(a));
    }

    #[test]
    fn sudden_playback_return_does_not_confirm_a_pending_frame() {
        let (reference, _, b) = phrases(false);
        let quiet = pcm(|i| voice(i, 310.0) / 3);
        let mut guard = Guard::default();
        for data in [[0; FRAME], quiet, b] {
            assert!(guard.filter(data, Some(&reference)).is_none());
        }
        assert_eq!((guard.candidates, guard.matched, guard.passed), (1, 1, 0));
    }

    #[test]
    fn attenuated_utterance_still_needs_two_frames() {
        let mut reference = Reference::default();
        reference.written(&pcm(|i| voice(i, 205.0)));
        let mut guard = Guard::default();
        let calibration = pcm(|i| voice(i, 361.0));
        guard.filter(calibration, None);
        let soft = pcm(|i| (i32::from(voice(i, 361.0)) * 2 / 7) as i16);
        let level = Features::new(&soft).level;
        assert!((guard.near / 4..guard.near / 3).contains(&level));
        assert!(guard.filter(soft, Some(&reference)).is_none());
        assert!(guard.filter([0; FRAME], Some(&reference)).is_none());
        assert!(guard.filter(soft, Some(&reference)).is_none());
        assert_eq!(guard.filter(soft, Some(&reference)), Some(soft));
    }

    #[test]
    fn high_frequency_energy_alone_does_not_confirm_speech() {
        let mut reference = Reference::default();
        reference.written(&pcm(|i| voice(i, 187.0)));
        let hiss = pcm(|i| (if i % 3 == 0 { 12000 } else { -6000 }) + voice(i, 357.0) / 6);
        let features = Features::new(&hiss);
        assert!(features.level > STRONG && !features.usable);
        let mut guard = Guard::default();
        for _ in 0..4 {
            assert!(guard.filter(hiss, Some(&reference)).is_none());
        }
        assert_eq!(guard.quiet, 4);
        assert_eq!(guard.filter(hiss, None), Some(hiss));
    }

    #[test]
    fn strong_echo_tightens_the_next_decision_only_temporarily() {
        let mut reference = Reference::default();
        let reply = pcm(|i| voice(i, 241.0));
        reference.written(&reply);
        // 反射使主声与麦克风波形的相似度降到 0.20 和 0.30 之间。
        let reflected = pcm(|i| voice(i, 241.0) / 4 - voice(i, 411.0) / 3);
        let mic = Features::new(&reflected);
        assert!(!reference.matches(&mic, None, false));
        assert!(reference.matches(&mic, None, true));
        let mut guard = Guard::default();
        // 首帧尚无连续证据，不能把反射当作插话开头。
        assert!(guard.filter(reflected, Some(&reference)).is_none());
        assert_eq!((guard.matched, guard.candidates), (1, 0));
        for data in [reply, reflected, reflected] {
            assert!(guard.filter(data, Some(&reference)).is_none());
        }
        assert_eq!(guard.matched, 4);
        for _ in 0..40 {
            guard.filter([0; FRAME], Some(&reference));
        }
        assert!(guard.echo_peak < STRONG);
        assert!(guard.filter(reflected, Some(&reference)).is_none());
        assert_eq!(guard.candidates, 1);
    }

    fn onset_fixture() -> (Guard, Reference) {
        let mut reference = Reference::default();
        for _ in 0..4 {
            reference.written(&pcm(|i| voice(i, 183.0)));
        }
        let mut guard = Guard::default();
        guard.filter(vowel(0), None);
        (guard, reference)
    }

    // 模拟“停”开头很轻的送气声。高频占主导，低频仍可比对播放参考。
    fn breath(n: usize) -> [u8; FRAME] {
        let data = pcm(|i| {
            (if (i + n).is_multiple_of(3) { 300 } else { -150 }) + voice(i + n * 960, 647.0) / 100
        });
        let mic = Features::new(&data);
        assert!(!mic.usable && mic.power > 0);
        data
    }

    fn vowel(n: usize) -> [u8; FRAME] {
        pcm(|i| voice(i + n * 960, 367.0))
    }

    #[test]
    fn confirmed_vowel_returns_two_weak_frames_in_order_and_drains() {
        let (mut guard, r) = onset_fixture();
        let silence = [0; FRAME];
        let input = [
            breath(0),
            breath(1),
            vowel(0),
            vowel(1),
            vowel(2),
            silence,
            silence,
            silence,
            silence,
        ];
        let sent: Vec<_> = input
            .into_iter()
            .map(|frame| {
                let out = guard.filter(frame, Some(&r));
                assert!(guard.onset.frames.len() <= 2);
                out
            })
            .collect();
        assert_eq!(
            sent,
            [
                None,
                None,
                None,
                Some(breath(0)),
                Some(breath(1)),
                Some(vowel(0)),
                Some(vowel(1)),
                Some(vowel(2)),
                None
            ]
        );
        assert!(guard.onset.frames.is_empty());
        assert_eq!(
            (guard.onset.selected, guard.onset.delivered, guard.passed),
            (2, 2, 5)
        );
    }

    #[test]
    fn late_attack_does_not_prepend_an_extra_background_frame() {
        let (mut guard, r) = onset_fixture();
        let late = pcm(|i| if i < 720 { 0 } else { voice(i, 367.0) });
        for frame in [breath(0), breath(1), late] {
            assert!(guard.filter(frame, Some(&r)).is_none());
        }
        assert_eq!(guard.filter(vowel(1), Some(&r)), Some(breath(1)));
        assert_eq!(guard.filter(vowel(2), None), Some(late));
        assert_eq!(guard.filter(vowel(3), None), Some(vowel(1)));
        assert_eq!(guard.filter(vowel(4), None), Some(vowel(2)));
    }

    #[test]
    fn no_prefix_without_confirmation_or_across_a_gap() {
        let (mut guard, r) = onset_fixture();
        for frame in [breath(0), breath(1), vowel(0)] {
            assert!(guard.filter(frame, Some(&r)).is_none());
        }
        assert_eq!(guard.filter(vowel(1), None), Some(vowel(1)));
        assert_eq!(guard.onset.selected, 0);
        // 第一个孤立的候选帧中断了连续性。只能补回第二段的起音。
        for frame in [breath(0), vowel(0), breath(1), vowel(1)] {
            assert!(guard.filter(frame, Some(&r)).is_none());
        }
        assert_eq!(guard.filter(vowel(2), Some(&r)), Some(breath(1)));
        assert_eq!(guard.filter([0; FRAME], Some(&r)), Some(vowel(1)));
        assert_eq!(guard.filter([0; FRAME], Some(&r)), Some(vowel(2)));
    }

    #[test]
    fn pause_discards_tentative_and_queued_frames() {
        for count in 1..=5 {
            let (mut guard, r) = onset_fixture();
            for frame in [breath(0), breath(1), vowel(0), vowel(1), vowel(2)]
                .into_iter()
                .take(count)
            {
                guard.filter(frame, Some(&r));
            }
            guard.flush();
            assert!(guard.onset.frames.is_empty() && !guard.onset.sending);
            assert!(guard.filter(vowel(3), Some(&r)).is_none());
            assert_eq!(guard.filter(vowel(4), Some(&r)), Some(vowel(3)));
        }
    }

    #[test]
    fn echo_click_dc_and_missing_reference_are_never_prepended() {
        let (_, r) = onset_fixture();
        let echo = pcm(|i| -voice(i, 183.0) / 12);
        let click = pcm(|i| if i == 731 { 24000 } else { 0 });
        assert!(Features::new(&click).spike);
        for frame in [echo, click, pcm(|_| 31700), [0; FRAME]] {
            let (mut g, _) = onset_fixture();
            for f in [breath(0), frame, vowel(0)] {
                assert!(g.filter(f, Some(&r)).is_none());
            }
            assert_eq!(g.filter(vowel(1), Some(&r)), Some(vowel(0)));
        }
        let (mut g, _) = onset_fixture();
        assert!(g.filter(breath(0), Some(&Reference::default())).is_none());
        assert!(g.filter(vowel(0), Some(&r)).is_none());
        assert_eq!(g.filter(vowel(1), Some(&r)), Some(vowel(0)));
    }

    #[test]
    fn aligned_partial_echo_and_recent_loud_echo_veto_lookback() {
        let (mut g, _) = onset_fixture();
        let (r, _, _) = phrases(false);
        let weak = |hz| pcm(|i| voice(i, hz) / 10);
        for frame in [weak(310.0), weak(450.0), vowel(0)] {
            assert!(g.filter(frame, Some(&r)).is_none());
        }
        assert_eq!(g.filter(vowel(1), Some(&r)), Some(vowel(0)));
        let (mut g, r) = onset_fixture();
        for frame in [pcm(|i| voice(i, 183.0)), breath(0), breath(1), vowel(0)] {
            assert!(g.filter(frame, Some(&r)).is_none());
        }
        assert_eq!(g.filter(vowel(1), Some(&r)), Some(vowel(0)));
    }

    fn weak_pair_reference(gap: usize) -> (Reference, [u8; FRAME], [u8; FRAME]) {
        let mut r = Reference::default();
        r.written(&[0; FRAME * 2]);
        r.written(&pcm(|i| voice(i, 310.0) / 2 + voice(i, 381.0) / 2));
        for _ in 0..gap {
            r.written(&[0; FRAME]);
        }
        (
            r,
            pcm(|i| voice(i, 310.0) / 10),
            pcm(|i| voice(i, 603.0) / 10),
        )
    }

    #[test]
    fn isolated_old_similarity_needs_one_clear_neighbor_in_either_order() {
        let (r, a, b) = weak_pair_reference(32);
        let (x, y) = (Features::new(&a), Features::new(&b));
        assert!(r.matches(&x, None, false));
        assert!(!r.matches(&y, None, false));
        for (one, two) in [(a, b), (b, a)] {
            let mut g = Guard::default();
            assert!(g.filter([0; FRAME], Some(&r)).is_none());
            assert_eq!(g.classify(&a, &x, &r, 540), Evidence::Borderline);
            assert!(g.filter(one, Some(&r)).is_none());
            assert_eq!(g.filter(two, Some(&r)), Some(one));
            assert_eq!(g.filter([0; FRAME], Some(&r)), Some(two));
            assert!(g.filter([0; FRAME], Some(&r)).is_none());
        }
    }

    #[test]
    fn recent_strong_or_aligned_echo_cannot_be_reclassified() {
        let (mut r, a, b) = weak_pair_reference(32);
        let x = Features::new(&a);
        let silent = Features::new(&[0; FRAME]);
        let mut g = Guard::default();
        g.filter([0; FRAME], Some(&r));
        assert_eq!(g.classify(&a, &x, &r, 540), Evidence::Borderline);
        g.echo_peak = 405;
        assert_eq!(g.classify(&a, &x, &r, 540), Evidence::Echo);
        g.echo_peak = 0;
        let partial = pcm(|i| voice(i, 310.0) / 2 + voice(i, 381.0) / 2);
        // 更近的匹配必须优先，即使先扫到了一个可复核的旧片段。
        r.written(&partial);
        assert_eq!(g.classify(&a, &x, &r, 540), Evidence::Echo);
        assert!(g.filter(a, Some(&r)).is_none());
        assert!(g.filter(b, Some(&r)).is_none());
        for strong in [true, false] {
            let mut r = Reference::default();
            r.written(&[0; FRAME * 2]);
            r.written(&b);
            r.written(if strong { &a } else { &partial });
            for _ in 0..32 {
                r.written(&[0; FRAME]);
            }
            let before = if strong { &silent } else { &Features::new(&b) };
            assert_eq!(r.compare(&x, None, false, 3, Some(before)), Evidence::Echo);
        }
    }

    #[test]
    fn only_one_slightly_softer_frame_can_support_a_clear_one() {
        let mut r = Reference::default();
        r.written(&[0; FRAME * 3]);
        let a = pcm(|i| voice(i, 310.0) / 13);
        let b = pcm(|i| voice(i, 603.0) / 10);
        let soft = Features::new(&a).level;
        assert!((405..540).contains(&soft));
        for (one, two) in [(a, b), (b, a)] {
            let mut g = Guard {
                near: 2160,
                ..Guard::default()
            };
            g.filter([0; FRAME], Some(&r));
            assert!(g.filter(one, Some(&r)).is_none());
            assert_eq!(g.filter(two, Some(&r)), Some(one));
            assert_eq!(g.filter([0; FRAME], None), Some(two));
        }
        let mut g = Guard {
            near: 2160,
            ..Guard::default()
        };
        g.filter([0; FRAME], Some(&r));
        for _ in 0..5 {
            assert!(g.filter(a, Some(&r)).is_none());
        }
        assert!(!g.open);
        // 已有很强的相似证据时，原本没有达到门槛的帧也不能参与确认。
        r.written(&a);
        assert!(g.filter(a, Some(&r)).is_none());
        assert!(g.filter(b, Some(&r)).is_none());
    }

    #[test]
    fn ambiguous_frame_expires_across_gap_flush_or_reference_stop() {
        let (r, a, b) = weak_pair_reference(32);
        for mode in 0..4 {
            let mut g = Guard::default();
            g.filter([0; FRAME], Some(&r));
            assert!(g.filter(a, Some(&r)).is_none());
            assert!(g.retry);
            match mode {
                0 => assert!(g.filter([0; FRAME], Some(&r)).is_none()),
                1 => g.flush(),
                2 => assert_eq!(g.filter([0; FRAME], None), Some([0; FRAME])),
                _ => assert!(g.filter(a, Some(&r)).is_none()),
            }
            assert!(!g.retry);
            assert!(g.filter(b, Some(&r)).is_none());
        }
    }

    #[test]
    fn intermittent_playback_cannot_validate_a_borderline_neighbor() {
        let (r, a, _) = weak_pair_reference(32);
        let step = pcm(|i| if i < 240 { 0 } else { voice(i, 603.0) / 10 });
        let z = Features::new(&step);
        assert!(z.usable && !z.steady(&step));
        assert!(!r.matches(&z, None, false));
        for order in [[a, step], [step, a]] {
            let mut g = Guard::default();
            g.filter([0; FRAME], Some(&r));
            for data in order {
                assert!(g.filter(data, Some(&r)).is_none());
            }
            assert!(!g.open);
        }
    }
    #[test]
    fn tighten_two_abrupt_steps_but_allow_a_syllable_with_soft_edges() {
        // 两帧的中间相连。强跳变需要按 0.20 拦截，轻尾音仍按 0.30 判断。
        for (edge, block) in [(0, true), (1, false)] {
            let shape = |v: i16, weak: bool| if weak { edge * (v / 4) } else { v };
            let mut r = Reference::default();
            let source = pcm(|i| shape(voice(i, 241.0), i >= 720));
            r.written(&source);
            let one = pcm(|i| shape(voice(i, 573.0) / 10, i < 240));
            let two = pcm(|i| shape(voice(i, 241.0) / 20 - voice(i, 411.0) / 15, i >= 720));
            let mic = Features::new(&two);
            assert!(r.matches(&mic, None, true));
            assert!(!r.matches(&mic, None, false));
            let mut g = Guard::default();
            g.filter([0; FRAME], Some(&r));
            assert!(g.filter(one, Some(&r)).is_none());
            assert_eq!(g.filter(two, Some(&r)), (!block).then_some(one));
        }
    }
    #[test]
    fn weak_echo_at_the_same_delay_must_not_confirm_a_partial_hit() {
        let a = pcm(|i| voice(i, 310.0) / 10);
        let b = pcm(|i| voice(i, 241.0) / 20 - voice(i, 411.0) / 15);
        let mut r = Reference::default();
        r.written(&[0; FRAME * 2]);
        r.written(&pcm(|i| voice(i, 310.0) / 2 + voice(i, 381.0) / 2));
        r.written(&pcm(|i| voice(i, 241.0)));
        for _ in 0..32 {
            r.written(&[0; FRAME]);
        }
        let mut g = Guard::default();
        g.filter([0; FRAME], Some(&r));
        assert!(g.filter(a, Some(&r)).is_none() && g.retry);
        let x = Features::new(&b);
        assert!(x.steady(&b) && !r.matches(&x, None, false));
        assert_eq!(
            r.compare(&x, None, true, 2, Some(&Features::new(&a))),
            Evidence::Echo
        );
        assert!(g.filter(b, Some(&r)).is_none());
        assert!(!g.open && !g.retry);
        assert_eq!(g.filter([0; FRAME], None), Some([0; FRAME]));
    }
}
