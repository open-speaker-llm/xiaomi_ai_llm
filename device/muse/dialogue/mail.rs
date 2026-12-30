//! LX06 邮件唤醒。发信只由本次语音口令触发，命令行只允许配置和验证授权。
use super::*;
use base64::{engine::general_purpose::STANDARD, Engine};
use std::io::{BufRead, BufReader};

const CONFIG: &str = "wake-mail.json";
const RATE: &str = ".mail-after";
const INTERVAL: u64 = 120;
const HOST: &str = "smtp.gmail.com";
const BODY: &str = "请准备接听我的语音通话。无需回复这封邮件，也不要执行其他操作。";

fn address(value: &str) -> R<&str> {
    let (user, domain) = value.split_once('@').ok_or("mail_address")?;
    if user.is_empty()
        || user.len() > 64
        || user.starts_with('.')
        || user.ends_with('.')
        || user.contains("..")
        || !user
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._+-".contains(&c))
        || value.len() > 254
        || !domain.contains('.')
        || domain.split('.').any(|s| {
            s.is_empty()
                || s.len() > 63
                || s.starts_with('-')
                || s.ends_with('-')
                || !s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-')
        })
    {
        return Err("mail_address");
    }
    Ok(domain)
}

struct Mail<'a> {
    from: &'a str,
    to: &'a str,
    key: &'a str,
}
impl<'a> Mail<'a> {
    fn parse(v: &'a Value) -> R<Self> {
        let from = text(v, "from")?;
        let to = text(v, "to")?;
        let key = text(v, "key")?;
        address(from)?;
        if address(to)? != "muse.ai"
            || from.eq_ignore_ascii_case(to)
            || key.len() != 16
            || !key.bytes().all(|b| b.is_ascii_alphanumeric())
        {
            return Err("mail_config");
        }
        Ok(Self { from, to, key })
    }
}

pub fn configured() -> R<bool> {
    Path::new(ROOT)
        .join(CONFIG)
        .try_exists()
        .map_err(|_| "mail_config")
}

fn saved() -> R<Value> {
    serde_json::from_slice(&read_private(CONFIG)?).map_err(|_| "mail_config")
}

// 不回显地址、服务器原文或授权码。每次读取都有长度上限。
struct Smtp<T: Read + Write>(BufReader<T>);
impl<T: Read + Write> Smtp<T> {
    fn reply(&mut self, expected: &[u16]) -> R<()> {
        let mut line = Vec::new();
        for _ in 0..32 {
            line.clear();
            self.0
                .by_ref()
                .take(1025)
                .read_until(b'\n', &mut line)
                .map_err(|_| "mail_receive")?;
            if !(6..=1024).contains(&line.len()) || !line.ends_with(b"\r\n") {
                return Err("mail_protocol");
            }
            let code = std::str::from_utf8(&line[..3])
                .ok()
                .and_then(|s| s.parse::<u16>().ok())
                .ok_or("mail_protocol")?;
            if !expected.contains(&code) {
                return Err(match code {
                    530 | 534 | 535 => "mail_auth",
                    421 | 450..=452 => "mail_busy",
                    550..=554 => "mail_rejected",
                    _ => "mail_response",
                });
            }
            match line[3] {
                b' ' => return Ok(()),
                b'-' => (),
                _ => return Err("mail_protocol"),
            }
        }
        Err("mail_protocol")
    }
    fn command(&mut self, cmd: &str, status: &[u16]) -> R<()> {
        let stream = self.0.get_mut();
        write!(stream, "{cmd}\r\n")
            .and_then(|_| stream.flush())
            .map_err(|_| "mail_write")?;
        self.reply(status)
    }
    fn login(&mut self, config: &Mail, verify: &impl Fn() -> R<()>) -> R<()> {
        self.reply(&[220])?;
        self.command("EHLO [127.0.0.1]", &[250])?;
        verify()?;
        self.command("AUTH LOGIN", &[334])?;
        self.command(&STANDARD.encode(config.from), &[334])?;
        verify()?;
        self.command(&STANDARD.encode(config.key), &[235])
    }
    fn deliver(&mut self, config: &Mail, verify: &impl Fn() -> R<()>) -> R<()> {
        verify()?;
        let (from, to) = (config.from, config.to);
        self.command(&format!("MAIL FROM:<{from}>"), &[250])?;
        self.command(&format!("RCPT TO:<{to}>"), &[250, 251])?;
        verify()?;
        self.command("DATA", &[354])?;
        let id = wire::uuid()?;
        let domain = address(from)?;
        let date = date()?;
        let body = BODY
            .as_bytes()
            .chunks(57)
            .map(|line| STANDARD.encode(line))
            .collect::<Vec<_>>()
            .join("\r\n");
        let msg = format!("From: <{from}>\r\nTo: <{to}>\r\nDate: {date}\r\nMessage-ID: <{id}@{domain}>\r\nSubject: Muse voice call\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n{body}\r\n.");
        verify()?;
        self.command(&msg, &[250]).map_err(|e| match e {
            "mail_receive" | "mail_write" | "mail_protocol" => "mail_delivery_unknown",
            _ => e,
        })
    }
    fn finish(&mut self) {
        let _ = self.0.get_mut().write_all(b"QUIT\r\n");
        let _ = self.0.get_mut().flush();
    }
}

