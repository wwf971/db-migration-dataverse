//! A connection made in the tool (doc/chk_impl_exec_tool.md#a-connection-made-here): what a person types
//! of it checked, tried (who it reaches its database as), and written as the connection file the other
//! tools write (`dmt.resource/1`, kind `connection`), under a file name of the person's own.
//!
//! ```text
//! said_check(said)             { name, url, apiVersion?, auth: { kind, user?, domain?, tenant?, clientId? }, option? }
//!                              -> the data of the connection, as its file keeps it
//! connection_of(said, secret)  the connection in memory: what a test asks, before anything is written
//! file_text(data, key, secret) the text of its file; the secrets beside its items only when a person
//!                              said to keep them (in clear: said where it is chosen)
//! file_name_check(name)        a file name of a person's own, with .yaml
//! ```

use serde_json::{Map, Value, json};

use crate::driver::auth::Connection;
use crate::driver::connection::{AUTH_KIND_LIST, METHOD_WEBAPI, SecretMap, connection_of_resource, secret_list_of};
use crate::error::{Result, invalid};
use crate::value::text_at;

/// the longest name of a file, its extension included
const FILE_NAME_MAX: usize = 150;
const EXTENSION: &str = ".yaml";

fn trimmed<'a>(map: &'a Value, key: &str) -> &'a str {
    text_at(map, key).trim()
}

/// What a person typed of a connection, as the data of a connection file: refused when something a
/// connection of its kind needs is missing
pub fn said_check(said: &Value) -> Result<Value> {
    said_check_with(said, true)
}

/// the same of a connection still being made (is_whole false): it may have no name and name no database
/// yet, as its environment is asked for with what is typed of it so far
pub fn said_check_with(said: &Value, is_whole: bool) -> Result<Value> {
    let name = trimmed(said, "name");
    if is_whole && name.is_empty() {
        return Err(invalid("a connection has a name"));
    }
    let url = trimmed(said, "url").trim_end_matches('/');
    if is_whole && !(url.starts_with("https://") || url.starts_with("http://")) {
        return Err(invalid("the url of the database begins with https:// or http:// (https://<org>.crm7.dynamics.com, http://<server>/<org>)"));
    }
    let auth_said = said.get("auth").cloned().unwrap_or_else(|| json!({}));
    let kind = Some(trimmed(&auth_said, "kind")).filter(|kind| !kind.is_empty()).unwrap_or("none");
    if !AUTH_KIND_LIST.contains(&kind) {
        return Err(invalid(format!("a connection signs in by {}, not by {kind}", AUTH_KIND_LIST.join(", "))));
    }
    // what each kind is asked: needed, then what it may also say
    let (need_list, may_list): (&[&str], &[&str]) = match kind {
        "basic" => (&["user"], &[]),
        "ntlm" => (&["user"], &["domain"]),
        "oauth-client-credentials" => (&["tenant", "clientId"], &["authority", "scope"]),
        "entra-user" => (&[], &["user", "tenant", "clientId", "authority"]),
        _ => (&[], &[]),
    };
    let mut auth = Map::new();
    auth.insert("kind".into(), json!(kind));
    for key in need_list.iter().chain(may_list.iter()) {
        let value = trimmed(&auth_said, key);
        if value.is_empty() {
            if need_list.contains(key) {
                return Err(invalid(format!("a connection signing in by {kind} says its {key}")));
            }
            continue;
        }
        auth.insert((*key).into(), json!(value));
    }
    let mut data = Map::new();
    data.insert("name".into(), json!(name));
    let description = trimmed(said, "description");
    if !description.is_empty() {
        data.insert("description".into(), json!(description));
    }
    data.insert("method".into(), json!(METHOD_WEBAPI));
    data.insert("url".into(), json!(url));
    let api_version = trimmed(said, "apiVersion");
    if !api_version.is_empty() {
        if !api_version.chars().all(|one| one.is_ascii_digit() || one == '.') {
            return Err(invalid("the version of the Web API is a number as 9.2"));
        }
        data.insert("apiVersion".into(), json!(api_version));
    }
    data.insert("auth".into(), Value::Object(auth));
    if let Some(option) = said.get("option").filter(|option| option.as_object().is_some_and(|map| !map.is_empty())) {
        data.insert("option".into(), option.clone());
    }
    Ok(Value::Object(data))
}

/// the secrets a person typed for a connection of its kind: only those its kind asks for
pub fn secret_check(data: &Value, secret: Option<&Value>) -> Result<SecretMap> {
    let kind = text_at(&data["auth"], "kind");
    let mut out = SecretMap::new();
    for (key, value) in secret.and_then(Value::as_object).into_iter().flatten() {
        if !secret_list_of(kind).contains(&key.as_str()) {
            return Err(invalid(format!("a connection signing in by {kind} takes no secret {key}")));
        }
        if let Some(text) = value.as_str().filter(|text| !text.is_empty()) {
            out.insert(key.clone(), text.to_string());
        }
    }
    Ok(out)
}

