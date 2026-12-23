//! The check plan file, and the plan as it is run (doc/chk_impl_exec_tool.md#the-plan-file).
//!
//! A plan file is what Migration check input writes: a pack (`dmt.pack/1`, a zip of resource files
//! and a manifest, doc/dmt_impl_pack.md; the pack of Migration check input before it, `dmt.check-input-pack/1`,
//! is read the same), or one resource file of a plan kept in versions (which holds its actions whole).
//! A pack is checked against its lock as it is read (pack_lock.rs): one locked and changed since is
//! still read, the warning beside it. It may hold several plans, and a plan kept in versions several versions: a person
//! chooses one of each, and what is run is **the plan as run**: one value holding that version, its
//! actions whole and the option set mappings its rules go through, with nothing left to look up in
//! the file. Its hash names it wherever a result says which plan it came from.
//!
//! ```text
//! plan_file_read(path)             what the file holds: its plans and their versions, what was refused
//! plan_file_of_plan(…)             the same of a file of another format, read by who gives the plan it holds
//! plan_run_build(file, kind, id, version)   the plan as run: { format, plan, version, source, target,
//!                                  option, actionList, choiceMapList }
//! plan_hash(plan as run)           sha-256 of it written the same every time (keys sorted)
//! ```

use regex::Regex;
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::io::{Cursor, Read};
use std::path::Path;
use std::sync::OnceLock;

use dmt_base::error::{Result, external, invalid, not_found};
use crate::compile::LeftOut;
use crate::format::{self, KIND_ACTION, KIND_CHOICE_MAP, KIND_LIST, KIND_PLAN, KIND_VERSIONED_PLAN, format_number_of, resource_check, resource_unknown_key_list, yaml_read};
use dmt_pack::{PackIntegrity, pack_integrity};
use dmt_base::value::{canonical_json, list_at, text_at, text_of, truthy};

pub const PLAN_RUN_FORMAT: &str = "dmt.check-exec-plan/1";
const PACK_FORMAT_PREFIX: &str = "dmt.pack/";
const PACK_FORMAT_NUMBER: i64 = 1;
const PACK_FORMAT: &str = "dmt.pack/1";
/// a pack written before every tool wrote one: the same layout (doc/dmt_impl_pack.md#files-of-earlier-versions)
const LEGACY_PREFIX_LIST: [&str; 1] = ["dmt.check-input-pack/"];
const MANIFEST_NAME: &str = "pack.yaml";
const ENTRY_SIZE_MAX: u64 = 32 * 1024 * 1024;
const ENTRY_COUNT_MAX: usize = 20000;
/// a plan file larger than this is refused before it is read
const FILE_SIZE_MAX: u64 = 512 * 1024 * 1024;

/// what a plan file holds
#[derive(Debug, Clone)]
pub struct PlanFile {
    pub path: String,
    pub file_name: String,
    pub bytes: Vec<u8>,
    /// sha-256 of the file as it is on the disk
    pub file_hash: String,
    /// "zip" (a pack) or "yaml" (one resource)
    pub container: &'static str,
    /// the manifest of a pack: { format, name, description, written, lock?, copiedFrom? }
    pub manifest: Value,
    /// of a pack: whether it is locked, and holds to its lock (pack_lock.rs); None: a plan file (yaml), no pack
    pub integrity: Option<PackIntegrity>,
    /// its resources in their form, by (kind, id)
    pub resource_by: HashMap<(String, String), Value>,
    /// the plans in the order they are offered: kept in versions first, then single, each by when it was made
    pub plan_key_list: Vec<(String, String)>,
    /// the connections it carries (resource/connection/{key}.yaml), each as its file says it
    pub connection_list: Vec<Value>,
    /// entries the format refuses, each with why: [{ file, kind, id, why }]
    pub refused_list: Vec<Value>,
    pub note_list: Vec<String>,
    /// of a plan file (yaml): the folder its runs are written into, as the file says it (`outputFolder`: a
    /// path relative to the output folder of the Migration check execution tool, which alone reads it;
    /// nothing of the plan as run, nor of its hash). Empty: none said
    pub output_folder: String,
    /// of a plan file (yaml): the folder an action says the files written of its results for people go
    /// into (`outputFolder` of the action, beside its name: read by the Migration check execution tool
    /// alone, nothing of the plan as run, nor of its hash), each (the number of its version, 0: whichever;
    /// the id of the action; the folder as said)
    pub action_output_list: Vec<(i64, String, String)>,
    /// of a plan file (yaml): the folder of every check item that names none of its own (`actionOutputFolder`,
    /// beside `outputFolder`; with placeholders, it is a folder each: `${index:02}.${name}`). Empty: none said
    pub action_output_default: String,
    /// what the file is when it is no file of the format itself, and was read into it (plan_file_of_plan):
    /// "check-plan", a migration check plan as the app keeps it. Empty: a file of the format
    pub source: &'static str,
    /// of such a file: the actions of its plan the format has no words for, or that need what the file does
    /// not hold, each with why. They are in no version of the plan, and whoever compiles it says them left out
    pub left_out_list: Vec<LeftOut>,
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

fn entry_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    CELL.get_or_init(|| Regex::new(r"^([a-z][a-z-]*)/([a-z0-9][a-z0-9-]{0,63})\.yaml$").unwrap())
}

