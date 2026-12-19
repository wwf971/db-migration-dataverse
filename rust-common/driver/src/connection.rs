//! A connection: how a database is reached and as whom (doc/dmt_impl_connection.md#connections), as
//! the other tools of db-migration-tool write it into a resource file (`dmt.resource/1`, kind
//! `connection`: doc/dmt_impl_file.md). **The items of a connection file never hold a secret**: what this
//! tool needs of one (a password, a client secret, a token) is typed where the connection is chosen and
//! kept in memory until the window closes. A file exported with its secrets carries them beside its items
//! (`secret`, doc/dmt_impl_pack.md#the-secrets-of-a-connection): `connection_file_open` hands them over apart
//! from the connection, for whoever may use them (a config folder), and `text` never holds them, so what a
//! run copies of the file never does.
//!
//! ```text
//! connection   { name, key, method: webapi, url, apiVersion, auth: { kind, ... }, option }
//! auth.kind    none · bearer · basic · ntlm · oauth-client-credentials · entra-user
//! option       timeoutSec 60 · retryMax 4 · pageSize (what a batch reads at once is the plan's)
//! ```

use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::Path;

use dmt_base::error::{Result, external, invalid, not_found};
use dmt_base::yaml::{format_number_of, yaml_read};
use dmt_base::value::{text_at, text_of, truthy};

const RESOURCE_FORMAT_PREFIX: &str = "dmt.resource/";
const RESOURCE_FORMAT_NUMBER: i64 = 1;
pub const METHOD_WEBAPI: &str = "webapi";
pub const AUTH_KIND_LIST: [&str; 6] = ["none", "bearer", "basic", "ntlm", "oauth-client-credentials", "entra-user"];
/// what a connection may keep secret
pub const SECRET_KEY_LIST: [&str; 4] = ["password", "clientSecret", "token", "refreshToken"];
const CONNECTION_FILE_SIZE_MAX: u64 = 4 * 1024 * 1024;

/// a connection as its file says it
#[derive(Debug, Clone)]
pub struct ConnectionConfig {
    pub name: String,
    /// its id where it was written
    pub key: String,
    pub method: String,
    pub url: String,
    pub api_version: String,
    pub auth: Value,
    pub option: Value,
    /// the file it was read from ("" when a plan file carried it), and the text of that file, without its secrets
    pub path: String,
    pub text: String,
}

/// what a kind of authentication asks beside the file: the secrets a person types, and whether a
/// person signs in on Microsoft's page instead
pub fn secret_list_of(kind: &str) -> &'static [&'static str] {
    match kind {
        "bearer" => &["token"],
        "basic" | "ntlm" => &["password"],
        "oauth-client-credentials" => &["clientSecret"],
        // a person's Microsoft account: its password, or a sign-in on Microsoft's page
        "entra-user" => &["password"],
        _ => &[],
    }
}

impl ConnectionConfig {
    pub fn auth_kind(&self) -> &str {
        Some(text_at(&self.auth, "kind")).filter(|kind| !kind.is_empty()).unwrap_or("none")
    }

    /// who it reaches the database as, in a few words
    pub fn user_text(&self) -> String {
        let user = text_at(&self.auth, "user");
        match self.auth_kind() {
            "ntlm" => {
                let domain = text_at(&self.auth, "domain");
                if !domain.is_empty() && !user.contains('\\') { format!("{domain}\\{user}") } else { user.to_string() }
            }
            "oauth-client-credentials" => format!("app {}", text_at(&self.auth, "clientId")),
            _ => user.to_string(),
        }
    }

    /// the connection as a person reads it: nothing of a secret
    pub fn describe(&self) -> Value {
        json!({
            "name": self.name, "key": self.key, "method": self.method, "url": self.url, "apiVersion": self.api_version,
            "authKind": self.auth_kind(), "user": self.user_text(), "path": self.path,
            "secretList": secret_list_of(self.auth_kind()),
            "isSignIn": self.auth_kind() == "entra-user",
        })
    }

    pub fn option_f64(&self, key: &str, default: f64) -> f64 {
        self.option.get(key).and_then(Value::as_f64).unwrap_or(default)
    }
}

/// a connection read from its resource file; the secrets the file carries are left where they are
pub fn connection_file_read(path: &str) -> Result<ConnectionConfig> {
    connection_file_open(path).map(|(config, _)| config)
}

