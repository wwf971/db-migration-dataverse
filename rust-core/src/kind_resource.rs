//! A resource of a kind, as the framework asks it (doc/dmt_core_resource.md#one-api; python's `dmt/kind/kind_resource.py`,
//! `core_connection.py`, `core_activity.py`, answer for answer): what it holds, what was done on it, what it wrote for
//! people. Each kind keeps its own data its own way and answers the same questions.
//!
//! ```text
//! Resource                       what a kind gives: one resource of it (asked with the store of the workspace)
//! kind_implement(id, list, open) the code of a kind of the core, given by the crate that keeps it (the database:
//!                                rust-migration)
//! code_of(kind)                  the code of a kind here: of the core as given, of a plugin its files (a plugin's
//!                                folder is the framework's formats, whichever program wrote it); None: none here
//! resource_list(store, kind?)    the resources there are: [{ kind, id, name }]
//! resource_open(store, ref)      one of them
//! item_ref_of(resource, record, part, version)   an item named
//! item_load(store, resource, type, data, name, file)   an item loaded from a file: checked here, then held
//! item_copy(store, resource, type, data, name, from)   an item another resource holds, copied in: the same
//! action_run(store, resource, action, param, input)    an action run: what it takes resolved here, then handed over
//! export_run(store, resource, export, item, param, input)   a special export written, the same way
//! activity_execution_list(…)     what was done on a resource of the core: the requests of Activity sent to it
//! ```
//!
//! A plugin is read from its folder here, and whatever its code does (an item held, an action run, a special export
//! written, an item or an execution removed or renamed) is asked of its host (kind_host.rs): python's code, run by
//! python, handed what it takes.

use std::path::PathBuf;
use std::sync::Mutex;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found, refused};
use dmt_base::value::{text_at, text_of, truthy};

use crate::fileio::yaml_read;
use crate::kind::{SEGMENT, item_list as instance_item_list};
use crate::resource::Store;

pub trait Resource {
    /// { kind, id, name }: how it is named everywhere
    fn reference(&self) -> Value;
    fn name(&self) -> String {
        text_at(&self.reference(), "name").to_string()
    }
    fn item_list(&self, _store: &Store, _type_ref: Option<&str>) -> Result<Vec<Value>> {
        Ok(Vec::new())
    }
    fn item_find(&self, store: &Store, item_id: &str) -> Result<Option<Value>> {
        Ok(self.item_list(store, None)?.into_iter().find(|one| text_at(one, "id") == item_id))
    }
    fn item_read(&self, _store: &Store, item_id: &str, _version: &str) -> Result<Value> {
        Err(not_found(format!("{} holds no item {item_id}", self.name())))
    }
    /// the versions of an item kept in versions, the newest first: [{ version, time, isHead, … }]
    fn item_version_list(&self, _store: &Store, _item_id: &str) -> Vec<Value> {
        Vec::new()
    }
    fn item_version_has(&self, store: &Store, item_id: &str, version: &str) -> bool {
        self.item_version_list(store, item_id).iter().any(|one| text_at(one, "version") == version)
    }
    fn execution_list(&self, _store: &Store) -> Result<Vec<Value>> {
        Ok(Vec::new())
    }
    fn execution_find(&self, store: &Store, execution_id: &str) -> Result<Option<Value>> {
        Ok(self.execution_list(store)?.into_iter().find(|one| text_at(one, "id") == execution_id))
    }
    fn export_record_list(&self, _store: &Store) -> Result<Vec<Value>> {
        Ok(Vec::new())
    }
    /// the label of its kind, as the refusals say it
    fn kind_label(&self) -> String {
        let kind_id = text_of(&self.reference()["kind"]);
        crate::kind_declare::kind_set().ok().and_then(|set| set.find(&kind_id).map(|kind| text_at(kind, "label").to_string())).unwrap_or(kind_id)
    }
    /// an item held as it is given (checked already): its record
    fn item_hold(&self, _store: &Store, _type_ref: &str, _data: &Value, _name: &str, _origin: &Value) -> Result<Value> {
        Err(refused(format!("{} holds no item made this way", self.kind_label())))
    }
    /// an item removed: its id
    fn item_remove(&self, _store: &Store, _item_id: &str) -> Result<String> {
        Err(refused(format!("nothing is removed from {} this way", self.kind_label())))
    }
    fn item_rename(&self, _store: &Store, _item_id: &str, _name: &str) -> Result<Value> {
        Err(refused(format!("nothing is renamed in {} this way", self.kind_label())))
    }
    /// an execution removed: its id. The items it gave stay, and say their origin is gone
    fn execution_remove(&self, _store: &Store, execution_id: &str) -> Result<String> {
        Err(not_found(format!("{} keeps no execution {execution_id}", self.name())))
    }
    fn action_code_has(&self, _store: &Store, _action_id: &str) -> Result<bool> {
        Ok(false)
    }
    fn export_code_has(&self, _store: &Store, _export_id: &str) -> Result<bool> {
        Ok(false)
    }
    /// an action run on what it was handed (taken: [(name, { ref, record, data } or a list of them)]; said: what the
    /// execution names of it): its execution, or { answer } of an action not recorded
    fn action_run_taken(&self, _store: &Store, action: &Value, _param: &Value, _taken: &[(String, Value)], _said: &[Value]) -> Result<Value> {
        Err(refused(format!("{} of {} has no code in this program", text_at(action, "label"), self.kind_label())))
    }
    /// a special export written on what it was handed: { fileName, mediaType, record, summary? } and its bytes
    fn export_run_taken(&self, _store: &Store, export: &Value, _param: &Value, _item: &Value, _taken: &[(String, Value)], _said: &[Value]) -> Result<(Value, Vec<u8>)> {
        Err(refused(format!("{} of {} has no code in this program", text_at(export, "label"), self.kind_label())))
    }
}