fn connection_entry_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    CELL.get_or_init(|| Regex::new(r"^resource/connection/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})\.yaml$").unwrap())
}

fn utf8_text(bytes: Vec<u8>, what: &str) -> Result<String> {
    let text = String::from_utf8(bytes).map_err(|_| invalid(format!("{what} is not a text in UTF-8")))?;
    Ok(text.strip_prefix('\u{feff}').map(str::to_string).unwrap_or(text))
}

/// a plan file as it is on the disk: (its name, its bytes). Refused: no file, one too large to be one
pub fn plan_file_bytes(path: &str) -> Result<(String, Vec<u8>)> {
    let file_path = Path::new(path);
    let file_name = file_path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_else(|| path.to_string());
    let meta = std::fs::metadata(file_path).map_err(|error| not_found(format!("the plan file {path} cannot be read: {error}")))?;
    if !meta.is_file() {
        return Err(invalid(format!("{path} is no file")));
    }
    if meta.len() > FILE_SIZE_MAX {
        return Err(invalid(format!("the plan file {file_name} is larger than {} MB: it is not read", FILE_SIZE_MAX / 1024 / 1024)));
    }
    let bytes = std::fs::read(file_path).map_err(|error| external(format!("the plan file {path} cannot be read: {error}")))?;
    Ok((file_name, bytes))
}

/// the plan file read: a pack, or one resource file of a plan
pub fn plan_file_read(path: &str) -> Result<PlanFile> {
    let (file_name, bytes) = plan_file_bytes(path)?;
    plan_file_of_bytes(path, &file_name, bytes)
}

/// a file holding nothing yet: its bytes and their hash
fn plan_file_empty(path: &str, file_name: &str, bytes: Vec<u8>) -> PlanFile {
    PlanFile {
        path: path.to_string(),
        file_name: file_name.to_string(),
        file_hash: sha256_hex(&bytes),
        container: "yaml",
        manifest: Value::Null,
        integrity: None,
        resource_by: HashMap::new(),
        plan_key_list: Vec::new(),
        connection_list: Vec::new(),
        refused_list: Vec::new(),
        note_list: Vec::new(),
        output_folder: String::new(),
        action_output_list: Vec::new(),
        action_output_default: String::new(),
        source: "",
        left_out_list: Vec::new(),
        bytes,
    }
}

/// A plan file of another format than the input's (source: which, "check-plan"), read by who gives the one
/// plan kept in versions it holds, written in the format: **the file is kept as it was given** (its bytes,
/// their hash: what a run freezes), the plan is what is listed, chosen and run. left_out_list: the actions
/// of its plan that are in no version of it, each with why
pub fn plan_file_of_plan(path: &str, file_name: &str, bytes: Vec<u8>, source: &'static str, plan: &Value, left_out_list: Vec<LeftOut>) -> Result<PlanFile> {
    let mut file = plan_file_empty(path, file_name, bytes);
    let resource = resource_check(plan, KIND_VERSIONED_PLAN).map_err(|error| invalid(format!("{file_name} is no plan file: {}", error.message)))?;
    let id = text_at(&resource, "id").to_string();
    file.source = source;
    file.left_out_list = left_out_list;
    file.plan_key_list.push((KIND_VERSIONED_PLAN.to_string(), id.clone()));
    file.resource_by.insert((KIND_VERSIONED_PLAN.to_string(), id), resource);
    Ok(file)
}

