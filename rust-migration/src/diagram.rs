//! Diagrams (`dmt/mig/diagram.py`, doc/dmt_core_diagram.md): explanations drawn with the card diagram framework,
//! held or imported, attached to any resource. Items of the workspace object:
//!
//! ```text
//! diagram           {id}   { name, description, attachList: [path], format, data, import?, rank? }
//! diagram-source    {id}   { name, kind: doc-page | file, path, status, timeChecked, rank? }
//! ```
//!
//! An imported diagram keeps the last content it took as its data, so it is drawn whatever became of its source;
//! looking at it checks the source (found, changed, missing, not-found) without changing it. A doc page holding
//! frontend objects (the migration objects of cloud-dev-vis it may offer) is python's to read.

use regex::Regex;
use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::api::pass_on;
use dmt_core::fileio::hash_data;
use dmt_core::ids::{id_new, time_now};
use dmt_core::rank::{order_move, order_sorted};
use dmt_core::resource::Store;
use dmt_core::workspace::{Put, PutMode, folder_describe};

pub const KIND_DIAGRAM: &str = "diagram";
pub const KIND_SOURCE: &str = "diagram-source";
const FORMAT_LIST: [&str; 4] = ["card-diagram", "card-diagram-switch", "card-diagram-animation", "migration-scenes"];

fn format_by_comp(comp: &str) -> Option<&'static str> {
    match comp {
        "CardDiagram" | "DiagramER" => Some("card-diagram"),
        "CardDiagramSwitch" | "DiagramERSwitch" => Some("card-diagram-switch"),
        "CardDiagramAnimation" => Some("card-diagram-animation"),
        _ => None,
    }
}

fn block_head() -> &'static Regex {
    static HEAD: OnceLock<Regex> = OnceLock::new();
    HEAD.get_or_init(|| Regex::new(r"^\s*<!--\s*renderComp=([A-Za-z0-9_]+)(?:,([^>]*?))?\s*-->\s*$").expect("a block head"))
}

fn fence() -> &'static Regex {
    static FENCE: OnceLock<Regex> = OnceLock::new();
    FENCE.get_or_init(|| Regex::new(r"^\s*(```+|~~~+)").expect("a fence"))
}

fn param_of(text: &str) -> Vec<(String, String)> {
    text.split(',').filter_map(|part| part.split_once('=').map(|(key, value)| (key.trim().to_string(), value.trim().to_string()))).collect()
}

fn text_read(path: &Path) -> String {
    let byte = std::fs::read(path).unwrap_or_default();
    let text = String::from_utf8_lossy(&byte).to_string();
    text.strip_prefix('\u{feff}').map(str::to_string).unwrap_or(text)
}

