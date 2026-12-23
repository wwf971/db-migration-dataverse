//! The apis of the connection files (doc/chk_impl_exec_tool.md#the-connection-files): what a person does
//! to a connection of the list on the first page, beside putting it under a side. A part of api.rs (its
//! child module: it reads what the tool holds), kept apart as it is about the files alone.
//!
//! ```text
//! connection/list/add    { path }                          a connection file from elsewhere listed with the others
//! connection/file/get    { path }                          the connection as its file says it, to be changed:
//!                                                          { path, file, connection, secretKept: [names] } (never a secret)
//! connection/file/update { path, connection?, fileName?, secret?, isSecretKept? }
//!                                                          its file written again: what is said of it changed (its
//!                                                          name, its url, the version of the Web API, how it signs
//!                                                          in), the rest kept; fileName: its file under another name
//! connection/file/copy   { path, name?, fileName? }        a second file of the same connection, under another name
//! connection/file/delete { path, isForgotten? }            its file removed (isForgotten: a file from elsewhere only
//!                                                          taken off the list); taken out of the side it is under
//! connection/draft/environment/list { connection, secret? } the environments the Microsoft account of a connection
//!                                                          being made sees: [{ id, name, uniqueName, url, region, version }]
//! connection/draft/signin/start { connection }             that account signed in on Microsoft's page: a code
//! connection/draft/signin/poll  { deviceCode }             { status: pending | done }
//! ```
//!
//! **A file is written whole, by the tool's own writer** (connection_new.rs `file_text`): what a person wrote
//! around its values by hand is not kept, its key and the secrets it holds are. **No secret is answered**: only
//! which a file holds. A connection under a side follows its file: read again when the file is changed (what
//! was typed for it kept), taken out when the file is removed.

use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use super::{Api, Slot, is_inside, param_need, param_text};
use crate::connection_new::{file_name_check, file_name_default, file_read, file_text, said_check, said_check_with, secret_check};
use crate::driver::auth::Connection;
use crate::driver::connection::{ConnectionConfig, METHOD_WEBAPI, SECRET_KEY_LIST, SecretMap, connection_file_open, secret_list_of};
pub use crate::driver::webapi::api_version_probe;
use crate::error::{Result, conflict, external, invalid, not_found};
use crate::output::{self, id_new};
use crate::value::{list_at, text_at};

/// what a connection holds in memory to sign in with, to hand to another made of the same file
fn secret_of(connection: &Connection) -> SecretMap {
    SECRET_KEY_LIST.iter().filter_map(|key| connection.secret_get(key).map(|value| (key.to_string(), value))).collect()
}

/// a connection being made, in memory, though it names no url yet (its environment is asked for with it)
fn draft_of(data: &Value, secret: SecretMap) -> Connection {
    let config = ConnectionConfig {
        name: text_at(data, "name").to_string(),
        key: "new".into(),
        method: METHOD_WEBAPI.into(),
        url: text_at(data, "url").to_string(),
        api_version: Some(text_at(data, "apiVersion")).filter(|said| !said.is_empty()).unwrap_or("9.2").to_string(),
        auth: data.get("auth").cloned().unwrap_or_else(|| json!({ "kind": "none" })),
        option: json!({}),
        path: String::new(),
        text: String::new(),
    };
    Connection::new(config, secret)
}

impl Api {
    /// the folder of the connection files, when a config file names one
    fn connection_folder(&self) -> Option<PathBuf> {
        let inner = self.lock();
        inner.config.as_ref().filter(|found| found.is_sound()).and_then(|found| found.config.as_ref()).map(|config| config.connection.path.clone())
    }

    /// the file of a connection of the list (of the folder, or chosen from elsewhere): no other file is touched
    fn connection_file_listed(&self, param: &Value) -> Result<PathBuf> {
        let said = param_need(param, "path")?;
        let inner = self.lock();
        let found = list_at(&inner.library, "connectionList").iter().chain(inner.extra_connection.iter()).any(|one| text_at(one, "path") == said);
        if !found {
            return Err(not_found(format!("{said} is no connection file of the list")));
        }
        Ok(PathBuf::from(said))
    }

    /// A connection file from elsewhere listed with those of the folder, for as long as the window is open: put
    /// under a side like any of them. Refused when it is no connection file
    pub(super) fn connection_list_add(&self, param: &Value) -> Result<Value> {
        let path = {
            let inner = self.lock();
            crate::config::path_of(&Self::base_of(&inner), param_need(param, "path")?)
        };
        let whole = path.to_string_lossy().to_string();
        connection_file_open(&whole)?;
        {
            let mut inner = self.lock();
            let is_listed = list_at(&inner.library, "connectionList").iter().chain(inner.extra_connection.iter()).any(|one| text_at(one, "path") == whole);
            if !is_listed {
                inner.extra_connection.push(super::extra_view(&path));
            }
        }
        Ok(self.setup_view())
    }

