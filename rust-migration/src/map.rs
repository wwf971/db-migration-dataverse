//! A table map of a migration plan (`dmt/mig/mig_map.py`, doc/dmt_core_mig_plan.md#table-maps): one source
//! table of the plan written into one target table of the plan, how a row is found there, how each column is
//! processed. Nothing here reads or writes a plan (`plan.rs` keeps the maps in its document and resolves them):
//! this says what a map is, what it names, and what can be told of one from names and types.
//!
//! ```text
//! { id, name?, source: { table, version }, target?: { table, version },   tables of the plan
//!   isSkipped?, reason?,                       the whole table not migrated
//!   match: guid | key | pair,                  how a row is found in the target
//!   matchColumnList: [{ source, target, stepList? }],                     its key (match key)
//!   write: create | none | associate,          what a write does
//!   columnList: [entry], note?, expect }
//!
//! entry   { source?, target?, process: copy | choice | const | skip | undecided, stepList?,
//!           choiceMap? | choiceMapInline? ({ optionList, onMissing }), value? (const), reason? (skip), note? }
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::ids::slug_from;
use dmt_core::plan::choice::{ON_MISSING_LIST, choice_map_build, map_id_of, option_pair};
use dmt_core::plan::table::python_list;
use dmt_core::plan::take::side_check;
use dmt_core::plan::tables::Names;
use dmt_core::schema::{SYSTEM_COLUMN_REASON, is_choice_type};
use dmt_etl::compare::type_compatible;
use dmt_etl::op::{step_check, step_list_column_list};

pub const PROCESS_LIST: [&str; 5] = ["copy", "choice", "const", "skip", "undecided"];
pub const MATCH_LIST: [&str; 3] = ["guid", "key", "pair"];
pub const WRITE_LIST: [&str; 3] = ["create", "none", "associate"];

pub fn write_by_match(match_said: &str) -> &'static str {
    match match_said {
        "key" => "none",
        "pair" => "associate",
        _ => "create",
    }
}

/// a value of a list of words as python's `in` finds it: a text equal to one of them
fn is_one_of(value: Option<&Value>, list: &[&str]) -> bool {
    value.and_then(Value::as_str).is_some_and(|one| list.contains(&one))
}

fn without_null(value: &Value) -> Map<String, Value> {
    value.as_object().into_iter().flatten().filter(|(_, one)| !one.is_null()).map(|(key, one)| (key.clone(), one.clone())).collect()
}