pub fn plan_file_of_bytes(path: &str, file_name: &str, bytes: Vec<u8>) -> Result<PlanFile> {
    let mut file = plan_file_empty(path, file_name, bytes);
    // a zip starts with PK: a pack
    if file.bytes.starts_with(b"PK") {
        file.container = "zip";
        pack_read(&mut file)?;
    } else {
        let text = utf8_text(file.bytes.clone(), file_name)?;
        let raw = yaml_read(&text).map_err(|error| invalid(format!("{file_name} is no plan file: {}", error.message)))?;
        let said_kind = raw.get("kind").and_then(Value::as_str).unwrap_or("").to_string();
        if said_kind == KIND_PLAN {
            return Err(invalid(format!(
                "{file_name} is a single migration check plan alone: it names its actions, which are files of their own. Give the pack (zip) holding it with its actions"
            )));
        }
        let resource = resource_check(&raw, KIND_VERSIONED_PLAN).map_err(|error| invalid(format!("{file_name} is no plan file: {}", error.message)))?;
        file.output_folder = raw.get("outputFolder").filter(|said| !said.is_null()).map(text_of).unwrap_or_default().trim().to_string();
        file.action_output_default = raw.get("actionOutputFolder").filter(|said| !said.is_null()).map(text_of).unwrap_or_default().trim().to_string();
        // what each action says of where its results go, version by version (the format leaves the key out)
        for (index, version) in list_at(&raw, "versionList").iter().enumerate() {
            for action in list_at(&version["plan"], "actionList") {
                let said = action.get("outputFolder").filter(|said| !said.is_null()).map(text_of).unwrap_or_default().trim().to_string();
                if !said.is_empty() {
                    file.action_output_list.push((index as i64 + 1, text_at(action, "id").to_string(), said));
                }
            }
        }
        let unknown = resource_unknown_key_list(&raw);
        if !unknown.is_empty() {
            file.note_list.push(format!("{file_name}: {} {} not of the format this version reads: left out", unknown.join(", "), if unknown.len() == 1 { "is" } else { "are" }));
        }
        let id = text_at(&resource, "id").to_string();
        file.resource_by.insert((KIND_VERSIONED_PLAN.to_string(), id), resource);
    }
    let mut plan_list: Vec<(usize, String, String, String)> = file
        .resource_by
        .iter()
        .filter(|((kind, _), _)| kind == KIND_VERSIONED_PLAN || kind == KIND_PLAN)
        .map(|((kind, id), resource)| (KIND_LIST.iter().position(|one| one == kind).unwrap_or(9), text_at(resource, "timeCreated").to_string(), kind.clone(), id.clone()))
        .collect();
    plan_list.sort();
    file.plan_key_list = plan_list.into_iter().map(|(_, _, kind, id)| (kind, id)).collect();
    if file.plan_key_list.is_empty() {
        let why = if file.refused_list.is_empty() { String::new() } else { format!(" ({} of its files could not be read: {})", file.refused_list.len(), text_at(&file.refused_list[0], "why")) };
        return Err(invalid(format!("{file_name} holds no migration check plan{why}")));
    }
    Ok(file)
}

