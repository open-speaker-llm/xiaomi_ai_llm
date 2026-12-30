//! Muse Linux SDK 0.1.0 的社区设备协议 v5。仅接受手机确认模式。
//! 对照版本、许可与测试方法见 pairing/README.md。每个连接仅使用一个会话。
//! 密钥协商、HKDF 和带认证的加解密由 ring 提供。
use crate::{text, R};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD as B, Engine};
use ring::{
    aead, agreement as ec, digest, hkdf,
    rand::{SecureRandom, SystemRandom},
};
use serde_json::{json, Value as V};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;
const LABEL: &str = "hatch-link ble setup v1";
pub fn random<const N: usize>() -> R<[u8; N]> {
    let mut b = [0; N];
    SystemRandom::new().fill(&mut b).map_err(|_| "rng")?;
    Ok(b)
}

fn decode(s: &str) -> R<Vec<u8>> {
    B.decode(s).map_err(|_| "base64")
}

fn hash(parts: &[&[u8]]) -> digest::Digest {
    let mut ctx = digest::Context::new(&digest::SHA256);
    for part in parts {
        ctx.update(part)
    }
    ctx.finish()
}

fn expand(prk: &hkdf::Prk, label: &[u8]) -> R<Zeroizing<[u8; 32]>> {
    let mut out = Zeroizing::new([0; 32]);
    prk.expand(&[label], hkdf::HKDF_SHA256)
        .map_err(|_| "hkdf")?
        .fill(&mut *out)
        .map_err(|_| "hkdf")?;
    Ok(out)
}

fn key(prk: &hkdf::Prk, d: &[u8]) -> R<aead::LessSafeKey> {
    let v = expand(prk, d)?;
    Ok(aead::LessSafeKey::new(
        aead::UnboundKey::new(&aead::AES_256_GCM, &*v).map_err(|_| "aead")?,
    ))
}

pub struct Link {
    sid: String,
    rx: aead::LessSafeKey,
    tx: aead::LessSafeKey,
    r: u64,
    t: u64,
    until: Instant,
    confirmed: bool,
}

fn nonce(direction: u8, count: u64) -> aead::Nonce {
    // 每次握手生成新密钥，方向和递增计数共同区分记录。
    let mut b = [0; 12];
    b[0] = direction;
    b[4..].copy_from_slice(&count.to_be_bytes());
    aead::Nonce::assume_unique_for_key(b)
}

