//! The types of a program (../../README.md#the-type-set): declarations read from the folders it names, and every
//! question asked of them. As python's `type_set.py` answers: the same keys in the same order, the same words.
//!
//! ```text
//! TypeSet::new()
//!   load(folder, by)                every declaration of a folder (*.yaml), with who declares them
//!   declare(data, by, where)        one declaration given as data (a test, a program declaring in code)
//!   get(ref), list(), problems(), type_of(value)
//!   check(value, ref?)              the problems of a value, each at its place; none: it holds
//!   made_of(ref), reach(given, asked), part_list(value, asked, ref?)
//!   is_of(value, ref)               whether a value is of a type, a narrowed one included
//!   base_of(ref)                    the type whose format its values say: itself, or what a narrowed type follows
//!   given_where_asked(given, asked) whether, and how, a value of one type serves where another is asked for
//!   upgrade(value, to)              the value in a newer version: (value, problems)
//!   check_give(name, fn), upgrade_give(id, version_from, version_to, fn)   code given under a name
//! ```
//!
//! A type is named `{id}/{version}` everywhere (ref). What a declaration says wrongly is refused when it is read
//! (TypeDeclareError: a mistake of the program); what a value does not hold is a problem, never an error.

use std::collections::{HashMap, HashSet, VecDeque};
use std::path::Path;

use serde_json::{Map, Value, json};

use crate::schema::{EVERY, place_value_list, py_eq, schema_check, schema_keyword_problem, schema_part_list, value_text};

pub const DECLARE_FORMAT: &str = "types.type/1";
pub const FORM_LIST: [&str; 4] = ["data", "text", "bytes", "folder"];
pub const KEY_LIST: [&str; 16] = [
    "format", "id", "version", "label", "description", "form", "lang", "mediaType", "schema", "checkList", "reads", "readBy", "file", "fileList", "narrows", "where",
];
pub const READ_WAY_LIST: [&str; 2] = ["same", "upgrade"];
pub const WHERE_TEST_LIST: [&str; 3] = ["equals", "in", "exists"];
pub const HOW_SAME: &str = "same";
pub const HOW_UPGRADE: &str = "upgrade";
pub const HOW_AS_OLDER: &str = "as-older";
pub const HOW_PART: &str = "part";
pub const HOW_NARROWED: &str = "narrowed";
pub const HOW_NO: &str = "no";

/// a declaration that does not read: a mistake of the program declaring it
#[derive(Debug, Clone, PartialEq)]
pub struct TypeDeclareError(pub String);

impl std::fmt::Display for TypeDeclareError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.0)
    }
}

impl std::error::Error for TypeDeclareError {}

pub fn ref_of(type_id: &str, version: i64) -> String {
    format!("{type_id}/{version}")
}

fn id_is(text: &str) -> bool {
    // ^[a-z][a-z0-9]*([.-][a-z0-9]+)*$
    let mut chars = text.chars().peekable();
    if !chars.next().is_some_and(|one| one.is_ascii_lowercase()) {
        return false;
    }
    let mut after_mark = false;
    for one in chars {
        if one == '.' || one == '-' {
            if after_mark {
                return false;
            }
            after_mark = true;
        } else if one.is_ascii_lowercase() || one.is_ascii_digit() {
            after_mark = false;
        } else {
            return false;
        }
    }
    !after_mark
}

/// (id, version) of `id/version`; None when it is not written so
pub fn ref_parse(said: &Value) -> Option<(String, i64)> {
    let text = said.as_str()?;
    let (type_id, version) = text.rsplit_once('/')?;
    if !id_is(type_id) || version.is_empty() || !version.chars().all(|one| one.is_ascii_digit()) {
        return None;
    }
    let version: i64 = version.parse().ok()?;
    (version >= 1).then(|| (type_id.to_string(), version))
}

fn version_of(value: Option<&Value>) -> Option<i64> {
    value.filter(|one| !one.is_boolean()).and_then(Value::as_i64)
}

fn text_of(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => String::new(),
        Some(one) if is_falsy(one) => String::new(),
        Some(one) => value_text(one),
    }
}

fn is_falsy(value: &Value) -> bool {
    match value {
        Value::Null => true,
        Value::Bool(one) => !one,
        Value::Number(number) => number.as_f64() == Some(0.0),
        Value::String(text) => text.is_empty(),
        Value::Array(list) => list.is_empty(),
        Value::Object(map) => map.is_empty(),
    }
}

