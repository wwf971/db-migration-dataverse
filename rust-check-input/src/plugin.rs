//! The plugin mechanism (`dmt/plugins/plugin_*.py`, doc/dmt_core_plugin.md): **a plugin is a template of a small
//! tool of its own, an instance of it a folder of data of its own, and a host the tool an instance is shown in.**
//! Migration check input is the one host (/check-input, one instance of each plugin); the plugins of this build are
//! Query and Table comparison.
//!
//! ```text
//! the declarations   PLUGIN_LIST: id, words, icon, version, what it asks of its host, the kinds of thing it keeps
//! an instance        {workspace}/plugin/{host}/{instance}/plugin-instance.yaml and what the plugin keeps beside
//! YamlFolder         things of a kind a plugin keeps, one YAML file each: {instance}/{kind}/{id}.yaml
//! a reference        { type: database, id, name }: what a plugin asks of its host, held, never owned
//! a result           {instance}/result/{id}/: what a run froze and the rows it answered, a run a thread of this
//!                    process (a result still running read while nothing of this process runs it: interrupted)
//! the graph          {root}/plugin, {root}/plugin/{instance}, and what each plugin holds under it
//! the things         what a person makes and names (a query, a comparison): listed, removed, carried as files
//! the apis           plugin/list, instance/create|rename|remove, resource/list|resolve, item/list|remove
//! ```
//!
//! What Query runs (its results) is python's while a query is asked of a database there: its apis are passed on, and
//! nothing here writes or removes a result of it.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found, refused};
use dmt_base::value::{py_str, text_at, text_of, truthy};
use dmt_base::yaml_dump::yaml_dump;
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::fileio::{text_write_atomic, yaml_read};
use dmt_core::ids::{id_new, slug_check, time_now};
use dmt_core::project::{Project, project_of};
use dmt_core::resource::Store;

/// Migration check input, in the input workspace
pub const HOST_ID: &str = "check-input";
pub const PLUGIN_ROOT: &str = "/check-input/plugin";
const HOST_PLUGIN_LIST: [&str; 2] = ["query", "table-compare"];

/// a tool holding plugins (python's host_declare): its root, the plugins it offers, one instance of each, and the
/// workspace it works in (the input workspace, or a workspace of the tools)
pub struct Host {
    pub id: &'static str,
    pub root: &'static str,
    pub plugin_root: &'static str,
    pub is_input: bool,
}

/// the tools holding the plugins: Migration check input (dmt/check_input/input_plugin.py) and the Migration check
/// (dmt/check/check_plugin.py), each its own instances in its own workspace
pub const HOST_LIST: [Host; 2] = [
    Host { id: HOST_ID, root: "/check-input", plugin_root: PLUGIN_ROOT, is_input: true },
    Host { id: "check", root: "/check", plugin_root: "/check/plugin", is_input: false },
];

pub fn host_find(host: &str) -> Option<&'static Host> {
    HOST_LIST.iter().find(|one| one.id == host)
}

/// the host a path of the app lies in, when it is a path of a plugin: {root}/plugin/...
pub fn host_of_path(path: &str) -> Option<&'static Host> {
    let said = format!("/{}", path.split('/').filter(|one| !one.is_empty()).collect::<Vec<_>>().join("/"));
    HOST_LIST.iter().find(|host| said == host.plugin_root || said.starts_with(&format!("{}/", host.plugin_root)))
}
const FOLDER: &str = "plugin";
const INSTANCE_FILE: &str = "plugin-instance.yaml";
const INSTANCE_FORMAT: &str = "dmt.plugin-instance/1";
const INSTANCE_HEADER: &str = "An instance of a plugin (doc/dmt_core_plugin.md): this folder is everything it keeps.\nWritten by the tool. Removing the folder removes the instance and nothing else.";
pub const TYPE_DATABASE: &str = "database";
const CONFLICT_LIST: [&str; 3] = ["copy", "replace", "skip"];
/// what two copies of one thing are not compared by: who it is and when it was written
const ENVELOPE_KEY_LIST: [&str; 4] = ["format", "id", "timeCreated", "timeUpdated"];

/// a kind of thing a plugin keeps that a person makes and names (a query, a comparison)
pub struct ItemKind {
    pub what: &'static str,
    pub label: &'static str,
    pub label_many: &'static str,
    pub label_new: &'static str,
    /// the format a file of it says (what its folder writes into each): a file of it alone, outside a pack, is
    /// known by it for what it is
    pub file_format: &'static str,
}

/// a plugin as it is declared
pub struct PluginDeclare {
    pub id: &'static str,
    pub label: &'static str,
    pub what: &'static str,
    pub icon: &'static str,
    pub version: i64,
    pub need_what: &'static str,
    pub item: ItemKind,
}

pub const PLUGIN_LIST: [PluginDeclare; 2] = [
    PluginDeclare {
        id: "query",
        label: "Query",
        what: "Ask a database directly, in SQL or in FetchXML, and read its rows. Queries are kept to ask again; what one answered can be kept with it and written as an Excel workbook.",
        icon: "search",
        version: 1,
        need_what: "the database a query is asked of",
        item: ItemKind { what: "query", label: "Query", label_many: "Queries", label_new: "New query", file_format: "dmt.plugin-query/1" },
    },
    PluginDeclare {
        id: "table-compare",
        label: "Table comparison",
        what: "Compare two tables row by row: which rows are in one alone, which are the same, which differ. A comparison is kept to run again; what a run found can be kept with it and written as an Excel workbook.",
        icon: "arrow-right-left",
        version: 1,
        need_what: "the database each of the two tables is read from",
        item: ItemKind { what: "comparison", label: "Table comparison", label_many: "Comparisons", label_new: "New comparison", file_format: "dmt.plugin-table-compare/1" },
    },
];

/// (plugin, what) of the kind of thing whose file says this format (its number may differ: the plugin reads it or
/// refuses it); None when no plugin declares it
pub fn plugin_kind_of_format(said: &str) -> Option<(&'static str, &'static str)> {
    let stem = said.split('/').next().unwrap_or("");
    if stem.is_empty() {
        return None;
    }
    PLUGIN_LIST.iter().find(|one| one.item.file_format.split('/').next() == Some(stem)).map(|one| (one.id, one.item.what))
}

pub fn plugin_find(plugin_id: &str) -> Option<&'static PluginDeclare> {
    PLUGIN_LIST.iter().find(|one| one.id == plugin_id)
}

fn plugin_describe(one: &PluginDeclare) -> Value {
    json!({
        "id": one.id, "label": one.label, "what": one.what, "icon": one.icon, "version": one.version, "needList": [{ "type": TYPE_DATABASE, "what": one.need_what }],
        "itemKindList": [{ "what": one.item.what, "label": one.item.label, "labelMany": one.item.label_many, "labelNew": one.item.label_new }],
    })
}

fn host_describe(host: &Host) -> Value {
    json!({ "id": host.id, "root": host.root, "pluginRoot": host.plugin_root, "isSingle": true, "pluginList": HOST_PLUGIN_LIST })
}