/// A pack read into the file. Refused whole: no zip, no manifest, a manifest of another format or
/// of a later one, an entry naming a place outside the pack. An entry the format refuses is said
/// in refused_list, the others read
fn pack_read(file: &mut PlanFile) -> Result<()> {
    let file_name = file.file_name.clone();
    let no_pack = || invalid(format!("{file_name} is no pack: a pack is a zip written by Export… of the tools"));
    let mut archive = zip::ZipArchive::new(Cursor::new(file.bytes.clone())).map_err(|_| no_pack())?;
    if archive.len() > ENTRY_COUNT_MAX {
        return Err(invalid(format!("the pack holds more than {ENTRY_COUNT_MAX} entries")));
    }
    let mut entry_by: Vec<(String, Vec<u8>)> = Vec::new();
    for index in 0..archive.len() {
        let mut entry = archive.by_index(index).map_err(|_| no_pack())?;
        let Ok(name) = entry.name().map(|name| name.to_string()) else { return Err(no_pack()) };
        if name.ends_with('/') {
            continue;
        }
        if name.starts_with('/') || name.split('/').any(|part| part == "..") || name.contains('\\') || name.contains(':') {
            return Err(invalid(format!("the pack names a file outside itself ({name}): it is not read")));
        }
        // only what this tool reads is taken out of the zip: the manifest, the resources of the format, the
        // connections (lock.yaml is the container's: pack_lock.rs reads it, every file hashed)
        let is_wanted = name == MANIFEST_NAME || entry_regex().is_match(&name) || connection_entry_regex().is_match(&name);
        if !is_wanted {
            continue;
        }
        if entry.size() > ENTRY_SIZE_MAX {
            file.refused_list.push(json!({ "file": name, "why": format!("larger than {} MB", ENTRY_SIZE_MAX / 1024 / 1024) }));
            continue;
        }
        let mut bytes = Vec::with_capacity(entry.size() as usize);
        entry.read_to_end(&mut bytes).map_err(|error| invalid(format!("{name} of the pack cannot be read: {error}")))?;
        entry_by.push((name, bytes));
    }
    let Some((_, manifest_bytes)) = entry_by.iter().find(|(name, _)| name == MANIFEST_NAME) else {
        return Err(invalid(format!("{file_name} is no pack: it holds no {MANIFEST_NAME}")));
    };
    let manifest = yaml_read(&utf8_text(manifest_bytes.clone(), MANIFEST_NAME)?)?;
    let said_format = manifest.get("format").filter(|said| truthy(Some(said))).map(dmt_base::value::text_of).unwrap_or_default();
    // dmt.pack/N, or a format of earlier versions of the same layout
    if let Some(number) = format_number_of(manifest.get("format"), PACK_FORMAT_PREFIX) {
        if number > PACK_FORMAT_NUMBER {
            return Err(invalid(format!("the pack is written in the format {said_format}, which this version of the tool does not read yet (it reads up to {PACK_FORMAT}): update the tool")));
        }
    } else if let Some(number) = LEGACY_PREFIX_LIST.iter().find_map(|prefix| format_number_of(manifest.get("format"), prefix)) {
        if number > 1 {
            return Err(invalid(format!("the pack is written in the format {said_format}, which this version of the tool does not read")));
        }
    } else {
        return Err(invalid(format!("{MANIFEST_NAME} says the format {}, not {PACK_FORMAT}", if said_format.is_empty() { "nothing" } else { &said_format })));
    }
    let mut kept = Map::new();
    for key in ["format", "name", "description", "written", "lock", "copiedFrom"] {
        if let Some(said) = manifest.get(key) {
            kept.insert(key.into(), said.clone());
        }
    }
    file.manifest = Value::Object(kept);
    for (name, bytes) in entry_by {
        if name == MANIFEST_NAME {
            continue;
        }
        if connection_entry_regex().is_match(&name) {
            match utf8_text(bytes, &name).and_then(|text| yaml_read(&text)) {
                Ok(raw) => file.connection_list.push(raw),
                Err(error) => file.refused_list.push(json!({ "file": name, "why": error.message })),
            }
            continue;
        }
        let Some(found) = entry_regex().captures(&name) else { continue };
        let (kind, id) = (found[1].to_string(), found[2].to_string());
        if !KIND_LIST.contains(&kind.as_str()) {
            continue;
        }
        let read = || -> Result<(Value, Value)> {
            let mut raw = yaml_read(&utf8_text(bytes.clone(), &name)?)?;
            if raw.is_null() {
                raw = json!({});
            }
            if let Some(map) = raw.as_object_mut() {
                if !truthy(map.get("kind")) {
                    map.insert("kind".into(), json!(kind));
                }
                if !truthy(map.get("id")) {
                    map.insert("id".into(), json!(id));
                }
            }
            let resource = resource_check(&raw, &kind)?;
            if text_at(&resource, "id") != id {
                return Err(invalid(format!("it says the id {}, and stands as {id}", text_at(&resource, "id"))));
            }
            Ok((raw, resource))
        };
        match read() {
            Ok((raw, resource)) => {
                let unknown = resource_unknown_key_list(&raw);
                if !unknown.is_empty() {
                    file.note_list.push(format!("{name}: {} {} not of the format this version reads: left out", unknown.join(", "), if unknown.len() == 1 { "is" } else { "are" }));
                }
                file.resource_by.insert((kind, id), resource);
            }
            Err(error) => file.refused_list.push(json!({ "file": name, "kind": kind, "id": id, "why": error.message })),
        }
    }
    // the pack held against its lock: every file of it hashed (never refused for it: said)
    file.integrity = Some(pack_integrity(&file.bytes)?);
    Ok(())
}