fn declaration_read(data: &Value, where_: &str) -> Result<Map<String, Value>, TypeDeclareError> {
    let refuse = |message: &str| TypeDeclareError(format!("{where_}: {message}"));
    let Some(map) = data.as_object().filter(|map| map.get("format").and_then(Value::as_str) == Some(DECLARE_FORMAT)) else {
        return Err(refuse(&format!("no declaration of a type (format: {DECLARE_FORMAT})")));
    };
    for key in map.keys() {
        if !KEY_LIST.contains(&key.as_str()) {
            return Err(refuse(&format!("{key} is no key of a declaration ({})", KEY_LIST.join(", "))));
        }
    }
    let Some(type_id) = map.get("id").and_then(Value::as_str).filter(|one| id_is(one)) else {
        return Err(refuse("id is lowercase words joined by dots and hyphens"));
    };
    let Some(version) = version_of(map.get("version")).filter(|one| *one >= 1) else {
        return Err(refuse("version is a whole number, 1 or more"));
    };
    let mut one = Map::new();
    one.insert("id".into(), json!(type_id));
    one.insert("version".into(), json!(version));
    one.insert("ref".into(), json!(ref_of(type_id, version)));
    one.insert("label".into(), json!(Some(text_of(map.get("label"))).filter(|said| !said.is_empty()).unwrap_or_else(|| type_id.to_string())));
    one.insert("description".into(), json!(text_of(map.get("description"))));
    if map.get("narrows").is_some_and(|one| !one.is_null()) {
        for key in ["form", "schema", "checkList", "reads", "readBy", "file", "fileList", "lang", "mediaType"] {
            if map.contains_key(key) {
                return Err(refuse(&format!("a narrowed type follows the type it narrows: it says no {key}")));
            }
        }
        if ref_parse(&map["narrows"]).is_none() {
            return Err(refuse("narrows names a type, as id/version"));
        }
        let Some(where_list) = map.get("where").and_then(Value::as_array).filter(|list| !list.is_empty()) else {
            return Err(refuse("a narrowed type says where: the conditions its data meets"));
        };
        for test in where_list {
            let Some(at) = test.as_object().and_then(|test| test.get("at")).and_then(Value::as_str).filter(|at| at.starts_with('/') && !at.split('/').any(|part| part == EVERY)) else {
                return Err(refuse("a condition says at: one place of the data, as /key/key"));
            };
            let _ = at;
            let test = test.as_object().expect("a map");
            let said: Vec<&str> = test.keys().map(String::as_str).filter(|key| *key != "at").collect();
            if said.len() != 1 || !WHERE_TEST_LIST.contains(&said[0]) {
                return Err(refuse(&format!("a condition says one of {}", WHERE_TEST_LIST.join(", "))));
            }
            if said[0] == "in" && !test["in"].is_array() {
                return Err(refuse("in is a list of values"));
            }
            if said[0] == "exists" && !test["exists"].is_boolean() {
                return Err(refuse("exists is true or false"));
            }
        }
        one.insert("narrows".into(), map["narrows"].clone());
        one.insert("where".into(), Value::Array(where_list.clone()));
        return Ok(one);
    }
    if map.contains_key("where") {
        return Err(refuse("where is of a narrowed type (narrows)"));
    }
    let form = match map.get("form") {
        None => "data",
        Some(said) => match said.as_str().filter(|one| FORM_LIST.contains(one)) {
            Some(one) => one,
            None => return Err(refuse(&format!("form is one of {}", FORM_LIST.join(", ")))),
        },
    };
    one.insert("form".into(), json!(form));
    if form == "data" {
        let Some(schema) = map.get("schema").filter(|one| !one.is_null()) else { return Err(refuse("a type of data says its schema")) };
        let problem = schema_keyword_problem(schema, "");
        if !problem.is_empty() {
            return Err(refuse(&problem));
        }
        one.insert("schema".into(), schema.clone());
    } else if map.contains_key("schema") {
        return Err(refuse(&format!("a schema is of data, not of {form}")));
    }
    if form == "folder" {
        let file_list = map.get("fileList").and_then(Value::as_array).filter(|list| {
            list.iter().all(|each| each.as_object().is_some_and(|each| each.get("path").is_some_and(Value::is_string) && each.get("type").and_then(|one| ref_parse(one)).is_some()))
        });
        let Some(file_list) = file_list else { return Err(refuse("a folder says fileList: [{ path, type }]")) };
        one.insert("fileList".into(), Value::Array(file_list.iter().map(|each| json!({ "path": each["path"], "type": each["type"] })).collect()));
    } else if map.contains_key("fileList") {
        return Err(refuse("fileList is of a folder"));
    }
    if let Some(lang) = map.get("lang").filter(|one| !one.is_null()) {
        if !lang.as_array().is_some_and(|list| list.iter().all(Value::is_string)) {
            return Err(refuse("lang is a list of languages"));
        }
        one.insert("lang".into(), lang.clone());
    }
    if let Some(media) = map.get("mediaType").filter(|one| !one.is_null()) {
        one.insert("mediaType".into(), json!(value_text(media)));
    }
    let check_list = map.get("checkList").filter(|one| !is_falsy(one)).cloned().unwrap_or_else(|| json!([]));
    if !check_list.as_array().is_some_and(|list| list.iter().all(|each| each.as_str().is_some_and(|said| !said.is_empty()))) {
        return Err(refuse("checkList is a list of names"));
    }
    one.insert("checkList".into(), check_list);
    let reads = map.get("reads").filter(|one| !is_falsy(one)).cloned().unwrap_or_else(|| json!([]));
    let Some(reads) = reads.as_array() else { return Err(refuse("reads is a list of { version, by }")) };
    let mut read_list = Vec::new();
    for each in reads {
        let said = version_of(each.get("version"));
        if !each.is_object() || !said.is_some_and(|said| (1..version).contains(&said)) {
            return Err(refuse("reads names versions before this one"));
        }
        let by = each.get("by").and_then(Value::as_str).filter(|by| READ_WAY_LIST.contains(by));
        let Some(by) = by else { return Err(refuse(&format!("reads says by: one of {}", READ_WAY_LIST.join(", ")))) };
        read_list.push(json!({ "version": said, "by": by, "note": text_of(each.get("note")) }));
    }
    one.insert("reads".into(), Value::Array(read_list));
    let read_by = map.get("readBy").filter(|one| !is_falsy(one)).cloned().unwrap_or_else(|| json!([]));
    if !read_by.as_array().is_some_and(|list| list.iter().all(|each| version_of(Some(each)).is_some_and(|said| (1..version).contains(&said)))) {
        return Err(refuse("readBy is a list of versions before this one"));
    }
    one.insert("readBy".into(), read_by);
    let file = map.get("file").filter(|one| !is_falsy(one)).cloned().unwrap_or_else(|| json!({}));
    if !file.is_object() {
        return Err(refuse("file is a map: { extension }"));
    }
    one.insert("file".into(), file);
    Ok(one)
}

