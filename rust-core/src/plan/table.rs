//! The tables of a plan (doc/dmt_core_plan.md#the-tables-of-a-plan), as python keeps them
//! (`dmt/plan/plan_table.py`): what a plan works on is a table of its own, copied in once, saying where it
//! came from, assumed to be in a database parameter of the plan, kept in versions.
//!
//! ```text
//! table        { id, param, note?, from, versionList: [version] }
//! version      { number, time, note?, definition }          numbered by its place: 1, 2, …
//! definition   a table in the neutral form of a reading (schema.rs)
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};

use super::depend::{column_change_list, column_expect_of};
use crate::ids::{id_new, time_now};
use crate::schema::{TYPE_LABEL_LIST, is_choice_type, is_lookup_type};

pub const FROM_KIND_LIST: [&str; 5] = ["reading", "mig-plan", "table", "file", "new"];
const TABLE_KEY_LIST: [&str; 7] = ["logical", "name", "entitySet", "primaryId", "primaryName", "isCustom", "isIntersect"];
const TABLE_KEY_COMPARED: [&str; 2] = ["entitySet", "primaryId"];
const COLUMN_KEY_LIST: [&str; 10] = ["logical", "name", "type", "choice", "targetList", "isRequired", "maxLength", "isValidForCreate", "isValidForUpdate", "navigation"];

/// a value python's `not in (None, '')` keeps
fn is_said(value: Option<&Value>) -> bool {
    !matches!(value, None | Some(Value::Null)) && value.and_then(Value::as_str) != Some("")
}

/// a value python's `not in (None, '', [])` keeps
fn is_said_list(value: Option<&Value>) -> bool {
    is_said(value) && !value.and_then(Value::as_array).is_some_and(Vec::is_empty)
}

fn is_logical(text: &str) -> bool {
    let mut chars = text.chars();
    match chars.next() {
        Some(first) if first.is_ascii_alphabetic() || first == '_' => {}
        _ => return false,
    }
    text.len() <= 128 && chars.all(|one| one.is_ascii_alphanumeric() || one == '_')
}

/// a table as a plan keeps it: a copy of a table in the neutral form, its keys in their places
pub fn definition_of(table: &Value) -> Value {
    let empty = Map::new();
    let map = table.as_object().unwrap_or(&empty);
    let mut out = Map::new();
    for key in TABLE_KEY_LIST {
        if is_said(map.get(key)) {
            out.insert(key.into(), map[key].clone());
        }
    }
    out.insert("columnList".into(), json!(list_at(table, "columnList").iter().filter(|one| one.is_object() && truthy(one.get("logical"))).map(column_of).collect::<Vec<_>>()));
    if truthy(map.get("keyList")) {
        out.insert("keyList".into(), map["keyList"].clone());
    }
    // whatever else a reading says of the table (its relationships, its counts) stays with it
    for (key, value) in map {
        if !out.contains_key(key) && !["columnList", "keyList", "localFrom"].contains(&key.as_str()) && !value.is_null() {
            out.insert(key.clone(), value.clone());
        }
    }
    Value::Object(out)
}

pub fn column_of(column: &Value) -> Value {
    let empty = Map::new();
    let map = column.as_object().unwrap_or(&empty);
    let mut out = Map::new();
    for key in COLUMN_KEY_LIST {
        if is_said_list(map.get(key)) {
            out.insert(key.into(), map[key].clone());
        }
    }
    for (key, value) in map {
        if !out.contains_key(key) && !value.is_null() && !COLUMN_KEY_LIST.contains(&key.as_str()) {
            out.insert(key.clone(), value.clone());
        }
    }
    Value::Object(out)
}

/// a column as a person may write it into a table of the plan: refused otherwise
pub fn column_check(column: &Value) -> Result<Value> {
    if !column.is_object() {
        return Err(invalid("a column is { logical, name, type, choice?, targetList? }"));
    }
    let logical = column.get("logical").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim().to_string();
    if !is_logical(&logical) {
        return Err(invalid("the logical name of a column is letters, digits and \"_\", starting with a letter or \"_\""));
    }
    let kind = column.get("type").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if !TYPE_LABEL_LIST.iter().any(|(one, _)| *one == kind) {
        return Err(invalid(format!("the type of a column is one of {}", TYPE_LABEL_LIST.iter().map(|(one, _)| *one).collect::<Vec<_>>().join(", "))));
    }
    let mut said = column.as_object().cloned().unwrap_or_default();
    said.insert("logical".into(), json!(logical));
    said.insert("type".into(), json!(kind));
    said.insert("name".into(), json!(column.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim()));
    let mut out = column_of(&Value::Object(said));
    let map = out.as_object_mut().expect("a column is a mapping");
    if !is_choice_type(&kind) {
        map.remove("choice");
    } else if let Some(choice) = map.get("choice").filter(|one| truthy(Some(one))).map(text_of) {
        map.insert("choice".into(), json!(choice));
    }
    if !is_lookup_type(&kind) {
        map.remove("targetList");
    } else if let Some(target) = map.get("targetList").filter(|one| !one.is_null()) {
        if !target.as_array().is_some_and(|list| list.iter().all(|one| one.as_str().is_some_and(|text| !text.is_empty()))) {
            return Err(invalid("the tables a lookup refers to are a list of logical names"));
        }
    }
    Ok(out)
}

