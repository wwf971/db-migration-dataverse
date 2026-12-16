//! The data folders of a workspace (`dmt/core/data_folder.py`, the reading half of `dmt/example/build.py`,
//! the registry of `dmt/file/file_external.py`; doc/dmt_core.md#where-it-is-kept): where the resources the
//! app shows are kept, each a folder of the workspace object.
//!
//! ```text
//! real                  your data: what a person makes is kept there
//! example/{instance}    an example instance (small-1, medium-2), managed by the tool, its files beside it in
//!                       the folder example/{instance}/ of the workspace
//! external/{id}         a file opened as External: its items while it is open, the file staying the truth
//! ```
//!
//! data/folder/list and example/list are answered here; an instance is made by the example builder.

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::path::PathBuf;

use dmt_base::error::Result;
use dmt_base::value::{text_at, truthy};

use crate::api::{ApiContext, ApiEntry, Registry};
use crate::fileio::yaml_read;
use crate::project::{Project, project_of};
use crate::resource::Store;
use crate::workspace::{FOLDER_REAL, PARTITION_EXAMPLE, example_folder, example_instance_parse, example_of_folder};

const FOLDER_LABEL_REAL: &str = "Your data";
const FOLDER_WHAT_REAL: &str = "What you make is kept here";
/// the files of an instance in the workspace: example/{instance}/
pub const EXAMPLE_FOLDER: &str = PARTITION_EXAMPLE;
pub const EXAMPLE_FILE: &str = "example.yaml";
/// the kinds of the resources an instance counts, as a person sees them (items under a key are parts)
pub const RESOURCE_KIND_LIST: [&str; 10] = ["connection", "pool", "database", "canvas", "mig-plan", "mig-exec", "diagram", "diagram-source", "check-plan", "check-exec"];
/// the folder of the registry of the files opened as External
const REGISTRY_FOLDER: &str = "external";

/// the types of example (doc/dmt_impl_example.md#the-types): id, label, letter (what the names of an instance
/// start with: S1 Legacy, M2 plan), what an instance holds
pub const EXAMPLE_TYPE_LIST: [(&str, &str, &str, &str); 2] = [
    (
        "small",
        "Small",
        "S",
        "Seven tables and about a hundred rows: users found by their sign-in name, an N:N relationship, records meant to fail or to meet what the target has. A migration plan in two versions, an execution of it, a migration check plan in four versions, its second run, diagrams.",
    ),
    (
        "medium",
        "Medium",
        "M",
        "Thirty-six tables and several thousand rows of a facility and lease business: hierarchies, a cycle between two tables, chains of lookups, four N:N relationships, tables renamed, option sets mapped, masters found by code, tables left behind. A migration plan in two versions, an execution of it, a migration check plan in four versions, its second run; a scope of the lease business with its groups.",
    ),
];

pub fn example_type_list() -> Vec<Value> {
    EXAMPLE_TYPE_LIST.iter().map(|(id, label, letter, what)| json!({ "id": id, "label": label, "letter": letter, "what": what })).collect()
}

pub fn example_dir(project: &Project, instance: &str, part: &[&str]) -> PathBuf {
    let mut all = vec![EXAMPLE_FOLDER, instance];
    all.extend_from_slice(part);
    project.path(&all)
}

/// whether the examples are hidden (the config of the workspace, example.isHidden)
pub fn example_is_hidden(project: &Project) -> bool {
    let mut project = project.clone();
    crate::app_config::AppConfig::open(&mut project).and_then(|config| config.get()).ok().is_some_and(|said| truthy(said["value"].get("example.isHidden")))
}

/// the instance folders of the partition example on the disk, whatever they hold
fn example_folder_list(store: &Store) -> Vec<String> {
    if store.workspace.reference().is_empty() {
        return Vec::new();
    }
    let root = store.workspace.folder_dir(PARTITION_EXAMPLE);
    let Ok(read) = std::fs::read_dir(&root) else { return Vec::new() };
    let mut name_list: Vec<String> = read.flatten().filter(|entry| entry.path().is_dir()).map(|entry| entry.file_name().to_string_lossy().into_owned()).collect();
    name_list.sort();
    name_list.into_iter().filter(|name| example_instance_parse(name).is_some()).map(|name| example_folder(&name)).collect()
}

