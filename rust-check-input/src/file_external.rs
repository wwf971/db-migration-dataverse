//! A pack opened as External (`dmt/file/file_external.py`, `dmt/api/api_file.py`; doc/dmt_impl_file.md#external): the
//! resources of a pack worked on where the file is, **the file staying the truth**. It is read and written in the
//! container of every pack (pack.rs), so it is here beside it.
//!
//! ```text
//! {file}                 plan.zip         what is saved: written by Save alone
//! {stem}-temp{ext}       plan-temp.zip    what is changed and not saved yet: written after every call that changed
//!                                         a resource of it; opened again later, it is taken up
//! {stem}-back{ext}       plan-back.zip    what the file held before the last Save
//! {workspace}/external/{id}.yaml          that the file is open here: where it is, what it holds (the registry)
//! the data folder external/{id}           where the items of its resources are while it is open
//! ```
//!
//! A locked pack is opened read only: Save refuses, and Save As writes an unlocked copy (copiedFrom). A resource
//! file of a version before packs is opened too, and saved only as a pack (Save As). After a call that wrote, the
//! temp file of every open file whose data folder changed is written (external_sync, given the registry of the apis
//! by rust-core `hook.rs`).

use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};
use sha1::{Digest, Sha1};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{text_at, text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::data_folder::{registry_get, registry_list};
use dmt_core::file_import::{key_for, need_resolve, pack_place};
use dmt_core::file_kind::{TOOL_LIST, draft_of, file_kind, kind_declared, kind_list, path_of, tool_label, tool_takes};
use dmt_core::file_pack::{Pack, file_write_whole, pack_build, pack_bytes_over, pack_hash, pack_rekey, resource_file_name, side_path};
use dmt_core::ids::{id_new, time_now};
use dmt_core::pack_entry::TYPE_RESOURCE;
use dmt_core::project::{Project, project_of};
use dmt_core::resource::Store;
use dmt_core::workspace::{Put, PutMode, folder_is_external};
use dmt_pack::{MANIFEST_NAME, write::HEADER};

use crate::pack::{pack_bytes, pack_read};

const REGISTRY_FOLDER: &str = "external";
const REGISTRY_HEADER: &str = "a pack opened as External in this workspace (doc/dmt_impl_file.md#external): the file is the truth";
const TEMP_WORD: &str = "-temp";
const BACK_WORD: &str = "-back";
const STALE_WORD: &str = "-temp-stale";
const FORMAT_PACK: &str = "pack";
const FORMAT_RESOURCE_FILE: &str = "resource-file";

fn folder_of_id(file_id: &str) -> String {
    format!("{REGISTRY_FOLDER}/{file_id}")
}

fn id_of_folder(folder: &str) -> String {
    if folder_is_external(folder) { folder["external/".len()..].to_string() } else { String::new() }
}

fn write_guard() -> Result<()> {
    drop(react_doc_core::lock::write_begin().map_err(dmt_core::workspace::core_error)?);
    Ok(())
}

fn bytes_hash(data: &[u8]) -> String {
    hex_of(&Sha1::digest(data))
}

fn hex_of(bytes: &[u8]) -> String {
    bytes.iter().map(|one| format!("{one:02x}")).collect()
}

fn mtime_ns(meta: &std::fs::Metadata) -> u64 {
    meta.modified().ok().and_then(|time| time.duration_since(std::time::UNIX_EPOCH).ok()).map(|one| one.as_nanos() as u64).unwrap_or(0)
}

/// { size, mtimeNs } of a file; None when there is none
fn stat_of(path: &Path) -> Option<Value> {
    let meta = std::fs::metadata(path).ok()?;
    Some(json!({ "size": meta.len(), "mtimeNs": mtime_ns(&meta) }))
}

fn bytes_of(path: &Path) -> Option<Vec<u8>> {
    std::fs::read(path).ok()
}

fn path_of_entry(entry: &Value) -> PathBuf {
    PathBuf::from(text_at(entry, "path"))
}

fn file_name_of(path: &Path) -> String {
    path.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default()
}

// ---------- the registry: which files are open here

fn registry_put(project: &Project, entry: &mut Value) -> Result<()> {
    write_guard()?;
    // the first resource is said as the entry's own too: what a reader of one resource a file asks
    let first = entry.get("resourceList").and_then(Value::as_array).and_then(|list| list.first()).cloned().unwrap_or_else(|| json!({}));
    let kind = [text_at(&first, "kind"), text_at(entry, "kind")].into_iter().find(|one| !one.is_empty()).unwrap_or("").to_string();
    let key = [text_at(&first, "key"), text_at(entry, "key")].into_iter().find(|one| !one.is_empty()).unwrap_or("").to_string();
    entry["kind"] = json!(kind);
    entry["key"] = json!(key);
    let path = project.path(&[REGISTRY_FOLDER, &format!("{}.yaml", text_at(entry, "id"))]);
    dmt_core::fileio::yaml_write_atomic(&path, entry, REGISTRY_HEADER)
}

fn registry_remove(project: &Project, file_id: &str) -> Result<()> {
    write_guard()?;
    let _ = std::fs::remove_file(project.path(&[REGISTRY_FOLDER, &format!("{file_id}.yaml")]));
    Ok(())
}

/// the open file a key of the workspace lies in (a resource's or a part's); None when it lies in none
fn entry_of_key(store: &Store, key: &str) -> Option<Value> {
    let record = store.workspace.record(key).or_else(|| store.workspace.record(key.split('.').next().unwrap_or("")))?;
    if !folder_is_external(&record.folder) {
        return None;
    }
    registry_get(&store.project, &id_of_folder(&record.folder))
}

fn entry_require(store: &Store, key: &str) -> Result<Value> {
    entry_of_key(store, key).ok_or_else(|| not_found(format!("{key} lies in no file opened as External")))
}

fn resource_list_of(entry: &Value) -> Vec<Value> {
    entry.get("resourceList").and_then(Value::as_array).cloned().unwrap_or_default()
}

/// the resources of the file still in the workspace (one removed while the file is open is gone from it)
fn present(store: &Store, entry: &Value) -> Vec<Value> {
    resource_list_of(entry).into_iter().filter(|one| store.workspace.has(text_at(one, "key"))).collect()
}

// ---------- the data folder

/// what changes when an item of the data folder is written: every item file and list under it
fn folder_signature(store: &Store, folder: &str) -> Value {
    let root = store.workspace.folder_dir(folder);
    let mut out: Vec<(String, u64, u64)> = Vec::new();
    fn walk(root: &Path, dir: &Path, out: &mut Vec<(String, u64, u64)>) {
        let Ok(read) = std::fs::read_dir(dir) else { return };
        for one in read.flatten() {
            let path = one.path();
            if path.is_dir() {
                walk(root, &path, out);
                continue;
            }
            let name = one.file_name().to_string_lossy().into_owned();
            if name != "item.yaml" && name != "item-list.yaml" {
                continue;
            }
            let Ok(meta) = std::fs::metadata(&path) else { continue };
            let relative = path.strip_prefix(root).map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
            out.push((relative, mtime_ns(&meta), meta.len()));
        }
    }
    if !root.as_os_str().is_empty() {
        walk(&root, &root, &mut out);
    }
    out.sort();
    Value::Array(out.into_iter().map(|(path, time, size)| json!([path, time, size])).collect())
}

fn folder_clear(store: &mut Store, entry: &Value) -> Result<()> {
    let folder = text_at(entry, "folder").to_string();
    store.workspace.folder_clear(&folder)?;
    // the run folders of what it holds (a report's execution as it was): taken away with it
    let mut run = store.project.path(&["run"]);
    for part in folder.split('/') {
        run = run.join(part);
    }
    let _ = std::fs::remove_dir_all(run);
    let mut by_id = store.workspace.metadata()?.get("databaseById").and_then(Value::as_object).cloned().unwrap_or_default();
    let dropped: Vec<String> = resource_list_of(entry).iter().filter(|one| text_at(one, "kind") == "database" && by_id.contains_key(text_at(one, "key"))).map(|one| text_at(one, "key").to_string()).collect();
    if !dropped.is_empty() {
        for key in dropped {
            by_id.shift_remove(&key);
        }
        let mut patch = Map::new();
        patch.insert("databaseById".into(), Value::Object(by_id));
        let Store { project, workspace } = store;
        workspace.metadata_set(project, &patch)?;
    }
    Ok(())
}

/// the resources of a pack read into the data folder of the file (made first), each under its key here
fn place_all(store: &mut Store, entry: &Value, pack_list: &[Pack]) -> Result<()> {
    let folder = text_at(entry, "folder").to_string();
    {
        let Store { project, workspace } = store;
        workspace.folder_ensure(project, &folder)?;
    }
    // a pack read names each by its key in the file; a temp written here, by its key here
    let resource_list = resource_list_of(entry);
    let key_of = |said: &str| -> Option<String> {
        resource_list.iter().find(|one| text_at(one, "keyInFile") == said).or_else(|| resource_list.iter().find(|one| text_at(one, "key") == said)).map(|one| text_at(one, "key").to_string())
    };
    for pack in pack_list {
        if let Some(key) = key_of(&pack.key()) {
            pack_place(store, &pack_rekey(pack, &key), &folder, Some(&key))?;
        }
    }
    Ok(())
}

fn content_hash(store: &Store, entry: &Value) -> Result<String> {
    let mut list = Vec::new();
    for one in present(store, entry) {
        let key = text_at(&one, "key");
        list.push(json!([text_at(&one, "kind"), key, pack_hash(&pack_build(store, key, true)?.value)]));
    }
    Ok(dmt_core::fileio::hash_data(&Value::Array(list)))
}

// ---------- the file read

struct FileRead {
    format: &'static str,
    pack_list: Vec<Pack>,
    file_by_key: Vec<(String, String)>,
    name_by_key: Vec<(String, String)>,
    manifest: Value,
    integrity: Value,
    data: Vec<u8>,
}

/// What a file opened holds. Refused, in words, when it holds what the main mode does not work on (a resource of
/// the input tool, a thing of a plugin), or an entry that does not read: it is imported instead
fn file_read(data: Vec<u8>, file_name: &str) -> Result<FileRead> {
    let read = pack_read(&data, file_name)?;
    let resource_list = read.value["resourceList"].as_array().cloned().unwrap_or_default();
    if !resource_list.is_empty() || read.carried.iter().any(|one| one.entry_type() != TYPE_RESOURCE) {
        return Err(invalid(format!("{file_name} holds things of Migration check input or of a plugin: it is imported, not opened (Import…)")));
    }
    if let Some(first) = read.value["refusedList"].as_array().and_then(|list| list.first()) {
        return Err(invalid(format!("{file_name}: {} does not read ({}): import it to take the rest", text_of(first.get("file").unwrap_or(&Value::Null)), text_of(first.get("why").unwrap_or(&Value::Null)))));
    }
    let order: Vec<String> = read.value["entryOrder"].as_array().into_iter().flatten().map(text_of).collect();
    let ordered: Vec<&dmt_core::pack_entry::Carried> = order.iter().filter_map(|id| read.carried.iter().find(|one| one.id() == *id)).collect();
    if ordered.is_empty() {
        return Err(invalid(format!("{file_name} holds nothing to open")));
    }
    Ok(FileRead {
        format: if truthy(read.value.get("isResourceFile")) { FORMAT_RESOURCE_FILE } else { FORMAT_PACK },
        pack_list: ordered.iter().map(|one| one.pack.clone().expect("a resource carries its pack")).collect(),
        file_by_key: ordered.iter().map(|one| (one.key(), text_at(&one.said, "file").to_string())).collect(),
        name_by_key: ordered.iter().map(|one| (one.key(), one.name())).collect(),
        manifest: read.value["manifest"].clone(),
        integrity: read.value["integrity"].clone(),
        data,
    })
}

fn file_read_path(path: &Path) -> Result<FileRead> {
    let Some(data) = bytes_of(path) else { return Err(not_found(format!("there is no file {}", path.display()))) };
    file_read(data, &file_name_of(path))
}

// ---------- what is said of an open file

fn is_locked(entry: &Value) -> bool {
    truthy(entry.get("integrity").and_then(|one| one.get("isLocked")))
}

/// nothing is saved into it: a locked pack, or one of kinds read only alone (a report)
fn is_read_only(entry: &Value) -> bool {
    is_locked(entry) || resource_list_of(entry).iter().all(|one| file_kind(text_at(one, "kind")).is_some_and(|declared| declared.is_read_only))
}

/// an open file as the app shows it
fn state_of(store: &Store, entry: &Value, key: &str) -> Value {
    let path = path_of_entry(entry);
    let stat = stat_of(&path);
    let is_missing = stat.is_none();
    let file = entry.get("file").cloned().unwrap_or_else(|| json!({}));
    let mut is_changed = false;
    if let Some(stat) = &stat {
        if stat["size"] != file.get("size").cloned().unwrap_or(Value::Null) || stat["mtimeNs"] != file.get("mtimeNs").cloned().unwrap_or(Value::Null) {
            is_changed = bytes_of(&path).is_none_or(|data| Some(bytes_hash(&data).as_str()) != file.get("hash").and_then(Value::as_str));
        }
    }
    let mut resource_list: Vec<Value> = Vec::new();
    for one in resource_list_of(entry) {
        let Some(record) = store.workspace.record(text_at(&one, "key")) else { continue };
        let kind = text_at(&one, "kind");
        let declared = file_kind(kind);
        let name = [record.name.as_str(), text_at(&one, "name"), text_at(&one, "key")].into_iter().find(|said| !said.is_empty()).unwrap_or("").to_string();
        resource_list.push(json!({
            "kind": kind, "kindLabel": declared.map(|one| one.label).unwrap_or(kind), "key": text_at(&one, "key"), "name": name,
            "path": if declared.is_some() { path_of(kind, text_at(&one, "key"), "").unwrap_or_default() } else { String::new() },
        }));
    }
    let shown = resource_list.iter().find(|one| !key.is_empty() && (text_at(one, "key") == key || key.starts_with(&format!("{}.", text_at(one, "key"))))).or(resource_list.first()).cloned();
    let mut tool_list: Vec<String> = resource_list_of(entry).iter().flat_map(|one| file_kind(text_at(one, "kind")).map(|declared| declared.tool_list.iter().map(|tool| tool.to_string()).collect::<Vec<_>>()).unwrap_or_default()).collect();
    tool_list.sort();
    tool_list.dedup();
    let shown_said = |field: &str| shown.as_ref().map(|one| text_at(one, field).to_string()).filter(|one| !one.is_empty());
    let format = text_at(entry, "format");
    let mut out = json!({
        "id": entry["id"], "path": path, "fileName": file_name_of(&path), "dir": path.parent().map(Path::to_path_buf).unwrap_or_default(), "folder": entry["folder"], "format": format,
        "container": if format == FORMAT_PACK { "zip".to_string() } else { Some(text_at(entry, "container").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| "yaml".into()) },
        "packName": text_at(entry, "name"),
        "kind": shown_said("kind").unwrap_or_else(|| text_at(entry, "kind").to_string()), "kindLabel": shown_said("kindLabel").unwrap_or_default(),
        "key": shown_said("key").unwrap_or_else(|| text_at(entry, "key").to_string()), "name": shown_said("name").unwrap_or_else(|| text_at(entry, "name").to_string()),
        "resourcePath": shown_said("path").unwrap_or_default(), "resourceList": resource_list,
        "isUnsaved": truthy(entry.get("temp")), "isChangedOnDisk": is_changed || is_missing, "isMissing": is_missing,
        "isReadOnly": is_read_only(entry), "isLocked": is_locked(entry), "integrity": entry.get("integrity").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "isLocked": false })),
        "isResourceFile": format == FORMAT_RESOURCE_FILE, "tempPath": side_path(&path, TEMP_WORD), "backPath": side_path(&path, BACK_WORD),
        "hasBack": side_path(&path, BACK_WORD).is_file(), "timeOpened": entry.get("timeOpened").cloned().unwrap_or(Value::Null), "timeSaved": entry.get("timeSaved").cloned().unwrap_or(Value::Null),
        "toolList": tool_list, "isDraftKind": resource_list_of(entry).iter().any(|one| !draft_of(text_at(one, "kind")).is_empty()),
    });
    if let Some(error) = entry.get("syncError").filter(|one| truthy(Some(one))) {
        out["syncError"] = error.clone();
    }
    out
}