/// the host named, in a workspace it works in: a tool of another workspace is refused
pub fn host_checked(project: &Project, host: &str) -> Result<&'static Host> {
    let Some(found) = host_find(host) else {
        let said: Vec<&str> = { let mut list: Vec<&str> = HOST_LIST.iter().map(|one| one.id).collect(); list.sort(); list };
        return Err(not_found(format!("{} holds no plugin: the tools that do are {}", if host.is_empty() { "nothing" } else { host }, said.join(", "))));
    };
    if found.is_input {
        crate::home::input_project_check(project.clone())?;
    } else if project.role() == crate::home::INPUT_ROLE {
        return Err(refused("that folder is the workspace of Migration check input: it is opened by that tool alone, and gives what it holds as a pack"));
    }
    Ok(found)
}

// ---------- an instance

#[derive(Clone)]
pub struct PluginInstance {
    pub project: Project,
    pub host: &'static Host,
    pub id: String,
    pub dir: PathBuf,
    pub data: Map<String, Value>,
}

fn write_guard() -> Result<()> {
    drop(react_doc_core::lock::write_begin().map_err(dmt_core::workspace::core_error)?);
    Ok(())
}

fn header_of(text: &str) -> String {
    text.lines().map(|line| format!("# {line}\n")).collect()
}

impl PluginInstance {
    fn new(project: &Project, host: &'static Host, instance_id: &str, data: Map<String, Value>) -> Result<PluginInstance> {
        let id = slug_check(instance_id, "the id of an instance")?;
        Ok(PluginInstance { project: project.clone(), host, dir: project.path(&[FOLDER, host.id, &id]), id, data })
    }

    pub fn plugin_id(&self) -> String {
        self.data.get("plugin").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
    }

    pub fn plugin(&self) -> Option<&'static PluginDeclare> {
        plugin_find(&self.plugin_id())
    }

    pub fn is_written(&self) -> bool {
        self.dir.join(INSTANCE_FILE).is_file()
    }

    pub fn name(&self) -> String {
        let said = self.data.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if !said.is_empty() {
            return said;
        }
        let label = self.plugin().map(|one| one.label.to_string()).unwrap_or_else(|| self.plugin_id());
        if label.is_empty() { self.id.clone() } else { label }
    }

    pub fn app_path(&self) -> String {
        format!("{}/{}", self.host.plugin_root, self.id)
    }

    pub fn path(&self, part: &[&str]) -> PathBuf {
        part.iter().fold(self.dir.clone(), |path, one| path.join(one))
    }

    /// its folder and its file, made by its first write
    pub fn ensure(&mut self) -> Result<()> {
        if self.is_written() {
            return Ok(());
        }
        write_guard()?;
        std::fs::create_dir_all(&self.dir).map_err(|error| dmt_core::fileio::disk_error(&self.dir, error))?;
        let mut data = Map::new();
        data.insert("format".into(), json!(INSTANCE_FORMAT));
        data.insert("id".into(), json!(self.id));
        data.insert("plugin".into(), json!(self.plugin_id()));
        data.insert("version".into(), json!(self.plugin().map(|one| one.version).unwrap_or(1)));
        data.insert("name".into(), self.data.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")));
        data.insert("host".into(), json!(self.host.id));
        data.insert("timeCreated".into(), self.data.get("timeCreated").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(time_now())));
        self.data = data;
        self.file_write()
    }

    fn file_write(&self) -> Result<()> {
        text_write_atomic(&self.dir.join(INSTANCE_FILE), &(header_of(INSTANCE_HEADER) + &yaml_dump(&Value::Object(self.data.clone()))))
    }

    pub fn rename(&mut self, name: &str) -> Result<()> {
        self.ensure()?;
        write_guard()?;
        self.data.insert("name".into(), json!(name.trim()));
        self.file_write()
    }

    pub fn describe(&self) -> Value {
        let plugin = self.plugin();
        let mut out = json!({
            "id": self.id, "plugin": self.plugin_id(), "name": self.name(), "host": self.host.id, "path": self.app_path(), "dir": self.dir, "isWritten": self.is_written(),
            "isKnown": plugin.is_some(), "version": self.data.get("version").filter(|one| truthy(Some(one))).cloned().or_else(|| plugin.map(|one| json!(one.version))).unwrap_or(Value::Null),
            "timeCreated": self.data.get("timeCreated").cloned().unwrap_or(Value::Null),
        });
        if let Some(plugin) = plugin {
            out["label"] = json!(plugin.label);
            out["what"] = json!(plugin.what);
            out["icon"] = json!(plugin.icon);
        }
        out
    }
}

fn instance_read(project: &Project, host: &'static Host, instance_id: &str) -> Option<PluginInstance> {
    let path = project.path(&[FOLDER, host.id, instance_id, INSTANCE_FILE]);
    if !path.is_file() {
        return None;
    }
    let mut data = yaml_read(&path).ok().flatten().and_then(|one| one.as_object().cloned()).unwrap_or_default();
    data.insert("id".into(), json!(instance_id));
    PluginInstance::new(project, host, instance_id, data).ok()
}

/// the instances of the host: one per plugin it offers (written or not yet)
pub fn instance_list(project: &Project, host: &str) -> Result<Vec<PluginInstance>> {
    let host = host_checked(project, host)?;
    let mut out = Vec::new();
    for plugin in HOST_PLUGIN_LIST.iter().filter(|one| plugin_find(one).is_some()) {
        match instance_read(project, host, plugin) {
            Some(found) => out.push(found),
            None => out.push(PluginInstance::new(project, host, plugin, [("plugin".to_string(), json!(plugin))].into_iter().collect())?),
        }
    }
    Ok(out)
}

pub fn instance_find(project: &Project, host: &str, instance_id: &str) -> Result<Option<PluginInstance>> {
    let host = host_checked(project, host)?;
    if slug_check(instance_id, "an id").is_err() {
        return Ok(None);
    }
    if let Some(found) = instance_read(project, host, instance_id) {
        return Ok(Some(found));
    }
    if HOST_PLUGIN_LIST.contains(&instance_id) && plugin_find(instance_id).is_some() {
        return Ok(Some(PluginInstance::new(project, host, instance_id, [("plugin".to_string(), json!(instance_id))].into_iter().collect())?));
    }
    Ok(None)
}

/// the instance named; plugin_id: the plugin whose api was called, an instance of another refused
pub fn instance_get(project: &Project, host: &str, instance_id: &str, plugin_id: &str) -> Result<PluginInstance> {
    let found = instance_find(project, host, instance_id)?.ok_or_else(|| not_found(format!("no plugin instance {instance_id} in {host}")))?;
    if !plugin_id.is_empty() && found.plugin_id() != plugin_id {
        let said = if found.plugin_id().is_empty() { "?".to_string() } else { found.plugin_id() };
        return Err(invalid(format!("{instance_id} is an instance of the plugin {said}, not of {plugin_id}")));
    }
    Ok(found)
}

