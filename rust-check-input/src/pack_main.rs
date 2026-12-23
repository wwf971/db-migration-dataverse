//! Packs of the main mode (`dmt/pack/pack_main.py`, `dmt/api/api_pack.py`; doc/dmt_impl_pack.md): Migration and the
//! Migration check hand on their resources (a connection, a pool, a database with what was read of it, a scope, a
//! migration plan, a migration check plan, a diagram, a report) as packs, prepared and read in the same two panels
//! as Migration check input's, in the same container (pack.rs): its reader and writer are here, so the main mode's
//! packs are too.
//!
//! ```text
//! pack/tree                        what the main mode holds, as the tree a pack is prepared from
//! pack/export, pack/download       a pack of resources chosen (locked or not): to a path, or for a browser;
//!                                  or (isYaml) each as a YAML file of its own in a folder, no pack written
//! pack/inspect                     what a pack holds against the workspace, and its integrity; nothing written
//! pack/import                      what is picked taken in: a resource here is never replaced
//! pack/integrity, lock, unlocked-copy   a pack checked, locked where it lies, copied unlocked
//! ```
//!
//! Only resource entries are the main mode's: a resource of the input tool, a thing of a plugin a pack carries is
//! said, with where it is taken.

use std::collections::HashMap;
use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::{py_str, text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::file_kind::{TOOL_CHECK, TOOL_MIGRATION, TOOL_SQL2FETCHXML, file_kind};
use dmt_core::file_pack::{file_write_whole, side_path};
use dmt_core::ids::time_now;
use dmt_core::pack_entry::{RESOURCE_ORDERED_SET, RESOURCE_SHOWN_ORDER, TYPE_INPUT, TYPE_PLUGIN, TYPE_RESOURCE, count_said, entry_id, example_mark, resource_entry_import, resource_file_build_in, resource_kind_list, resource_label_many, resource_need, resource_record_list, resource_text};
use dmt_core::pack_yaml::{YAML_CONTAINER, YamlBuilt, file_name_asked, yaml_files_write, yaml_refuse_lock};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_pack::write::EXTENSION;

use crate::pack::{PackRead, pack_bytes, pack_describe, pack_read};

pub const MAIN_TOOL_LIST: [&str; 3] = [TOOL_MIGRATION, TOOL_CHECK, TOOL_SQL2FETCHXML];
const INPUT_WHY: &str = "a resource of Migration check input: take it in there (a plan or an action also from the page of the plans: From an input pack…)";
const EXPORT_FOLDER: [&str; 2] = ["export", "pack"];
pub const BACK_WORD: &str = "-back";

/// the tools of the main mode named (a build may hold some of them); all of them without
pub fn main_tool_list(tool_list: Option<&Value>) -> Result<Vec<String>> {
    let said: Vec<String> = tool_list.and_then(Value::as_array).map(|list| list.iter().map(py_str).collect()).unwrap_or_default();
    if said.is_empty() {
        return Ok(MAIN_TOOL_LIST.iter().map(|one| one.to_string()).collect());
    }
    let out: Vec<String> = said.iter().filter(|one| MAIN_TOOL_LIST.contains(&one.as_str())).cloned().collect();
    if out.is_empty() {
        return Err(invalid(format!("the main mode holds the tools {}, none of {}", MAIN_TOOL_LIST.join(", "), said.join(", "))));
    }
    Ok(out)
}

fn shown_order(kind: &str) -> usize {
    RESOURCE_SHOWN_ORDER.iter().position(|one| *one == kind).unwrap_or(RESOURCE_SHOWN_ORDER.len())
}

/// the resources of a kind, each { id, name, … }: the base ones as their own store lists them, the others as the
/// workspace holds them (a report: those read from files)
fn record_list(store: &Store, kind: &str) -> Result<Vec<Value>> {
    if ["connection", "pool", "database"].contains(&kind) {
        return resource_record_list(store, kind);
    }
    let mut out: Vec<Value> = store
        .workspace
        .records(Some(kind))
        .into_iter()
        .filter(|record| !record.key.contains('.'))
        .map(|record| {
            let mut one = json!({ "id": record.key, "name": if record.name.is_empty() { record.key.clone() } else { record.name.clone() } });
            if dmt_core::workspace::folder_is_example(&record.folder) {
                one["isExample"] = json!(true);
            }
            one
        })
        .collect();
    out.sort_by_key(|one| (text_of(&one["name"]).to_lowercase(), text_of(&one["id"])));
    Ok(out)
}

/// what a resource names outside itself, as entries (a plan its databases, a pool its connections and its database)
fn need_of(store: &Store, kind: &str, one: &Value) -> Vec<String> {
    if ["connection", "pool", "database"].contains(&kind) {
        return resource_need(kind, one);
    }
    let id = text_of(&one["id"]);
    let Ok(Some(data)) = store.workspace.data(&id) else { return Vec::new() };
    let Ok(ref_list) = dmt_core::isolation::references_of(kind, &data) else { return Vec::new() };
    let mut out: Vec<String> = Vec::new();
    for one in ref_list {
        let dmt_core::isolation::Ref::Key(value) = one else { continue };
        let key = value.split('.').next().unwrap_or("").to_string();
        let Some(record) = store.workspace.record(&key) else { continue };
        if key != id && file_kind(&record.kind).is_some() {
            let said = entry_id(TYPE_RESOURCE, &record.kind, &key);
            if !out.contains(&said) {
                out.push(said);
            }
        }
    }
    out
}

/// What the main mode holds, as the tree a pack is prepared from: { itemList: [{ id, parentId, name, isFolder?, type,
/// kind, key, text, nodeKind, path, needList, isExample?, holder? }] }, a kind a folder in the order of the side panel,
/// a scope under a folder of what holds it
pub fn main_tree(store: &Store, tools: &[String]) -> Result<Value> {
    let mut kind_list = resource_kind_list(Some(tools), true);
    kind_list.sort_by_key(|kind| shown_order(kind));
    let mut item_list: Vec<Value> = Vec::new();
    for kind in &kind_list {
        let Some(declared) = file_kind(kind) else { continue };
        let folder = format!("{TYPE_RESOURCE}:{kind}");
        let label_many = resource_label_many(kind);
        if !declared.held_under.is_empty() {
            let mut held_list: Vec<(Value, String, Vec<Value>)> = Vec::new();
            for holder_kind in declared.holder_kind_list.iter().filter(|one| kind_list.contains(one)) {
                for one in record_list(store, holder_kind)? {
                    let scope_list = dmt_core::scope::ScopeStore::open(store, &text_of(&one["id"])).and_then(|scopes| scopes.list(store, None)).unwrap_or_default();
                    if !scope_list.is_empty() {
                        held_list.push((one, holder_kind.to_string(), scope_list));
                    }
                }
            }
            let total: usize = held_list.iter().map(|(_, _, list)| list.len()).sum();
            item_list.push(json!({ "id": folder, "parentId": null, "isFolder": true, "name": if *kind == "scope" { "Scopes".to_string() } else { label_many.clone() }, "nodeKind": kind, "text": total.to_string() }));
            for (holder, holder_kind, scope_list) in held_list {
                let holder_id = text_of(&holder["id"]);
                let holder_name = holder.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| holder_id.clone());
                let holder_folder = format!("{folder}@{holder_id}");
                let holder_path = format!("{}{holder_id}", file_kind(&holder_kind).and_then(|one| one.path_prefix).unwrap_or(""));
                let mut node = json!({ "id": holder_folder, "parentId": folder, "isFolder": true, "name": holder_name, "nodeKind": holder_kind, "text": scope_list.len().to_string(), "path": holder_path });
                for (key, value) in example_mark(&holder) {
                    node[key.as_str()] = value;
                }
                item_list.push(node);
                for scope in scope_list {
                    let scope_id = text_of(&scope["id"]);
                    let key = format!("{holder_id}{}{scope_id}", declared.held_under);
                    let count = scope.get("itemList").and_then(Value::as_array).map_or(0, Vec::len) as i64;
                    let mut node = json!({
                        "id": entry_id(TYPE_RESOURCE, kind, &key), "parentId": holder_folder, "type": TYPE_RESOURCE, "kind": kind, "key": key,
                        "name": scope.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| scope_id.clone()),
                        "text": count_said(count, if scope.get("type").and_then(Value::as_str) == Some("table") { "table" } else { "option set" }),
                        "nodeKind": kind, "path": format!("{holder_path}{}{scope_id}", declared.path_part), "namedList": [], "needList": [], "missingList": [],
                        "holder": holder_id, "holderName": holder_name,
                    });
                    for (key, value) in example_mark(&holder) {
                        node[key.as_str()] = value;
                    }
                    item_list.push(node);
                }
            }
            continue;
        }
        let found = record_list(store, kind)?;
        let path_prefix = declared.path_prefix.unwrap_or("");
        item_list.push(json!({ "id": folder, "parentId": null, "isFolder": true, "name": label_many, "nodeKind": kind, "path": path_prefix.trim_end_matches('/'), "text": found.len().to_string() }));
        for one in &found {
            let id = text_of(&one["id"]);
            let mut node = json!({
                "id": entry_id(TYPE_RESOURCE, kind, &id), "parentId": folder, "type": TYPE_RESOURCE, "kind": kind, "key": id,
                "name": one.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| id.clone()),
                "text": resource_text(kind, one), "nodeKind": kind, "path": format!("{path_prefix}{id}"), "namedList": [], "needList": need_of(store, kind, one),
                "missingList": [], "isOrdered": RESOURCE_ORDERED_SET.contains(kind),
            });
            for (key, value) in example_mark(one) {
                node[key.as_str()] = value;
            }
            item_list.push(node);
        }
    }
    let here: Vec<String> = item_list.iter().map(|one| text_of(&one["id"])).collect();
    for one in item_list.iter_mut() {
        let own = text_of(&one["id"]);
        if let Some(list) = one.get("needList").and_then(Value::as_array).cloned() {
            one["needList"] = Value::Array(list.into_iter().filter(|each| here.contains(&text_of(each)) && text_of(each) != own).collect());
        }
    }
    Ok(json!({ "itemList": item_list }))
}