/// a definition as it may be written: a logical name, columns of names of their own
pub fn definition_check(definition: &Value) -> Result<Value> {
    if !definition.is_object() {
        return Err(invalid("a table is { logical, name, columnList, entitySet?, primaryId?, primaryName? }"));
    }
    let logical = definition.get("logical").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim().to_string();
    if !is_logical(&logical) {
        return Err(invalid("the logical name of a table is letters, digits and \"_\", starting with a letter or \"_\""));
    }
    let mut said = definition.as_object().cloned().unwrap_or_default();
    said.insert("logical".into(), json!(logical));
    let mut out = definition_of(&Value::Object(said));
    let column_list = list_at(definition, "columnList").iter().map(column_check).collect::<Result<Vec<_>>>()?;
    let mut seen: Vec<&str> = Vec::new();
    for one in &column_list {
        let name = text_at(one, "logical");
        if seen.contains(&name) {
            return Err(invalid(format!("the table {logical} names the column {name} twice")));
        }
        seen.push(name);
    }
    out["columnList"] = json!(column_list);
    Ok(out)
}

/// the option sets the columns of a table use
pub fn choice_used_of(definition: Option<&Value>) -> Vec<String> {
    let mut out: Vec<String> = definition.map(|one| list_at(one, "columnList").iter().filter(|column| truthy(column.get("choice"))).map(|column| text_of(&column["choice"])).collect()).unwrap_or_default();
    out.sort();
    out.dedup();
    out
}

/// the tables the lookups of a table refer to
pub fn referred_of(definition: Option<&Value>) -> Vec<String> {
    let mut out: Vec<String> = definition.map(|one| list_at(one, "columnList").iter().flat_map(|column| list_at(column, "targetList").iter().map(text_of)).collect()).unwrap_or_default();
    out.sort();
    out.dedup();
    out
}

/// a table of the plan made: its first version the definition given, assumed to be in a database parameter
pub fn table_new(param: &str, definition: &Value, from_said: Option<&Value>, note: &str, table_id: &str) -> Result<Value> {
    let mut said = from_said.and_then(Value::as_object).cloned().unwrap_or_else(|| json!({ "kind": "new" }).as_object().cloned().unwrap_or_default());
    let kind = said.get("kind").map(text_of).unwrap_or_default();
    if !FROM_KIND_LIST.contains(&kind.as_str()) {
        return Err(invalid(format!("where a table came from is one of {}", python_list(&FROM_KIND_LIST))));
    }
    said.entry("time").or_insert_with(|| json!(time_now()));
    let mut out = Map::new();
    out.insert("id".into(), json!(if table_id.is_empty() { id_new() } else { table_id.to_string() }));
    out.insert("param".into(), json!(param));
    if !note.is_empty() {
        out.insert("note".into(), json!(note));
    }
    let time = said["time"].clone();
    out.insert("from".into(), Value::Object(said));
    out.insert("versionList".into(), json!([{ "number": 1, "time": time, "note": if kind != "new" { "copied" } else { "made" }, "definition": definition_of(definition) }]));
    Ok(Value::Object(out))
}

/// a value as python's str() says it: a text as it is, None for nothing
pub fn python_str(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => "None".into(),
        Some(one) => text_of(one),
    }
}

/// a list as python prints one: ['a', 'b']
pub fn python_list(list: &[&str]) -> String {
    format!("[{}]", list.iter().map(|one| format!("'{one}'")).collect::<Vec<_>>().join(", "))
}