/// the resource file of a connection, as a value: its data the one item of it
fn resource_of(data: &Value, key: &str) -> Value {
    let name = text_at(data, "name");
    json!({
        "format": "dmt.resource/1", "kind": "connection", "name": name, "key": key,
        "itemList": [{ "part": "", "kind": "connection", "name": name, "lang": "yaml", "data": data }],
    })
}

/// what a connection file holds, to be written again: the data of its connection, its key, and what it
/// signs in with when the file keeps it
pub struct FileRead {
    pub data: Value,
    pub key: String,
    pub secret: SecretMap,
}

/// A connection file read to be changed: refused when it is none
pub fn file_read(path: &std::path::Path) -> Result<FileRead> {
    let whole = path.to_string_lossy();
    // held as a connection file first: what the tool would not use is not rewritten either
    crate::driver::connection::connection_file_open(&whole)?;
    let text = std::fs::read_to_string(path).map_err(|error| crate::error::external(format!("the connection file {whole} cannot be read: {error}")))?;
    let raw = dmt_base::yaml::yaml_read(text.strip_prefix('\u{feff}').unwrap_or(&text)).map_err(|error| invalid(format!("{whole} is no connection file: {}", error.message)))?;
    let main = raw.get("itemList").and_then(Value::as_array).into_iter().flatten().find(|item| text_at(item, "part").is_empty() && text_at(item, "kind") == "connection");
    let Some(data) = main.and_then(|item| item.get("data")).filter(|data| data.is_object()) else {
        return Err(invalid(format!("{whole} holds no connection")));
    };
    let mut data = data.clone();
    if text_at(&data, "name").is_empty() {
        data["name"] = json!(text_at(&raw, "name"));
    }
    let key = Some(text_at(&raw, "key")).filter(|key| !key.is_empty()).map(str::to_string).unwrap_or_else(crate::output::id_new);
    Ok(FileRead { data, key, secret: crate::driver::connection::secret_of_resource(&raw) })
}

/// The connection in memory, of what a person typed: what a test asks (WhoAmI) before anything is written
pub fn connection_of(data: &Value, secret: SecretMap) -> Result<Connection> {
    let config = connection_of_resource(&resource_of(data, "new"), "the connection being made")?;
    Ok(Connection::new(config, secret))
}

/// The text of the connection file: the resource, and beside its items the secrets a person said to keep
/// in it (`secret`: in clear, read by this tool from a file of the connection folder alone)
pub fn file_text(data: &Value, key: &str, secret_kept: &SecretMap) -> Result<String> {
    let mut resource = resource_of(data, key);
    let mut header = String::from(
        "A connection file of db-migration-tool (dmt.resource/1, kind connection), made in the Migration check execution tool.\nmethod webapi: the Dataverse Web API. auth.kind: none, bearer, basic, ntlm, oauth-client-credentials, entra-user.\n移行検証実行ツールで作成したコネクションファイルです。\n",
    );
    if !secret_kept.is_empty() {
        let mut said = Map::new();
        let mut key_list: Vec<&String> = secret_kept.keys().collect();
        key_list.sort();
        for key in key_list {
            said.insert(key.clone(), json!(secret_kept[key]));
        }
        resource["secret"] = Value::Object(said);
        header.push_str("It holds a secret IN CLEAR (secret, at its end): whoever reads this file reads it. Keep it where only those who run the check reach it.\nこのファイルにはパスワードなどが平文で含まれています（末尾の secret）。検証を実行する人だけが読める場所に置いてください。\n");
    } else {
        header.push_str("It holds no secret: what it signs in with is typed in the tool, and kept in memory alone.\nパスワードなどは含みません。ツールで入力し、メモリーにだけ保持します。\n");
    }
    let text = crate::output::yaml_text(&resource)?;
    Ok(format!("{}{text}", header.lines().map(|line| format!("# {line}\n")).collect::<String>()))
}

/// A file name of a person's own, with its extension: refused when a file system would refuse it
pub fn file_name_check(name: &str) -> Result<String> {
    let name = name.trim();
    let stem = name.strip_suffix(EXTENSION).or_else(|| name.strip_suffix(".yml")).unwrap_or(name).trim();
    if stem.is_empty() {
        return Err(invalid("the file has a name"));
    }
    if stem.chars().any(|one| one.is_control() || "<>:\"/\\|?*".contains(one)) {
        return Err(invalid("a file name holds none of < > : \" / \\ | ? *"));
    }
    if stem.ends_with('.') || stem.ends_with(' ') {
        return Err(invalid("a file name does not end with a dot or a space"));
    }
    let reserved = ["CON", "PRN", "AUX", "NUL"];
    let upper = stem.split('.').next().unwrap_or("").to_uppercase();
    let is_port = (upper.starts_with("COM") || upper.starts_with("LPT")) && upper.len() == 4 && upper.as_bytes()[3].is_ascii_digit() && upper.as_bytes()[3] != b'0';
    if reserved.contains(&upper.as_str()) || is_port {
        return Err(invalid(format!("{stem} is a name Windows keeps for itself: choose another")));
    }
    let out = format!("{stem}{EXTENSION}");
    if out.chars().count() > FILE_NAME_MAX {
        return Err(invalid(format!("a file name is at most {FILE_NAME_MAX} characters long")));
    }
    Ok(out)
}