/// whether a value meets a condition of a narrowed type
pub fn where_holds(value: &Value, test: &Value) -> bool {
    let found = place_value_list(value, test.get("at").and_then(Value::as_str).unwrap_or(""));
    if let Some(exists) = test.get("exists") {
        return !found.is_empty() == exists.as_bool().unwrap_or(false);
    }
    let Some(first) = found.first() else { return false };
    if let Some(equals) = test.get("equals") {
        return py_eq(&first["value"], equals);
    }
    test.get("in").and_then(Value::as_array).is_some_and(|list| list.iter().any(|one| py_eq(&first["value"], one)))
}

fn where_said(test: &Value) -> String {
    let at = test.get("at").and_then(Value::as_str).unwrap_or("");
    if let Some(exists) = test.get("exists") {
        return format!("{at} is {}", if exists.as_bool().unwrap_or(false) { "there" } else { "not there" });
    }
    if let Some(equals) = test.get("equals") {
        return format!("{at} is {}", value_text(equals));
    }
    format!("{at} is one of {}", test.get("in").and_then(Value::as_array).into_iter().flatten().map(value_text).collect::<Vec<_>>().join(", "))
}

pub type CheckFn = Box<dyn Fn(&Value) -> Vec<Value> + Send + Sync>;
pub type UpgradeFn = Box<dyn Fn(&Value) -> Value + Send + Sync>;

fn problem(at: &str, code: &str, type_ref: &str, message: String) -> Value {
    json!({ "at": at, "code": code, "type": type_ref, "message": message })
}

#[derive(Default)]
pub struct TypeSet {
    by_ref: HashMap<String, Value>,
    order: Vec<String>,
    check_by_name: HashMap<String, CheckFn>,
    upgrade_by_step: HashMap<(String, i64, i64), UpgradeFn>,
}

