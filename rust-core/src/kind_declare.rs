//! A kind of resource declared once (doc/dmt_core_resource.md#a-kind; python's `dmt/kind/kind_declare.py`, answer for
//! answer): the items it holds by type, its actions with what each takes and gives, its slots, its special exports,
//! where its code is. One file a kind (dmt.kind/1): `plugin.yaml` of a plugin's folder, `backend/dmt/kind/core/{kind}.yaml`
//! for a kind of the core (read from python's backend, which every build carries), the types it declares in the folder
//! it names (typeDir), read into the one type set of the program (types/README.md).
//!
//! ```text
//! kind_read(data, where)      a declaration checked and made whole, as python's (the same keys in the same order)
//! KindSet                     the kinds of a program and their types: get, find, list, problems, action_of,
//!                             export_of, hold_of, describe
//! kind_set()                  the set of this program: the kinds of the core, then the plugins found (kind.rs
//!                             plugin_dir_list), read once for those folders
//! param_checked(schema, param, what)   the parameters of an action or a special export held against its schema
//! ```

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use serde_json::{Map, Value, json};
use type_system::{TypeSet, ref_parse, schema_check, schema_keyword_problem};

use dmt_base::error::{Error, Result, invalid, not_found};
use dmt_base::value::{text_at, truthy};

use crate::fileio::yaml_read;

pub const KIND_FORMAT: &str = "dmt.kind/1";
pub const KIND_FILE_PLUGIN: &str = "plugin.yaml";
const KEY_LIST: [&str; 13] = ["format", "id", "label", "what", "version", "icon", "isPlugin", "typeDir", "holdList", "slotList", "actionList", "exportList", "beforeList"];
const KEY_LAST: &str = "implement";
const LANGUAGE_LIST: [&str; 2] = ["python", "rust"];
const ACTION_KEY_LIST: [&str; 8] = ["id", "label", "what", "isRecorded", "paramSchema", "inputList", "outputList", "implement"];

/// a declaration that does not read: a mistake of whoever wrote it (python's KindDeclareError)
fn declare_error(message: String) -> Error {
    Error::new(-1, format!("KindDeclareError: {message}"))
}

/// lowercase words joined by hyphens
fn is_kind_id(text: &str) -> bool {
    let mut part_list = text.split('-');
    let first = part_list.next().unwrap_or("");
    first.chars().next().is_some_and(|one| one.is_ascii_lowercase())
        && first.chars().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit())
        && part_list.all(|part| !part.is_empty() && part.chars().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit()))
}

/// a name of an input, an output, a slot: ^[a-z][A-Za-z0-9]*$
fn is_name(text: &str) -> bool {
    text.chars().next().is_some_and(|one| one.is_ascii_lowercase()) && text.chars().all(|one| one.is_ascii_alphanumeric())
}

fn text_or(value: Option<&Value>, default: &str) -> String {
    match value {
        Some(Value::String(text)) if !text.is_empty() => text.clone(),
        Some(one) if truthy(Some(one)) => type_system::schema::value_text(one),
        _ => default.to_string(),
    }
}

fn bool_of(value: Option<&Value>) -> bool {
    truthy(value)
}

fn list_of(value: Option<&Value>) -> Vec<Value> {
    value.filter(|one| truthy(Some(one))).and_then(Value::as_array).cloned().unwrap_or_default()
}

