//! A pack of one resource as a file (doc/dmt_impl_file.md#the-pack), written as python's
//! `dmt/file/file_pack.py` writes it (the part of it a report of an execution needs: written whole, no
//! text before it to keep).
//!
//! ```text
//! format     dmt.resource/1
//! kind       the kind of its main item; name, key: its name and the key it had where it was written
//! toolList   the tools taking it
//! written    { time, by, version, folder }: when and from what it was written (said, never followed)
//! needList   what it names outside itself, by key: [{ key, kind, name }]
//! itemList   its items, the main one first: [{ part, kind, name, lang, pathList, data }]
//! fileList   of a kind whose run folder goes with it: [{ path, size }], only a zip carries them (run/{path})
//! ```
//!
//! **Two containers of one layout**: `yaml`, one file, every item inline; `zip`, resource.yaml (the
//! manifest, each item saying its file instead of its data) and item/{part}.yaml (a reading:
//! item/{part}.json). A YAML text is written over the text the file had (yaml_text.rs), so what a person
//! wrote around the values stays.
//!
//! ```text
//! pack_build(store, key, is_temp)   the pack of a resource of the workspace, its items at their heads
//! pack_hash(pack)                   what a pack holds, whenever and from wherever it was written
//! pack_from_bytes(data, what)       the pack a file holds, checked (a file of a bare format: a pack of one)
//! pack_bytes_over(pack, …, before)  the bytes of a file holding a pack, over what the file held before
//! pack_rekey(pack, key)             the pack of the resource under another key
//! pack_file_place(pack, folder)     the files a pack carries written into a run folder
//! ```

use std::path::{Path, PathBuf};
use std::sync::Arc;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::json_text::json_text;
use dmt_base::value::{py_str, text_of, truthy};
use dmt_base::yaml_dump::yaml_dump;
use dmt_pack::write::{ZipData, ZipEntry, zip_write};

use crate::file_kind::{FILE_KIND, draft_of, file_kind, held_key_split, kind_declared, kind_of_bare, part_of, path_of, secret_cut};
use crate::ids::{id_new, time_now};
use crate::resource::Store;
use crate::yaml_text::{yaml_text_read, yaml_text_write};

pub const PACK_FORMAT: &str = "dmt.resource/1";
pub const MANIFEST_FILE: &str = "resource.yaml";
const ITEM_FOLDER: &str = "item";
/// what was read from a database, kept as the tool wrote it inside a zip: large, read by machines
const READING_KIND_LIST: [&str; 3] = ["table-list", "choice-list", "canvas"];
/// of a held kind (a scope): imported into what will hold it, never opened where it is
pub const HEADER_HELD: &str = "# A {label} of db-migration-tool (doc/dmt_impl_file.md): import it into a database or a plan (drop it on the\n# window, or Import a scope…), or: dmt pack import <pack> --holder <id>. What held it is said under heldBy.\n";
pub const HEADER: &str = "# A resource of db-migration-tool (doc/dmt_impl_file.md), an entry of a pack (doc/dmt_impl_pack.md): open the pack\n# in the app (drop it on the window), or import it: dmt file open | dmt pack import <pack>. What it names outside itself is under needList.\n";
/// the folder of a pack (zip) holding the files of the run folder of its resource
pub const RUN_FILE_FOLDER: &str = "run";
/// what of a run folder never goes into a file: who runs it now, a request to it, and the keys of the
/// target a run reads again (what a run needs, not what it found)
const RUN_FILE_SKIP: [&str; 2] = ["run.lock", "control.json"];
const RUN_FILE_SKIP_FOLDER: [&str; 1] = ["key"];
pub const CONTAINER_LIST: [&str; 2] = ["yaml", "zip"];

/// a file of a run folder going into a pack: its path in the folder (posix), its size, where it lies
pub struct RunFile {
    pub path: String,
    pub size: u64,
    pub source: PathBuf,
}

/// a path of a file carried in a pack: words of letters, digits, '.', '_', '-' joined by '/', none '.' or '..'
fn is_file_path(path: &str) -> bool {
    path.split('/').all(|part| !part.is_empty() && part != "." && part != ".." && part.chars().all(|one| one.is_ascii_alphanumeric() || "_.-".contains(one)))
}

fn run_file_walk(root: &Path, folder: &Path, relative: &str, out: &mut Vec<RunFile>) {
    let Ok(read) = std::fs::read_dir(folder) else { return };
    let (mut file_list, mut dir_list): (Vec<(String, PathBuf)>, Vec<(String, PathBuf)>) = (Vec::new(), Vec::new());
    for entry in read.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        let path = entry.path();
        if path.is_dir() {
            if !(relative.is_empty() && RUN_FILE_SKIP_FOLDER.contains(&name.as_str())) {
                dir_list.push((name, path));
            }
        } else {
            file_list.push((name, path));
        }
    }
    file_list.sort();
    dir_list.sort();
    for (name, source) in file_list {
        if (relative.is_empty() && RUN_FILE_SKIP.contains(&name.as_str())) || name.ends_with(".tmp") {
            continue;
        }
        let path = if relative.is_empty() { name } else { format!("{relative}/{name}") };
        if is_file_path(&path) {
            let size = std::fs::metadata(&source).map(|meta| meta.len()).unwrap_or(0);
            out.push(RunFile { path, size, source });
        }
    }
    for (name, path) in dir_list {
        let inner = if relative.is_empty() { name } else { format!("{relative}/{name}") };
        run_file_walk(root, &path, &inner, out);
    }
}