fn repr_text(text: &str) -> String {
    if text.contains('\'') && !text.contains('"') { format!("\"{text}\"") } else { format!("'{}'", text.replace('\\', "\\\\").replace('\'', "\\'")) }
}

/// (kind, key) of a resource entry named { type?, kind, id } or 'resource:{kind}:{key}'
fn ref_check(reference: &Value) -> Result<(String, String)> {
    let reference = match reference {
        Value::String(text) => {
            let part: Vec<&str> = text.splitn(3, ':').collect();
            if part.len() != 3 {
                return Err(invalid(format!("{} names no entry: an entry is resource:{{kind}}:{{key}}", repr_text(text))));
            }
            json!({ "type": part[0], "kind": part[1], "id": part[2] })
        }
        other => other.clone(),
    };
    let entry_type = reference.get("type").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| TYPE_RESOURCE.into());
    if !reference.is_object() || entry_type != TYPE_RESOURCE {
        return Err(invalid("a pack of the main mode holds resources: an entry is { type: resource, kind, id }"));
    }
    let kind = reference.get("kind").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let key = reference.get("id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if file_kind(&kind).is_none() || key.is_empty() || key.contains('/') || key.contains('\\') || key.starts_with('.') {
        return Err(invalid(format!("{}:{} names no resource", if kind.is_empty() { "nothing" } else { &kind }, if key.is_empty() { "nothing" } else { &key })));
    }
    Ok((kind, key))
}