fn ref_at(one: &Value) -> &str {
    one.get("ref").and_then(Value::as_str).unwrap_or("")
}

fn is_narrowed(one: &Value) -> bool {
    one.get("narrows").is_some_and(|said| !said.is_null())
}

impl TypeSet {
    pub fn new() -> TypeSet {
        TypeSet::default()
    }

    // ---------- declared

    pub fn declare(&mut self, data: &Value, by: &str, where_: &str) -> Result<Value, TypeDeclareError> {
        let mut one = declaration_read(data, where_)?;
        let said_ref = one["ref"].as_str().unwrap_or("").to_string();
        if let Some(before) = self.by_ref.get(&said_ref) {
            return Err(TypeDeclareError(format!("{where_}: {said_ref} is declared already ({})", before["declaredAt"].as_str().unwrap_or(""))));
        }
        one.insert("by".into(), json!(by));
        one.insert("declaredAt".into(), json!(where_));
        let one = Value::Object(one);
        self.by_ref.insert(said_ref.clone(), one.clone());
        self.order.push(said_ref);
        Ok(one)
    }

    pub fn load(&mut self, folder: &Path, by: &str) -> Result<Vec<Value>, TypeDeclareError> {
        let read = std::fs::read_dir(folder).map_err(|error| TypeDeclareError(format!("{}: it does not read ({error})", folder.display())))?;
        let mut name_list: Vec<String> = read.flatten().map(|one| one.file_name().to_string_lossy().to_string()).filter(|name| name.ends_with(".yaml")).collect();
        name_list.sort();
        let mut out = Vec::new();
        for name in name_list {
            let path = folder.join(&name);
            let said = path.to_string_lossy().to_string();
            let text = std::fs::read_to_string(&path).map_err(|error| TypeDeclareError(format!("{said}: it does not read ({error})")))?;
            let data = yaml_value_of(&text).map_err(|error| TypeDeclareError(format!("{said}: it does not read ({error})")))?;
            out.push(self.declare(&data, by, &said)?);
        }
        Ok(out)
    }

    pub fn get(&self, said_ref: &str) -> Option<&Value> {
        self.by_ref.get(said_ref)
    }

    /// every type, by id then version
    pub fn list(&self) -> Vec<&Value> {
        let mut out: Vec<&Value> = self.by_ref.values().collect();
        out.sort_by(|a, b| {
            let key = |one: &Value| ref_parse(&one["ref"]).unwrap_or((ref_at(one).to_string(), 0));
            key(a).cmp(&key(b))
        });
        out
    }

    /// what the set as a whole lacks: a type named that no folder declares. Said, never refused
    pub fn problems(&self) -> Vec<Value> {
        let mut out = Vec::new();
        for one in self.list() {
            let mut named: Vec<(&str, String)> = Vec::new();
            if is_narrowed(one) {
                named.push(("narrows", value_text(&one["narrows"])));
            }
            named.extend(self.made_of_own(one).into_iter().map(|part| ("made of", value_text(&part["type"]))));
            for each in one.get("reads").and_then(Value::as_array).into_iter().flatten() {
                named.push(("reads", ref_of(one["id"].as_str().unwrap_or(""), each["version"].as_i64().unwrap_or(0))));
            }
            for (how, said_ref) in named {
                if !self.by_ref.contains_key(&said_ref) {
                    out.push(json!({ "type": ref_at(one), "code": "type-unknown", "message": format!("{} {how} {said_ref}, which is not declared here", ref_at(one)) }));
                }
            }
        }
        out
    }

    pub fn check_give(&mut self, name: &str, check: CheckFn) {
        self.check_by_name.insert(name.to_string(), check);
    }

    pub fn upgrade_give(&mut self, type_id: &str, version_from: i64, version_to: i64, upgrade: UpgradeFn) {
        self.upgrade_by_step.insert((type_id.to_string(), version_from, version_to), upgrade);
    }

    pub fn type_of(&self, value: &Value) -> Option<String> {
        let said = value.as_object()?.get("format")?;
        ref_parse(said).map(|_| value_text(said))
    }

    // ---------- narrowed types

