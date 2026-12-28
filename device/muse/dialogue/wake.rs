//! 仅由通过口令校验的连续对话调用。这里不创建收音套接字或麦克风授权。
use super::*;
use std::sync::mpsc;
use std::thread;

const POLLS: usize = 12;

fn same_service(expected: &Session, fresh: &Session) -> R<()> {
    if fresh.id != expected.id || fresh.owner != expected.owner || fresh.node != expected.node {
        return Err("owner_changed");
    }
    Ok(())
}

// 第一次查询来自口令处理。再核对一次，避免在实例自行恢复后发信。
// 只有这两次都明确休眠才能发信。即使后续仍休眠，也不重复发送。
fn wait(
    original: &Session,
    initial: &str,
    mut lookup: impl FnMut() -> R<(Session, &'static str)>,
    send: impl FnOnce() -> R<()>,
    mut pause: impl FnMut() -> R<()>,
) -> R<Session> {
    let mut once = Some(send);
    for i in 0..=POLLS {
        if i != 0 {
            pause()?;
        }
        let (s, state) = lookup()?;
        same_service(original, &s)?;
        match state {
            "RUNNING" | "ACTIVE" | "READY" => return Ok(s),
            "SUSPENDED" if i == 0 && initial == "SUSPENDED" => {
                once.take().ok_or("mail_already_attempted")?()?;
            }
            "SUSPENDED" | "STARTING" => (),
            _ => return Err("mail_unknown_state"),
        }
    }
    Err("mail_timeout")
}

// 只有第二次确认休眠后才启动播报。首批 PCM 进入播放器就通知发信线程。
// 发信和轮询留在调用线程。离开作用域前必须收回播放器，避免与问候重叠。
pub(super) fn with_cue<T>(
    verify: &(impl Fn() -> R<()> + Sync),
    work: impl FnOnce(&mut dyn FnMut() -> R<()>, &dyn Fn() -> R<()>) -> R<T>,
) -> R<T> {
    let cancelled = AtomicBool::new(false);
    let alive = || {
        if cancelled.load(Ordering::Acquire) {
            return Err("wake_cancelled");
        }
        verify()
    };
    thread::scope(|scope| {
        let mut player = None;
        let mut begin = || {
            alive()?;
            if player.is_some() {
                return Err("duplicate_cue");
            }
            let (tx, rx) = mpsc::sync_channel(1);
            let check = &alive;
            let stop = &cancelled;
            player = Some(
                thread::Builder::new()
                    .stack_size(192 * 1024)
                    .spawn_scoped(scope, move || {
                        let result =
                            play_checked_started(include_bytes!("wake_wait.pcm"), check, || {
                                check()?;
                                println!("MAIL_WAKE_CUE_STARTED");
                                tx.send(()).map_err(|_| "wake_cancelled")
                            });
                        if result.is_err() {
                            stop.store(true, Ordering::Release);
                        } else {
                            println!("MAIL_WAKE_CUE_DONE");
                        }
                        result
                    })
                    .map_err(|_| "cue_worker")?,
            );
            rx.recv_timeout(MS * 2500).map_err(|_| "cue_not_started")?;
            alive()
        };
        let result = work(&mut begin, &alive);
        if result.is_err() {
            cancelled.store(true, Ordering::Release);
        }
        if let Some(worker) = player {
            match worker.join().map_err(|_| "cue_worker")? {
                Err("wake_cancelled") if result.is_err() => (),
                Err(code) => return Err(code),
                Ok(()) => (),
            }
        }
        let value = result?;
        alive()?;
        Ok(value)
    })
}

pub(super) fn start(
    original: &Session,
    initial: &str,
    verify: &(impl Fn() -> R<()> + Sync),
) -> R<(Session, wire::Wire<Secure>)> {
    let check = || {
        verify()?;
        if !original.owned() {
            return Err("owner_changed");
        }
        stop_guard()
    };
    let pause = |alive: &dyn Fn() -> R<()>| {
        for _ in 0..8 {
            sleep(MS * 250);
            alive()?;
        }
        Ok(())
    };
    let query = || {
        check()?;
        let result = lookup_with_status(false)?;
        check()?;
        Ok(result)
    };
    check()?;
    idle()?;
    let began = Instant::now();
    let mut session = with_cue(verify, |begin, alive| {
        let fresh = wait(
            original,
            initial,
            || {
                alive()?;
                query()
            },
            || {
                check()?;
                begin()?;
                let guard = || {
                    alive()?;
                    check()
                };
                guard()?;
                println!(
                    "MAIL_WAKE_DISPATCH elapsed_ms={}",
                    began.elapsed().as_millis()
                );
                mail::send(original, &guard)
            },
            || pause(alive),
        )?;
        println!("MAIL_WAKE_READY elapsed_ms={}", began.elapsed().as_millis());
        Ok(fresh)
    })?;
    // 实例运行后，语音入口可能还在启动。只重连，不再次唤醒或发信。
    for attempt in 0..=2 {
        check()?;
        idle()?;
        match wire::start(&session) {
            Ok(link) => {
                check()?;
                return Ok((session, link));
            }
            Err("service_unreachable") if attempt < 2 => {
                pause(verify)?;
                let (fresh, _) = query()?;
                same_service(original, &fresh)?;
                session = fresh;
            }
            Err(e) => return Err(e),
        }
    }
    Err("service_unreachable")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    fn example() -> Session {
        Session {
            id: "example".into(),
            owner: "owner".into(),
            node: "test".into(),
            token: String::new(),
        }
    }
    #[test]
    fn one_message_for_the_entire_wait() {
        for (initial, states, expected) in [
            (
                "SUSPENDED",
                vec!["SUSPENDED", "SUSPENDED", "STARTING", "RUNNING"],
                1,
            ),
            ("SUSPENDED", vec!["RUNNING"], 0),
            ("SUSPENDED", vec!["STARTING", "READY"], 0),
            ("STARTING", vec!["STARTING", "ACTIVE"], 0),
        ] {
            let sent = Cell::new(0);
            let mut it = states.into_iter();
            let r = wait(
                &example(),
                initial,
                || Ok((example(), it.next().unwrap())),
                || {
                    sent.set(sent.get() + 1);
                    Ok(())
                },
                || Ok(()),
            );
            assert!(r.is_ok() && it.next().is_none());
            assert_eq!(sent.get(), expected);
        }
    }
    #[test]
    fn never_send_on_owner_change_or_uncertain_status() {
        let mut foreign = example();
        foreign.owner = "other".into();
        let result = wait(
            &foreign,
            "SUSPENDED",
            || Ok((example(), "SUSPENDED")),
            || panic!(),
            || panic!(),
        );
        assert_eq!(result.err(), Some("owner_changed"));
        let result = wait(
            &example(),
            "SUSPENDED",
            || Ok((example(), "UNKNOWN")),
            || panic!(),
            || panic!(),
        );
        assert_eq!(result.err(), Some("mail_unknown_state"));
    }
    #[test]
    fn timeout_cancel_or_uncertain_delivery_never_resend() {
        for stop in ["mail_timeout", "muted", "mail_delivery_unknown"] {
            let mut sent = 0;
            let result = wait(
                &example(),
                "SUSPENDED",
                || Ok((example(), "SUSPENDED")),
                || {
                    sent += 1;
                    if stop == "mail_delivery_unknown" {
                        Err(stop)
                    } else {
                        Ok(())
                    }
                },
                || if stop == "muted" { Err(stop) } else { Ok(()) },
            );
            assert_eq!(result.err(), Some(stop));
            assert_eq!(sent, 1);
        }
    }
}