/// the id of an entry picked: as a text already, or { type?, kind, id }
fn pick_id(one: &Value) -> Result<String> {
    match one {
        Value::String(text) => Ok(text.clone()),
        Value::Object(_) => {
            let said = |key: &str| one.get(key).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            let entry_type = Some(said("type")).filter(|one| !one.is_empty()).unwrap_or_else(|| TYPE_RESOURCE.into());
            Ok(entry_id(&entry_type, &said("kind"), &said("id")))
        }
        _ => Err(invalid("an entry picked is { type, kind, id }, or its id as a text")),
    }
}

/// the resources listed, each built as its resource file, in their order and once each. container: the one every
/// file is written in, else each kind's own
fn main_entry_build(store: &Store, entry_list: &[Value], tools: &[String], include_secret: bool, container: Option<&str>) -> Result<Vec<YamlBuilt>> {
    let mut seen: Vec<(String, String)> = Vec::new();
    let mut built_list: Vec<YamlBuilt> = Vec::new();
    for one in entry_list {
        let (kind, key) = ref_check(one)?;
        if seen.contains(&(kind.clone(), key.clone())) {
            continue;
        }
        seen.push((kind.clone(), key.clone()));
        let given = if one.is_object() { one.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default() } else { String::new() };
        let built = resource_file_build_in(store, &kind, &key, given.trim(), Some(tools), true, include_secret, container)?;
        built_list.push(YamlBuilt { entry_type: TYPE_RESOURCE.into(), kind, id: key, name: built.name, file_name: file_name_asked(one), data: built.data });
    }
    Ok(built_list)
}