// ---------- things of a kind an instance keeps, one YAML file each

/// what puts a thing of a kind in its form, refusing what the kind does not say
pub type CheckFn = fn(&Store, &Value) -> Result<Value>;

pub struct YamlFolder {
    pub instance: PluginInstance,
    pub kind: &'static str,
    pub format: &'static str,
    pub word: &'static str,
    pub check: CheckFn,
    pub header: &'static str,
    pub dir: PathBuf,
}

const KEY_KEPT_LIST: [&str; 3] = ["format", "id", "timeCreated"];

impl YamlFolder {
    pub fn new(instance: &PluginInstance, kind: &'static str, format: &'static str, word: &'static str, check: CheckFn, header: &'static str) -> YamlFolder {
        YamlFolder { dir: instance.path(&[kind]), instance: instance.clone(), kind, format, word, check, header }
    }

    fn store(&self) -> Result<Store> {
        Store::open(self.instance.project.clone())
    }

    pub fn file(&self, rid: &str) -> Result<PathBuf> {
        Ok(self.dir.join(format!("{}.yaml", slug_check(rid, "an id")?)))
    }

    pub fn id_list(&self) -> Vec<String> {
        let Ok(read) = std::fs::read_dir(&self.dir) else { return Vec::new() };
        let mut out: Vec<String> = read.flatten().map(|one| one.file_name().to_string_lossy().into_owned()).filter(|name| name.ends_with(".yaml") && !name.starts_with('.')).map(|name| name[..name.len() - 5].to_string()).collect();
        out.sort();
        out
    }

    /// one as its file says it; a file that is not read answered with why (problem), never lost
    pub fn find(&self, rid: &str) -> Option<Value> {
        let path = self.file(rid).ok()?;
        if !path.is_file() {
            return None;
        }
        let read = (|| -> Result<Value> {
            let mut data = yaml_read(&path)?.and_then(|one| one.as_object().cloned()).unwrap_or_default();
            data.insert("id".into(), json!(rid));
            (self.check)(&self.store()?, &Value::Object(data))
        })();
        Some(match read {
            Ok(found) => found,
            Err(error) => json!({ "format": self.format, "id": rid, "name": rid, "problem": format!("its file is not read: {}", error.message) }),
        })
    }

    pub fn get(&self, rid: &str) -> Result<Value> {
        self.find(rid).ok_or_else(|| not_found(format!("no {} {rid}", self.word.to_lowercase())))
    }

    pub fn all(&self) -> Vec<Value> {
        let mut out: Vec<Value> = self.id_list().iter().filter_map(|rid| self.find(rid)).collect();
        out.sort_by_key(|one| (one.get("timeCreated").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), text_of(&one["id"])));
        out
    }

    pub fn write(&mut self, data: &Value) -> Result<Value> {
        self.instance.ensure()?;
        write_guard()?;
        let checked = (self.check)(&self.store()?, data)?;
        std::fs::create_dir_all(&self.dir).map_err(|error| dmt_core::fileio::disk_error(&self.dir, error))?;
        text_write_atomic(&self.file(text_at(&checked, "id"))?, &(header_of(self.header) + &yaml_dump(&checked)))?;
        Ok(checked)
    }

    fn name_free(&self, word: &str) -> String {
        let taken: Vec<String> = self.all().iter().map(|one| one.get("name").map(text_of).unwrap_or_default()).collect();
        let mut count = taken.len() + 1;
        while taken.contains(&format!("{word} {count}")) {
            count += 1;
        }
        format!("{word} {count}")
    }

    pub fn create(&mut self, data: &Value, name: &str) -> Result<Value> {
        let now = time_now();
        let mut body: Map<String, Value> = data.as_object().into_iter().flatten().filter(|(key, _)| !KEY_KEPT_LIST.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        let said = [name.to_string(), body.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()].into_iter().map(|one| one.trim().to_string()).find(|one| !one.is_empty());
        let said = said.unwrap_or_else(|| self.name_free(self.word));
        for (key, value) in [("format", json!(self.format)), ("id", json!(id_new())), ("name", json!(said)), ("timeCreated", json!(now)), ("timeUpdated", json!(now))] {
            body.insert(key.into(), value);
        }
        self.write(&Value::Object(body))
    }

    /// keys replaced (null takes one away); who it is and when it was made stay
    pub fn update(&mut self, rid: &str, patch: &Value) -> Result<Value> {
        let current = self.get(rid)?;
        if let Some(problem) = current.get("problem") {
            return Err(invalid(format!("{}: put its file right, or remove it", text_of(problem))));
        }
        let Some(patch) = patch.as_object() else { return Err(invalid("a change is a mapping of keys")) };
        let mut body = current.as_object().cloned().unwrap_or_default();
        for (key, value) in patch {
            if KEY_KEPT_LIST.contains(&key.as_str()) {
                continue;
            }
            if value.is_null() {
                body.shift_remove(key);
            } else {
                body.insert(key.clone(), value.clone());
            }
        }
        body.insert("timeUpdated".into(), json!(time_now()));
        self.write(&Value::Object(body))
    }

    pub fn duplicate(&mut self, rid: &str, name: &str) -> Result<Value> {
        let current = self.get(rid)?;
        if let Some(problem) = current.get("problem") {
            return Err(invalid(format!("{}: put its file right first", text_of(problem))));
        }
        let body: Map<String, Value> = current.as_object().into_iter().flatten().filter(|(key, _)| !KEY_KEPT_LIST.contains(&key.as_str()) && *key != "timeUpdated").map(|(key, value)| (key.clone(), value.clone())).collect();
        let base = if !name.is_empty() { name.to_string() } else { format!("{} (copy)", current.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| self.word.to_string())) };
        let taken: Vec<String> = self.all().iter().map(|one| one.get("name").map(text_of).unwrap_or_default()).collect();
        let (mut said, mut count) = (base.clone(), 2);
        while taken.contains(&said) {
            said = format!("{base} {count}");
            count += 1;
        }
        self.create(&Value::Object(body), &said)
    }

    pub fn remove(&self, rid: &str) -> Result<Value> {
        let path = self.file(rid)?;
        if !path.is_file() {
            return Err(not_found(format!("no {} {rid}", self.word.to_lowercase())));
        }
        write_guard()?;
        std::fs::remove_file(&path).map_err(|error| dmt_core::fileio::disk_error(&path, error))?;
        Ok(json!({ "id": rid }))
    }
}

// ---------- what a plugin asks of its host: a database, by reference

fn database_summary(one: &Value) -> Value {
    let mut out = json!({ "type": TYPE_DATABASE, "id": one["id"], "name": one.get("name").filter(|said| truthy(Some(said))).cloned().unwrap_or_else(|| one["id"].clone()), "isReachable": truthy(one.get("connection")) });
    if truthy(one.get("isExample")) {
        out["isExample"] = json!(true);
        out["exampleInstance"] = json!(one.get("example").map(|example| text_at(example, "instance")).unwrap_or(""));
    }
    out
}