/// the kind of a resource, as declared
fn kind_of(resource: &dyn Resource) -> Result<(std::sync::Arc<crate::kind_declare::KindSet>, Value)> {
    let kinds = crate::kind_declare::kind_set()?;
    let kind = kinds.get(&text_of(&resource.reference()["kind"]))?.clone();
    Ok((kinds, kind))
}

/// an item loaded from a file into a resource: checked against its type here, then held saying the file
pub fn item_load(store: &Store, resource: &dyn Resource, type_ref: &str, data: &Value, name: &str, file: &Value) -> Result<Value> {
    item_taken_in(store, resource, type_ref, data, name, json!({ "by": "file", "file": file }), "the file")
}

/// an item another resource holds, copied in (localized): held saying what it was copied from, and kept when that is
/// removed. A kind keeps a copy of what it loads from a file
pub fn item_copy(store: &Store, resource: &dyn Resource, type_ref: &str, data: &Value, name: &str, from: &Value) -> Result<Value> {
    let kinds = crate::kind_declare::kind_set()?;
    let mut data = data.clone();
    if let Some(base) = kinds.types.base_of(type_ref).filter(|base| text_at(base, "form") == "data") {
        if data.is_object() && kinds.types.type_of(&data).is_none() {
            // a part taken out of a larger item says nothing of its type (the type holding it does): an item of its own says it
            let mut said = Map::new();
            said.insert("format".into(), base["ref"].clone());
            said.extend(data.as_object().cloned().unwrap_or_default());
            data = Value::Object(said);
        }
    }
    let what = if name.is_empty() { "it" } else { name };
    item_taken_in(store, resource, type_ref, &data, name, json!({ "by": "copy", "from": from }), what)
}

fn item_taken_in(store: &Store, resource: &dyn Resource, type_ref: &str, data: &Value, name: &str, origin: Value, what: &str) -> Result<Value> {
    let (kinds, kind) = kind_of(resource)?;
    let label = text_at(&kind, "label");
    let hold = kinds.hold_of(&kind, type_ref).filter(|hold| truthy(hold.get("isLoadable")));
    let Some(hold) = hold else {
        let loadable: Vec<&str> = kind["holdList"].as_array().into_iter().flatten().filter(|each| truthy(each.get("isLoadable"))).map(|each| text_at(each, "type")).collect();
        let loadable = if loadable.is_empty() { "nothing".to_string() } else { loadable.join(", ") };
        return Err(invalid(if text_at(&origin, "by") == "file" {
            format!("{label} loads no {type_ref}: it loads {loadable}")
        } else {
            format!("{label} keeps no copy of {type_ref}: it keeps copies of {loadable}")
        }));
    };
    let problem_list = kinds.types.check(data, Some(type_ref));
    if let Some(first) = problem_list.first() {
        let at = Some(text_at(first, "at")).filter(|at| !at.is_empty()).unwrap_or("it");
        let more = if problem_list.len() > 1 { format!(" (and {} more)", problem_list.len() - 1) } else { String::new() };
        return Err(invalid(format!("{what} holds no {}: {at}: {}{more}", text_at(hold, "label").to_lowercase(), text_at(first, "message"))));
    }
    resource.item_hold(store, type_ref, data, name, &origin)
}