/// the file name a connection starts with: its name, with what a file system refuses replaced
pub fn file_name_default(name: &str) -> String {
    let stem = crate::config::folder_name_safe(name);
    format!("{}{EXTENSION}", if stem.is_empty() { "connection" } else { &stem })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::driver::connection::{connection_file_open, secret_of_resource};

    #[test]
    fn what_a_person_types_is_the_data_of_a_connection_file() {
        let data = said_check(&json!({ "name": " 本番 移行元 ", "url": "http://crm.example/org/", "auth": { "kind": "ntlm", "domain": "CORP", "user": "migrator", "tenant": "not of ntlm" } })).unwrap();
        assert_eq!(data, json!({ "name": "本番 移行元", "method": "webapi", "url": "http://crm.example/org", "auth": { "kind": "ntlm", "user": "migrator", "domain": "CORP" } }));
        let data = said_check(&json!({ "name": "Cloud", "url": "https://org.crm7.dynamics.com", "apiVersion": "9.2", "auth": { "kind": "oauth-client-credentials", "tenant": "t", "clientId": "c" } })).unwrap();
        assert_eq!((text_at(&data, "apiVersion"), text_at(&data["auth"], "clientId")), ("9.2", "c"));
        // what is missing is said
        for (said, word) in [
            (json!({ "url": "https://x" }), "has a name"),
            (json!({ "name": "x", "url": "ftp://x" }), "begins with https://"),
            (json!({ "name": "x", "url": "https://x", "auth": { "kind": "kerberos" } }), "signs in by"),
            (json!({ "name": "x", "url": "https://x", "auth": { "kind": "basic" } }), "says its user"),
            (json!({ "name": "x", "url": "https://x", "auth": { "kind": "oauth-client-credentials", "tenant": "t" } }), "says its clientId"),
            (json!({ "name": "x", "url": "https://x", "apiVersion": "v9" }), "is a number"),
        ] {
            assert!(said_check(&said).unwrap_err().message.contains(word), "{said}");
        }
        assert!(secret_check(&data, Some(&json!({ "password": "x" }))).unwrap_err().message.contains("takes no secret"));
        assert_eq!(secret_check(&data, Some(&json!({ "clientSecret": "s3" }))).unwrap().get("clientSecret").map(String::as_str), Some("s3"));
    }

    #[test]
    fn its_file_is_read_back_as_the_other_tools_files_are() {
        let data = said_check(&json!({ "name": "本番 移行先", "url": "https://org.crm7.dynamics.com", "auth": { "kind": "entra-user", "user": "me@example.com" } })).unwrap();
        let dir = std::env::temp_dir().join(format!("chkexec-test-connection-new-{}", crate::output::id_new()));
        // without its secret: nothing of one in the file
        let path = dir.join("a.yaml");
        crate::output::file_write(&path, file_text(&data, "k1", &SecretMap::new()).unwrap().as_bytes()).unwrap();
        let (config, secret) = connection_file_open(path.to_str().unwrap()).unwrap();
        assert_eq!((config.name.as_str(), config.key.as_str(), config.url.as_str(), config.auth_kind()), ("本番 移行先", "k1", "https://org.crm7.dynamics.com", "entra-user"));
        assert!(secret.is_empty());
        // with it: beside its items, in clear, said at the top; the copy a run keeps never holds it
        let kept = SecretMap::from([("password".to_string(), "p4ss: #1".to_string())]);
        let text = file_text(&data, "k1", &kept).unwrap();
        assert!(text.contains("IN CLEAR"));
        crate::output::file_write(&path, text.as_bytes()).unwrap();
        let (config, secret) = connection_file_open(path.to_str().unwrap()).unwrap();
        assert_eq!(secret, kept);
        assert!(!config.text.contains("p4ss"));
        assert_eq!(secret_of_resource(&dmt_base::yaml::yaml_read(&text).unwrap()), kept);
        // in memory, for a test: the same connection, asking for what it lacks
        assert_eq!(connection_of(&data, SecretMap::new()).unwrap().lack(), "it is not signed in: sign in, or give its password");
        assert_eq!(connection_of(&data, kept).unwrap().lack(), "");
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn a_file_name_is_a_persons_own() {
        assert_eq!(file_name_check(" コネクション-本番 ").unwrap(), "コネクション-本番.yaml");
        assert_eq!(file_name_check("a.b.yaml").unwrap(), "a.b.yaml");
        assert_eq!(file_name_check("x.yml").unwrap(), "x.yaml");
        for name in ["", ".yaml", "a/b", "a:b", "con", "LPT1.txt", "trailing."] {
            assert!(file_name_check(name).is_err(), "{name}");
        }
        assert_eq!(file_name_default("本番: 移行元/1"), "本番_ 移行元_1.yaml");
        assert_eq!(file_name_default(" "), "connection.yaml");
    }
}
