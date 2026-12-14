//! Example data is isolated (`dmt/core/isolation.py`, doc/dmt_core.md#example-data-is-isolated): the
//! resources of an example instance relate only to one another, so the instance can be taken away whole
//! at any time. **Every write of the workspace object passes here** (`Workspace::put`): what the data of
//! the item names is found by its kind (`references_of`, the table `REFERENCE_BY_KIND` of python), each
//! name resolved to the data folder it lies in, and a relation crossing the boundary of an example
//! instance is refused:
//!
//! ```text
//! real -> real, an instance -> itself, external/{id} <-> real or another file    allowed
//! real <-> an example, an example -> another instance, external <-> an example    refused
//! ```
//!
//! The data folder of a new resource follows from what it is made from or with (`folder_for`).
//! A kind is declared here when it is written in Rust; one python alone writes is declared there.

use serde_json::Value;
use std::path::{Component, Path, PathBuf};

use dmt_base::error::{Result, invalid};

use crate::workspace::{FOLDER_REAL, PARTITION_EXAMPLE, Workspace, example_folder, example_instance_parse, example_of_folder, folder_is_example, folder_is_external};

/// a name in the data of an item
#[derive(Debug, Clone)]
pub enum Ref {
    /// the key of an item
    Key(String),
    /// the path of a resource
    Path(String),
    /// a path of the workspace (a folder of a local database)
    File(String),
}

fn key_list(value_list: &[Option<&Value>]) -> Vec<Ref> {
    let mut out = Vec::new();
    for value in value_list.iter().flatten() {
        match value {
            Value::String(text) if !text.is_empty() => out.push(Ref::Key(text.clone())),
            Value::Array(list) => out.extend(list.iter().filter_map(|one| one.as_str().filter(|text| !text.is_empty()).map(|text| Ref::Key(text.to_string())))),
            _ => {}
        }
    }
    out
}

/// what a plan (of a check, of a migration) names: what its parameters are bound to, and the holders of the
/// scopes of its tables and option sets of concern; what its own tables say they were copied from is said,
/// never followed
fn plan_reference_list(data: &Value) -> Vec<Ref> {
    let mut out = Vec::new();
    for param in data.get("paramList").and_then(Value::as_array).into_iter().flatten() {
        let plan = param.get("plan").filter(|_| param.get("type").and_then(Value::as_str) == Some("mig-plan"));
        out.extend(key_list(&[param.get("database"), param.get("connection"), param.get("pool"), plan]));
        out.extend(key_list(&[param.get("tableScope").and_then(|one| one.get("holder")), param.get("choiceScope").and_then(|one| one.get("holder"))]));
    }
    out
}

/// what the data of an item of a kind names; a kind not declared here is refused (python declares the
/// kinds it alone writes)
pub fn references_of(kind: &str, data: &Value) -> Result<Vec<Ref>> {
    let get = |key: &str| data.get(key);
    let out = match kind {
        "connection" => {
            // a local database is a folder of the workspace: an example's lies in the files of its instance
            let url = get("url").and_then(Value::as_str).unwrap_or("");
            if get("method").and_then(Value::as_str) == Some("local") && !url.is_empty() { vec![Ref::File(url.to_string())] } else { Vec::new() }
        }
        "pool" => key_list(&[get("database"), get("connectionList")]),
        "database" => key_list(&[get("connection"), get("connectionList")]),
        "table-list" | "choice-list" | "canvas" | "mig-report" | "mig-report-plan" | "mig-report-exec" | "check-exec" | "check-report" | "check-report-plan" | "check-report-exec" | "input-versioned-plan" => Vec::new(),
        // a plan names what its parameters are bound to (and the holders of its scopes); its draft what it names
        "check-plan" | "mig-plan" => plan_reference_list(data),
        "check-plan-draft" | "mig-plan-draft" => plan_reference_list(get("document").unwrap_or(&Value::Null)),
        // what an execution froze names what a run reaches: the databases, connections, pools of its parameters
        "check-plan-frozen" => {
            let mut out = Vec::new();
            for param in get("paramList").and_then(Value::as_array).into_iter().flatten().filter(|one| one.get("type").and_then(Value::as_str) == Some("database")) {
                out.extend(key_list(&[param.get("database"), param.get("connection"), param.get("pool")]));
            }
            out
        }
        // what a migration execution froze names the databases of its two sides; the execution what it is bound to
        "mig-plan-frozen" => {
            let side = |name: &str| get("compiled").and_then(|compiled| compiled.get(name)).and_then(|one| one.get("database"));
            key_list(&[side("source"), side("target")])
        }
        "mig-exec" => {
            let mut out = Vec::new();
            for one in get("binding").and_then(Value::as_object).into_iter().flatten().map(|(_, one)| one) {
                out.extend(key_list(&[one.get("pool"), one.get("connection"), one.get("connectionList")]));
            }
            out
        }
        // a diagram is of what it is attached to and of the source it is imported from; a source of the files it names
        "diagram" => {
            let mut out: Vec<Ref> = get("attachList").and_then(Value::as_array).into_iter().flatten().filter_map(|one| one.as_str().map(|path| Ref::Path(path.to_string()))).collect();
            out.extend(key_list(&[get("import").and_then(|one| one.get("source"))]));
            out
        }
        "diagram-source" => match get("path").filter(|one| !one.is_null() && one.as_str() != Some("")) {
            Some(path) => vec![Ref::File(dmt_base::value::py_str(path))],
            None => Vec::new(),
        },
        // a scope is held by a database or a plan and lies in its folder; imported, it says where from
        "scope" => key_list(&[get("from").and_then(|from| from.get("holder"))]),
        // a migration order names the canvas it was computed from and the holder of its scope
        "table-order" => key_list(&[get("from").and_then(|from| from.get("item")), get("scope").and_then(|scope| scope.get("holder"))]),
        _ => return Err(invalid(format!("the kind {kind} declares nothing of what it names (REFERENCE_BY_KIND of dmt/core/isolation.py): every kind of the workspace object says it, so example data stays isolated"))),
    };
    Ok(if data.is_object() { out } else { Vec::new() })
}

