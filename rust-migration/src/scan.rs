//! A database read now (`dmt/schema/database_object.py`: _live, name_list_write, scan_run, _table_merge,
//! _canvas_reading_write, canvas_refresh; `schema_check.py` schema_diff): its names, its option sets, its tables
//! read through its connection (rust-core `connect.rs`, rust-common `driver/schema.rs`) and kept as a new version
//! of a name list or of a canvas, with what changed since the one before. A scan says what it is at while it runs
//! (scan_progress_get); one database runs one scan at a time.

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::sync::{Mutex, OnceLock};

use dmt_base::error::{Result, external, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::ids::{id_new, time_now};
use dmt_core::resource::Store;
use dmt_core::schema::SchemaIndex;
use dmt_core::workspace::{Put, PutMode};
use dmt_driver::webapi::Driver;
use dmt_driver::{DriverError, Stop};

use crate::reading::{CHOICE_ALL_ACTION_SET, KIND_CANVAS, KIND_CHOICE_LIST, KIND_TABLE_LIST, Known, json_text, name_list_label, scan_action_list, schema_empty, schema_tidy};

const NAME_LIST_FORMAT: &str = "dmt.name-list/1";
/// the changes a canvas keeps
const CHANGE_KEEP: usize = 30;
const COLUMN_DIFF_KEY_LIST: [&str; 6] = ["name", "type", "maxLength", "isRequired", "targetList", "choice"];
const TABLE_DIFF_KEY_LIST: [&str; 4] = ["name", "entitySet", "primaryId", "primaryName"];

// ---------- the parameters of an option-set scan

/// { scope: global | all, columns: whether the table columns using each set are recorded }, checked, the
/// defaults for what is not given
pub fn choice_scan_param(param: Option<&Value>) -> Result<Value> {
    let refused = || invalid("the parameters of an option-set scan are scope (global, all) and columns (true, false)");
    let param = match param {
        None | Some(Value::Null) => json!({}),
        Some(one) => one.clone(),
    };
    let Some(said) = param.as_object() else { return Err(refused()) };
    if said.keys().any(|key| key != "scope" && key != "columns") {
        return Err(refused());
    }
    let scope = said.get("scope").cloned().unwrap_or(json!("global"));
    let columns = said.get("columns").cloned().unwrap_or(json!(false));
    if !matches!(scope.as_str(), Some("global") | Some("all")) || !columns.is_boolean() {
        return Err(refused());
    }
    Ok(json!({ "scope": scope, "columns": columns }))
}

/// the parameters of an option-set scan at the end of the note of its version: -all-cols
pub fn choice_scan_tag(param: &Value) -> String {
    format!("-{}-{}", text_at(param, "scope"), if param["columns"] == json!(true) { "cols" } else { "nocols" })
}

// ---------- what a scan in progress is at

fn progress_by() -> &'static Mutex<HashMap<(String, String), Value>> {
    static BY: OnceLock<Mutex<HashMap<(String, String), Value>>> = OnceLock::new();
    BY.get_or_init(Default::default)
}

fn progress_key(store: &Store, database_id: &str) -> (String, String) {
    (store.project.root.to_string_lossy().into_owned(), database_id.to_string())
}

/// what a scan running on a database is at: { action, done, total, table }, or null
pub fn scan_progress_get(store: &Store, database_id: &str) -> Value {
    progress_by().lock().unwrap_or_else(|poison| poison.into_inner()).get(&progress_key(store, database_id)).cloned().unwrap_or(Value::Null)
}

/// a scan said running on a database while it lives
struct Running {
    key: (String, String),
}

impl Running {
    fn start(store: &Store, database_id: &str, action_id: &str) -> Result<Running> {
        let key = progress_key(store, database_id);
        let mut by = progress_by().lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(found) = by.get(&key) {
            return Err(invalid(format!("{} is running on this database: wait for it", text_at(found, "action"))));
        }
        by.insert(key.clone(), json!({ "action": action_id, "done": 0, "total": 0, "table": "" }));
        Ok(Running { key })
    }

    fn set(&self, key: &str, value: Value) {
        if let Some(found) = progress_by().lock().unwrap_or_else(|poison| poison.into_inner()).get_mut(&self.key) {
            found[key] = value;
        }
    }