pub fn resource_list(store: &Store, resource_type: &str) -> Result<Vec<Value>> {
    type_check(resource_type)?;
    Ok(store.database_list()?.iter().map(database_summary).collect())
}

fn type_check(resource_type: &str) -> Result<()> {
    if resource_type != TYPE_DATABASE {
        return Err(invalid(format!("a host answers no '{resource_type}': it answers {TYPE_DATABASE}")));
    }
    Ok(())
}

fn database_find(store: &Store, rid: &str) -> Option<Value> {
    store.database_list().ok()?.into_iter().find(|one| text_at(one, "id") == rid).map(|one| database_summary(&one))
}

/// a reference as it is written: the id, and the name the thing has now
pub fn resource_ref(store: &Store, resource_type: &str, rid: &str) -> Result<Value> {
    type_check(resource_type)?;
    let found = database_find(store, rid).ok_or_else(|| invalid(format!("no {resource_type} {rid} here")))?;
    Ok(json!({ "type": resource_type, "id": found["id"], "name": found["name"] }))
}

/// a reference in its form, or None for none; refused when it is neither
pub fn ref_check(reference: Option<&Value>, what: &str) -> Result<Option<Value>> {
    let Some(reference) = reference.filter(|one| !one.is_null() && one.as_str() != Some("") && *one != &json!({})) else { return Ok(None) };
    if !reference.get("id").and_then(Value::as_str).is_some_and(|id| !id.is_empty()) {
        return Err(invalid(format!("{what} is {{ type, id, name }}")));
    }
    let resource_type = reference.get("type").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_else(|| TYPE_DATABASE.into());
    type_check(&resource_type)?;
    Ok(Some(json!({ "type": resource_type, "id": reference["id"], "name": reference.get("name").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default() })))
}

/// a reference held against what the host has now: found (with its name now), or not found, said
pub fn resource_resolve(store: &Store, reference: Option<&Value>) -> Option<Value> {
    let reference = reference.filter(|one| truthy(Some(one)))?;
    let mut out = reference.clone();
    match database_find(store, text_at(reference, "id")) {
        None => {
            out["isFound"] = json!(false);
            let name = Some(text_at(reference, "name")).filter(|one| !one.is_empty()).unwrap_or(text_at(reference, "id"));
            out["why"] = json!(format!("{name} is not here any more: choose another"));
        }
        Some(found) => {
            for (key, value) in found.as_object().into_iter().flatten() {
                out[key.as_str()] = value.clone();
            }
            out["isFound"] = json!(true);
        }
    }
    Some(out)
}

/// the tables of a database as the tool read them: { logical: table }, what was read with columns over the names
pub fn database_table_by(store: &Store, reference: Option<&Value>) -> Map<String, Value> {
    let Some(solved) = resource_resolve(store, reference).filter(|one| truthy(one.get("isFound"))) else { return Map::new() };
    let id = text_of(&solved["id"]);
    let mut out = Map::new();
    if let Ok(Some(listed)) = store.workspace.data(&format!("{id}.table-list")) {
        for one in listed.get("itemList").and_then(Value::as_array).into_iter().flatten() {
            out.insert(text_of(&one["logical"]), one.clone());
        }
    }
    if let Ok(reading) = dmt_core::schema::reading_active(&store.workspace, &id) {
        for table in reading.get("schema").and_then(|one| one.get("tableList")).and_then(Value::as_array).into_iter().flatten() {
            let logical = text_of(&table["logical"]);
            let mut merged = out.get(&logical).and_then(Value::as_object).cloned().unwrap_or_default();
            merged.extend(table.as_object().cloned().unwrap_or_default());
            out.insert(logical, Value::Object(merged));
        }
    }
    out
}

pub fn database_table(store: &Store, reference: Option<&Value>, logical: &str) -> Option<Value> {
    database_table_by(store, reference).get(&logical.to_lowercase()).cloned()
}

/// the database a reference names, reached: refused with why when it finds nothing or is not reached
pub fn database_driver(store: &Store, reference: Option<&Value>, stop: &dmt_driver::Stop) -> Result<dmt_driver::webapi::Driver> {
    let solved = resource_resolve(store, reference).ok_or_else(|| invalid("no database is chosen yet"))?;
    if !truthy(solved.get("isFound")) {
        return Err(invalid(text_at(&solved, "why").to_string()));
    }
    dmt_core::connect::driver_of_database(store, text_at(&solved, "id"), stop)
}

// ---------- what a plugin did, kept: results

const RESULT_FOLDER: &str = "result";
const RESULT_FILE: &str = "result.yaml";
const CHUNK: usize = 200;
pub const STATE_RUNNING: &str = "running";
/// how often a running result writes how far it is
const PROGRESS_SEC: f64 = 0.4;

/// Rows of one kind of a result, appended while it runs and read by page afterwards
pub struct RowSet {
    dir: PathBuf,
    pub count: usize,
    buffer: Vec<String>,
}

impl RowSet {
    pub fn new(dir: PathBuf) -> RowSet {
        RowSet { dir, count: 0, buffer: Vec::new() }
    }

    pub fn append(&mut self, row: &Value) -> Result<()> {
        self.buffer.push(dmt_base::json_text::json_line(row));
        self.count += 1;
        if self.buffer.len() >= CHUNK {
            self.flush()?;
        }
        Ok(())
    }

    pub fn flush(&mut self) -> Result<()> {
        use std::io::Write;
        if self.buffer.is_empty() {
            return Ok(());
        }
        std::fs::create_dir_all(&self.dir).map_err(|error| dmt_core::fileio::disk_error(&self.dir, error))?;
        let first = self.count - self.buffer.len();
        let (mut index, mut at) = (first / CHUNK, first % CHUNK);
        while !self.buffer.is_empty() {
            let room = CHUNK - at;
            let take = room.min(self.buffer.len());
            let part: Vec<String> = self.buffer.drain(..take).collect();
            let path = self.dir.join(format!("{index:06}.jsonl"));
            let mut file = std::fs::OpenOptions::new().create(true).append(true).open(&path).map_err(|error| dmt_core::fileio::disk_error(&path, error))?;
            file.write_all((part.join("\n") + "\n").as_bytes()).map_err(|error| dmt_core::fileio::disk_error(&path, error))?;
            index += 1;
            at = 0;
        }
        Ok(())
    }

    fn file_list(&self) -> Vec<String> {
        let Ok(read) = std::fs::read_dir(&self.dir) else { return Vec::new() };
        let mut out: Vec<String> = read.flatten().map(|one| one.file_name().to_string_lossy().into_owned()).filter(|name| name.ends_with(".jsonl")).collect();
        out.sort();
        out
    }

    pub fn count_read(&self) -> usize {
        let name_list = self.file_list();
        let Some(last) = name_list.last() else { return 0 };
        let last_count = std::fs::read_to_string(self.dir.join(last)).map(|text| text.lines().filter(|line| !line.trim().is_empty()).count()).unwrap_or(0);
        (name_list.len() - 1) * CHUNK + last_count
    }