/// what the resources listed ([{ kind, id, name }]) name that is not among them (isHere: the workspace has it)
fn main_missing(store: &Store, listed: &[Value], tools: &[String]) -> Result<Vec<Value>> {
    let chosen: Vec<String> = listed.iter().map(|one| entry_id(TYPE_RESOURCE, &text_of(&one["kind"]), &text_of(&one["id"]))).collect();
    let tree = main_tree(store, tools)?;
    let tree_list = tree["itemList"].as_array().cloned().unwrap_or_default();
    let tree_of = |id: &str| tree_list.iter().find(|one| one["id"] == id).cloned();
    let mut missing: Vec<Value> = Vec::new();
    let mut said: Vec<String> = Vec::new();
    for one in listed {
        let own = entry_id(TYPE_RESOURCE, &text_of(&one["kind"]), &text_of(&one["id"]));
        let need_list: Vec<String> = tree_of(&own).and_then(|node| node.get("needList").and_then(Value::as_array).cloned()).unwrap_or_default().iter().map(text_of).collect();
        for need in need_list {
            if chosen.contains(&need) || said.contains(&need) {
                continue;
            }
            said.push(need.clone());
            let node = tree_of(&need);
            let name = node.as_ref().and_then(|node| node.get("name")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| need.clone());
            missing.push(json!({ "id": need, "name": name, "isHere": node.is_some(), "by": { "kind": one["kind"], "id": one["id"], "name": one["name"] } }));
        }
    }
    Ok(missing)
}

/// A pack of exactly the resources listed, in their order, each under the name given for the pack: (bytes, manifest,
/// entryList, missingList). missingList: what they name that the pack lacks (isHere: the workspace has it), said
pub fn main_pack_build(store: &Store, entry_list: &[Value], name: &str, description: &str, is_locked: bool, tools: &[String], include_secret: bool) -> Result<(Vec<u8>, Value, Vec<Value>, Vec<Value>)> {
    let mut listed: Vec<Value> = Vec::new();
    let mut file_list: Vec<(String, Vec<u8>)> = Vec::new();
    for one in main_entry_build(store, entry_list, tools, include_secret, None)? {
        let file = dmt_core::file_pack::resource_file_name(&one.kind, &one.id, dmt_core::file_kind::resource_file_container(&one.kind));
        listed.push(json!({ "type": TYPE_RESOURCE, "kind": one.kind, "id": one.id, "name": one.name, "file": file }));
        file_list.push((file, one.data));
    }
    if listed.is_empty() {
        return Err(invalid("a pack holds at least one thing: choose what goes into it"));
    }
    let (data, manifest) = pack_bytes(&[], name, description, file_list, Some(listed.clone()), is_locked)?;
    let missing = main_missing(store, &listed, tools)?;
    Ok((data, manifest, listed, missing))
}

/// Exactly the resources listed, each as a YAML file of its own instead of a pack (pack_yaml.rs): its resource file,
/// every item inline, whatever its kind, under the name given: (the things built, missingList). A report carrying
/// the files of its run is refused: a YAML file holds none
pub fn main_yaml_build(store: &Store, entry_list: &[Value], tools: &[String], include_secret: bool) -> Result<(Vec<YamlBuilt>, Vec<Value>)> {
    let built_list = main_entry_build(store, entry_list, tools, include_secret, Some(YAML_CONTAINER))?;
    if built_list.is_empty() {
        return Err(invalid("at least one thing is written: choose what"));
    }
    let listed: Vec<Value> = built_list.iter().map(|one| json!({ "kind": one.kind, "id": one.id, "name": one.name })).collect();
    let missing = main_missing(store, &listed, tools)?;
    Ok((built_list, missing))
}