/// the secrets a resource file carries beside its items: those a connection has, as texts
pub fn secret_of_resource(raw: &Value) -> SecretMap {
    let said = raw.get("secret").and_then(Value::as_object);
    SECRET_KEY_LIST.iter().filter_map(|key| said?.get(*key).filter(|one| truthy(Some(one))).map(|one| (key.to_string(), text_of(one)))).collect()
}

/// the text of a resource file as it may be copied elsewhere: without the secrets it carries
pub fn text_without_secret(raw: &Value) -> String {
    let mut out = raw.clone();
    if let Some(map) = out.as_object_mut() {
        map.remove("secret");
    }
    serde_yaml::to_string(&out).unwrap_or_default()
}

/// a connection read from its resource file, and the secrets the file carries
pub fn connection_file_open(path: &str) -> Result<(ConnectionConfig, SecretMap)> {
    let file_path = Path::new(path);
    let meta = std::fs::metadata(file_path).map_err(|error| not_found(format!("the connection file {path} cannot be read: {error}")))?;
    if !meta.is_file() {
        return Err(invalid(format!("{path} is no file")));
    }
    if meta.len() > CONNECTION_FILE_SIZE_MAX {
        return Err(invalid(format!("{path} is no connection file: it is larger than a connection is")));
    }
    let bytes = std::fs::read(file_path).map_err(|error| external(format!("the connection file {path} cannot be read: {error}")))?;
    let text = String::from_utf8(bytes).map_err(|_| invalid(format!("{path} is no connection file: it is not a text in UTF-8")))?;
    let name = file_path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default();
    let raw = yaml_read(&text).map_err(|error| invalid(format!("{name} is no connection file: {}", error.message)))?;
    let mut config = connection_of_resource(&raw, &name)?;
    config.path = path.to_string();
    config.text = if raw.get("secret").is_some() { text_without_secret(&raw) } else { text };
    Ok((config, secret_of_resource(&raw)))
}

/// a connection of a resource file as it was parsed (`dmt.resource/1`, kind connection)
pub fn connection_of_resource(raw: &Value, file_name: &str) -> Result<ConnectionConfig> {
    if !raw.is_object() {
        return Err(invalid(format!("{file_name} is no connection file: a resource file is a mapping ({{ format, kind, itemList, … }})")));
    }
    let said_format = raw.get("format").map(text_of).unwrap_or_default();
    match format_number_of(raw.get("format"), RESOURCE_FORMAT_PREFIX) {
        None => return Err(invalid(format!("{file_name} is no connection file: it says the format {}, not {RESOURCE_FORMAT_PREFIX}{RESOURCE_FORMAT_NUMBER} (a connection is written by Export of its page)", if said_format.is_empty() { "(none)" } else { &said_format }))),
        Some(number) if number > RESOURCE_FORMAT_NUMBER => {
            return Err(invalid(format!("{file_name} is written in the format {said_format}, which this version of the tool does not read yet: update the tool")));
        }
        Some(_) => {}
    }
    let kind = text_at(raw, "kind");
    if kind != "connection" {
        return Err(invalid(format!("{file_name} holds a {}, not a connection", if kind.is_empty() { "resource of no kind" } else { kind })));
    }
    let item_list = raw.get("itemList").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]);
    let main = item_list.iter().find(|item| text_at(item, "part").is_empty() && text_at(item, "kind") == "connection");
    let Some(data) = main.and_then(|item| item.get("data")).filter(|data| data.is_object()) else {
        return Err(invalid(format!("{file_name} holds no connection (no item of the kind connection with its data)")));
    };
    let auth = data.get("auth").filter(|auth| auth.is_object()).cloned().unwrap_or_else(|| json!({ "kind": "none" }));
    let config = ConnectionConfig {
        name: Some(text_at(data, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(raw, "name")).to_string(),
        key: text_at(raw, "key").to_string(),
        method: Some(text_at(data, "method")).filter(|method| !method.is_empty()).unwrap_or(METHOD_WEBAPI).to_string(),
        url: text_at(data, "url").trim().trim_end_matches('/').to_string(),
        api_version: data.get("apiVersion").filter(|said| truthy(Some(said))).map(text_of).unwrap_or_else(|| "9.2".into()),
        auth,
        option: data.get("option").filter(|option| option.is_object()).cloned().unwrap_or_else(|| json!({})),
        path: String::new(),
        text: String::new(),
    };
    connection_check(&config)?;
    Ok(config)
}