impl Link {
    pub fn hello(m: &V, mac: &str, node: &str) -> R<(Self, V)> {
        if m["version"] != 5 || m["pairing_auth"] != "none" || m["pairing_policy"] != "confirm_app"
        {
            return Err("policy");
        }
        let (mp, mn) = (text(m, "mobile_pub")?, text(m, "mobile_nonce")?);
        let (pubkey, mnonce) = (decode(mp)?, decode(mn)?);
        if pubkey.len() != 65 || pubkey[0] != 4 || mnonce.len() != 16 {
            return Err("hello");
        }
        let sk = ec::EphemeralPrivateKey::generate(&ec::ECDH_P256, &SystemRandom::new())
            .map_err(|_| "private")?;
        let dp = B.encode(sk.compute_public_key().map_err(|_| "public")?.as_ref());
        let dn = random::<16>()?;
        let dn64 = B.encode(dn);
        let device = format!("hatch-link:{mac}");
        // 字段顺序、分隔符和编码均属于官方协议，不能随意调整。
        let msg = format!(
            "hatch-link-pairing-v5\n\
             version=5\n\
             initiator_role=mobile\n\
             responder_role=link\n\
             device_id={device}\n\
             node_id={node}\n\
             mac={mac}\n\
             model=hatch_link\n\
             firmware_version=0.1.0\n\
             selected_cipher_suite=p256-hkdf-sha256-aes-gcm-v1\n\
             pairing_auth=none\n\
             pairing_auth_epoch=0\n\
             pairing_policy=confirm_app\n\
             confirm_timeout_seconds=0\n\
             mobile_pub={mp}\n\
             device_pub={dp}\n\
             mobile_nonce={mn}\n\
             device_nonce={dn64}"
        );
        let h = hash(&[msg.as_bytes()]);
        let salt = hash(&[&mnonce, &dn, h.as_ref()]);
        let peer = ec::UnparsedPublicKey::new(&ec::ECDH_P256, pubkey);
        let (rx, tx, sid) = ec::agree_ephemeral(sk, &peer, |secret| -> R<_> {
            let root = hkdf::Salt::new(hkdf::HKDF_SHA256, salt.as_ref()).extract(secret);
            let master = expand(&root, LABEL.as_bytes())?;
            let prk = hkdf::Prk::new_less_safe(hkdf::HKDF_SHA256, &*master);
            let id = hash(&[b"hatch-link session id v1", h.as_ref(), secret]);
            Ok((
                key(&prk, b"mobile->device")?,
                key(&prk, b"device->mobile")?,
                B.encode(&id.as_ref()[..16]),
            ))
        })
        .map_err(|_| "agreement")??;
        let ready = json!({
            "type": "pairing_ready", "version": 5, "device_id": device,
            "node_id": node, "mac": mac, "model": "hatch_link", "firmware_version": "0.1.0",
            "pairing_auth": "none", "pairing_auth_epoch": 0, "pairing_policy": "confirm_app",
            "device_pub": dp, "device_nonce": dn64,
            "transcript_hash": B.encode(h.as_ref()), "session_id": sid
        });
        Ok((
            Link {
                sid,
                rx,
                tx,
                r: 0,
                t: 0,
                confirmed: false,
                until: Instant::now() + Duration::from_secs(60),
            },
            ready,
        ))
    }

    pub fn confirmed(&self) -> bool {
        self.confirmed
    }

    pub fn valid(&self) -> R<()> {
        if Instant::now() >= self.until {
            Err("expired")
        } else {
            Ok(())
        }
    }

    pub fn open(&mut self, m: &V) -> R<V> {
        self.valid()?;
        if self.r >= 15 || m["session_id"] != self.sid || text(m, "counter")? != self.r.to_string()
        {
            return Err("order");
        }
        let mut ct = Zeroizing::new(decode(text(m, "ciphertext")?)?);
        let tag = decode(text(m, "tag")?)?;
        if tag.len() != 16 {
            return Err("tag");
        }
        ct.extend_from_slice(&tag);
        let plain = self
            .rx
            .open_in_place(
                nonce(0, self.r),
                aead::Aad::from(format!("{LABEL}|{}|m2d|{}", self.sid, self.r)),
                &mut ct,
            )
            .map_err(|_| "invalid_record")?;
        let v: V = serde_json::from_slice(plain).map_err(|_| "json")?;
        if self.r == 0 {
            if v != json!({"action":"pairing_client_finished"}) {
                return Err("confirmation");
            }
            self.confirmed = true;
        }
        self.r += 1;
        self.until = Instant::now() + Duration::from_secs(120);
        Ok(v)
    }

    pub fn seal(&mut self, m: &V) -> R<V> {
        self.valid()?;
        if !self.confirmed {
            return Err("unconfirmed");
        }
        let mut data = Zeroizing::new(serde_json::to_vec(m).map_err(|_| "data")?);
        let tag = self
            .tx
            .seal_in_place_separate_tag(
                nonce(1, self.t),
                aead::Aad::from(format!("{LABEL}|{}|d2m|{}", self.sid, self.t)),
                &mut data,
            )
            .map_err(|_| "sealed")?;
        let out = json!({
            "type": "pairing_encrypted", "session_id": self.sid, "counter": self.t.to_string(),
            "ciphertext": B.encode(&*data), "tag": B.encode(tag.as_ref())
        });
        self.t += 1;
        Ok(out)
    }
}
