//! 独立离线对照。只生成数字信号，不使用扬声器、麦克风、网络或账号。
const FRAME: usize = 1920;
mod echo;
use echo::{Guard, Reference};

fn wave(i: usize, hz: f64) -> i16 {
    let t = i as f64 / 24000.0;
    let p = std::f64::consts::TAU * (t * hz + 3.0 * (t * 11.).sin() + 0.72 * (t * 17.).sin());
    (5200.0 * p.sin()
        + 2700.0 * (p * 2.0).sin()
        + 1100.0 * (p * 5.0).sin()
        + 1700.0 * (p * 8.0).sin()) as i16
}

fn pcm(f: impl Fn(usize) -> i16) -> [u8; FRAME] {
    let mut out = [0u8; FRAME];
    for (k, b) in out.chunks_exact_mut(2).enumerate() {
        b.copy_from_slice(&f(k).to_le_bytes())
    }
    out
}

fn main() {
    for (label, near, extra) in [
        ("echo", None, false),
        ("multipath", None, true),
        ("mixed_164", Some(164.0), false),
        ("mixed_210", Some(210.0), false),
    ] {
        let mut gate = Guard::default();
        let mut reference = Reference::default();
        gate.filter(pcm(|k| wave(k, 164.0)), None);
        for i in 0..75 {
            reference.written(&pcm(|k| wave(i * 960 + k, 233.0)));
        }
        let mut passed = 0;
        for i in 75..325 {
            let n = i * 960;
            reference.written(&pcm(|k| wave(n + k, 233.0)));
            let data = pcm(|k| {
                // 每 40 毫秒让回声延迟再增加一个采样点。
                let j = n + k - 5313 - i;
                let echo = wave(j, 233.0) / 3 - wave(j - 71, 233.0) / 6 + wave(j - 180, 233.0) / 7;
                if let Some(hz) = near {
                    wave(n + k, hz) + echo / 2
                } else if extra {
                    echo + wave(j - 1389, 233.0) / 4 - wave(j - 348, 233.0) / 5
                } else {
                    echo
                }
            });
            passed += usize::from(gate.filter(data, Some(&reference)).is_some());
        }
        gate.flush();
        print!("{label} ");
        gate.report();
        assert_eq!(passed > 0, near.is_some(), "{label}");
    }
}
