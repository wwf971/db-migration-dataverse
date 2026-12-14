//! The plugin Table comparison (`dmt/plugins/table_compare/`, doc/dmt_impl_plugin_table_compare.md): two tables held
//! together row by row: which rows are in one alone, which are in both and the same, which are in both and differ.
//! **A comparison is a row comparison of the Migration check, and is run by it**: its definition is a check action of
//! the fixed input format, translated by the one place that translates the format (check_import.rs) and judged by
//! the row comparison of rust-common/check, the drivers remembering the rows each batch read (rust-common/driver
//! `Recorder`) so every outcome is kept with the values of both its rows.
//!
//! ```text
//! {instance}/comparison/{id}.yaml   a comparison: its name, the database of each side (a reference), its action
//! {instance}/result/{id}/           what a run found: the comparison as it was, the counts, the rows of each outcome
//! ```
//!
//! A result written as an Excel workbook is python's for now (result/excel, result/excel/download are passed on).

use std::collections::HashSet;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_check::format::{CHECK_ROW_COMPARE, COLUMN_TYPE_LIST, FORMAT, KIND_ACTION, KIND_CHOICE_MAP, SIDE_LIST, action_name_default, resource_check};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_driver::webapi::{Recorder, TableRef};
use dmt_driver::{ReadColumn, Stop};

use crate::plugin::{Job, PluginInstance, ResultStore, YamlFolder, database_driver, database_table, host_checked, instance_get, ref_check, resource_list, resource_ref, resource_resolve};

const PLUGIN_ID: &str = "table-compare";
const COMPARISON_FORMAT: &str = "dmt.plugin-table-compare/1";
const RESULT_FORMAT: &str = "dmt.plugin-table-compare-result/1";
const COMPARISON_HEADER: &str = "A comparison of the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md).\ndatabase: the database each side is read from, by id with the name it had; action: a row comparison in the format dmt.check-input/1.";
/// the keys of an action a comparison keeps: those of a row comparison (a comparison is never switched off)
const ACTION_KEY_LIST: [&str; 9] = ["check", "source", "target", "rowSet", "filter", "targetFilter", "identify", "columnList", "batchSize"];
/// what became of a row, a set of rows of a result each
const SET_LIST: [&str; 6] = ["different", "source-only", "target-only", "ambiguous", "failed", "same"];
const SET_PROBLEM_LIST: [&str; 5] = ["different", "source-only", "target-only", "ambiguous", "failed"];
const TABLE_FILL_KEY_LIST: [&str; 3] = ["entitySet", "primaryId", "primaryName"];
const REASON_KEY_EMPTY: &str = "its key is empty: no row of the source can be its row";

fn count_key_of_set(set: &str) -> &'static str {
    match set {
        "same" => "same",
        "different" => "different",
        "source-only" => "sourceOnly",
        "target-only" => "targetOnly",
        "ambiguous" => "ambiguous",
        _ => "failed",
    }
}

fn set_of_outcome(outcome: &str) -> &'static str {
    match outcome {
        "same" => "same",
        "different" => "different",
        "missing" => "source-only",
        "ambiguous" => "ambiguous",
        _ => "failed",
    }
}

fn count_said(number: i64, word: &str) -> String {
    format!("{number} {word}{}", if number == 1 { "" } else { "s" })
}

/// the action of a comparison in the form of the format: a row comparison, refused where the format does not say it
fn action_check(action: Option<&Value>) -> Result<Value> {
    let action = match action {
        None | Some(Value::Null) => json!({}),
        Some(Value::String(text)) if text.is_empty() => json!({}),
        Some(one) => one.clone(),
    };
    let Some(map) = action.as_object() else { return Err(invalid("what a comparison compares is a mapping: { source, target, filter?, targetFilter?, identify, columnList }")) };
    if !matches!(map.get("check"), None | Some(Value::Null)) && map.get("check").and_then(Value::as_str).is_none_or(|check| !check.is_empty() && check != CHECK_ROW_COMPARE) {
        return Err(invalid("a comparison compares the rows of two tables: it is a row comparison"));
    }
    let mut said: Map<String, Value> = map.iter().filter(|(key, _)| ACTION_KEY_LIST.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
    for (key, value) in [("kind", json!(KIND_ACTION)), ("id", json!("action")), ("name", json!("")), ("check", json!(CHECK_ROW_COMPARE))] {
        said.insert(key.into(), value);
    }
    let checked = resource_check(&Value::Object(said), KIND_ACTION)?;
    Ok(Value::Object(ACTION_KEY_LIST.iter().filter_map(|key| checked.get(*key).map(|value| (key.to_string(), value.clone()))).collect()))
}

/// a comparison in its form; refused where it says what a comparison does not
fn comparison_check(_store: &Store, data: &Value) -> Result<Value> {
    let said = data.get("database").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    if !said.is_object() {
        return Err(invalid("the databases of a comparison are { source?, target? }, each a reference"));
    }
    let mut database = Map::new();
    for side in SIDE_LIST {
        if let Some(reference) = ref_check(said.get(side), &format!("the {side} database of a comparison"))? {
            database.insert(side.into(), reference);
        }
    }
    let mut out = json!({
        "format": COMPARISON_FORMAT, "id": text_of(&data["id"]), "name": data.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim(),
        "description": data.get("description").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), "database": database, "action": action_check(data.get("action"))?,
    });
    for key in ["timeCreated", "timeUpdated"] {
        if let Some(said) = data.get(key).filter(|one| truthy(Some(one))) {
            out[key] = json!(text_of(said));
        }
    }
    Ok(out)
}

/// the action of a comparison as a resource of the format reads (what its problems, its translation take)
fn action_resource(comparison: &Value) -> Value {
    let mut said = comparison.get("action").and_then(Value::as_object).cloned().unwrap_or_default();
    said.insert("kind".into(), json!(KIND_ACTION));
    said.insert("id".into(), json!("action"));
    said.insert("name".into(), json!(comparison.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()));
    resource_check(&Value::Object(said.clone()), KIND_ACTION).unwrap_or(Value::Object(said))
}

fn name_shown(comparison: &Value) -> String {
    let name = comparison.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if !name.is_empty() {
        return name;
    }
    action_name_default(comparison.get("action").unwrap_or(&json!({})))
}