/// what was handed over to an action or a special export, by the names it declares: [(name, { ref, record, data } or
/// a list of them)]
pub type Taken = Vec<(String, Value)>;

/// what an action or a special export takes, found by what was given for it (input: { name: reference }): taken
/// [(name, { ref, record, data } or a list)], said [{ name, ref }]
fn input_take(store: &Store, declared_list: &[Value], given: Option<&Value>, what: &str) -> Result<(Taken, Vec<Value>)> {
    let empty = Map::new();
    let given = match given.filter(|one| !one.is_null()) {
        None => &empty,
        Some(Value::Object(map)) => map,
        Some(_) => return Err(invalid(format!("{what} is given its input as {{ name: reference of an item }}"))),
    };
    let name_list: Vec<&str> = declared_list.iter().map(|put| text_at(put, "name")).collect();
    let unknown: Vec<&str> = given.keys().map(String::as_str).filter(|name| !name_list.contains(name)).collect();
    if !unknown.is_empty() {
        return Err(invalid(format!("{what} takes no {}: it takes {}", unknown.join(", "), if name_list.is_empty() { "nothing".to_string() } else { name_list.join(", ") })));
    }
    let mut taken: Taken = Vec::new();
    let mut said: Vec<Value> = Vec::new();
    for put in declared_list {
        let name = text_at(put, "name");
        let type_ref = text_at(put, "type");
        let said_ref = given.get(name).unwrap_or(&Value::Null);
        let is_empty = said_ref.is_null() || said_ref.as_str() == Some("") || said_ref.as_array().is_some_and(Vec::is_empty);
        if is_empty {
            if !truthy(put.get("isOptional")) {
                return Err(invalid(format!("{what} needs {}: {type_ref}", text_at(put, "label"))));
            }
            continue;
        }
        if truthy(put.get("isMany")) {
            let one_list: Vec<&Value> = match said_ref {
                Value::Array(list) => list.iter().collect(),
                one => vec![one],
            };
            let mut each_list = Vec::new();
            for one in one_list {
                let each = crate::kind_find::input_resolve(store, one, type_ref)?;
                said.push(json!({ "name": name, "ref": each["ref"] }));
                each_list.push(each);
            }
            taken.push((name.to_string(), Value::Array(each_list)));
        } else {
            if let Value::Array(list) = said_ref {
                return Err(invalid(format!("{what} takes one {}: {} were given", text_at(put, "label"), list.len())));
            }
            let each = crate::kind_find::input_resolve(store, said_ref, type_ref)?;
            said.push(json!({ "name": name, "ref": each["ref"] }));
            taken.push((name.to_string(), each));
        }
    }
    Ok((taken, said))
}

/// an action run on what is found for it: its parameters checked, what it takes resolved here, then handed over
pub fn action_run(store: &Store, resource: &dyn Resource, action_id: &str, param: Option<&Value>, input: Option<&Value>) -> Result<Value> {
    let (kinds, kind) = kind_of(resource)?;
    let action = kinds.action_of(&kind, action_id)?;
    let what = format!("{} of {}", text_at(action, "label"), text_at(&kind, "label"));
    let param = crate::kind_declare::param_checked(&action["paramSchema"], param, &what)?;
    if !resource.action_code_has(store, action_id)? {
        return Err(refused(format!("{what} has no code in this program")));
    }
    let (taken, said) = input_take(store, action["inputList"].as_array().map(Vec::as_slice).unwrap_or_default(), input, &what)?;
    resource.action_run_taken(store, action, &param, &taken, &said)
}