/// what a pack holds against the workspace of the main mode: a resource of the input tool said, with where it is taken
pub fn main_describe(store: &Store, pack: &PackRead, tools: &[String], holder: &str) -> Result<Value> {
    let mut out = pack_describe(pack, None, Some(store), Some(tools), true, holder)?;
    for one in out.get_mut("entryList").and_then(Value::as_array_mut).into_iter().flatten() {
        if one.get("type").and_then(Value::as_str) == Some(TYPE_INPUT) {
            one["state"] = json!("new");
            one["why"] = json!(INPUT_WHY);
        }
    }
    Ok(out)
}

/// What is picked of a pack taken into the workspace of the main mode: { importedList, noteList, refusedList, integrity,
/// count }. A resource here is never replaced: one here and different is taken in beside it under a key of its own;
/// a scope into holder, else into what held it in the pack
pub fn main_import(store: &mut Store, pack: &PackRead, file_name: &str, pick_list: Option<&[Value]>, name_by: Option<&Map<String, Value>>, holder: &str, tools: &[String]) -> Result<Value> {
    let name_map: HashMap<String, String> = name_by
        .into_iter()
        .flatten()
        .filter(|(_, value)| truthy(Some(value)))
        .map(|(key, value)| (key.clone(), text_of(value).trim().to_string()))
        .filter(|(_, value)| !value.is_empty())
        .collect();
    let picked: Option<Vec<String>> = match pick_list {
        None => None,
        Some(list) => Some(list.iter().map(pick_id).collect::<Result<_>>()?),
    };
    let mut note_list: Vec<String> = pack.value["noteList"].as_array().into_iter().flatten().map(text_of).collect();
    let carried: Vec<_> = pack.carried.iter().filter(|one| picked.as_ref().is_none_or(|picked| picked.contains(&one.id()))).cloned().collect();
    for one in carried.iter().filter(|one| one.entry_type() == TYPE_PLUGIN) {
        note_list.push(format!("{} is a thing of a plugin: the tools of the main mode hold no plugin, so it is left", one.name()));
    }
    if let Some(picked) = &picked {
        for one in pack.value["resourceList"].as_array().into_iter().flatten() {
            if picked.contains(&entry_id(TYPE_INPUT, &text_of(&one["kind"]), &text_of(&one["id"]))) {
                let name = one.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| text_of(&one["id"]));
                note_list.push(format!("{name} is {INPUT_WHY}"));
            }
        }
    }
    let resource_list: Vec<_> = carried.into_iter().filter(|one| one.entry_type() == TYPE_RESOURCE).collect();
    if resource_list.is_empty() {
        return Err(invalid("nothing of the pack the main mode takes was chosen"));
    }
    let (imported, _key_after) = resource_entry_import(store, &resource_list, Some(tools), "copy", &name_map, &mut note_list, true, holder, file_name)?;
    let order: Vec<String> = match &picked {
        Some(picked) => picked.clone(),
        None => pack.value["entryOrder"].as_array().into_iter().flatten().map(text_of).collect(),
    };
    let mut out: Vec<Value> = order.iter().filter_map(|one| imported.iter().find(|each| each["entryId"] == one.as_str()).cloned()).collect();
    out.extend(imported.iter().filter(|one| !order.contains(&text_of(&one["entryId"]))).cloned());
    let mut count = Map::new();
    for state in ["added", "replaced", "copied", "same", "skipped", "extended"] {
        count.insert(state.into(), json!(out.iter().filter(|one| one["state"] == state).count()));
    }
    Ok(json!({
        "importedList": out, "refusedList": pack.value["refusedList"], "noteList": note_list,
        "integrity": pack.value.get("integrity").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "isLocked": false })), "count": count,
    }))
}

/// the name a pack is written under when none is given: its own, else its only thing's
pub fn pack_file_name(name: &str, entry_list: &[Value]) -> String {
    let said = if !name.is_empty() {
        name.to_string()
    } else if entry_list.len() == 1 {
        entry_list[0].get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
    } else {
        String::new()
    };
    let mut text = String::new();
    let mut is_run = false;
    for one in said.chars() {
        if "<>:\"/\\|?*".contains(one) || (one as u32) < 0x20 {
            if !is_run {
                text.push('-');
            }
            is_run = true;
        } else {
            text.push(one);
            is_run = false;
        }
    }
    let text: String = text.trim_matches([' ', '.', '-']).chars().take(100).collect();
    format!("{}{EXTENSION}", if text.is_empty() { "pack" } else { &text })
}