pub fn kind_read(data: &Value, where_: &str) -> Result<Value> {
    let refuse = |message: String| declare_error(format!("{where_}: {message}"));
    let type_checked = |value: Option<&Value>, what: &str| -> Result<String> {
        match value.filter(|one| ref_parse(one).is_some()).and_then(Value::as_str) {
            Some(one) => Ok(one.to_string()),
            None => Err(refuse(format!("{what} names a type, as id/version"))),
        }
    };
    let schema_checked = |value: Option<&Value>, what: &str| -> Result<Value> {
        match value.filter(|one| !one.is_null()) {
            None => Ok(json!({ "type": "object" })),
            Some(schema) => {
                let problem = schema_keyword_problem(schema, "");
                if problem.is_empty() { Ok(schema.clone()) } else { Err(refuse(format!("{what}: {problem}"))) }
            }
        }
    };
    let Some(map) = data.as_object().filter(|map| map.get("format").and_then(Value::as_str) == Some(KIND_FORMAT)) else {
        return Err(refuse(format!("no declaration of a kind (format: {KIND_FORMAT})")));
    };
    for key in map.keys() {
        if !KEY_LIST.contains(&key.as_str()) && key != KEY_LAST {
            return Err(refuse(format!("{key} is no key of a kind ({}, {KEY_LAST})", KEY_LIST.join(", "))));
        }
    }
    let Some(kind_id) = map.get("id").and_then(Value::as_str).filter(|one| is_kind_id(one)) else {
        return Err(refuse("id is lowercase words joined by hyphens".into()));
    };
    let version = match map.get("version") {
        None => 1,
        Some(said) => match said.as_i64().filter(|one| !said.is_boolean() && *one >= 1) {
            Some(one) => one,
            None => return Err(refuse("version is a whole number, 1 or more".into())),
        },
    };
    let mut one = Map::new();
    one.insert("id".into(), json!(kind_id));
    one.insert("label".into(), json!(text_or(map.get("label"), kind_id)));
    one.insert("what".into(), json!(text_or(map.get("what"), "")));
    one.insert("version".into(), json!(version));
    one.insert("icon".into(), json!(text_or(map.get("icon"), "")));
    one.insert("isPlugin".into(), json!(bool_of(map.get("isPlugin"))));
    one.insert("typeDir".into(), json!(text_or(map.get("typeDir"), "")));
    let mut hold_list = Vec::new();
    for each in list_of(map.get("holdList")) {
        if !each.is_object() {
            return Err(refuse("holdList is a list of { type, label }".into()));
        }
        let node = text_or(each.get("node"), "");
        if !node.is_empty() && !is_kind_id(&node) {
            return Err(refuse("node of a holdList entry is its word in paths: lowercase words joined by hyphens".into()));
        }
        let type_ref = type_checked(each.get("type"), "holdList")?;
        let label = text_or(each.get("label"), &type_ref);
        let label_many = text_or(each.get("labelMany"), &format!("{label}s"));
        hold_list.push(json!({
            "type": type_ref, "label": label, "labelMany": label_many, "node": node,
            "isLoadable": bool_of(each.get("isLoadable")), "isLoadedOnly": bool_of(each.get("isLoadedOnly")), "isVersioned": bool_of(each.get("isVersioned")),
        }));
    }
    one.insert("holdList".into(), Value::Array(hold_list));
    let mut slot_list = Vec::new();
    for each in list_of(map.get("slotList")) {
        let (name, kind) = (text_at(&each, "name"), text_at(&each, "kind"));
        if !each.is_object() || !is_name(name) || !is_kind_id(kind) {
            return Err(refuse("slotList is a list of { name, kind }".into()));
        }
        slot_list.push(json!({ "name": name, "kind": kind, "isMany": bool_of(each.get("isMany")), "isOptional": bool_of(each.get("isOptional")), "what": text_or(each.get("what"), "") }));
    }
    one.insert("slotList".into(), Value::Array(slot_list));
    let mut action_list = Vec::new();
    for each in list_of(map.get("actionList")) {
        let action_id = text_at(&each, "id").to_string();
        if !each.is_object() || !is_kind_id(&action_id) {
            return Err(refuse("an action has an id: lowercase words joined by hyphens".into()));
        }
        let mut action = Map::new();
        action.insert("id".into(), json!(action_id));
        action.insert("label".into(), json!(text_or(each.get("label"), &action_id)));
        action.insert("what".into(), json!(text_or(each.get("what"), "")));
        action.insert("isRecorded".into(), json!(each.get("isRecorded") != Some(&Value::Bool(false))));
        action.insert("paramSchema".into(), schema_checked(each.get("paramSchema"), &format!("the parameters of {action_id}"))?);
        for key in each.as_object().into_iter().flatten().map(|(key, _)| key) {
            if !ACTION_KEY_LIST.contains(&key.as_str()) {
                return Err(refuse(format!("{key} is no key of an action")));
            }
        }
        let mut name_seen: Vec<String> = Vec::new();
        for way in ["inputList", "outputList"] {
            let mut said_list = Vec::new();
            for put in list_of(each.get(way)) {
                let name = text_at(&put, "name").to_string();
                if !put.is_object() || !is_name(&name) || name_seen.contains(&name) {
                    return Err(refuse(format!("{way} of {action_id} is a list of {{ name, type }}, each name once")));
                }
                name_seen.push(name.clone());
                let mut said = Map::new();
                said.insert("name".into(), json!(name));
                said.insert("type".into(), json!(type_checked(put.get("type"), &format!("{name} of {action_id}"))?));
                said.insert("label".into(), json!(text_or(put.get("label"), &name)));
                if way == "inputList" {
                    said.insert("isOptional".into(), json!(bool_of(put.get("isOptional"))));
                    said.insert("isMany".into(), json!(bool_of(put.get("isMany"))));
                }
                said_list.push(Value::Object(said));
            }
            action.insert(way.into(), Value::Array(said_list));
        }
        action_list.push(Value::Object(action));
    }
    one.insert("actionList".into(), Value::Array(action_list));
    let mut export_list = Vec::new();
    for each in list_of(map.get("exportList")) {
        let export_id = text_at(&each, "id").to_string();
        if !each.is_object() || !is_kind_id(&export_id) {
            return Err(refuse("a special export has an id: lowercase words joined by hyphens".into()));
        }
        let gives = each.get("gives").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        if !gives.is_object() || !text_at(&gives, "extension").starts_with('.') {
            return Err(refuse(format!("the special export {export_id} says what it gives: {{ extension: .xlsx }}")));
        }
        let mut also_list: Vec<Value> = Vec::new();
        for put in list_of(each.get("inputList")) {
            // what else it is told as items (a scope to narrow by): found by type, as the inputs of an action
            let name = text_at(&put, "name").to_string();
            if !put.is_object() || !is_name(&name) || also_list.iter().any(|said| said["name"] == name.as_str()) {
                return Err(refuse(format!("inputList of {export_id} is a list of {{ name, type }}, each name once")));
            }
            also_list.push(json!({
                "name": name, "type": type_checked(put.get("type"), &format!("{name} of {export_id}"))?, "label": text_or(put.get("label"), &name),
                "isOptional": bool_of(put.get("isOptional")), "isMany": bool_of(put.get("isMany")),
            }));
        }
        let of = type_checked(each.get("of"), &format!("of of {export_id}"))?;
        export_list.push(json!({
            "id": export_id, "label": text_or(each.get("label"), &export_id), "what": text_or(each.get("what"), ""), "of": of,
            "gives": { "extension": text_at(&gives, "extension"), "mediaType": text_or(gives.get("mediaType"), "") }, "inputList": also_list,
            "paramSchema": schema_checked(each.get("paramSchema"), &format!("the parameters of {export_id}"))?,
        }));
    }
    for (name, what, list) in [("actionList", "action", one["actionList"].clone()), ("exportList", "special export", Value::Array(export_list.clone()))] {
        let _ = name;
        let id_list: Vec<&str> = list.as_array().into_iter().flatten().map(|each| text_at(each, "id")).collect();
        let mut unique = id_list.clone();
        unique.sort();
        unique.dedup();
        if unique.len() != id_list.len() {
            return Err(refuse(format!("two {what}s of one id")));
        }
    }
    one.insert("exportList".into(), Value::Array(export_list));
    let mut before_list = Vec::new();
    for each in list_of(map.get("beforeList")) {
        // what a file written before this kind was made carries of it: a part of the file of another kind
        if !each.is_object() || !is_kind_id(text_at(&each, "of")) || !text_at(&each, "part").starts_with('.') {
            return Err(refuse("beforeList is a list of { of: the kind of a file, part: a part of it (.table-order.*), type }".into()));
        }
        before_list.push(json!({ "of": text_at(&each, "of"), "part": text_at(&each, "part"), "type": type_checked(each.get("type"), "beforeList")? }));
    }
    one.insert("beforeList".into(), Value::Array(before_list));
    let implement = map.get("implement").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    if !implement.as_object().is_some_and(|said| said.iter().all(|(language, how)| LANGUAGE_LIST.contains(&language.as_str()) && how.is_object())) {
        return Err(refuse(format!("implement says where its code is, by language ({})", LANGUAGE_LIST.join(", "))));
    }
    one.insert("implement".into(), implement);
    Ok(Value::Object(one))
}

