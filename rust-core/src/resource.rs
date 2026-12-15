//! Connections, pools and databases: the resources every tool reaches a database with
//! (`dmt/core/resource.py`, doc/dmt_impl_connection.md). Each is an item of the workspace object keyed by
//! its id (workspace.rs); a resource is an example because it lies in the data folder of an example
//! instance. A secret never lies in the file of a connection: it lies in `secret/{id}.yaml` (out of git,
//! mode 600), or the connection names where to read it, `env:NAME` or `file:/path`.
//!
//! The answers are python's: the same keys, the same defaults, the same order of a list, the same
//! refusals. What reads a database (a scan, the readings a database answers with) stays python's.

use serde_json::{Map, Value, json};
use std::path::PathBuf;

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::truthy;

use crate::fileio::{yaml_read, yaml_write_atomic_mode};
use crate::ids::{id_new, slug_check, time_now};
use crate::isolation::{Ref, folder_for, references_of};
use crate::project::Project;
use crate::rank::{order_move, order_sorted, rank_between, rank_is, rank_list_fill};
use crate::workspace::{Put, PutMode, Workspace, folder_check, folder_describe};

pub const CONNECTION_METHOD_LIST: [&str; 2] = ["webapi", "local"];
pub const AUTH_KIND_LIST: [&str; 6] = ["none", "entra-user", "oauth-client-credentials", "ntlm", "basic", "bearer"];
/// the keys of auth that are secrets: never in the connection file, never in an answer
pub const SECRET_KEY_LIST: [&str; 4] = ["password", "clientSecret", "token", "refreshToken"];
/// what a resource says of where it lies, read from its record and never written into its data
const FOLDER_KEY_LIST: [&str; 6] = ["id", "partition", "isExample", "example", "isExternal", "external"];
const API_SYSTEM_DEFAULT: &str = "webapi";

pub fn connection_option_default() -> Value {
    json!({ "timeoutSec": 60, "maxConcurrency": 8, "pageSize": 500, "retryMax": 4, "useBatchRequest": true, "requestPerBatch": 50, "bypassPlugin": false })
}

/// the name of a resource made without one: its kind and a number no other has ("Connection 3")
pub fn name_default(word: &str, name_list: &[String]) -> String {
    let mut taken: Vec<&String> = name_list.iter().collect();
    taken.sort();
    taken.dedup();
    let mut count = taken.len() + 1;
    while taken.iter().any(|one| **one == format!("{word} {count}")) {
        count += 1;
    }
    format!("{word} {count}")
}

/// the keys of a mapping named in a list, those that are there and not null, in the order of the list
fn clean(data: &Map<String, Value>, key_list: &[&str]) -> Map<String, Value> {
    key_list.iter().filter_map(|key| data.get(*key).filter(|value| !value.is_null()).map(|value| (key.to_string(), value.clone()))).collect()
}

fn text(data: &Map<String, Value>, key: &str) -> String {
    match data.get(key) {
        Some(value) if truthy(Some(value)) => dmt_base::value::text_of(value),
        _ => String::new(),
    }
}

// ---------- the resources of one kind

/// the workspace of a project and the project, read for one call
pub struct Store {
    pub project: Project,
    pub workspace: Workspace,
}

impl Store {
    pub fn open(project: Project) -> Result<Store> {
        let workspace = Workspace::open(&project)?;
        Ok(Store { project, workspace })
    }

    pub fn id_list(&self, kind: &str) -> Vec<String> {
        self.workspace.records(Some(kind)).into_iter().map(|one| one.key.clone()).collect()
    }

    /// a resource as it is kept, with its id and where it lies
    pub fn read(&self, kind: &str, id: &str) -> Result<Map<String, Value>> {
        let record = self.workspace.record(id).filter(|one| one.kind == kind).ok_or_else(|| not_found(format!("no {kind} {id}")))?;
        let folder = record.folder.clone();
        let mut data = self.workspace.data(id)?.and_then(|data| data.as_object().cloned()).unwrap_or_default();
        data.insert("id".into(), json!(id));
        data.extend(folder_describe(&folder));
        Ok(data)
    }

    pub fn find(&self, kind: &str, id: &str) -> Option<Map<String, Value>> {
        self.read(kind, id).ok()
    }