/// the files of a run folder that go into a file, by their path in it: the lock, a request and the keys
/// of the target left out
pub fn run_file_list(folder: &Path) -> Vec<RunFile> {
    let mut out = Vec::new();
    if folder.is_dir() {
        run_file_walk(folder, folder, "", &mut out);
    }
    out
}

/// A pack of items made here: what it is, when and from what it was written. file_list: [{ path, size }]
pub fn pack_envelope(kind: &str, name: &str, key: &str, tool_list: &[&str], item_list: Vec<Value>, folder: &str, need_list: Vec<Value>, file_list: &[RunFile]) -> Value {
    let mut out = Map::new();
    out.insert("format".into(), json!(PACK_FORMAT));
    out.insert("kind".into(), json!(kind));
    out.insert("name".into(), json!(if name.is_empty() { key } else { name }));
    out.insert("key".into(), json!(key));
    out.insert("toolList".into(), json!(tool_list));
    out.insert("written".into(), json!({ "time": time_now(), "by": "db-migration-tool", "version": crate::TOOL_VERSION, "folder": if folder.is_empty() { "real" } else { folder } }));
    out.insert("needList".into(), Value::Array(need_list));
    out.insert("itemList".into(), Value::Array(item_list));
    if !file_list.is_empty() {
        out.insert("fileList".into(), Value::Array(file_list.iter().map(|one| json!({ "path": one.path, "size": one.size })).collect()));
    }
    Value::Object(out)
}

/// the container asked for, else what the path says by its extension, else the kind's own
pub fn container_check(container: Option<&str>, path: &str, kind_container: &str) -> Result<String> {
    if let Some(container) = container.filter(|one| !one.is_empty()) {
        if !CONTAINER_LIST.contains(&container) {
            return Err(invalid(format!("a file is one of {}, not {container}", CONTAINER_LIST.join(", "))));
        }
        return Ok(container.to_string());
    }
    let lower = path.to_lowercase();
    if lower.ends_with(".zip") {
        return Ok("zip".into());
    }
    if lower.ends_with(".yaml") || lower.ends_with(".yml") {
        return Ok("yaml".into());
    }
    Ok(if kind_container.is_empty() { "yaml".into() } else { kind_container.into() })
}

pub fn extension_of(container: &str) -> &'static str {
    if container == "zip" { ".zip" } else { ".yaml" }
}

/// where an item lies in a zip: item/{kind}.yaml the main one, item/scope/ab.yaml a part, a reading as json
fn part_file(part: &str, kind: &str) -> String {
    let stem = if part.is_empty() { kind.to_string() } else { part.trim_start_matches('.').replace('.', "/") };
    format!("{ITEM_FOLDER}/{stem}{}", if READING_KIND_LIST.contains(&kind) { ".json" } else { ".yaml" })
}

/// The bytes of a file holding a pack, in a container, written whole (no text before it): `yaml` one file,
/// the header and the pack; `zip` resource.yaml, an entry per item, the files of its run folder (run_file:
/// where each file of its fileList lies)
pub fn pack_bytes_build(pack: &Value, container: &str, run_file: &[RunFile]) -> Result<Vec<u8>> {
    let file_list = pack.get("fileList").and_then(Value::as_array).cloned().unwrap_or_default();
    if container == "yaml" {
        if !file_list.is_empty() {
            let name = pack.get("name").and_then(Value::as_str).filter(|one| !one.is_empty()).unwrap_or("the resource");
            return Err(invalid(format!("{name} carries {} files of its run (every row's outcome): a YAML file holds none, so it is written as a zip", file_list.len())));
        }
        return Ok((HEADER.to_string() + &yaml_dump(pack)).into_bytes());
    }
    // the manifest: the pack but its items, each item saying its file
    let mut manifest: Map<String, Value> = pack.as_object().into_iter().flatten().filter(|(key, _)| *key != "itemList" && !key.starts_with('_')).map(|(key, value)| (key.clone(), value.clone())).collect();
    let mut said_list = Vec::new();
    let mut entry_list: Vec<ZipEntry> = Vec::new();
    for one in pack.get("itemList").and_then(Value::as_array).into_iter().flatten() {
        let name = part_file(one.get("part").and_then(Value::as_str).unwrap_or(""), one.get("kind").and_then(Value::as_str).unwrap_or(""));
        let mut said: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| *key != "data").map(|(key, value)| (key.clone(), value.clone())).collect();
        said.insert("file".into(), json!(name));
        said_list.push(Value::Object(said));
        let data = one.get("data").cloned().unwrap_or(Value::Null);
        let text = if name.ends_with(".json") { json_text(&data, Some(1), false) + "\n" } else { yaml_dump(&data) };
        entry_list.push(ZipEntry::bytes(name, text.into_bytes()));
    }
    manifest.insert("itemList".into(), Value::Array(said_list));
    entry_list.insert(0, ZipEntry::bytes(MANIFEST_FILE, (HEADER.to_string() + &yaml_dump(&Value::Object(manifest))).into_bytes()));
    for one in &file_list {
        let path = one.get("path").and_then(Value::as_str).unwrap_or("");
        let source = run_file.iter().find(|each| each.path == path).ok_or_else(|| invalid(format!("the file {path} of the pack is nowhere to read")))?;
        entry_list.push(ZipEntry { name: format!("{RUN_FILE_FOLDER}/{path}"), data: ZipData::File(source.source.clone()) });
    }
    zip_write(&entry_list)
}