// ---------- the apis

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// (bytes, file name, real path) of a pack named by its path, or given as its bytes (base64: a browser has no path)
pub fn bytes_of(param: &Value) -> Result<(Vec<u8>, String, Option<PathBuf>)> {
    dmt_core::file_pack::source_bytes(param_of(param, "path"), param_of(param, "content"), param_of(param, "name"))
}

/// whether a file is open here as External
fn is_open_here(store: &Store, real: &Path) -> Option<Value> {
    dmt_core::data_folder::registry_list(&store.project).into_iter().find(|one| dmt_core::fileio::path_real(&text_of(&one["path"])) == real)
}

/// a pack written to a path: a file there before kept beside it as {stem}-back; never over a file open here
pub fn write_beside(store: &Store, target: &Path, data: &[u8]) -> Result<Value> {
    let name = target.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
    if is_open_here(store, target).is_some() {
        return Err(conflict(format!("{name} is open here: close it first, or write the pack to another file")));
    }
    let mut out = json!({ "path": target, "fileName": name, "size": data.len() });
    if target.is_file() {
        let before = std::fs::read(target).map_err(|error| dmt_core::fileio::disk_error(target, error))?;
        let back = side_path(target, BACK_WORD);
        file_write_whole(&back, &before)?;
        out["backPath"] = json!(back);
    }
    file_write_whole(target, data)?;
    Ok(out)
}

/// the path a pack is written to: a zip, whatever was asked
pub fn target_of(path: &str) -> PathBuf {
    dmt_pack::read::pack_path_of(&dmt_core::fileio::path_real(path))
}

