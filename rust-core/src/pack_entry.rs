//! The entries of a pack that are no resource of Migration check input (`dmt/pack/pack_entry.py`,
//! doc/dmt_impl_pack.md#the-layout): a resource of the tools as its resource file, and a thing of a plugin as its
//! file. Every tool hands them on the same way: Migration check input carries the base resources it finds tables
//! through, the main mode every resource it writes as a file. Nothing here knows a kind by its name.
//!
//! ```text
//! entry_id(type, kind, id)        the id of an entry as a text: {type}:{kind}:{id}
//! resource_kind_list(tools)       the kinds of resource the tools take as files, in the order they are taken in
//! resource_file_build(…)          a resource written as the bytes of its resource file, under the name given
//! carried_read(data, name)        an entry of a pack that is a base resource or a thing of a plugin, read
//! resource_entry_state(…)         what a resource of a pack is to a workspace: new | same | differs, and why not
//! resource_entry_import(…)        those picked taken into a workspace
//! ```
//!
//! A tool is named by its id, or several by a list of ids (the main mode: every tool of it); None: any tool. What
//! a thing of a plugin is to a workspace, and taking it in, is its plugin's (passed on while the plugins are python's).

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{py_str, text_of, truthy};

use crate::file_import::{pack_import, pack_rank_dropped};
use crate::file_kind::{FILE_KIND, file_kind, kind_declared, resource_file_container, tool_label, tool_takes};
use crate::file_pack::{Pack, pack_build, pack_bytes_over, pack_from_bytes, pack_hash, resource_file_name, value_rekey};
use crate::resource::Store;

pub const TYPE_INPUT: &str = "input";
pub const TYPE_RESOURCE: &str = "resource";
pub const TYPE_PLUGIN: &str = "plugin";
/// a base resource is taken in before what names it: a pool names its connections and its database; a plan its
/// databases, and a scope its holder
pub const RESOURCE_ORDER: [&str; 9] = ["connection", "database", "pool", "mig-plan", "check-plan", "scope", "diagram", "mig-report", "check-report"];
pub const RESOURCE_SHOWN_ORDER: [&str; 9] = ["connection", "pool", "database", "scope", "mig-plan", "check-plan", "diagram", "mig-report", "check-report"];
/// the kinds of base resource a person puts in order (their own api: {kind}/move)
pub const RESOURCE_ORDERED_SET: [&str; 2] = ["connection", "database"];
/// a database with everything read of it is a file of many tables
const RESOURCE_ENTRY_SIZE_MAX: usize = 1024 * 1024 * 1024;
const ENTRY_SIZE_MAX: usize = 32 * 1024 * 1024;

pub fn resource_label_many(kind: &str) -> String {
    match kind {
        "connection" => "Connections",
        "pool" => "Connection pools",
        "database" => "Databases",
        "scope" => "Scopes of databases",
        "mig-plan" => "Migration plans",
        "check-plan" => "Migration check plans",
        "diagram" => "Diagrams",
        "mig-report" => "Migration execution reports",
        "check-report" => "Migration check execution reports",
        other => return file_kind(other).map(|one| one.label.to_string()).unwrap_or_else(|| other.to_string()),
    }
    .to_string()
}

pub fn entry_id(entry_type: &str, kind: &str, rid: &str) -> String {
    format!("{entry_type}:{kind}:{rid}")
}

/// whether a kind is taken by one of the tools (None: any tool)
pub fn tool_takes_any(kind: &str, tools: Option<&[String]>) -> bool {
    match tools {
        None => file_kind(kind).is_some(),
        Some(list) => list.iter().any(|tool| tool_takes(kind, tool)),
    }
}

pub fn tool_label_of(tools: Option<&[String]>) -> String {
    let said = tools.unwrap_or(&[]).iter().map(|tool| tool_label(tool).to_string()).collect::<Vec<_>>().join(" and ");
    if said.is_empty() { "This tool".into() } else { said }
}

fn order_of(kind: &str) -> usize {
    RESOURCE_ORDER.iter().position(|one| *one == kind).unwrap_or(RESOURCE_ORDER.len())
}