/// a special export written: what it is an export of and what else it is told resolved here, then handed over. Never
/// held: { fileName, mediaType, record, summary? } and its bytes
pub fn export_run(store: &Store, resource: &dyn Resource, export_id: &str, item_ref: &Value, param: Option<&Value>, input: Option<&Value>) -> Result<(Value, Vec<u8>)> {
    let (kinds, kind) = kind_of(resource)?;
    let export = kinds.export_of(&kind, export_id)?;
    let what = format!("{} of {}", text_at(export, "label"), text_at(&kind, "label"));
    let param = crate::kind_declare::param_checked(&export["paramSchema"], param, &what)?;
    if !resource.export_code_has(store, export_id)? {
        return Err(refused(format!("{what} has no code in this program")));
    }
    let item = crate::kind_find::input_resolve(store, item_ref, text_at(export, "of"))?;
    let (taken, said) = input_take(store, export["inputList"].as_array().map(Vec::as_slice).unwrap_or_default(), input, &what)?;
    resource.export_run_taken(store, export, &param, &item, &taken, &said)
}

/// what was handed over, as the host of a plugin takes it: [{ name, ref, record, data }]
fn handed_of(taken: &[(String, Value)]) -> Value {
    let mut out = Vec::new();
    for (name, each) in taken {
        let one_list: Vec<&Value> = match each {
            Value::Array(list) => list.iter().collect(),
            one => vec![one],
        };
        for one in one_list {
            out.push(json!({ "name": name, "ref": one["ref"], "record": one["record"], "data": one["data"] }));
        }
    }
    Value::Array(out)
}

pub type ListFn = fn(&Store, &Value) -> Result<Vec<Value>>;
pub type OpenFn = fn(&Store, &Value, &str) -> Result<Box<dyn Resource>>;

#[derive(Clone, Copy)]
pub struct KindCode {
    pub list: ListFn,
    pub open: OpenFn,
}

fn code_by_kind() -> &'static Mutex<Vec<(String, KindCode)>> {
    static BY: Mutex<Vec<(String, KindCode)>> = Mutex::new(Vec::new());
    &BY
}

/// the code of a kind of the core, given once by the crate keeping it
pub fn kind_implement(kind_id: &str, list: ListFn, open: OpenFn) {
    let mut by = code_by_kind().lock().unwrap_or_else(|poison| poison.into_inner());
    by.retain(|(id, _)| id != kind_id);
    by.push((kind_id.to_string(), KindCode { list, open }));
}

/// whether a plugin is run through its host (python's kind_is_hosted): it names a host of another language and has no
/// code in python, or the program is told so (DMT_KIND_HOSTED: ids between commas)
pub fn kind_is_hosted(kind: &Value) -> bool {
    if !truthy(kind.get("isPlugin")) {
        return false;
    }
    let hosted = std::env::var("DMT_KIND_HOSTED").unwrap_or_default();
    if hosted.split(',').map(str::trim).any(|one| !one.is_empty() && one == text_at(kind, "id")) {
        return true;
    }
    let implement = kind.get("implement").and_then(Value::as_object);
    implement.is_some_and(|said| !said.contains_key("python") && said.values().any(|how| truthy(how.get("host"))))
}

/// the code of a kind here, or why there is none (python's resource_class_of: Err of a plugin whose code does not load)
pub fn code_of(kind: &Value) -> std::result::Result<Option<KindCode>, String> {
    if !truthy(kind.get("isPlugin")) {
        let by = code_by_kind().lock().unwrap_or_else(|poison| poison.into_inner());
        return Ok(by.iter().find(|(id, _)| id == text_at(kind, "id")).map(|(_, code)| *code));
    }
    let plugin = KindCode { list: plugin_list, open: plugin_open };
    if kind_is_hosted(kind) {
        return Ok(Some(plugin));
    }
    let Some(python) = kind.get("implement").and_then(|one| one.get("python")).filter(|one| truthy(one.get("module"))) else { return Ok(None) };
    let module = text_at(python, "module");
    let folder = PathBuf::from(text_at(kind, "dir")).join(Some(text_at(python, "path")).filter(|path| !path.is_empty()).unwrap_or("python"));
    if folder.join(format!("{module}.py")).is_file() || folder.join(module).join("__init__.py").is_file() {
        Ok(Some(plugin))
    } else {
        Err(format!("ModuleNotFoundError: No module named '{module}'"))
    }
}