    /// what a file of the list keeps to sign in with, when it lies in the connection folder (a file from
    /// elsewhere gives none, as when it is put under a side)
    pub(super) fn connection_file_secret(&self, param: &Value) -> Result<SecretMap> {
        let path = self.connection_file_listed(param)?;
        if !self.connection_folder().is_some_and(|folder| is_inside(&path, &folder)) {
            return Ok(SecretMap::new());
        }
        Ok(file_read(&path)?.secret)
    }

    pub(super) fn connection_file_get(&self, param: &Value) -> Result<Value> {
        let path = self.connection_file_listed(param)?;
        let read = file_read(&path)?;
        let mut kept: Vec<&String> = read.secret.keys().collect();
        kept.sort();
        Ok(json!({
            "path": path.to_string_lossy(), "file": path.file_name().map(|name| name.to_string_lossy().to_string()),
            "connection": read.data, "secretKept": kept,
        }))
    }

    /// the connections under a side that came from a file follow it: read again from where it is now (what was
    /// typed for them kept, unless the file holds it now), or taken out when it is gone (to: None)
    fn slot_follow(&self, from: &str, to: Option<&Path>) {
        let folder = self.connection_folder();
        let mut inner = self.lock();
        let mut kept: Vec<Slot> = Vec::new();
        for slot in std::mem::take(&mut inner.slot_list) {
            if slot.path != from {
                kept.push(slot);
                continue;
            }
            let Some(to) = to else { continue };
            let Ok((config, of_file)) = connection_file_open(&to.to_string_lossy()) else { continue };
            let mut secret = secret_of(&slot.connection);
            if folder.as_ref().is_some_and(|folder| is_inside(to, folder)) {
                secret.extend(of_file);
            }
            kept.push(Slot { id: slot.id, side: slot.side, path: to.to_string_lossy().to_string(), connection: Arc::new(Connection::new(config, secret)), who: None, error: String::new(), api_version_found: String::new() });
        }
        inner.slot_list = kept;
        for one in inner.extra_connection.iter_mut().filter(|one| text_at(one, "path") == from) {
            *one = match to {
                Some(to) => super::extra_view(to),
                None => Value::Null,
            };
        }
        inner.extra_connection.retain(|one| !one.is_null() && text_at(one, "kind") == "connection");
    }

    pub(super) fn connection_file_update(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let path = self.connection_file_listed(param)?;
        let read = file_read(&path)?;
        // what is said of it laid over what its file says: a key not said stays as it is
        let mut said = read.data.as_object().cloned().unwrap_or_default();
        for (key, value) in param.get("connection").and_then(Value::as_object).into_iter().flatten() {
            said.insert(key.clone(), value.clone());
        }
        let mut data = said_check(&Value::Object(said))?;
        if data.get("option").is_none() {
            if let Some(option) = read.data.get("option").filter(|option| option.as_object().is_some_and(|map| !map.is_empty())) {
                data["option"] = option.clone();
            }
        }
        // what it signs in with: what its file kept stays, unless it is said not to be kept; what is typed
        // now goes into the file only when it is said so; a secret of another way of signing in goes
        let kind = text_at(&data["auth"], "kind").to_string();
        let typed = secret_check(&data, param.get("secret"))?;
        let is_kept = param.get("isSecretKept").and_then(Value::as_bool);
        let mut kept: SecretMap = if is_kept == Some(false) { SecretMap::new() } else { read.secret.clone() };
        kept.retain(|key, _| secret_list_of(&kind).contains(&key.as_str()) || (kind == "entra-user" && key == "refreshToken"));
        if is_kept == Some(true) {
            kept.extend(typed.clone());
        }
        let to = match Some(param_text(param, "fileName")).filter(|said| !said.is_empty()) {
            Some(said) => path.with_file_name(file_name_check(said)?),
            None => path.clone(),
        };
        if to != path && to.exists() {
            return Err(conflict(format!("{} is there already: give the file another name", to.display())));
        }
        let text = file_text(&data, &read.key, &kept)?;
        output::file_write(&to, text.as_bytes())?;
        if to != path {
            std::fs::remove_file(&path).map_err(|error| external(format!("{} was written, and {} could not be removed: {error}", to.display(), path.display())))?;
        }
        self.slot_follow(&path.to_string_lossy(), Some(&to));
        // what was typed and is not kept in the file is still given to the connection under a side
        {
            let inner = self.lock();
            for slot in inner.slot_list.iter().filter(|slot| slot.path == to.to_string_lossy()) {
                for (key, value) in &typed {
                    slot.connection.secret_set(key, value);
                }
            }
        }
        self.library_read();
        Ok(json!({ "path": to.to_string_lossy(), "file": to.file_name().map(|name| name.to_string_lossy().to_string()), "setup": self.setup_view() }))
    }