/// the option set mappings the rules name as resources of the input tool copied into the rules, where the workspace
/// holds them: (the action, the names of those copied)
fn mapping_localize(store: &Store, action: Value) -> (Value, Vec<String>) {
    let Ok(input) = crate::store::InputStore::open(store.project.clone()) else { return (action, Vec::new()) };
    let mut copied = Vec::new();
    let mut out = action;
    for rule in out.get_mut("columnList").and_then(Value::as_array_mut).into_iter().flatten() {
        let said = rule.get("choice").and_then(|one| one.get("map")).cloned().unwrap_or_else(|| json!({}));
        let Some(reference) = said.get("ref").filter(|one| truthy(Some(one))).map(text_of) else { continue };
        if let Ok(Some(found)) = input.find(KIND_CHOICE_MAP, &reference) {
            if found.get("problem").is_none() {
                rule["choice"]["map"] = json!({ "optionList": list_at(&found, "optionList"), "onMissing": found.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail")) });
                copied.push([found.get("name"), said.get("name")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or(reference));
            }
        }
    }
    (out, copied)
}

fn problem(level: &str, code: &str, message: String, about: &[(&str, &str)]) -> Value {
    let mut out = json!({ "level": level, "code": code, "message": message });
    for (key, value) in about {
        if !value.is_empty() {
            out[*key] = json!(value);
        }
    }
    out
}

/// what keeps a comparison from running, or is worth a look: said, never refused
fn comparison_problem_list(store: &Store, comparison: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    for side in SIDE_LIST {
        match resource_resolve(store, comparison.get("database").and_then(|one| one.get(side))) {
            None => out.push(problem("error", "database-none", format!("the database the {side} table is read from is not chosen yet"), &[("side", side)])),
            Some(found) if !truthy(found.get("isFound")) => {
                let name = Some(text_at(&found, "name").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| text_at(&found, "id").to_string());
                out.push(problem("error", "database-missing", format!("the {side} database {name} is not here any more: choose another"), &[("side", side), ("name", &name)]));
            }
            Some(found) if !truthy(found.get("isReachable")) => {
                let name = text_at(&found, "name").to_string();
                out.push(problem("error", "database-unreached", format!("the {side} database {name} is reached by no connection yet"), &[("side", side), ("name", &name)]));
            }
            _ => {}
        }
    }
    out.extend(crate::problem::action_problem_list(&action_resource(comparison), None));
    out
}

fn result_summary(result: &Value) -> Value {
    let mut out = Map::new();
    for key in ["id", "name", "state", "owner", "timeStart", "timeEnd", "timeKept", "count", "isClean", "error", "progress", "table", "database"] {
        if let Some(value) = result.get(key).filter(|one| !one.is_null()) {
            out.insert(key.into(), value.clone());
        }
    }
    out.insert("isKept".into(), json!(truthy(result.get("isKept"))));
    out.insert("comparisonName".into(), json!(name_shown(result.get("comparison").unwrap_or(&json!({})))));
    Value::Object(out)
}

pub fn comparison_folder(instance: &PluginInstance) -> YamlFolder {
    YamlFolder::new(instance, "comparison", COMPARISON_FORMAT, "Comparison", comparison_check, COMPARISON_HEADER)
}

fn result_store(instance: &PluginInstance) -> ResultStore {
    ResultStore::new(instance, RESULT_FORMAT, "Result")
}

/// a comparison with its databases held against what the host has now, what it lacks, its results
fn described(store: &Store, comparison: &Value, result_list: &[Value]) -> Value {
    let mut out = comparison.clone();
    if let Some(said) = comparison.get("problem") {
        out["nameShown"] = comparison.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| comparison["id"].clone());
        out["databaseFound"] = json!({});
        out["problemList"] = json!([problem("error", "unread", text_of(said), &[])]);
        out["resultLatest"] = Value::Null;
        out["resultKeptList"] = json!([]);
        return out;
    }
    let found: Vec<Value> = result_list.iter().filter(|one| one.get("owner") == comparison.get("id")).map(result_summary).collect();
    out["nameShown"] = json!(name_shown(comparison));
    let mut database = Map::new();
    for side in SIDE_LIST {
        database.insert(side.into(), resource_resolve(store, comparison.get("database").and_then(|one| one.get(side))).unwrap_or(Value::Null));
    }
    out["databaseFound"] = Value::Object(database);
    out["problemList"] = Value::Array(comparison_problem_list(store, comparison));
    out["resultLatest"] = found.iter().find(|one| !truthy(one.get("isKept"))).cloned().unwrap_or(Value::Null);
    out["resultKeptList"] = Value::Array(found.iter().filter(|one| truthy(one.get("isKept"))).cloned().collect());
    out
}

// ---------- what the mechanism asks of the plugin

/// its comparisons under it, then its results kept: (what it says of itself, nodes, edges)
pub fn compare_graph(store: &Store, instance: &PluginInstance) -> Result<(String, Vec<Value>, Vec<Value>)> {
    let path = instance.app_path();
    let folder = comparison_folder(instance);
    let result_list = result_store(instance).all();
    let kept_list: Vec<&Value> = result_list.iter().filter(|one| truthy(one.get("isKept"))).collect();
    let mut summary = count_said(folder.id_list().len() as i64, "comparison");
    if !kept_list.is_empty() {
        summary += &format!(" · {} kept", count_said(kept_list.len() as i64, "result"));
    }
    let mut node_list = Vec::new();
    let mut edge_list = Vec::new();
    for comparison in folder.all() {
        let id = text_of(&comparison["id"]);
        let node_path = format!("{path}/comparison/{id}");
        if comparison.get("problem").is_some() {
            node_list.push(json!({ "path": node_path, "parent": path, "kind": "plugin.table-compare.comparison", "label": comparison.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)), "text": "", "status": "failed" }));
            continue;
        }
        let problem_list = comparison_problem_list(store, &comparison);
        let compared = list_at(comparison.get("action").unwrap_or(&json!({})), "columnList").iter().filter(|rule| text_at(rule, "compare") != "ignore").count();
        let label = name_shown(&comparison);
        let mut node = json!({
            "path": node_path, "parent": path, "kind": "plugin.table-compare.comparison", "label": if label.is_empty() { "Not named yet".to_string() } else { label.clone() },
            "text": format!("{} compared", count_said(compared as i64, "column")),
        });
        if label.is_empty() {
            node["isUnnamed"] = json!(true);
        }
        if problem_list.iter().any(|one| text_at(one, "level") == "error") {
            node["status"] = json!("failed");
        } else if !problem_list.is_empty() {
            node["status"] = json!("warning");
        }
        node_list.push(node);
        let mut seen: Vec<String> = Vec::new();
        for side in SIDE_LIST {
            if let Some(found) = resource_resolve(store, comparison.get("database").and_then(|one| one.get(side))).filter(|found| truthy(found.get("isFound"))) {
                let found_id = text_of(&found["id"]);
                if !seen.contains(&found_id) {
                    edge_list.push(json!({ "source": node_path, "target": format!("/database/{found_id}"), "label": "reads" }));
                    seen.push(found_id);
                }
            }
        }
    }
    let result_folder = format!("{path}/result");
    node_list.push(json!({ "path": result_folder, "parent": path, "kind": "plugin.table-compare.result", "label": "Results kept", "text": count_said(kept_list.len() as i64, "result"), "isCollection": true }));
    for result in kept_list {
        let count = result.get("count").cloned().unwrap_or_else(|| json!({}));
        let differing: i64 = SET_PROBLEM_LIST.iter().map(|set| count.get(count_key_of_set(set)).and_then(Value::as_i64).unwrap_or(0)).sum();
        let mut node = json!({
            "path": format!("{result_folder}/{}", text_of(&result["id"])), "parent": result_folder, "kind": "plugin.table-compare.result",
            "label": result.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| result["id"].clone()),
            "text": if differing > 0 { format!("{} not the same", count_said(differing, "row")) } else { "every row the same".to_string() },
        });
        let state = text_at(result, "state");
        if state == "failed" {
            node["status"] = json!("failed");
        } else if differing > 0 {
            node["status"] = json!("warning");
        } else if state == "done" {
            node["status"] = json!("completed");
        }
        node_list.push(node);
    }
    Ok((summary, node_list, edge_list))
}

