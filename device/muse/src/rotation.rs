//! 仅机主主动按键且 API 明确返回 401 时尝试一次刷新。遇到不确定结果保留标记，不重复请求。
use super::*;
use serde_json::json;

fn sync(dir: &Path) -> R<()> {
    File::open(dir)
        .and_then(|d| d.sync_all())
        .map_err(|_| "state_sync")
}
fn reserve(dir: &Path) -> R<()> {
    let mut f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(dir.join(".refresh-in-progress"))
        .map_err(|_| "refresh_locked")?;
    f.write_all(b"pending\n")
        .and_then(|_| f.sync_all())
        .map_err(|_| "refresh_mark")?;
    sync(dir)
}
fn replace(dir: &Path, new: &Value) -> R<()> {
    let data = serde_json::to_vec(new).map_err(|_| "new_state")?;
    if data.len() > 32768 {
        return Err("too_large");
    }
    let temp = dir.join(".refreshed-pair");
    let mut f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(&temp)
        .map_err(|_| "state_create")?;
    f.write_all(&data)
        .and_then(|_| f.sync_all())
        .map_err(|_| "state_write")?;
    drop(f);
    fs::rename(&temp, dir.join("pairing.json")).map_err(|_| "state_replace")?;
    sync(dir)?;
    fs::remove_file(dir.join(".refresh-in-progress")).map_err(|_| "finish_refresh")?;
    sync(dir)
}
fn credentials(prev: &Value, response: &Value) -> R<Value> {
    let data = response
        .get("payload")
        .filter(|v| v.is_object())
        .unwrap_or(response);
    let mut record = prev.clone();
    record["access_token"] = json!(bearer(text(data, "access_token")?)?);
    record["refresh_token"] = json!(bearer(text(data, "refresh_token")?)?);
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| "clock")?
        .as_secs();
    record["access_token_saved_at"] = json!(secs);
    Ok(record)
}
pub fn refresh(old: &Value) -> R<Value> {
    let dir = Path::new(ROOT);
    let sdk = String::from_utf8(read_private("sdk_token")?).map_err(|_| "sdk_file")?;
    if sdk.len() != 48
        || !sdk.is_ascii()
        || !sdk.starts_with("mgst_")
        || old["sdk_token_hint"] != sdk[..12]
    {
        return Err("maker_changed");
    }
    let key = bearer(
        text(old, "refresh_token")?
            .rsplit(':')
            .next()
            .ok_or("missing_refresh")?,
    )?;
    let body = json!({"device_id":text(old,"node_id")?,"sdk_token":sdk}).to_string();
    let mut conn = tls(API)?;
    if records()? != *old {
        return Err("owner_changed");
    }
    reserve(dir)?;
    if records()? != *old {
        return Err("owner_changed");
    }
    write!(&mut conn,"POST /device_token/refresh HTTP/1.0\r\nHost: {API}\r\nAuthorization: Bearer hatch_refresh:{key}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nUser-Agent: musegadget/0.1.0 (Linux LX06)\r\nConnection: close\r\n\r\n{body}",body.len()).map_err(|_|"refresh_transport")?;
    let updated = credentials(old, &response(conn)?)?;
    if records()? != *old {
        return Err("owner_changed");
    }
    replace(dir, &updated)?;
    println!("ROTATION_OK");
    Ok(updated)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rotation_not_replayed() {
        let dir = std::env::temp_dir().join(format!("lx06-{}", wire::uuid().unwrap()));
        fs::create_dir(&dir).unwrap();
        reserve(&dir).unwrap();
        assert!(reserve(&dir).is_err());
        let before = json!({"pairing_id":"owner","node_id":"test","access_token":"old"});
        assert!(credentials(&before, &json!({"access_token":"new"})).is_err());
        let after = credentials(
            &before,
            &json!({"payload":{"access_token":"new","refresh_token":"example"}}),
        )
        .unwrap();
        assert_eq!(after["pairing_id"], before["pairing_id"]);
        replace(&dir, &after).unwrap();
        let file = dir.join("pairing.json");
        assert_eq!(fs::metadata(&file).unwrap().mode() & 0o777, 0o600);
        assert!(!dir.join(".refresh-in-progress").exists());
        assert_eq!(
            serde_json::from_slice::<Value>(&fs::read(&file).unwrap()).unwrap(),
            after
        );
        fs::remove_file(file).unwrap();
        fs::remove_dir(dir).unwrap();
    }
}