    /// written; a new one into the data folder given, else the one of what it names (real when it names
    /// nothing). mode in-place: its head rewritten where it is (its place in a list, no version of it)
    pub fn write(&mut self, kind: &str, data: &Map<String, Value>, partition: Option<&str>, note: &str, mode: PutMode) -> Result<()> {
        let id = slug_check(&text(data, "id"), &format!("the id of a {kind}"))?;
        let body: Map<String, Value> = data.iter().filter(|(key, value)| !FOLDER_KEY_LIST.contains(&key.as_str()) && !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect();
        let said = partition.map(str::to_string).or_else(|| Some(text(data, "partition")).filter(|one| !one.is_empty()));
        let folder = if self.workspace.has(&id) {
            None
        } else {
            Some(match said {
                Some(folder) => folder_check(Some(&folder))?,
                None => {
                    let what = format!("the {kind} {}", if text(data, "name").is_empty() { id.clone() } else { text(data, "name") });
                    folder_for(&self.workspace, &references_of(kind, &Value::Object(body.clone()))?, &what)?
                }
            })
        };
        let name = if text(data, "name").is_empty() { id.clone() } else { text(data, "name") };
        let path_list = vec![format!("/{kind}/{id}")];
        let put = Put { folder: folder.as_deref(), name: Some(&name), path_list: Some(&path_list), note, mode, ..Default::default() };
        self.workspace.put(&mut self.project, kind, &id, &Value::Object(body), &put)?;
        Ok(())
    }

    pub fn remove(&mut self, kind: &str, id: &str) -> Result<()> {
        self.read(kind, id)?;
        self.workspace.remove(id)
    }

    // ---------- databases (what a connection and a pool need of them; their apis are python's still)

    /// the databases in the order a person gave them
    pub fn database_list(&self) -> Result<Vec<Value>> {
        let read: Vec<Value> = self.id_list("database").iter().map(|id| self.read("database", id).map(Value::Object)).collect::<Result<_>>()?;
        Ok(order_sorted(read).iter().map(|one| self.database_describe(one.as_object().cloned().unwrap_or_default())).collect())
    }

    pub fn database_describe(&self, data: Map<String, Value>) -> Value {
        let mut out = Map::new();
        out.insert("kind".into(), json!("dataverse"));
        out.insert("connection".into(), json!(""));
        out.insert("name".into(), data.get("id").cloned().unwrap_or(Value::Null));
        out.insert("description".into(), json!(""));
        for (key, value) in &data {
            if !["side", "schemaDb", "object"].contains(&key.as_str()) {
                out.insert(key.clone(), value.clone());
            }
        }
        let connection_list = connection_list_of(&data);
        out.insert("connectionList".into(), json!(connection_list));
        out.insert("connection".into(), json!(connection_list.first().cloned().unwrap_or_default()));
        out.insert("api".into(), json!(self.database_api_of(&data)));
        Value::Object(out)
    }

    /// the API system of a database: the one it names; one made before it named one speaks what its first connection does
    fn database_api_of(&self, data: &Map<String, Value>) -> String {
        let api = text(data, "api");
        if !api.is_empty() {
            return api;
        }
        for connection in connection_list_of(data) {
            if let Some(found) = self.find("connection", &connection) {
                let method = text(&found, "method");
                return if method.is_empty() { API_SYSTEM_DEFAULT.into() } else { method };
            }
        }
        API_SYSTEM_DEFAULT.into()
    }

    /// keys of a database changed (null removes one); its API system is not one of them
    pub fn database_update(&mut self, id: &str, patch: &Map<String, Value>) -> Result<Value> {
        let mut record = self.read("database", id)?;
        let before = connection_list_of(&record);
        for (key, value) in patch {
            // its place among the databases is changed by database/move alone
            if ["id", "timeCreated", "rank"].contains(&key.as_str()) || FOLDER_KEY_LIST.contains(&key.as_str()) {
                continue;
            }
            if let Some(why) = database_key_gone(key) {
                if truthy(Some(value)) {
                    return Err(invalid(format!("a database has no {key} any more: {why}")));
                }
                continue;
            }
            if key == "api" {
                if value.as_str() != Some(self.database_api_of(&record).as_str()) {
                    return Err(invalid("the API system of a database is chosen when it is made and cannot be changed: make another database"));
                }
                continue;
            }
            if !DATABASE_KEY_LIST.contains(&key.as_str()) {
                return Err(invalid(format!("a database has no key {key}")));
            }
            if value.is_null() {
                record.remove(key);
            } else {
                record.insert(key.clone(), value.clone());
            }
        }
        let after: Vec<String> = if let Some(list) = patch.get("connectionList") {
            let mut out: Vec<String> = Vec::new();
            for one in list.as_array().into_iter().flatten().filter(|one| truthy(Some(one))).map(dmt_base::value::text_of) {
                if !out.contains(&one) {
                    out.push(one);
                }
            }
            out
        } else if let Some(first) = patch.get("connection") {
            // connection alone names the first of them: the others stay
            let first = if truthy(Some(first)) { dmt_base::value::text_of(first) } else { String::new() };
            let mut out: Vec<String> = if first.is_empty() { Vec::new() } else { vec![first.clone()] };
            out.extend(before.iter().filter(|one| **one != first).cloned());
            out
        } else {
            before
        };
        record.insert("timeUpdated".into(), json!(time_now()));
        let mut record = connection_list_set(record, &after);
        if !text(&record, "api").is_empty() || !after.is_empty() {
            // a database made before it named one settles it with its first connection
            let api = self.database_api_of(&record);
            record.insert("api".into(), json!(api));
        }
        self.database_check(&record)?;
        self.write("database", &clean(&record, &DATABASE_KEY_LIST), None, "", PutMode::Version)?;
        self.database_get(id)
    }

    pub fn database_get(&self, id: &str) -> Result<Value> {
        Ok(self.database_describe(self.read("database", id)?))
    }

    /// a new database; without id it is given one, without name a name of its own (Database 2)
    pub fn database_create(&mut self, data: &Map<String, Value>) -> Result<Value> {
        let said_id = text(data, "id");
        let id = slug_check(&if said_id.is_empty() { id_new() } else { said_id.clone() }, "the id of a database")?;
        if self.find("database", &id).is_some() {
            return Err(conflict(format!("the database {id} exists already")));
        }
        for key in ["side", "schemaDb", "object"] {
            if truthy(data.get(key)) {
                return Err(invalid(format!("a database has no {key} any more: {}", database_key_gone(key).unwrap_or_default())));
            }
        }
        // a new one is the last of its data folder: it has no rank until it is moved
        let key_list: Vec<&str> = DATABASE_KEY_LIST.iter().copied().filter(|key| *key != "rank").collect();
        let mut record = clean(data, &key_list);
        record.insert("id".into(), json!(id));
        if text(&record, "name").is_empty() {
            let name = if !said_id.is_empty() {
                id.clone()
            } else {
                let name_list: Vec<String> = self.database_list()?.iter().map(|one| one["name"].as_str().unwrap_or("").to_string()).collect();
                name_default("Database", &name_list)
            };
            record.insert("name".into(), json!(name));
        }
        record.entry("kind").or_insert(json!("dataverse"));
        // the API system is settled now, and for good: the one named, else what its first connection speaks
        let api = self.database_api_of(&record);
        record.insert("api".into(), json!(api));
        record.insert("timeCreated".into(), json!(time_now()));
        self.database_check(&record)?;
        let connection_list = connection_list_of(&record);
        self.write("database", &connection_list_set(record, &connection_list), None, "", PutMode::Version)?;
        self.database_get(&id)
    }

    /// the connection the database is reached through first; none: the database reached by nothing
    pub fn database_bind(&mut self, id: &str, connection: &str) -> Result<Value> {
        let mut patch = Map::new();
        if connection.is_empty() {
            patch.insert("connectionList".into(), json!([]));
        } else {
            patch.insert("connection".into(), json!(connection));
        }
        self.database_update(id, &patch)
    }

    /// more connections reaching a database (other accounts, another method): the first stays first
    pub fn database_connection_add(&mut self, id: &str, connection_list: &[String]) -> Result<Value> {
        let mut current = connection_list_of(&self.read("database", id)?);
        for one in connection_list {
            if !current.contains(one) {
                current.push(one.clone());
            }
        }
        let mut patch = Map::new();
        patch.insert("connectionList".into(), json!(current));
        self.database_update(id, &patch)
    }

    /// a connection no longer reaching a database; refused while a pool of the database holds it
    pub fn database_connection_remove(&mut self, id: &str, connection: &str) -> Result<Value> {
        let used: Vec<String> = self
            .pool_list()?
            .iter()
            .filter(|pool| pool["database"].as_str() == Some(id) && pool["connectionList"].as_array().is_some_and(|list| list.iter().any(|one| one.as_str() == Some(connection))))
            .map(|pool| pool["name"].as_str().unwrap_or("").to_string())
            .collect();
        if !used.is_empty() {
            return Err(conflict(format!("the connection {connection} is in the pool {} of this database: take it out of the pool first", used.join(", "))));
        }
        let kept: Vec<String> = connection_list_of(&self.read("database", id)?).into_iter().filter(|one| one != connection).collect();
        let mut patch = Map::new();
        patch.insert("connectionList".into(), json!(kept));
        self.database_update(id, &patch)
    }

    /// a database put right before one, right after one, or last, among the databases of its data folder:
    /// its rank changes (and, the first time, those of the databases it passes), in place
    pub fn database_move(&mut self, id: &str, before: &str, after: &str) -> Result<Value> {
        let thing_list: Vec<Value> = self.id_list("database").iter().map(|one| self.read("database", one).map(Value::Object)).collect::<Result<_>>()?;
        let written = order_move(&thing_list, id, before, after, "database")?;
        for (one, rank) in &written {
            let mut record = self.read("database", one)?;
            record.insert("rank".into(), json!(rank));
            self.write("database", &record, None, "put in order", PutMode::InPlace)?;
        }
        let rank = text(&self.read("database", id)?, "rank");
        let rank_by_id: Map<String, Value> = written.into_iter().map(|(one, rank)| (one, json!(rank))).collect();
        Ok(json!({ "id": id, "rank": rank, "rankById": rank_by_id }))
    }

    /// a database removed with its readings (off the lists of the workspace object, their files kept,
    /// marked deleted)
    pub fn database_remove(&mut self, id: &str) -> Result<()> {
        self.read("database", id)?;
        self.workspace.remove_prefix(&format!("{id}."))?;
        let mut by_id = self.workspace.metadata()?.get("databaseById").and_then(Value::as_object).cloned().unwrap_or_default();
        if by_id.remove(id).is_some() {
            let mut patch = Map::new();
            patch.insert("databaseById".into(), Value::Object(by_id));
            self.workspace.metadata_set(&mut self.project, &patch)?;
        }
        self.remove("database", id)
    }

    // ---------- what was read from a database, in short (dmt/schema/database_object.py)

    /// what the entry of the workspace object keeps of a database: the summaries of its readings
    fn database_meta(&self, id: &str) -> Result<Map<String, Value>> {
        Ok(self.workspace.metadata()?.get("databaseById").and_then(|by_id| by_id.get(id)).and_then(Value::as_object).cloned().unwrap_or_default())
    }

    /// { time, count, versionCount } of a name list (table-list, choice-list); time null when never read
    fn name_list_summary(&self, id: &str, meta: &Map<String, Value>, kind: &str) -> Value {
        let summary = meta.get(kind).and_then(Value::as_object).cloned().unwrap_or_default();
        let version_count = if summary.is_empty() { 0 } else { self.workspace.version_count(&format!("{id}.{kind}")) };
        json!({ "time": summary.get("time").cloned().unwrap_or(Value::Null), "count": summary.get("count").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0)), "versionCount": version_count })
    }

    /// the canvases of a database as a list shows them, without reading what they hold
    fn canvas_summary_list(&self, database: &Map<String, Value>, meta: &Map<String, Value>) -> Vec<Value> {
        let id = text(database, "id");
        let is_example = truthy(database.get("isExample"));
        let mut out: Vec<Value> = meta
            .get("canvasById")
            .and_then(Value::as_object)
            .into_iter()
            .flatten()
            .map(|(canvas_id, summary)| {
                let mut one = Map::new();
                one.insert("id".into(), json!(canvas_id));
                one.insert("database".into(), json!(id));
                for (key, value) in summary.as_object().into_iter().flatten() {
                    one.insert(key.clone(), value.clone());
                }
                one.insert("isExample".into(), json!(is_example));
                Value::Object(one)
            })
            .collect();
        out.sort_by_key(|one| (one["origin"].as_str() != Some("action"), one["timeCreated"].as_str().unwrap_or("").to_string()));
        out
    }

    /// a database with what was read from it, in short
    pub fn database_view(&self, database: Value) -> Result<Value> {
        let map = database.as_object().cloned().unwrap_or_default();
        let id = text(&map, "id");
        let meta = self.database_meta(&id)?;
        let canvas_list = self.canvas_summary_list(&map, &meta);
        let time_read = canvas_list.iter().filter_map(|one| one["time"].as_str().filter(|time| !time.is_empty())).max().map(|time| json!(time)).unwrap_or(Value::Null);
        let mut out = map;
        out.insert("tableList".into(), self.name_list_summary(&id, &meta, "table-list"));
        out.insert("choiceList".into(), self.name_list_summary(&id, &meta, "choice-list"));
        out.insert("canvasList".into(), Value::Array(canvas_list));
        out.insert("timeRead".into(), time_read);
        Ok(Value::Object(out))
    }

    /// whether the canvas of the option sets is still to be made from the head of their list (a list
    /// scanned before a scan of option sets made a canvas): python makes it, at database/get
    pub fn choice_canvas_is_owed(&self, id: &str) -> Result<bool> {
        let meta = self.database_meta(id)?;
        let has_canvas = meta.get("canvasById").and_then(Value::as_object).is_some_and(|by_id| by_id.values().any(|one| one["action"].as_str() == Some("scan-choice-list")));
        if self.workspace.reference().is_empty() || has_canvas {
            return Ok(false);
        }
        let listed = self.workspace.data(&format!("{id}.choice-list"))?;
        Ok(listed.is_some_and(|listed| listed["itemList"].as_array().is_some_and(|list| !list.is_empty())))
    }

    fn database_check(&self, data: &Map<String, Value>) -> Result<()> {
        let kind = data.get("kind").and_then(Value::as_str).unwrap_or("dataverse");
        if kind != "dataverse" {
            return Err(invalid("a database kind is one of ['dataverse']"));
        }
        let api = self.database_api_of(data);
        if !API_SYSTEM_ID_LIST.contains(&api.as_str()) {
            return Err(invalid(format!("the API system of a database is one of {}", api_system_id_list_said())));
        }
        for connection in connection_list_of(data) {
            let found = self.find("connection", &connection).ok_or_else(|| not_found(format!("no connection {connection} to bind")))?;
            let method = if text(&found, "method").is_empty() { API_SYSTEM_DEFAULT.to_string() } else { text(&found, "method") };
            if method != api {
                let name = if text(&found, "name").is_empty() { connection.clone() } else { text(&found, "name") };
                return Err(invalid(format!("the database speaks {api} and the connection {name} is of the method {method}: a database is reached by connections of its own API system")));
            }
        }
        Ok(())
    }

    // ---------- connections

    /// the connections in the order a person gave them: by rank; those without one after them, in the order they were made
    fn connection_record_list(&self) -> Result<Vec<Map<String, Value>>> {
        let mut list: Vec<Map<String, Value>> = self.id_list("connection").iter().map(|id| self.read("connection", id)).collect::<Result<_>>()?;
        list.sort_by_key(|one| {
            let rank = text(one, "rank");
            if rank_is(&rank) { (0, rank, String::new()) } else { (1, text(one, "timeCreated"), text(one, "id")) }
        });
        Ok(list)
    }

    pub fn connection_list(&self) -> Result<Vec<Value>> {
        let database_list = self.database_list()?;
        self.connection_record_list()?.into_iter().map(|one| self.connection_describe(one, &database_list)).collect()
    }

    pub fn connection_get(&self, id: &str) -> Result<Value> {
        let record = self.read("connection", id)?;
        self.connection_describe(record, &self.database_list()?)
    }

    fn connection_describe(&self, record: Map<String, Value>, database_list: &[Value]) -> Result<Value> {
        let id = text(&record, "id");
        let mut out = Map::new();
        out.insert("name".into(), json!(id));
        out.insert("description".into(), json!(""));
        out.insert("method".into(), json!("webapi"));
        out.insert("url".into(), json!(""));
        out.insert("apiVersion".into(), json!("9.2"));
        for (key, value) in &record {
            if key != "auth" {
                out.insert(key.clone(), value.clone());
            }
        }
        let mut auth = record.get("auth").and_then(Value::as_object).cloned().filter(|auth| !auth.is_empty()).unwrap_or_else(|| json!({ "kind": "none" }).as_object().cloned().unwrap_or_default());
        let secret = self.secret_read(&id)?;
        let mut state = Map::new();
        for key in SECRET_KEY_LIST {
            let value = auth.remove(key);
            match value.as_ref().and_then(Value::as_str) {
                Some(text) if text.starts_with("env:") || text.starts_with("file:") => {
                    state.insert(key.into(), json!(text));
                }
                _ if secret.contains_key(key) => {
                    state.insert(key.into(), json!("stored"));
                }
                _ => {}
            }
        }
        out.insert("auth".into(), Value::Object(auth));
        out.insert("secretState".into(), Value::Object(state));
        let mut option = connection_option_default().as_object().cloned().unwrap_or_default();
        for (key, value) in record.get("option").and_then(Value::as_object).into_iter().flatten() {
            option.insert(key.clone(), value.clone());
        }
        out.insert("option".into(), Value::Object(option));
        let bound: Vec<Value> = database_list.iter().filter(|one| one["connectionList"].as_array().is_some_and(|list| list.iter().any(|one| one.as_str() == Some(id.as_str())))).map(|one| one["id"].clone()).collect();
        out.insert("databaseList".into(), Value::Array(bound));
        Ok(Value::Object(out))
    }

    fn connection_check(&self, record: &Map<String, Value>) -> Result<()> {
        let method = record.get("method").and_then(Value::as_str).unwrap_or("webapi");
        if !CONNECTION_METHOD_LIST.contains(&method) {
            return Err(invalid("a connection method is one of ['webapi', 'local']"));
        }
        let auth = record.get("auth").cloned().unwrap_or_else(|| json!({}));
        let auth_kind = auth.get("kind").and_then(Value::as_str).unwrap_or("none");
        if !auth.is_object() || !AUTH_KIND_LIST.contains(&auth_kind) {
            return Err(invalid("auth.kind is one of ['none', 'entra-user', 'oauth-client-credentials', 'ntlm', 'basic', 'bearer']"));
        }
        for key in SECRET_KEY_LIST {
            match auth.get(key) {
                None | Some(Value::Null) => {}
                Some(Value::String(text)) if text.starts_with("env:") || text.starts_with("file:") => {}
                Some(_) => return Err(invalid(format!("auth.{key} is a secret: store it with connection/secret/set, or name env:NAME / file:/path"))),
            }
        }
        let option = record.get("option").cloned().filter(|value| !value.is_null()).unwrap_or_else(|| json!({}));
        let Some(option) = option.as_object() else { return Err(invalid("option is a mapping")) };
        let default = connection_option_default();
        for key in option.keys() {
            if default.get(key).is_none() {
                return Err(invalid(format!("a connection has no option {key}: ['timeoutSec', 'maxConcurrency', 'pageSize', 'retryMax', 'useBatchRequest', 'requestPerBatch', 'bypassPlugin']")));
            }
        }
        if option.get("requestPerBatch").and_then(Value::as_f64).unwrap_or(50.0) > 1000.0 {
            return Err(invalid("a $batch request holds at most 1000 operations"));
        }
        Ok(())
    }

    pub fn connection_create(&mut self, data: &Map<String, Value>) -> Result<Value> {
        let said_id = text(data, "id");
        let id = slug_check(&if said_id.is_empty() { id_new() } else { said_id.clone() }, "the id of a connection")?;
        if self.find("connection", &id).is_some() {
            return Err(conflict(format!("the connection {id} exists already")));
        }
        let mut record = clean(data, &CONNECTION_KEY_LIST);
        record.insert("id".into(), json!(id));
        if text(&record, "name").is_empty() {
            let name = if !said_id.is_empty() {
                id.clone()
            } else {
                let name_list: Vec<String> = self.connection_record_list()?.iter().map(|one| text(one, "name")).collect();
                name_default("Connection", &name_list)
            };
            record.insert("name".into(), json!(name));
        }
        record.entry("method").or_insert(json!("webapi"));
        record.entry("auth").or_insert(json!({ "kind": "none" }));
        record.insert("timeCreated".into(), json!(time_now()));
        // the last of the connections, whatever ranks the others have
        let mut rank_list: Vec<String> = self.id_list("connection").iter().filter_map(|other| self.find("connection", other)).map(|one| text(&one, "rank")).filter(|rank| rank_is(rank)).collect();
        rank_list.sort();
        record.insert("rank".into(), json!(rank_between(rank_list.last().map(String::as_str).unwrap_or(""), "")?));
        self.connection_check(&record)?;
        self.write("connection", &record, None, "", PutMode::Version)?;
        self.connection_get(&id)
    }

    pub fn connection_update(&mut self, id: &str, patch: &Map<String, Value>) -> Result<Value> {
        let mut record = self.read("connection", id)?;
        for (key, value) in patch {
            if key == "timeCreated" || FOLDER_KEY_LIST.contains(&key.as_str()) {
                continue;
            }
            if !CONNECTION_KEY_LIST.contains(&key.as_str()) {
                return Err(invalid(format!("a connection has no key {key}")));
            }
            if value.is_null() {
                record.remove(key);
            } else if (key == "auth" || key == "option") && value.is_object() {
                let mut merged = record.get(key).and_then(Value::as_object).cloned().unwrap_or_default();
                for (sub, sub_value) in value.as_object().into_iter().flatten() {
                    if sub_value.is_null() {
                        merged.remove(sub);
                    } else {
                        merged.insert(sub.clone(), sub_value.clone());
                    }
                }
                record.insert(key.clone(), Value::Object(merged));
            } else {
                record.insert(key.clone(), value.clone());
            }
        }
        record.insert("timeUpdated".into(), json!(time_now()));
        self.connection_check(&record)?;
        self.write("connection", &clean(&record, &CONNECTION_KEY_LIST), None, "", PutMode::Version)?;
        self.connection_get(id)
    }

    /// a connection put right before one, right after one, or last: its rank is a text between those of
    /// its neighbours, so it alone changes (and, once, those that had none)
    pub fn connection_move(&mut self, id: &str, before: &str, after: &str) -> Result<Value> {
        self.read("connection", id)?;
        let sibling_list: Vec<Map<String, Value>> = self.connection_record_list()?.into_iter().filter(|one| text(one, "id") != id).collect();
        let rank_list = rank_list_fill(&sibling_list.iter().map(|one| text(one, "rank")).collect::<Vec<_>>())?;
        for (one, rank) in sibling_list.iter().zip(&rank_list) {
            if text(one, "rank") != *rank {
                let mut written = one.clone();
                written.insert("rank".into(), json!(rank));
                self.write("connection", &written, None, "", PutMode::Version)?;
            }
        }
        let id_list: Vec<String> = sibling_list.iter().map(|one| text(one, "id")).collect();
        let at = if !before.is_empty() {
            id_list.iter().position(|one| one == before).ok_or_else(|| not_found(format!("no connection {before}")))?
        } else if !after.is_empty() {
            id_list.iter().position(|one| one == after).ok_or_else(|| not_found(format!("no connection {after}")))? + 1
        } else {
            id_list.len()
        };
        let low = if at > 0 { rank_list[at - 1].as_str() } else { "" };
        let high = rank_list.get(at).map(String::as_str).unwrap_or("");
        let rank = rank_between(low, high)?;
        let mut record = self.read("connection", id)?;
        record.insert("rank".into(), json!(rank));
        self.write("connection", &record, None, "", PutMode::Version)?;
        Ok(json!({ "id": id, "rank": rank }))
    }

    pub fn connection_remove(&mut self, id: &str) -> Result<()> {
        let bound: Vec<String> = self.database_list()?.iter().filter(|one| one["connectionList"].as_array().is_some_and(|list| list.iter().any(|one| one.as_str() == Some(id)))).filter_map(|one| one["id"].as_str().map(str::to_string)).collect();
        if !bound.is_empty() {
            return Err(conflict(format!("the connection {id} is bound to {}: unbind first", bound.join(", "))));
        }
        self.remove("connection", id)?;
        let file = self.secret_file(id);
        if file.exists() {
            let _ = std::fs::remove_file(file);
        }
        Ok(())
    }

    // secrets

    pub fn secret_file(&self, id: &str) -> PathBuf {
        self.project.path(&["secret", &format!("{id}.yaml")])
    }

    /// the secrets kept for a connection (secret/{id}.yaml), those there are
    pub fn secret_read(&self, id: &str) -> Result<Map<String, Value>> {
        let data = yaml_read(&self.secret_file(id))?.and_then(|data| data.as_object().cloned()).unwrap_or_default();
        Ok(data.into_iter().filter(|(key, value)| SECRET_KEY_LIST.contains(&key.as_str()) && !value.is_null()).map(|(key, value)| (key, json!(dmt_base::value::text_of(&value)))).collect())
    }

    /// a secret as a driver needs it (python's secret_get): from env:NAME, file:/path, or the secret file
    pub fn connection_secret_get(&self, id: &str, key: &str) -> Result<Option<String>> {
        let auth = self.read("connection", id)?.get("auth").cloned().unwrap_or(Value::Null);
        if let Some(reference) = auth.get(key).and_then(Value::as_str) {
            if let Some(name) = reference.strip_prefix("env:") {
                return Ok(std::env::var(name).ok());
            }
            if let Some(path) = reference.strip_prefix("file:") {
                let path = crate::fileio::path_absolute(path);
                return Ok(std::fs::read_to_string(&path).ok().filter(|_| path.is_file()).map(|text| text.trim().to_string()));
            }
        }
        Ok(self.secret_read(id)?.get(key).map(dmt_base::value::text_of))
    }

    pub fn connection_secret_set(&mut self, id: &str, secret: &Value) -> Result<Value> {
        self.read("connection", id)?;
        let mut data = self.secret_read(id)?;
        for (key, value) in secret.as_object().into_iter().flatten() {
            if !SECRET_KEY_LIST.contains(&key.as_str()) {
                return Err(invalid("a secret is one of ['password', 'clientSecret', 'token', 'refreshToken']"));
            }
            if value.is_null() || value.as_str() == Some("") {
                data.remove(key);
            } else {
                data.insert(key.clone(), json!(dmt_base::value::text_of(value)));
            }
        }
        yaml_write_atomic_mode(&self.secret_file(id), &Value::Object(data), "secrets of a connection: never in git", Some(0o600))?;
        self.connection_get(id)
    }

    /// the record with its option defaults: what an account of a pool is made like
    pub fn connection_raw(&self, id: &str) -> Result<Map<String, Value>> {
        let mut record = self.read("connection", id)?;
        let mut option = connection_option_default().as_object().cloned().unwrap_or_default();
        for (key, value) in record.get("option").and_then(Value::as_object).into_iter().flatten() {
            option.insert(key.clone(), value.clone());
        }
        record.insert("option".into(), Value::Object(option));
        let auth = record.get("auth").and_then(Value::as_object).cloned().filter(|auth| !auth.is_empty()).unwrap_or_else(|| json!({ "kind": "none" }).as_object().cloned().unwrap_or_default());
        record.insert("auth".into(), Value::Object(auth));
        Ok(record)
    }

    // ---------- pools

    pub fn pool_list(&self) -> Result<Vec<Value>> {
        self.id_list("pool").iter().map(|id| self.read("pool", id).map(pool_describe)).collect()
    }

    pub fn pool_get(&self, id: &str) -> Result<Value> {
        self.read("pool", id).map(pool_describe)
    }

    fn pool_check(&self, record: &Map<String, Value>) -> Result<()> {
        let database = text(record, "database");
        if self.find("database", &database).is_none() {
            let said = match record.get("database") {
                None | Some(Value::Null) => "None".to_string(),
                Some(value) => dmt_base::value::text_of(value),
            };
            return Err(not_found(format!("a pool is of a database: no database {said}")));
        }
        let connection_list: Vec<String> = record.get("connectionList").and_then(Value::as_array).into_iter().flatten().map(dmt_base::value::text_of).collect();
        for connection in &connection_list {
            if self.find("connection", connection).is_none() {
                return Err(not_found(format!("no connection {connection}")));
            }
        }
        let mut unique = connection_list.clone();
        unique.sort();
        unique.dedup();
        if unique.len() != connection_list.len() {
            return Err(invalid("a connection is in a pool once"));
        }
        let worker = record.get("workerPerConnection").cloned().unwrap_or(json!(1));
        if !worker.as_i64().is_some_and(|worker| (1..=POOL_WORKER_MAX).contains(&worker)) || worker.is_boolean() || worker.is_f64() {
            return Err(invalid(format!("workerPerConnection is a whole number from 1 to {POOL_WORKER_MAX}")));
        }
        Ok(())
    }

    fn pool_write(&mut self, record: &Map<String, Value>) -> Result<Value> {
        self.pool_check(record)?;
        self.write("pool", &clean(record, &POOL_KEY_LIST), None, "", PutMode::Version)?;
        // what is in a pool of a database reaches that database
        let connection_list: Vec<String> = record.get("connectionList").and_then(Value::as_array).into_iter().flatten().map(dmt_base::value::text_of).collect();
        self.database_connection_add(&text(record, "database"), &connection_list)?;
        self.pool_get(&text(record, "id"))
    }

    pub fn pool_create(&mut self, data: &Map<String, Value>) -> Result<Value> {
        let said_id = text(data, "id");
        let id = slug_check(&if said_id.is_empty() { id_new() } else { said_id.clone() }, "the id of a pool")?;
        if self.find("pool", &id).is_some() {
            return Err(conflict(format!("the pool {id} exists already")));
        }
        let mut record = clean(data, &POOL_KEY_LIST);
        record.insert("id".into(), json!(id));
        if text(&record, "name").is_empty() {
            let name = if !said_id.is_empty() {
                id.clone()
            } else {
                let name_list: Vec<String> = self.pool_list()?.iter().map(|one| one["name"].as_str().unwrap_or("").to_string()).collect();
                name_default("Pool", &name_list)
            };
            record.insert("name".into(), json!(name));
        }
        let connection_list = record.get("connectionList").cloned().filter(|value| truthy(Some(value))).unwrap_or(json!([]));
        record.insert("connectionList".into(), connection_list);
        record.entry("workerPerConnection").or_insert(json!(1));
        record.insert("timeCreated".into(), json!(time_now()));
        self.pool_write(&record)
    }

    pub fn pool_update(&mut self, id: &str, patch: &Map<String, Value>) -> Result<Value> {
        let mut record = self.read("pool", id)?;
        for (key, value) in patch {
            if key == "timeCreated" || key == "database" || FOLDER_KEY_LIST.contains(&key.as_str()) || value.is_null() {
                continue;
            }
            if !POOL_KEY_LIST.contains(&key.as_str()) {
                return Err(invalid(format!("a pool has no key {key}")));
            }
            record.insert(key.clone(), value.clone());
        }
        record.insert("timeUpdated".into(), json!(time_now()));
        self.pool_write(&record)
    }
}