/// a path relative to the folder of the workspace, or absolute (~ allowed)
pub fn source_path_resolve(store: &Store, path: &str) -> PathBuf {
    let path = path.trim();
    let expanded = if path.starts_with('~') { dmt_core::fileio::path_absolute(path) } else { PathBuf::from(path) };
    let joined = if expanded.is_absolute() { expanded } else { store.project.root.join(expanded) };
    let mut out = PathBuf::new();
    for part in joined.components() {
        match part {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// every block of a document of the doc page whose component draws a card diagram
pub fn doc_block_list(doc_dir: &Path) -> Vec<Value> {
    let mut out = Vec::new();
    fn walk(folder: &Path, doc_dir: &Path, out: &mut Vec<Value>) {
        let Ok(read) = std::fs::read_dir(folder) else { return };
        let mut dir_list: Vec<PathBuf> = Vec::new();
        let mut file_list: Vec<PathBuf> = Vec::new();
        for one in read.filter_map(|one| one.ok()) {
            let path = one.path();
            let name = one.file_name().to_string_lossy().into_owned();
            if path.is_dir() {
                if !name.starts_with('.') && name != "node_modules" {
                    dir_list.push(path);
                }
            } else {
                file_list.push(path);
            }
        }
        file_list.sort();
        dir_list.sort();
        for file in file_list {
            if file.extension().and_then(|one| one.to_str()) != Some("md") {
                continue;
            }
            let document = file.strip_prefix(doc_dir).map(|one| one.to_string_lossy().replace('\\', "/")).unwrap_or_default();
            out.extend(document_block_list(&document, &text_read(&file)));
        }
        for dir in dir_list {
            walk(&dir, doc_dir, out);
        }
    }
    walk(doc_dir, doc_dir, &mut out);
    out
}

fn document_block_list(document: &str, text: &str) -> Vec<Value> {
    let mut out = Vec::new();
    let line_list: Vec<&str> = text.split('\n').collect();
    let (mut index, mut block) = (0usize, 0usize);
    while index < line_list.len() {
        let Some(head) = block_head().captures(line_list[index]) else {
            index += 1;
            continue;
        };
        let comp = head.get(1).map(|one| one.as_str()).unwrap_or("");
        let Some(format) = format_by_comp(comp) else {
            index += 1;
            continue;
        };
        let param = param_of(head.get(2).map(|one| one.as_str()).unwrap_or(""));
        let mut start = index + 1;
        while start < line_list.len() && line_list[start].trim().is_empty() {
            start += 1;
        }
        let Some(mark) = line_list.get(start).and_then(|line| fence().captures(line)).and_then(|found| found.get(1).map(|one| one.as_str().to_string())) else {
            index += 1;
            continue;
        };
        let mut end = start + 1;
        while end < line_list.len() && !line_list[end].trim().starts_with(&mark) {
            end += 1;
        }
        let body = line_list[start + 1..end.min(line_list.len())].join("\n");
        let title = param.iter().rev().find(|(key, _)| key == "title").map(|(_, value)| value.clone()).unwrap_or_default();
        let mut locator = Map::new();
        locator.insert("document".into(), json!(document));
        locator.insert("block".into(), json!(block));
        if !title.is_empty() {
            locator.insert("title".into(), json!(title));
        }
        let label = format!("{document} · {}", if title.is_empty() { format!("{comp} {}", block + 1) } else { title.clone() });
        out.push(json!({ "locator": locator, "format": format, "label": label, "comp": comp, "text": body }));
        block += 1;
        index = end + 1;
    }
    out
}

/// whether a doc page holds frontend objects of its own (those python reads for migration objects)
fn has_object(doc_dir: &Path) -> bool {
    let root = doc_dir.join(".doc-page").join("object-frontend");
    std::fs::read_dir(root).map(|read| read.filter_map(|one| one.ok()).any(|one| one.path().join("object.yaml").is_file())).unwrap_or(false)
}

/// (status, candidates) of a source as it is now
pub fn source_offer(store: &Store, source: &Value) -> Result<(String, Vec<Value>)> {
    let path = source_path_resolve(store, text_at(source, "path"));
    if text_at(source, "kind") == "file" {
        if !path.is_file() {
            return Ok(("missing".into(), Vec::new()));
        }
        let name = path.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
        return Ok(("found".into(), vec![json!({ "locator": { "file": name }, "format": file_format(&path), "label": name })]));
    }
    if !path.is_dir() {
        return Ok(("missing".into(), Vec::new()));
    }
    if has_object(&path) {
        return Err(pass_on("a doc page holding frontend objects: its migration objects are read by python"));
    }
    Ok(("found".into(), doc_block_list(&path)))
}

fn yaml_of(text: &str) -> std::result::Result<Value, String> {
    if text.trim().is_empty() {
        return Ok(json!({}));
    }
    dmt_base::yaml::yaml_read(text).map(|value| if truthy(Some(&value)) { value } else { json!({}) }).map_err(|error| error.message)
}

fn file_format(path: &Path) -> &'static str {
    match yaml_of(&text_read(path)) {
        Ok(data) if data.is_object() && truthy(data.get("sceneList")) => "card-diagram-switch",
        Ok(data) if data.is_object() && truthy(data.get("stateList")) => "card-diagram-animation",
        _ => "card-diagram",
    }
}

fn locator_same(a: &Value, b: &Value) -> bool {
    if a.get("object").is_some() || b.get("object").is_some() {
        return a.get("object") == b.get("object") && text_at(a, "category") == text_at(b, "category");
    }
    if a.get("file").is_some() || b.get("file").is_some() {
        return a.get("file") == b.get("file");
    }
    a.get("document") == b.get("document") && a.get("block") == b.get("block")
}

/// (status, { format, data }) of what a locator names in a source now: a block found again by its title when the
/// blocks moved
pub fn locate(store: &Store, source: &Value, locator: &Value) -> Result<(String, Option<Value>)> {
    let (status, offer) = source_offer(store, source)?;
    if status == "missing" {
        return Ok(("missing".into(), None));
    }
    let mut found = None;
    if truthy(locator.get("title")) && truthy(locator.get("document")) {
        found = offer.iter().find(|one| one["locator"].get("document") == locator.get("document") && one["locator"].get("title") == locator.get("title")).cloned();
    }
    let found = found.or_else(|| offer.iter().find(|one| locator_same(&one["locator"], locator)).cloned());
    let Some(found) = found else { return Ok(("not-found".into(), None)) };
    let data = content_of(store, source, &found)?;
    Ok(("found".into(), Some(json!({ "format": found["format"], "data": data }))))
}

fn content_of(store: &Store, source: &Value, found: &Value) -> Result<Value> {
    let text = if text_at(source, "kind") == "file" { text_read(&source_path_resolve(store, text_at(source, "path"))) } else { text_at(found, "text").to_string() };
    yaml_of(&text).map_err(|error| invalid(format!("the diagram at {} is no yaml: {error}", text_at(found, "label"))))
}

// ---------- the resource

fn format_check(format: &str, data: &Value) -> Result<()> {
    if !FORMAT_LIST.contains(&format) {
        return Err(invalid(format!("a diagram is one of {}", dmt_core::plan::table::python_list(&FORMAT_LIST))));
    }
    if !data.is_object() {
        return Err(invalid("the data of a diagram is a mapping"));
    }
    if format == "card-diagram" && !data.get("nodes").is_some_and(Value::is_array) {
        return Err(invalid("a card diagram has nodes"));
    }
    if format == "card-diagram-switch" && !data.get("sceneList").is_some_and(Value::is_array) {
        return Err(invalid("scenes of the flexible switch have a sceneList"));
    }
    if format == "card-diagram-animation" && !data.get("diagram").is_some_and(Value::is_object) {
        return Err(invalid("an animation has a diagram and its states"));
    }
    Ok(())
}

pub struct Diagram {
    pub id: String,
    pub folder: String,
    pub data: Value,
}

impl Diagram {
    pub fn open(store: &Store, did: &str) -> Result<Diagram> {
        let record = store.workspace.record(did).filter(|one| one.kind == KIND_DIAGRAM).ok_or_else(|| not_found(format!("no diagram {did}")))?;
        let folder = if record.folder.is_empty() { "real".to_string() } else { record.folder.clone() };
        let data = store.workspace.data(did)?.filter(Value::is_object).unwrap_or_else(|| json!({}));
        Ok(Diagram { id: did.to_string(), folder, data })
    }

    fn name(&self) -> String {
        Some(text_at(&self.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id).to_string()
    }

    pub fn write(&self, store: &mut Store, note: &str) -> Result<()> {
        let name = self.name();
        let path_list = vec![format!("/diagram/{}", self.id)];
        let Store { project, workspace } = store;
        workspace.put(project, KIND_DIAGRAM, &self.id, &self.data, &Put { name: Some(&name), path_list: Some(&path_list), note, ..Default::default() })?;
        Ok(())
    }

    pub fn describe(&self, store: &Store, is_detailed: bool, is_checked: bool) -> Result<Value> {
        let mut out = Map::new();
        out.insert("id".into(), json!(self.id));
        out.insert("name".into(), json!(self.name()));
        out.insert("description".into(), json!(text_at(&self.data, "description")));
        out.insert("format".into(), self.data.get("format").cloned().unwrap_or(Value::Null));
        out.insert("attachList".into(), json!(list_at(&self.data, "attachList")));
        out.extend(folder_describe(&self.folder));
        out.insert("origin".into(), json!(if truthy(self.data.get("import")) { "import" } else { "held" }));
        out.insert("rank".into(), json!(text_at(&self.data, "rank")));
        if let Some(imported) = self.data.get("import").filter(|one| truthy(Some(one))) {
            let source = source_get(store, &text_of(imported.get("source").unwrap_or(&Value::Null)));
            let mut said = imported.as_object().cloned().unwrap_or_default();
            said.insert("sourceName".into(), source.as_ref().and_then(|one| one.get("name")).cloned().unwrap_or(Value::Null));
            said.insert("sourcePath".into(), source.as_ref().and_then(|one| one.get("path")).cloned().unwrap_or(Value::Null));
            if is_checked {
                said.insert("status".into(), json!(self.check(store, source.as_ref())?));
            }
            out.insert("import".into(), Value::Object(said));
        }
        if is_detailed {
            out.insert("data".into(), self.data.get("data").cloned().unwrap_or(Value::Null));
            out.insert("versionList".into(), json!(store.workspace.version_list(&self.id)));
        }
        Ok(Value::Object(out))
    }

    /// the state of an import, looked at now without taking anything
    pub fn check(&self, store: &Store, source: Option<&Value>) -> Result<String> {
        let imported = self.data.get("import").cloned().unwrap_or_else(|| json!({}));
        let Some(source) = source.cloned().or_else(|| source_get(store, &text_of(imported.get("source").unwrap_or(&Value::Null)))) else {
            return Ok("missing".into());
        };
        let (status, content) = locate(store, &source, imported.get("locator").filter(|one| truthy(Some(one))).unwrap_or(&json!({})))?;
        if status != "found" {
            return Ok(status);
        }
        let hash = hash_data(&content.map(|one| one["data"].clone()).unwrap_or(Value::Null));
        Ok(if Some(hash.as_str()) == imported.get("hash").and_then(Value::as_str) { "found".into() } else { "changed".into() })
    }
}

/// the records of a kind in the order a person gave them
fn record_sorted(store: &Store, kind: &str) -> Vec<Value> {
    let thing_list: Vec<Value> = store
        .workspace
        .records(Some(kind))
        .iter()
        .map(|record| {
            let rank = store.workspace.data(&record.key).ok().flatten().map(|data| text_at(&data, "rank").to_string()).unwrap_or_default();
            json!({ "id": record.key, "key": record.key, "name": record.name, "partition": record.folder, "pathList": record.path_list, "rank": rank })
        })
        .collect();
    order_sorted(thing_list)
}

fn order_put(store: &mut Store, kind: &str, rid: &str, before: &str, after: &str, word: &str) -> Result<Value> {
    let written = order_move(&record_sorted(store, kind), rid, before, after, word)?;
    for (one, rank) in &written {
        let Some(record) = store.workspace.record(one).cloned() else { continue };
        let mut data = store.workspace.data(one)?.filter(Value::is_object).unwrap_or_else(|| json!({}));
        data["rank"] = json!(rank);
        let name = if record.name.is_empty() { one.clone() } else { record.name.clone() };
        let Store { project, workspace } = store;
        workspace.put(project, kind, one, &data, &Put { name: Some(&name), path_list: Some(&record.path_list), note: "put in order", mode: PutMode::InPlace, ..Default::default() })?;
    }
    let rank = store.workspace.data(rid)?.map(|data| text_at(&data, "rank").to_string()).unwrap_or_default();
    let rank_by: Map<String, Value> = written.into_iter().map(|(id, rank)| (id, json!(rank))).collect();
    Ok(json!({ "id": rid, "rank": rank, "rankById": rank_by }))
}

pub fn diagram_move(store: &mut Store, did: &str, before: &str, after: &str) -> Result<Value> {
    order_put(store, KIND_DIAGRAM, did, before, after, "diagram")
}

pub fn source_move(store: &mut Store, sid: &str, before: &str, after: &str) -> Result<Value> {
    order_put(store, KIND_SOURCE, sid, before, after, "diagram source")
}

/// the diagrams in the order a person gave them; with path, those attached to it
pub fn diagram_list(store: &Store, path: Option<&str>) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for record in record_sorted(store, KIND_DIAGRAM) {
        let key = text_at(&record, "key").to_string();
        let one = match Diagram::open(store, &key).and_then(|one| one.describe(store, false, false)) {
            Ok(one) => one,
            Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
            Err(error) => {
                let mut one = Map::new();
                one.insert("id".into(), json!(key));
                one.insert("name".into(), json!(Some(text_at(&record, "name")).filter(|one| !one.is_empty()).unwrap_or(&key)));
                one.insert("problem".into(), json!(error.message));
                one.insert("attachList".into(), json!([]));
                one.insert("rank".into(), record["rank"].clone());
                one.extend(folder_describe(text_at(&record, "partition")));
                Value::Object(one)
            }
        };
        if path.is_none_or(|path| list_at(&one, "attachList").iter().any(|each| each.as_str() == Some(path))) {
            out.push(one);
        }
    }
    Ok(out)
}

/// a diagram held, or imported (imported: where from); in the data folder of what it is attached to and imported from
pub fn diagram_create(store: &mut Store, name: &str, format: &str, data: Option<&Value>, attach_list: Option<&Value>, description: &str, imported: Option<Value>) -> Result<Value> {
    let data = data.filter(|one| !one.is_null()).cloned().unwrap_or_else(|| json!({ "nodes": [], "connections": [] }));
    format_check(format, &data)?;
    let did = id_new();
    let name = if name.trim().is_empty() {
        let taken: Vec<String> = diagram_list(store, None)?.iter().map(|one| text_of(one.get("name").unwrap_or(&Value::Null))).collect();
        dmt_core::resource::name_default("Diagram", &taken)
    } else {
        name.trim().to_string()
    };
    let mut attach: Vec<Value> = Vec::new();
    for one in attach_list.and_then(Value::as_array).into_iter().flatten() {
        if !attach.contains(one) {
            attach.push(one.clone());
        }
    }
    let mut body = json!({ "name": name, "description": description, "attachList": attach, "format": format, "data": data, "timeCreated": time_now() });
    if let Some(imported) = imported {
        body["import"] = imported;
    }
    let reference_list = dmt_core::isolation::references_of(KIND_DIAGRAM, &body)?;
    let folder = dmt_core::isolation::folder_for(&store.workspace, &reference_list, &format!("the diagram {name}"))?;
    let path_list = vec![format!("/diagram/{did}")];
    {
        let Store { project, workspace } = store;
        workspace.put(project, KIND_DIAGRAM, &did, &body, &Put { folder: Some(&folder), name: Some(&name), path_list: Some(&path_list), note: "made", ..Default::default() })?;
    }
    Diagram::open(store, &did)?.describe(store, true, false)
}

pub fn diagram_update(store: &mut Store, did: &str, patch: &[(&str, Option<&Value>)]) -> Result<Value> {
    let mut one = Diagram::open(store, did)?;
    let said = |key: &str| patch.iter().find(|(each, _)| *each == key).and_then(|(_, value)| *value).filter(|value| !value.is_null());
    for key in ["name", "description"] {
        if let Some(value) = said(key) {
            one.data[key] = json!(py_str(value));
        }
    }
    if let Some(data) = said("data") {
        if truthy(one.data.get("import")) {
            return Err(invalid("an imported diagram takes its data from its source: keep it as held first to change it here"));
        }
        let format = said("format").filter(|value| truthy(Some(value))).map(py_str).unwrap_or_else(|| text_at(&one.data, "format").to_string());
        format_check(&format, data)?;
        one.data["data"] = data.clone();
        if let Some(format) = said("format").filter(|value| truthy(Some(value))) {
            one.data["format"] = format.clone();
        }
    }
    one.write(store, "changed")?;
    one.describe(store, true, false)
}

pub fn diagram_attach(store: &mut Store, did: &str, path: &str, is_attached: bool) -> Result<Value> {
    let mut one = Diagram::open(store, did)?;
    let path = format!("/{}", path.split('/').filter(|part| !part.is_empty()).collect::<Vec<_>>().join("/"));
    let mut attach: Vec<Value> = list_at(&one.data, "attachList").iter().filter(|item| item.as_str() != Some(path.as_str())).cloned().collect();
    if is_attached {
        attach.push(json!(path));
    }
    one.data["attachList"] = json!(attach);
    one.write(store, if is_attached { "attached" } else { "detached" })?;
    one.describe(store, false, false)
}

pub fn diagram_remove(store: &mut Store, did: &str) -> Result<()> {
    Diagram::open(store, did)?;
    store.workspace.remove(did)?;
    Ok(())
}

// ---------- sources and imports

pub fn source_get(store: &Store, sid: &str) -> Option<Value> {
    if sid.is_empty() {
        return None;
    }
    let record = store.workspace.record(sid).filter(|one| one.kind == KIND_SOURCE)?;
    let mut out = Map::new();
    out.insert("id".into(), json!(sid));
    out.extend(store.workspace.data(sid).ok().flatten().and_then(|data| data.as_object().cloned()).unwrap_or_default());
    out.extend(folder_describe(&record.folder));
    Some(Value::Object(out))
}

/// the sources in the order a person gave them
pub fn source_list(store: &Store) -> Result<Vec<Value>> {
    let diagram_all = diagram_list(store, None)?;
    let mut out = Vec::new();
    for record in record_sorted(store, KIND_SOURCE) {
        let key = text_at(&record, "key").to_string();
        let Some(mut one) = source_get(store, &key) else { continue };
        let path = source_path_resolve(store, text_at(&one, "path"));
        let exists = if text_at(&one, "kind") == "file" { path.is_file() } else { path.is_dir() };
        one["status"] = json!(if exists { "found" } else { "missing" });
        one["pathResolved"] = json!(path.to_string_lossy());
        one["diagramCount"] = json!(diagram_all.iter().filter(|diagram| diagram.get("import").and_then(|imported| imported.get("source")).and_then(Value::as_str) == Some(key.as_str())).count());
        out.push(one);
    }
    Ok(out)
}

/// a source of diagrams; it lies in the data folder of the files it names
pub fn source_create(store: &mut Store, path: &str, name: &str) -> Result<Value> {
    let resolved = source_path_resolve(store, path);
    let kind = if resolved.is_file() { "file" } else { "doc-page" };
    let sid = id_new();
    let base_name = resolved.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
    let name = if !name.trim().is_empty() { name.trim().to_string() } else if !base_name.is_empty() { base_name } else { "Source".to_string() };
    let body = json!({ "name": name, "kind": kind, "path": path, "timeCreated": time_now() });
    let reference_list = dmt_core::isolation::references_of(KIND_SOURCE, &body)?;
    let folder = dmt_core::isolation::folder_for(&store.workspace, &reference_list, &format!("the source {name}"))?;
    let path_list = vec![format!("/diagram-source/{sid}")];
    {
        let Store { project, workspace } = store;
        workspace.put(project, KIND_SOURCE, &sid, &body, &Put { folder: Some(&folder), name: Some(&name), path_list: Some(&path_list), note: "made", ..Default::default() })?;
    }
    source_get(store, &sid).ok_or_else(|| not_found(format!("no diagram source {sid}")))
}

pub fn source_update(store: &mut Store, sid: &str, path: Option<&str>, name: Option<&str>) -> Result<Value> {
    let Some(one) = source_get(store, sid) else { return Err(not_found(format!("no diagram source {sid}"))) };
    let mut body: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| *key != "id" && *key != "partition").map(|(key, value)| (key.clone(), value.clone())).collect();
    if let Some(path) = path {
        body.insert("path".into(), json!(path));
        body.insert("kind".into(), json!(if source_path_resolve(store, path).is_file() { "file" } else { "doc-page" }));
    }
    if let Some(name) = name {
        body.insert("name".into(), json!(name));
    }
    let record_name = body.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| sid.to_string());
    let note = if path.is_some() { "relinked" } else { "named" };
    {
        let Store { project, workspace } = store;
        workspace.put(project, KIND_SOURCE, sid, &Value::Object(body), &Put { name: Some(&record_name), note, ..Default::default() })?;
    }
    source_get(store, sid).ok_or_else(|| not_found(format!("no diagram source {sid}")))
}