    fn step(&self, logical: &str) {
        if let Some(found) = progress_by().lock().unwrap_or_else(|poison| poison.into_inner()).get_mut(&self.key) {
            found["done"] = json!(found["done"].as_i64().unwrap_or(0) + 1);
            found["table"] = json!(logical);
        }
    }
}

impl Drop for Running {
    fn drop(&mut self) {
        progress_by().lock().unwrap_or_else(|poison| poison.into_inner()).remove(&self.key);
    }
}

// ---------- two readings of a schema compared

/// what changed between two readings of a schema: { tableAdded, tableRemoved, tableChange, columnChange,
/// choiceAdded, choiceRemoved, choiceChange }
pub fn schema_diff(old: &Value, new: &Value) -> Value {
    let (a, b) = (SchemaIndex::new(old), SchemaIndex::new(new));
    let logical_of = |index: &SchemaIndex| -> Vec<String> {
        let mut out: Vec<String> = index.table_list.iter().map(|table| text_at(table, "logical").to_string()).collect();
        out.sort();
        out
    };
    let name_of = |index: &SchemaIndex| -> Vec<String> {
        let mut out: Vec<String> = index.choice_by.keys().cloned().collect();
        out.sort();
        out
    };
    let (table_a, table_b) = (logical_of(&a), logical_of(&b));
    let (choice_a, choice_b) = (name_of(&a), name_of(&b));
    let minus = |one: &[String], two: &[String]| -> Vec<String> { one.iter().filter(|name| !two.contains(name)).cloned().collect() };
    let mut table_change = Vec::new();
    let mut column_change = Vec::new();
    for logical in table_a.iter().filter(|name| table_b.contains(name)) {
        let (old_table, new_table) = (a.table(logical).cloned().unwrap_or(Value::Null), b.table(logical).cloned().unwrap_or(Value::Null));
        let mut diff = Map::new();
        for key in TABLE_DIFF_KEY_LIST {
            let (before, after) = (old_table.get(key).cloned().unwrap_or(Value::Null), new_table.get(key).cloned().unwrap_or(Value::Null));
            if before != after {
                diff.insert(key.into(), json!([before, after]));
            }
        }
        if !diff.is_empty() {
            table_change.push(json!({ "table": logical, "diff": diff }));
        }
        let column_by = |table: &Value| -> Map<String, Value> { list_at(table, "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect() };
        let (col_a, col_b) = (column_by(&old_table), column_by(&new_table));
        let sorted_keys = |by: &Map<String, Value>| -> Vec<String> {
            let mut out: Vec<String> = by.keys().cloned().collect();
            out.sort();
            out
        };
        let (name_a, name_b) = (sorted_keys(&col_a), sorted_keys(&col_b));
        for name in minus(&name_b, &name_a) {
            column_change.push(json!({ "table": logical, "column": name, "change": "added" }));
        }
        for name in minus(&name_a, &name_b) {
            column_change.push(json!({ "table": logical, "column": name, "change": "removed" }));
        }
        for name in name_a.iter().filter(|name| name_b.contains(name)) {
            let mut diff = Map::new();
            for key in COLUMN_DIFF_KEY_LIST {
                let (before, after) = (col_a[name].get(key).cloned().unwrap_or(Value::Null), col_b[name].get(key).cloned().unwrap_or(Value::Null));
                if before != after {
                    diff.insert(key.into(), json!([before, after]));
                }
            }
            if !diff.is_empty() {
                column_change.push(json!({ "table": logical, "column": name, "change": "changed", "diff": diff }));
            }
        }
    }
    let mut choice_change = Vec::new();
    for name in choice_a.iter().filter(|name| choice_b.contains(name)) {
        let option_of = |index: &SchemaIndex| -> Vec<(Value, Value)> {
            let mut out: Vec<(Value, Value)> = Vec::new();
            for option in index.choice_by.get(name).map(|one| list_at(one, "optionList").to_vec()).unwrap_or_default() {
                let (value, label) = (option.get("value").cloned().unwrap_or(Value::Null), option.get("label").cloned().unwrap_or(Value::Null));
                match out.iter_mut().find(|(one, _)| *one == value) {
                    Some(found) => found.1 = label,
                    None => out.push((value, label)),
                }
            }
            out
        };
        let (option_a, option_b) = (option_of(&a), option_of(&b));
        let label_in = |list: &[(Value, Value)], value: &Value| list.iter().find(|(one, _)| one == value).map(|(_, label)| label.clone());
        let added: Vec<Value> = option_b.iter().filter(|(value, _)| label_in(&option_a, value).is_none()).map(|(value, label)| json!({ "value": value, "label": label })).collect();
        let removed: Vec<Value> = option_a.iter().filter(|(value, _)| label_in(&option_b, value).is_none()).map(|(value, label)| json!({ "value": value, "label": label })).collect();
        let renamed: Vec<Value> = option_a
            .iter()
            .filter_map(|(value, label)| label_in(&option_b, value).filter(|after| after != label).map(|after| json!({ "value": value, "label": [label, after] })))
            .collect();
        if !added.is_empty() || !removed.is_empty() || !renamed.is_empty() {
            choice_change.push(json!({ "choice": name, "optionAdded": added, "optionRemoved": removed, "optionRenamed": renamed }));
        }
    }
    json!({ "tableAdded": minus(&table_b, &table_a), "tableRemoved": minus(&table_a, &table_b), "tableChange": table_change, "columnChange": column_change,
            "choiceAdded": minus(&choice_b, &choice_a), "choiceRemoved": minus(&choice_a, &choice_b), "choiceChange": choice_change })
}

/// how many things a diff names: 0 means nothing changed
pub fn schema_diff_count(diff: &Value) -> usize {
    ["tableAdded", "tableRemoved", "tableChange", "columnChange", "choiceAdded", "choiceRemoved", "choiceChange"].iter().map(|key| list_at(diff, key).len()).sum()
}

// ---------- reading the database

/// the url a reading says it was read from: a local database named relative to the workspace, where it is
fn source_url(store: &Store, connection: &Map<String, Value>) -> Value {
    let url = connection.get("url").cloned().unwrap_or(Value::Null);
    let method = connection.get("method").and_then(Value::as_str).unwrap_or("webapi");
    let text = url.as_str().unwrap_or("").to_string();
    if method == "local" && !text.is_empty() && !text.starts_with("file://") {
        let expanded = if text.starts_with('~') { dmt_core::fileio::path_absolute(&text) } else { std::path::PathBuf::from(&text) };
        if !expanded.is_absolute() {
            let mut out = std::path::PathBuf::new();
            for part in store.project.root.join(&text).components() {
                match part {
                    std::path::Component::CurDir => {}
                    std::path::Component::ParentDir => {
                        out.pop();
                    }
                    other => out.push(other.as_os_str()),
                }
            }
            return json!(out.to_string_lossy());
        }
    }
    url
}

type Read<'r, T> = dyn Fn(&Driver, &mut dyn FnMut(&str)) -> std::result::Result<T, DriverError> + 'r;

impl Known {
    /// something read from the database now: (what read answers, where it was read from)
    pub fn live<T>(&self, store: &Store, read: &Read<T>, progress: &mut dyn FnMut(&str)) -> Result<(T, Value)> {
        let stop = Stop::new();
        let driver = dmt_core::connect::driver_of_database(store, &self.id, &stop)?;
        let connection_id = text_of(self.database.get("connection").unwrap_or(&Value::Null));
        let connection = store.find("connection", &connection_id).unwrap_or_default();
        let version = match driver.who_am_i() {
            Ok(who) => who.get("version").cloned().unwrap_or(Value::Null),
            Err(_) => Value::Null,
        };
        let found = read(&driver, progress).map_err(|error| external(format!("the database {} could not be read: {}", self.label(), error.message)))?;
        let method = connection.get("method").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("webapi"));
        let source = json!({ "connection": self.database.get("connection"), "method": method, "url": source_url(store, &connection), "version": version });
        Ok((found, source))
    }

    /// a new version of a name list; an option-set list says with which parameters it was scanned
    pub fn name_list_write(&self, store: &mut Store, kind: &str, item_list: Vec<Value>, source: &Value, scan: Option<&Value>) -> Result<Value> {
        let Some(label) = name_list_label(kind) else { return Err(invalid(format!("unknown name-list kind: {kind}"))) };
        let name_key = if kind == KIND_TABLE_LIST { "logical" } else { "name" };
        let before = self.name_list_get(store, kind)?;
        let name_set = |list: &[Value]| -> Vec<String> {
            let mut out: Vec<String> = list.iter().map(|one| py_str(one.get(name_key).unwrap_or(&Value::Null))).collect();
            out.sort();
            out.dedup();
            out
        };
        let before_set = name_set(before.as_ref().map(|one| list_at(one, "itemList")).unwrap_or(&[]));
        let after_set = name_set(&item_list);
        let change = if before.is_some() {
            json!({ "added": after_set.iter().filter(|one| !before_set.contains(one)).collect::<Vec<_>>(), "removed": before_set.iter().filter(|one| !after_set.contains(one)).collect::<Vec<_>>() })
        } else {
            Value::Null
        };
        let count = item_list.len();
        let mut doc = json!({ "format": NAME_LIST_FORMAT, "kind": kind, "time": time_now(), "source": source, "itemList": item_list, "change": change });
        let mut note = format!("read from the database: {count}");
        if kind == KIND_CHOICE_LIST {
            let scan = choice_scan_param(scan)?;
            note.push_str(&format!(" {}", choice_scan_tag(&scan)));
            doc["scan"] = scan;
        }
        let key = self.k(kind);
        let text = json_text(&doc);
        let name = format!("{}: {label}", self.label());
        let path_list = vec![format!("/database/{}/{kind}", self.id)];
        let is_there = store.workspace.has(&key);
        let put = Put {
            folder: Some(&self.partition),
            lang: "json",
            name: if is_there { None } else { Some(&name) },
            path_list: if is_there { None } else { Some(&path_list) },
            note: &note,
            mode: PutMode::Version,
            is_note_exact: false,
            text: Some(&text),
        };
        store.workspace.put(&mut store.project, kind, &key, &doc, &put)?;
        self.meta_set(store, &[(kind, json!({ "time": doc["time"], "count": count }))])?;
        Ok(doc)
    }

    /// tables read from the database now and put into a canvas, with the option sets their columns use and the
    /// relationships naming them; a table the database no longer has is refused
    pub fn table_merge(&self, store: &Store, doc: &Value, logical_list: &[String]) -> Result<Value> {
        if logical_list.is_empty() {
            return Ok(doc.clone());
        }
        let wanted = logical_list.to_vec();
        let (schema, source) = self.live(store, &|driver, progress| driver.schema_read(Some(&wanted), progress), &mut |_| {})?;
        let found: Vec<String> = list_at(&schema, "tableList").iter().map(|table| text_at(table, "logical").to_string()).collect();
        let gone: Vec<String> = logical_list.iter().filter(|logical| !found.contains(logical)).cloned().collect();
        if !gone.is_empty() {
            return Err(not_found(format!("the database has no table {} (any more): read the table names again", gone.join(", "))));
        }
        let now = time_now();
        let old = doc.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(schema_empty);
        let merged = |key: &str, name: &str| -> Vec<(String, Value)> {
            let mut out: Vec<(String, Value)> = Vec::new();
            for one in list_at(&old, key).iter().chain(list_at(&schema, key)) {
                let said = text_of(one.get(name).unwrap_or(&Value::Null));
                match out.iter_mut().find(|(each, _)| *each == said) {
                    Some(place) => place.1 = one.clone(),
                    None => out.push((said, one.clone())),
                }
            }
            out
        };
        let table_list: Vec<Value> = merged("tableList", "logical").into_iter().map(|(_, one)| one).collect();
        let tidy = schema_tidy(&table_list, &merged("choiceList", "name"), &merged("relationshipManyToManyList", "schema"), false);
        let mut table_time = doc.get("tableTime").and_then(Value::as_object).cloned().unwrap_or_default();
        for logical in &found {
            table_time.insert(logical.clone(), json!(now));
        }
        let mut out = doc.clone();
        out["time"] = json!(now);
        out["source"] = source;
        out["schema"] = tidy;
        out["tableTime"] = Value::Object(table_time);
        Ok(out)
    }

    /// tables read from the database now and put on a canvas of a person
    pub fn canvas_table_add(&self, store: &mut Store, canvas_id: &str, logical_list: &[String]) -> Result<Value> {
        let doc = self.canvas_user_require(store, canvas_id)?;
        let mut wanted: Vec<String> = Vec::new();
        for one in logical_list {
            if !wanted.contains(one) {
                wanted.push(one.clone());
            }
        }
        let merged = self.table_merge(store, &doc, &wanted)?;
        self.canvas_write(store, &merged, &format!("added {}", wanted.join(", ")))
    }

    /// a canvas given a new reading of its tables: what changed is kept at the head of its changes. time_read:
    /// when what it holds was read, when that was before now
    fn canvas_reading_write(&self, store: &mut Store, doc: &Value, schema: &Value, source: &Value, note: &str, is_choice_all: bool, time_read: Option<&str>) -> Result<Value> {
        let now = time_read.map(str::to_string).unwrap_or_else(time_now);
        let old = doc.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(schema_empty);
        let by = |key: &str, name: &str| -> Vec<(String, Value)> {
            let mut out: Vec<(String, Value)> = Vec::new();
            for one in list_at(schema, key) {
                let said = text_of(one.get(name).unwrap_or(&Value::Null));
                match out.iter_mut().find(|(each, _)| *each == said) {
                    Some(place) => place.1 = one.clone(),
                    None => out.push((said, one.clone())),
                }
            }
            out
        };
        let tidy = schema_tidy(list_at(schema, "tableList"), &by("choiceList", "name"), &by("relationshipManyToManyList", "schema"), is_choice_all);
        let mut change_list = list_at(doc, "changeList").to_vec();
        if truthy(doc.get("time")) {
            let diff = schema_diff(&old, &tidy);
            let mut change = Map::new();
            change.insert("time".into(), json!(now));
            change.insert("timeFrom".into(), doc["time"].clone());
            change.insert("count".into(), json!(schema_diff_count(&diff)));
            change.extend(diff.as_object().cloned().unwrap_or_default());
            change_list.insert(0, Value::Object(change));
        }
        change_list.truncate(CHANGE_KEEP);
        let table_time: Map<String, Value> = list_at(&tidy, "tableList").iter().map(|table| (text_at(table, "logical").to_string(), json!(now))).collect();
        let mut out = doc.clone();
        out["time"] = json!(now);
        out["source"] = source.clone();
        out["schema"] = tidy;
        out["tableTime"] = Value::Object(table_time);
        out["changeList"] = json!(change_list);
        self.canvas_write(store, &out, note)
    }

    /// the canvas of the option sets, made once from the head of their list when that list was scanned before a
    /// scan of option sets made a canvas: nothing is read from the database, and the canvas says when the list
    /// was read. None when there is one already, or no list
    pub fn choice_canvas_adopt(&self, store: &mut Store) -> Result<Option<Value>> {
        let has_canvas = self.metadata(store)?.get("canvasById").and_then(Value::as_object).is_some_and(|by_id| by_id.values().any(|one| text_at(one, "action") == "scan-choice-list"));
        if store.workspace.reference().is_empty() || has_canvas {
            return Ok(None);
        }
        let Some(listed) = self.name_list_get(store, KIND_CHOICE_LIST)? else { return Ok(None) };
        if list_at(&listed, "itemList").is_empty() {
            return Ok(None);
        }
        let scan = choice_scan_param(listed.get("scan"))?;
        let Some(action) = scan_action_list().into_iter().find(|one| one["id"] == "scan-choice-list") else { return Ok(None) };
        let mut schema = schema_empty();
        schema["choiceList"] = listed["itemList"].clone();
        let source = listed.get("source").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let time = listed.get("time").filter(|one| !one.is_null()).map(text_of);
        let note = format!("made from the option sets listed {}{}", py_str(listed.get("time").unwrap_or(&Value::Null)), choice_scan_tag(&scan));
        self.canvas_action_write(store, &action, &schema, &source, &note, &[("scanParam", scan)], time.as_deref()).map(Some)
    }

    /// the canvas an action makes, read anew: the one it made before as a new version, else a new one
    fn canvas_action_write(&self, store: &mut Store, action: &Value, schema: &Value, source: &Value, note: &str, extra: &[(&str, Value)], time_read: Option<&str>) -> Result<Value> {
        let action_id = text_at(action, "id");
        let found = self.canvas_summary_list(store)?.into_iter().find(|one| text_at(one, "origin") == "action" && text_at(one, "action") == action_id);
        let mut doc = match found {
            Some(found) => self.canvas_doc(store, text_at(&found, "id"))?,
            None => json!({
                "id": id_new(), "name": action["label"], "description": action["description"], "origin": "action", "action": action_id, "time": null,
                "timeCreated": time_now(), "source": null, "schema": schema_empty(), "tableTime": {}, "diagram": null, "isSystemColumnShown": false, "changeList": [],
            }),
        };
        for (key, value) in extra {
            doc[*key] = value.clone();
        }
        self.canvas_reading_write(store, &doc, schema, source, note, CHOICE_ALL_ACTION_SET.contains(&action_id), time_read)
    }

    /// the head version of a data item of the database
    fn head_version_of(&self, store: &Store, kind: &str) -> Result<Value> {
        Ok(self.item_version_list(store, kind)?.into_iter().find(|one| truthy(one.get("isHead"))).map(|one| one["versionId"].clone()).unwrap_or(Value::Null))
    }

    /// A scan run: { action, kind, count, nameList? | canvas? }. The names of the tables are read by every scan of
    /// tables, and kept as a new version of the list. Only the option-set scan has parameters
    pub fn scan_run(&self, store: &mut Store, action_id: &str, param: Option<&Value>) -> Result<Value> {
        let action_list = scan_action_list();
        let Some(action) = action_list.iter().find(|one| text_at(one, "id") == action_id).cloned() else {
            let mut id_list: Vec<String> = action_list.iter().map(|one| text_at(one, "id").to_string()).collect();
            id_list.sort();
            return Err(invalid(format!("no action {action_id}: {}", dmt_core::plan::table::python_list(&id_list.iter().map(String::as_str).collect::<Vec<_>>()))));
        };
        let product = text_at(&action, "product").to_string();
        let choice_param = if product == KIND_CHOICE_LIST {
            Some(choice_scan_param(param)?)
        } else {
            if param.is_some_and(|one| truthy(Some(one))) {
                return Err(invalid(format!("{action_id} has no parameters")));
            }
            None
        };
        let running = Running::start(store, &self.id, action_id)?;
        if let Some(choice_param) = choice_param {
            let is_default = choice_param == json!({ "scope": "global", "columns": false });
            let read = |driver: &Driver, progress: &mut dyn FnMut(&str)| -> std::result::Result<Vec<Value>, DriverError> {
                // global ones without their columns are one request; anything more reads every table
                if is_default {
                    return Ok(driver
                        .choice_global_list(false)?
                        .into_iter()
                        .map(|mut one| {
                            one["isGlobal"] = json!(true);
                            one
                        })
                        .collect());
                }
                let mut out = driver.choice_all_list(progress)?;
                if text_at(&choice_param, "scope") == "global" {
                    out.retain(|one| truthy(one.get("isGlobal")));
                }
                if choice_param["columns"] != json!(true) {
                    for one in out.iter_mut() {
                        if let Some(map) = one.as_object_mut() {
                            map.shift_remove("usageList");
                        }
                    }
                }
                Ok(out)
            };
            let (choice_list, source) = self.live(store, &read, &mut |logical| running.step(logical))?;
            let count = choice_list.len();
            let doc = self.name_list_write(store, KIND_CHOICE_LIST, choice_list.clone(), &source, Some(&choice_param))?;
            let version = self.head_version_of(store, KIND_CHOICE_LIST)?;
            let mut schema = schema_empty();
            schema["choiceList"] = json!(choice_list);
            let note = format!("{action_id}{}: {count} option sets", choice_scan_tag(&choice_param));
            let canvas = self.canvas_action_write(store, &action, &schema, &source, &note, &[("scanParam", choice_param.clone())], None)?;
            return Ok(json!({ "action": action_id, "kind": KIND_CHOICE_LIST, "count": count, "version": version, "param": choice_param,
                              "nameList": { "time": doc["time"], "change": doc["change"] }, "canvas": canvas }));
        }
        let (name_list, source) = self.live(store, &|driver, _| driver.table_name_list(), &mut |_| {})?;
        let name_doc = self.name_list_write(store, KIND_TABLE_LIST, name_list.clone(), &source, None)?;
        if product == KIND_TABLE_LIST {
            return Ok(json!({ "action": action_id, "kind": KIND_TABLE_LIST, "count": name_list.len(), "nameList": { "time": name_doc["time"], "change": name_doc["change"] } }));
        }
        let wanted: Vec<String> = if action_id == "scan-plan" {
            let mut held = crate::plan::tables_of_database(store, &self.id);
            if held.is_empty() {
                return Err(invalid("no migration plan of the workspace holds a table of this database"));
            }
            held.sort();
            let existing: Vec<String> = name_list.iter().map(|one| text_at(one, "logical").to_string()).collect();
            held.into_iter().filter(|logical| existing.contains(logical)).collect()
        } else {
            let keep = |one: &Value| -> bool {
                let (is_custom, is_intersect) = (truthy(one.get("isCustom")), truthy(one.get("isIntersect")));
                match action_id {
                    "scan-custom" => is_custom && !is_intersect,
                    "scan-system" => !is_custom && !is_intersect,
                    "scan-intersect" => is_intersect,
                    _ => true,
                }
            };
            name_list.iter().filter(|one| keep(one)).map(|one| text_at(one, "logical").to_string()).collect()
        };
        running.set("total", json!(wanted.len()));
        let is_all = action_id == "scan-all";
        let read = |driver: &Driver, progress: &mut dyn FnMut(&str)| -> std::result::Result<Value, DriverError> {
            let mut schema = if wanted.is_empty() { schema_empty() } else { driver.schema_read(Some(&wanted), progress)? };
            if is_all {
                // the whole schema holds every global option set, used by a column or not
                let mut choice_by: Vec<(String, Value)> = Vec::new();
                for one in driver.choice_global_list(false)?.into_iter().chain(list_at(&schema, "choiceList").iter().cloned()) {
                    let name = text_of(one.get("name").unwrap_or(&Value::Null));
                    match choice_by.iter_mut().find(|(each, _)| *each == name) {
                        Some(place) => place.1 = one,
                        None => choice_by.push((name, one)),
                    }
                }
                schema["choiceList"] = json!(choice_by.into_iter().map(|(_, one)| one).collect::<Vec<_>>());
            }
            Ok(schema)
        };
        let (schema, source) = self.live(store, &read, &mut |logical| running.step(logical))?;
        if is_all {
            let global_list: Vec<Value> = list_at(&schema, "choiceList").iter().filter(|one| truthy(one.get("isGlobal"))).cloned().collect();
            self.name_list_write(store, KIND_CHOICE_LIST, global_list, &source, None)?;
        }
        let note = format!("{action_id}: {} tables", list_at(&schema, "tableList").len());
        let canvas = self.canvas_action_write(store, &action, &schema, &source, &note, &[], None)?;
        Ok(json!({ "action": action_id, "kind": KIND_CANVAS, "count": list_at(&canvas["schema"], "tableList").len(), "canvas": canvas }))
    }

    /// a canvas read again from the database: a new version, with what changed since the last
    pub fn canvas_refresh(&self, store: &mut Store, canvas_id: &str) -> Result<Value> {
        let doc = self.canvas_doc(store, canvas_id)?;
        if text_at(&doc, "origin") == "action" {
            // the option sets are read again as they were read (global or all, with the columns or not)
            let param = if text_at(&doc, "action") == "scan-choice-list" { doc.get("scanParam").cloned() } else { None };
            let out = self.scan_run(store, &text_of(&doc["action"]), param.as_ref())?;
            return Ok(out["canvas"].clone());
        }
        let logical_list: Vec<String> = list_at(&doc["schema"], "tableList").iter().map(|table| text_at(table, "logical").to_string()).collect();
        if logical_list.is_empty() {
            return Ok(doc);
        }
        let (schema, source) = self.live(store, &|driver, progress| driver.schema_read(Some(&logical_list), progress), &mut |_| {})?;
        self.canvas_reading_write(store, &doc, &schema, &source, "read again", false, None)
    }
}
