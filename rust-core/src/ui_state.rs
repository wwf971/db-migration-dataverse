//! The shape the app was left in (`dmt/core/ui_state.py`, doc/dmt_impl_config.md#remembered-state): the
//! size of its window, of its panes, what is folded, the widths of the columns of its tables, per build
//! target.
//!
//! ```text
//! {data}/ui-state.json    { format, targetById: { {target id}: { {entry key}: value } } }
//! ```
//!
//! What it may hold is declared once, in `backend/dmt/core/ui_state_entry.yaml` (read by python, the
//! renderer and this module). An entry the list no longer has, or whose value is no longer of its type,
//! is **stale**: never served, said by `ui_state_get`, removed on purpose (`ui_state_prune`), never
//! silently: a write leaves what it does not know as it is.

use regex::Regex;
use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use dmt_base::error::{Result, invalid};

use crate::fileio::{json_read, json_write_atomic};

const ENTRY_TEXT: &str = include_str!("../../backend/dmt/core/ui_state_entry.yaml");
const STATE_FORMAT: &str = "dmt.ui-state/1";

/// the list of valid entries
fn entry_list() -> &'static Vec<Value> {
    static LIST: OnceLock<Vec<Value>> = OnceLock::new();
    LIST.get_or_init(|| match dmt_base::yaml::yaml_read(ENTRY_TEXT) {
        Ok(value) => value.get("entryList").and_then(Value::as_array).cloned().unwrap_or_default(),
        Err(_) => panic!("backend/dmt/core/ui_state_entry.yaml is read"),
    })
}

pub fn state_file(home: &Path) -> PathBuf {
    home.join("ui-state.json")
}

fn lock() -> std::sync::MutexGuard<'static, ()> {
    static LOCK: Mutex<()> = Mutex::new(());
    LOCK.lock().unwrap_or_else(|poison| poison.into_inner())
}

// ---------- the state: the part to read first

/// the valid entries of a target, and every stale entry of the file (of any target): an entry not
/// declared, a value not of its type, and with `target_id_list` the entries of a target not in it
pub fn ui_state_get(home: &Path, target: &str, target_id_list: Option<&[String]>) -> Result<Value> {
    target_check(target)?;
    let data = {
        let _held = lock();
        read(home)
    };
    let mut state = Map::new();
    for (key, value) in data.get(target).and_then(Value::as_object).into_iter().flatten() {
        if problem_of(key, value).is_none() {
            state.insert(key.clone(), value.clone());
        }
    }
    Ok(json!({ "target": target, "state": state, "staleList": stale_list(&data, target_id_list), "file": state_file(home) }))
}

/// the entries of patch written for a target (a value null removes its entry); each must be declared and
/// of its type, else nothing is written. The other entries stay as they are, stale ones too
pub fn ui_state_update(home: &Path, target: &str, patch: &Value) -> Result<Value> {
    target_check(target)?;
    let Some(patch) = patch.as_object() else { return Err(invalid("patch is a mapping of entries to values")) };
    for (key, value) in patch {
        let problem = if value.is_null() && entry_of(key).is_some() { None } else { problem_of(key, value) };
        if let Some(problem) = problem {
            return Err(invalid(format!("ui state {key}: {problem}")));
        }
    }
    {
        let _held = lock();
        let mut data = read(home);
        let mut part = data.get(target).and_then(Value::as_object).cloned().unwrap_or_default();
        for (key, value) in patch {
            if value.is_null() {
                part.remove(key);
            } else {
                part.insert(key.clone(), value.clone());
            }
        }
        data.insert(target.to_string(), Value::Object(part));
        write(home, &data)?;
    }
    ui_state_get(home, target, None)
}

/// every stale entry removed (with `target_id_list`, the entries of a target not in it too); answers
/// what was removed
pub fn ui_state_prune(home: &Path, target_id_list: Option<&[String]>) -> Result<Value> {
    let _held = lock();
    let mut data = read(home);
    let removed = stale_list(&data, target_id_list);
    for one in &removed {
        let target = one["target"].as_str().unwrap_or("");
        match one["key"].as_str() {
            None => {
                data.remove(target);
            }
            Some(key) => {
                if let Some(part) = data.get_mut(target).and_then(Value::as_object_mut) {
                    part.remove(key);
                }
            }
        }
    }
    if !removed.is_empty() {
        write(home, &data)?;
    }
    Ok(json!({ "removedList": removed }))
}