fn date() -> R<String> {
    let now = resume::now()? as libc::time_t;
    let mut tm = unsafe { std::mem::zeroed::<libc::tm>() };
    if unsafe { libc::gmtime_r(&now, &mut tm) }.is_null() {
        return Err("clock");
    }
    let month = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]
    .get(tm.tm_mon as usize)
    .ok_or("clock")?;
    Ok(format!(
        "{:02} {month} {} {:02}:{:02}:{:02} +0000",
        tm.tm_mday,
        tm.tm_year + 1900,
        tm.tm_hour,
        tm.tm_min,
        tm.tm_sec
    ))
}

fn login(config: &Mail, verify: &impl Fn() -> R<()>) -> R<Smtp<Secure>> {
    verify()?;
    let link = secure_connection(HOST, 465)?;
    link.sock
        .set_read_timeout(Some(Duration::from_secs(5)))
        .map_err(|_| "mail_timeout")?;
    let mut smtp = Smtp(BufReader::new(link));
    smtp.login(config, verify)?;
    Ok(smtp)
}

fn write_private(name: &str, data: &[u8]) -> R<()> {
    let dir = Path::new(ROOT);
    let path = dir.join(format!(".mail-{}", wire::uuid()?));
    let mut f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(&path)
        .map_err(|_| "mail_create")?;
    let result = f
        .write_all(data)
        .and_then(|_| f.sync_all())
        .and_then(|_| fs::rename(&path, dir.join(name)))
        .and_then(|_| File::open(dir)?.sync_all());
    if result.is_err() {
        let _ = fs::remove_file(&path);
    }
    result.map_err(|_| "mail_save")
}

fn check_owner(v: &Value, owner: &str, node: &str) -> R<()> {
    if v["pairing_id"] != owner || v["node_id"] != node {
        return Err("mail_owner");
    }
    Ok(())
}

fn check_update(existing: &Value, config: &Mail, pairing: &Value) -> R<()> {
    check_owner(
        existing,
        text(pairing, "pairing_id")?,
        text(pairing, "node_id")?,
    )?;
    if existing["from"] != config.from || existing["to"] != config.to {
        return Err("mail_address_locked");
    }
    Ok(())
}