// ---------- a pack in memory, of a resource of the workspace, read from a file

/// A pack in memory: what python's dict of it holds (a file it carries built here says where it lies:
/// fileList [{ path, size, source }]), and the bytes of the zip it was read from, for the files it carries
#[derive(Debug, Clone)]
pub struct Pack {
    pub value: Value,
    pub zip: Option<Arc<Vec<u8>>>,
}

impl Pack {
    pub fn of(value: Value) -> Pack {
        Pack { value, zip: None }
    }

    pub fn key(&self) -> String {
        self.value.get("key").map(text_of).unwrap_or_default()
    }

    pub fn kind(&self) -> String {
        self.value.get("kind").map(text_of).unwrap_or_default()
    }

    pub fn name(&self) -> String {
        self.value.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
    }

    pub fn item_list(&self) -> Vec<Value> {
        self.value.get("itemList").and_then(Value::as_array).cloned().unwrap_or_default()
    }

    pub fn file_list(&self) -> Vec<Value> {
        self.value.get("fileList").and_then(Value::as_array).cloned().unwrap_or_default()
    }
}

/// the container of a file: what its bytes say (a zip starts with PK), else its extension
pub fn container_of(path: &str, data: Option<&[u8]>) -> &'static str {
    match data {
        Some(data) => if data.starts_with(b"PK\x03\x04") { "zip" } else { "yaml" },
        None => if path.to_lowercase().ends_with(".zip") { "zip" } else { "yaml" },
    }
}

/// the language of an item in the workspace (its item.yaml), yaml without one
fn item_lang(store: &Store, key: &str) -> String {
    store.workspace.record(key).and_then(|record| record.meta.as_ref()).map(|meta| meta.lang.clone()).filter(|lang| !lang.is_empty()).unwrap_or_else(|| "yaml".into())
}

/// what the items name outside the resource, by key, with what each is here now
fn need_list_of(store: &Store, main_key: &str, item_list: &[Value]) -> Vec<Value> {
    let mut seen: Vec<String> = Vec::new();
    let mut out = Vec::new();
    for item in item_list {
        let kind = item.get("kind").map(text_of).unwrap_or_default();
        let ref_list = crate::isolation::references_of(&kind, item.get("data").unwrap_or(&Value::Null)).unwrap_or_default();
        for one in ref_list {
            let crate::isolation::Ref::Key(value) = one else { continue };
            if value == main_key || value.starts_with(&format!("{main_key}.")) {
                continue;
            }
            // an item held under another resource is named by that resource
            let value = value.split('.').next().unwrap_or("").to_string();
            if value == main_key || seen.contains(&value) {
                continue;
            }
            seen.push(value.clone());
            let record = store.workspace.record(&value);
            out.push(json!({ "key": value, "kind": record.map(|one| one.kind.clone()).unwrap_or_default(), "name": record.map(|one| one.name.clone()).unwrap_or_default() }));
        }
    }
    out
}

/// { kind, key, name } of what holds a resource of a held kind (a scope: its database or plan); None for another kind
pub fn held_by_of(store: &Store, kind: &str, key: &str) -> Result<Option<Value>> {
    if kind_declared(kind)?.held_under.is_empty() {
        return Ok(None);
    }
    let (holder_key, _own) = held_key_split(kind, key)?;
    let record = store.workspace.record(&holder_key);
    let name = match record.map(|one| one.name.clone()).filter(|one| !one.is_empty()) {
        Some(name) => name,
        None => store.workspace.data(&holder_key)?.and_then(|data| data.get("name").filter(|one| truthy(Some(one))).map(text_of)).unwrap_or_else(|| holder_key.clone()),
    };
    Ok(Some(json!({ "kind": record.map(|one| one.kind.clone()).unwrap_or_default(), "key": holder_key, "name": name })))
}

/// The pack of a resource of the workspace, its items at their heads. What is saved (is_temp false): its main item
/// as a person works on it, a draft's document folded in. The temp file of a file opened as External (is_temp
/// true): the main item at its head and the draft as it is, so the changes stay changes
pub fn pack_build(store: &Store, key: &str, is_temp: bool) -> Result<Pack> {
    pack_build_with_secret(store, key, is_temp, false)
}