pub struct KindSet {
    pub types: TypeSet,
    /// each kind as declared, with dir (its folder)
    kind_list: Vec<Value>,
}

impl KindSet {
    fn new() -> KindSet {
        KindSet { types: TypeSet::new(), kind_list: Vec::new() }
    }

    fn types_load(&mut self, folder: &Path, by: &str) -> Result<()> {
        self.types.load(folder, by).map(|_| ()).map_err(|error| declare_error(error.0))
    }

    /// the kinds of the core: a file each in core/, their types together in core/type/
    fn load_core(&mut self, core_dir: &Path) -> Result<()> {
        let type_dir = core_dir.join("type");
        if type_dir.is_dir() {
            self.types_load(&type_dir, "core")?;
        }
        let Ok(read) = std::fs::read_dir(core_dir) else { return Ok(()) };
        let mut name_list: Vec<PathBuf> = read.flatten().map(|one| one.path()).filter(|one| one.extension().is_some_and(|ext| ext == "yaml") && one.is_file()).collect();
        name_list.sort();
        for path in name_list {
            let said = path.to_string_lossy().to_string();
            let data = yaml_read(&path)?.unwrap_or(Value::Null);
            let mut one = kind_read(&data, &said)?;
            one["typeDir"] = json!("");
            self.add(one, core_dir)?;
        }
        Ok(())
    }