pub fn setup() -> R<()> {
    let _lock = exclusive()?;
    let pairing = records()?;
    let mut input = Vec::new();
    std::io::stdin()
        .lock()
        .take(1025)
        .read_to_end(&mut input)
        .map_err(|_| "mail_input")?;
    if input.len() > 1024 {
        return Err("mail_input");
    }
    let request: Value = serde_json::from_slice(&input).map_err(|_| "mail_input")?;
    let config = Mail::parse(&request)?;
    if configured()? {
        check_update(&saved()?, &config, &pairing)?;
    }
    login(&config, &|| Ok(()))?.finish();
    if pairing != records()? {
        return Err("owner_changed");
    }
    let v = serde_json::json!({
        "from": config.from, "to": config.to, "key": config.key,
        "pairing_id": text(&pairing, "pairing_id")?, "node_id": text(&pairing, "node_id")?
    });
    write_private(CONFIG, &serde_json::to_vec(&v).map_err(|_| "mail_config")?)?;
    if saved()? != v {
        return Err("mail_save");
    }
    println!("MAIL_CONFIGURED_NO_MESSAGE");
    Ok(())
}

pub fn check() -> R<()> {
    let _lock = exclusive()?;
    let p = records()?;
    let v = saved()?;
    check_owner(&v, text(&p, "pairing_id")?, text(&p, "node_id")?)?;
    login(&Mail::parse(&v)?, &|| Ok(()))?.finish();
    println!("MAIL_AUTH_OK_NO_MESSAGE");
    Ok(())
}

fn cooling_down(bytes: &[u8], now: u64) -> R<bool> {
    let after = std::str::from_utf8(bytes)
        .ok()
        .and_then(|s| s.parse::<u64>().ok())
        .ok_or("mail_state")?;
    Ok(now < after)
}