/// what this tool cannot reach a database through is said before anything is asked of it
fn connection_check(config: &ConnectionConfig) -> Result<()> {
    if config.method != METHOD_WEBAPI {
        return Err(invalid(format!(
            "the connection {} reaches its database through {}: this tool reaches a database through the Dataverse Web API alone (a connection of the method webapi)",
            config.name, config.method
        )));
    }
    if !AUTH_KIND_LIST.contains(&config.auth_kind()) {
        return Err(invalid(format!("the connection {} authenticates by {}, which this tool does not know (it knows {})", config.name, config.auth_kind(), AUTH_KIND_LIST.join(", "))));
    }
    if !(config.url.starts_with("https://") || config.url.starts_with("http://")) {
        return Err(invalid(format!(
            "the connection {} names no url of a database ({}): its file must say the url, https://<org>.crm7.dynamics.com or http://<server>/<org>",
            config.name,
            if config.url.is_empty() { "none" } else { &config.url }
        )));
    }
    // a secret never lies in a connection file: one that holds one in clear is refused
    for key in SECRET_KEY_LIST {
        if let Some(said) = config.auth.get(key).filter(|said| truthy(Some(said))) {
            let text = text_of(said);
            if !text.starts_with("env:") && !text.starts_with("file:") {
                return Err(invalid(format!("the connection file of {} holds a secret in clear ({key}): it is not read. A secret is typed here, never written into the file", config.name)));
            }
        }
    }
    Ok(())
}

/// the secrets a person typed for a connection, kept in memory alone
pub type SecretMap = HashMap<String, String>;

#[cfg(test)]
mod tests {
    use super::*;

    fn file(data: &str) -> Value {
        yaml_read(&format!(
            "format: dmt.resource/1\nkind: connection\nname: Legacy\nkey: c1\nitemList:\n- part: ''\n  kind: connection\n  data:\n{data}"
        ))
        .unwrap()
    }

    #[test]
    fn a_connection_is_read_from_its_resource_file() {
        let config = connection_of_resource(&file("    name: Legacy prod\n    method: webapi\n    url: http://crm.example/org/\n    auth: { kind: ntlm, domain: CORP, user: migrator }\n    option: { timeoutSec: 30 }\n"), "c.yaml").unwrap();
        assert_eq!(config.name, "Legacy prod");
        assert_eq!(config.url, "http://crm.example/org");
        assert_eq!(config.api_version, "9.2");
        assert_eq!(config.user_text(), "CORP\\migrator");
        assert_eq!(config.option_f64("timeoutSec", 60.0), 30.0);
        assert_eq!(config.describe()["secretList"], json!(["password"]));
    }

    #[test]
    fn the_secrets_of_a_file_are_handed_over_apart_and_never_in_its_text() {
        let path = std::env::temp_dir().join(format!("dmt-driver-secret-{}.yaml", std::process::id()));
        let item = "format: dmt.resource/1\nkind: connection\nname: Legacy\nkey: c1\nitemList:\n- part: ''\n  kind: connection\n  data:\n    name: Legacy\n    method: webapi\n    url: http://crm.example/org\n    auth: { kind: ntlm, user: migrator }\n";
        std::fs::write(&path, format!("{item}secret:\n  password: 'p4ss #word'\n  other: x\n")).unwrap();
        let (config, secret) = connection_file_open(path.to_str().unwrap()).unwrap();
        assert_eq!(secret, SecretMap::from([("password".to_string(), "p4ss #word".to_string())]));
        assert!(!config.text.contains("p4ss") && !config.text.contains("secret"), "{}", config.text);
        assert_eq!(connection_of_resource(&yaml_read(&config.text).unwrap(), "copy").unwrap().url, "http://crm.example/org");
        // a file carrying none keeps its text as it is written
        std::fs::write(&path, item).unwrap();
        let (config, secret) = connection_file_open(path.to_str().unwrap()).unwrap();
        assert!(secret.is_empty() && config.text == item);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn what_it_cannot_reach_through_is_said() {
        assert!(connection_of_resource(&file("    method: local\n    url: ./db\n"), "c.yaml").unwrap_err().message.contains("Web API alone"));
        assert!(connection_of_resource(&file("    method: webapi\n    url: ''\n"), "c.yaml").is_err());
        assert!(connection_of_resource(&file("    method: webapi\n    url: https://x\n    auth: { kind: basic, user: a, password: secret }\n"), "c.yaml").unwrap_err().message.contains("in clear"));
        assert!(connection_of_resource(&yaml_read("format: dmt.resource/1\nkind: database\nitemList: []\n").unwrap(), "c.yaml").is_err());
        assert!(connection_of_resource(&yaml_read("kind: connection\n").unwrap(), "c.yaml").is_err());
    }
}