    /// the type whose format its values say: the type itself, or the one a narrowed type follows (through several);
    /// None when it, or what it narrows, is not declared
    pub fn base_of(&self, said_ref: &str) -> Option<&Value> {
        let mut seen: HashSet<String> = HashSet::new();
        let mut one = self.by_ref.get(said_ref);
        while let Some(here) = one.filter(|here| is_narrowed(here) && !seen.contains(ref_at(here))) {
            seen.insert(ref_at(here).to_string());
            one = self.by_ref.get(here["narrows"].as_str().unwrap_or(""));
        }
        one.filter(|here| !is_narrowed(here))
    }

    /// every condition a value of a narrowed type meets, its own and those of what it narrows
    pub fn where_list_of(&self, said_ref: &str) -> Vec<Value> {
        let mut out = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        let mut one = self.by_ref.get(said_ref);
        while let Some(here) = one.filter(|here| is_narrowed(here) && !seen.contains(ref_at(here))) {
            seen.insert(ref_at(here).to_string());
            out.extend(here["where"].as_array().cloned().unwrap_or_default());
            one = self.by_ref.get(here["narrows"].as_str().unwrap_or(""));
        }
        out
    }

    pub fn is_of(&self, value: &Value, said_ref: &str) -> bool {
        let Some(base) = self.base_of(said_ref) else { return false };
        if base["form"] == "data" && self.type_of(value).as_deref() != Some(ref_at(base)) {
            return false;
        }
        self.where_list_of(said_ref).iter().all(|test| where_holds(value, test))
    }

    // ---------- made of

    fn made_of_own(&self, one: &Value) -> Vec<Value> {
        if is_narrowed(one) {
            return Vec::new();
        }
        if one["form"] == "folder" {
            return one["fileList"]
                .as_array()
                .into_iter()
                .flatten()
                .map(|each| {
                    let path = each["path"].as_str().unwrap_or("");
                    json!({ "at": format!("/{path}"), "type": each["type"], "isMany": path.contains(EVERY) })
                })
                .collect();
        }
        schema_part_list(one.get("schema").unwrap_or(&Value::Null), "")
            .into_iter()
            .map(|part| {
                let at = part["at"].as_str().unwrap_or("").to_string();
                let is_many = at.split('/').any(|step| step == EVERY);
                json!({ "at": at, "type": part["type"], "isMany": is_many })
            })
            .collect()
    }

    pub fn made_of(&self, said_ref: &str) -> Vec<Value> {
        self.base_of(said_ref).map(|base| self.made_of_own(base)).unwrap_or_default()
    }

    /// every type inside a type, at any depth, each with its place: [{ at, type, isMany }]. A type met again on its
    /// own way down (a tree) is not walked a second time
    fn inside_list(&self, said_ref: &str) -> Vec<Value> {
        let mut out = Vec::new();
        self.walk(said_ref, "", false, &mut vec![said_ref.to_string()], &mut out);
        out
    }

    fn walk(&self, here: &str, at: &str, is_many: bool, way: &mut Vec<String>, out: &mut Vec<Value>) {
        for part in self.made_of(here) {
            let place = format!("{at}{}", part["at"].as_str().unwrap_or(""));
            let many = is_many || part["isMany"].as_bool().unwrap_or(false);
            let part_type = part["type"].as_str().unwrap_or("").to_string();
            out.push(json!({ "at": place, "type": part_type, "isMany": many }));
            if !way.contains(&part_type) {
                way.push(part_type.clone());
                self.walk(&part_type, &place, many, way, out);
                way.pop();
            }
        }
    }

    pub fn reach(&self, given: &str, asked: &str) -> Vec<Value> {
        self.inside_list(given).into_iter().filter(|one| one["type"] == asked).map(|one| json!({ "at": one["at"], "isMany": one["isMany"] })).collect()
    }

    // ---------- versions

    /// the steps bringing data of an older version to a newer one, through what each version says it reads:
    /// [{ from, to, by }], the shortest; None when no way is declared
    fn read_chain(&self, type_id: &str, version_from: i64, version_to: i64) -> Option<Vec<Value>> {
        if version_from == version_to {
            return Some(Vec::new());
        }
        let mut best: Option<Vec<Value>> = None;
        let mut todo: VecDeque<(i64, Vec<Value>)> = VecDeque::from([(version_to, Vec::new())]);
        let mut seen: HashSet<i64> = HashSet::from([version_to]);
        while let Some((here, steps)) = todo.pop_front() {
            let declared = self.by_ref.get(&ref_of(type_id, here));
            for each in declared.and_then(|one| one.get("reads")).and_then(Value::as_array).into_iter().flatten() {
                let version = each["version"].as_i64().unwrap_or(0);
                let mut chain = vec![json!({ "from": version, "to": here, "by": each["by"] })];
                chain.extend(steps.iter().cloned());
                if version == version_from {
                    if best.as_ref().is_none_or(|best| chain.len() < best.len()) {
                        best = Some(chain);
                    }
                } else if version > version_from && !seen.contains(&version) {
                    seen.insert(version);
                    todo.push_back((version, chain));
                }
            }
        }
        best
    }

