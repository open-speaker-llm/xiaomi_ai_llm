//! 只编入测试程序。用合成 PCM 和本地事件验证收音、播放和结束通话的顺序。
use super::*;
use crate::voice::{Audio, FRAME};
use crate::wire::{Channel, Input};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::json;
use std::collections::VecDeque;
#[derive(Default)]
struct Sim {
    cue: bool,
    active: bool,
    played: usize,
    muted: bool,
}
impl Audio for Sim {
    fn valid(&self) -> R<()> {
        if self.muted {
            Err("muted")
        } else {
            Ok(())
        }
    }
    fn listen(&mut self) -> R<()> {
        assert!(!self.cue);
        self.active = true;
        self.cue = true;
        Ok(())
    }
    fn next(&mut self) -> R<Option<[u8; FRAME]>> {
        assert!(self.active);
        Ok(Some([7; FRAME]))
    }
    fn silence(&mut self) {
        self.active = false
    }
    fn playback(&mut self, b: &[u8]) -> R<()> {
        assert!(!self.active);
        self.played += b.len();
        Ok(())
    }
}
#[derive(Default)]
struct Mock {
    call: String,
    inbox: VecDeque<Input>,
    frames: usize,
    events: usize,
    ended: bool,
    closed: bool,
    quota: bool,
    bad_id: bool,
    refused_end: bool,
}
impl Mock {
    fn add(&mut self, v: Value) {
        self.inbox.push_back(Input {
            id: 1,
            status: None,
            data: format!("{v}\n").into_bytes(),
            end: false,
        })
    }
}
impl Channel for Mock {
    fn open(&mut self, id: &str) -> R<()> {
        self.call = id.into();
        Ok(())
    }
    fn event(&mut self, v: Value) -> R<()> {
        self.events += 1;
        match v["type"].as_str().unwrap() {
            "hatch.voice.call.start" => assert_eq!(v["call_id"], self.call),
            "hatch.voice.capability.offer" => {
                self.inbox.push_back(Input {
                    id: 1,
                    status: Some(if self.quota { 402 } else { 200 }),
                    data: vec![],
                    end: false,
                });
                let id = if self.bad_id {
                    "other"
                } else {
                    self.call.as_str()
                };
                self.add(json!({"type":"hatch.voice.session","call_id":id,"session_id":"current"}))
            }
            "input_audio_buffer.append" => {
                assert_eq!(
                    STANDARD.decode(v["audio"].as_str().unwrap()).unwrap().len(),
                    FRAME
                );
                self.frames += 1;
                if self.frames == 2 {
                    self.add(
                        json!({"type":"input_audio_buffer.speech_started","item_id":"caller"}),
                    );
                    self.add(json!({"type":"continuous_audio_video.delta","response_id":"reply","audio_delta":{"audio_frames":STANDARD.encode([24u8;FRAME])}}));
                    self.add(json!({"type":"hatch.voice.turn_started","item_id":"caller","submission_message_id":"turn"}));
                    self.add(json!({"type":"response.done","response":{"status":"completed"}}));
                    self.inbox.push_back(Input {
                        id: 1,
                        status: None,
                        data: vec![],
                        end: true,
                    });
                }
            }
            _ => panic!("unhandled event"),
        }
        Ok(())
    }
    fn poll(&mut self) -> R<Option<Input>> {
        std::thread::sleep(Duration::from_millis(2));
        Ok(self.inbox.pop_front())
    }
    fn finish(&mut self, v: Value) -> R<()> {
        assert_eq!(v["call_id"], self.call);
        self.ended = true;
        if self.refused_end {
            return Err("end_refused");
        }
        Ok(())
    }
    fn close(&mut self) {
        self.closed = true
    }
}
#[test]
fn synthetic_turn() {
    let mut m = Mock::default();
    let mut a = Sim::default();
    voice::run(&mut m, &mut a, "test").unwrap();
    assert!(m.ended && m.closed && !a.active && a.cue && m.frames >= 2);
    assert_eq!(a.played, FRAME);
}
#[test]
fn no_audio_before_admission() {
    for bad_id in [true, false] {
        let mut m = Mock {
            bad_id,
            quota: !bad_id,
            ..Default::default()
        };
        let mut a = Sim::default();
        assert!(voice::run(&mut m, &mut a, "test").is_err());
        assert!(!a.active && !a.cue && a.played == 0 && m.frames == 0 && m.closed && m.ended);
    }
}
#[test]
fn no_audio_after_unconfirmed_end() {
    let mut m = Mock {
        refused_end: true,
        ..Default::default()
    };
    let mut a = Sim::default();
    assert_eq!(voice::run(&mut m, &mut a, "test"), Err("end_refused"));
    assert_eq!(a.played, 0);
}
#[test]
fn muted_before_start() {
    let mut m = Mock::default();
    let mut a = Sim {
        muted: true,
        ..Default::default()
    };
    assert_eq!(voice::run(&mut m, &mut a, "test"), Err("muted"));
    assert_eq!(m.events, 0);
}
#[test]
fn match_only_the_selected_lease() {
    let services = json!({"vm_list":[{"vm_id":"a","vm_ws_url":"wss://a.test","vm_auth_token":"sample1"},{"vm_id":"b","vm_ws_url":"wss://b.test","vm_auth_token":"sample2"}]});
    assert!(select(&services, None).is_err());
    assert!(select(&services, Some("other")).is_err());
    assert_eq!(select(&services, Some("b")).unwrap().0, "b");
}