/// the resources there are, of a kind or of every kind: [{ kind, id, name }]
pub fn resource_list(store: &Store, kind_id: Option<&str>) -> Result<Vec<Value>> {
    let kinds = crate::kind_declare::kind_set()?;
    let kind_list: Vec<&Value> = match kind_id {
        Some(said) => vec![kinds.get(said)?],
        None => kinds.list(),
    };
    let mut out = Vec::new();
    for kind in kind_list {
        if let Ok(Some(code)) = code_of(kind) {
            out.extend((code.list)(store, kind)?);
        }
    }
    Ok(out)
}

pub fn resource_open(store: &Store, said: &Value) -> Result<Box<dyn Resource>> {
    if !said.is_object() || !truthy(said.get("kind")) {
        return Err(dmt_base::error::invalid("a resource is named { kind, id }"));
    }
    let kinds = crate::kind_declare::kind_set()?;
    let kind = kinds.get(&dmt_base::value::text_of(&said["kind"]))?;
    let code = code_of(kind).map_err(|why| dmt_base::error::Error::new(-1, why))?;
    let Some(code) = code else { return Err(refused(format!("{} has no code in this program", text_at(kind, "label")))) };
    let id = said.get("id").filter(|one| truthy(Some(one))).map(dmt_base::value::text_of).unwrap_or_default();
    (code.open)(store, kind, &id)
}

/// an item named (doc/dmt_core_resource.md#references); version: of an item kept in versions, the one named (its
/// hash is then that version's, which never changes: none is written)
pub fn item_ref_of(resource: &Value, record: &Value, part: &str, version: &str) -> Value {
    let mut out = serde_json::Map::new();
    out.insert("resource".into(), json!({ "kind": resource.get("kind"), "id": resource.get("id"), "name": resource.get("name") }));
    out.insert("item".into(), record["id"].clone());
    out.insert("type".into(), record["type"].clone());
    out.insert("name".into(), json!(text_at(record, "name")));
    if !version.is_empty() {
        out.insert("version".into(), json!(version));
    } else if truthy(record.get("hash")) {
        out.insert("hash".into(), record["hash"].clone());
    }
    if !part.is_empty() {
        out.insert("part".into(), json!(part));
    }
    Value::Object(out)
}

// ---------- a plugin: everything in its folder of the workspace (python's PluginResource, kind_store.py)

struct PluginResource {
    kind: Value,
    root: PathBuf,
}

fn plugin_list(_store: &Store, kind: &Value) -> Result<Vec<Value>> {
    Ok(vec![json!({ "kind": kind["id"], "id": kind["id"], "name": kind["label"] })])
}

fn plugin_open(store: &Store, kind: &Value, id: &str) -> Result<Box<dyn Resource>> {
    let kind_id = text_at(kind, "id");
    if !id.is_empty() && id != kind_id {
        return Err(not_found(format!("{} has one instance a workspace: {kind_id}", text_at(kind, "label"))));
    }
    Ok(Box::new(PluginResource { kind: kind.clone(), root: store.project.path(&[SEGMENT, kind_id]) }))
}

/// the ids of the files of a folder ending so (not hidden), in order
fn id_file_list(folder: &std::path::Path, extension: &str) -> Vec<String> {
    let Ok(read) = std::fs::read_dir(folder) else { return Vec::new() };
    let mut out: Vec<String> = read.flatten().map(|one| one.file_name().to_string_lossy().to_string()).filter(|name| name.ends_with(extension) && !name.starts_with('.')).map(|name| name[..name.len() - extension.len()].to_string()).collect();
    out.sort();
    out
}

impl PluginResource {
    fn item_dir(&self, item_id: &str) -> Result<PathBuf> {
        Ok(self.root.join("item").join(crate::ids::slug_check(item_id, "the id of an item")?))
    }