/// the kinds of resource the tools take as files, in the order they are taken in. is_read_only_taken: with the
/// kinds read only (a report: taken as a copy, never changed)
pub fn resource_kind_list(tools: Option<&[String]>, is_read_only_taken: bool) -> Vec<&'static str> {
    let mut out: Vec<&'static str> = FILE_KIND.iter().filter(|one| tool_takes_any(one.kind, tools) && (is_read_only_taken || !one.is_read_only)).map(|one| one.kind).collect();
    out.sort_by_key(|kind| order_of(kind));
    out
}

pub fn resource_kind_check(kind: &str, tools: Option<&[String]>, is_read_only_taken: bool) -> Result<()> {
    let taken = resource_kind_list(tools, is_read_only_taken);
    if !taken.contains(&kind) {
        return Err(invalid(format!("a {} is no resource this tool hands on as a file: it hands on {}", if kind.is_empty() { "thing" } else { kind }, taken.join(", "))));
    }
    Ok(())
}

/// { time, count, versionCount } of a name list of a database (what the entry of the workspace keeps)
pub fn name_list_summary(store: &Store, database_id: &str, kind: &str) -> Result<Value> {
    let meta = store.workspace.metadata()?.get("databaseById").and_then(|by| by.get(database_id)).and_then(|one| one.get(kind)).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let version_count = if truthy(Some(&meta)) { store.workspace.version_count(&format!("{database_id}.{kind}")) } else { 0 };
    Ok(json!({ "time": meta.get("time").cloned().unwrap_or(Value::Null), "count": meta.get("count").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0)), "versionCount": version_count }))
}

/// the resources of a base kind as their own store lists them (in the order a person gave them)
pub fn resource_record_list(store: &Store, kind: &str) -> Result<Vec<Value>> {
    match kind {
        "connection" => store.connection_list(),
        "pool" => store.pool_list(),
        "database" => {
            let mut out = Vec::new();
            for mut one in store.database_list()? {
                one["tableList"] = name_list_summary(store, &text_of(&one["id"]), "table-list")?;
                out.push(one);
            }
            Ok(out)
        }
        _ => Ok(Vec::new()),
    }
}

pub fn count_said(number: i64, word: &str) -> String {
    format!("{number} {word}{}", if number == 1 { "" } else { "s" })
}

pub fn example_mark(one: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    if truthy(one.get("isExample")) {
        out.insert("isExample".into(), json!(true));
    }
    out
}

pub fn resource_text(kind: &str, one: &Value) -> String {
    match kind {
        "connection" => one.get("method").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(),
        "pool" => count_said(one.get("connectionList").and_then(Value::as_array).map(Vec::len).unwrap_or(0) as i64, "connection"),
        "database" => {
            let listed = one.get("tableList").cloned().unwrap_or_else(|| json!({}));
            if truthy(listed.get("time")) { count_said(listed.get("count").and_then(Value::as_i64).unwrap_or(0), "table") } else { "schema not read".into() }
        }
        _ => String::new(),
    }
}

pub fn resource_need(kind: &str, one: &Value) -> Vec<String> {
    if kind != "pool" {
        // a database names its connections too, and is taken in without them: its file carries what was read of
        // it, which is all a table is found by. So they are no need of it
        return Vec::new();
    }
    let mut out = vec![entry_id(TYPE_RESOURCE, "database", &one.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default())];
    out.extend(one.get("connectionList").and_then(Value::as_array).into_iter().flatten().map(|each| entry_id(TYPE_RESOURCE, "connection", &py_str(each))));
    out
}

/// a resource pack under another name: said by the pack, by its main item, and by what the item says of itself
pub fn pack_named(pack: &Pack, name: &str) -> Pack {
    if name.is_empty() || pack.value.get("name").and_then(Value::as_str) == Some(name) {
        return pack.clone();
    }
    let mut out = pack.clone();
    out.value["name"] = json!(name);
    if let Some(main) = out.value.get_mut("itemList").and_then(Value::as_array_mut).and_then(|list| list.first_mut()) {
        main["name"] = json!(name);
        if let Some(data) = main.get_mut("data").and_then(Value::as_object_mut) {
            if data.contains_key("name") {
                data.insert("name".into(), json!(name));
            }
        }
    }
    out
}

