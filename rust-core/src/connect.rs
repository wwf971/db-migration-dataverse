//! A database of the workspace reached (`dmt/driver/registry.py`): a connection as rust-common/driver reaches
//! it (a local database named relative to the workspace found in it, the secrets of a sign-in read from where
//! the workspace keeps them, the newest refresh token of a sign-in written back there), and a driver opened
//! through it. A method Rust does not reach is python's: the call is passed on whole.

use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use dmt_base::error::{Result, external, invalid};
use dmt_base::value::{text_at, text_of, truthy};
use dmt_driver::Stop;
use dmt_driver::auth::{Connection, environment_hint_of};
use dmt_driver::connection::{ConnectionConfig, SecretMap};
use dmt_driver::webapi::Driver;

use crate::api::pass_on;
use crate::resource::Store;

/// a connection of the workspace as rust-common/driver reaches it
pub fn connection_of(store: &Store, connection_id: &str) -> Result<Connection> {
    let raw = Value::Object(store.connection_raw(connection_id)?);
    let method = Some(text_at(&raw, "method")).filter(|one| !one.is_empty()).unwrap_or("webapi").to_string();
    let mut url = text_at(&raw, "url").to_string();
    // a local database named relative to the workspace travels with it
    if method == "local" && !url.is_empty() && !url.starts_with("file://") {
        let expanded = if url.starts_with('~') { crate::fileio::path_absolute(&url) } else { PathBuf::from(&url) };
        url = if expanded.is_absolute() { expanded } else { normalize(&store.project.root.join(&url)) }.to_string_lossy().into_owned();
    }
    let mut secret = SecretMap::new();
    if method == "webapi" {
        for key in ["password", "clientSecret", "token", "refreshToken"] {
            if let Some(value) = store.connection_secret_get(connection_id, key)? {
                secret.insert(key.to_string(), value);
            }
        }
    }
    let config = ConnectionConfig {
        name: Some(text_at(&raw, "name")).filter(|one| !one.is_empty()).unwrap_or(connection_id).to_string(),
        key: connection_id.to_string(),
        method,
        url: url.trim().trim_end_matches('/').to_string(),
        api_version: raw.get("apiVersion").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "9.2".into()),
        auth: raw.get("auth").cloned().unwrap_or_else(|| json!({ "kind": "none" })),
        option: raw.get("option").cloned().unwrap_or_else(|| json!({})),
        path: String::new(),
        text: String::new(),
    };
    // the newest refresh token Entra gives is kept where the workspace keeps the secrets of the connection
    let (root, id) = (store.project.root.clone(), connection_id.to_string());
    let keep = Box::new(move |key: &str, value: &str| {
        if let Ok(mut store) = crate::project::Project::open(&root).and_then(Store::open) {
            let _ = store.connection_secret_set(&id, &json!({ key: value }));
        }
    });
    Ok(Connection::new(config, secret).keep_set(keep, " (connection/signin)"))
}

/// a path with its `.` and `..` taken away (python's normpath)
fn normalize(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for part in path.components() {
        match part {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// whether Rust reaches a connection as it is said (raw: its resource): the Web API or a local database
pub fn reached_here(raw: &Value) -> Result<()> {
    let method = Some(text_at(raw, "method")).filter(|one| !one.is_empty()).unwrap_or("webapi").to_string();
    if method != "local" && method != "webapi" {
        return Err(pass_on(format!("a connection of the method {method}")));
    }
    Ok(())
}

/// what keeps a connection of the Web API from being opened, as python's driver says it: no url, or the
/// environment of a Microsoft account not chosen yet
fn web_url_lack(connection: &Connection) -> Option<&'static str> {
    let config = &connection.config;
    if config.method != "webapi" || !(config.url.is_empty() || !environment_hint_of(&config.url).is_empty()) {
        return None;
    }
    Some(if config.auth_kind() == "entra-user" {
        "the environment of the connection is not chosen yet: sign in (or give user and password), then choose it (connection/environment/list, /set)"
    } else {
        "the connection names no url: the url of the database, https://<org>.crm5.dynamics.com or http://<server>/<org>"
    })
}

/// a driver through a connection of the workspace
pub fn driver_of_connection(store: &Store, connection_id: &str, stop: &Stop) -> Result<Driver> {
    reached_here(&Value::Object(store.connection_raw(connection_id)?))?;
    let connection = Arc::new(connection_of(store, connection_id)?);
    if let Some(lack) = web_url_lack(&connection) {
        return Err(external(format!("the connection {connection_id} cannot be opened: {lack}")));
    }
    Driver::new(connection, stop.clone()).map_err(|error| external(format!("the connection {connection_id} cannot be opened: {}", error.message)))
}

/// a driver to a database of the workspace, through its connection
pub fn driver_of_database(store: &Store, database_id: &str, stop: &Stop) -> Result<Driver> {
    let database = store.database_get(database_id)?;
    let Some(connection_id) = database.get("connection").filter(|one| truthy(Some(one))).map(text_of) else {
        let name = [database.get("name"), Some(&json!(database_id))].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        return Err(invalid(format!("the database {name} is reached by no connection yet")));
    };
    driver_of_connection(store, &connection_id, stop)
}