fn file_list(store: &mut Store) -> Result<Vec<Value>> {
    external_sync(store, "");
    Ok(registry_list(&store.project).iter().map(|entry| state_of(store, entry, "")).collect())
}

fn file_state(store: &mut Store, key: &str) -> Result<Value> {
    let entry = entry_require(store, key)?;
    external_sync(store, text_at(&entry, "id"));
    Ok(state_of(store, &entry_require(store, key)?, key))
}

// ---------- opening

fn tool_refusal(kind: &str, tool_list: &[String]) -> String {
    let declared = file_kind(kind);
    let taker = declared.map(|one| one.tool_list.iter().map(|tool| tool_label(tool).to_string()).collect::<Vec<_>>().join(", ")).unwrap_or_default();
    let asking = tool_list.iter().map(|tool| tool_label(tool).to_string()).collect::<Vec<_>>().join(" and ");
    let label = declared.map(|one| one.label.to_string()).unwrap_or_else(|| kind.to_string()).to_lowercase();
    format!("{asking} does not take a {label}: {}", if taker.is_empty() { "no tool takes it".to_string() } else { format!("open it in {taker}") })
}

/// the resources of a pack opened as External: { ...state, isAlreadyOpen, isRecovered, staleTempPath?, needList }
fn file_open(store: &mut Store, path: &str, tool: &str, tool_list: Option<&Value>) -> Result<Value> {
    if path.trim().is_empty() {
        return Err(invalid("a file is opened by its path"));
    }
    let real = dmt_core::fileio::path_real(path);
    for entry in registry_list(&store.project) {
        if dmt_core::fileio::path_real(text_at(&entry, "path")) == real {
            let mut out = state_of(store, &entry, "");
            out["isAlreadyOpen"] = json!(true);
            out["isRecovered"] = json!(false);
            out["needList"] = json!([]);
            return Ok(out);
        }
    }
    let read = file_read_path(&real)?;
    let tools: Vec<String> = match tool_list.and_then(Value::as_array).filter(|list| !list.is_empty()) {
        Some(list) => list.iter().map(text_of).collect(),
        None if !tool.is_empty() => vec![tool.to_string()],
        None => Vec::new(),
    };
    for pack in &read.pack_list {
        let declared = kind_declared(&pack.kind())?;
        if !declared.is_external {
            return Err(invalid(format!("a {} is not opened as External: import it", declared.label.to_lowercase())));
        }
        if !tools.is_empty() && !tools.iter().any(|one| tool_takes(&pack.kind(), one)) {
            return Err(invalid(tool_refusal(&pack.kind(), &tools)));
        }
    }
    write_guard()?;
    let file_id = id_new();
    let mut resource_list: Vec<Value> = Vec::new();
    let mut taken: Vec<String> = Vec::new();
    for pack in &read.pack_list {
        let mut key = key_for(store, pack);
        while taken.contains(&key) {
            key = id_new();
        }
        taken.push(key.clone());
        let in_file = pack.key();
        let name = read.name_by_key.iter().find(|(one, _)| *one == in_file).map(|(_, name)| name.clone()).filter(|one| !one.is_empty()).unwrap_or_else(|| pack.name());
        let file = read.file_by_key.iter().find(|(one, _)| *one == in_file).map(|(_, file)| file.clone()).unwrap_or_default();
        resource_list.push(json!({ "kind": pack.kind(), "key": key, "keyInFile": in_file, "name": name, "file": file }));
    }
    let mut file = json!({ "hash": bytes_hash(&read.data) });
    if let Some(stat) = stat_of(&real) {
        file["size"] = stat["size"].clone();
        file["mtimeNs"] = stat["mtimeNs"].clone();
    }
    let mut entry = json!({
        "id": file_id, "path": real, "format": read.format, "name": text_at(&read.manifest, "name"), "description": text_at(&read.manifest, "description"),
        "resourceList": resource_list, "integrity": read.integrity, "folder": folder_of_id(&file_id), "timeOpened": time_now(), "timeSaved": null,
        "file": file, "temp": null, "signature": null,
    });
    if read.format == FORMAT_RESOURCE_FILE {
        entry["container"] = json!(if read.data.starts_with(b"PK") { "zip" } else { "yaml" });
    }
    // the registry first: the data folder holds what the file says from its first item on
    registry_put(&store.project, &mut entry)?;
    let mut extra = Map::new();
    extra.insert("isRecovered".into(), json!(false));
    let opened = (|| -> Result<()> {
        place_all(store, &entry, &read.pack_list)?;
        entry["contentHash"] = json!(content_hash(store, &entry)?);
        let temp = side_path(&real, TEMP_WORD);
        if temp.is_file() {
            let mut is_taken_up = false;
            if let Ok(temp_read) = file_read_path(&temp) {
                let base = if temp_read.format == FORMAT_PACK {
                    temp_read.manifest.get("base").and_then(|one| one.get("hash")).cloned()
                } else {
                    temp_read.pack_list.first().and_then(|one| one.value.get("base")).and_then(|one| one.get("hash")).cloned()
                };
                let kind_here: Vec<String> = resource_list_of(&entry).iter().map(|one| text_at(one, "kind").to_string()).collect();
                if base.as_ref() == entry["file"].get("hash") && temp_read.pack_list.iter().all(|one| kind_here.contains(&one.kind())) {
                    folder_clear(store, &entry)?;
                    place_all(store, &entry, &temp_read.pack_list)?;
                    is_taken_up = true;
                }
            }
            if is_taken_up {
                extra.insert("isRecovered".into(), json!(true));
            } else {
                let stale = side_path(&real, STALE_WORD);
                std::fs::rename(&temp, &stale).map_err(|error| dmt_core::fileio::disk_error(&temp, error))?;
                extra.insert("staleTempPath".into(), json!(stale));
            }
        }
        entry["signature"] = Value::Null;
        registry_put(&store.project, &mut entry)?;
        external_sync(store, &file_id);
        Ok(())
    })();
    if let Err(error) = opened {
        let _ = folder_clear(store, &entry);
        let _ = registry_remove(&store.project, &file_id);
        if dmt_core::project::is_pass(&error) {
            return Err(error);
        }
        if error.message.contains("example data is isolated") {
            return Err(invalid(format!("{}. A file opened as External relates to your data only: import it instead (it then joins the example)", error.message)));
        }
        return Err(error);
    }
    let key_in_file: Vec<String> = resource_list_of(&entry).iter().map(|one| text_at(one, "keyInFile").to_string()).collect();
    let mut need_list: Vec<Value> = Vec::new();
    for pack in &read.pack_list {
        for one in need_resolve(store, pack) {
            let key = text_at(&one, "key").to_string();
            if !key_in_file.contains(&key) && need_list.iter().all(|each| text_at(each, "key") != key) {
                need_list.push(one);
            }
        }
    }
    let entry = registry_get(&store.project, &file_id).unwrap_or(entry);
    let mut out = state_of(store, &entry, "");
    out["isAlreadyOpen"] = json!(false);
    for (key, value) in extra {
        out[key.as_str()] = value;
    }
    out["needList"] = Value::Array(need_list);
    Ok(out)
}