/// the type of a column as a type is compared: '' for none
fn type_of(column: &Value) -> String {
    column.get("type").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a column entry as it may be written: refused otherwise
pub fn entry_check(entry: &Value) -> Result<Value> {
    if !entry.is_object() {
        return Err(invalid("a column entry is { source?, target?, process, stepList?, choiceMap?, choiceMapInline?, value?, reason?, note? }"));
    }
    let entry = without_null(entry);
    if !is_one_of(entry.get("process"), &PROCESS_LIST) {
        return Err(invalid(format!("the process of a column is one of {}", python_list(&PROCESS_LIST))));
    }
    if !truthy(entry.get("source")) && !truthy(entry.get("target")) {
        return Err(invalid("a column entry names a source column, a target column, or both"));
    }
    if entry.get("process").and_then(Value::as_str) == Some("const") && !entry.contains_key("value") {
        return Err(invalid("a column of process const has a value"));
    }
    for step in entry.get("stepList").and_then(Value::as_array).into_iter().flatten() {
        if let Some(problem) = step_check(step) {
            return Err(invalid(problem));
        }
    }
    if let Some(inline) = entry.get("choiceMapInline") {
        if !inline.is_object() {
            return Err(invalid("choiceMapInline is { optionList, onMissing }"));
        }
        if inline.get("onMissing").is_some_and(|one| !is_one_of(Some(one), &ON_MISSING_LIST)) {
            return Err(invalid(format!("onMissing is one of {}", python_list(&ON_MISSING_LIST))));
        }
    }
    Ok(Value::Object(entry))
}

/// a table map as it may be written (its sides as plan/take.rs side_check says; the target may be not decided
/// yet): refused otherwise
pub fn map_check(data: &Value) -> Result<Value> {
    if !data.is_object() {
        return Err(invalid("a table map is { source, target?, isSkipped?, match, matchColumnList?, write?, columnList, note? }"));
    }
    let mut out: Map<String, Value> = without_null(data).into_iter().filter(|(key, _)| !["source", "target", "expect", "tableBySide"].contains(&key.as_str())).collect();
    out.insert("source".into(), side_check(data.get("source").unwrap_or(&Value::Null), "source", "table map")?);
    if truthy(data.get("target")) {
        out.insert("target".into(), side_check(&data["target"], "target", "table map")?);
    }
    let match_said = out.get("match").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("guid"));
    if !is_one_of(Some(&match_said), &MATCH_LIST) {
        return Err(invalid(format!("match is one of {}", python_list(&MATCH_LIST))));
    }
    let match_said = text_of(&match_said);
    out.insert("match".into(), json!(match_said));
    let write = out.get("write").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(write_by_match(&match_said)));
    if !is_one_of(Some(&write), &WRITE_LIST) {
        return Err(invalid(format!("write is one of {}", python_list(&WRITE_LIST))));
    }
    out.insert("write".into(), write);
    if match_said == "key" {
        for one in out.get("matchColumnList").and_then(Value::as_array).into_iter().flatten() {
            if !one.is_object() || !truthy(one.get("source")) || !truthy(one.get("target")) {
                return Err(invalid("a column of a match key names a source column and a target column: { source, target, stepList? }"));
            }
            for step in one.get("stepList").and_then(Value::as_array).into_iter().flatten() {
                if let Some(problem) = step_check(step) {
                    return Err(invalid(problem));
                }
            }
        }
    } else {
        out.remove("matchColumnList");
    }
    let entry_list: Vec<Value> = list_at(data, "columnList").iter().map(entry_check).collect::<Result<_>>()?;
    out.insert("columnList".into(), json!(entry_list));
    if let Some(skipped) = out.get("isSkipped").cloned() {
        out.insert("isSkipped".into(), json!(truthy(Some(&skipped))));
    }
    Ok(Value::Object(out))
}

/// the key of a map made for a source table: its logical name, made unique
pub fn map_key_of(logical: &str, taken: &[String]) -> String {
    let base = slug_from(&(if logical.is_empty() { "map" } else { logical }).to_lowercase(), "map");
    let mut key = base.clone();
    let mut count = 2;
    while taken.contains(&key) {
        key = format!("{base}-{count}");
        count += 1;
    }
    key
}

// ---------- what a map names

fn names_add(out: &mut Names, side: &str, column: Option<&Value>, where_said: &str) {
    let Some(column) = column.filter(|one| truthy(Some(one))) else { return };
    let list = out.entry(side.to_string()).or_default().entry(text_of(column)).or_default();
    if !list.iter().any(|one| one == where_said) {
        list.push(where_said.to_string());
    }
}

fn step_list_of(value: &Value) -> Vec<Value> {
    list_at(value, "stepList").to_vec()
}