/// { typeList, instanceList: [{ instance, folder, type, typeLabel, typeWhat, number, label, short, timeMade, isWebApi,
/// isComplete, isTypeKnown, resourceCount, countByKind, itemDir, fileDir }] }: every instance found by its data
/// folder, its records or the folder of its files
pub fn example_list(store: &Store) -> Result<Value> {
    let mut found: HashMap<String, Map<String, Value>> = HashMap::new();
    for folder in example_folder_list(store) {
        if let Some(info) = example_of_folder(&folder) {
            found.entry(text_at(&info, "instance").to_string()).or_default();
        }
    }
    for record in store.workspace.records(None) {
        let Some(info) = example_of_folder(&record.folder) else { continue };
        let count = found.entry(text_at(&info, "instance").to_string()).or_default();
        if RESOURCE_KIND_LIST.contains(&record.kind.as_str()) {
            let before = count.get(&record.kind).and_then(Value::as_i64).unwrap_or(0);
            count.insert(record.kind.clone(), json!(before + 1));
        }
    }
    if let Ok(read) = std::fs::read_dir(store.project.path(&[EXAMPLE_FOLDER])) {
        for entry in read.flatten() {
            let name = entry.file_name().to_string_lossy().into_owned();
            if example_instance_parse(&name).is_some() && entry.path().is_dir() {
                found.entry(name).or_default();
            }
        }
    }
    let mut instance_list: Vec<(String, i64, String)> = found
        .keys()
        .filter_map(|instance| example_instance_parse(instance).map(|parsed| (text_at(&parsed, "type").to_string(), parsed["number"].as_i64().unwrap_or(0), instance.clone())))
        .collect();
    instance_list.sort();
    let mut out = Vec::new();
    for (type_id, number, instance) in instance_list {
        let kind = EXAMPLE_TYPE_LIST.iter().find(|(id, ..)| *id == type_id);
        let made = yaml_read(&example_dir(&store.project, &instance, &[EXAMPLE_FILE])).ok().flatten().filter(Value::is_object).unwrap_or_else(|| json!({}));
        let count = found.remove(&instance).unwrap_or_default();
        let resource_count: i64 = count.values().filter_map(Value::as_i64).sum();
        let first = type_id.chars().next().map(|one| one.to_uppercase().to_string()).unwrap_or_default();
        let folder = example_folder(&instance);
        out.push(json!({
            "instance": instance, "folder": folder, "type": type_id, "number": number,
            "typeLabel": kind.map(|one| one.1).unwrap_or(&type_id), "typeWhat": kind.map(|one| one.3).unwrap_or(""), "isTypeKnown": kind.is_some(),
            "label": kind.map(|one| format!("{} {number}", one.1)).unwrap_or_else(|| instance.clone()),
            "short": format!("{}{number}", kind.map(|one| one.2.to_string()).unwrap_or(first)),
            "timeMade": made.get("timeMade").cloned().unwrap_or(Value::Null), "isWebApi": truthy(made.get("isWebApi")), "isComplete": truthy(made.get("isComplete")),
            "resourceCount": resource_count, "countByKind": count,
            "itemDir": store.workspace.folder_dir(&folder), "fileDir": example_dir(&store.project, &instance, &[]),
        }));
    }
    Ok(json!({ "typeList": example_type_list(), "instanceList": out }))
}

/// the files opened as External here, as the registry keeps them (an entry a version before wrote, one resource
/// file, given the list of its resources)
pub fn registry_list(project: &Project) -> Vec<Value> {
    let folder = project.path(&[REGISTRY_FOLDER]);
    let Ok(read) = std::fs::read_dir(&folder) else { return Vec::new() };
    let mut name_list: Vec<String> = read.flatten().map(|entry| entry.file_name().to_string_lossy().into_owned()).filter(|name| name.ends_with(".yaml")).collect();
    name_list.sort();
    let mut out = Vec::new();
    for name in name_list {
        let Some(mut entry) = yaml_read(&folder.join(&name)).ok().flatten().filter(Value::is_object) else { continue };
        if entry.get("id").and_then(Value::as_str) != Some(&name[..name.len() - 5]) {
            continue;
        }
        if !entry.get("resourceList").is_some_and(Value::is_array) {
            let key = text_at(&entry, "key").to_string();
            let key_in_file = Some(text_at(&entry, "keyInFile")).filter(|one| !one.is_empty()).unwrap_or(&key).to_string();
            entry["resourceList"] = json!([{ "kind": text_at(&entry, "kind"), "key": key, "keyInFile": key_in_file, "name": text_at(&entry, "name") }]);
            entry["format"] = json!("resource-file");
        }
        if entry.get("format").is_none() {
            entry["format"] = json!("pack");
        }
        out.push(entry);
    }
    out
}