impl PlanFile {
    /// the folder an action says its results for people go into (action_output_list): of the version
    /// said, else of whichever says one last, else the one the file says for every action
    /// (action_output_default); empty: none said. As written: its placeholders are filled in by whoever runs it
    pub fn action_output_folder(&self, version: Option<i64>, id: &str) -> String {
        let of = |wanted: Option<i64>| self.action_output_list.iter().rev().find(|(number, one, _)| one == id && wanted.is_none_or(|wanted| *number == wanted || *number == 0)).map(|(_, _, folder)| folder.clone());
        version.and_then(|number| of(Some(number))).or_else(|| of(None)).unwrap_or_else(|| self.action_output_default.clone())
    }

    pub fn resource(&self, kind: &str, id: &str) -> Option<&Value> {
        self.resource_by.get(&(kind.to_string(), id.to_string()))
    }

    /// the plans of the file as a person chooses among them: each with its versions (the first
    /// first), how many actions each holds, which is kept as it is
    pub fn plan_describe_list(&self) -> Vec<Value> {
        let mut out = Vec::new();
        for (kind, id) in &self.plan_key_list {
            let Some(resource) = self.resource(kind, id) else { continue };
            let mut version_list = Vec::new();
            if kind == KIND_VERSIONED_PLAN {
                for (index, version) in list_at(resource, "versionList").iter().enumerate() {
                    version_list.push(json!({
                        "number": index + 1,
                        "alias": text_at(version, "alias"),
                        "note": text_at(version, "note"),
                        "time": text_at(version, "time"),
                        "isLocked": truthy(version.get("isLocked")),
                        "actionCount": list_at(&version["plan"], "actionList").len(),
                        "name": text_at(&version["plan"], "name"),
                    }));
                }
            }
            out.push(json!({
                "kind": kind,
                "id": id,
                "name": text_at(resource, "name"),
                "description": text_at(resource, "description"),
                "timeUpdated": text_at(resource, "timeUpdated"),
                "actionCount": if kind == KIND_PLAN { list_at(resource, "actionList").len() } else { version_list.last().and_then(|one| one["actionCount"].as_u64()).unwrap_or(0) as usize },
                "versionList": version_list,
            }));
        }
        out
    }
}