    pub fn page(&self, offset: i64, limit: i64) -> Vec<Value> {
        let offset = offset.max(0) as usize;
        let limit = limit.clamp(1, 5000) as usize;
        let mut out: Vec<Value> = Vec::new();
        let (mut index, mut at) = (offset / CHUNK, offset % CHUNK);
        while out.len() < limit {
            let path = self.dir.join(format!("{index:06}.jsonl"));
            let Ok(text) = std::fs::read_to_string(&path) else { break };
            let line_list: Vec<&str> = text.lines().filter(|line| !line.trim().is_empty()).collect();
            for line in line_list.iter().skip(at).take(limit - out.len()) {
                if let Ok(row) = serde_json::from_str::<Value>(line) {
                    out.push(row);
                }
            }
            if line_list.len() < CHUNK {
                break;
            }
            index += 1;
            at = 0;
        }
        out
    }

    /// every row, in order
    pub fn all(&self) -> Vec<Value> {
        let mut out = Vec::new();
        let mut offset = 0;
        loop {
            let page = self.page(offset, 1000);
            if page.is_empty() {
                return out;
            }
            offset += page.len() as i64;
            out.extend(page);
        }
    }
}

/// the runs of this process: the folder of a result, whether a person stopped it
fn job_by_dir() -> &'static Mutex<HashMap<PathBuf, Arc<AtomicBool>>> {
    static BY: OnceLock<Mutex<HashMap<PathBuf, Arc<AtomicBool>>>> = OnceLock::new();
    BY.get_or_init(Default::default)
}

fn job_running(dir: &Path) -> bool {
    job_by_dir().lock().map(|by| by.contains_key(dir)).unwrap_or(false)
}

/// what a run is given: where its rows go, how it says how far it is, whether it was stopped
pub struct Job {
    pub store: ResultStore,
    pub id: String,
    pub cancel: Arc<AtomicBool>,
    row_set: Vec<(String, RowSet)>,
    said_at: Option<std::time::Instant>,
}

/// a run stopped by a person: raised inside the run
pub const CANCELLED: &str = "\u{0}cancelled";

impl Job {
    pub fn row_set(&mut self, name: &str) -> Result<&mut RowSet> {
        if !self.row_set.iter().any(|(one, _)| one == name) {
            let dir = self.store.row_dir(&self.id, name)?;
            self.row_set.push((name.to_string(), RowSet::new(dir)));
        }
        Ok(&mut self.row_set.iter_mut().find(|(one, _)| one == name).expect("a row set").1)
    }

    pub fn is_cancelled(&self) -> bool {
        self.cancel.load(Ordering::SeqCst)
    }

    pub fn cancel_check(&self) -> Result<()> {
        if self.is_cancelled() {
            return Err(invalid(CANCELLED));
        }
        Ok(())
    }

    /// how far the run is, written into its result now and then
    pub fn progress(&mut self, said: Value, is_forced: bool) {
        let now = std::time::Instant::now();
        if !is_forced && self.said_at.is_some_and(|at| now.duration_since(at).as_secs_f64() < PROGRESS_SEC) {
            return;
        }
        self.said_at = Some(now);
        let _ = self.store.patch(&self.id, &[("progress", said)]);
    }

    pub fn flush(&mut self) {
        for (_, one) in self.row_set.iter_mut() {
            let _ = one.flush();
        }
    }
}

/// the results of an instance: {instance}/result/{id}/
#[derive(Clone)]
pub struct ResultStore {
    pub instance: PluginInstance,
    pub format: &'static str,
    pub word: &'static str,
    pub dir: PathBuf,
}

impl ResultStore {
    pub fn new(instance: &PluginInstance, format: &'static str, word: &'static str) -> ResultStore {
        ResultStore { dir: instance.path(&[RESULT_FOLDER]), instance: instance.clone(), format, word }
    }

    pub fn result_dir(&self, rid: &str) -> Result<PathBuf> {
        Ok(self.dir.join(slug_check(rid, "an id")?))
    }

    pub fn row_dir(&self, rid: &str, name: &str) -> Result<PathBuf> {
        Ok(self.result_dir(rid)?.join(slug_check(name, "a set of rows")?))
    }

    pub fn row_set(&self, rid: &str, name: &str) -> Result<RowSet> {
        Ok(RowSet::new(self.row_dir(rid, name)?))
    }

    pub fn find(&self, rid: &str) -> Option<Value> {
        let dir = self.result_dir(rid).ok()?;
        let path = dir.join(RESULT_FILE);
        if !path.is_file() {
            return None;
        }
        let mut data = match yaml_read(&path) {
            Ok(found) => found.and_then(|one| one.as_object().cloned()).unwrap_or_default(),
            Err(error) => return Some(json!({ "format": self.format, "id": rid, "name": rid, "state": "failed", "error": format!("its file is not read: {}", error.message) })),
        };
        data.insert("id".into(), json!(rid));
        // nothing of this process runs it any more: it was cut short
        if data.get("state").and_then(Value::as_str) == Some(STATE_RUNNING) && !job_running(&dir) {
            data.insert("state".into(), json!("interrupted"));
        }
        Some(Value::Object(data))
    }

    pub fn get(&self, rid: &str) -> Result<Value> {
        self.find(rid).ok_or_else(|| not_found(format!("no {} {rid}", self.word.to_lowercase())))
    }

