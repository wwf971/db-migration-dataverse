//! A pack written into the workspace (`dmt/file/file_import.py`, doc/dmt_impl_file.md#importing): imported as a copy
//! into a data folder, or materialized into the data folder of a file opened as External.
//!
//! **Its key is kept when it is free** in the workspace (no item is it, none lies under it), else it gets a new
//! id, and every place of its items naming the old one names the new one (pack_rekey). What it names outside
//! itself is written as it was: found here by its key, it is related; not found, it is an abnormality of the
//! resource, never an error of the import. **The files it carries** (a report holding the execution as it was)
//! are written into the run folder of its key in its data folder. **The data folder of an import** is that of
//! what it names (isolation.rs folder_for).

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict};
use dmt_base::value::{text_of, truthy};

use crate::file_kind::{draft_of, kind_declared, path_of};
use crate::file_pack::{Pack, pack_file_place, pack_rekey};
use crate::ids::id_new;
use crate::isolation::{Ref, folder_for};
use crate::resource::Store;
use crate::workspace::{Put, PutMode};

pub fn key_is_free(store: &Store, key: &str) -> bool {
    let prefix = format!("{key}.");
    !store.workspace.has(key) && !store.workspace.records(None).iter().any(|one| one.key.starts_with(&prefix))
}

/// the key a pack is written under here: its own when free, else a new id
pub fn key_for(store: &Store, pack: &Pack) -> String {
    let key = pack.key();
    if !key.is_empty() && key_is_free(store, &key) { key } else { id_new() }
}

/// what the pack names outside itself, each said found here or not (isFound), with the name it has here
pub fn need_resolve(store: &Store, pack: &Pack) -> Vec<Value> {
    // each resource once: an item held under one is of it
    let own = pack.key();
    let mut by_key: Vec<(String, Map<String, Value>)> = Vec::new();
    for one in pack.value.get("needList").and_then(Value::as_array).into_iter().flatten() {
        let key = one.get("key").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let holder = key.split('.').next().unwrap_or("").to_string();
        if holder == own {
            continue;
        }
        let at = by_key.iter().position(|(said, _)| *said == holder);
        if at.is_some() && key != holder {
            continue;
        }
        let mut said = one.as_object().cloned().unwrap_or_default();
        said.insert("key".into(), json!(holder));
        if key != holder {
            let name_before = at.and_then(|at| by_key[at].1.get("name").filter(|one| truthy(Some(one))).cloned()).unwrap_or(json!(""));
            said.insert("name".into(), name_before);
            said.insert("kind".into(), json!(""));
        }
        match at {
            Some(at) => by_key[at].1 = said,
            None => by_key.push((holder, said)),
        }
    }
    by_key
        .into_iter()
        .map(|(key, mut said)| {
            let record = store.workspace.record(&key);
            said.insert("isFound".into(), json!(record.is_some()));
            if let Some(record) = record {
                said.insert("nameHere".into(), json!(record.name));
                said.insert("kindHere".into(), json!(record.kind));
                said.insert("partition".into(), json!(if record.folder.is_empty() { "real" } else { record.folder.as_str() }));
            }
            Value::Object(said)
        })
        .collect()
}

/// The items of a pack written into a data folder under key (key_for when not given), the main item first:
/// { key, kind, name, path, folder, keyBefore }. Every write passes the rule of the data folders
/// the secrets a pack of a connection carries (`secret`), those that are secrets and hold something
pub fn secret_carried(pack: &Value) -> Option<Value> {
    let kept: serde_json::Map<String, Value> = pack
        .get("secret")
        .and_then(Value::as_object)?
        .iter()
        .filter(|(key, value)| crate::resource::SECRET_KEY_LIST.contains(&key.as_str()) && !value.is_null() && value.as_str() != Some(""))
        .map(|(key, value)| (key.clone(), value.clone()))
        .collect();
    (!kept.is_empty()).then(|| Value::Object(kept))
}

