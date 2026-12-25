//! Seeduplex 3.0 JSON protocol. Never print transcripts or response bodies.
use super::Result;
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde_json::{json, Value};

pub const URL: &str = "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue";
pub const FRAME: usize = 640; // 16 kHz, mono, little-endian i16, 20 ms
pub const CLOSE: &str = r#"{"type":"session.close"}"#;
pub const COMMIT: &str = r#"{"type":"input_audio_buffer.commit"}"#;
pub const MUTE: &str = r#"{"type":"input_audio_mute.commit"}"#;
pub const UNMUTE: &str = r#"{"type":"input_audio_unmute.commit"}"#;

// Full utterance matching. Never retain the transcript in a session or log.
pub fn utterance(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_whitespace() || "，。！？、,.!?".contains(c))
}

pub fn exit_phrase(text: &str) -> bool {
    matches!(
        utterance(text),
        "退出豆包"
            | "关闭豆包"
            | "结束对话"
            | "退出对话"
            | "停止对话"
            | "结束聊天"
            | "不聊了"
            | "再见"
            | "豆包再见"
            | "豆包，再见"
            | "退出"
    )
}

fn compact(text: &str) -> Option<String> {
    if text.len() > 256 {
        return None;
    }
    Some(
        text.chars()
            .filter(|c| !c.is_whitespace() && !"，。！？、,.!?…；;～~".contains(*c))
            .collect(),
    )
}

// Partial updates can change. Only the explicit named command (or its
// polite forms) may qualify for fallback. Never retain arbitrary ASR text.
pub const EXIT_COMMANDS: [&str; 4] = ["退出豆包", "请退出豆包", "退出豆包吧", "请退出豆包吧"];

fn exit_fragment(text: &str) -> Option<&'static str> {
    let piece = compact(text)?;
    EXIT_COMMANDS.iter().find_map(|command| {
        let start = command.find(&piece)?;
        Some(&command[start..start + piece.len()])
    })
}

#[derive(Debug, PartialEq)]
pub enum Intent {
    Exit,
    ExitAfterAck,
    Soundalike,
    CheckFarewell,
    Mention,
    Other,
}

fn strip_one<'a>(text: &'a str, options: &[&str]) -> &'a str {
    options
        .iter()
        .find_map(|p| text.strip_prefix(p))
        .unwrap_or(text)
}

// Limit each optional prefix to one occurrence, in conversational order.
// Never search for an exit command inside a sentence.
fn polite_body(mut text: &str) -> &str {
    for group in [
        &["嗯嗯", "嗯", "啊", "哦"][..],
        &["好的", "好吧", "好", "行了", "行"],
        &["那就", "那么", "那"],
    ] {
        text = strip_one(text, group);
    }
    text.strip_suffix(['吧', '啊', '啦', '呀', '了', '哦'])
        .unwrap_or(text)
}

fn instruction(body: &str) -> &str {
    let body = strip_one(body, &["请你", "请"]);
    let body = strip_one(body, &["帮我"]);
    strip_one(body, &["先"])
}

// ASR may group an acknowledgement and the next command into one item.
// Consume only known acknowledgement clauses, never an arbitrary prefix.
// A bare "退出", another app name or a farewell is insufficient here.
fn exit_after_ack(body: &str) -> Option<Intent> {
    let ack = strip_one(
        body,
        &[
            "我记住了",
            "记住了",
            "我记下了",
            "记下了",
            "我知道了",
            "知道了",
            "我明白了",
            "明白了",
            "我懂了",
            "懂了",
            "我了解了",
            "了解了",
            "我听清了",
            "听清了",
            "收到了",
            "收到",
            "可以了",
            "没事了",
        ],
    );
    let rest = strip_one(ack, &["谢谢你", "谢谢", "多谢"]);
    if rest == body {
        return None;
    }
    let rest = strip_one(rest, &["那就", "那么", "那"]);
    match instruction(rest) {
        "退出豆包" | "退出豆宝" | "退出逗包" | "关闭豆包" | "退出豆包模式" | "结束豆包对话"
        | "结束对话" | "退出对话" | "结束聊天" | "停止对话" => {
            Some(Intent::ExitAfterAck)
        }
        "推出豆包" | "推出豆宝" | "退出都包" => Some(Intent::Soundalike),
        _ => Some(Intent::Other),
    }
}

// More aliases are safe only on the complete final utterance.
fn spoken_exit(text: &str) -> Intent {
    let Some(compact) = compact(text) else {
        return Intent::Other;
    };
    let intent = whole_command(&compact);
    if intent == Intent::Other {
        if mentions_farewell(text, &compact) {
            return Intent::Mention;
        }
        if closing_request(text, &compact) {
            return Intent::CheckFarewell;
        }
    }
    intent
}