    /// every result, the latest first
    pub fn all(&self) -> Vec<Value> {
        let Ok(read) = std::fs::read_dir(&self.dir) else { return Vec::new() };
        let mut name_list: Vec<String> = read.flatten().filter(|one| one.path().is_dir()).map(|one| one.file_name().to_string_lossy().into_owned()).collect();
        name_list.sort();
        let mut out: Vec<Value> = name_list.iter().filter_map(|name| self.find(name)).collect();
        out.sort_by_key(|one| std::cmp::Reverse((one.get("timeStart").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), text_of(&one["id"]))));
        out
    }

    fn write(&self, data: &Map<String, Value>) -> Result<()> {
        let dir = self.result_dir(&text_of(&data["id"]))?;
        text_write_atomic(&dir.join(RESULT_FILE), &yaml_dump(&Value::Object(data.clone())))
    }

    pub fn patch(&self, rid: &str, patch: &[(&str, Value)]) -> Result<Value> {
        let path = self.result_dir(rid)?.join(RESULT_FILE);
        let mut data = yaml_read(&path)?.and_then(|one| one.as_object().cloned()).unwrap_or_default();
        for (key, value) in patch {
            if value.is_null() {
                data.shift_remove(*key);
            } else {
                data.insert((*key).into(), value.clone());
            }
        }
        data.insert("id".into(), json!(rid));
        self.write(&data)?;
        Ok(Value::Object(data))
    }

    /// a result begun: running, not kept, holding what the plugin froze of what is run
    pub fn create(&mut self, body: Map<String, Value>) -> Result<Value> {
        self.instance.ensure()?;
        write_guard()?;
        let mut data = body;
        for (key, value) in [("format", json!(self.format)), ("id", json!(id_new())), ("isKept", json!(false)), ("state", json!(STATE_RUNNING)), ("timeStart", json!(time_now()))] {
            data.insert(key.into(), value);
        }
        self.write(&data)?;
        Ok(Value::Object(data))
    }

    pub fn update(&self, rid: &str, patch: &[(&str, Value)]) -> Result<Value> {
        self.get(rid)?;
        write_guard()?;
        self.patch(rid, patch)
    }

    /// a result kept under a name: it stays until a person removes it
    pub fn keep(&self, rid: &str, name: &str) -> Result<Value> {
        let found = self.get(rid)?;
        if found.get("state").and_then(Value::as_str) == Some(STATE_RUNNING) {
            return Err(conflict("it is still running: keep it when it is done"));
        }
        let said = [name.trim().to_string(), found.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), self.word.to_string()].into_iter().find(|one| !one.is_empty()).unwrap_or_default();
        self.update(rid, &[("isKept", json!(true)), ("name", json!(said)), ("timeKept", json!(time_now()))])
    }

    pub fn remove(&self, rid: &str) -> Result<Value> {
        let found = self.get(rid)?;
        let dir = self.result_dir(rid)?;
        if job_running(&dir) {
            return Err(conflict("it is still running: stop it first"));
        }
        write_guard()?;
        let _ = std::fs::remove_dir_all(&dir);
        Ok(json!({ "id": rid, "name": found.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")) }))
    }

    /// the results of an owner that nobody kept, gone, but the one named
    pub fn prune(&self, owner: &str, keep_id: &str) -> usize {
        let mut count = 0;
        for one in self.all() {
            let rid = text_of(&one["id"]);
            let Ok(dir) = self.result_dir(&rid) else { continue };
            if truthy(one.get("isKept")) || rid == keep_id || one.get("owner").map(text_of).unwrap_or_default() != owner || job_running(&dir) {
                continue;
            }
            let _ = std::fs::remove_dir_all(&dir);
            count += 1;
        }
        count
    }

    /// work(job) run beside the call: what it answers written into the result with its end. A failure is the state
    /// of the result (failed, with why), never an error of the caller
    pub fn job_start(&self, rid: &str, work: Box<dyn FnOnce(&mut Job) -> Result<Map<String, Value>> + Send>, is_wait: bool) -> Result<Value> {
        let dir = self.result_dir(rid)?;
        let cancel = Arc::new(AtomicBool::new(false));
        if let Ok(mut by) = job_by_dir().lock() {
            by.insert(dir.clone(), Arc::clone(&cancel));
        }
        let mut job = Job { store: self.clone(), id: rid.to_string(), cancel, row_set: Vec::new(), said_at: None };
        let store = self.clone();
        let rid_own = rid.to_string();
        let run = move || {
            let answer = work(&mut job);
            job.flush();
            let mut patch: Vec<(String, Value)> = match answer {
                Ok(said) => {
                    let mut list: Vec<(String, Value)> = said.into_iter().collect();
                    list.push(("state".into(), json!("done")));
                    list
                }
                Err(error) if error.message == CANCELLED => vec![("state".into(), json!("cancelled"))],
                Err(error) => vec![("state".into(), json!("failed")), ("error".into(), json!(error.message))],
            };
            if let Ok(mut by) = job_by_dir().lock() {
                by.remove(&dir);
            }
            patch.push(("timeEnd".into(), json!(time_now())));
            patch.push(("progress".into(), Value::Null));
            let said: Vec<(&str, Value)> = patch.iter().map(|(key, value)| (key.as_str(), value.clone())).collect();
            let _ = store.patch(&rid_own, &said);
        };
        let thread = std::thread::Builder::new().name(format!("plugin-result-{rid}")).spawn(run).map_err(|error| invalid(format!("the run could not be started: {error}")))?;
        if is_wait {
            let _ = thread.join();
        }
        self.get(rid)
    }

    pub fn job_cancel(&self, rid: &str) -> Result<Value> {
        let dir = self.result_dir(rid)?;
        let found = job_by_dir().lock().ok().and_then(|by| by.get(&dir).cloned());
        let Some(cancel) = found else { return Err(invalid("it is not running")) };
        cancel.store(true, Ordering::SeqCst);
        self.get(rid)
    }
}

// ---------- the graph of the host

/// what a plugin holds, as nodes of the graph of its host
fn plugin_held_graph(store: &Store, instance: &PluginInstance) -> Result<(String, Vec<Value>, Vec<Value>)> {
    match instance.plugin_id().as_str() {
        "query" => crate::plugin_query::query_graph(store, instance),
        "table-compare" => crate::plugin_compare::compare_graph(store, instance),
        _ => Ok((String::new(), Vec::new(), Vec::new())),
    }
}

pub fn plugin_graph(store: &Store, host: &str) -> Result<(Vec<Value>, Vec<Value>)> {
    let host = host_checked(&store.project, host)?;
    let found = instance_list(&store.project, host.id)?;
    let count = found.len();
    let mut node_list = vec![json!({ "path": host.plugin_root, "parent": host.root, "kind": "plugin-list", "label": "Plugins", "text": format!("{count} plugin{}", if count == 1 { "" } else { "s" }), "isCollection": true })];
    let mut edge_list = Vec::new();
    for instance in &found {
        let plugin = instance.plugin();
        // what a plugin says of itself never keeps the rest of the tool from being drawn
        let (text, held_node, held_edge) = match plugin {
            None => ("not of this build".to_string(), Vec::new(), Vec::new()),
            Some(_) => match plugin_held_graph(store, instance) {
                Ok(found) => found,
                Err(error) => (format!("not read: {}", error.message), Vec::new(), Vec::new()),
            },
        };
        let mut node = json!({
            "path": instance.app_path(), "parent": host.plugin_root, "kind": plugin.map(|one| format!("plugin.{}", one.id)).unwrap_or_else(|| "plugin".into()),
            "label": instance.name(), "text": text, "plugin": instance.plugin_id(), "instance": instance.id,
        });
        match plugin {
            Some(plugin) => node["icon"] = json!(plugin.icon),
            None => node["status"] = json!("warning"),
        }
        node_list.push(node);
        node_list.extend(held_node);
        edge_list.extend(held_edge);
    }
    Ok((node_list, edge_list))
}

/// {root}/plugin/{instance} and below it: a thing of a plugin given another name, by its path
pub fn plugin_rename(store: &Store, path: &str, name: &str) -> Result<()> {
    let said = format!("/{}", path.split('/').filter(|one| !one.is_empty()).collect::<Vec<_>>().join("/"));
    let Some(host) = host_of_path(&said) else { return Err(invalid(format!("nothing at {path} can be renamed"))) };
    let rest: Vec<String> = said.strip_prefix(host.plugin_root).map(|rest| rest.split('/').filter(|one| !one.is_empty()).map(str::to_string).collect()).unwrap_or_default();
    if rest.is_empty() {
        return Err(invalid(format!("nothing at {path} can be renamed")));
    }
    let instance = instance_get(&store.project, host.id, &rest[0], "")?;
    if rest.len() == 1 {
        return Err(invalid("a plugin keeps its name"));
    }
    match instance.plugin_id().as_str() {
        "query" => crate::plugin_query::query_rename(&instance, &rest[1..], name),
        "table-compare" => crate::plugin_compare::compare_rename(&instance, &rest[1..], name),
        _ => Err(invalid(format!("nothing at {path} can be renamed"))),
    }
}

// ---------- the things of a plugin a person makes and names

/// the folder of the things a plugin keeps
pub fn item_folder(instance: &PluginInstance) -> Option<YamlFolder> {
    match instance.plugin_id().as_str() {
        "query" => Some(crate::plugin_query::query_folder(instance)),
        "table-compare" => Some(crate::plugin_compare::comparison_folder(instance)),
        _ => None,
    }
}

fn item_kind_of<'a>(instance: &PluginInstance, what: &str) -> Result<&'static ItemKind> {
    let plugin = instance.plugin();
    match plugin.map(|one| &one.item).filter(|kind| kind.what == what) {
        Some(kind) => Ok(kind),
        None => {
            let said = plugin.map(|one| one.item.what).unwrap_or("nothing");
            let who = if instance.plugin_id().is_empty() { instance.id.clone() } else { instance.plugin_id() };
            Err(not_found(format!("the plugin {who} keeps no {} a person hands on: it keeps {said}", if what.is_empty() { "thing" } else { what })))
        }
    }
}

pub fn item_path(instance: &PluginInstance, what: &str, rid: &str) -> String {
    format!("{}/{what}/{rid}", instance.app_path())
}

fn item_summary(instance: &PluginInstance, data: &Value) -> (String, Vec<Value>) {
    match instance.plugin_id().as_str() {
        "query" => (crate::plugin_query::query_item_summary(data), crate::plugin_query::query_item_need(data)),
        "table-compare" => (crate::plugin_compare::comparison_item_summary(data), crate::plugin_compare::comparison_item_need(data)),
        _ => (String::new(), Vec::new()),
    }
}

/// every thing the plugin keeps, each in the order it was made
pub fn item_list(instance: &PluginInstance) -> Vec<Value> {
    let (Some(plugin), Some(folder)) = (instance.plugin(), item_folder(instance)) else { return Vec::new() };
    let kind = &plugin.item;
    folder
        .all()
        .into_iter()
        .map(|data| {
            let id = text_of(&data["id"]);
            let mut out = json!({
                "what": kind.what, "label": kind.label, "id": id, "name": data.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)),
                "path": item_path(instance, kind.what, &id), "timeCreated": data.get("timeCreated").cloned().unwrap_or(Value::Null), "timeUpdated": data.get("timeUpdated").cloned().unwrap_or(Value::Null),
            });
            if let Some(problem) = data.get("problem") {
                out["problem"] = problem.clone();
                return out;
            }
            let (summary, need) = item_summary(instance, &data);
            out["summary"] = json!(summary);
            out["needList"] = Value::Array(need);
            out
        })
        .collect()
}