/// a resource of the workspace as its resource file (the very file its Export writes), under the name given:
/// { kind, key, name, file, data (bytes) }
pub struct ResourceFile {
    pub kind: String,
    pub key: String,
    pub name: String,
    pub file: String,
    pub data: Vec<u8>,
}

pub fn resource_file_build(store: &Store, kind: &str, key: &str, name: &str, tools: Option<&[String]>, is_read_only_taken: bool) -> Result<ResourceFile> {
    resource_file_build_with_secret(store, kind, key, name, tools, is_read_only_taken, false)
}

/// resource_file_build, and with include_secret the secrets of a connection in its file (file_pack.rs)
pub fn resource_file_build_with_secret(store: &Store, kind: &str, key: &str, name: &str, tools: Option<&[String]>, is_read_only_taken: bool, include_secret: bool) -> Result<ResourceFile> {
    resource_file_build_in(store, kind, key, name, tools, is_read_only_taken, include_secret, None)
}

/// resource_file_build_with_secret, in the container given, else its kind's own (yaml: one file, every item inline,
/// whatever the kind: a file of its own instead of a pack, pack_yaml.rs; one carrying the files of its run is
/// refused, a YAML file holding none)
#[allow(clippy::too_many_arguments)]
pub fn resource_file_build_in(store: &Store, kind: &str, key: &str, name: &str, tools: Option<&[String]>, is_read_only_taken: bool, include_secret: bool, container: Option<&str>) -> Result<ResourceFile> {
    resource_kind_check(kind, tools, is_read_only_taken)?;
    let declared = kind_declared(kind)?;
    if store.workspace.record(key).is_none_or(|record| record.kind != kind) {
        return Err(not_found(format!("no {} {key} here", declared.label.to_lowercase())));
    }
    let pack = pack_named(&crate::file_pack::pack_build_with_secret(store, key, false, include_secret)?, name.trim());
    let container = container.unwrap_or_else(|| resource_file_container(kind));
    let name = Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.to_string());
    if container == "yaml" && !pack.file_list().is_empty() {
        return Err(invalid(format!(
            "{name} carries the files of its run ({}): a YAML file holds none. Export it in a pack, or export the report without the execution",
            pack.file_list().len()
        )));
    }
    let (data, _kept) = pack_bytes_over(&pack, container, None)?;
    Ok(ResourceFile { kind: kind.into(), key: key.into(), name, file: resource_file_name(kind, key, container), data })
}

/// An entry a pack carries that is no resource of Migration check input: a base resource (resource/{kind}/{key},
/// its pack) or a thing of a plugin (plugin/{plugin}/{what}/{id}, its data). said: { id, type, kind, key, name,
/// file, plugin?, what?, data? }
#[derive(Debug, Clone)]
pub struct Carried {
    pub said: Value,
    pub pack: Option<Pack>,
}

impl Carried {
    pub fn id(&self) -> String {
        text_of(&self.said["id"])
    }

    pub fn entry_type(&self) -> String {
        text_of(&self.said["type"])
    }

    pub fn kind(&self) -> String {
        text_of(&self.said["kind"])
    }

    pub fn key(&self) -> String {
        text_of(&self.said["key"])
    }

    pub fn name(&self) -> String {
        text_of(&self.said["name"])
    }
}

/// a base resource read from an entry of a pack (resource/{kind}/{key}.yaml|zip): refused in words when it is no
/// resource file
pub fn resource_entry_read(file: &str, data: &[u8]) -> Result<Carried> {
    let (pack, _container) = pack_from_bytes(data, file)?;
    let (kind, key) = (pack.kind(), pack.key());
    let name = Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.clone());
    Ok(Carried { said: json!({ "id": entry_id(TYPE_RESOURCE, &kind, &key), "type": TYPE_RESOURCE, "kind": kind, "key": key, "name": name, "file": file }), pack: Some(pack) })
}