// ---------- the pack as it is now

/// what a draft holds written into the main item (in place) and the draft emptied, as the kind's own Save does
fn draft_fold(store: &mut Store, kind: &str, key: &str) -> Result<()> {
    let draft = draft_of(kind);
    let draft_key = format!("{key}{draft}");
    if draft.is_empty() || !store.workspace.has(&draft_key) {
        return Ok(());
    }
    let data = store.workspace.data(&draft_key)?.unwrap_or(Value::Null);
    let Some(document) = data.get("document").filter(|one| one.is_object()).cloned() else { return Ok(()) };
    let record = store.workspace.record(key).cloned();
    let lang = store.workspace.record(key).and_then(|one| one.meta.as_ref()).map(|meta| meta.lang.clone()).filter(|one| !one.is_empty()).unwrap_or_else(|| "yaml".into());
    let name = document.get("name").filter(|one| truthy(Some(one))).map(text_of).or_else(|| record.as_ref().map(|one| one.name.clone()).filter(|one| !one.is_empty())).unwrap_or_else(|| key.to_string());
    let path_list = record.as_ref().map(|one| one.path_list.clone()).unwrap_or_default();
    {
        let Store { project, workspace } = store;
        let put = Put { folder: None, lang: &lang, name: Some(&name), path_list: Some(&path_list), note: "saved into its file", mode: PutMode::InPlace, is_note_exact: false, text: None };
        workspace.put(project, kind, key, &document, &put)?;
    }
    let draft_record = store.workspace.record(&draft_key).cloned();
    let draft_lang = draft_record.as_ref().and_then(|one| one.meta.as_ref()).map(|meta| meta.lang.clone()).filter(|one| !one.is_empty()).unwrap_or_else(|| "yaml".into());
    let mut folded = data.clone();
    folded["base"] = store.workspace.version_head(key).map(Value::String).unwrap_or(Value::Null);
    folded["time"] = json!(time_now());
    folded["document"] = Value::Null;
    let Store { project, workspace } = store;
    let put = Put { folder: None, lang: &draft_lang, name: None, path_list: Some(&[]), note: "saved into its file", mode: PutMode::InPlace, is_note_exact: false, text: None };
    workspace.put(project, &draft_record.map(|one| one.kind).unwrap_or_default(), &draft_key, &folded, &put)?;
    Ok(())
}