    /// a question asked of its host
    fn host(&self, store: &Store, name: &str, param: Value) -> Result<Value> {
        crate::kind_host::host_call(store, &self.kind, name, &param)
    }

    /// a question asked of its host that writes in the workspace: the lease of this window asked first
    fn host_write(&self, store: &Store, name: &str, param: Value) -> Result<Value> {
        crate::workspace::write_guard()?;
        self.host(store, name, param)
    }

    fn code_has(&self, store: &Store, list: &str, id: &str) -> Result<bool> {
        let said = crate::kind_host::host_describe(store, &self.kind)?;
        Ok(said[list].as_array().into_iter().flatten().any(|one| one.as_str() == Some(id)))
    }
}

/// a key of what a host answered, which it always answers
fn host_key(answer: &Value, key: &str) -> Result<Value> {
    answer.get(key).cloned().ok_or_else(|| dmt_base::error::Error::new(-1, format!("KeyError: '{key}'")))
}

impl Resource for PluginResource {
    fn reference(&self) -> Value {
        json!({ "kind": self.kind["id"], "id": self.kind["id"], "name": self.kind["label"] })
    }

    fn item_list(&self, store: &Store, type_ref: Option<&str>) -> Result<Vec<Value>> {
        instance_item_list(&store.project, text_at(&self.kind, "id"), type_ref.unwrap_or(""))
    }

    fn item_find(&self, _store: &Store, item_id: &str) -> Result<Option<Value>> {
        yaml_read(&self.item_dir(item_id)?.join("item.yaml"))
    }

    fn item_read(&self, store: &Store, item_id: &str, _version: &str) -> Result<Value> {
        let Some(record) = self.item_find(store, item_id)? else { return Err(not_found(format!("no item {item_id} here"))) };
        let path = self.item_dir(item_id)?.join(text_at(&record, "dataFile"));
        let Ok(bytes) = std::fs::read(&path) else {
            let said = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).unwrap_or(item_id);
            return Err(not_found(format!("the data of {said} is not there")));
        };
        let file = text_at(&record, "dataFile");
        if file.ends_with(".json") {
            return serde_json::from_slice(&bytes).map_err(|error| dmt_base::error::invalid(format!("{}: {error}", path.display())));
        }
        Ok(Value::String(String::from_utf8_lossy(&bytes).into_owned()))
    }

    fn execution_list(&self, store: &Store) -> Result<Vec<Value>> {
        let folder = self.root.join("execution");
        let mut out = Vec::new();
        for id in id_file_list(&folder, ".yaml") {
            if let Some(one) = self.execution_find(store, &id)? {
                out.push(one);
            }
        }
        let first_time = |one: &Value| one["stateList"].as_array().and_then(|list| list.first()).map(|state| text_at(state, "time").to_string()).unwrap_or_default();
        out.sort_by(|a, b| (first_time(b), text_at(b, "id").to_string()).cmp(&(first_time(a), text_at(a, "id").to_string())));
        Ok(out)
    }

    fn execution_find(&self, _store: &Store, execution_id: &str) -> Result<Option<Value>> {
        let id = crate::ids::slug_check(execution_id, "the id of an execution")?;
        yaml_read(&self.root.join("execution").join(format!("{id}.yaml")))
    }

    fn export_record_list(&self, _store: &Store) -> Result<Vec<Value>> {
        let folder = self.root.join("export");
        let mut out = Vec::new();
        for id in id_file_list(&folder, ".yaml") {
            if let Some(one) = yaml_read(&folder.join(format!("{id}.yaml")))? {
                out.push(one);
            }
        }
        out.sort_by(|a, b| (text_at(b, "time"), text_at(b, "id")).cmp(&(text_at(a, "time"), text_at(a, "id"))));
        Ok(out)
    }

    fn item_hold(&self, store: &Store, type_ref: &str, data: &Value, name: &str, origin: &Value) -> Result<Value> {
        host_key(&self.host_write(store, "item/hold", json!({ "type": type_ref, "data": data, "name": name, "origin": origin }))?, "item")
    }

    fn item_remove(&self, store: &Store, item_id: &str) -> Result<String> {
        Ok(text_of(&host_key(&self.host_write(store, "item/remove", json!({ "item": item_id }))?, "removed")?))
    }

    fn item_rename(&self, store: &Store, item_id: &str, name: &str) -> Result<Value> {
        host_key(&self.host_write(store, "item/rename", json!({ "item": item_id, "name": name }))?, "item")
    }

    fn execution_remove(&self, store: &Store, execution_id: &str) -> Result<String> {
        Ok(text_of(&host_key(&self.host_write(store, "execution/remove", json!({ "execution": execution_id }))?, "removed")?))
    }

    fn action_code_has(&self, store: &Store, action_id: &str) -> Result<bool> {
        self.code_has(store, "actionList", action_id)
    }

    fn export_code_has(&self, store: &Store, export_id: &str) -> Result<bool> {
        self.code_has(store, "exportList", export_id)
    }

    fn action_run_taken(&self, store: &Store, action: &Value, param: &Value, taken: &[(String, Value)], _said: &[Value]) -> Result<Value> {
        // an action not recorded writes nothing
        let ask = json!({ "action": action["id"], "param": param, "inputList": handed_of(taken) });
        let answer = if truthy(action.get("isRecorded")) { self.host_write(store, "action/run", ask)? } else { self.host(store, "action/run", ask)? };
        Ok(answer.get("execution").cloned().unwrap_or(answer))
    }

    fn export_run_taken(&self, store: &Store, export: &Value, param: &Value, item: &Value, taken: &[(String, Value)], _said: &[Value]) -> Result<(Value, Vec<u8>)> {
        use base64::Engine;
        let handed = json!({ "ref": item["ref"], "record": item["record"], "data": item["data"] });
        let mut answer = self.host_write(store, "export/run", json!({ "export": export["id"], "param": param, "item": handed, "inputList": handed_of(taken) }))?;
        let text = text_of(&host_key(&answer, "base64")?);
        let data = base64::engine::general_purpose::STANDARD.decode(text.as_bytes()).map_err(|error| dmt_base::error::Error::new(-1, format!("binascii.Error: {error}")))?;
        if let Some(map) = answer.as_object_mut() {
            map.shift_remove("base64");
        }
        Ok((answer, data))
    }
}