fn whole_command(compact: &str) -> Intent {
    let body = polite_body(compact);
    if let Some(intent) = exit_after_ack(body) {
        return intent;
    }
    let command = instruction(body);
    if exit_phrase(command)
        || (command == "不聊" && compact.ends_with("不聊了"))
        || matches!(
            command,
            "豆包退出"
                | "豆包先退出"
                | "退出豆包模式"
                | "结束豆包"
                | "退出豆宝"
                | "退出逗包"
                | "退出逗宝"
                | "退出豆煲"
                | "再见豆包"
                | "退出豆包退出豆包"
                | "结束豆包对话"
                | "退出聊天"
        )
    {
        Intent::Exit
    } else if matches!(command, "推出豆包" | "推出豆宝" | "退出淘宝" | "退出都包") {
        Intent::Soundalike
    } else {
        Intent::Other
    }
}

// A short request can contain an acknowledgement or more words than the
// command grammar accepts. Never act on a substring alone. Only retain a bit
// until the same question receives its first complete reply.
fn contains_any(s: &str, words: &[&str]) -> bool {
    words.iter().any(|word| s.contains(word))
}

fn discussion(text: &str, s: &str) -> bool {
    text.contains(['?', '？', '“', '”', '‘', '’', '"', '「', '」', '《', '》'])
        || contains_any(
            s,
            &[
                "不",
                "别",
                "没",
                "勿",
                "禁止",
                "取消",
                "如果",
                "假如",
                "的话",
                "后",
                "之前",
                "吗",
                "么",
                "为什么",
                "哪",
                "如何",
                "能否",
                "是否",
                "意思",
                "翻译",
                "复述",
                "重复",
                "解释",
                "说",
                "提到",
                "口令",
                "步骤",
                "方法",
                "教我",
                "示范",
                "例子",
                "造句",
                "命令",
                "提示",
                "账号",
                "登录",
                "淘宝",
                "游戏",
            ],
        )
}

fn closing_request(text: &str, s: &str) -> bool {
    if s.chars().count() > 32 || discussion(text, s) {
        return false;
    }
    contains_any(
        s,
        &[
            "退出豆",
            "退出逗",
            "退出都包",
            "推出豆包",
            "豆包退出",
            "退出对话",
            "关闭豆包",
            "关掉豆包",
            "结束豆包",
            "结束对话",
            "结束本次对话",
            "结束聊天",
            "结束这次对话",
            "先退出",
            "再见",
            "拜拜",
            "聊到这里",
            "聊到这儿",
        ],
    ) || s.ends_with("退出")
        || s.ends_with("退出吧")
}

// A request to translate/quote a sign-off is not a request to sign off.
// Do not use the much wider request filter here: the ASR command may be absent.
fn mentions_farewell(text: &str, s: &str) -> bool {
    contains_any(
        s,
        &[
            "退出",
            "再见",
            "先退",
            "拜拜",
            "结束对话",
            "告别",
            "结束本次对话",
        ],
    ) && (text.contains(['“', '”', '‘', '’', '"', '「', '」', '《', '》'])
        || contains_any(
            s,
            &[
                "不要",
                "不能",
                "不想",
                "不是要",
                "别退",
                "别说",
                "不许",
                "怎么",
                "如何",
                "为什么",
                "什么意思",
                "请说",
                "说过",
                "说一遍",
                "复述",
                "重复",
                "教我",
                "翻译",
                "英文",
                "英语",
                "造句",
                "解释",
                "口令",
                "退出淘宝",
                "步骤",
                "退出豆包以后",
                "退出豆包之后",
            ],
        ))
}

#[derive(Debug, PartialEq)]
pub enum Farewell {
    None,
    Contextual,
    Clear,
}