/// a comparison removed, with the result of its last run nobody kept; the results kept stay
pub fn comparison_remove(instance: &PluginInstance, rid: &str) -> Result<Value> {
    let out = comparison_folder(instance).remove(rid)?;
    result_store(instance).prune(rid, "");
    Ok(out)
}

pub fn comparison_item_summary(comparison: &Value) -> String {
    let table = |side: &str| comparison.get("action").and_then(|one| one.get(side)).and_then(|one| one.get("table")).map(|one| text_at(one, "logical").to_string()).unwrap_or_default();
    let (source, target) = (table("source"), table("target"));
    if source.is_empty() && target.is_empty() {
        return String::new();
    }
    format!("{} → {}", if source.is_empty() { "…" } else { &source }, if target.is_empty() { "…" } else { &target })
}

pub fn comparison_item_need(comparison: &Value) -> Vec<Value> {
    let mut seen: Vec<String> = Vec::new();
    let mut out = Vec::new();
    for side in SIDE_LIST {
        if let Some(reference) = comparison.get("database").and_then(|one| one.get(side)).filter(|one| truthy(Some(one))) {
            let id = text_at(reference, "id").to_string();
            if !seen.contains(&id) {
                seen.push(id);
                out.push(reference.clone());
            }
        }
    }
    out
}

pub fn compare_rename(instance: &PluginInstance, part_list: &[String], name: &str) -> Result<()> {
    match part_list {
        [kind, id] if kind == "comparison" => comparison_folder(instance).update(id, &json!({ "name": name })).map(|_| ()),
        [kind, id] if kind == "result" => result_store(instance).update(id, &[("name", json!(name))]).map(|_| ()),
        _ => Err(invalid("nothing there can be renamed")),
    }
}

// ---------- a run