/// everything remembered of a target forgotten: it starts as its defaults say
pub fn ui_state_reset(home: &Path, target: &str) -> Result<Value> {
    target_check(target)?;
    let _held = lock();
    let mut data = read(home);
    let removed = data.remove(target);
    if removed.is_some() {
        write(home, &data)?;
    }
    Ok(json!({ "removedCount": removed.and_then(|part| part.as_object().map(Map::len)).unwrap_or(0) }))
}

/// the valid entries: their keys, types and defaults
pub fn entry_list_describe() -> Value {
    Value::Array(entry_list().clone())
}

// ---------- the declaration

fn number(value: &Value) -> Option<f64> {
    value.as_f64().filter(|number| !number.is_nan())
}

fn number_check(value: &Value, entry: &Value) -> Option<String> {
    let Some(number) = number(value) else { return Some("not a number".into()) };
    let (min, max) = (entry.get("min").and_then(Value::as_f64), entry.get("max").and_then(Value::as_f64));
    if min.is_some_and(|min| number < min) || max.is_some_and(|max| number > max) {
        let said = |bound: Option<&Value>| bound.map(|value| value.to_string()).unwrap_or_else(|| "-".into());
        return Some(format!("not between {} and {}", said(entry.get("min")), said(entry.get("max"))));
    }
    None
}

fn window_check(value: &Value) -> Option<String> {
    let Some(map) = value.as_object().filter(|map| map.keys().all(|key| ["x", "y", "width", "height", "isMaximized"].contains(&key.as_str()))) else {
        return Some("not a window: { x, y, width, height, isMaximized }".into());
    };
    let size = ["x", "y", "width", "height"].map(|key| map.get(key).and_then(number));
    if size.iter().any(Option::is_none) || size[2].unwrap_or(0.0) < 200.0 || size[3].unwrap_or(0.0) < 150.0 {
        return Some("not a window: x, y, width and height are numbers, the size at least 200 x 150".into());
    }
    if !map.get("isMaximized").unwrap_or(&Value::Bool(false)).is_boolean() {
        return Some("not a window: isMaximized is a boolean".into());
    }
    None
}

/// what is wrong with a value of a type of entry, or None
fn type_check(value: &Value, entry: &Value) -> Option<String> {
    let all = |check: &dyn Fn(&Value) -> bool| value.as_object().is_some_and(|map| map.values().all(check));
    match entry["type"].as_str().unwrap_or("") {
        "boolean" => (!value.is_boolean()).then(|| "not a boolean".into()),
        "number" => number_check(value, entry),
        "ratio" => (!number(value).is_some_and(|number| 0.0 < number && number < 1.0)).then(|| "not a part of the whole (between 0 and 1)".into()),
        "enum" => {
            let list = entry.get("valueList").and_then(Value::as_array).cloned().unwrap_or_default();
            (!list.contains(value)).then(|| format!("not one of {}", list.iter().map(dmt_base::value::text_of).collect::<Vec<_>>().join(", ")))
        }
        "string-list" => (!value.as_array().is_some_and(|list| list.iter().all(Value::is_string))).then(|| "not a list of texts".into()),
        "number-map" => (!all(&|one| number(one).is_some_and(|number| number >= 0.0))).then(|| "not a mapping of names to numbers".into()),
        "string-map" => (!all(&Value::is_string)).then(|| "not a mapping of names to texts".into()),
        "string-list-map" => (!all(&|one| one.as_array().is_some_and(|list| list.iter().all(Value::is_string)))).then(|| "not a mapping of names to lists of texts".into()),
        "window" => window_check(value),
        other => Some(format!("of no known type {other}")),
    }
}