/// the columns a map names on each side, and where: { side: { column: [column | key] } }. column: an entry (left
/// out without it), key: the match key (the map left out without it)
pub fn map_names(table_map: &Value) -> Names {
    let mut out = Names::new();
    out.insert("source".into(), Default::default());
    out.insert("target".into(), Default::default());
    for entry in list_at(table_map, "columnList") {
        if is_one_of(entry.get("process"), &["skip", "undecided"]) && !truthy(entry.get("target")) {
            // a column not migrated is named, and needs nothing of the target
            names_add(&mut out, "source", entry.get("source"), "column");
            continue;
        }
        names_add(&mut out, "source", entry.get("source"), "column");
        names_add(&mut out, "target", entry.get("target"), "column");
        for name in step_list_column_list(&step_list_of(entry)) {
            names_add(&mut out, "source", Some(&json!(name)), "column");
        }
    }
    if text_or(table_map.get("match"), "guid") == "key" {
        for one in list_at(table_map, "matchColumnList") {
            names_add(&mut out, "source", one.get("source"), "key");
            names_add(&mut out, "target", one.get("target"), "key");
            for name in step_list_column_list(&step_list_of(one)) {
                names_add(&mut out, "source", Some(&json!(name)), "key");
            }
        }
    }
    out
}

fn text_or(value: Option<&Value>, default: &str) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| default.to_string())
}

fn step_list_rename(step_list: &[Value], before: &str, after: &str) -> Vec<Value> {
    step_list
        .iter()
        .map(|step| {
            let mut step = step.clone();
            if text_at(&step, "op") == "format" && truthy(step.get("template")) {
                step["template"] = json!(py_str(&step["template"]).replace(&format!("{{{before}}}"), &format!("{{{after}}}")));
            }
            step
        })
        .collect()
}

/// a map with every place it names a column of one side naming another: its entries (and the columns their
/// steps read), its key. What was expected of the column goes with it
pub fn map_column_rename(table_map: &Value, side: &str, before: &str, after: &str) -> Value {
    let mut out = table_map.clone();
    for key in ["columnList", "matchColumnList"] {
        if let Some(Value::Array(list)) = out.get_mut(key) {
            for one in list.iter_mut().filter(|one| one.is_object()) {
                if one.get(side).and_then(Value::as_str) == Some(before) {
                    one[side] = json!(after);
                }
                if side == "source" && truthy(one.get("stepList")) {
                    let renamed = step_list_rename(&step_list_of(one), before, after);
                    one["stepList"] = json!(renamed);
                }
            }
        }
    }
    if let Some(Value::Object(column)) = out.get_mut("expect").and_then(|expect| expect.get_mut(side)).and_then(|said| said.get_mut("column")) {
        column.shift_remove(before);
    }
    out
}

/// the entries of a map naming a column of one side taken out; a key naming it is not (it says how a row is
/// found: changed in its own form)
pub fn map_column_drop(table_map: &Value, side: &str, column: &str) -> Result<Value> {
    let names = map_names(table_map);
    if names.get(side).and_then(|by| by.get(column)).is_some_and(|list| list.iter().any(|one| one == "key")) {
        let name = [table_map.get("name"), table_map.get("id")].into_iter().flatten().find(|one| truthy(Some(one))).map(py_str).unwrap_or_else(|| "None".into());
        return Err(conflict(format!("the column {column} is part of the match key of the table map {name}: change it in its form")));
    }
    let mut out = table_map.clone();
    let kept: Vec<Value> = list_at(table_map, "columnList")
        .iter()
        .filter(|entry| entry.get(side).and_then(Value::as_str) != Some(column) && !(side == "source" && step_list_column_list(&step_list_of(entry)).iter().any(|one| one == column)))
        .cloned()
        .collect();
    out["columnList"] = json!(kept);
    Ok(out)
}

// ---------- what the names tell