/// a table as a document keeps it (None for what is no table): its versions numbered in order
pub fn table_clean(table: &Value) -> Option<Value> {
    let map = table.as_object().filter(|_| truthy(table.get("id")))?;
    let mut out: Map<String, Value> = map.iter().filter(|(key, value)| !value.is_null() && *key != "versionList").map(|(key, value)| (key.clone(), value.clone())).collect();
    out.insert("param".into(), json!(map.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()));
    let mut version_list = Vec::new();
    for (index, one) in list_at(table, "versionList").iter().filter(|one| one.is_object()).enumerate() {
        let mut version: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect();
        version.insert("number".into(), json!(index + 1));
        version.insert("definition".into(), definition_of(one.get("definition").filter(|one| truthy(Some(one))).unwrap_or(&json!({}))));
        version_list.push(Value::Object(version));
    }
    if version_list.is_empty() {
        version_list.push(json!({ "number": 1, "time": time_now(), "definition": { "logical": "", "columnList": [] } }));
    }
    out.insert("versionList".into(), json!(version_list));
    Some(Value::Object(out))
}

pub fn version_latest(table: &Value) -> &Value {
    list_at(table, "versionList").last().unwrap_or(&Value::Null)
}

/// a version of a table by its number (None or '': the latest)
pub fn version_get<'a>(table: &'a Value, number: Option<&Value>) -> Option<&'a Value> {
    match number {
        None | Some(Value::Null) => return Some(version_latest(table)),
        Some(Value::String(text)) if text.is_empty() => return Some(version_latest(table)),
        _ => {}
    }
    let text = text_of(number?);
    // python: int(str(number).lstrip('v')), so a float or a yes-or-no names no version
    let wanted: i64 = match number? {
        Value::Number(one) => one.as_i64()?,
        Value::String(_) => text.trim_start_matches('v').trim().parse().ok()?,
        _ => return None,
    };
    list_at(table, "versionList").iter().find(|one| one.get("number").and_then(Value::as_i64) == Some(wanted))
}

/// a new version of a table, the latest from then on: the definition given, or the latest one copied
pub fn version_add(table: &mut Value, definition: Option<&Value>, note: &str, time: &str) -> Value {
    let number = list_at(table, "versionList").len() + 1;
    let definition = definition_of(definition.unwrap_or(&version_latest(table)["definition"]));
    let mut one = Map::new();
    one.insert("number".into(), json!(number));
    one.insert("time".into(), json!(if time.is_empty() { time_now() } else { time.to_string() }));
    if !note.is_empty() {
        one.insert("note".into(), json!(note));
    }
    one.insert("definition".into(), definition);
    let one = Value::Object(one);
    if let Some(Value::Array(list)) = table.get_mut("versionList") {
        list.push(one.clone());
    }
    one
}