/// the declared entry a key is, or None: a key with {id} is one of its listed ids
fn entry_of(key: &str) -> Option<&'static Value> {
    for entry in entry_list() {
        let declared = entry["key"].as_str().unwrap_or("");
        let Some((head, tail)) = declared.split_once("{id}") else {
            if declared == key {
                return Some(entry);
            }
            continue;
        };
        if key.starts_with(head) && key.ends_with(tail) && key.len() > head.len() + tail.len() {
            let id = &key[head.len()..key.len() - tail.len()];
            let is_listed = entry.get("idList").and_then(Value::as_array).is_some_and(|list| list.iter().any(|one| one.as_str() == Some(id)));
            return is_listed.then_some(entry);
        }
    }
    None
}

fn problem_of(key: &str, value: &Value) -> Option<String> {
    match entry_of(key) {
        None => Some("not a valid entry: the app no longer remembers it".into()),
        Some(entry) => type_check(value, entry),
    }
}

fn stale_list(data: &Map<String, Value>, target_id_list: Option<&[String]>) -> Vec<Value> {
    let mut out = Vec::new();
    for (target, part) in data {
        if target_id_list.is_some_and(|list| !list.iter().any(|one| one == target)) {
            out.push(json!({ "target": target, "key": null, "value": null, "reason": "not a build target of this app" }));
            continue;
        }
        for (key, value) in part.as_object().into_iter().flatten() {
            if let Some(problem) = problem_of(key, value) {
                out.push(json!({ "target": target, "key": key, "value": value, "reason": problem }));
            }
        }
    }
    out
}

// ---------- the file

fn target_check(target: &str) -> Result<()> {
    static TARGET: OnceLock<Regex> = OnceLock::new();
    if TARGET.get_or_init(|| Regex::new(r"^[a-z0-9][a-z0-9-]*$").expect("the form of a target id")).is_match(target) {
        Ok(())
    } else {
        Err(invalid("target is the id of a build target (app/app-target.yaml)"))
    }
}

/// targetById as the file has it; a file that is not one of ours reads as empty (it is replaced at the
/// next write): what it remembered is a convenience, never worth refusing to start for
fn read(home: &Path) -> Map<String, Value> {
    let data = json_read(&state_file(home)).ok().flatten();
    let by_target = data.as_ref().and_then(|data| data.get("targetById")).and_then(Value::as_object).cloned().unwrap_or_default();
    by_target.into_iter().filter(|(_, part)| part.is_object()).collect()
}

fn write(home: &Path, by_target: &Map<String, Value>) -> Result<()> {
    json_write_atomic(&state_file(home), &json!({ "format": STATE_FORMAT, "targetById": by_target }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entries_are_kept_per_target_checked_and_stale_ones_said() {
        let home = std::env::temp_dir().join(format!("dmt-core-ui-state-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&home);
        let got = ui_state_update(&home, "sql2fetchxml", &json!({ "side.isShown": false })).unwrap();
        assert_eq!(got["state"], json!({ "side.isShown": false }));
        assert!(ui_state_update(&home, "sql2fetchxml", &json!({ "side.width": 5 })).unwrap_err().message.starts_with("ui state side.width: not between 280"));
        std::fs::write(state_file(&home), r#"{"format": "dmt.ui-state/1", "targetById": {"sql2fetchxml": {"gone": 1, "side.isShown": true}, "other": {}}}"#).unwrap();
        let got = ui_state_get(&home, "sql2fetchxml", Some(&["sql2fetchxml".to_string()])).unwrap();
        assert_eq!(got["state"], json!({ "side.isShown": true }));
        assert_eq!(got["staleList"].as_array().unwrap().len(), 2);
        assert_eq!(ui_state_prune(&home, None).unwrap()["removedList"].as_array().unwrap().len(), 1);
        assert_eq!(ui_state_reset(&home, "sql2fetchxml").unwrap()["removedCount"], json!(1));
        assert_eq!(std::fs::read_to_string(state_file(&home)).unwrap(), "{\n \"format\": \"dmt.ui-state/1\",\n \"targetById\": {\n  \"other\": {}\n }\n}\n");
        let _ = std::fs::remove_dir_all(&home);
    }
}