    /// how a value of one type serves for another without going inside it
    fn direct(&self, given: &str, asked: &str) -> Map<String, Value> {
        let answer_of = |list: Vec<(&str, Value)>| list.into_iter().map(|(key, value)| (key.to_string(), value)).collect::<Map<String, Value>>();
        if given == asked {
            return answer_of(vec![("how", json!(HOW_SAME))]);
        }
        let (Some(base_given), Some(base_asked)) = (self.base_of(given), self.base_of(asked)) else {
            let missing = if self.base_of(given).is_none() { given } else { asked };
            return answer_of(vec![("how", json!(HOW_NO)), ("why", json!(format!("{missing} is not declared here")))]);
        };
        if base_given["id"] != base_asked["id"] {
            return answer_of(vec![("how", json!(HOW_NO)), ("why", json!(format!("{given} is no {asked}")))]);
        }
        let (version_given, version_asked) = (base_given["version"].as_i64().unwrap_or(0), base_asked["version"].as_i64().unwrap_or(0));
        let mut answer = if version_given == version_asked {
            answer_of(vec![("how", json!(HOW_SAME))])
        } else if version_given < version_asked {
            let Some(chain) = self.read_chain(base_given["id"].as_str().unwrap_or(""), version_given, version_asked) else {
                return answer_of(vec![("how", json!(HOW_NO)), ("why", json!(format!("{} does not say it reads {}", ref_at(base_asked), ref_at(base_given))))]);
            };
            let is_as_it_is = chain.iter().all(|step| step["by"] == "same");
            answer_of(vec![("how", json!(HOW_UPGRADE)), ("chain", Value::Array(chain)), ("isAsItIs", json!(is_as_it_is))])
        } else if base_given["readBy"].as_array().is_some_and(|list| list.iter().any(|one| one.as_i64() == Some(version_asked))) {
            answer_of(vec![("how", json!(HOW_AS_OLDER))])
        } else {
            return answer_of(vec![
                ("how", json!(HOW_NO)),
                ("why", json!(format!("{} is newer than the {} asked for, and says no reader of it reads it", ref_at(base_given), ref_at(base_asked)))),
            ]);
        };
        // a narrowed type asked for: whatever of its base is given serves when its data meets the conditions, unless
        // the type given says them already (it is the type asked for, or narrowed from it)
        let where_asked = self.where_list_of(asked);
        let where_given = self.where_list_of(given);
        let not_said: Vec<&Value> = where_asked.iter().filter(|test| !where_given.contains(test)).collect();
        if !not_said.is_empty() {
            let through = answer["how"].clone();
            answer.insert("how".into(), json!(HOW_NARROWED));
            answer.insert("through".into(), through);
            answer.insert("where".into(), Value::Array(not_said.into_iter().map(|test| json!(where_said(test))).collect()));
        }
        answer
    }

    pub fn given_where_asked(&self, given: &str, asked: &str) -> Value {
        let direct = self.direct(given, asked);
        if direct["how"] != HOW_NO {
            return Value::Object(direct);
        }
        let mut part_list = Vec::new();
        for one in self.inside_list(given) {
            let inner = self.direct(one["type"].as_str().unwrap_or(""), asked);
            if inner["how"] != HOW_NO {
                let mut part = Map::new();
                part.insert("at".into(), one["at"].clone());
                part.insert("isMany".into(), one["isMany"].clone());
                part.insert("type".into(), one["type"].clone());
                part.extend(inner);
                part_list.push(Value::Object(part));
            }
        }
        if !part_list.is_empty() {
            let is_many = part_list.len() > 1 || part_list[0]["isMany"].as_bool().unwrap_or(false);
            return json!({ "how": HOW_PART, "partList": part_list, "isMany": is_many });
        }
        Value::Object(direct)
    }