/// pack_build, and with include_secret the secrets of a connection carried beside its items (`secret`: what
/// secret/{id}.yaml holds), for a pack a person exports with them. They are no item: what a pack holds
/// (pack_hash) is the same with or without them
pub fn pack_build_with_secret(store: &Store, key: &str, is_temp: bool, include_secret: bool) -> Result<Pack> {
    let workspace = &store.workspace;
    let Some(record) = workspace.record(key) else { return Err(not_found(format!("the workspace has no resource {key}"))) };
    let kind = record.kind.clone();
    let declared = kind_declared(&kind)?;
    let draft = draft_of(&kind);
    let mut main = workspace.data(key)?.unwrap_or(Value::Null);
    let draft_data = if !draft.is_empty() && workspace.has(&format!("{key}{draft}")) { workspace.data(&format!("{key}{draft}"))? } else { None };
    if let Some(document) = draft_data.as_ref().and_then(|data| data.get("document")).filter(|one| one.is_object()) {
        if !is_temp {
            main = document.clone();
        }
    }
    let mut item_list = vec![json!({ "part": "", "kind": kind, "name": record.name, "lang": item_lang(store, key), "pathList": record.path_list, "data": secret_cut(&kind, &main) })];
    let mut other_list: Vec<&crate::workspace::Record> = workspace.records(None);
    other_list.sort_by(|one, other| one.key.cmp(&other.key));
    for one in other_list {
        let Some(part) = part_of(&kind, key, &one.key, is_temp).filter(|part| !part.is_empty()) else { continue };
        let data = workspace.data(&one.key)?.unwrap_or(Value::Null);
        if part == draft && !data.get("document").is_some_and(Value::is_object) {
            // a draft holding nothing is no change
            continue;
        }
        item_list.push(json!({ "part": part, "kind": one.kind, "name": one.name, "lang": item_lang(store, &one.key), "pathList": one.path_list, "data": secret_cut(&one.kind, &data) }));
    }
    let folder = if record.folder.is_empty() { "real".to_string() } else { record.folder.clone() };
    let file_list: Vec<Value> = if declared.is_run_file {
        run_file_list(&crate::run::report_file::run_dir_of(store, &folder, key))
            .into_iter()
            .map(|one| json!({ "path": one.path, "size": one.size, "source": one.source.to_string_lossy() }))
            .collect()
    } else {
        Vec::new()
    };
    let name = if !record.name.is_empty() { record.name.clone() } else { main.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| key.to_string()) };
    let need_list = need_list_of(store, key, &item_list);
    let held_by = held_by_of(store, &kind, key)?;
    let mut out = Map::new();
    out.insert("format".into(), json!(PACK_FORMAT));
    out.insert("kind".into(), json!(kind));
    out.insert("name".into(), json!(name));
    out.insert("key".into(), json!(key));
    out.insert("toolList".into(), json!(declared.tool_list));
    out.insert("written".into(), json!({ "time": time_now(), "by": "db-migration-tool", "version": crate::TOOL_VERSION, "folder": folder }));
    if let Some(held_by) = held_by {
        out.insert("heldBy".into(), held_by);
    }
    out.insert("needList".into(), Value::Array(need_list));
    out.insert("itemList".into(), Value::Array(item_list));
    if !file_list.is_empty() {
        out.insert("fileList".into(), Value::Array(file_list));
    }
    if include_secret && kind == "connection" {
        let secret = store.secret_read(key)?;
        if !secret.is_empty() {
            out.insert("secret".into(), Value::Object(secret));
        }
    }
    Ok(Pack::of(Value::Object(out)))
}

/// what a pack holds, whenever and from wherever it was written: two packs of one hash are the same resource as it was
pub fn pack_hash(pack: &Value) -> String {
    let item_list: Vec<Value> = pack
        .get("itemList")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .map(|one| json!({ "part": one.get("part").cloned().unwrap_or(Value::Null), "kind": one.get("kind").cloned().unwrap_or(Value::Null), "name": one.get("name").cloned().unwrap_or(Value::Null), "data": one.get("data").cloned().unwrap_or(Value::Null) }))
        .collect();
    crate::fileio::hash_data(&json!({ "kind": pack.get("kind").cloned().unwrap_or(Value::Null), "itemList": item_list }))
}

/// a file holding a main item alone (of the format its kind declares) as a pack of that kind: its key a new id,
/// its name what it says of itself
pub fn pack_of_bare(value: &Value, kind: &str) -> Result<Value> {
    let declared = kind_declared(kind)?;
    let key = id_new();
    let name = [value.get("name"), value.get("exec").and_then(|exec| exec.get("name"))].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| declared.label.to_string());
    Ok(json!({
        "format": PACK_FORMAT, "kind": kind, "name": name, "key": key, "toolList": declared.tool_list, "written": { "format": value.get("format").cloned().unwrap_or(Value::Null) },
        "needList": [], "itemList": [{ "part": "", "kind": kind, "name": name, "lang": declared.lang, "pathList": [path_of(kind, &key, "")?], "data": value }],
    }))
}