pub fn send(session: &Session, verify: &impl Fn() -> R<()>) -> R<()> {
    let v = saved()?;
    check_owner(&v, &session.owner, &session.node)?;
    let config = Mail::parse(&v)?;
    let now = resume::now()?;
    if Path::new(ROOT)
        .join(RATE)
        .try_exists()
        .map_err(|_| "mail_state")?
        && cooling_down(&read_private(RATE)?, now)?
    {
        println!("MAIL_WAKE_COOLDOWN");
        return Ok(());
    }
    let mut smtp = login(&config, verify)?;
    verify()?;
    // 同一把设备锁保护时间戳和发信。即使投递结果不明确，也不立即重发。
    write_private(
        RATE,
        resume::now()?
            .checked_add(INTERVAL)
            .ok_or("clock")?
            .to_string()
            .as_bytes(),
    )?;
    if let Err(e) = smtp.deliver(&config, verify) {
        if e == "mail_delivery_unknown" {
            println!("MAIL_WAKE_UNCONFIRMED");
            return Ok(());
        }
        return Err(e);
    }
    smtp.finish();
    println!("MAIL_WAKE_ACCEPTED");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    use std::io::Cursor;
    const GREETING: &str =
        "220 welcome\r\n250-server\r\n250 AUTH LOGIN\r\n334 user\r\n334 pass\r\n";
    const ENVELOPE: &str = "250 from\r\n250 to\r\n354 go\r\n";

    struct Mock {
        reply: Cursor<Vec<u8>>,
        sent: Vec<u8>,
    }
    impl Read for Mock {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            self.reply.read(buf)
        }
    }
    impl Write for Mock {
        fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
            self.sent.extend_from_slice(data);
            Ok(data.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    fn server(replies: &str) -> Smtp<Mock> {
        Smtp(BufReader::new(Mock {
            reply: Cursor::new(replies.as_bytes().to_vec()),
            sent: vec![],
        }))
    }
    fn mailbox(user: &str, domain: &str) -> String {
        format!("{user}@{domain}")
    }
    fn config() -> Value {
        serde_json::json!({
            "from": mailbox("sender", "unit.example"),
            "to": mailbox("fixture", "muse.ai"),
            "key": "x".repeat(16),
            "pairing_id": "test",
            "node_id": "unit",
        })
    }
    #[test]
    fn reject_unexpected_recipient_headers_and_account_changes() {
        let v = config();
        let sender = mailbox("sender", "unit.example");
        let target = mailbox("fixture", "muse.ai");
        for (k, s) in [
            ("from", format!("{sender}\r\nBcc:{target}")),
            ("to", mailbox("x", "other.test")),
            ("to", format!("{target},{target}")),
            ("to", format!("{target}.example")),
            ("key", "short".to_owned()),
            ("from", mailbox("a", ".example.com")),
            ("from", mailbox("a", "x..y")),
        ] {
            let mut bad = v.clone();
            bad[k] = Value::from(s);
            assert!(Mail::parse(&bad).is_err());
        }
        let c = Mail::parse(&v).unwrap();
        assert!(check_update(&v, &c, &v).is_ok());
        for k in ["from", "to", "node_id", "pairing_id"] {
            let mut other = v.clone();
            other[k] = Value::from("other");
            assert!(check_update(&other, &c, &v).is_err());
        }
    }
    #[test]
    fn setup_login_has_no_sender_recipient_or_body() {
        let v = config();
        let c = Mail::parse(&v).unwrap();
        let mut smtp = server(&format!("{GREETING}235 ok\r\n"));
        smtp.login(&c, &|| Ok(())).unwrap();
        smtp.finish();
        let sent = std::str::from_utf8(&smtp.0.get_ref().sent).unwrap();
        assert_eq!(
            sent,
            format!(
                "EHLO [127.0.0.1]\r\nAUTH LOGIN\r\n{}\r\n{}\r\nQUIT\r\n",
                STANDARD.encode(c.from),
                STANDARD.encode(c.key)
            )
        );
        let mut fail = server(&format!("{GREETING}535 private info\r\n"));
        assert_eq!(fail.login(&c, &|| Ok(())), Err("mail_auth"));
    }
    #[test]
    fn fixed_message_sent_once_even_if_final_response_lost() {
        let v = config();
        let c = Mail::parse(&v).unwrap();
        for (last, expected) in [
            ("250 accepted\r\n", Ok(())),
            ("", Err("mail_delivery_unknown")),
            ("550 rejected\r\n", Err("mail_rejected")),
        ] {
            let mut smtp = server(&format!("{ENVELOPE}{last}"));
            assert_eq!(smtp.deliver(&c, &|| Ok(())), expected);
            let sent = std::str::from_utf8(&smtp.0.get_ref().sent).unwrap();
            assert!(sent.starts_with(&format!(
                "MAIL FROM:<{0}>\r\nRCPT TO:<{1}>\r\nDATA\r\nFrom: <{0}>\r\nTo: <{1}>\r\n",
                c.from, c.to
            )));
            assert_eq!(sent.matches("DATA\r\n").count(), 1);
            let (_, body) = sent.split_once("\r\n\r\n").unwrap();
            let b64 = body.strip_suffix("\r\n.\r\n").unwrap();
            assert!(b64.lines().all(|s| s.len() <= 76));
            assert_eq!(
                STANDARD.decode(b64.replace("\r\n", "")).unwrap(),
                BODY.as_bytes()
            );
            assert!(!sent.contains(c.key));
        }
    }
    #[test]
    fn cancel_before_data_and_before_final_send() {
        let v = config();
        for n in 0..=2 {
            let checks = Cell::new(0);
            let mut smtp = server(ENVELOPE);
            let result = smtp.deliver(&Mail::parse(&v).unwrap(), &|| {
                let i = checks.get();
                checks.set(i + 1);
                if i == n {
                    Err("muted")
                } else {
                    Ok(())
                }
            });
            assert_eq!(result, Err("muted"));
            assert!(!std::str::from_utf8(&smtp.0.get_ref().sent)
                .unwrap()
                .contains("Subject:"));
        }
    }
    #[test]
    fn cooldown_survives_process_exit_and_bad_data_fails_closed() {
        assert_eq!(cooling_down(b"120", 119), Ok(true));
        assert_eq!(cooling_down(b"120", 120), Ok(false));
        assert_eq!(cooling_down(b"invalid", 1000), Err("mail_state"));
    }
}