pub fn table_label(table: &Value, version: Option<&Value>) -> String {
    let definition = &version.unwrap_or_else(|| version_latest(table))["definition"];
    [definition.get("name"), definition.get("logical"), table.get("id")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// How a table of the plan differs from the table of its name in its database as read: { state: as-read |
/// differs | not-read, columnAdded, columnRemoved, columnChanged, keyChanged }
pub fn table_difference(definition: &Value, read: Option<&Value>) -> Value {
    let Some(read) = read.filter(|one| !one.is_null()) else {
        return json!({ "state": "not-read", "columnAdded": [], "columnRemoved": [], "columnChanged": [], "keyChanged": [] });
    };
    let mine: Map<String, Value> = list_at(definition, "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect();
    let theirs: Map<String, Value> = list_at(read, "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect();
    let mut both: Vec<&String> = mine.keys().filter(|key| theirs.contains_key(*key)).collect();
    both.sort();
    let mut changed = Vec::new();
    for logical in both {
        let change_list = column_change_list(&column_expect_of(mine.get(logical)), &theirs[logical]);
        if !change_list.is_empty() {
            changed.push(json!({ "logical": logical, "changeList": change_list }));
        }
    }
    let key_changed: Vec<Value> = TABLE_KEY_COMPARED
        .iter()
        .filter(|key| truthy(definition.get(**key)) && truthy(read.get(**key)) && definition.get(**key) != read.get(**key))
        .map(|key| json!({ "key": key, "expected": definition.get(*key), "found": read.get(*key) }))
        .collect();
    let mut added: Vec<&String> = theirs.keys().filter(|key| !mine.contains_key(*key)).collect();
    added.sort();
    let mut removed: Vec<&String> = mine.keys().filter(|key| !theirs.contains_key(*key)).collect();
    removed.sort();
    let is_differ = !added.is_empty() || !removed.is_empty() || !changed.is_empty() || !key_changed.is_empty();
    json!({ "columnAdded": added, "columnRemoved": removed, "columnChanged": changed, "keyChanged": key_changed, "state": if is_differ { "differs" } else { "as-read" } })
}

/// a difference in a few words
pub fn difference_text(found: &Value) -> String {
    let few = |list: &[Value]| format!("{}{}", list.iter().take(3).map(text_of).collect::<Vec<_>>().join(", "), if list.len() > 3 { "…" } else { "" });
    let mut part = Vec::new();
    let added = list_at(found, "columnAdded");
    if !added.is_empty() {
        part.push(format!("{} columns more there ({})", added.len(), few(added)));
    }
    let removed = list_at(found, "columnRemoved");
    if !removed.is_empty() {
        part.push(format!("{} columns it lacks ({})", removed.len(), few(removed)));
    }
    let changed = list_at(found, "columnChanged");
    if !changed.is_empty() {
        let logical: Vec<Value> = changed.iter().map(|one| one["logical"].clone()).collect();
        part.push(format!("{} columns of another type ({})", changed.len(), few(&logical)));
    }
    for one in list_at(found, "keyChanged") {
        part.push(format!("its {} {}, not {}", text_at(one, "key"), text_of(&one["found"]), text_of(&one["expected"])));
    }
    part.join("; ")
}

/// the tables of a plan, by id, and the latest version of each by its parameter and logical name
#[derive(Debug, Clone, Default)]
pub struct PlanTableSet {
    pub table_list: Vec<Value>,
}

impl PlanTableSet {
    pub fn new(table_list: &[Value]) -> PlanTableSet {
        PlanTableSet { table_list: table_list.iter().filter_map(table_clean).collect() }
    }

    pub fn get(&self, table_id: &str) -> Option<&Value> {
        if table_id.is_empty() {
            return None;
        }
        // a dict by id: the last of an id wins
        self.table_list.iter().rev().find(|one| text_at(one, "id") == table_id)
    }

    pub fn must(&self, table_id: &str) -> Result<&Value> {
        self.get(table_id).ok_or_else(|| not_found(format!("the plan has no table {table_id}")))
    }

    pub fn of_param(&self, param: &str) -> Vec<&Value> {
        self.table_list.iter().filter(|one| text_at(one, "param") == param).collect()
    }

    /// the table of a parameter whose latest version has the logical name (the first made, when two do)
    pub fn find(&self, param: &str, logical: &str) -> Option<&Value> {
        self.table_list.iter().find(|one| text_at(one, "param") == param && text_at(&version_latest(one)["definition"], "logical") == logical)
    }

    /// the latest definitions of the tables of a parameter, each saying which table of the plan it is
    pub fn definition_list(&self, param: &str) -> Vec<Value> {
        self.of_param(param)
            .into_iter()
            .map(|one| {
                let latest = version_latest(one);
                let mut definition = latest["definition"].as_object().cloned().unwrap_or_default();
                definition.insert("tableId".into(), one["id"].clone());
                definition.insert("version".into(), latest["number"].clone());
                Value::Object(definition)
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_definition_keeps_its_keys_in_their_places() {
        // a key of the table said empty comes after the columns, as python's loop puts it
        let made = definition_of(&json!({ "name": "", "logical": "a", "extra": 1, "columnList": [{ "logical": "x", "type": "String", "choice": "", "z": 2 }, { "name": "no logical" }] }));
        assert_eq!(dmt_base::json_text::json_line(&made), r#"{"logical":"a","columnList":[{"logical":"x","type":"String","z":2}],"name":"","extra":1}"#);
        let clean = table_clean(&json!({ "versionList": [{ "definition": { "logical": "a" }, "number": 7 }], "id": "t1" })).unwrap();
        assert_eq!(dmt_base::json_text::json_line(&clean), r#"{"id":"t1","param":"","versionList":[{"definition":{"logical":"a","columnList":[]},"number":1}]}"#);
        assert_eq!(version_get(&clean, Some(&json!("v1"))).map(|one| one["number"].clone()), Some(json!(1)));
        assert!(version_get(&clean, Some(&json!(2))).is_none());
    }

    #[test]
    fn a_table_differs_from_its_database_as_read() {
        let mine = json!({ "logical": "a", "entitySet": "as", "columnList": [{ "logical": "x", "type": "String" }, { "logical": "y", "type": "Integer" }] });
        let read = json!({ "logical": "a", "entitySet": "aset", "columnList": [{ "logical": "x", "type": "Memo" }, { "logical": "z", "type": "String" }] });
        let found = table_difference(&mine, Some(&read));
        assert_eq!(found["state"], json!("differs"));
        assert_eq!(difference_text(&found), "1 columns more there (z); 1 columns it lacks (y); 1 columns of another type (x); its entitySet aset, not as");
        assert_eq!(table_difference(&mine, None)["state"], json!("not-read"));
        assert!(column_check(&json!({ "logical": "1x", "type": "String" })).is_err());
        assert_eq!(column_check(&json!({ "logical": " x ", "type": "String", "choice": "c" })).unwrap(), json!({ "logical": "x", "type": "String" }));
    }
}