/// a pack read from a file, checked: refused when it is no resource file of the tool
pub fn pack_check(value: Value, what: &str) -> Result<Value> {
    let mut value = match kind_of_bare(&value) {
        Some(bare) => pack_of_bare(&value, bare)?,
        None => value,
    };
    if !value.is_object() || value.get("format").and_then(Value::as_str) != Some(PACK_FORMAT) {
        let said = value.get("format").filter(|one| truthy(Some(one))).map(py_str);
        return Err(invalid(format!("{what} is no resource file of db-migration-tool (format {PACK_FORMAT}){}", said.map(|said| format!(": it says format {said}")).unwrap_or_default())));
    }
    let kind = value.get("kind").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let declared = kind_declared(&kind)?;
    let item_list = value.get("itemList").and_then(Value::as_array).cloned();
    let first_part = item_list.as_ref().and_then(|list| list.first()).filter(|one| one.is_object()).map(|one| one.get("part").cloned().unwrap_or(Value::Null));
    if !matches!(first_part, Some(Value::Null)) && first_part.as_ref().and_then(Value::as_str) != Some("") {
        return Err(invalid(format!("{what} holds no main item (itemList, its first item of part \"\")")));
    }
    let mut part_seen: Vec<String> = Vec::new();
    let mut checked = Vec::new();
    for mut one in item_list.unwrap_or_default() {
        if !one.is_object() || !one.get("kind").and_then(Value::as_str).is_some_and(|kind| !kind.is_empty()) {
            return Err(invalid(format!("{what}: every item says its kind")));
        }
        let part = one.get("part").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if part_seen.contains(&part) {
            return Err(invalid(format!("{what}: the part {} is there twice", if part.is_empty() { "(main)" } else { &part })));
        }
        part_seen.push(part.clone());
        if !part.is_empty() && !(part.len() > 1 && part.starts_with('.') && part[1..].chars().all(|one| one.is_ascii_alphanumeric() || "_.-".contains(one))) {
            return Err(invalid(format!("{what}: {part} is no part of a key")));
        }
        one["part"] = json!(part);
        checked.push(one);
    }
    value["itemList"] = Value::Array(checked);
    if value.get("key").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim().is_empty() {
        return Err(invalid(format!("{what} says no key of its resource")));
    }
    let need_list: Vec<Value> = value.get("needList").and_then(Value::as_array).into_iter().flatten().filter(|one| one.is_object() && truthy(one.get("key"))).cloned().collect();
    value["needList"] = Value::Array(need_list);
    if !value.get("heldBy").is_some_and(Value::is_object) {
        value.as_object_mut().map(|map| map.shift_remove("heldBy"));
    }
    let file_list = value.get("fileList").filter(|one| truthy(Some(one))).and_then(Value::as_array).cloned().unwrap_or_default();
    if !file_list.is_empty() && !declared.is_run_file {
        return Err(invalid(format!("{what}: a {} carries no files", declared.label.to_lowercase())));
    }
    for one in &file_list {
        // a path climbing out of the folder it is placed in, or naming the disk, is never followed
        let path = one.get("path").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if !one.is_object() || !is_file_path(&path) {
            let said = if one.is_object() { one.get("path").map(py_str).unwrap_or_else(|| "None".into()) } else { py_str(one) };
            return Err(invalid(format!("{what}: {said} is no path of a file it may carry")));
        }
    }
    if !file_list.is_empty() {
        value["fileList"] = Value::Array(
            file_list
                .iter()
                .map(|one| {
                    let mut out = json!({ "path": text_of(&one["path"]), "size": one.get("size").and_then(Value::as_i64).unwrap_or(0) });
                    if let Some(source) = one.get("source").filter(|one| truthy(Some(one))) {
                        out["source"] = source.clone();
                    }
                    out
                })
                .collect(),
        );
    }
    Ok(value)
}

/// the bytes of a file a pack carries: from where it lies (a pack built here), else from the zip it was read from
pub fn pack_file_bytes(pack: &Pack, one: &Value) -> Result<Vec<u8>> {
    let path = one.get("path").map(text_of).unwrap_or_default();
    if let Some(source) = one.get("source").and_then(Value::as_str).filter(|one| !one.is_empty()) {
        return std::fs::read(source).map_err(|error| crate::fileio::disk_error(Path::new(source), error));
    }
    let Some(zip) = &pack.zip else { return Err(invalid(format!("the file {path} of the pack is nowhere to read"))) };
    dmt_pack::read::zip_file_get(zip, &format!("{RUN_FILE_FOLDER}/{path}")).ok_or_else(|| invalid(format!("the file {path} of the pack is nowhere to read")))
}

/// the files a pack carries written into a folder (its run folder), each where its path says and never outside it
pub fn pack_file_place(pack: &Pack, folder: &Path) -> Result<usize> {
    let mut count = 0;
    for one in pack.file_list() {
        let path = one.get("path").map(text_of).unwrap_or_default();
        if !is_file_path(&path) {
            return Err(invalid(format!("{path} lies outside the folder a file is placed in")));
        }
        let target = path.split('/').fold(folder.to_path_buf(), |dir, part| dir.join(part));
        file_write_whole(&target, &pack_file_bytes(pack, &one)?)?;
        count += 1;
    }
    Ok(count)
}

/// the text of the yaml container: the header (of a held kind, its own) and the pack, over the text before
pub fn pack_text_build(pack: &Value, text_before: Option<&str>) -> crate::yaml_text::YamlText {
    let written = yaml_text_write(pack, text_before);
    if text_before.is_some() {
        return written;
    }
    let declared = pack.get("kind").and_then(Value::as_str).and_then(file_kind);
    let header = match declared.filter(|one| !one.held_under.is_empty()) {
        Some(one) => HEADER_HELD.replace("{label}", &one.label.to_lowercase()),
        None => HEADER.to_string(),
    };
    crate::yaml_text::YamlText { text: header + &written.text, ..written }
}