/// the comparison compiled: (its spec, the problems the resolver said, what the translation left out)
fn compare_spec(store: &Store, comparison: &Value) -> Result<(Value, Vec<Value>, Vec<String>)> {
    if let Some(blocking) = comparison_problem_list(store, comparison)
        .into_iter()
        .find(|one| text_at(one, "level") == "error" && (text_at(one, "code").starts_with("database-") || text_at(one, "code").starts_with("table-none")))
    {
        return Err(invalid(format!("the comparison cannot be run: {}", text_at(&blocking, "message"))));
    }
    let action = action_resource(comparison);
    let database_ref = |side: &str| comparison.get("database").and_then(|one| one.get(side)).cloned();
    let mut database = Map::new();
    for side in SIDE_LIST {
        database.insert(side.into(), resource_resolve(store, database_ref(side).as_ref()).unwrap_or(Value::Null));
    }
    let mut table_list: Vec<Value> = Vec::new();
    let mut choice_list: Vec<Value> = Vec::new();
    let mut table_id: Vec<((String, String), String)> = Vec::new();
    for side in SIDE_LIST {
        let said = action.get(side).cloned().unwrap_or_else(|| json!({}));
        let mut all = vec![said.get("table").cloned().unwrap_or(Value::Null)];
        all.extend(list_at(&said, "referredList").iter().cloned());
        for table in all.iter().filter(|one| one.is_object()) {
            let logical = text_at(table, "logical").to_string();
            if table_id.iter().any(|((s, l), _)| s == side && *l == logical) {
                continue;
            }
            let mut definition = crate::check_import::definition_of(table);
            // what a table written by hand does not say of how it is read, taken from the database as read
            let read = if TABLE_FILL_KEY_LIST.iter().any(|key| !truthy(definition.get(*key))) { database_table(store, database_ref(side).as_ref(), &logical) } else { None };
            for key in TABLE_FILL_KEY_LIST {
                if !truthy(definition.get(key)) {
                    if let Some(value) = read.as_ref().and_then(|one| one.get(key)).filter(|one| truthy(Some(one))) {
                        definition[key] = value.clone();
                    }
                }
            }
            let made = dmt_core::plan::table::table_new(side, &definition, Some(&json!({ "kind": "new" })), "", "")?;
            table_id.push(((side.to_string(), logical), text_of(&made["id"])));
            table_list.push(made);
        }
        for choice in list_at(&said, "choiceList") {
            let mut one = choice.clone();
            one["param"] = json!(side);
            choice_list.push(one);
        }
    }
    let mut note_list: Vec<String> = Vec::new();
    let Some(mut tool_action) = crate::check_import::action_translate(&action, table_id.clone(), &mut note_list) else {
        return Err(invalid(format!("the comparison cannot be run: {}", note_list.last().cloned().unwrap_or_else(|| "its tables are not chosen".into()))));
    };
    tool_action["name"] = json!(name_shown(comparison));
    if tool_action.get("identify").map(|one| text_at(one, "by")) == Some("expression") {
        return Err(invalid("the comparison cannot be run: a table comparison finds a row by its id or by a key of columns; an expression of pairs of columns is the migration check's alone for now"));
    }
    let param_list: Vec<Value> = SIDE_LIST.iter().map(|side| json!({ "id": side, "type": "database", "database": database[*side]["id"], "label": database[*side]["name"] })).collect();
    let (mut spec, _param, _option, problem_list) = dmt_check_tool::run::spec_of_anonymous(store, &json!({ "paramList": param_list, "tableList": table_list, "choiceList": choice_list, "action": tool_action }))?;
    for (side, read_key) in [("source", "readSource"), ("target", "readTarget")] {
        let table = spec[side]["table"].clone();
        if !truthy(table.get("primaryId")) {
            return Err(invalid(format!(
                "the comparison cannot be run: the {side} table {} says no primary id, and its database was not read to say it (read the table on the page of its database)",
                text_at(&table, "logical")
            )));
        }
        // the primary name of a row is read with it, compared or not: what a person knows a row by
        let Some(name) = table.get("primaryName").filter(|one| truthy(Some(one))).map(text_of) else { continue };
        let own_id = table_id.iter().find(|((s, l), _)| s == side && l == text_at(&table, "logical")).map(|(_, id)| id.clone()).unwrap_or_default();
        let column_of = table_list
            .iter()
            .find(|one| text_at(one, "id") == own_id)
            .and_then(|one| list_at(one, "versionList").last().cloned())
            .and_then(|version| list_at(&version["definition"], "columnList").iter().find(|column| text_at(column, "logical") == name).cloned());
        let is_readable = column_of.as_ref().is_some_and(|column| column.get("isValidForRead") != Some(&json!(false)));
        if is_readable && !list_at(&spec, read_key).iter().any(|one| text_at(one, "logical") == name) {
            if let Some(list) = spec.get_mut(read_key).and_then(Value::as_array_mut) {
                list.push(json!({ "logical": name, "isLookup": false }));
            }
        }
    }
    Ok((spec, problem_list, note_list))
}

/// what a result keeps of the spec it ran: how rows were found, the columns compared and left out
fn spec_said(spec: &Value) -> Value {
    let identify = &spec["identify"];
    let mut identify_said = json!({ "by": identify["by"] });
    if text_at(identify, "by") == "key" {
        identify_said["columnList"] = Value::Array(
            list_at(identify, "columnList")
                .iter()
                .map(|one| Value::Object(["source", "target"].iter().filter_map(|key| one.get(*key).filter(|value| truthy(Some(value))).map(|value| (key.to_string(), value.clone()))).collect()))
                .collect(),
        );
    }
    let mut out = json!({
        "identify": identify_said, "filterText": spec.get("filterText").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
        "targetFilterText": spec.get("targetFilterText").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
    });
    if let Some(text) = spec.get("rowSetText").filter(|one| truthy(Some(one))) {
        out["rowSetText"] = text.clone();
    }
    out["columnList"] = Value::Array(
        list_at(spec, "columnList")
            .iter()
            .map(|column| Value::Object(["id", "source", "target", "compare", "judge", "label"].iter().filter_map(|key| column.get(*key).filter(|value| !value.is_null()).map(|value| (key.to_string(), value.clone()))).collect()))
            .collect(),
    );
    out["leftOutList"] = json!(list_at(spec, "leftOutList"));
    out["noteList"] = json!(list_at(spec, "noteList"));
    out["readSource"] = Value::Array(list_at(spec, "readSource").iter().map(|one| one["logical"].clone()).collect());
    out["readTarget"] = Value::Array(list_at(spec, "readTarget").iter().map(|one| one["logical"].clone()).collect());
    out
}

fn read_column_of(said: &Value) -> ReadColumn {
    ReadColumn { logical: text_at(said, "logical").to_string(), is_lookup: truthy(said.get("isLookup")), is_name_wanted: truthy(said.get("isNameWanted")) }
}

/// the key of a source row, as it is looked for among the keys of the target; None when it has none
fn source_key(spec: &Value, row: &Map<String, Value>) -> Option<String> {
    let mut value_list = Vec::new();
    for one in list_at(&spec["identify"], "columnList") {
        let column = text_at(one, "source");
        let value = dmt_check::action::steps_apply(row.get(column).cloned().unwrap_or(Value::Null), list_at(one, "stepList"), row, column, "source").ok()?;
        value_list.push(value);
    }
    dmt_check::action::key_text_of(&value_list.iter().collect::<Vec<_>>())
}

fn count_add(total: &mut Map<String, Value>, more: Option<&Value>) {
    for (key, value) in more.and_then(Value::as_object).into_iter().flatten() {
        if let Some(number) = value.as_i64().filter(|_| !value.is_boolean()) {
            let before = total.get(key).and_then(Value::as_i64).unwrap_or(0);
            total.insert(key.clone(), json!(before + number));
        }
    }
}

fn count_said_of(count: &Map<String, Value>) -> Value {
    let mut out = count.clone();
    if let Some(missing) = out.shift_remove("missing") {
        out.insert("sourceOnly".into(), missing);
    }
    Value::Object(out)
}