pub fn source_scan(store: &Store, sid: &str) -> Result<Value> {
    let Some(one) = source_get(store, sid) else { return Err(not_found(format!("no diagram source {sid}"))) };
    let (status, offer) = source_offer(store, &one)?;
    let taken: Vec<Value> = diagram_list(store, None)?
        .iter()
        .filter(|diagram| diagram.get("import").and_then(|imported| imported.get("source")).and_then(Value::as_str) == Some(sid))
        .map(|diagram| diagram["import"].get("locator").cloned().unwrap_or(Value::Null))
        .collect();
    let candidate_list: Vec<Value> = offer
        .iter()
        .map(|found| {
            let mut candidate: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| *key != "text").map(|(key, value)| (key.clone(), value.clone())).collect();
            let locator = candidate.get("locator").cloned().unwrap_or(Value::Null);
            let empty = json!({});
            let is_imported = taken.iter().any(|other| locator_same(&locator, if other.is_object() { other } else { &empty }));
            candidate.insert("isImported".into(), json!(is_imported));
            Value::Object(candidate)
        })
        .collect();
    Ok(json!({ "source": one, "status": status, "pathResolved": source_path_resolve(store, text_at(&one, "path")).to_string_lossy(), "candidateList": candidate_list }))
}

pub fn diagram_import(store: &mut Store, sid: &str, locator_list: &[Value], attach_list: Option<&Value>) -> Result<Vec<Value>> {
    let Some(one) = source_get(store, sid) else { return Err(not_found(format!("no diagram source {sid}"))) };
    let (status, offer) = source_offer(store, &one)?;
    if status == "missing" {
        return Err(invalid(format!("the source {} is missing at {}", py_str(one.get("name").unwrap_or(&Value::Null)), source_path_resolve(store, text_at(&one, "path")).to_string_lossy())));
    }
    let mut out = Vec::new();
    for locator in locator_list {
        let Some(found) = offer.iter().find(|candidate| locator_same(&candidate["locator"], locator)).cloned() else {
            return Err(not_found(format!("the source {} has nothing at {}", py_str(one.get("name").unwrap_or(&Value::Null)), dmt_base::value::py_repr(locator))));
        };
        let data = content_of(store, &one, &found)?;
        let imported = json!({ "source": sid, "locator": found["locator"], "hash": hash_data(&data), "timeImported": time_now() });
        out.push(diagram_create(store, text_at(&found, "label"), text_at(&found, "format"), Some(&data), attach_list, "", Some(imported))?);
    }
    Ok(out)
}