fn path_clean(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for part in path.components() {
        match part {
            Component::ParentDir => {
                out.pop();
            }
            Component::CurDir => {}
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// the data folder a file of the workspace lies in: the files of an example instance (example/{instance}/…)
/// are of its folder, any other file of the workspace is of real; a path out of it lies in none
pub fn file_folder_of(root: &Path, path: &str) -> Option<String> {
    if path.is_empty() || path.contains("://") {
        return None;
    }
    let real = |path: &Path| std::fs::canonicalize(path).unwrap_or_else(|_| path_clean(path));
    let root = real(root);
    let full = real(&if Path::new(path).is_absolute() { PathBuf::from(path) } else { root.join(path) });
    let rest = full.strip_prefix(&root).ok()?;
    let part_list: Vec<String> = rest.components().map(|one| one.as_os_str().to_string_lossy().into_owned()).collect();
    if part_list.first().map(String::as_str) == Some(PARTITION_EXAMPLE) {
        return Some(match part_list.get(1).filter(|one| example_instance_parse(one).is_some()) {
            Some(instance) => example_folder(instance),
            None => PARTITION_EXAMPLE.to_string(),
        });
    }
    Some(FOLDER_REAL.to_string())
}

/// the data folder of what a name names; None when it lies in none (built in, missing, outside)
pub fn folder_of_ref(workspace: &Workspace, name: &Ref) -> Option<String> {
    match name {
        Ref::File(path) => file_folder_of(&workspace.root, path),
        Ref::Path(path) if path == "/api" || path.starts_with("/api/") => None,
        Ref::Path(path) => workspace.record_of_path(path).map(|record| record.folder.clone()),
        Ref::Key(key) => workspace.record(key).map(|record| record.folder.clone()),
    }
}

pub fn folder_label(folder: &str) -> String {
    if let Some(found) = example_of_folder(folder) {
        return format!("the example {}", found["instance"].as_str().unwrap_or(""));
    }
    if folder_is_external(folder) {
        return "a file opened as External".into();
    }
    if folder_is_example(folder) { "the example data".into() } else { "your data".into() }
}

/// whether a relation between two data folders crosses the boundary of an example
fn crossing(folder: &str, other: &str) -> bool {
    folder != other && (folder_is_example(folder) || folder_is_example(other))
}

fn name_of(workspace: &Workspace, name: &Ref) -> String {
    let record = match name {
        Ref::File(path) => return format!("the files at {path}"),
        Ref::Path(path) => workspace.record_of_path(path),
        Ref::Key(key) => workspace.record(key),
    };
    let text = match name {
        Ref::Path(text) | Ref::Key(text) | Ref::File(text) => text.clone(),
    };
    match record {
        Some(record) => format!("{} ({})", if record.name.is_empty() { &text } else { &record.name }, record.kind),
        None => text,
    }
}

/// refused (invalid) when the item, written into its folder, would name something of another data folder
/// while either is an example
pub fn isolation_check(workspace: &Workspace, kind: &str, key: &str, data: &Value, folder: &str) -> Result<()> {
    for name in references_of(kind, data)? {
        let Some(other) = folder_of_ref(workspace, &name) else { continue };
        if !crossing(folder, &other) {
            continue;
        }
        let said = data.get("name").and_then(Value::as_str).filter(|one| !one.is_empty()).map(str::to_string);
        let item_name = said.or_else(|| workspace.record(key).map(|one| one.name.clone()).filter(|one| !one.is_empty())).unwrap_or_else(|| key.to_string());
        return Err(invalid(format!(
            "example data is isolated: {item_name} ({kind}) lies in {} and cannot name {}, which lies in {}. The resources of an example relate only to one another (doc/dmt_core.md#example-data-is-isolated)",
            folder_label(folder),
            name_of(workspace, &name),
            folder_label(&other)
        )));
    }
    Ok(())
}

/// the data folder of a new resource made from or with what it names: their folder when they all lie in
/// one, real when it names nothing; refused when they lie in several and one is an example
pub fn folder_for(workspace: &Workspace, name_list: &[Ref], what: &str) -> Result<String> {
    let mut found: Vec<String> = Vec::new();
    for name in name_list {
        if let Some(folder) = folder_of_ref(workspace, name) {
            // what is made from a file opened as External lies in your data
            let folder = if folder_is_external(&folder) { FOLDER_REAL.to_string() } else { folder };
            if !found.contains(&folder) {
                found.push(folder);
            }
        }
    }
    match found.len() {
        0 => Ok(FOLDER_REAL.to_string()),
        1 => Ok(found.remove(0)),
        _ if found.iter().any(|one| folder_is_example(one)) => {
            let mut label_list: Vec<String> = found.iter().map(|one| folder_label(one)).collect();
            label_list.sort();
            Err(invalid(format!("example data is isolated: {what} would join {}. The resources of an example relate only to one another (doc/dmt_core.md#example-data-is-isolated)", label_list.join(", "))))
        }
        _ => Ok(FOLDER_REAL.to_string()),
    }
}