/// the pack of what the file's resources are now: each its resource file (over its text in the pack before), the
/// pack's name, description and order kept. is_temp: drafts as they are (the temp file, saying the file it was made
/// on: base_hash)
fn pack_now(store: &Store, entry: &Value, is_temp: bool, before: Option<&[u8]>, base_hash: Option<&Value>, copied_from: Option<&Value>) -> Result<Vec<u8>> {
    let entry_before: Vec<(String, Vec<u8>)> = match before.filter(|data| dmt_pack::read::is_pack(data)) {
        Some(data) => dmt_pack::read::zip_file_list(data, "the file")?,
        None => Vec::new(),
    };
    let before_of = |name: &str| entry_before.iter().find(|(one, _)| one == name).map(|(_, data)| data.as_slice());
    let mut file_list: Vec<(String, Vec<u8>)> = Vec::new();
    let mut listed: Vec<Value> = Vec::new();
    for one in present(store, entry) {
        let key = text_at(&one, "key");
        let pack = pack_build(store, key, is_temp)?;
        let said = text_at(&one, "file");
        let kind = text_at(&one, "kind");
        let container = if !pack.file_list().is_empty() || said.ends_with(".zip") {
            "zip"
        } else if said.ends_with(".yaml") {
            "yaml"
        } else {
            dmt_core::file_kind::resource_file_container(kind)
        };
        let name = resource_file_name(kind, key, container);
        let (data, _kept) = pack_bytes_over(&pack, container, before_of(said).or_else(|| before_of(&name)))?;
        listed.push(json!({ "type": TYPE_RESOURCE, "kind": kind, "id": key, "name": Some(pack.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.to_string()), "file": name }));
        file_list.push((name, data));
    }
    if listed.is_empty() {
        return Err(conflict(format!("{} holds nothing any more: every resource of it was removed here; close it", file_name_of(&path_of_entry(entry)))));
    }
    let (data, manifest) = pack_bytes(&[], text_at(entry, "name"), text_at(entry, "description"), file_list, Some(listed), false)?;
    if base_hash.is_none() && copied_from.is_none() {
        return Ok(data);
    }
    // the temp says the file it was made on; an unlocked copy, the locked pack it was copied from
    let mut manifest = manifest;
    if let Some(base) = base_hash {
        manifest["base"] = json!({ "hash": base });
    }
    if let Some(copied) = copied_from {
        manifest["copiedFrom"] = copied.clone();
    }
    let kept: Vec<(String, Vec<u8>)> = dmt_pack::read::zip_file_list(&data, "the pack")?.into_iter().filter(|(name, _)| name != MANIFEST_NAME).collect();
    dmt_pack::write::pack_zip_write(&manifest, &kept, None, HEADER)
}