/// The plan as run: one plan of the file, one version of it, with its actions whole and the option
/// set mappings its rules name, and nothing left to look up. What it names that the file lacks is
/// said in the notes answered with it (an action a single plan names, a mapping a rule goes through):
/// the action is left out, the rule is left out when the plan is compiled.
///
/// version: of a plan kept in versions, its number (1, 2, …); None: the latest
pub fn plan_run_build(file: &PlanFile, kind: &str, id: &str, version: Option<usize>) -> Result<(Value, Vec<String>)> {
    let Some(resource) = file.resource(kind, id) else {
        return Err(not_found(format!("{} holds no {} {id}", file.file_name, format::kind_label(kind))));
    };
    let mut note_list: Vec<String> = Vec::new();
    let mut plan = Map::new();
    plan.insert("kind".into(), json!(kind));
    plan.insert("id".into(), json!(id));
    let body: Value;
    let mut action_list: Vec<Value> = Vec::new();
    let version_said: Value;
    if kind == KIND_VERSIONED_PLAN {
        let said = list_at(resource, "versionList");
        let number = version.unwrap_or(said.len());
        if number < 1 || number > said.len() {
            return Err(not_found(format!("{} has no version {number}: it has {}", text_at(resource, "name"), said.len())));
        }
        let one = &said[number - 1];
        body = one["plan"].clone();
        version_said = json!({
            "number": number,
            "count": said.len(),
            "alias": text_at(one, "alias"),
            "note": text_at(one, "note"),
            "time": text_at(one, "time"),
            "isLocked": truthy(one.get("isLocked")),
        });
        action_list = list_at(&body, "actionList").to_vec();
    } else if kind == KIND_PLAN {
        body = resource.clone();
        version_said = Value::Null;
        for reference in list_at(resource, "actionList") {
            let action_id = text_at(reference, "id");
            match file.resource(KIND_ACTION, action_id) {
                Some(action) => {
                    // an action kept alone, as a plan holds one: its id, its name, then its keys
                    let mut one = Map::new();
                    one.insert("id".into(), json!(action_id));
                    one.insert("name".into(), json!(text_at(action, "name")));
                    for (key, value) in action.as_object().into_iter().flatten() {
                        if !["format", "kind", "id", "name", "timeCreated", "timeUpdated"].contains(&key.as_str()) {
                            one.insert(key.clone(), value.clone());
                        }
                    }
                    action_list.push(Value::Object(one));
                }
                None => {
                    let name = Some(text_at(reference, "name")).filter(|name| !name.is_empty()).unwrap_or(action_id);
                    note_list.push(format!("the plan names the action {name}, which the file does not hold: left out"));
                }
            }
        }
    } else {
        return Err(invalid(format!("a {} is no plan", format::kind_label(kind))));
    }
    plan.insert("name".into(), json!(Some(text_at(&body, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(resource, "name"))));
    for key in ["description", "note"] {
        let said = text_at(&body, key);
        if !said.is_empty() {
            plan.insert(key.into(), json!(said));
        }
    }
    // the option set mappings its rules go through, each once, in the order they are met
    let mut choice_map_list: Vec<Value> = Vec::new();
    let mut seen: Vec<String> = Vec::new();
    for action in &action_list {
        for rule in list_at(action, "columnList") {
            let reference = &rule["choice"]["map"];
            let map_id = text_at(reference, "ref");
            if map_id.is_empty() || seen.iter().any(|one| one == map_id) {
                continue;
            }
            seen.push(map_id.to_string());
            match file.resource(KIND_CHOICE_MAP, map_id) {
                Some(mapping) => {
                    let mut one = Map::new();
                    for key in ["id", "name", "source", "target", "optionList", "onMissing"] {
                        if let Some(said) = mapping.get(key) {
                            one.insert(key.into(), said.clone());
                        }
                    }
                    choice_map_list.push(Value::Object(one));
                }
                None => {
                    let name = Some(text_at(reference, "name")).filter(|name| !name.is_empty()).unwrap_or(map_id);
                    note_list.push(format!("a rule goes through the option set mapping {name}, which the file does not hold"));
                }
            }
        }
    }
    let mut out = Map::new();
    out.insert("format".into(), json!(PLAN_RUN_FORMAT));
    out.insert("plan".into(), Value::Object(plan));
    out.insert("version".into(), version_said);
    for side in format::SIDE_LIST {
        out.insert(side.into(), body.get(side).cloned().unwrap_or_else(|| json!({ "name": "" })));
    }
    out.insert("option".into(), body.get("option").cloned().unwrap_or_else(|| json!({})));
    out.insert("actionList".into(), Value::Array(action_list));
    out.insert("choiceMapList".into(), Value::Array(choice_map_list));
    Ok((Value::Object(out), note_list))
}

/// the hash of a plan as run: sha-256 of it written the same every time
pub fn plan_hash(plan_run: &Value) -> String {
    sha256_hex(canonical_json(plan_run).as_bytes())
}

/// the hash of one action of a plan as run, with the mappings of the plan (a rule may go through any)
pub fn action_hash(plan_run: &Value, action: &Value) -> String {
    sha256_hex(canonical_json(&json!({ "action": action, "choiceMapList": plan_run["choiceMapList"], "option": plan_run["option"] })).as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    fn versioned_text() -> String {
        r#"
format: dmt.check-input/1
kind: versioned-plan
id: p1
name: Members
versionList:
  - alias: first
    plan:
      name: Members
      source: { name: Legacy }
      target: { name: Cloud }
      actionList:
        - { id: a1, name: count, check: row-count, source: { table: { logical: new_a, columnList: [] } }, target: { table: { logical: new_a, columnList: [] } } }
  - plan:
      name: Members 2
      source: { name: Legacy }
      target: { name: Cloud }
      option: { batchSize: 50 }
      actionList:
        - { id: a1, name: count, check: row-count, source: { table: { logical: new_a, columnList: [] } }, target: { table: { logical: new_a, columnList: [] } } }
        - id: a2
          name: ''
          source: { table: { logical: new_a, columnList: [{ logical: new_kind, type: Picklist }] } }
          target: { table: { logical: new_a, columnList: [{ logical: new_kind, type: Picklist }] } }
          columnList:
            - { source: new_kind, target: new_kind, compare: choice, choice: { by: map, map: { ref: m1, name: Kinds } } }
"#
        .to_string()
    }

    fn pack_bytes(entry_list: &[(&str, &str)]) -> Vec<u8> {
        let mut writer = zip::ZipWriter::new(Cursor::new(Vec::new()));
        for (name, text) in entry_list {
            writer.start_file(*name, zip::write::SimpleFileOptions::default()).unwrap();
            writer.write_all(text.as_bytes()).unwrap();
        }
        writer.finish().unwrap().into_inner()
    }

    #[test]
    fn a_resource_file_of_a_versioned_plan_is_a_plan_file() {
        let file = plan_file_of_bytes("/x/plan.yaml", "plan.yaml", versioned_text().into_bytes()).unwrap();
        assert_eq!(file.container, "yaml");
        let said = file.plan_describe_list();
        assert_eq!(said.len(), 1);
        assert_eq!(said[0]["versionList"].as_array().unwrap().len(), 2);
        assert_eq!(said[0]["versionList"][0]["isLocked"], true);
        let (latest, note_list) = plan_run_build(&file, "versioned-plan", "p1", None).unwrap();
        assert_eq!(latest["version"]["number"], 2);
        assert_eq!(latest["plan"]["name"], "Members 2");
        assert_eq!(latest["actionList"].as_array().unwrap().len(), 2);
        // the mapping its rule names is not in the file: said
        assert_eq!(note_list.len(), 1);
        let (first, _) = plan_run_build(&file, "versioned-plan", "p1", Some(1)).unwrap();
        assert_eq!(first["version"]["alias"], "first");
        assert_ne!(plan_hash(&first), plan_hash(&latest));
        assert_eq!(plan_hash(&latest), plan_hash(&plan_run_build(&file, "versioned-plan", "p1", Some(2)).unwrap().0));
    }

    #[test]
    fn a_pack_holds_plans_with_what_they_name() {
        let manifest = "format: dmt.check-input-pack/1\nname: test\n";
        let mapping = "kind: choice-map\nid: m1\nname: Kinds\nsource: { choice: a }\ntarget: { choice: b }\noptionList: [{ source: 1, target: 10 }]\n";
        let single = "kind: plan\nid: s1\nname: Single\nsource: { name: L }\ntarget: { name: C }\nactionList: [{ id: x1, name: X }, { id: gone, name: Gone }]\n";
        let action = "kind: action\nid: x1\nname: X\ncheck: row-count\nsource: { table: { logical: new_a, columnList: [] } }\ntarget: { table: { logical: new_a, columnList: [] } }\n";
        let connection = "format: dmt.resource/1\nkind: connection\nname: Legacy\nkey: c1\nitemList: [{ part: '', kind: connection, data: { name: Legacy, method: webapi, url: 'http://x', auth: { kind: none } } }]\n";
        let bytes = pack_bytes(&[
            ("pack.yaml", manifest), ("versioned-plan/p1.yaml", &versioned_text()), ("choice-map/m1.yaml", mapping), ("plan/s1.yaml", single), ("action/x1.yaml", action),
            ("action/bad.yaml", "kind: action\nid: bad\ncheck: nothing\n"), ("resource/connection/c1.yaml", connection), ("plugin/query/query/q1.yaml", "x: 1\n"),
        ]);
        let file = plan_file_of_bytes("/x/pack.zip", "pack.zip", bytes).unwrap();
        assert_eq!(file.container, "zip");
        assert_eq!(file.plan_key_list, vec![("versioned-plan".to_string(), "p1".to_string()), ("plan".to_string(), "s1".to_string())]);
        assert_eq!(file.refused_list.len(), 1);
        assert_eq!(file.connection_list.len(), 1);
        let (run, note_list) = plan_run_build(&file, "versioned-plan", "p1", None).unwrap();
        assert!(note_list.is_empty());
        assert_eq!(run["choiceMapList"][0]["id"], "m1");
        let (single_run, note_list) = plan_run_build(&file, "plan", "s1", None).unwrap();
        assert_eq!(single_run["actionList"].as_array().unwrap().len(), 1);
        assert_eq!(single_run["actionList"][0]["id"], "x1");
        assert_eq!(note_list.len(), 1);
        assert!(single_run["version"].is_null());
        // a pack of the format before is checked too: no lock, its hash alone
        let integrity = file.integrity.as_ref().unwrap();
        assert!(!integrity.is_locked);
        assert_eq!(integrity.pack_hash.len(), 64);
    }

    #[test]
    fn a_pack_of_every_tool_is_read_and_held_against_its_lock() {
        // dmt.pack/1: entryList for the order and the names, lock.yaml beside the entries, a plugin's entry left where it is
        let entry = |time: &str| -> Vec<(String, String)> {
            vec![
                ("pack.yaml".into(), format!("format: dmt.pack/1\nname: test\nentryList:\n  - {{ type: input, kind: versioned-plan, id: p1, name: Members, file: versioned-plan/p1.yaml }}\nlock: {{ time: '{time}', by: test, version: '0' }}\n")),
                ("versioned-plan/p1.yaml".into(), versioned_text()),
                ("plugin/query/query/q1.yaml".into(), "x: 1\n".into()),
            ]
        };
        let locked = |list: &[(String, String)]| -> Vec<u8> {
            let mut file_list: Vec<(String, String, usize)> = list.iter().map(|(name, text)| (name.clone(), sha256_hex(text.as_bytes()), text.len())).collect();
            file_list.sort();
            let pack_hash = dmt_pack::pack_hash_of(&file_list.iter().map(|(path, sha, _)| (path.clone(), sha.clone())).collect::<Vec<_>>());
            let lock = format!(
                "format: dmt.pack-lock/1\nalgorithm: sha-256\nfileList:\n{}packHash: {pack_hash}\n",
                file_list.iter().map(|(path, sha, size)| format!("  - {{ path: {path}, size: {size}, sha256: {sha} }}\n")).collect::<String>()
            );
            let mut all: Vec<(&str, &str)> = list.iter().map(|(name, text)| (name.as_str(), text.as_str())).collect();
            all.push(("lock.yaml", &lock));
            pack_bytes(&all)
        };
        let list = entry("2026-12-13T10:02:11.000+09:00");
        let file = plan_file_of_bytes("/x/pack.zip", "pack.zip", locked(&list)).unwrap();
        assert_eq!(file.plan_key_list, vec![("versioned-plan".to_string(), "p1".to_string())]);
        assert!(file.refused_list.is_empty() && file.note_list.is_empty(), "{:?} {:?}", file.refused_list, file.note_list);
        let integrity = file.integrity.as_ref().unwrap();
        assert!(integrity.is_locked && integrity.is_intact, "{:?}", integrity.problem_list);
        assert_eq!(file.manifest["lock"]["time"], "2026-12-13T10:02:11.000+09:00");
        // changed since it was locked (a plan written anew, its lock.yaml kept): read all the same, the warning beside it
        let mut lock = String::new();
        zip::ZipArchive::new(Cursor::new(locked(&list))).unwrap().by_name("lock.yaml").unwrap().read_to_string(&mut lock).unwrap();
        let changed = versioned_text().replace("Members 2", "Members two");
        let file = plan_file_of_bytes("/x/pack.zip", "pack.zip", pack_bytes(&[(&list[0].0, &list[0].1), ("versioned-plan/p1.yaml", &changed), (&list[2].0, &list[2].1), ("lock.yaml", &lock)])).unwrap();
        let integrity = file.integrity.as_ref().unwrap();
        assert!(integrity.is_broken());
        assert_eq!(integrity.problem_list, vec!["versioned-plan/p1.yaml was changed"]);
        assert_eq!(plan_run_build(&file, "versioned-plan", "p1", None).unwrap().0["plan"]["name"], "Members two");
        // a plan file of yaml is no pack: nothing to hold it against
        assert!(plan_file_of_bytes("/x/plan.yaml", "plan.yaml", versioned_text().into_bytes()).unwrap().integrity.is_none());
    }

    #[test]
    fn what_is_no_plan_file_is_refused() {
        assert!(plan_file_of_bytes("/x/a.yaml", "a.yaml", b"kind: action\nid: a1\n".to_vec()).is_err());
        assert!(plan_file_of_bytes("/x/a.zip", "a.zip", pack_bytes(&[("versioned-plan/p1.yaml", "x: 1\n")])).is_err());
        assert!(plan_file_of_bytes("/x/a.zip", "a.zip", pack_bytes(&[("pack.yaml", "format: dmt.pack/2\n")])).unwrap_err().message.contains("update the tool"));
        assert!(plan_file_of_bytes("/x/a.zip", "a.zip", pack_bytes(&[("pack.yaml", "format: dmt.check-input-pack/2\n")])).unwrap_err().message.contains("does not read"));
        assert!(plan_file_of_bytes("/x/a.zip", "a.zip", pack_bytes(&[("pack.yaml", "format: dmt.other/1\n")])).unwrap_err().message.contains("not dmt.pack/1"));
        assert!(plan_file_of_bytes("/x/a.zip", "a.zip", pack_bytes(&[("pack.yaml", "format: dmt.check-input-pack/1\n"), ("../x.yaml", "a: 1\n")])).is_err());
    }
}