/// one thing as its file says it: what a file of it carries. One whose file is not read is refused
pub fn item_take(instance: &PluginInstance, what: &str, rid: &str) -> Result<Value> {
    item_kind_of(instance, what)?;
    let folder = item_folder(instance).ok_or_else(|| not_found(format!("the plugin {} keeps nothing", instance.plugin_id())))?;
    let data = folder.get(rid)?;
    if let Some(problem) = data.get("problem") {
        let name = data.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| rid.to_string());
        return Err(invalid(format!("{name}: {}. Put it right or leave it out", text_of(problem))));
    }
    Ok(data)
}

fn item_body(data: &Value) -> Map<String, Value> {
    data.as_object().into_iter().flatten().filter(|(key, _)| !ENVELOPE_KEY_LIST.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect()
}

/// what a thing read from a file is to the instance: { state: new | same | differs, nameHere? }
pub fn item_state(instance: &PluginInstance, what: &str, data: &Value) -> Result<Value> {
    item_kind_of(instance, what)?;
    let folder = item_folder(instance).ok_or_else(|| not_found("no folder"))?;
    let Some(here) = folder.find(&data.get("id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()) else { return Ok(json!({ "state": "new" })) };
    let checked = (folder.check)(&Store::open(instance.project.clone())?, data);
    let is_same = here.get("problem").is_none() && checked.is_ok_and(|checked| item_body(&here) == item_body(&checked));
    Ok(json!({ "state": if is_same { "same" } else { "differs" }, "nameHere": here.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| here["id"].clone()) }))
}

/// a thing read from a file written into the instance: { what, id, name, state, path, idBefore? }
pub fn item_put(instance: &PluginInstance, what: &str, data: &Value, name: &str, on_conflict: &str) -> Result<Value> {
    if !CONFLICT_LIST.contains(&on_conflict) {
        return Err(invalid(format!("a thing already here is taken as one of {}", CONFLICT_LIST.join(", "))));
    }
    if !data.is_object() || !truthy(data.get("id")) {
        return Err(invalid("a thing of a plugin read from a file says its id"));
    }
    item_kind_of(instance, what)?;
    let mut folder = item_folder(instance).ok_or_else(|| not_found("no folder"))?;
    let mut body = data.clone();
    if !name.is_empty() {
        body["name"] = json!(name);
    }
    let before = text_of(&body["id"]);
    let said = |written: &Value, state: &str| {
        let id = text_of(&written["id"]);
        let mut out = json!({ "what": what, "id": id, "name": written.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)), "state": state, "path": item_path(instance, what, &id) });
        if id != before {
            out["idBefore"] = json!(before);
        }
        out
    };
    let stamped = |mut body: Value| {
        if !truthy(body.get("timeUpdated")) {
            body["timeUpdated"] = json!(time_now());
        }
        body
    };
    let Some(here) = folder.find(&before) else { return Ok(said(&folder.write(&stamped(body))?, "added")) };
    let checked = (folder.check)(&Store::open(instance.project.clone())?, &body)?;
    if here.get("problem").is_none() && item_body(&here) == item_body(&checked) {
        return Ok(said(&here, "same"));
    }
    if on_conflict == "skip" {
        return Ok(said(&here, "skipped"));
    }
    if on_conflict == "replace" {
        return Ok(said(&folder.write(&stamped(body))?, "replaced"));
    }
    let now = time_now();
    body["id"] = json!(id_new());
    body["timeCreated"] = json!(now);
    body["timeUpdated"] = json!(now);
    Ok(said(&folder.write(&body)?, "copied"))
}

pub fn item_remove(instance: &PluginInstance, what: &str, rid: &str) -> Result<Value> {
    item_kind_of(instance, what)?;
    match instance.plugin_id().as_str() {
        "query" => crate::plugin_query::query_remove(instance, rid),
        "table-compare" => crate::plugin_compare::comparison_remove(instance, rid),
        _ => Err(not_found(format!("no {what} {rid}"))),
    }
}