pub fn pack_place(store: &mut Store, pack: &Pack, folder: &str, key: Option<&str>) -> Result<Value> {
    let kind = pack.kind();
    kind_declared(&kind)?;
    let key = key.map(str::to_string).unwrap_or_else(|| key_for(store, pack));
    if !key_is_free(store, &key) {
        return Err(conflict(format!("the workspace has {key} already: a file is written under a key of its own")));
    }
    let placed = pack_rekey(pack, &key);
    let draft = draft_of(&kind);
    for one in placed.item_list() {
        let part = one.get("part").map(text_of).unwrap_or_default();
        // what a plugin keeps now, carried by a file written before it was made: loaded by the plugin on an import
        // (passed on before anything is written: pack_entry::before_part_pass), left out of a file opened as External
        if !part.is_empty() && crate::kind::before_of(&kind, &part).is_some() {
            continue;
        }
        let mut data = one.get("data").cloned().unwrap_or(Value::Null);
        if !draft.is_empty() && part == draft && data.is_object() {
            // a draft is made on the version read: here the head the main item has now
            data["base"] = store.workspace.version_head(&key).map(Value::String).unwrap_or(Value::Null);
        }
        let lang = one.get("lang").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "yaml".into());
        let name = one.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let path_list: Vec<String> = one.get("pathList").and_then(Value::as_array).into_iter().flatten().map(text_of).collect();
        let item_kind = one.get("kind").map(text_of).unwrap_or_default();
        let put = Put { folder: Some(folder), lang: &lang, name: Some(&name), path_list: Some(&path_list), note: "read from a file", mode: PutMode::Version, is_note_exact: false, text: None };
        store.workspace.put(&mut store.project, &item_kind, &format!("{key}{part}"), &data, &put)?;
    }
    if kind == "database" {
        if let Some(rebuild) = crate::hook::rebuild_of() {
            rebuild(store, &key)?;
        }
    }
    if kind == "connection" {
        // the secrets a pack exported with them carries: kept where the secrets of this connection are
        if let Some(secret) = secret_carried(&placed.value) {
            store.connection_secret_set(&key, &secret)?;
        }
    }
    if !placed.file_list().is_empty() {
        // the run folder it carries, where the run folder of a resource of that key in that folder lies
        pack_file_place(&placed, &crate::run::report_file::run_dir_of(store, folder, &key))?;
    }
    let name = Some(placed.name()).filter(|one| !one.is_empty()).unwrap_or_else(|| key.clone());
    Ok(json!({ "key": key, "kind": kind, "name": name, "path": path_of(&kind, &key, "")?, "folder": folder, "keyBefore": placed.value.get("keyBefore").cloned().unwrap_or(Value::Null) }))
}

/// the pack without the rank of its main item: a copy has no place among the things of this workspace yet, so it
/// comes unranked, after the ranked
pub fn pack_rank_dropped(pack: &Pack) -> Pack {
    let mut value = pack.value.clone();
    let item_list: Vec<Value> = pack
        .item_list()
        .into_iter()
        .map(|mut one| {
            if one.get("part").and_then(Value::as_str) == Some("") {
                if let Some(map) = one.get_mut("data").and_then(Value::as_object_mut) {
                    map.shift_remove("rank");
                }
            }
            one
        })
        .collect();
    value["itemList"] = Value::Array(item_list);
    Pack { value, zip: pack.zip.clone() }
}

/// a copy of the pack in the workspace, in the data folder of what it names, unranked: { key, kind, name, path,
/// folder, keyBefore?, needList }
pub fn pack_import(store: &mut Store, pack: &Pack) -> Result<Value> {
    let pack = pack_rank_dropped(pack);
    let need = need_resolve(store, &pack);
    let found: Vec<Ref> = need.iter().filter(|one| truthy(one.get("isFound"))).map(|one| Ref::Key(text_of(&one["key"]))).collect();
    let what = format!("the {} {}", kind_declared(&pack.kind())?.label.to_lowercase(), pack.name()).trim().to_string();
    let mut folder = folder_for(&store.workspace, &found, &what)?;
    if folder.starts_with("external/") {
        folder = "real".into();
    }
    let mut out = pack_place(store, &pack, &folder, None)?;
    out["needList"] = Value::Array(need);
    Ok(out)
}