pub fn plugin_entry_read(file: &str, plugin: &str, what: &str, rid: &str, value: &Value) -> Result<Carried> {
    let Some(map) = value.as_object() else { return Err(invalid("it holds no mapping of keys")) };
    let kind = format!("{plugin}.{what}");
    let mut data = map.clone();
    data.insert("id".into(), json!(rid));
    let name = map.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| rid.to_string());
    Ok(Carried {
        said: json!({ "id": entry_id(TYPE_PLUGIN, &kind, rid), "type": TYPE_PLUGIN, "kind": kind, "key": rid, "name": name, "file": file, "plugin": plugin, "what": what, "data": data }),
        pack: None,
    })
}

fn regex_of(pattern: &str) -> regex::Regex {
    regex::Regex::new(pattern).expect("a pattern of an entry")
}

/// A base resource (resource/{kind}/{key}.yaml|zip) or a thing of a plugin (plugin/{plugin}/{what}/{id}.yaml) a pack
/// carries, read: Some(Ok(entry)); Some(Err({ file, kind, id, why })) when its file is not read; None when the entry
/// is neither
pub fn carried_read(data: &[u8], name: &str) -> Option<std::result::Result<Carried, Value>> {
    static RESOURCE: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    static PLUGIN: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    let resource = RESOURCE.get_or_init(|| regex_of(r"^resource/(?P<kind>[a-z][a-z-]*)/(?P<key>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})\.(?:yaml|zip)$"));
    let plugin = PLUGIN.get_or_init(|| regex_of(r"^plugin/(?P<plugin>[a-z0-9][a-z0-9-]{0,63})/(?P<what>[a-z0-9][a-z0-9-]{0,63})/(?P<id>[a-z0-9][a-z0-9-]{0,63})\.yaml$"));
    if let Some(found) = resource.captures(name) {
        let read = if data.len() > RESOURCE_ENTRY_SIZE_MAX { Err(invalid("it is larger than a file of a resource may be")) } else { resource_entry_read(name, data) };
        return Some(read.map_err(|error| json!({ "file": name, "kind": &found["kind"], "id": &found["key"], "why": error.message })));
    }
    let found = plugin.captures(name)?;
    let read = (|| -> Result<Carried> {
        if data.len() > ENTRY_SIZE_MAX {
            return Err(invalid(format!("{name} of the pack is larger than a resource may be")));
        }
        let text = String::from_utf8(data.to_vec()).map_err(|_| invalid(format!("{name} of the pack is no UTF-8 text")))?;
        let value = crate::yaml_text::yaml_text_read(&text)?;
        plugin_entry_read(name, &found["plugin"], &found["what"], &found["id"], &value)
    })();
    Some(read.map_err(|error| json!({ "file": name, "kind": format!("{}.{}", &found["plugin"], &found["what"]), "id": &found["id"], "why": error.message })))
}

/// what a pack is compared by: its hash without the rank of its main item
fn pack_compared(pack: &Pack) -> String {
    pack_hash(&pack_rank_dropped(pack).value)
}