    pub(super) fn connection_file_copy(&self, param: &Value) -> Result<Value> {
        let path = self.connection_file_listed(param)?;
        let read = file_read(&path)?;
        let mut data = read.data.clone();
        let name = Some(param_text(param, "name")).filter(|said| !said.is_empty()).map(str::to_string).unwrap_or_else(|| format!("{} (2)", text_at(&read.data, "name")));
        data["name"] = json!(name);
        let dir = path.parent().map(Path::to_path_buf).unwrap_or_default();
        let to = match Some(param_text(param, "fileName")).filter(|said| !said.is_empty()) {
            Some(said) => dir.join(file_name_check(said)?),
            None => dir.join(file_name_default(&name)),
        };
        if to.exists() {
            return Err(conflict(format!("{} is there already: give the file another name", to.display())));
        }
        // a connection of its own: another key; what the file signs in with goes with it, as it is a copy of the file
        output::file_write(&to, file_text(&data, &id_new(), &read.secret)?.as_bytes())?;
        if !self.connection_folder().is_some_and(|folder| is_inside(&to, &folder)) {
            self.lock().extra_connection.push(super::extra_view(&to));
        }
        self.library_read();
        Ok(json!({ "path": to.to_string_lossy(), "file": to.file_name().map(|name| name.to_string_lossy().to_string()), "setup": self.setup_view() }))
    }

    pub(super) fn connection_file_delete(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let path = self.connection_file_listed(param)?;
        let is_forgotten = param.get("isForgotten").and_then(Value::as_bool).unwrap_or(false);
        if !is_forgotten {
            std::fs::remove_file(&path).map_err(|error| external(format!("{} could not be removed: {error}", path.display())))?;
        }
        self.slot_follow(&path.to_string_lossy(), None);
        self.library_read();
        Ok(self.setup_view())
    }

    // ---------- a connection being made: the environments its account sees

    /// The connection being made, in memory, to ask Microsoft with: the one a sign-in was started for when
    /// it is still of the same account (it holds what the sign-in left), else one of what is typed now
    fn draft_connection(&self, param: &Value) -> Result<Arc<Connection>> {
        let data = said_check_with(param.get("connection").unwrap_or(&Value::Null), false)?;
        if text_at(&data["auth"], "kind") != "entra-user" {
            return Err(invalid("the environments are listed for a Microsoft account: for the other ways of signing in, the url names the database"));
        }
        let secret = secret_check(&data, param.get("secret"))?;
        let same = |one: &Arc<Connection>| ["user", "tenant", "clientId", "authority"].iter().all(|key| text_at(&one.config.auth, key) == text_at(&data["auth"], key));
        let mut inner = self.lock();
        if let Some(kept) = inner.draft.as_ref().filter(|one| same(one)) {
            for (key, value) in &secret {
                kept.secret_set(key, value);
            }
            return Ok(Arc::clone(kept));
        }
        let made = Arc::new(draft_of(&data, secret));
        inner.draft = Some(Arc::clone(&made));
        Ok(made)
    }

    pub(super) fn connection_draft_environment_list(&self, param: &Value) -> Result<Value> {
        let connection = self.draft_connection(param)?;
        if connection.secret_get("refreshToken").is_none() && (connection.secret_get("password").is_none() || text_at(&connection.config.auth, "user").is_empty()) {
            return Err(invalid("the environments of an account are asked as that account: sign in, or type its user and its password"));
        }
        let environment_list = connection.environment_list().map_err(|error| external(error.message))?;
        Ok(json!({ "environmentList": environment_list }))
    }

    pub(super) fn connection_draft_signin_start(&self, param: &Value) -> Result<Value> {
        let connection = self.draft_connection(param)?;
        // signed in for the discovery service when no environment is named yet: what it leaves lists them
        let resource = Some(connection.config.url.as_str()).filter(|url| !url.is_empty()).unwrap_or(crate::driver::auth::DISCOVERY_DEFAULT).to_string();
        connection.signin_start_for(&resource).map_err(|error| external(error.message))
    }

    pub(super) fn connection_draft_signin_poll(&self, param: &Value) -> Result<Value> {
        let connection = self.lock().draft.clone().ok_or_else(|| conflict("no sign-in of a connection being made was started"))?;
        let is_done = connection.signin_poll(param_need(param, "deviceCode")?).map_err(|error| external(error.message))?;
        Ok(json!({ "status": if is_done { "done" } else { "pending" } }))
    }

    /// what the sign-in of a connection being made left (its refresh token), for the same account: kept in
    /// its file when a person says its secrets are, and given to it when it is put under a side
    pub(super) fn draft_secret_for(&self, config_auth: &Value) -> Map<String, Value> {
        let inner = self.lock();
        let mut out = Map::new();
        if let Some(draft) = inner.draft.as_ref().filter(|one| text_at(config_auth, "kind") == "entra-user" && ["user", "tenant", "clientId"].iter().all(|key| text_at(&one.config.auth, key) == text_at(config_auth, key))) {
            if let Some(token) = draft.secret_get("refreshToken") {
                out.insert("refreshToken".into(), json!(token));
            }
        }
        out
    }
}