// ---------- after a write: the temp file

/// the temp file of every open file (or of one) whose data folder changed since: written with what the folder holds,
/// or removed when it holds what the file holds. A failure is said by the file (syncError), never by the call
pub fn external_sync(store: &mut Store, file_id: &str) {
    for mut entry in registry_list(&store.project) {
        if !file_id.is_empty() && text_at(&entry, "id") != file_id {
            continue;
        }
        if let Err(error) = sync_one(store, &mut entry) {
            entry["syncError"] = json!(format!("DmtError: {}", error.message));
            let _ = registry_put(&store.project, &mut entry);
        }
    }
}

fn sync_one(store: &mut Store, entry: &mut Value) -> Result<()> {
    let signature = folder_signature(store, text_at(entry, "folder"));
    if Some(&signature) == entry.get("signature") && !truthy(entry.get("syncError")) {
        return Ok(());
    }
    let path = path_of_entry(entry);
    let temp_path = side_path(&path, TEMP_WORD);
    if present(store, entry).is_empty() {
        // every resource was removed while the file was open: the file says what they were, nothing to keep
        entry["signature"] = signature;
        entry["temp"] = Value::Null;
        entry.as_object_mut().map(|one| one.shift_remove("syncError"));
        return registry_put(&store.project, entry);
    }
    let content = content_hash(store, entry)?;
    if entry.get("contentHash").and_then(Value::as_str) == Some(content.as_str()) {
        if temp_path.is_file() {
            write_guard()?;
            let _ = std::fs::remove_file(&temp_path);
        }
        entry["temp"] = Value::Null;
    } else if entry.get("temp").and_then(|one| one.get("hash")).and_then(Value::as_str) != Some(content.as_str()) || !temp_path.is_file() {
        write_guard()?;
        let before = bytes_of(&temp_path).or_else(|| bytes_of(&path));
        let base = entry.get("file").and_then(|one| one.get("hash")).cloned().unwrap_or(Value::Null);
        if text_at(entry, "format") == FORMAT_PACK {
            let data = pack_now(store, entry, true, before.as_deref(), Some(&base), None)?;
            file_write_whole(&temp_path, &data)?;
        } else {
            // a resource file of a version before: its temp in its own format, as that version kept it
            let one = present(store, entry).remove(0);
            let mut pack = pack_build(store, text_at(&one, "key"), true)?;
            pack.value["base"] = json!({ "hash": base });
            let container = Some(text_at(entry, "container")).filter(|one| !one.is_empty()).unwrap_or("yaml");
            let (data, _kept) = pack_bytes_over(&pack, container, before.as_deref())?;
            file_write_whole(&temp_path, &data)?;
        }
        entry["temp"] = json!({ "hash": content, "time": time_now() });
    }
    entry["signature"] = signature;
    entry.as_object_mut().map(|one| one.shift_remove("syncError"));
    registry_put(&store.project, entry)
}