/// the entry of a file opened as External by its id, as the registry keeps it; None when it is not open here
pub fn registry_get(project: &Project, file_id: &str) -> Option<Value> {
    if file_id.is_empty() {
        return None;
    }
    registry_list(project).into_iter().find(|one| one.get("id").and_then(Value::as_str) == Some(file_id))
}

/// whether an item of a key belongs into the data folder of an open file: a resource of the file and the parts its
/// kind declares (its draft too); what else is written there goes into your data
pub fn folder_holds(project: &Project, folder: &str, key: &str) -> bool {
    let Some(file_id) = folder.strip_prefix("external/") else { return false };
    let Some(entry) = registry_get(project, file_id) else { return false };
    entry.get("resourceList").and_then(Value::as_array).into_iter().flatten().any(|one| {
        crate::file_kind::part_of(text_at(one, "kind"), text_at(one, "key"), key, true).is_some()
    })
}

/// { workspace: { root, name, docDir }, folderList: [{ id, partition, label, what, dir, fileDir?, resourceCount,
/// isManaged, isDefault, isHidden?, example? }] }: your data, then each example instance, then each file opened
pub fn data_folder_list(store: &Store) -> Result<Value> {
    let mut count_by: HashMap<String, i64> = HashMap::new();
    for record in store.workspace.records(None) {
        if RESOURCE_KIND_LIST.contains(&record.kind.as_str()) {
            let folder = if record.folder.is_empty() { FOLDER_REAL.to_string() } else { record.folder.clone() };
            *count_by.entry(folder).or_insert(0) += 1;
        }
    }
    let count_of = |folder: &str| count_by.get(folder).copied().unwrap_or(0);
    let mut folder_list = vec![json!({
        "id": FOLDER_REAL, "partition": FOLDER_REAL, "label": FOLDER_LABEL_REAL, "what": FOLDER_WHAT_REAL, "dir": store.workspace.folder_dir(FOLDER_REAL),
        "resourceCount": count_of(FOLDER_REAL), "isManaged": false, "isDefault": true,
    })];
    let is_hidden = example_is_hidden(&store.project);
    for one in example_list(store)?["instanceList"].as_array().cloned().unwrap_or_default() {
        folder_list.push(json!({
            "id": one["folder"], "partition": one["folder"], "label": one["label"], "what": one["typeWhat"], "dir": one["itemDir"], "fileDir": one["fileDir"],
            "resourceCount": one["resourceCount"], "isManaged": true, "isDefault": false, "isHidden": is_hidden, "example": one,
        }));
    }
    // each file opened as External: a data folder of its own while it is open
    for entry in registry_list(&store.project) {
        let folder = text_at(&entry, "folder").to_string();
        let path = text_at(&entry, "path").to_string();
        let base = std::path::Path::new(&path).file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
        folder_list.push(json!({
            "id": folder, "partition": folder, "label": base, "what": "Opened as External: worked on where its file is, the file stays the truth",
            "dir": store.workspace.folder_dir(&folder), "resourceCount": count_of(&folder), "isManaged": false, "isDefault": false,
            "isExternal": true, "external": { "id": entry["id"], "path": entry["path"], "kind": entry.get("kind").cloned().unwrap_or(Value::Null), "key": entry.get("key").cloned().unwrap_or(Value::Null) },
        }));
    }
    Ok(json!({ "workspace": { "root": store.project.root, "name": store.project.name(), "docDir": store.project.doc_dir() }, "folderList": folder_list }))
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 2] = [
        ApiEntry {
            name: "data/folder/list",
            description: "the data folders of the workspace: where the resources are kept (your data, then each example instance, managed by the app)",
            is_project: true,
            param_list: &[],
            is_open: false,
            call: api_data_folder_list,
        },
        ApiEntry {
            name: "example/list",
            description: "the types of example, and the instances the workspace holds: of which type, what each holds, when it was made, where it lies; whether examples are hidden",
            is_project: true,
            param_list: &[],
            is_open: false,
            call: api_example_list,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_data_folder_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    data_folder_list(&Store::open(project_of(ctx.project_root.as_deref())?)?)
}

fn api_example_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let store = Store::open(project_of(ctx.project_root.as_deref())?)?;
    let mut out = example_list(&store)?;
    out["isHidden"] = json!(example_is_hidden(&store.project));
    Ok(out)
}