/// connectionList: the connections reaching it, the first the one it is reached through; api: the API system
/// the tool speaks to it, chosen when it is made and kept; rank: where it stands among the databases of its
/// data folder (database/move)
const DATABASE_KEY_LIST: [&str; 12] = ["id", "name", "description", "kind", "api", "connection", "connectionList", "note", "rank", "partition", "timeCreated", "timeUpdated"];

/// what a database said of itself before, and why it says it no more
fn database_key_gone(key: &str) -> Option<&'static str> {
    match key {
        "side" => Some("a database is neither source nor target: a migration plan says which it is"),
        "schemaDb" => Some("a migration plan names its databases by their parameters"),
        "object" => Some("what is read from a database lies in the workspace object"),
        _ => None,
    }
}

const CONNECTION_KEY_LIST: [&str; 12] = ["id", "name", "description", "method", "url", "apiVersion", "auth", "option", "rank", "partition", "timeCreated", "timeUpdated"];
const POOL_KEY_LIST: [&str; 9] = ["id", "name", "description", "database", "connectionList", "workerPerConnection", "partition", "timeCreated", "timeUpdated"];
const POOL_WORKER_MAX: i64 = 16;

/// the API systems a database may speak (dmt/driver/api_system.py API_SYSTEM_ID_LIST)
const API_SYSTEM_ID_LIST: [&str; 5] = ["webapi", "local", "sdk-dotnet", "tds", "sqlserver"];