// ---------- saving, locking, discarding, closing

/// the pack of an open file written from what its resources are now; path: Save As (of a locked pack, an unlocked
/// copy saying what it was copied from), the resources following that file from then on
fn file_save(store: &mut Store, key: &str, path: Option<&str>, is_overwrite: bool) -> Result<Value> {
    let entry = entry_require(store, key)?;
    let file_id = text_at(&entry, "id").to_string();
    external_sync(store, &file_id);
    let mut entry = registry_get(&store.project, &file_id).ok_or_else(|| not_found(format!("{key} lies in no file opened as External")))?;
    let state = state_of(store, &entry, "");
    let file_name = text_at(&state, "fileName").to_string();
    let entry_path = path_of_entry(&entry);
    let target = match path.filter(|one| !one.is_empty()) {
        Some(path) => dmt_pack::read::pack_path_of(&dmt_core::fileio::path_real(path)),
        None => entry_path.clone(),
    };
    let is_same = target == dmt_core::fileio::path_real(&entry_path.to_string_lossy());
    if is_same && is_locked(&entry) {
        return Err(conflict(format!("{file_name} is a locked pack: it is never changed. Make an unlocked copy of it (Save as…) to keep what is changed here")));
    }
    if is_same && text_at(&entry, "format") == FORMAT_RESOURCE_FILE {
        return Err(conflict(format!("{file_name} is a resource file of a version before packs: save it as a pack (Save as…), and the resource follows the pack")));
    }
    if is_same && resource_list_of(&entry).iter().all(|one| file_kind(text_at(one, "kind")).is_some_and(|declared| declared.is_read_only)) {
        return Err(conflict(format!("{file_name} holds what is read only: nothing of it is changed here, so there is nothing to save into it; save it as another file to write a copy")));
    }
    if is_same && truthy(state.get("isChangedOnDisk")) && !truthy(state.get("isMissing")) && !is_overwrite {
        return Err(conflict(format!("{file_name} changed on the disk since it was read here: discard to read it again (what is not saved is lost), or save over it (isOverwrite), or save as another file")));
    }
    for other in registry_list(&store.project) {
        if text_at(&other, "id") != file_id && dmt_core::fileio::path_real(text_at(&other, "path")) == target {
            return Err(conflict(format!("{} is open here as another file: close it first, or save as another file", file_name_of(&target))));
        }
    }
    write_guard()?;
    for one in present(store, &entry) {
        draft_fold(store, text_at(&one, "kind"), text_at(&one, "key"))?;
    }
    let integrity = entry.get("integrity").cloned().unwrap_or_else(|| json!({}));
    let copied_from = (truthy(integrity.get("isLocked")) && !is_same).then(|| {
        let mut said = json!({
            "packHash": integrity.get("packHashLocked").filter(|one| truthy(Some(one))).or_else(|| integrity.get("packHash")).cloned().unwrap_or(Value::Null),
            "name": text_at(&entry, "name"), "lockTime": integrity.get("lockTime").cloned().unwrap_or(Value::Null),
        });
        if !truthy(integrity.get("isIntact")) {
            said["isIntact"] = json!(false);
        }
        said
    });
    let before = bytes_of(&target);
    let data = pack_now(store, &entry, false, before.clone().or_else(|| bytes_of(&entry_path)).as_deref(), None, copied_from.as_ref())?;
    let mut back = None;
    if let Some(before) = &before {
        let back_path = side_path(&target, BACK_WORD);
        file_write_whole(&back_path, before)?;
        back = Some(back_path);
    }
    file_write_whole(&target, &data)?;
    let temp_old = side_path(&entry_path, TEMP_WORD);
    if temp_old.is_file() {
        let _ = std::fs::remove_file(&temp_old);
    }
    let mut file = json!({ "hash": bytes_hash(&data) });
    if let Some(stat) = stat_of(&target) {
        file["size"] = stat["size"].clone();
        file["mtimeNs"] = stat["mtimeNs"].clone();
    }
    entry["path"] = json!(target);
    entry["format"] = json!(FORMAT_PACK);
    entry["file"] = file;
    entry["temp"] = Value::Null;
    entry["timeSaved"] = json!(time_now());
    entry["integrity"] = dmt_pack::read::integrity_said(&data, &file_name_of(&target))?;
    entry["contentHash"] = json!(content_hash(store, &entry)?);
    entry["signature"] = folder_signature(store, text_at(&entry, "folder"));
    if let Some(map) = entry.as_object_mut() {
        map.shift_remove("container");
        map.shift_remove("syncError");
    }
    let kept: Vec<Value> = resource_list_of(&entry)
        .into_iter()
        .filter(|one| store.workspace.has(text_at(one, "key")))
        .map(|mut one| {
            one["keyInFile"] = one["key"].clone();
            one["file"] = json!("");
            one
        })
        .collect();
    entry["resourceList"] = Value::Array(kept);
    registry_put(&store.project, &mut entry)?;
    let mut out = state_of(store, &entry, key);
    out["isKept"] = json!(true);
    out["why"] = json!("");
    out["isCommentLost"] = json!(false);
    if let Some(back) = back {
        out["backPath"] = json!(back);
    }
    Ok(out)
}