/// The bytes of a file holding a pack, in a container, over what the file held before (its comments kept):
/// (bytes, { isKept, why, isTextBefore, isCommentLost })
pub fn pack_bytes_over(pack: &Pack, container: &str, before: Option<&[u8]>) -> Result<(Vec<u8>, Value)> {
    let file_list = pack.file_list();
    if container == "yaml" {
        if !file_list.is_empty() {
            let name = Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| "the resource".into());
            return Err(invalid(format!("{name} carries {} files of its run (every row's outcome): a YAML file holds none, so it is written as a zip", file_list.len())));
        }
        let text_before = before.filter(|data| container_of("", Some(data)) == "yaml").map(|data| String::from_utf8_lossy(data).into_owned());
        let written = pack_text_build(&pack.value, text_before.as_deref());
        let is_before = text_before.is_some();
        return Ok((written.text.into_bytes(), json!({ "isKept": written.is_kept, "why": written.why, "isTextBefore": is_before, "isCommentLost": is_before && !written.is_kept })));
    }
    let mut entry_before: Vec<(String, String)> = Vec::new();
    if let Some(data) = before.filter(|data| container_of("", Some(data)) == "zip") {
        if let Ok(list) = dmt_pack::read::zip_file_list(data, "the file") {
            entry_before = list.into_iter().filter(|(name, _)| name.ends_with(".yaml")).filter_map(|(name, bytes)| String::from_utf8(bytes).ok().map(|text| (name, text))).collect();
        }
    }
    let before_of = |name: &str| entry_before.iter().find(|(one, _)| one == name).map(|(_, text)| text.as_str());
    // the manifest: the pack but its items, each item saying its file
    let mut manifest: Map<String, Value> = pack.value.as_object().into_iter().flatten().filter(|(key, _)| *key != "itemList" && !key.starts_with('_')).map(|(key, value)| (key.clone(), value.clone())).collect();
    if !file_list.is_empty() {
        manifest.insert("fileList".into(), Value::Array(file_list.iter().map(|one| json!({ "path": one["path"], "size": one.get("size").cloned().unwrap_or(json!(0)) })).collect()));
    }
    let mut kept_list: Vec<String> = Vec::new();
    let mut said_list = Vec::new();
    let mut entry_list: Vec<ZipEntry> = Vec::new();
    for one in pack.item_list() {
        let name = part_file(one.get("part").and_then(Value::as_str).unwrap_or(""), one.get("kind").and_then(Value::as_str).unwrap_or(""));
        let mut said: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| *key != "data").map(|(key, value)| (key.clone(), value.clone())).collect();
        said.insert("file".into(), json!(name));
        said_list.push(Value::Object(said));
        let data = one.get("data").cloned().unwrap_or(Value::Null);
        let text = if name.ends_with(".json") {
            json_text(&data, Some(1), false) + "\n"
        } else {
            let written = yaml_text_write(&data, before_of(&name));
            if !written.is_kept && before_of(&name).is_some() {
                kept_list.push(written.why.clone());
            }
            written.text
        };
        entry_list.push(ZipEntry::bytes(name, text.into_bytes()));
    }
    manifest.insert("itemList".into(), Value::Array(said_list));
    let head = pack_text_build(&Value::Object(manifest), before_of(MANIFEST_FILE));
    if !head.is_kept && before_of(MANIFEST_FILE).is_some() {
        kept_list.push(head.why.clone());
    }
    entry_list.insert(0, ZipEntry::bytes(MANIFEST_FILE, head.text.into_bytes()));
    for one in &file_list {
        let path = one.get("path").map(text_of).unwrap_or_default();
        let name = format!("{RUN_FILE_FOLDER}/{path}");
        match one.get("source").and_then(Value::as_str).filter(|one| !one.is_empty()) {
            Some(source) => entry_list.push(ZipEntry { name, data: ZipData::File(PathBuf::from(source)) }),
            None => entry_list.push(ZipEntry::bytes(name, pack_file_bytes(pack, one)?)),
        }
    }
    let is_before = !entry_before.is_empty();
    let why = kept_list.first().cloned().unwrap_or_else(|| if is_before { String::new() } else { "no file before: written as the tool writes it".into() });
    Ok((zip_write(&entry_list)?, json!({ "isKept": is_before && kept_list.is_empty(), "why": why, "isTextBefore": is_before, "isCommentLost": !kept_list.is_empty() })))
}

/// the entries of a zip, folders left out, whatever their names: (name, bytes)
fn zip_entry_list(data: &[u8]) -> std::result::Result<Vec<(String, Vec<u8>)>, String> {
    use std::io::Read;
    let mut archive = zip::ZipArchive::new(std::io::Cursor::new(data)).map_err(|error| error.to_string())?;
    let mut out = Vec::new();
    for index in 0..archive.len() {
        let mut file = archive.by_index(index).map_err(|error| error.to_string())?;
        let name = file.name().map_err(|error| error.to_string())?.to_string();
        if name.ends_with('/') {
            continue;
        }
        let mut bytes = Vec::new();
        file.read_to_end(&mut bytes).map_err(|error| error.to_string())?;
        out.push((name, bytes));
    }
    Ok(out)
}

/// a JSON text (a report a version before wrote) read as JSON; None when it is none
fn json_or_none(text: &str) -> Option<Value> {
    serde_json::from_str(text).ok()
}