fn api_system_id_list_said() -> String {
    format!("[{}]", API_SYSTEM_ID_LIST.iter().map(|one| format!("'{one}'")).collect::<Vec<_>>().join(", "))
}

fn pool_describe(record: Map<String, Value>) -> Value {
    let mut out = Map::new();
    out.insert("name".into(), record.get("id").cloned().unwrap_or(Value::Null));
    out.insert("description".into(), json!(""));
    out.insert("connectionList".into(), json!([]));
    out.insert("workerPerConnection".into(), json!(1));
    out.extend(record);
    // how many tasks it can carry at once: a worker is a task in flight through one connection
    let count = out["connectionList"].as_array().map(Vec::len).unwrap_or(0) as i64 * out["workerPerConnection"].as_i64().unwrap_or(1);
    out.insert("workerCount".into(), json!(count));
    Value::Object(out)
}

/// the connections of a database as it is written: connectionList, with connection (the form before a
/// database had several) first when it is not in it
pub fn connection_list_of(data: &Map<String, Value>) -> Vec<String> {
    let mut out: Vec<String> = data.get("connectionList").and_then(Value::as_array).into_iter().flatten().filter(|one| truthy(Some(one))).map(dmt_base::value::text_of).collect();
    if let Some(first) = data.get("connection").filter(|one| truthy(Some(one))).map(dmt_base::value::text_of) {
        if !out.contains(&first) {
            out.insert(0, first);
        }
    }
    let mut unique: Vec<String> = Vec::new();
    for one in out {
        if !unique.contains(&one) {
            unique.push(one);
        }
    }
    unique
}

fn connection_list_set(mut record: Map<String, Value>, connection_list: &[String]) -> Map<String, Value> {
    record.remove("connection");
    record.remove("connectionList");
    if let Some(first) = connection_list.first() {
        record.insert("connectionList".into(), json!(connection_list));
        record.insert("connection".into(), json!(first));
    }
    record
}

/// the names a database is made from: what it names, for its data folder
pub fn database_reference_list(data: &Map<String, Value>) -> Vec<Ref> {
    connection_list_of(data).into_iter().map(Ref::Key).collect()
}