    fn load_folder(&mut self, folder: &Path) -> Result<()> {
        let path = folder.join(KIND_FILE_PLUGIN);
        let data = yaml_read(&path)?.unwrap_or(Value::Null);
        let one = kind_read(&data, &path.to_string_lossy())?;
        self.add(one, folder)
    }

    fn add(&mut self, mut one: Value, folder: &Path) -> Result<()> {
        let kind_id = text_at(&one, "id").to_string();
        if let Some(before) = self.find(&kind_id) {
            return Err(declare_error(format!("{}: the kind {kind_id} is declared already ({})", folder.display(), text_at(before, "dir"))));
        }
        one["dir"] = json!(folder.to_string_lossy());
        let type_dir = text_at(&one, "typeDir").to_string();
        if !type_dir.is_empty() {
            let path = folder.join(&type_dir);
            if !path.is_dir() {
                return Err(declare_error(format!("{}: its folder of types, {type_dir}, is not there", folder.display())));
            }
            self.types_load(&path, &kind_id)?;
        }
        self.kind_list.push(one);
        Ok(())
    }

    pub fn get(&self, kind_id: &str) -> Result<&Value> {
        self.find(kind_id).ok_or_else(|| {
            let mut id_list: Vec<&str> = self.kind_list.iter().map(|one| text_at(one, "id")).collect();
            id_list.sort();
            not_found(format!("no kind {kind_id}: this program has {}", if id_list.is_empty() { "none".to_string() } else { id_list.join(", ") }))
        })
    }

    pub fn find(&self, kind_id: &str) -> Option<&Value> {
        self.kind_list.iter().find(|one| text_at(one, "id") == kind_id)
    }

    /// the kinds: those of the core, then the plugins, each by id
    pub fn list(&self) -> Vec<&Value> {
        let mut out: Vec<&Value> = self.kind_list.iter().collect();
        out.sort_by(|a, b| (truthy(a.get("isPlugin")), text_at(a, "id")).cmp(&(truthy(b.get("isPlugin")), text_at(b, "id"))));
        out
    }

    /// what the kinds name that is not declared: a type held, taken, given or exported that no folder declares
    pub fn problems(&self) -> Vec<Value> {
        let mut out = self.types.problems();
        for one in self.list() {
            let mut named: Vec<String> = Vec::new();
            for each in one["holdList"].as_array().into_iter().flatten() {
                named.push(text_at(each, "type").to_string());
            }
            for each in one["exportList"].as_array().into_iter().flatten() {
                named.push(text_at(each, "of").to_string());
                named.extend(each["inputList"].as_array().into_iter().flatten().map(|put| text_at(put, "type").to_string()));
            }
            for action in one["actionList"].as_array().into_iter().flatten() {
                for way in ["inputList", "outputList"] {
                    named.extend(action[way].as_array().into_iter().flatten().map(|put| text_at(put, "type").to_string()));
                }
            }
            named.sort();
            named.dedup();
            for said in named {
                if self.types.get(&said).is_none() {
                    out.push(json!({ "kind": one["id"], "code": "type-unknown", "message": format!("the kind {} names {said}, which is not declared here", text_at(one, "id")) }));
                }
            }
        }
        out
    }