// Only a complete, first-person sign-off can end the session on its own.
// A courtesy such as "随时找我" still needs an independent user request.
fn clear_farewell(text: &str) -> bool {
    let Some(s) = compact(text) else { return false };
    if s.chars().count() > 48 || text.contains(['?', '？', '“', '”', '"', '「', '」', '《', '》'])
    {
        return false;
    }
    let body = strip_one(
        &s,
        &[
            "没问题",
            "好嘞",
            "好哒",
            "好啊",
            "好呀",
            "行吧",
            "收到",
            "明白",
        ],
    );
    let body = polite_body(body);
    if ["再见", "拜拜", "下次见", "下次再聊", "下次再见"]
        .iter()
        .any(|signoff| body.ends_with(signoff))
        && !discussion(text, body)
        && (body.starts_with("祝你")
            || body.starts_with("祝您")
            || body.starts_with("很高兴为你")
            || body.starts_with("很高兴为您")
            || contains_any(body, &["随时找我", "随时叫我", "随时喊我", "下次再来找我"]))
    {
        return true;
    }
    let body = strip_one(body, &["我就", "我", "咱们", "我们"]);
    let body = strip_one(body, &["先", "就先"]);
    for signoff in [
        "退出豆包",
        "退出对话",
        "退出",
        "结束本次对话",
        "结束对话",
        "再见",
        "拜拜",
        "回见",
        "下次见",
        "下次再聊",
        "下回再聊",
        "下次再见",
    ] {
        let Some(tail) = body.strip_prefix(signoff) else {
            continue;
        };
        let tail = strip_one(tail, &["了", "啦", "喽", "咯", "呀", "哦", "吧", "啊"]);
        if tail.is_empty()
            || matches!(tail, "再见" | "拜拜" | "下次再聊" | "下次见" | "下次再见")
            || (tail.chars().count() <= 22
                && (tail.starts_with("祝你")
                    || tail.starts_with("祝您")
                    || contains_any(
                        tail,
                        &[
                            "随时叫我",
                            "随时找我",
                            "随时喊我",
                            "再叫我",
                            "再喊我",
                            "再找我",
                        ],
                    ))
                && !discussion(text, tail))
        {
            return true;
        }
    }
    false
}

fn farewell(text: &str) -> Farewell {
    if clear_farewell(text) {
        Farewell::Clear
    } else if contextual_farewell(text) {
        Farewell::Contextual
    } else {
        Farewell::None
    }
}

fn contextual_farewell(text: &str) -> bool {
    let Some(s) = compact(text) else { return false };
    if s.chars().count() > 48
        || discussion(text, &s)
        || contains_any(
            &s,
            &[
                "英语",
                "翻译",
                "确认",
                "确定",
                "可以通过",
                "需要你",
                "步骤",
                "的意思",
            ],
        )
    {
        return false;
    }
    contains_any(
        &s,
        &[
            "退出",
            "再见",
            "拜拜",
            "回见",
            "下次见",
            "下次再聊",
            "下回再聊",
            "结束对话",
            "结束本次对话",
            "随时叫我",
            "随时喊我",
            "随时找我",
        ],
    )
}

pub fn create(voice: &str, duplex: bool) -> String {
    let mut request = json!({
        "type":"session.create",
        "session":{
            "model":"1.2.6.1",
            "instructions":"你是智能音箱的语音助手。自然、简短地回答，不要使用 Markdown。",
            "audio":{
                "input":{"format":{"type":"pcm","rate":16000}},
                "output":{"format":{"type":"pcm_s16le","rate":24000},"voice":voice}
            }
        }
    });
    if duplex {
        request["session"]["instructions"] = json!("你是智能音箱的语音助手。自然、简短地回答，不要使用 Markdown。用户明确要求结束本次对话时只回答“好的，再见。”。对提问、否定和引用正常回答。");
        let context =
            json!({"hotwords":[{"word":"退出豆包"},{"word":"关闭豆包"},{"word":"结束对话"}]});
        request["session"]["extension"] = json!({"asr":{"extra":{
            "enable_asr_twopass":true, "context":context.to_string()
        }}});
    }
    request.to_string()
}

pub fn append(pcm: &[u8; FRAME]) -> String {
    json!({"type":"input_audio_buffer.append","audio":B64.encode(pcm)}).to_string()
}

#[derive(Debug, PartialEq)]
pub enum Event {
    Ready,
    Closed,
    Committed,
    SpeechStart(String),
    SpeechProgress {
        item: Option<String>,
        fragment: Option<&'static str>,
    },
    SpeechFinal {
        item: Option<String>,
        intent: Intent,
        empty: bool,
    },
    ReplyTextDone {
        question: String,
        farewell: Farewell,
    },
    Started(Option<String>),
    Audio(Vec<u8>),
    AudioDone,
    Done,
    Canceled,
    Idle,
    Other,
}

// Count only the per-response usage returned by the provider. Do not log
// arbitrary server fields, transcripts, identifiers or credentials.
fn usage_line(usage: &Value) -> Option<String> {
    let total = usage["total_tokens"].as_u64()?;
    let count = |n: &Value| n.as_u64().map_or_else(|| "-".to_owned(), |n| n.to_string());
    let input = &usage["input_token_details"];
    let output = &usage["output_token_details"];
    Some(format!(
        "DOUBAO_USAGE total={total} text_in={} audio_in={} text_out={} audio_out={} cached_in={}",
        count(&input["text_tokens"]),
        count(&input["audio_tokens"]),
        count(&output["text_tokens"]),
        count(&output["audio_tokens"]),
        count(&input["cached_tokens"])
    ))
}