/// (the pack a file holds, its container), checked
pub fn pack_from_bytes(data: &[u8], what: &str) -> Result<(Pack, &'static str)> {
    let container = container_of("", Some(data));
    if container == "yaml" {
        let text = String::from_utf8(data.strip_prefix(b"\xef\xbb\xbf").unwrap_or(data).to_vec()).map_err(|error| invalid(format!("{what} does not read as YAML: {error}")))?;
        let value = if text.trim_start().starts_with('{') { json_or_none(&text) } else { None };
        let value = match value {
            Some(value) => value,
            None => yaml_text_read(&text).map_err(|error| invalid(format!("{what} does not read as YAML: {}", error.message)))?,
        };
        if truthy(value.get("fileList")) {
            return Err(invalid(format!("{what} says it carries files: only a zip does")));
        }
        return Ok((Pack::of(pack_check(value, what)?), container));
    }
    // every entry of the zip by its name, as a zip reader lists them: what the manifest names outside itself is refused
    // by the check of the pack, in its words
    let file_list = zip_entry_list(data).map_err(|error| invalid(format!("{what} is no readable zip: {error}")))?;
    let read_text = |name: &str| -> Result<String> {
        let bytes = file_list.iter().find(|(one, _)| one == name).map(|(_, bytes)| bytes.clone()).unwrap_or_default();
        String::from_utf8(bytes).map_err(|error| invalid(format!("{what}: an entry of the zip does not read: {error}")))
    };
    if !file_list.iter().any(|(name, _)| name == MANIFEST_FILE) {
        return Err(invalid(format!("{what} is a zip without {MANIFEST_FILE}: no resource file of db-migration-tool")));
    }
    let entry_error = |error: dmt_base::error::Error| invalid(format!("{what}: an entry of the zip does not read: {}", error.message));
    let mut manifest = yaml_text_read(&read_text(MANIFEST_FILE)?).map_err(entry_error)?;
    if !manifest.is_object() {
        return Err(invalid(format!("{what}: {MANIFEST_FILE} holds no manifest")));
    }
    let mut item_list = Vec::new();
    for one in manifest.get("itemList").and_then(Value::as_array).cloned().unwrap_or_default() {
        if !one.is_object() {
            continue;
        }
        let name = one.get("file").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if !file_list.iter().any(|(each, _)| *each == name) {
            let part = one.get("part").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "(main)".into());
            return Err(invalid(format!("{what}: the item {part} names {}, which the zip lacks", if name.is_empty() { "no file" } else { &name })));
        }
        let text = read_text(&name)?;
        let data_one = if name.ends_with(".json") {
            serde_json::from_str(&text).map_err(|error| invalid(format!("{what}: an entry of the zip does not read: {error}")))?
        } else {
            yaml_text_read(&text).map_err(entry_error)?
        };
        let mut said: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| *key != "file").map(|(key, value)| (key.clone(), value.clone())).collect();
        said.insert("data".into(), data_one);
        item_list.push(Value::Object(said));
    }
    manifest["itemList"] = Value::Array(item_list);
    for one in manifest.get("fileList").and_then(Value::as_array).cloned().unwrap_or_default() {
        let path = one.get("path").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if one.is_object() && is_file_path(&path) && !file_list.iter().any(|(name, _)| *name == format!("{RUN_FILE_FOLDER}/{path}")) {
            return Err(invalid(format!("{what}: it says it carries {path}, which the zip lacks")));
        }
    }
    let value = pack_check(manifest, what)?;
    // its files are read from the zip when they are placed, never all at once
    let zip = (!Pack::of(value.clone()).file_list().is_empty()).then(|| Arc::new(data.to_vec()));
    Ok((Pack { value, zip }, container))
}

// ---------- another key

fn is_word_byte(byte: u8) -> bool {
    byte.is_ascii_alphanumeric()
}

/// a text with every place naming a key written with another (a token of letters and digits: one inside other
/// words is no key)
fn text_rekey(text: &str, before: &str, after: &str) -> String {
    if !text.contains(before) {
        return text.to_string();
    }
    let bytes = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    let mut at = 0;
    while let Some(found) = text[at..].find(before) {
        let start = at + found;
        let end = start + before.len();
        let is_alone = (start == 0 || !is_word_byte(bytes[start - 1])) && (end == bytes.len() || !is_word_byte(bytes[end]));
        if is_alone {
            out.push_str(&text[at..start]);
            out.push_str(after);
            at = end;
        } else {
            // looked at again from the next character, as a regular expression goes on
            let next = start + text[start..].chars().next().map(char::len_utf8).unwrap_or(1);
            out.push_str(&text[at..next]);
            at = next;
        }
    }
    out.push_str(&text[at..]);
    out
}

/// a value with every place naming a key written with another: a string equal to it, a key under it
/// (before.scope.x), a path through it (/database/before/canvas/x); mapping keys too
pub fn value_rekey(value: &Value, before: &str, after: &str) -> Value {
    if before == after {
        return value.clone();
    }
    match value {
        Value::String(text) => Value::String(text_rekey(text, before, after)),
        Value::Object(map) => Value::Object(map.iter().map(|(key, one)| (text_rekey(key, before, after), value_rekey(one, before, after))).collect()),
        Value::Array(list) => Value::Array(list.iter().map(|one| value_rekey(one, before, after)).collect()),
        other => other.clone(),
    }
}