    pub fn action_of<'a>(&self, kind: &'a Value, action_id: &str) -> Result<&'a Value> {
        let list = kind["actionList"].as_array().map(Vec::as_slice).unwrap_or_default();
        list.iter().find(|each| text_at(each, "id") == action_id).ok_or_else(|| {
            let said: Vec<&str> = list.iter().map(|each| text_at(each, "id")).collect();
            not_found(format!("{} has no action {action_id}: it has {}", text_at(kind, "label"), if said.is_empty() { "none".to_string() } else { said.join(", ") }))
        })
    }

    pub fn export_of<'a>(&self, kind: &'a Value, export_id: &str) -> Result<&'a Value> {
        let list = kind["exportList"].as_array().map(Vec::as_slice).unwrap_or_default();
        list.iter().find(|each| text_at(each, "id") == export_id).ok_or_else(|| {
            let said: Vec<&str> = list.iter().map(|each| text_at(each, "id")).collect();
            not_found(format!("{} has no special export {export_id}: it has {}", text_at(kind, "label"), if said.is_empty() { "none".to_string() } else { said.join(", ") }))
        })
    }

    pub fn hold_of<'a>(&self, kind: &'a Value, type_ref: &str) -> Option<&'a Value> {
        kind["holdList"].as_array().into_iter().flatten().find(|each| text_at(each, "type") == type_ref)
    }

    /// the kind as declared, without its folder
    pub fn describe(&self, kind: &Value) -> Value {
        let mut out = kind.as_object().cloned().unwrap_or_default();
        out.shift_remove("dir");
        Value::Object(out)
    }
}

/// the folder of the kinds of the core: python's, beside the backend (the checkout, or resources/backend of a build)
pub fn core_dir() -> Option<PathBuf> {
    crate::docpage::tool_main_dir().map(|main| main.join("backend").join("dmt").join("kind").join("core")).filter(|dir| dir.is_dir())
}

fn set_read() -> Result<KindSet> {
    let mut made = KindSet::new();
    if let Some(core) = core_dir() {
        made.load_core(&core)?;
    }
    for folder in crate::kind::plugin_dir_list() {
        let Ok(read) = std::fs::read_dir(&folder) else { continue };
        let mut name_list: Vec<PathBuf> = read.flatten().map(|one| one.path()).filter(|one| one.join(KIND_FILE_PLUGIN).is_file()).collect();
        name_list.sort();
        for dir in name_list {
            made.load_folder(&dir)?;
        }
    }
    Ok(made)
}

/// the set of this program, read once for the folders it is read from (a test naming other folders is another set)
pub fn kind_set() -> Result<Arc<KindSet>> {
    static SET: Mutex<Option<(Vec<PathBuf>, Arc<KindSet>)>> = Mutex::new(None);
    let key: Vec<PathBuf> = core_dir().into_iter().chain(crate::kind::plugin_dir_list()).collect();
    let mut kept = SET.lock().unwrap_or_else(|poison| poison.into_inner());
    if let Some((said, set)) = kept.as_ref() {
        if *said == key {
            return Ok(set.clone());
        }
    }
    let made = Arc::new(set_read()?);
    *kept = Some((key, made.clone()));
    Ok(made)
}

/// the parameters of an action or a special export held against what it declares: refused in words
pub fn param_checked(schema: &Value, param: Option<&Value>, what: &str) -> Result<Value> {
    let value = param.filter(|one| !one.is_null()).cloned().unwrap_or_else(|| json!({}));
    let found = schema_check(schema, &value, "", None);
    if let Some(first) = found.first() {
        let at = text_at(first, "at");
        return Err(invalid(format!("{what}: {}: {}", if at.is_empty() { "its parameters" } else { at }, text_at(first, "message"))));
    }
    Ok(value)
}