/// the pack of an open file locked where it lies: what is not saved saved first, then the hash of every file written
/// into it; read only from then on, never unlocked
fn file_lock(store: &mut Store, key: &str) -> Result<Value> {
    let mut entry = entry_require(store, key)?;
    let path = path_of_entry(&entry);
    if is_locked(&entry) {
        return Err(conflict(format!("{} is locked already", file_name_of(&path))));
    }
    if truthy(entry.get("temp")) || text_at(&entry, "format") == FORMAT_RESOURCE_FILE {
        file_save(store, key, None, false)?;
        entry = entry_require(store, key)?;
    } else if truthy(state_of(store, &entry, "").get("isChangedOnDisk")) {
        return Err(conflict(format!("{} changed on the disk since it was read here: read it again first, then lock it", file_name_of(&path))));
    }
    write_guard()?;
    let path = path_of_entry(&entry);
    let data = bytes_of(&path).unwrap_or_default();
    let mark = json!({ "time": time_now(), "by": "db-migration-tool", "version": dmt_core::TOOL_VERSION });
    let locked = dmt_pack::read::pack_lock(&data, &file_name_of(&path), &mark)?;
    file_write_whole(&path, &locked)?;
    let mut file = json!({ "hash": bytes_hash(&locked) });
    if let Some(stat) = stat_of(&path) {
        file["size"] = stat["size"].clone();
        file["mtimeNs"] = stat["mtimeNs"].clone();
    }
    entry["file"] = file;
    entry["integrity"] = dmt_pack::read::integrity_said(&locked, &file_name_of(&path))?;
    registry_put(&store.project, &mut entry)?;
    Ok(state_of(store, &entry, key))
}

/// what is not saved thrown away: the temp removed, the resources read again from the file as it is now
fn file_discard(store: &mut Store, key: &str) -> Result<Value> {
    let mut entry = entry_require(store, key)?;
    let path = path_of_entry(&entry);
    if !path.is_file() {
        return Err(conflict(format!("{} is gone from the disk: save as another file to keep what is open, or close it", file_name_of(&path))));
    }
    write_guard()?;
    let read = file_read_path(&path)?;
    let by_file = resource_list_of(&entry);
    if read.pack_list.iter().any(|pack| !by_file.iter().any(|one| text_at(one, "keyInFile") == pack.key() && text_at(one, "kind") == pack.kind())) {
        return Err(conflict(format!("{} holds other resources now: close it and open it again", file_name_of(&path))));
    }
    let temp = side_path(&path, TEMP_WORD);
    if temp.is_file() {
        let _ = std::fs::remove_file(&temp);
    }
    folder_clear(store, &entry)?;
    let mut file = json!({ "hash": bytes_hash(&read.data) });
    if let Some(stat) = stat_of(&path) {
        file["size"] = stat["size"].clone();
        file["mtimeNs"] = stat["mtimeNs"].clone();
    }
    entry["file"] = file;
    entry["temp"] = Value::Null;
    entry["integrity"] = read.integrity.clone();
    entry["name"] = json!(Some(text_at(&read.manifest, "name").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| text_at(&entry, "name").to_string()));
    place_all(store, &entry, &read.pack_list)?;
    entry["contentHash"] = json!(content_hash(store, &entry)?);
    entry["signature"] = folder_signature(store, text_at(&entry, "folder"));
    entry.as_object_mut().map(|one| one.shift_remove("syncError"));
    registry_put(&store.project, &mut entry)?;
    Ok(state_of(store, &entry, key))
}