/// every thing of every instance the host holds
pub fn host_item_list(project: &Project, host: &str) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for instance in instance_list(project, host)? {
        if instance.plugin().is_none() {
            continue;
        }
        for one in item_list(&instance) {
            let mut said = json!({ "plugin": instance.plugin_id(), "instance": instance.id, "instanceName": instance.name() });
            for (key, value) in one.as_object().into_iter().flatten() {
                said[key.as_str()] = value.clone();
            }
            out.push(said);
        }
    }
    Ok(out)
}

/// the instance of a plugin a file of one of its things is taken into, of the host named
pub fn instance_of_plugin(project: &Project, host: &str, plugin_id: &str) -> Result<PluginInstance> {
    instance_list(project, host)?.into_iter().find(|one| one.plugin_id() == plugin_id).ok_or_else(|| not_found(format!("this tool holds no instance of the plugin {plugin_id}")))
}

/// how a person names the kind of a thing of a plugin
pub fn kind_label(kind: &str) -> String {
    let (plugin, what) = kind.rsplit_once('.').unwrap_or(("", kind));
    plugin_find(plugin).map(|one| &one.item).filter(|item| item.what == what).map(|item| item.label.to_string()).unwrap_or_else(|| what.to_string())
}

// ---------- the apis

fn project_of_ctx(ctx: &ApiContext) -> Result<Project> {
    project_of(ctx.project_root.as_deref())
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 8] = [
        ApiEntry {
            name: "plugin/list",
            description: "the plugins a tool holds: those it offers (each with its words and what it asks of its host) and its instances, each a folder of its own",
            is_project: true,
            param_list: const { &[need("host")] },
            is_open: false,
            call: api_list,
        },
        ApiEntry {
            name: "plugin/instance/create",
            description: "another instance of a plugin, in a tool holding several of one: a folder of its own, working apart from every other",
            is_project: true,
            param_list: const { &[need("host"), need("plugin"), may("name")] },
            is_open: false,
            call: api_instance_create,
        },
        ApiEntry {
            name: "plugin/instance/rename",
            description: "an instance given another name (a tool holding one instance of each plugin names none)",
            is_project: true,
            param_list: const { &[need("host"), need("instance"), need("name")] },
            is_open: false,
            call: api_instance_rename,
        },
        ApiEntry {
            name: "plugin/instance/remove",
            description: "an instance removed: its folder, whole, with everything the plugin kept in it. Nothing outside it is touched",
            is_project: true,
            param_list: const { &[need("host"), need("instance")] },
            is_open: false,
            call: api_instance_remove,
        },
        ApiEntry {
            name: "plugin/resource/list",
            description: "what a tool has of a type (database), for a plugin to name: each with its id and its name",
            is_project: true,
            param_list: const { &[need("host"), may("type")] },
            is_open: false,
            call: api_resource_list,
        },
        ApiEntry {
            name: "plugin/resource/resolve",
            description: "references a plugin keeps ({ type, id, name }) held against what the tool has now: each found, or not found and said",
            is_project: true,
            param_list: const { &[need("host"), may("refList")] },
            is_open: false,
            call: api_resource_resolve,
        },
        ApiEntry {
            name: "plugin/item/list",
            description: "the things of the plugins of a tool a person makes, names and hands on as files (a query, a comparison): every one of every instance, each with what it names of the tool",
            is_project: true,
            param_list: const { &[need("host")] },
            is_open: false,
            call: api_item_list,
        },
        ApiEntry {
            name: "plugin/item/remove",
            description: "a thing of a plugin removed (a query, a comparison), with what its plugin says goes with it: the result of its last run nobody kept",
            is_project: true,
            param_list: const { &[need("host"), need("instance"), need("what"), need("id")] },
            is_open: false,
            call: api_item_remove,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of_ctx(ctx)?;
    let host = text_param(param, "host")?;
    let found = host_checked(&project, &host)?;
    let plugin_list: Vec<Value> = HOST_PLUGIN_LIST.iter().filter_map(|one| plugin_find(one)).map(plugin_describe).collect();
    let instance_list: Vec<Value> = instance_list(&project, &host)?.iter().map(PluginInstance::describe).collect();
    Ok(json!({ "host": host_describe(found), "pluginList": plugin_list, "instanceList": instance_list }))
}

fn api_instance_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of_ctx(ctx)?;
    let host = host_checked(&project, &text_param(param, "host")?)?;
    let plugin = text_param(param, "plugin")?;
    let found = plugin_find(&plugin).ok_or_else(|| not_found(format!("no plugin {plugin}: this build has query, table-compare")))?;
    if !HOST_PLUGIN_LIST.contains(&found.id) {
        return Err(invalid(format!("{} does not offer the plugin {}", host.id, found.id)));
    }
    Err(refused(format!("{} holds one instance of each plugin: it is there already", host.id)))
}

fn api_instance_rename(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = Store::open(project_of_ctx(ctx)?)?;
    let host = text_param(param, "host")?;
    let found = host_checked(&store.project, &host)?;
    let instance = text_param(param, "instance")?;
    plugin_rename(&store, &format!("{}/{instance}", found.plugin_root), &text_param(param, "name")?)?;
    Ok(instance_get(&store.project, &host, &instance, "")?.describe())
}

fn api_instance_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of_ctx(ctx)?;
    let instance = instance_get(&project, &text_param(param, "host")?, &text_param(param, "instance")?, "")?;
    write_guard()?;
    if instance.dir.is_dir() {
        std::fs::remove_dir_all(&instance.dir).map_err(|error| dmt_core::fileio::disk_error(&instance.dir, error))?;
    }
    Ok(json!({ "id": instance.id, "plugin": instance.plugin_id() }))
}

fn api_resource_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = Store::open(project_of_ctx(ctx)?)?;
    host_checked(&store.project, &text_param(param, "host")?)?;
    let resource_type = param_of(param, "type").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| TYPE_DATABASE.into());
    Ok(json!({ "type": resource_type, "resourceList": resource_list(&store, &resource_type)? }))
}

fn api_resource_resolve(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = Store::open(project_of_ctx(ctx)?)?;
    host_checked(&store.project, &text_param(param, "host")?)?;
    let mut out = Vec::new();
    for reference in param_of(param, "refList").and_then(Value::as_array).into_iter().flatten() {
        let checked = ref_check(Some(reference), "a reference")?;
        out.push(resource_resolve(&store, checked.as_ref()).unwrap_or(Value::Null));
    }
    Ok(json!({ "resourceList": out }))
}

fn api_item_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of_ctx(ctx)?;
    let host = text_param(param, "host")?;
    host_checked(&project, &host)?;
    Ok(json!({ "itemList": host_item_list(&project, &host)? }))
}

fn api_item_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of_ctx(ctx)?;
    let instance = instance_get(&project, &text_param(param, "host")?, &text_param(param, "instance")?, "")?;
    item_remove(&instance, &text_param(param, "what")?, &text_param(param, "id")?)
}