fn lock_mark() -> Value {
    json!({ "time": time_now(), "by": "db-migration-tool", "version": dmt_core::TOOL_VERSION })
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 8] = [
        ApiEntry {
            name: "pack/tree",
            description: "what the main mode holds as the tree a pack is prepared from: a folder a kind (a scope under what holds it), each resource with what it names (needList). toolList: the tools of the build",
            is_project: true,
            param_list: const { &[may("toolList")] },
            is_open: false,
            call: api_tree,
        },
        ApiEntry {
            name: "pack/export",
            description: "resources written as one pack (a zip): exactly those of entryList ([{ type: resource, kind, id, name? }]), in that order, each under the name given; isLocked: the pack locked (the hash of every file kept in it, never changed again); includeSecret (true unless said): the secrets of the connections go with them. To a path, or into the export folder for a browser to download (pack/download). isYaml: no pack is written; each resource is written as a YAML file of its own (its resource file) into the folder at path, under the file name its entry gives (fileName; one made of its name without); a file there already is refused with its name unless isOverwrite",
            is_project: true,
            param_list: const { &[need("entryList"), may("name"), may("description"), may("isLocked"), may("path"), may("fileName"), may("toolList"), may("includeSecret"), may("isYaml"), may("isOverwrite")] },
            is_open: false,
            call: api_export,
        },
        ApiEntry { name: "pack/download", description: "a pack an export wrote, to download: { fileName, mimeType, base64 }", is_project: true, param_list: const { &[need("exportId")] }, is_open: false, call: api_download },
        ApiEntry {
            name: "pack/inspect",
            description: "what a pack holds, nothing written: each entry said against the workspace (new, the same, here and different; why one cannot be taken), what its format refused, and its integrity (a locked pack: whether its files hold). A resource file of a version before packs is said as a pack of one. holder: a scope is said taken into it",
            is_project: true,
            param_list: const { &[may("path"), may("content"), may("name"), may("toolList"), may("holder")] },
            is_open: false,
            call: api_inspect,
        },
        ApiEntry {
            name: "pack/import",
            description: "what is picked of a pack taken in (pickList: entry ids, or { type, kind, id }; all without), each under the name given (nameBy: { entry id: name }). A resource here is never replaced: one here and different is taken in beside it. holder: the database or plan a scope is taken into",
            is_project: true,
            param_list: const { &[may("path"), may("content"), may("name"), may("pickList"), may("nameBy"), may("holder"), may("toolList")] },
            is_open: false,
            call: api_import,
        },
        ApiEntry {
            name: "pack/integrity",
            description: "whether a pack is locked, and a locked one whether its files hold (doc/dmt_impl_pack.md#the-check): { isLocked, isIntact, packHash, packHashLocked, lockTime, problemList }",
            is_project: false,
            param_list: const { &[may("path"), may("content"), may("name")] },
            is_open: false,
            call: api_integrity,
        },
        ApiEntry {
            name: "pack/lock",
            description: "an unlocked pack locked where it lies: the hash of every file written into it; from then on it is never changed, and never unlocked (only copied unlocked). A pack open here as External is locked from its bar (file/lock)",
            is_project: true,
            param_list: const { &[need("path")] },
            is_open: false,
            call: api_lock,
        },
        ApiEntry {
            name: "pack/unlocked-copy",
            description: "an unlocked copy of a locked pack: the same entries byte for byte, saying which pack it was copied from (copiedFrom: its hash). To targetPath, or into the export folder for a browser to download (pack/download)",
            is_project: true,
            param_list: const { &[may("path"), may("content"), may("name"), may("targetPath"), may("fileName")] },
            is_open: false,
            call: api_unlocked_copy,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_tree(ctx: &ApiContext, param: &Value) -> Result<Value> {
    main_tree(&store_of(ctx)?, &main_tool_list(param_of(param, "toolList"))?)
}

fn api_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_yaml = truthy(param_of(param, "isYaml"));
    if is_yaml {
        yaml_refuse_lock(truthy(param_of(param, "isLocked")))?;
    }
    let store = store_of(ctx)?;
    let tools = main_tool_list(param_of(param, "toolList"))?;
    let entry_list = param_of(param, "entryList").and_then(Value::as_array).cloned().unwrap_or_default();
    let name = text_param(param, "name")?;
    // the secrets of the connections go with them unless the call says no (includeSecret: false)
    let include_secret = param_of(param, "includeSecret").is_none_or(|said| truthy(Some(said)));
    if is_yaml {
        let (built_list, missing) = main_yaml_build(&store, &entry_list, &tools, include_secret)?;
        let mut said = yaml_files_write(&store.project, param_of(param, "path"), &built_list, truthy(param_of(param, "isOverwrite")))?;
        said["isYaml"] = json!(true);
        said["missingList"] = json!(missing);
        said["entryCount"] = json!(built_list.len());
        return Ok(said);
    }
    let (data, manifest, listed, missing) = main_pack_build(&store, &entry_list, &name, &text_param(param, "description")?, truthy(param_of(param, "isLocked")), &tools, include_secret)?;
    let mut said = json!({ "manifest": manifest, "missingList": missing, "entryCount": listed.len(), "integrity": dmt_pack::read::integrity_said(&data, "the pack")? });
    if let Some(path) = param_of(param, "path").filter(|one| truthy(Some(one))) {
        for (key, value) in write_beside(&store, &target_of(&text_of(path)), &data)?.as_object().into_iter().flatten() {
            said[key.as_str()] = value.clone();
        }
        return Ok(said);
    }
    let file_name = match dmt_core::export_file::file_name_check(param_of(param, "fileName"), EXTENSION, "the file name")? {
        Some(name) => name,
        None => pack_file_name(&name, &listed),
    };
    let export_id = dmt_core::export_file::export_write(&store.project, &EXPORT_FOLDER, &data, EXTENSION, &json!({ "fileName": file_name, "name": name, "entryCount": listed.len() }))?;
    said["exportId"] = json!(export_id);
    said["fileName"] = json!(file_name);
    Ok(said)
}

fn api_download(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let mut out = dmt_core::export_file::export_read(&store.project, &EXPORT_FOLDER, &text_param(param, "exportId")?, EXTENSION, "pack.zip", "the file of that export is gone: export it again")?;
    out["mimeType"] = json!("application/zip");
    Ok(out)
}

fn api_inspect(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (data, file_name, real) = bytes_of(param)?;
    let tools = main_tool_list(param_of(param, "toolList"))?;
    let pack = pack_read(&data, &file_name)?;
    let mut out = main_describe(&store, &pack, &tools, &text_param(param, "holder")?)?;
    let open_entry = real.as_ref().and_then(|real| is_open_here(&store, real));
    // opened as External where it lies (a drop on the window), rather than imported: a pack of the main mode's
    // resources alone, every one of a kind worked on where its file is, of a tool of the mode
    let entry_list = out["entryList"].as_array().cloned().unwrap_or_default();
    let is_openable = !entry_list.is_empty()
        && out["refusedList"].as_array().is_none_or(Vec::is_empty)
        && entry_list.iter().all(|one| {
            let declared = file_kind(&text_of(&one["kind"]));
            one["type"] == TYPE_RESOURCE && declared.is_some_and(|declared| declared.is_external && tools.iter().any(|tool| declared.tool_list.contains(&tool.as_str())))
        });
    out["path"] = real.map(|real| json!(real)).unwrap_or(Value::Null);
    out["isOpen"] = json!(open_entry.is_some());
    out["openKey"] = open_entry.and_then(|one| one.get("key").cloned()).unwrap_or(Value::Null);
    out["isOpenable"] = json!(is_openable);
    Ok(out)
}

fn api_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let (data, file_name, _real) = bytes_of(param)?;
    let tools = main_tool_list(param_of(param, "toolList"))?;
    let pack = pack_read(&data, &file_name)?;
    let pick_list = param_of(param, "pickList").filter(|one| !one.is_null()).map(|one| one.as_array().cloned().unwrap_or_default());
    let name_by = param_of(param, "nameBy").and_then(Value::as_object).cloned();
    let mut out = main_import(&mut store, &pack, &file_name, pick_list.as_deref(), name_by.as_ref(), &text_param(param, "holder")?, &tools)?;
    out["fileName"] = json!(file_name);
    Ok(out)
}