/// What a resource of a pack is to a workspace: { state: new | same | differs, nameHere?, why?, holder?, holderName? }.
/// why: it cannot be taken. carried: the ids of the entries the pack holds. holder: what a scope is taken into
pub fn resource_entry_state(store: &Store, entry: &Carried, tools: Option<&[String]>, carried: &[String], is_read_only_taken: bool, holder: &str) -> Value {
    let (kind, key) = (entry.kind(), entry.key());
    let pack = entry.pack.as_ref().expect("a resource entry holds its pack");
    let declared = file_kind(&kind);
    let label = declared.map(|one| one.label.to_string()).unwrap_or_else(|| kind.clone()).to_lowercase();
    if !tool_takes_any(&kind, tools) || (declared.is_some_and(|one| one.is_read_only) && !is_read_only_taken) {
        return json!({ "state": "new", "why": format!("{} does not take a {label}", tool_label_of(tools)) });
    }
    let held_under = declared.map(|one| one.held_under).unwrap_or("");
    let holder_kind_list = declared.map(|one| one.holder_kind_list).unwrap_or(&[]);
    if !held_under.is_empty() && !holder.is_empty() {
        let record = store.workspace.record(holder);
        let Some(record) = record.filter(|record| holder_kind_list.contains(&record.kind.as_str()) && !holder.contains('.')) else {
            let label_list: Vec<String> = holder_kind_list.iter().map(|one| file_kind(one).map(|one| one.label.to_lowercase()).unwrap_or_default()).collect();
            return json!({ "state": "new", "why": format!("{holder} is no {} here", label_list.join(" or ")) });
        };
        return json!({ "state": "new", "holder": holder, "holderName": if record.name.is_empty() { holder.to_string() } else { record.name.clone() } });
    }
    if !held_under.is_empty() {
        let held = pack.value.get("heldBy").cloned().unwrap_or_else(|| json!({}));
        let held_name = held.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "what held it".into());
        let held_key = held.get("key").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        // what held it is in the pack too: its scopes are in its own file, so the scope comes with it
        if carried.contains(&entry_id(TYPE_RESOURCE, &held.get("kind").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), &held_key)) {
            return json!({ "state": "new", "why": format!("{held_name} is in the pack: its scopes come with it") });
        }
        let Some(record) = store.workspace.record(&held_key).filter(|record| holder_kind_list.contains(&record.kind.as_str())) else {
            return json!({ "state": "new", "why": format!("{held_name} is not here: a scope is taken into the database or plan holding it") });
        };
        return json!({ "state": "new", "holder": held_key, "holderName": if record.name.is_empty() { held_key.clone() } else { record.name.clone() } });
    }
    let Some(record) = store.workspace.record(&key) else { return json!({ "state": "new" }) };
    let name_here = if record.name.is_empty() { key.clone() } else { record.name.clone() };
    if record.kind != kind {
        return json!({ "state": "differs", "nameHere": name_here });
    }
    let is_same = pack_build(store, &key, false).map(|here| pack_compared(&here) == pack_compared(pack)).unwrap_or(false);
    json!({ "state": if is_same { "same" } else { "differs" }, "nameHere": name_here })
}

/// The base resources of a pack taken into a workspace, what is named before what names it (a connection, a
/// database, a pool): ([{ entryId, type, kind, id, name, state, path }], { key before: key here }). One whose key is
/// free is added under it; one here holding the same is left; one here holding something else is taken in beside
/// it under a key of its own (what the other resources of the pack name of it follows), or left (skip): a base
/// resource here is never replaced by a pack, which is said. A scope is copied into the holder named, else into
/// what held it
#[allow(clippy::too_many_arguments)]
/// a pack written before a plugin was made carries parts the plugin keeps now (the migration orders the file of a
/// database carried: dmt_core::kind before_of): loading them is the plugin's, so the import is passed on to python
/// before anything of it is written
pub fn before_part_pass(entry_list: &[Carried]) -> Result<()> {
    for one in entry_list {
        if let Some(pack) = &one.pack {
            if !crate::kind::before_part_list(&pack.kind(), &pack.item_list()).is_empty() {
                return Err(crate::api::pass_on(format!("{} carries what a plugin keeps now: the plugin loads it", one.name())));
            }
        }
    }
    Ok(())
}

