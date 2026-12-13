//! A set of rows (doc/chk_impl_action.md#which-rows-are-checked), as python keeps it
//! (`dmt/check/check_row_set.py`): which rows of the source an action reads, given by their ids.
//!
//! ```text
//! rowSet   { idList: [id, …], from?: { kind: exec, exec, execName, outcomeList, time } }
//! ```

use regex::Regex;
use serde_json::{Map, Value, json};
use std::sync::OnceLock;

use dmt_base::error::{Result, invalid};
use dmt_base::guid::guid_sort_key;
use dmt_base::value::{list_at, text_at, text_of, truthy};

const ROW_SET_FROM_KIND_LIST: [&str; 1] = ["exec"];
/// the ids a view that is only read carries of a set
const ROW_SET_SHOWN_MAX: usize = 50;

fn guid_regex() -> &'static Regex {
    static FOUND: OnceLock<Regex> = OnceLock::new();
    FOUND.get_or_init(|| Regex::new(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$").expect("the form of a GUID"))
}

/// an id as a set keeps it: trimmed, lowercased, without braces
pub fn row_id_of(text: &Value) -> String {
    let said = if truthy(Some(text)) { text_of(text) } else { String::new() };
    said.trim().trim_matches(['{', '}']).trim().to_lowercase()
}

/// a set of rows as it may be written: each id once, lowercased, in the order the database keeps ids
pub fn row_set_check(said: &Value) -> Result<Value> {
    let Some(id_said) = said.get("idList").and_then(Value::as_array).filter(|_| said.is_object()) else {
        return Err(invalid("a set of rows is { idList: [the id of a row, ...], from? }"));
    };
    let id_list: Vec<String> = id_said.iter().map(row_id_of).filter(|one| !one.is_empty()).collect();
    let wrong: Vec<&String> = id_list.iter().filter(|one| !guid_regex().is_match(one)).collect();
    if !wrong.is_empty() {
        return Err(invalid(format!(
            "{} of the ids of the set are not the id of a row (a GUID): {}{}",
            wrong.len(),
            wrong.iter().take(3).map(|one| one.as_str()).collect::<Vec<_>>().join(", "),
            if wrong.len() > 3 { "…" } else { "" }
        )));
    }
    if id_list.is_empty() {
        return Err(invalid("a set of rows names at least one row, by its id"));
    }
    let mut unique: Vec<String> = Vec::new();
    for id in id_list {
        if !unique.contains(&id) {
            unique.push(id);
        }
    }
    unique.sort_by_cached_key(|id| guid_sort_key(id));
    let mut out = Map::new();
    out.insert("idList".into(), json!(unique));
    if let Some(origin) = said.get("from").filter(|one| truthy(Some(one))) {
        if !origin.is_object() || !ROW_SET_FROM_KIND_LIST.contains(&text_at(origin, "kind")) {
            return Err(invalid("where a set of rows came from is { kind: exec, ... }"));
        }
        let mut from = Map::new();
        from.insert("kind".into(), origin["kind"].clone());
        for key in ["exec", "execName", "time"] {
            if let Some(value) = origin.get(key).filter(|one| truthy(Some(one))) {
                from.insert(key.into(), json!(text_of(value)));
            }
        }
        if let Some(list) = origin.get("outcomeList").and_then(Value::as_array) {
            from.insert("outcomeList".into(), json!(list.iter().map(text_of).collect::<Vec<_>>()));
        }
        out.insert("from".into(), Value::Object(from));
    }
    Ok(Value::Object(out))
}

/// a set as a batch reads it: its ids, how many, where it came from
pub fn row_set_spec(row_set: &Value) -> Value {
    let id_list = list_at(row_set, "idList");
    let mut out = Map::new();
    out.insert("idList".into(), json!(id_list));
    out.insert("count".into(), json!(id_list.len()));
    if let Some(from) = row_set.get("from").filter(|one| truthy(Some(one))) {
        out.insert("from".into(), from.clone());
    }
    Value::Object(out)
}

pub fn row_set_count(row_set: &Value) -> usize {
    match row_set.get("count") {
        Some(count) if !count.is_null() => count.as_u64().unwrap_or(0) as usize,
        _ => list_at(row_set, "idList").len(),
    }
}

/// a set in a few words: 'a set of 7 rows: the different, missing rows of Check execution 1'
pub fn row_set_text(row_set: &Value) -> String {
    if !truthy(Some(row_set)) {
        return String::new();
    }
    let count = row_set_count(row_set);
    let mut text = format!("a set of {count} row{}", if count == 1 { "" } else { "s" });
    let origin = row_set.get("from").cloned().unwrap_or(Value::Null);
    if text_at(&origin, "kind") == "exec" {
        let outcome = list_at(&origin, "outcomeList").iter().map(text_of).collect::<Vec<_>>().join(", ");
        let exec = [text_at(&origin, "execName"), text_at(&origin, "exec")].into_iter().find(|one| !one.is_empty()).unwrap_or("an execution");
        text.push_str(&format!(": the {} rows of {exec}", if outcome.is_empty() { "chosen" } else { &outcome }));
    }
    text
}

/// a set as a view that is only read carries it: its first ids, how many there are, whether some were cut
pub fn row_set_shown(row_set: &Value) -> Value {
    if !truthy(Some(row_set)) {
        return row_set.clone();
    }
    let id_list = list_at(row_set, "idList");
    let mut out: Map<String, Value> = row_set.as_object().into_iter().flatten().filter(|(key, _)| *key != "idList").map(|(key, value)| (key.clone(), value.clone())).collect();
    out.insert("idList".into(), json!(id_list.iter().take(ROW_SET_SHOWN_MAX).collect::<Vec<_>>()));
    out.insert("count".into(), json!(row_set_count(row_set)));
    if id_list.len() > ROW_SET_SHOWN_MAX {
        out.insert("isCut".into(), json!(true));
    }
    Value::Object(out)
}