/// the run itself: every batch of the source judged, then the rows of the target nobody found
fn compare_work(store: &Store, comparison: &Value, spec: &Value, job: &mut Job) -> Result<Map<String, Value>> {
    let action = dmt_check_tool::spec::action_spec_of(spec, 1);
    let table = dmt_check_tool::spec::table_set_of(spec);
    let is_by_key = text_at(&spec["identify"], "by") == "key";
    let stop = Stop::new();
    let source_recorder = Recorder::new(&table.source.logical, &table.source.primary_id, &action.read_source);
    let target_recorder = Recorder::new(&table.target.logical, &table.target.primary_id, &action.read_target);
    let source = database_driver(store, comparison.get("database").and_then(|one| one.get("source")), &stop)?.record(source_recorder.clone());
    let target = database_driver(store, comparison.get("database").and_then(|one| one.get("target")), &stop)?.record(target_recorder.clone());
    let mut count: Map<String, Value> = dmt_check_tool::receipt::count_empty().as_object().cloned().unwrap_or_default();
    for key in ["sourceOnly", "targetOnly", "targetRead", "targetFiltered"] {
        count.insert(key.into(), json!(0));
    }
    let mut column_diff: Vec<(String, i64)> = Vec::new();
    let mut seen_source: HashSet<Option<String>> = HashSet::new();
    let driver_failed = |error: dmt_driver::DriverError| dmt_base::error::Error::new(-1, error.message);
    job.progress(json!({ "text": "cutting the source table into batches" }), true);
    let cut = dmt_check::action::source_cut(&action, &source, &table.source, &stop).map_err(driver_failed)?;
    let row_count = cut.row_count;
    let batch_list = dmt_check_tool::exec::batch_list_of(&cut.batch_list);
    let mut index = dmt_check::action::TargetIndex::None;
    let mut key_index = Value::Null;
    if dmt_check_tool::spec::identify_reads_target(spec) {
        index = dmt_check::action::target_index_build(&action, &target, &table.target, &stop).map_err(driver_failed)?;
        let said = dmt_check_tool::exec::index_file_of(&index);
        key_index = json!({ "rowCount": said.get("rowCount"), "emptyCount": said.get("emptyCount"), "duplicateCount": said.get("duplicateCount") });
    }
    source_recorder.take();
    target_recorder.take();
    let total = batch_list.len();
    for (number, batch) in batch_list.iter().enumerate() {
        job.cancel_check()?;
        let (result, outcome_list) = match dmt_check_tool::exec::batch_execute(&action, &table, batch, &source, &target, &index, 500, &stop, None) {
            Ok(found) => found,
            Err(dmt_check::action::BatchError::Driver(error)) => return Err(driver_failed(error)),
            Err(dmt_check::action::BatchError::Other(message)) => return Err(dmt_base::error::Error::new(-1, message)),
            Err(dmt_check::action::BatchError::Stopped) => return Err(invalid(crate::plugin::CANCELLED)),
        };
        let source_by = source_recorder.take();
        let target_by = target_recorder.take();
        for (rid, row) in &source_by {
            seen_source.insert(if is_by_key { source_key(spec, row) } else { Some(rid.clone()) });
        }
        let row_of = |by: &[(String, Map<String, Value>)], id: &str| by.iter().find(|(one, _)| one == id).map(|(_, row)| Value::Object(row.clone())).unwrap_or(Value::Null);
        for one in outcome_list {
            let outcome = text_at(&one, "outcome").to_string();
            let target_id = one.get("targetId").filter(|said| truthy(Some(said))).map(py_str).unwrap_or_else(|| if is_by_key || outcome == "missing" { String::new() } else { py_str(&one["id"]) }).to_lowercase();
            let mut line = one.as_object().cloned().unwrap_or_default();
            line.insert("source".into(), row_of(&source_by, &py_str(&one["id"]).to_lowercase()));
            if !target_id.is_empty() && ["same", "different", "failed"].contains(&outcome.as_str()) {
                line.insert("targetId".into(), json!(target_id));
                line.insert("target".into(), row_of(&target_by, &target_id));
            }
            line.shift_remove("outcome");
            let line: Map<String, Value> = line.into_iter().filter(|(_, value)| !value.is_null()).collect();
            job.row_set(set_of_outcome(&outcome))?.append(&Value::Object(line))?;
        }
        count_add(&mut count, result.get("count"));
        for (column, number) in result.get("columnDiff").and_then(Value::as_object).into_iter().flatten() {
            let number = number.as_i64().unwrap_or(0);
            match column_diff.iter_mut().find(|(one, _)| one == column) {
                Some(found) => found.1 += number,
                None => column_diff.push((column.clone(), number)),
            }
        }
        job.progress(json!({ "text": "comparing rows", "done": number + 1, "total": total, "count": count_said_of(&count) }), false);
    }
    let missing = count.shift_remove("missing").unwrap_or(json!(0));
    count.insert("sourceOnly".into(), missing);
    if !truthy(spec.get("rowSet")) {
        target_only(spec, &target, is_by_key, &seen_source, &mut count, job)?;
    }
    column_diff.sort_by_key(|(_, number)| -number);
    let mut out = Map::new();
    out.insert("count".into(), count_said_of(&count));
    out.insert("rowCount".into(), json!(row_count));
    out.insert("columnDiffList".into(), Value::Array(column_diff.into_iter().map(|(column, number)| json!({ "column": column, "count": number })).collect()));
    if !key_index.is_null() {
        out.insert("keyIndex".into(), key_index);
    }
    let is_clean = !["different", "sourceOnly", "targetOnly", "ambiguous", "failed"].iter().any(|key| count.get(*key).and_then(Value::as_i64).unwrap_or(0) != 0);
    out.insert("isClean".into(), json!(is_clean));
    Ok(out)
}