#[test]
fn usage_accepts_only_numeric_counters() {
    let v = json!({"total_tokens":2241,
        "input_token_details":{"text_tokens":2034,"audio_tokens":50,"cached_tokens":0},
        "output_token_details":{"text_tokens":89,"audio_tokens":68},"unknown":"secret"});
    assert_eq!(
        usage_line(&v).unwrap(),
        "DOUBAO_USAGE total=2241 text_in=2034 audio_in=50 text_out=89 audio_out=68 cached_in=0"
    );
    assert_eq!(usage_line(&json!({"total_tokens":"do not log"})), None);
    assert_eq!(
        usage_line(&json!({"total_tokens":1,"input_token_details":{"text_tokens":"private"}}))
            .unwrap(),
        "DOUBAO_USAGE total=1 text_in=- audio_in=- text_out=- audio_out=- cached_in=-"
    );
}

pub fn parse(text: &str) -> Result<Event> {
    let v: Value = serde_json::from_str(text).map_err(|_| "invalid JSON")?;
    let item = || {
        v["item_id"]
            .as_str()
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
    };
    if v["type"] == "response.done" {
        if let Some(counters) = usage_line(&v["response"]["usage"]) {
            eprintln!("{counters}");
        }
    }
    match v["type"].as_str().ok_or("missing event type")? {
        "session.created" if v["session"]["id"].as_str().is_some_and(|id| !id.is_empty()) => {
            Ok(Event::Ready)
        }
        "session.created" => Err("no session id"),
        "session.closed" => Ok(Event::Closed),
        "input_audio_buffer.committed" => Ok(Event::Committed),
        "conversation.item.input_audio_transcription.started" => {
            Ok(Event::SpeechStart(item().ok_or("missing speech id")?))
        }
        "conversation.item.input_audio_transcription.delta" => Ok(Event::SpeechProgress {
            item: item(),
            fragment: v["delta"]
                .as_str()
                .filter(|s| !s.is_empty())
                .and_then(exit_fragment),
        }),
        "response.output_text.done" => {
            let Some(id) = v["question_id"].as_str().filter(|s| !s.is_empty()) else {
                return Ok(Event::Other);
            };
            Ok(Event::ReplyTextDone {
                question: id.to_owned(),
                farewell: v["text"].as_str().map_or(Farewell::None, farewell),
            })
        }
        "response.output_audio.started" => {
            Ok(Event::Started(v["question_id"].as_str().map(str::to_owned)))
        }
        "response.output_audio.delta" => {
            let data = B64
                .decode(v["delta"].as_str().ok_or("missing audio")?)
                .map_err(|_| "invalid Base64")?;
            if data.is_empty() || data.len() % 2 != 0 {
                return Err("invalid PCM length");
            }
            Ok(Event::Audio(data))
        }
        "response.output_audio.done" => Ok(Event::AudioDone),
        "response.done"
            if matches!(
                v["response"]["status"].as_str(),
                Some("cancelled" | "canceled")
            ) =>
        {
            Ok(Event::Canceled)
        }
        "response.done"
            if matches!(
                v["response"]["status"].as_str(),
                Some("failed" | "incomplete")
            ) =>
        {
            Err("response failed")
        }
        "response.done" => Ok(Event::Done),
        "response.canceled" | "response.cancelled" => Ok(Event::Canceled),
        "conversation.item.input_audio_transcription.completed" => {
            // Seeduplex returns "text". Older fixtures use "transcript".
            let text = v["text"]
                .as_str()
                .filter(|text| !text.trim().is_empty())
                .or_else(|| v["transcript"].as_str())
                .unwrap_or_default();
            Ok(Event::SpeechFinal {
                item: item(),
                intent: spoken_exit(text),
                empty: text.trim().is_empty(),
            })
        }
        "conversation.item.input_audio_transcription.failed" => Err("speech recognition failed"),
        "error" => {
            let code = [
                &v["error"]["code"],
                &v["error"]["status_code"],
                &v["status_code"],
                &v["code"],
            ]
            .into_iter()
            .find_map(|n| n.as_u64().or_else(|| n.as_str()?.parse().ok()));
            if let Some(code) = code {
                eprintln!("DOUBAO_ERROR code={code}");
            }
            Err("service error")
        }
        _ => Ok(Event::Other),
    }
}