fn api_integrity(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (data, file_name, _real) = bytes_of(param)?;
    let mut out = dmt_pack::read::integrity_said(&data, if file_name.is_empty() { "the pack" } else { &file_name })?;
    out["fileName"] = json!(file_name);
    Ok(out)
}

fn api_lock(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (data, file_name, real) = bytes_of(&json!({ "path": param_of(param, "path").cloned().unwrap_or(Value::Null) }))?;
    let real = real.unwrap_or_default();
    if is_open_here(&store, &real).is_some() {
        return Err(conflict(format!("{file_name} is open here as External: lock it from its bar (what is not saved is saved first)")));
    }
    let locked = dmt_pack::read::pack_lock(&data, &file_name, &lock_mark())?;
    file_write_whole(&real, &locked)?;
    Ok(json!({ "path": real, "fileName": file_name, "integrity": dmt_pack::read::integrity_said(&locked, &file_name)? }))
}

fn api_unlocked_copy(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (data, file_name, real) = bytes_of(param)?;
    let what = if file_name.is_empty() { "the pack" } else { &file_name };
    let (copied, integrity) = dmt_pack::read::pack_unlocked_copy(&data, what, &lock_mark())?;
    let mut said = json!({ "integrityBefore": integrity, "integrity": dmt_pack::read::integrity_said(&copied, "the pack")? });
    if let Some(target) = param_of(param, "targetPath").filter(|one| truthy(Some(one))) {
        let target = target_of(&text_of(target));
        if real.as_ref() == Some(&target) {
            return Err(conflict("an unlocked copy is written beside the locked pack, never over it: choose another file"));
        }
        for (key, value) in write_beside(&store, &target, &copied)?.as_object().into_iter().flatten() {
            said[key.as_str()] = value.clone();
        }
        return Ok(said);
    }
    let stem = dmt_core::file_pack::splitext(if file_name.is_empty() { "pack.zip" } else { &file_name }).0.to_string();
    let out_name = match dmt_core::export_file::file_name_check(param_of(param, "fileName"), EXTENSION, "the file name")? {
        Some(name) => name,
        None => format!("{stem} (unlocked){EXTENSION}"),
    };
    let export_id = dmt_core::export_file::export_write(&store.project, &EXPORT_FOLDER, &copied, EXTENSION, &json!({ "fileName": out_name }))?;
    said["exportId"] = json!(export_id);
    said["fileName"] = json!(out_name);
    Ok(said)
}