/// What can be told of a map of two tables from their names (a person decides the rest): how a row is found, and
/// for each column of the source, the column of the same name and type of the target (copy), an option set
/// column through a mapping (choice: a mapping of the plan for global option sets, made once and named by every
/// column using it, choice_map_new; a map of its own for a local one), the columns the platform writes itself
/// skipped with the reason, the rest undecided. Answers { match, matchColumnList?, write, columnList }
pub fn map_propose(
    source: &Value,
    target: Option<&Value>,
    source_choice_by: &Map<String, Value>,
    target_choice_by: &Map<String, Value>,
    choice_map_by_source: &mut Map<String, Value>,
    choice_map_new: &mut Map<String, Value>,
    param: (&str, &str),
) -> Value {
    let mut out = Map::new();
    let mut match_said = "guid";
    if truthy(source.get("isIntersect")) {
        match_said = "pair";
    } else if text_at(source, "logical") == "systemuser" {
        match_said = "key";
    }
    out.insert("match".into(), json!(match_said));
    out.insert("columnList".into(), json!([]));
    if match_said == "key" {
        out.insert("matchColumnList".into(), json!([{ "source": "domainname", "target": "domainname", "stepList": [{ "op": "lower" }] }]));
    }
    out.insert("write".into(), json!(write_by_match(match_said)));
    let target_column: Map<String, Value> = target.map(|one| list_at(one, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect()).unwrap_or_default();
    let mut entry_list = Vec::new();
    for column in list_at(source, "columnList") {
        let logical = text_at(column, "logical").to_string();
        let mut entry = Map::new();
        entry.insert("source".into(), json!(logical));
        if let Some((_, reason)) = SYSTEM_COLUMN_REASON.iter().find(|(one, _)| *one == logical) {
            entry.insert("process".into(), json!("skip"));
            entry.insert("reason".into(), json!(reason));
        } else if let (true, Some(target)) = (source.get("primaryId").and_then(Value::as_str) == Some(logical.as_str()), target) {
            entry.insert("target".into(), target.get("primaryId").cloned().unwrap_or(Value::Null));
            entry.insert("process".into(), json!("copy"));
        } else if let Some(tcol) = target_column.get(&logical).filter(|tcol| type_compatible(&type_of(column), &type_of(tcol))) {
            entry.insert("target".into(), json!(logical));
            if is_choice_type(&type_of(column)) && truthy(column.get("choice")) && truthy(tcol.get("choice")) {
                let schoice = source_choice_by.get(&text_of(&column["choice"]));
                let tchoice = target_choice_by.get(&text_of(&tcol["choice"]));
                entry.insert("process".into(), json!("choice"));
                match (schoice, tchoice) {
                    (Some(schoice), Some(tchoice)) if truthy(schoice.get("isGlobal")) && truthy(tchoice.get("isGlobal")) => {
                        let source_name = text_of(&schoice["name"]);
                        let map_id = match choice_map_by_source.get(&source_name).filter(|one| truthy(Some(one))) {
                            Some(one) => text_of(one),
                            None => {
                                let map_id = map_id_of(&source_name);
                                choice_map_by_source.insert(source_name.clone(), json!(map_id));
                                let name = schoice.get("displayName").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| source_name.clone());
                                choice_map_new.insert(map_id.clone(), choice_map_build(&name, schoice, tchoice, param.0, param.1));
                                map_id
                            }
                        };
                        entry.insert("choiceMap".into(), json!(map_id));
                    }
                    (Some(schoice), Some(tchoice)) => {
                        entry.insert("choiceMapInline".into(), json!({ "optionList": option_pair(schoice, tchoice), "onMissing": "fail" }));
                    }
                    _ => {}
                }
            } else {
                entry.insert("process".into(), json!("copy"));
            }
        } else {
            entry.insert("process".into(), json!("undecided"));
        }
        entry_list.push(Value::Object(entry));
    }
    out.insert("columnList".into(), json!(entry_list));
    Value::Object(out)
}

/// how many columns of each process a map has
pub fn process_count_of(table_map: &Value) -> Map<String, Value> {
    let mut count: Map<String, Value> = PROCESS_LIST.iter().map(|one| (one.to_string(), json!(0))).collect();
    for entry in list_at(table_map, "columnList") {
        let process = text_or(entry.get("process"), "undecided");
        let now = count.get(&process).and_then(Value::as_i64).unwrap_or(0);
        count.insert(process, json!(now + 1));
    }
    count
}