/// the pack of the resource under another key: its items, their paths and what they say of it
pub fn pack_rekey(pack: &Pack, after: &str) -> Pack {
    let before = pack.key();
    if before == after {
        return pack.clone();
    }
    let mut value = pack.value.clone();
    value["itemList"] = Value::Array(
        pack.item_list()
            .into_iter()
            .map(|mut one| {
                one["pathList"] = value_rekey(one.get("pathList").filter(|one| truthy(Some(one))).unwrap_or(&json!([])), &before, after);
                one["data"] = value_rekey(one.get("data").unwrap_or(&Value::Null), &before, after);
                one
            })
            .collect(),
    );
    value["key"] = json!(after);
    value["keyBefore"] = json!(before);
    Pack { value, zip: pack.zip.clone() }
}

/// the kinds a file may hold, by name (the order python declares them)
pub fn kind_name_list() -> Vec<&'static str> {
    FILE_KIND.iter().map(|one| one.kind).collect()
}

/// the largest file read as a pack
const PACK_SIZE_MAX: u64 = 2 * 1024 * 1024 * 1024;

/// (bytes, file name, real path) of a pack named by its path, or given as its bytes (base64: a browser has no path);
/// no real path for bytes
pub fn source_bytes(path: Option<&Value>, content: Option<&Value>, name: Option<&Value>) -> Result<(Vec<u8>, String, Option<PathBuf>)> {
    use base64::Engine;
    if let Some(path) = path.filter(|one| truthy(Some(one))) {
        let said = text_of(path);
        let real = crate::fileio::path_real(&said);
        if !real.is_file() {
            return Err(not_found(format!("there is no file {said}")));
        }
        let base = real.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default();
        if std::fs::metadata(&real).map(|meta| meta.len()).unwrap_or(0) > PACK_SIZE_MAX {
            return Err(invalid(format!("{base} is larger than a pack may be")));
        }
        let data = std::fs::read(&real).map_err(|error| crate::fileio::disk_error(&real, error))?;
        return Ok((data, base, Some(real)));
    }
    let Some(content) = content.filter(|one| !one.is_null()) else { return Err(invalid("a pack is named by its path, or given as its content (base64)")) };
    let data = base64::engine::general_purpose::STANDARD.decode(text_of(content).as_bytes()).map_err(|_| invalid("the content of a pack is given as base64"))?;
    Ok((data, name.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), None))
}

/// the name of the file of a resource in a pack: resource/{kind}/{key}.zip | .yaml
pub fn resource_file_name(kind: &str, key: &str, container: &str) -> String {
    format!("resource/{kind}/{key}{}", extension_of(container))
}

/// a file written whole: to a file beside it ({path}.tmp), flushed, renamed over it
pub fn file_write_whole(path: &Path, data: &[u8]) -> Result<()> {
    use std::io::Write;
    let disk = |error: std::io::Error| crate::fileio::disk_error(path, error);
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(disk)?;
    }
    let temporary = PathBuf::from(format!("{}.tmp", path.display()));
    let written = (|| {
        let mut file = std::fs::File::create(&temporary)?;
        file.write_all(data)?;
        file.flush()?;
        file.sync_all()?;
        std::fs::rename(&temporary, path)
    })();
    if temporary.exists() {
        let _ = std::fs::remove_file(&temporary);
    }
    written.map_err(disk)
}

/// python's os.path.splitext: (stem, extension), the extension from the last dot of the name on, never a
/// dot the name begins with
pub fn splitext(text: &str) -> (&str, &str) {
    let name_start = text.rfind(['/', '\\']).map(|at| at + 1).unwrap_or(0);
    let name = &text[name_start..];
    match name.rfind('.').filter(|at| *at > 0 && !name[..*at].chars().all(|one| one == '.')) {
        Some(at) => text.split_at(name_start + at),
        None => (text, ""),
    }
}

/// the file beside another: plan.zip -> plan-back.zip
pub fn side_path(path: &Path, word: &str) -> PathBuf {
    let text = path.to_string_lossy();
    let (stem, extension) = splitext(&text);
    PathBuf::from(format!("{stem}{word}{extension}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_path_beside_another_is_named_as_python_names_it() {
        assert_eq!(side_path(Path::new("/a/plan.zip"), "-back"), PathBuf::from("/a/plan-back.zip"));
        assert_eq!(side_path(Path::new("/a.b/plan"), "-back"), PathBuf::from("/a.b/plan-back"));
        assert_eq!(side_path(Path::new("/a/.zip"), "-back"), PathBuf::from("/a/.zip-back"));
        assert_eq!(side_path(Path::new("/a/x.tar.zip"), "-back"), PathBuf::from("/a/x.tar-back.zip"));
        assert!(is_file_path("journal.jsonl") && is_file_path("outcome/a-1/b_2.json"));
        assert!(!is_file_path("../x") && !is_file_path("a/./b") && !is_file_path("a b") && !is_file_path("a//b"));
        assert_eq!(part_file("", "check-report"), "item/check-report.yaml");
        assert_eq!(part_file(".plan", "check-report-plan"), "item/plan.yaml");
        assert_eq!(part_file(".scope.ab", "scope"), "item/scope/ab.yaml");
        assert_eq!(part_file(".canvas.x", "canvas"), "item/canvas/x.json");
    }
}