    /// the parts of a value that serve where a type is asked for: [{ at, value, type }], the places as they are in
    /// this value. said_ref: the type of the value, when it does not say it itself
    pub fn part_list(&self, value: &Value, asked: &str, said_ref: Option<&str>) -> Vec<Value> {
        let Some(given) = said_ref.map(str::to_string).or_else(|| self.type_of(value)) else { return Vec::new() };
        let answer = self.given_where_asked(&given, asked);
        if answer["how"] != HOW_PART {
            return Vec::new();
        }
        let mut out = Vec::new();
        for part in answer["partList"].as_array().into_iter().flatten() {
            for found in place_value_list(value, part["at"].as_str().unwrap_or("")) {
                if part["how"] != HOW_NARROWED || self.where_list_of(asked).iter().all(|test| where_holds(&found["value"], test)) {
                    out.push(json!({ "at": found["at"], "value": found["value"], "type": part["type"] }));
                }
            }
        }
        out
    }

    /// a value brought to a newer version of its type: (the value, problems). Nothing of the value given is changed
    pub fn upgrade(&self, value: &Value, to: &str) -> (Value, Vec<Value>) {
        let given = self.type_of(value);
        let target = self.by_ref.get(to);
        let (Some(given), Some(target)) = (given.clone(), target.filter(|one| !is_narrowed(one))) else {
            let (code, message) = if given.is_none() { ("format-missing", "the value says no type".to_string()) } else { ("type-unknown", format!("{to} is not declared here")) };
            return (value.clone(), vec![problem("", code, to, message)]);
        };
        let (given_id, given_version) = ref_parse(&json!(given)).expect("a type said");
        if given_id != target["id"].as_str().unwrap_or("") {
            return (value.clone(), vec![problem("", "format-other", to, format!("{given} is no {}", target["id"].as_str().unwrap_or("")))]);
        }
        let Some(chain) = self.read_chain(&given_id, given_version, target["version"].as_i64().unwrap_or(0)) else {
            return (value.clone(), vec![problem("", "version-unread", to, format!("{to} does not say it reads {given}"))]);
        };
        let mut out = value.clone();
        for step in chain {
            let (from, step_to) = (step["from"].as_i64().unwrap_or(0), step["to"].as_i64().unwrap_or(0));
            if step["by"] == "upgrade" {
                let Some(upgrade) = self.upgrade_by_step.get(&(given_id.clone(), from, step_to)) else {
                    return (value.clone(), vec![problem("", "upgrade-not-given", to, format!("the upgrade of {given_id} from /{from} to /{step_to} is not given here"))]);
                };
                out = upgrade(&out);
            }
            if let Some(map) = out.as_object_mut() {
                map.insert("format".into(), json!(ref_of(&given_id, step_to)));
            }
        }
        (out, Vec::new())
    }

    // ---------- check

    pub fn check(&self, value: &Value, said_ref: Option<&str>) -> Vec<Value> {
        let Some(asked) = said_ref.map(str::to_string).or_else(|| self.type_of(value)) else {
            return vec![problem("", "format-missing", "", "it says no type (format: id/version)".into())];
        };
        let Some(declared) = self.by_ref.get(&asked) else {
            return vec![problem("", "type-unknown", &asked, format!("{asked} is not declared here"))];
        };
        let Some(base) = self.base_of(&asked) else {
            return vec![problem("", "type-unknown", &asked, format!("{asked} narrows a type that is not declared here"))];
        };
        let mut out = self.check_as(value, base, true, "");
        if out.is_empty() {
            let label = declared["label"].as_str().unwrap_or("").to_lowercase();
            for test in self.where_list_of(&asked) {
                if !where_holds(value, &test) {
                    out.push(problem(test["at"].as_str().unwrap_or(""), "where", &asked, format!("it is no {label}: {} does not hold", where_said(&test))));
                }
            }
        }
        out
    }