// ---------- what was done on a resource of the core: the requests of Activity sent to it (python's core_activity.py)

/// the requests sent to a resource itself, each with its reply (None: never answered), oldest first
fn thread_list(store: &Store, path: &str, limit: usize) -> Result<Vec<(Value, Option<Value>)>> {
    let message_list: Vec<Value> = crate::message::message_list(&store.project, path, "", limit)?.into_iter().filter(|one| text_at(one, "target") == path).collect();
    let reply_of = |id: &str| message_list.iter().find(|one| text_at(one, "role") == "reply" && text_at(one, "replyTo") == id).cloned();
    Ok(message_list.iter().filter(|one| text_at(one, "role") == "request").map(|one| (one.clone(), reply_of(text_at(one, "id")))).collect())
}

pub type ItemOf = fn(&Value, &Value) -> Vec<String>;
pub type LabelOf = fn(&Value) -> String;

/// { item id: the id of the latest execution that gave it }
pub fn activity_made_by(store: &Store, path: &str, item_of: ItemOf) -> Result<Vec<(String, String)>> {
    let mut out: Vec<(String, String)> = Vec::new();
    for (request, reply) in thread_list(store, path, 2000)? {
        if let Some(reply) = reply.filter(|reply| text_at(reply, "status") != "error") {
            for item_id in item_of(&request, &reply) {
                out.retain(|(id, _)| *id != item_id);
                out.push((item_id, text_at(&request, "id").to_string()));
            }
        }
    }
    Ok(out)
}