pub fn resource_entry_import(
    store: &mut Store,
    entry_list: &[Carried],
    tools: Option<&[String]>,
    on_conflict: &str,
    name_by: &HashMap<String, String>,
    note_list: &mut Vec<String>,
    is_read_only_taken: bool,
    holder: &str,
    file_name: &str,
) -> Result<(Vec<Value>, Vec<(String, String)>)> {
    before_part_pass(entry_list)?;
    let carried: Vec<String> = entry_list.iter().map(Carried::id).collect();
    let mut key_after: Vec<(String, String)> = Vec::new();
    let mut out: Vec<Value> = Vec::new();
    let mut ordered: Vec<&Carried> = entry_list.iter().collect();
    ordered.sort_by_key(|one| order_of(&one.kind()));
    // what each is to the workspace before anything of the pack is taken in, as inspecting it said
    let state_by: Vec<(String, Value)> = ordered.iter().map(|entry| (entry.id(), resource_entry_state(store, entry, tools, &carried, is_read_only_taken, holder))).collect();
    for entry in ordered {
        let (kind, key, id) = (entry.kind(), entry.key(), entry.id());
        let declared = file_kind(&kind);
        let label = declared.map(|one| one.label.to_string()).unwrap_or_else(|| kind.clone()).to_lowercase();
        let given = name_by.get(&id).map(|one| one.trim().to_string()).unwrap_or_default();
        let mut pack = pack_named(entry.pack.as_ref().expect("a resource entry holds its pack"), &given);
        let name = Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.clone());
        let said = |state: &str, extra: &[(&str, Value)]| {
            let mut one = json!({ "entryId": id, "type": TYPE_RESOURCE, "kind": kind, "id": key, "name": name, "state": state });
            for (field, value) in extra {
                one[*field] = value.clone();
            }
            one
        };
        let state = state_by.iter().find(|(one, _)| *one == id).map(|(_, state)| state.clone()).unwrap_or_default();
        if let Some(why) = state.get("why").filter(|one| truthy(Some(one))) {
            note_list.push(format!("{name} ({label}) is not taken: {}", text_of(why)));
            out.push(said("skipped", &[]));
            continue;
        }
        if declared.is_some_and(|one| !one.held_under.is_empty()) {
            let state_holder = text_of(&state["holder"]);
            let into = key_after.iter().find(|(before, _)| *before == state_holder).map(|(_, after)| after.clone()).unwrap_or(state_holder);
            // where it came from: the pack, by its file name (the path of an entry names keys of another workspace)
            let from = if !file_name.is_empty() { file_name.to_string() } else { entry.said.get("file").map(text_of).unwrap_or_default() };
            match crate::scope::scope_import_pack(store, &into, &pack, &from, name_by.get(&id).map(String::as_str).unwrap_or("")) {
                Ok(made) => out.push(said("added", &[("id", made["key"].clone()), ("name", made["name"].clone()), ("path", made["path"].clone())])),
                Err(error) if crate::project::is_pass(&error) => return Err(error),
                Err(error) => {
                    note_list.push(format!("{name} ({label}) is not taken: {}", error.message));
                    out.push(said("skipped", &[]));
                }
            }
            continue;
        }
        let path_here = format!("{}{key}", declared.and_then(|one| one.path_prefix).unwrap_or(""));
        if state["state"] == "same" {
            if kind == "connection" {
                // the same connection is here already: the secrets the pack carries and it lacks are filled in
                if let Some(secret) = crate::file_import::secret_carried(&pack.value) {
                    let here = store.secret_read(&key)?;
                    let missing: serde_json::Map<String, Value> = secret.as_object().into_iter().flatten().filter(|(name, _)| !here.contains_key(*name)).map(|(name, value)| (name.clone(), value.clone())).collect();
                    if !missing.is_empty() {
                        store.connection_secret_set(&key, &Value::Object(missing))?;
                    }
                }
            }
            out.push(said("same", &[("path", json!(path_here))]));
            continue;
        }
        if state["state"] == "differs" {
            if on_conflict == "skip" {
                out.push(said("skipped", &[("path", json!(path_here))]));
                continue;
            }
            if on_conflict == "replace" {
                note_list.push(format!("{name} ({label}) is here already, and different: a {label} here is never replaced by a pack, so it is taken in beside it"));
            }
        }
        // what it names of the resources taken in under another key before it names them by that key
        for (before, after) in &key_after {
            let item_list: Vec<Value> = pack.item_list().into_iter().map(|mut one| {
                one["data"] = value_rekey(one.get("data").unwrap_or(&Value::Null), before, after);
                one
            }).collect();
            pack.value["itemList"] = Value::Array(item_list);
            pack.value["needList"] = value_rekey(pack.value.get("needList").filter(|one| truthy(Some(one))).unwrap_or(&json!([])), before, after);
        }
        match pack_import(store, &pack) {
            Ok(made) => {
                let made_key = text_of(&made["key"]);
                let is_copy = made_key != key;
                if is_copy {
                    key_after.push((key.clone(), made_key.clone()));
                }
                let mut one = said(if is_copy { "copied" } else { "added" }, &[("id", json!(made_key)), ("name", made["name"].clone()), ("path", made["path"].clone())]);
                if is_copy {
                    one["idBefore"] = json!(key);
                }
                out.push(one);
            }
            Err(error) if crate::project::is_pass(&error) => return Err(error),
            Err(error) => {
                // one refused (an example's local connection carried elsewhere) is said, and the others are taken
                note_list.push(format!("{name} ({label}) is not taken: {}", error.message));
                out.push(said("skipped", &[]));
            }
        }
    }
    let ordered_out: Vec<Value> = entry_list.iter().filter_map(|entry| out.iter().find(|one| one["entryId"] == entry.id().as_str()).cloned()).collect();
    Ok((ordered_out, key_after))
}