/// the rows of the target, read whole in the order of their ids: those its conditions keep that no source row read is
/// the row of go into the set target-only
fn target_only(spec: &Value, target: &dmt_driver::webapi::Driver, is_by_key: bool, seen_source: &HashSet<Option<String>>, count: &mut Map<String, Value>, job: &mut Job) -> Result<()> {
    let table_said = &spec["target"]["table"];
    let primary = text_at(table_said, "primaryId").to_string();
    let table = TableRef { logical: text_at(table_said, "logical").to_string(), entity_set: text_at(table_said, "entitySet").to_string(), primary_id: primary.clone() };
    let key_list: Vec<Value> = if is_by_key { list_at(&spec["identify"], "columnList").to_vec() } else { Vec::new() };
    let mut read: Vec<ReadColumn> = list_at(spec, "readTarget").iter().map(read_column_of).collect();
    for one in &key_list {
        let logical = text_at(one, "target");
        if !read.iter().any(|column| column.logical == logical) {
            read.push(ReadColumn { logical: logical.to_string(), is_lookup: truthy(one.get("isTargetLookup")), is_name_wanted: false });
        }
    }
    let type_by: std::collections::HashMap<String, String> = spec.get("targetFilterTypeByColumn").and_then(Value::as_object).into_iter().flatten().map(|(key, value)| (key.clone(), text_of(value))).collect();
    let filter = spec.get("targetFilter").cloned().unwrap_or(Value::Null);
    let reader = target.worker().map_err(|error| dmt_base::error::Error::new(-1, error.message))?;
    let bump = |count: &mut Map<String, Value>, key: &str| {
        let before = count.get(key).and_then(Value::as_i64).unwrap_or(0);
        count.insert(key.into(), json!(before + 1));
    };
    let mut after: Option<String> = None;
    loop {
        job.cancel_check()?;
        let page = reader.row_page(&table, &read, after.as_deref(), dmt_check::action::SCAN_PAGE_SIZE, None, None).map_err(|error| dmt_base::error::Error::new(-1, error.message))?;
        for row in &page {
            bump(count, "targetRead");
            let rid = row.get(&primary).map(py_str).unwrap_or_default().to_lowercase();
            let is_kept = filter.is_null() || dmt_etl::filter::filter_eval(&filter, row, &type_by).unwrap_or(false);
            if !is_kept {
                bump(count, "targetFiltered");
                continue;
            }
            if is_by_key {
                let value_list: Vec<Value> = key_list.iter().map(|one| row.get(text_at(one, "target")).cloned().unwrap_or(Value::Null)).collect();
                let key = dmt_check::action::key_text_of(&value_list.iter().collect::<Vec<_>>());
                if key.is_some() && seen_source.contains(&key) {
                    continue;
                }
                let mut line = json!({ "id": rid, "target": row });
                match key {
                    Some(key) => line["key"] = json!(dmt_check::action::key_shown(&key)),
                    None => line["reason"] = json!(REASON_KEY_EMPTY),
                }
                job.row_set("target-only")?.append(&line)?;
            } else if !seen_source.contains(&Some(rid.clone())) {
                job.row_set("target-only")?.append(&json!({ "id": rid, "target": row }))?;
            } else {
                continue;
            }
            bump(count, "targetOnly");
        }
        job.progress(json!({ "text": "reading the target table", "done": count.get("targetRead").cloned().unwrap_or(json!(0)), "count": count_said_of(count) }), false);
        if page.len() < dmt_check::action::SCAN_PAGE_SIZE {
            return Ok(());
        }
        after = page.last().and_then(|row| row.get(&primary)).map(py_str);
    }
}