/// the executions of a resource of the core, the newest first: each request with its reply (dmt.execution/1)
pub fn activity_execution_list(store: &Store, resource: &dyn Resource, path: &str, item_of: Option<ItemOf>, label_of: Option<LabelOf>) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for (request, reply) in thread_list(store, path, 2000)? {
        let mut state_list = vec![json!({ "state": "running", "time": text_at(&request, "time") })];
        if let Some(reply) = &reply {
            let is_failed = text_at(reply, "status") == "error";
            let mut state = json!({ "state": if is_failed { "failed" } else { "done" }, "time": text_at(reply, "time") });
            if is_failed {
                let why = reply["content"].as_array().into_iter().flatten().find(|block| text_at(block, "type") == "text").map(|block| dmt_base::value::text_of(&block["text"])).unwrap_or_default();
                state["error"] = json!(if why.is_empty() { text_at(reply, "title").to_string() } else { why });
            }
            state_list.push(state);
        }
        let mut output_list = Vec::new();
        if let (Some(reply), Some(item_of)) = (reply.as_ref().filter(|reply| text_at(reply, "status") != "error"), item_of) {
            for item_id in item_of(&request, reply) {
                if let Some(record) = resource.item_find(store, &item_id)? {
                    output_list.push(json!({ "name": "result", "ref": item_ref_of(&resource.reference(), &record, "", "") }));
                }
            }
        }
        let label = label_of.map(|label_of| label_of(&request)).filter(|said| !said.is_empty()).or_else(|| Some(text_at(&request, "title").to_string()).filter(|said| !said.is_empty())).unwrap_or_else(|| text_at(&request, "kind").to_string());
        let mut one = json!({
            "format": "dmt.execution/1", "id": request["id"], "action": text_at(&request, "kind"), "label": label, "keptBy": "activity",
            "stateList": state_list, "param": request.get("param").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})), "inputList": [], "outputList": output_list,
        });
        if let Some(title) = reply.as_ref().map(|reply| text_at(reply, "title")).filter(|title| !title.is_empty()) {
            one["summary"] = json!({ "title": title });
        }
        out.push(one);
    }
    let first_time = |one: &Value| text_at(&one["stateList"][0], "time").to_string();
    out.sort_by(|a, b| (first_time(b), text_at(b, "id").to_string()).cmp(&(first_time(a), text_at(a, "id").to_string())));
    Ok(out)
}

// ---------- a connection and a pool: no item; what was done on one is what Activity keeps (python's core_connection.py)

struct ActivityResource {
    reference: Value,
    path: String,
}

impl Resource for ActivityResource {
    fn reference(&self) -> Value {
        self.reference.clone()
    }

    fn execution_list(&self, store: &Store) -> Result<Vec<Value>> {
        activity_execution_list(store, self, &self.path, None, None)
    }

    fn execution_remove(&self, _store: &Store, _execution_id: &str) -> Result<String> {
        Err(activity_remove_refused(&self.kind_label()))
    }
}

/// an execution of a resource of the core is not removed: Activity keeps it
pub fn activity_remove_refused(kind_label: &str) -> dmt_base::error::Error {
    refused(format!("what was done on a {} is kept by Activity: it goes when the log of Activity is cleared", kind_label.to_lowercase()))
}

fn name_or_id(one: &Value) -> String {
    Some(text_at(one, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(one, "id")).to_string()
}

fn connection_list(store: &Store, kind: &Value) -> Result<Vec<Value>> {
    Ok(store.connection_list()?.iter().map(|one| json!({ "kind": kind["id"], "id": one["id"], "name": name_or_id(one) })).collect())
}

fn connection_open(store: &Store, kind: &Value, id: &str) -> Result<Box<dyn Resource>> {
    let record = store.connection_get(id)?;
    Ok(Box::new(ActivityResource { reference: json!({ "kind": kind["id"], "id": id, "name": name_or_id(&record) }), path: format!("/connection/{id}") }))
}

fn pool_list(store: &Store, kind: &Value) -> Result<Vec<Value>> {
    Ok(store.pool_list()?.iter().map(|one| json!({ "kind": kind["id"], "id": one["id"], "name": name_or_id(one) })).collect())
}

fn pool_open(store: &Store, kind: &Value, id: &str) -> Result<Box<dyn Resource>> {
    let record = store.pool_get(id)?;
    Ok(Box::new(ActivityResource { reference: json!({ "kind": kind["id"], "id": id, "name": name_or_id(&record) }), path: format!("/pool/{id}") }))
}

/// the kinds of the core this crate keeps (the database is rust-migration's)
pub fn core_implement() {
    kind_implement("connection", connection_list, connection_open);
    kind_implement("pool", pool_list, pool_open);
}