/// the order the files of a pack are written in, of resources of these kinds: kind, then how they are listed here
pub fn resource_entry_sort(list: &mut [Carried]) {
    list.sort_by_key(|one| order_of(&one.kind()));
}

/// a resource file of the tools on its own (what Export writes as YAML files, and what a version before packs
/// wrote) read as a pack of one: its entry the file itself. Refused, in words, when it is no such file either
pub fn pack_of_resource_file(data: &[u8], file_name: &str) -> Result<(Value, Carried)> {
    let what = if file_name.is_empty() { "the file" } else { file_name };
    let (pack, container) = pack_from_bytes(data, what).map_err(|error| {
        invalid(format!("{what} is no pack (a zip holding {}), nor a resource file on its own: {}", dmt_pack::MANIFEST_NAME, error.message))
    })?;
    let (kind, key) = (pack.kind(), pack.key());
    let file = resource_file_name(&kind, &key, container);
    let name = Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.clone());
    let written = pack.value.get("written").cloned().unwrap_or_else(|| json!({}));
    let mut written_said = Map::new();
    for field in ["time", "by", "version"] {
        if let Some(value) = written.get(field) {
            written_said.insert(field.into(), value.clone());
        }
    }
    let format = written.get("format").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("dmt.resource/1"));
    let carried = Carried { said: json!({ "id": entry_id(TYPE_RESOURCE, &kind, &key), "type": TYPE_RESOURCE, "kind": kind, "key": key, "name": name, "file": file }), pack: Some(pack.clone()) };
    let read = json!({
        "fileName": file_name, "manifest": { "format": format, "name": pack.name(), "description": "", "written": written_said },
        "integrity": { "isLocked": false, "packHash": dmt_pack::sha256_hex(data) }, "isLegacy": true, "isResourceFile": true, "resourceList": [], "refusedList": [],
        "noteList": [format!("{what} is a resource file on its own, not in a pack: read as a pack of one")], "entryOrder": [carried.id()],
    });
    Ok((read, carried))
}

/// The entries a pack carries that are no resource of Migration check input, read as the reader of packs reads them
/// (rust-check-input `pack.rs`): refused whole what is no pack nor a resource file of before, a manifest of another
/// format; an entry that does not read left out. A manifest whose YAML does not read is python's to say
pub fn pack_carried_read(data: &[u8], file_name: &str) -> Result<Vec<Carried>> {
    let what = if file_name.is_empty() { "the file" } else { file_name };
    if !dmt_pack::read::is_pack(data) {
        return Ok(vec![pack_of_resource_file(data, file_name)?.1]);
    }
    let file_list = dmt_pack::read::zip_file_list(data, what)?;
    let manifest_bytes = file_list.iter().find(|(name, _)| name == dmt_pack::MANIFEST_NAME).map(|(_, bytes)| bytes.clone()).unwrap_or_default();
    let text = dmt_pack::read::utf8_sig(&manifest_bytes).ok_or_else(|| crate::api::pass_on("a manifest that does not read as UTF-8"))?;
    let raw = if text.trim().is_empty() { json!({}) } else { dmt_base::yaml::yaml_read(&text).map_err(|_| crate::api::pass_on("a manifest whose YAML does not read: python says why in its words"))? };
    let raw = if raw.is_null() { json!({}) } else { raw };
    dmt_pack::read::format_check(&raw, what)?;
    let mut out: Vec<Carried> = Vec::new();
    for (name, entry_data) in &file_list {
        if let Some(Ok(one)) = carried_read(entry_data, name) {
            match out.iter().position(|each| each.id() == one.id()) {
                Some(at) => out[at] = one,
                None => out.push(one),
            }
        }
    }
    Ok(out)
}