/// a run begun: the comparison frozen into a result, its rows judged beside the call
fn compare_run(store: &Store, instance: &PluginInstance, comparison: &Value, owner: &str, is_wait: bool) -> Result<Value> {
    if let Some(said) = comparison.get("problem") {
        return Err(invalid(format!("{}: put its file right first", text_of(said))));
    }
    let (spec, problem_list, note_list) = compare_spec(store, comparison).map_err(|error| {
        if error.message.starts_with("the comparison cannot be run") { invalid(error.message) } else { invalid(format!("the comparison cannot be run: {}", error.message)) }
    })?;
    let mut database = Map::new();
    let mut table = Map::new();
    for side in SIDE_LIST {
        let found = resource_resolve(store, comparison.get("database").and_then(|one| one.get(side))).unwrap_or(Value::Null);
        database.insert(side.into(), json!({ "type": "database", "id": found["id"], "name": found["name"] }));
        let said = &spec[side]["table"];
        let mut one = json!({ "logical": said["logical"], "name": said.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")), "primaryId": said["primaryId"] });
        if let Some(name) = said.get("primaryName").filter(|one| truthy(Some(one))) {
            one["primaryName"] = name.clone();
        }
        table.insert(side.into(), one);
    }
    let mut frozen = Map::new();
    for key in ["name", "description", "database", "action"] {
        if let Some(value) = comparison.get(key).filter(|one| !one.is_null()) {
            frozen.insert(key.into(), value.clone());
        }
    }
    let mut body = Map::new();
    let name = Some(name_shown(comparison)).filter(|one| !one.is_empty()).unwrap_or_else(|| "Comparison".into());
    for (key, value) in [
        ("owner", json!(owner)),
        ("name", json!(name)),
        ("comparison", Value::Object(frozen)),
        ("database", Value::Object(database)),
        ("table", Value::Object(table)),
        ("spec", spec_said(&spec)),
        ("problemList", Value::Array(problem_list.into_iter().filter(|one| text_at(one, "level") != "error").collect())),
        ("noteList", json!(note_list)),
        ("count", json!({})),
    ] {
        body.insert(key.into(), value);
    }
    let mut results = result_store(instance);
    let result = results.create(body)?;
    let rid = text_of(&result["id"]);
    if !owner.is_empty() {
        results.prune(owner, &rid);
    }
    let (root, comparison, spec) = (store.project.root.clone(), comparison.clone(), spec);
    let work = Box::new(move |job: &mut Job| -> Result<Map<String, Value>> {
        let store = Store::open(dmt_core::project::Project::open(&root)?)?;
        compare_work(&store, &comparison, &spec, job)
    });
    results.job_start(&rid, work, is_wait)
}

// ---------- the apis

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn instance_of(store: &Store, param: &Value) -> Result<PluginInstance> {
    instance_get(&store.project, &text_param(param, "host")?, &text_param(param, "instance")?, PLUGIN_ID)
}

/// the databases of a comparison as they are written: each a reference (the id, the name it has now)
fn database_patch(store: &Store, said: &Value) -> Result<Map<String, Value>> {
    if !said.is_object() {
        return Err(invalid("the databases of a comparison are { source?, target? }"));
    }
    let mut out = Map::new();
    for side in SIDE_LIST {
        if let Some(reference) = ref_check(said.get(side), &format!("the {side} database"))? {
            out.insert(side.into(), resource_ref(store, "database", text_at(&reference, "id"))?);
        }
    }
    Ok(out)
}

macro_rules! entry {
    ($name:expr, $description:expr, $is_project:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: $is_project, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("plugin/table-compare/home", "what an instance of the plugin Table comparison holds: its comparisons (each with its databases held against what is here, and what it lacks), its results, and the databases a table can be read from", true, [need("host"), need("instance")], api_home),
        entry!("plugin/table-compare/get", "one comparison, with its databases held against what is here, what it still lacks (problemList) and its results", true, [need("host"), need("instance"), need("id")], api_get),
        entry!("plugin/table-compare/create", "a comparison made at once: an id of its own, a name of its own when none is given; data: { database?, action? } (an action of the format dmt.check-input/1: a row comparison written elsewhere is taken in as it is, the option set mappings it names copied into it)", true, [need("host"), need("instance"), may("name"), may("data")], api_create),
        entry!("plugin/table-compare/update", "keys of a comparison replaced: name, description, database ({ source?, target? }: each written as a reference, null takes one away), action (its keys replaced one by one, null takes one away: source, target, filter, targetFilter, identify, columnList, batchSize). What it becomes is put in the form of the format, and refused whole when the format does not say it", true, [need("host"), need("instance"), need("id"), need("patch")], api_update),
        entry!("plugin/table-compare/duplicate", "a copy of a comparison under an id of its own", true, [need("host"), need("instance"), need("id"), may("name")], api_duplicate),
        entry!("plugin/table-compare/remove", "a comparison removed, with the result of its last run nobody kept; the results kept stay: each holds the comparison as it was", true, [need("host"), need("instance"), need("id")], api_remove),
        entry!("plugin/table-compare/table/search", "the tables of a database of the host whose names hold the words typed: an autocomplete", true, [need("host"), need("instance"), need("database"), may("text"), may("limit")], api_table_search),
        entry!("plugin/table-compare/table/take", "one table of a database of the host with its columns and the option sets they use, as a side of a comparison keeps it: copied once, saying where it came from and following none of it", true, [need("host"), need("instance"), need("database"), need("table"), may("isLive")], api_table_take),
        entry!("plugin/table-compare/table/referred", "a table a lookup refers to, for the columns of its records", true, [need("host"), need("instance"), need("database"), need("table")], api_table_referred),
        entry!("plugin/table-compare/rule/propose", "the column rules of two tables proposed from their columns: what the Migration check proposes, in the form of the format", false, [need("source"), need("target"), may("host"), may("instance")], api_rule_propose),
        entry!("plugin/table-compare/format", "the lists of the format an action of a comparison is written in: the types of a column", false, [may("host"), may("instance")], api_format),
        entry!("plugin/table-compare/spec", "a comparison compiled, nothing run: how its rows are found, the columns compared and those left out with why, what the resolver says; refused in words when it cannot run", true, [need("host"), need("instance"), may("id"), may("comparison")], api_spec),
        entry!("plugin/table-compare/run", "a comparison run on its two databases: the comparison kept (id), or one given (comparison, with id naming the one it is a draft of). Answers its result, running: read it again (plugin/table-compare/result/get) until its state is done, failed or cancelled; isWait: answered when it is over. The result of the run before of the same comparison that nobody kept is replaced", true, [need("host"), need("instance"), may("id"), may("comparison"), may("isWait")], api_run),
        entry!("plugin/table-compare/result/list", "the results of an instance, the latest first: of one comparison (owner) or of all; isKept: those a person kept alone", true, [need("host"), need("instance"), may("owner"), may("isKept")], api_result_list),
        entry!("plugin/table-compare/result/get", "one result: the comparison as it was when it ran, the two databases and tables, how rows were found and columns compared, its state, its counts", true, [need("host"), need("instance"), need("id")], api_result_get),
        entry!("plugin/table-compare/result/rows", "rows of one set of a result (same, different, source-only, target-only, ambiguous, failed), a page of them: { set, rowList, offset, total }", true, [need("host"), need("instance"), need("id"), may("set"), may("offset"), may("limit")], api_result_rows),
        entry!("plugin/table-compare/result/keep", "a result kept under a name: it stays, with the comparison as it was, until a person removes it", true, [need("host"), need("instance"), need("id"), may("name")], api_result_keep),
        entry!("plugin/table-compare/result/remove", "a result removed: its rows and what it froze", true, [need("host"), need("instance"), need("id")], api_result_remove),
        entry!("plugin/table-compare/result/cancel", "a running result stopped: what it found so far stays", true, [need("host"), need("instance"), need("id")], api_result_cancel),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_home(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let result_list = result_store(&instance).all();
    let comparison_list: Vec<Value> = comparison_folder(&instance).all().iter().map(|one| described(&store, one, &result_list)).collect();
    Ok(json!({
        "instance": instance.describe(), "comparisonList": comparison_list, "resultList": result_list.iter().map(result_summary).collect::<Vec<_>>(),
        "databaseList": resource_list(&store, "database")?, "setList": SET_LIST,
    }))
}

fn api_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let found = comparison_folder(&instance).get(&text_param(param, "id")?)?;
    Ok(described(&store, &found, &result_store(&instance).all()))
}

fn api_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let data = param_of(param, "data").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let mut body: Map<String, Value> = data.as_object().into_iter().flatten().filter(|(key, _)| ["description", "database", "action"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
    if let Some(said) = body.get("database").filter(|one| truthy(Some(one))).cloned() {
        body.insert("database".into(), Value::Object(database_patch(&store, &said)?));
    }
    let (action, _copied) = mapping_localize(&store, action_check(body.get("action"))?);
    body.insert("action".into(), action);
    let made = comparison_folder(&instance).create(&Value::Object(body), &text_param(param, "name")?)?;
    Ok(described(&store, &made, &result_store(&instance).all()))
}

fn api_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let id = text_param(param, "id")?;
    let mut folder = comparison_folder(&instance);
    let current = folder.get(&id)?;
    if let Some(said) = current.get("problem") {
        return Err(invalid(format!("{}: put its file right, or remove it", text_of(said))));
    }
    let Some(patch) = param_of(param, "patch").and_then(Value::as_object) else { return Err(invalid("a change is a mapping of keys")) };
    let mut out = Map::new();
    for key in ["name", "description"] {
        if let Some(value) = patch.get(key) {
            out.insert(key.into(), value.clone());
        }
    }
    if let Some(said) = patch.get("database") {
        let said = if said.is_null() { json!({}) } else { said.clone() };
        let mut database = current.get("database").and_then(Value::as_object).cloned().unwrap_or_default();
        let written = database_patch(&store, &said)?;
        for side in SIDE_LIST {
            if said.get(side).is_some() {
                database.shift_remove(side);
                if let Some(one) = written.get(side) {
                    database.insert(side.into(), one.clone());
                }
            }
        }
        out.insert("database".into(), Value::Object(database));
    }
    let mut copied = Vec::new();
    if let Some(said) = patch.get("action") {
        let Some(said) = said.as_object() else { return Err(invalid("a change of what is compared is a mapping of its keys")) };
        let mut action = current.get("action").and_then(Value::as_object).cloned().unwrap_or_default();
        for (key, value) in said {
            if value.is_null() {
                action.shift_remove(key);
            } else {
                action.insert(key.clone(), value.clone());
            }
        }
        let (localized, names) = mapping_localize(&store, action_check(Some(&Value::Object(action)))?);
        out.insert("action".into(), localized);
        copied = names;
    }
    let written = folder.update(&id, &Value::Object(out))?;
    let mut answer = described(&store, &written, &result_store(&instance).all());
    answer["mappingCopiedList"] = json!(copied);
    Ok(answer)
}

fn api_duplicate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let made = comparison_folder(&instance).duplicate(&text_param(param, "id")?, &text_param(param, "name")?)?;
    Ok(described(&store, &made, &result_store(&instance).all()))
}

fn api_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    comparison_remove(&instance_of(&store, param)?, &text_param(param, "id")?)
}

fn database_id(store: &Store, param: &Value) -> Result<String> {
    host_checked(&store.project, &text_param(param, "host")?)?;
    Ok(text_of(&resource_ref(store, "database", &text_param(param, "database")?)?["id"]))
}

fn api_table_search(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let database = database_id(&store, param)?;
    crate::table::table_search(&store, &database, &text_param(param, "text")?, param_of(param, "limit"))
}

fn api_table_take(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let database = database_id(&store, param)?;
    crate::table::side_take(&store, &database, &text_param(param, "table")?, truthy(param_of(param, "isLive")))
}

fn api_table_referred(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let database = database_id(&store, param)?;
    crate::table::table_referred(&store, &database, &text_param(param, "table")?)
}

fn api_rule_propose(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::rule_propose(param_of(param, "source").unwrap_or(&Value::Null), param_of(param, "target").unwrap_or(&Value::Null), None)
}

fn api_format(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "format": FORMAT, "columnTypeList": COLUMN_TYPE_LIST, "setList": SET_LIST }))
}