    /// a value checked as a type declares it. is_item: a thing of its own, which says its type; a part says nothing
    fn check_as(&self, value: &Value, declared: &Value, is_item: bool, at: &str) -> Vec<Value> {
        let said_ref = ref_at(declared).to_string();
        if declared["form"] == "text" {
            return if value.is_string() { Vec::new() } else { vec![problem(at, "schema", &said_ref, "it is no text".into())] };
        }
        if declared["form"] != "data" {
            return Vec::new();
        }
        if is_item {
            let Some(said) = self.type_of(value) else {
                return vec![problem(at, "format-missing", &said_ref, "it says no type (format: id/version)".into())];
            };
            if said != said_ref {
                let (said_id, said_version) = ref_parse(&json!(said)).expect("a type said");
                let declared_version = declared["version"].as_i64().unwrap_or(0);
                if said_id != declared["id"].as_str().unwrap_or("") {
                    return vec![problem(at, "format-other", &said_ref, format!("it says it is {said}, not {said_ref}"))];
                }
                let older = self.by_ref.get(&said);
                if said_version > declared_version {
                    if let Some(older) = older.filter(|older| older["readBy"].as_array().is_some_and(|list| list.iter().any(|one| one.as_i64() == Some(declared_version)))) {
                        return self.check_as(value, older, true, at);
                    }
                    return vec![problem(at, "version-newer", &said_ref, format!("it is {said}, newer than the {said_ref} read here"))];
                }
                let Some(older) = older.filter(|_| self.read_chain(&said_id, said_version, declared_version).is_some()) else {
                    return vec![problem(at, "version-unread", &said_ref, format!("it is {said}, which {said_ref} does not read any more"))];
                };
                // an older version: checked as that version declares it
                return self.check_as(value, older, true, at);
            }
        }
        let part_check = |part_ref: &str, part_value: &Value, part_at: &str| -> Vec<Value> {
            let Some(part_base) = self.base_of(part_ref) else {
                return vec![problem(part_at, "type-unknown", part_ref, format!("{part_ref} is not declared here: this part is not checked"))];
            };
            let mut found = self.check_as(part_value, part_base, false, part_at);
            if found.is_empty() {
                for test in self.where_list_of(part_ref) {
                    if !where_holds(part_value, &test) {
                        found.push(problem(&format!("{part_at}{}", test["at"].as_str().unwrap_or("")), "where", part_ref, format!("{} does not hold", where_said(&test))));
                    }
                }
            }
            found
        };
        let mut out: Vec<Value> = Vec::new();
        for said in schema_check(&declared["schema"], value, at, Some(&part_check)) {
            if said.get("code").is_some() {
                out.push(said);
            } else {
                out.push(problem(said["at"].as_str().unwrap_or(""), "schema", &said_ref, said["message"].as_str().unwrap_or("").to_string()));
            }
        }
        for name in declared["checkList"].as_array().into_iter().flatten().filter_map(Value::as_str) {
            let Some(check) = self.check_by_name.get(name) else {
                out.push(problem(at, "check-not-given", &said_ref, format!("the check {name} is not given here: it is not checked")));
                continue;
            };
            if out.iter().any(|one| one["code"] == "schema") {
                continue; // a check reads what the schema promises
            }
            for found in check(value) {
                let place = format!("{at}{}", text_of(found.get("at")));
                let message = Some(text_of(found.get("message"))).filter(|said| !said.is_empty()).unwrap_or_else(|| name.to_string());
                out.push(problem(&place, "check", &said_ref, message));
            }
        }
        out
    }
}

/// YAML read as the data it holds (a declaration, a case): maps, lists, texts, numbers, true and false, null
pub fn yaml_value_of(text: &str) -> Result<Value, String> {
    let read: serde_yaml::Value = serde_yaml::from_str(text).map_err(|error| error.to_string())?;
    Ok(json_of(read))
}

fn json_of(value: serde_yaml::Value) -> Value {
    match value {
        serde_yaml::Value::Null => Value::Null,
        serde_yaml::Value::Bool(one) => Value::Bool(one),
        serde_yaml::Value::Number(number) => {
            if let Some(one) = number.as_i64() {
                json!(one)
            } else if let Some(one) = number.as_u64() {
                json!(one)
            } else {
                serde_json::Number::from_f64(number.as_f64().unwrap_or(0.0)).map(Value::Number).unwrap_or(Value::Null)
            }
        }
        serde_yaml::Value::String(text) => Value::String(text),
        serde_yaml::Value::Sequence(list) => Value::Array(list.into_iter().map(json_of).collect()),
        serde_yaml::Value::Mapping(map) => Value::Object(
            map.into_iter()
                .map(|(key, value)| {
                    let key = match json_of(key) {
                        Value::String(text) => text,
                        other => value_text(&other),
                    };
                    (key, json_of(value))
                })
                .collect(),
        ),
        serde_yaml::Value::Tagged(tagged) => json_of(tagged.value),
    }
}