/// the content of the source taken again: a new version when it changed
pub fn diagram_import_refresh(store: &mut Store, did: &str) -> Result<Value> {
    let mut one = Diagram::open(store, did)?;
    let mut imported = one.data.get("import").filter(|value| truthy(Some(value))).and_then(Value::as_object).cloned().ok_or_else(|| invalid("the diagram is held, not imported"))?;
    let Some(source) = source_get(store, &text_of(imported.get("source").unwrap_or(&Value::Null))) else {
        return Err(not_found("the source of the diagram was removed: relink it to another source, or keep it as held"));
    };
    let (status, content) = locate(store, &source, imported.get("locator").filter(|value| truthy(Some(value))).unwrap_or(&json!({})))?;
    let Some(content) = content.filter(|_| status == "found") else {
        return Err(invalid(format!("the source has nothing there now ({status}): its last content stays")));
    };
    imported.insert("hash".into(), json!(hash_data(&content["data"])));
    imported.insert("timeImported".into(), json!(time_now()));
    one.data["import"] = Value::Object(imported);
    one.data["data"] = content["data"].clone();
    one.data["format"] = content["format"].clone();
    one.write(store, "taken again from its source")?;
    one.describe(store, true, true)
}

pub fn diagram_import_locate(store: &mut Store, did: &str, locator: &Value, source: Option<&str>) -> Result<Value> {
    let mut one = Diagram::open(store, did)?;
    let mut imported = one.data.get("import").filter(|value| truthy(Some(value))).and_then(Value::as_object).cloned().ok_or_else(|| invalid("the diagram is held, not imported"))?;
    if let Some(source) = source.filter(|one| !one.is_empty()) {
        imported.insert("source".into(), json!(source));
    }
    imported.insert("locator".into(), locator.clone());
    one.data["import"] = Value::Object(imported);
    one.write(store, "located again")?;
    diagram_import_refresh(store, did)
}

/// the import let go: the content taken last is the diagram's own from now on
pub fn diagram_import_drop(store: &mut Store, did: &str) -> Result<Value> {
    let mut one = Diagram::open(store, did)?;
    if let Some(map) = one.data.as_object_mut() {
        map.shift_remove("import");
    }
    one.write(store, "kept as held")?;
    one.describe(store, true, false)
}