/// the comparison a call works on: the one given as it is being written (put in its form), else the one kept
fn comparison_of(store: &Store, instance: &PluginInstance, param: &Value) -> Result<Value> {
    let id = param_of(param, "id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if let Some(given) = param_of(param, "comparison").filter(|one| !one.is_null()) {
        let Some(map) = given.as_object() else { return Err(invalid("a comparison is a mapping of its keys")) };
        let mut said = map.clone();
        said.insert("id".into(), json!(if id.is_empty() { "draft".to_string() } else { id }));
        return comparison_check(store, &Value::Object(said));
    }
    if id.is_empty() {
        return Err(invalid("name a comparison (id), or give one (comparison)"));
    }
    comparison_folder(instance).get(&id)
}

fn api_spec(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let comparison = comparison_of(&store, &instance, param)?;
    let (spec, problem_list, note_list) = compare_spec(&store, &comparison)?;
    Ok(json!({ "spec": spec_said(&spec), "problemList": problem_list, "noteList": note_list }))
}

fn api_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let comparison = comparison_of(&store, &instance, param)?;
    let owner = param_of(param, "id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    compare_run(&store, &instance, &comparison, &owner, truthy(param_of(param, "isWait")))
}

fn api_result_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let owner = param_of(param, "owner").filter(|one| !one.is_null()).map(text_of);
    let is_kept = param_of(param, "isKept").filter(|one| !one.is_null()).map(|one| truthy(Some(one)));
    let found: Vec<Value> = result_store(&instance)
        .all()
        .iter()
        .filter(|one| owner.as_ref().is_none_or(|owner| one.get("owner").map(text_of).as_deref() == Some(owner.as_str())) && is_kept.is_none_or(|kept| truthy(one.get("isKept")) == kept))
        .map(result_summary)
        .collect();
    Ok(json!({ "resultList": found }))
}

fn api_result_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).get(&text_param(param, "id")?)
}

fn api_result_rows(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let results = result_store(&instance_of(&store, param)?);
    let set = param_of(param, "set").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "different".into());
    if !SET_LIST.contains(&set.as_str()) {
        return Err(invalid(format!("the rows of a result are of one of {}", SET_LIST.join(", "))));
    }
    let id = text_param(param, "id")?;
    let result = results.get(&id)?;
    let row_set = results.row_set(&id, &set)?;
    let is_running = text_at(&result, "state") == "running";
    let counted = result.get("count").and_then(|one| one.get(count_key_of_set(&set)));
    let total = match counted {
        Some(number) if !is_running => number.as_i64().unwrap_or(0),
        _ => row_set.count_read() as i64,
    };
    let number = |name: &str, default: i64| param_of(param, name).and_then(|one| one.as_i64().or_else(|| one.as_str().and_then(|text| text.parse().ok()))).unwrap_or(default);
    let offset = number("offset", 0);
    Ok(json!({ "set": set, "rowList": row_set.page(offset, number("limit", 100)), "offset": offset.max(0), "total": total }))
}

fn api_result_keep(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).keep(&text_param(param, "id")?, &text_param(param, "name")?)
}

fn api_result_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).remove(&text_param(param, "id")?)
}

fn api_result_cancel(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).job_cancel(&text_param(param, "id")?)
}