/// the file forgotten here, its data folder taken away; with changes not saved, refused unless they are thrown away
fn file_close(store: &mut Store, key: &str, is_discarded: bool) -> Result<Value> {
    let entry = entry_require(store, key)?;
    let file_id = text_at(&entry, "id").to_string();
    external_sync(store, &file_id);
    let entry = registry_get(&store.project, &file_id).ok_or_else(|| not_found(format!("{key} lies in no file opened as External")))?;
    let path = path_of_entry(&entry);
    if truthy(entry.get("temp")) && !is_discarded {
        return Err(conflict(format!("{} has changes not saved: save them, or close it throwing them away (isDiscarded)", file_name_of(&path))));
    }
    write_guard()?;
    let temp = side_path(&path, TEMP_WORD);
    if is_discarded && temp.is_file() {
        let _ = std::fs::remove_file(&temp);
    }
    folder_clear(store, &entry)?;
    registry_remove(&store.project, &file_id)?;
    Ok(json!({ "id": entry["id"], "path": entry["path"], "kind": entry["kind"], "key": entry["key"], "resourceList": entry["resourceList"] }))
}

// ---------- the apis

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 8] = [
        ApiEntry { name: "file/kind/list", description: "the kinds of resource a pack may hold, the tools taking each", is_project: false, param_list: &[], is_open: false, call: api_kind_list },
        ApiEntry {
            name: "file/open",
            description: "a pack opened as External: its resources worked on where the file is, the file staying the truth (changes in {name}-temp until saved); a locked pack read only. toolList (or tool): the tools asking, refusing a kind none of them shows",
            is_project: true,
            param_list: const { &[need("path"), may("tool"), may("toolList")] },
            is_open: false,
            call: api_open,
        },
        ApiEntry { name: "file/list", description: "the files opened as External here, each with whether it has changes not saved and whether it changed on the disk", is_project: true, param_list: &[], is_open: false, call: api_list },
        ApiEntry { name: "file/get", description: "the file a resource opened as External lies in", is_project: true, param_list: const { &[need("key")] }, is_open: false, call: api_get },
        ApiEntry {
            name: "file/save",
            description: "the pack of a resource opened as External written (the file before kept as {name}-back); path: Save As (of a locked pack: an unlocked copy), the resources following that file",
            is_project: true,
            param_list: const { &[need("key"), may("path"), may("container"), may("isOverwrite")] },
            is_open: false,
            call: api_save,
        },
        ApiEntry {
            name: "file/lock",
            description: "the pack of a resource opened as External locked where it lies (what is not saved saved first): the hash of every file kept in it; read only from then on, never unlocked",
            is_project: true,
            param_list: const { &[need("key")] },
            is_open: false,
            call: api_lock,
        },
        ApiEntry { name: "file/discard", description: "what is not saved of a file opened as External thrown away: its resource read again from the file", is_project: true, param_list: const { &[need("key")] }, is_open: false, call: api_discard },
        ApiEntry {
            name: "file/close",
            description: "a file opened as External forgotten here; with changes not saved, refused unless isDiscarded",
            is_project: true,
            param_list: const { &[need("key"), may("isDiscarded")] },
            is_open: false,
            call: api_close,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
    dmt_core::hook::after_write_set(after_write);
}

/// after a call that wrote: the temp files of the files opened as External whose items changed (never a failure of
/// the call)
fn after_write(root: &Path) {
    let Ok(project) = Project::open(root) else { return };
    if registry_list(&project).is_empty() {
        return;
    }
    if let Ok(mut store) = Store::open(project) {
        external_sync(&mut store, "");
    }
}

fn api_kind_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "kindList": kind_list(), "toolList": TOOL_LIST.iter().map(|one| json!({ "id": one, "label": tool_label(one) })).collect::<Vec<_>>() }))
}

fn api_open(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let path = param_of(param, "path").filter(|one| one.is_string()).map(text_of).unwrap_or_default();
    file_open(&mut store_of(ctx)?, &path, &text_param(param, "tool")?, param_of(param, "toolList"))
}

fn api_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "fileList": file_list(&mut store_of(ctx)?)? }))
}

fn api_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    file_state(&mut store_of(ctx)?, &text_param(param, "key")?)
}

fn api_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let path = param_of(param, "path").filter(|one| truthy(Some(one))).map(text_of);
    file_save(&mut store_of(ctx)?, &text_param(param, "key")?, path.as_deref(), truthy(param_of(param, "isOverwrite")))
}

fn api_lock(ctx: &ApiContext, param: &Value) -> Result<Value> {
    file_lock(&mut store_of(ctx)?, &text_param(param, "key")?)
}

fn api_discard(ctx: &ApiContext, param: &Value) -> Result<Value> {
    file_discard(&mut store_of(ctx)?, &text_param(param, "key")?)
}

fn api_close(ctx: &ApiContext, param: &Value) -> Result<Value> {
    file_close(&mut store_of(ctx)?, &text_param(param, "key")?, truthy(param_of(param, "isDiscarded")))
}
