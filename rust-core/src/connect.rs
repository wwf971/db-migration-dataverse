//! A database of the workspace reached (`dmt/driver/registry.py`): a connection as rust-common/driver reaches
//! it (a local database named relative to the workspace found in it, the secrets of a sign-in read from where
//! the workspace keeps them), and a driver opened through it. A method Rust does not reach, or a sign-in of a
//! person (its tokens are python's), is python's: the call is passed on whole.

use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use dmt_base::error::{Result, external, invalid};
use dmt_base::value::{text_at, text_of, truthy};
use dmt_driver::Stop;
use dmt_driver::auth::Connection;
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
    Ok(Connection::new(config, secret))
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

/// whether Rust reaches a connection as it is said (raw: its resource): the Web API or a local database, not
/// signed in as a person
pub fn reached_here(raw: &Value) -> Result<()> {
    let method = Some(text_at(raw, "method")).filter(|one| !one.is_empty()).unwrap_or("webapi").to_string();
    let auth = raw.get("auth").map(|auth| text_at(auth, "kind").to_string()).unwrap_or_default();
    if method != "local" && method != "webapi" {
        return Err(pass_on(format!("a connection of the method {method}")));
    }
    if method == "webapi" && auth == "entra-user" {
        return Err(pass_on("a connection signed in as a person (entra-user): its tokens are python's"));
    }
    Ok(())
}

/// a driver through a connection of the workspace
pub fn driver_of_connection(store: &Store, connection_id: &str, stop: &Stop) -> Result<Driver> {
    reached_here(&Value::Object(store.connection_raw(connection_id)?))?;
    let connection = Arc::new(connection_of(store, connection_id)?);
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
