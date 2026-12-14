//! How a migration plan runs (`dmt/mig/mig_compile.py`, doc/dmt_core_mig_plan.md#how-it-runs): its table maps,
//! resolved against the tables of the plan (`resolve.rs` MapResolver), compiled into operator nodes and actions
//! with dependencies. **Computed whenever the plan is read, never kept**: what a person writes is the plan, and
//! what an execution runs is this, frozen with it.
//!
//! ```text
//! tableList    [{ key, source, target, match, write, rank, columnCount, fixupCount, leftCount }]
//! table        { key: a map compiled: its two tables, how a row is found, every column with its target, type,
//!                steps, lookup, phase (main, or fixup: written after) }
//! operatorList [{ id, kind, ... }]                read / convert / write / idmap / associate
//! actionList   [{ id, kind, label, group, dependsOn, operatorList, param, isPerRun? }]
//! groupList    [{ id, kind, label, table?, actionIdList, dependsOn }]
//! ```
//!
//! What cannot be compiled is a problem of the plan (problem(level, where, message)), never an error.

use std::collections::{HashMap, HashSet};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::plan::choice::python_equal;
use dmt_core::plan::table::python_list;
use dmt_core::resource::Store;
use dmt_core::schema::{SchemaIndex, is_lookup_type};
use dmt_etl::op::step_check;

pub const OPTION_KEY_LIST: [&str; 7] = ["rangeCount", "pageSize", "maxConcurrency", "retryMax", "abnormal", "stateSeparate", "bypassPlugin"];
const STATE_COLUMN_LIST: [&str; 2] = ["statecode", "statuscode"];
const PLACE_LIST: [&str; 2] = ["before", "after"];
const OP_DESCRIPTIVE: [&str; 1] = ["text"];

pub type Problem<'p> = dyn FnMut(&str, &str, &str) + 'p;

fn option_default() -> Map<String, Value> {
    let value = json!({
        "rangeCount": 16, "pageSize": 500, "maxConcurrency": 8, "retryMax": 3,
        "abnormal": { "failRate": 0.05, "conflictRate": 0.5, "minCount": 50 },
        "stateSeparate": true, "bypassPlugin": false,
    });
    value.as_object().cloned().unwrap_or_default()
}

/// the options of a plan: the defaults, the config of the workspace (migPlan.*), what the plan says
pub fn option_resolve(store: &Store, option: Option<&Value>) -> Result<Value> {
    let mut out = option_default();
    let mut project = store.project.clone();
    match dmt_core::app_config::AppConfig::open(&mut project).and_then(|config| config.get()) {
        Ok(config) => {
            for key in ["rangeCount", "pageSize", "maxConcurrency"] {
                if let Some(value) = config.get("value").and_then(|value| value.get(format!("migPlan.{key}"))) {
                    out.insert(key.into(), value.clone());
                }
            }
        }
        Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
        Err(_) => {}
    }
    for (key, value) in option.and_then(Value::as_object).into_iter().flatten() {
        if !OPTION_KEY_LIST.contains(&key.as_str()) {
            let mut sorted = OPTION_KEY_LIST.to_vec();
            sorted.sort();
            return Err(invalid(format!("a migration plan has no option {key}: {}", python_list(&sorted))));
        }
        if value.is_null() || value.as_str() == Some("") {
            continue;
        }
        match (out.get(key).and_then(Value::as_object).cloned(), value.as_object()) {
            (Some(mut now), Some(said)) => {
                for (one, each) in said {
                    now.insert(one.clone(), each.clone());
                }
                out.insert(key.clone(), Value::Object(now));
            }
            _ => {
                out.insert(key.clone(), value.clone());
            }
        }
    }
    Ok(Value::Object(out))
}

/// the manual steps of a plan as they may be written: [{ id, label, text, place: before | after }]
pub fn manual_check(manual_list: Option<&Value>) -> Result<Vec<Value>> {
    let mut out: Vec<Value> = Vec::new();
    for (index, one) in manual_list.and_then(Value::as_array).into_iter().flatten().enumerate() {
        if !one.is_object() {
            return Err(invalid("a manual step is { id?, label, text, place: before | after }"));
        }
        let place = one.get("place").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("before"));
        if !place.as_str().is_some_and(|text| PLACE_LIST.contains(&text)) {
            return Err(invalid(format!("the place of a manual step is one of {}", python_list(&PLACE_LIST))));
        }
        let text_or = |key: &str, default: String| one.get(key).filter(|value| truthy(Some(value))).map(py_str).unwrap_or(default);
        out.push(json!({ "id": text_or("id", format!("step-{}", index + 1)), "label": text_or("label", "A step done by hand".into()), "text": text_or("text", String::new()), "place": place }));
    }
    let id_set: HashSet<String> = out.iter().map(|one| text_of(&one["id"])).collect();
    if id_set.len() != out.len() {
        return Err(invalid("two manual steps have one id"));
    }
    Ok(out)
}

/// the power of two from 1 to 256 nearest below a count of ranges
pub fn range_count_fit(count: &Value) -> i64 {
    let said = match count {
        Value::Number(number) => number.as_i64().or_else(|| number.as_f64().map(|one| one.trunc() as i64)).unwrap_or(1),
        Value::Bool(flag) => i64::from(*flag),
        Value::String(text) => text.trim().parse::<i64>().unwrap_or(1),
        _ => 1,
    };
    let said = if truthy(Some(count)) { said } else { 1 };
    let count = said.clamp(1, 256);
    let mut fit = 1;
    while fit * 2 <= count {
        fit *= 2;
    }
    fit
}

/// count + 1 bounds dividing every id into count ranges, varying the first two digits of the last group of a
/// guid (what the order of ids reads first); None stands for no bound
pub fn guid_partition_bound_list(count: i64) -> Vec<Value> {
    if count <= 1 {
        return vec![Value::Null, Value::Null];
    }
    let step = 256 / count;
    let mut out = vec![Value::Null];
    for index in 1..count {
        let value = index * step;
        out.push(json!(format!("00000000-0000-0000-0000-{:x}{:x}0000000000", value / 16, value % 16)));
    }
    out.push(Value::Null);
    out
}

pub fn range_list_fixed(count: i64) -> Vec<Value> {
    let bound = guid_partition_bound_list(count);
    (0..count).map(|index| json!({ "index": index, "count": count, "lo": bound[index as usize], "hi": bound[index as usize + 1] })).collect()
}

/// the tables of the target parameter with the N:N relationships known of them: what a lookup and an
/// association refer to
pub struct TargetIndex {
    pub index: SchemaIndex,
    pub relationship_by_intersect: Map<String, Value>,
}

impl TargetIndex {
    pub fn table(&self, logical: &str) -> Option<&Value> {
        self.index.table(logical)
    }
}

fn table_ref(table: &Value) -> Value {
    json!({ "logical": table.get("logical"), "entitySet": table.get("entitySet"), "primaryId": table.get("primaryId"),
            "name": table.get("name").filter(|one| truthy(Some(one))).or(table.get("logical")) })
}

/// two values said as python's `dict.get` compares them: one not there is None
fn same_said(one: Option<&Value>, two: Option<&Value>) -> bool {
    python_equal(one.unwrap_or(&Value::Null), two.unwrap_or(&Value::Null))
}

/// a key of a value as python's `dict.get(key, True)` reads it: true when it is not there
fn flag_or_true(value: &Value, key: &str) -> bool {
    match value.get(key) {
        None => true,
        Some(one) => truthy(Some(one)),
    }
}

/// The maps resolved (each { key, name, source, target: their definitions, match, write, matchColumnList,
/// columnList: the entries whose columns are there, leftList }) compiled; target_index: the tables of the target
/// parameter (what a lookup refers to)
pub fn plan_compile(resolved_list: &[Value], target_index: &TargetIndex, choice_map: &Map<String, Value>, option: &Value, manual_list: &[Value], problem: &mut Problem) -> Value {
    let mut option = option.clone();
    let fit = range_count_fit(&option["rangeCount"]);
    if !python_equal(&json!(fit), &option["rangeCount"]) {
        problem("note", "option", &format!("{} ranges per table: cut into {fit}, the power of two below", py_str(&option["rangeCount"])));
        option["rangeCount"] = json!(fit);
    }
    let mut map_by_target: Map<String, Value> = Map::new();
    for one in resolved_list {
        map_by_target.insert(text_at(&one["target"], "logical").to_string(), one.clone());
    }
    let mut table_list: Vec<Value> = resolved_list.iter().map(|one| table_compile(one, target_index, choice_map, &map_by_target, &option, problem)).collect();
    rank_set(&mut table_list, problem);
    let operator_list: Vec<Value> = table_list.iter().flat_map(operator_list_of).collect();
    let (action_list, group_list) = action_list_of(&table_list, &option, manual_list);
    let table_by: Map<String, Value> = table_list.iter().map(|table| (text_at(table, "key").to_string(), table.clone())).collect();
    json!({ "option": option, "tableList": table_list.iter().map(table_summary).collect::<Vec<_>>(), "table": table_by, "operatorList": operator_list, "actionList": action_list, "groupList": group_list })
}

fn table_compile(one: &Value, target_index: &TargetIndex, choice_map: &Map<String, Value>, map_by_target: &Map<String, Value>, option: &Value, problem: &mut Problem) -> Value {
    let (src, tgt) = (&one["source"], &one["target"]);
    let key = text_at(one, "key").to_string();
    let where_said = format!("table map {}", one.get("name").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| key.clone()));
    let match_said = one.get("match").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| "guid".into());
    let write = one.get("write").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!(crate::map::write_by_match(&match_said)));
    let src_column: Map<String, Value> = list_at(src, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
    let tgt_column: Map<String, Value> = list_at(tgt, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
    let match_column_list = list_at(one, "matchColumnList").to_vec();
    let mut left_list = list_at(one, "leftList").to_vec();
    let mut read: Vec<String> = Vec::new();
    let mut read_add = |value: Option<&Value>| {
        if let Some(text) = value.filter(|one| truthy(Some(one))).map(text_of) {
            if !read.contains(&text) {
                read.push(text);
            }
        }
    };
    read_add(src.get("primaryId"));
    for match_column in &match_column_list {
        read_add(match_column.get("source"));
    }
    let mut out = Map::new();
    out.insert("key".into(), json!(key));
    out.insert("source".into(), table_ref(src));
    out.insert("target".into(), table_ref(tgt));
    out.insert("match".into(), json!(match_said));
    out.insert("write".into(), write);
    out.insert("matchColumnList".into(), json!(match_column_list));
    out.insert("columnList".into(), json!([]));
    out.insert("readColumnList".into(), json!([]));
    out.insert("leftList".into(), json!([]));
    // an intersect table: its two columns are the ids of the rows it joins, found as lookups are
    let mut rel_target: Map<String, Value> = Map::new();
    if match_said == "pair" {
        let relationship = relationship_compile(tgt, target_index, &key, problem);
        if let Some(relationship) = &relationship {
            rel_target.insert(text_of(&relationship["column1"]), relationship["table1"]["logical"].clone());
            rel_target.insert(text_of(&relationship["column2"]), relationship["table2"]["logical"].clone());
        }
        out.insert("relationship".into(), relationship.unwrap_or(Value::Null));
    }
    let mut column_out: Vec<Value> = Vec::new();
    for entry in list_at(one, "columnList") {
        let process = entry.get("process").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| "undecided".into());
        let label = entry.get("source").filter(|value| truthy(Some(value))).or(entry.get("target")).map(py_str).unwrap_or_else(|| "None".into());
        if process == "skip" || process == "undecided" {
            left_list.push(json!({ "column": entry.get("source").filter(|value| truthy(Some(value))).or(entry.get("target")), "process": process, "reason": entry.get("reason").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("")) }));
            continue;
        }
        let tcol = tgt_column.get(&entry.get("target").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default()).cloned();
        let source_said = entry.get("source").filter(|value| truthy(Some(value))).map(text_of);
        let scol = source_said.as_ref().and_then(|name| src_column.get(name));
        let Some(tcol) = tcol else { continue };
        if source_said.is_some() && scol.is_none() {
            continue; // an abnormality of the plan already: the entry is left out
        }
        if same_said(entry.get("source"), src.get("primaryId")) || same_said(entry.get("target"), tgt.get("primaryId")) {
            continue; // the id: written by the record's id, never as a column
        }
        let tcol_logical = text_at(&tcol, "logical").to_string();
        let mut column = Map::new();
        column.insert("source".into(), entry.get("source").cloned().unwrap_or(Value::Null));
        column.insert("target".into(), json!(tcol_logical));
        column.insert("type".into(), tcol.get("type").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("")));
        column.insert("stepList".into(), json!([]));
        column.insert("phase".into(), json!("main"));
        read_add(entry.get("source"));
        let at = format!("{where_said} · {label}");
        let mut step_list: Vec<Value> = Vec::new();
        for step in list_at(entry, "stepList") {
            if OP_DESCRIPTIVE.contains(&text_at(step, "op")) {
                let said = [step.get("description"), step.get("name"), step.get("op")].into_iter().flatten().find(|value| truthy(Some(value))).map(py_str).unwrap_or_else(|| "None".into());
                problem("note", &at, &format!("described, not executed: {said}"));
                continue;
            }
            if let Some(text) = step_check(step) {
                problem("error", &at, &text);
            }
            step_list.push(step.clone());
        }
        if process == "const" {
            step_list = vec![json!({ "op": "const", "value": entry.get("value") })];
        } else if process == "choice" {
            let mapped = if truthy(entry.get("choiceMap")) { choice_map.get(&text_of(&entry["choiceMap"])).cloned() } else { entry.get("choiceMapInline").cloned() };
            let Some(mapped) = mapped.filter(|one| truthy(Some(one))) else { continue };
            let table: Map<String, Value> = list_at(&mapped, "optionList").iter().map(|pair| (py_str(pair.get("source").unwrap_or(&Value::Null)), pair.get("target").cloned().unwrap_or(Value::Null))).collect();
            let on_missing = [entry.get("onMissing"), mapped.get("onMissing")].into_iter().flatten().find(|value| truthy(Some(value))).cloned().unwrap_or(json!("fail"));
            let name = entry.get("choiceMap").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("inline"));
            step_list.push(json!({ "op": "map", "name": name, "map": table, "onMissing": on_missing }));
        }
        column.insert("stepList".into(), json!(step_list));
        if rel_target.contains_key(&tcol_logical) && process == "copy" {
            let mut said = tcol.clone();
            said["targetList"] = json!([rel_target[&tcol_logical]]);
            said["navigation"] = json!("-");
            let Some(lookup) = lookup_compile(&said, map_by_target, target_index, &at, problem, entry) else { continue };
            column.insert("lookup".into(), lookup);
        } else if tcol.get("type").and_then(Value::as_str).is_some_and(is_lookup_type) && process == "copy" {
            let Some(lookup) = lookup_compile(&tcol, map_by_target, target_index, &at, problem, entry) else { continue };
            column.insert("lookup".into(), lookup);
        }
        if tcol_logical == "createdon" && tgt_column.contains_key("overriddencreatedon") {
            column.insert("target".into(), json!("overriddencreatedon"));
            problem("note", &format!("{where_said} · createdon"), "written as overriddencreatedon, the one way to keep it");
        } else if STATE_COLUMN_LIST.contains(&tcol_logical.as_str()) && truthy(option.get("stateSeparate")) {
            column.insert("phase".into(), json!("fixup"));
        } else if !flag_or_true(&tcol, "isValidForCreate") {
            if flag_or_true(&tcol, "isValidForUpdate") {
                column.insert("phase".into(), json!("fixup"));
            } else {
                problem("warning", &at, &format!("the target column {tcol_logical} can be neither created nor updated: left out"));
                continue;
            }
        }
        column_out.push(Value::Object(column));
    }
    read.sort();
    out.insert("columnList".into(), json!(column_out));
    out.insert("readColumnList".into(), json!(read));
    out.insert("leftList".into(), json!(left_list));
    if match_said == "key" && match_column_list.is_empty() {
        problem("error", &where_said, "a table found by key names its match columns");
    }
    Value::Object(out)
}

fn lookup_compile(tcol: &Value, map_by_target: &Map<String, Value>, target_index: &TargetIndex, where_said: &str, problem: &mut Problem, entry: &Value) -> Option<Value> {
    let candidate_list: Vec<String> = list_at(tcol, "targetList").iter().map(text_of).collect();
    let mapped: Vec<String> = candidate_list.iter().filter(|logical| map_by_target.contains_key(*logical)).cloned().collect();
    let referred = mapped.first().or(candidate_list.first()).cloned().unwrap_or_default();
    if referred.is_empty() {
        problem("error", where_said, "a lookup names no table it refers to");
        return None;
    }
    if mapped.len() > 1 {
        problem("warning", where_said, &format!("refers to several migrated tables ({}): {referred} is used", mapped.join(", ")));
    }
    let ref_map = map_by_target.get(&referred);
    let ref_table = match ref_map {
        Some(found) => Some(found["target"].clone()),
        None => target_index.table(&referred).cloned(),
    };
    let Some(ref_table) = ref_table.filter(|table| truthy(Some(table)) && truthy(table.get("entitySet"))) else {
        problem("error", where_said, &format!("{referred} is neither a table of the plan nor of the target as read: copy it into the plan, or scan the target"));
        return None;
    };
    let navigation = tcol.get("navigationByTarget").and_then(|by| by.get(&referred)).filter(|value| truthy(Some(value))).or(tcol.get("navigation")).filter(|value| truthy(Some(value))).cloned();
    let Some(navigation) = navigation else {
        problem("error", where_said, &format!("the target column {} has no navigation property for {referred}", text_at(tcol, "logical")));
        return None;
    };
    let mut out = Map::new();
    out.insert("table".into(), json!(referred));
    out.insert("entitySet".into(), ref_table["entitySet"].clone());
    out.insert("navigation".into(), navigation);
    out.insert("strategy".into(), json!("same-id"));
    out.insert("onMissing".into(), entry.get("onMissing").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("fail")));
    match ref_map {
        Some(found) => {
            out.insert("mapSource".into(), found["key"].clone());
            if found.get("match").filter(|value| truthy(Some(value))).map(text_of).as_deref().unwrap_or("guid") == "key" {
                out.insert("strategy".into(), json!("idmap"));
                out.insert("idmap".into(), json!(format!("idmap.{}", text_of(&found["key"]))));
            }
        }
        None => problem("warning", where_said, &format!("refers to {referred}, which is not migrated: its records must exist in the target with the same ids")),
    }
    Some(Value::Object(out))
}

fn relationship_compile(tgt: &Value, target_index: &TargetIndex, key: &str, problem: &mut Problem) -> Option<Value> {
    let rel = tgt.get("relationship").filter(|one| truthy(Some(one))).cloned().or_else(|| target_index.relationship_by_intersect.get(text_at(tgt, "logical")).cloned());
    let Some(rel) = rel.filter(|one| truthy(Some(one))) else {
        problem("error", &format!("table map {key}"), &format!("{} is no intersect table of an N:N relationship of the target: copy it again from the target as read", text_at(tgt, "logical")));
        return None;
    };
    let t1 = target_index.table(&text_of(rel.get("table1").unwrap_or(&Value::Null))).cloned();
    let t2 = target_index.table(&text_of(rel.get("table2").unwrap_or(&Value::Null))).cloned();
    let (Some(t1), Some(t2)) = (t1, t2) else {
        problem("error", &format!("table map {key}"), &format!("the tables of {} are neither tables of the plan nor of the target as read", py_str(rel.get("schema").unwrap_or(&Value::Null))));
        return None;
    };
    Some(json!({ "schema": rel.get("schema"), "table1": table_ref(&t1), "table2": table_ref(&t2), "column1": rel.get("column1"), "column2": rel.get("column2"), "navigation1": rel.get("navigation1") }))
}

/// the rank of a table: one past the tables it refers to by the same id; a lookup to itself or closing a cycle is
/// written by the fixup, and orders nothing
fn rank_set(table_list: &mut [Value], problem: &mut Problem) {
    let place_by: HashMap<String, usize> = table_list.iter().enumerate().map(|(place, table)| (text_at(table, "key").to_string(), place)).collect();
    let mut rank: HashMap<String, i64> = HashMap::new();
    let mut visiting: HashSet<String> = HashSet::new();
    fn visit(key: &str, table_list: &mut [Value], place_by: &HashMap<String, usize>, rank: &mut HashMap<String, i64>, visiting: &mut HashSet<String>, problem: &mut Problem) -> i64 {
        if let Some(found) = rank.get(key) {
            return *found;
        }
        visiting.insert(key.to_string());
        let mut best = 0;
        let place = place_by[key];
        let column_count = list_at(&table_list[place], "columnList").len();
        for index in 0..column_count {
            let column = table_list[place]["columnList"][index].clone();
            let other = column.get("lookup").and_then(|lookup| lookup.get("mapSource")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if other.is_empty() || !place_by.contains_key(&other) {
                continue;
            }
            if other == key || visiting.contains(&other) {
                if text_at(&column, "phase") != "fixup" {
                    table_list[place]["columnList"][index]["phase"] = json!("fixup");
                    let label = column.get("source").filter(|one| truthy(Some(one))).or(column.get("target")).map(py_str).unwrap_or_default();
                    let said = if other == key { "a lookup to itself".to_string() } else { format!("closes a cycle through {other}: written by the fixup, after the records exist") };
                    problem("note", &format!("table map {key} · {label}"), &said);
                }
                continue;
            }
            best = best.max(visit(&other, table_list, place_by, rank, visiting, problem));
        }
        visiting.remove(key);
        rank.insert(key.to_string(), best + 1);
        best + 1
    }
    let key_list: Vec<String> = table_list.iter().map(|table| text_at(table, "key").to_string()).collect();
    for key in &key_list {
        visit(key, table_list, &place_by, &mut rank, &mut visiting, problem);
    }
    for table in table_list.iter_mut() {
        let key = text_at(table, "key").to_string();
        table["rank"] = json!(rank[&key]);
    }
}

fn operator_list_of(table: &Value) -> Vec<Value> {
    let key = text_at(table, "key");
    let source_name = text_of(&table["source"]["name"]);
    let target_name = text_of(&table["target"]["name"]);
    let mut out = vec![json!({ "id": format!("read.{key}"), "kind": "read", "side": "source", "label": format!("Read {source_name}"), "table": table["source"], "columnList": table["readColumnList"] })];
    if text_at(table, "match") == "pair" {
        out.push(json!({ "id": format!("associate.{key}"), "kind": "associate", "side": "target", "label": format!("Associate {target_name}"), "table": table["target"],
                         "relationship": table.get("relationship"), "columnList": table["columnList"] }));
        return out;
    }
    out.push(json!({ "id": format!("convert.{key}"), "kind": "convert", "label": format!("Convert {source_name} → {target_name}"), "from": key, "to": table["target"]["logical"], "columnList": table["columnList"] }));
    if text_at(table, "match") == "key" {
        out.push(json!({ "id": format!("idmap.{key}"), "kind": "idmap", "label": format!("Find {target_name} by key"), "table": table["target"], "source": table["source"], "matchColumnList": table["matchColumnList"] }));
    }
    if text_at(table, "write") == "create" {
        let main: Vec<Value> = list_at(table, "columnList").iter().filter(|column| text_at(column, "phase") == "main").map(|column| column["target"].clone()).collect();
        out.push(json!({ "id": format!("write.{key}"), "kind": "write", "side": "target", "label": format!("Write {target_name}"), "table": table["target"],
                         "mode": if text_at(table, "match") == "key" { "create-by-key" } else { "create" }, "compareColumnList": main }));
    }
    out
}

fn group_kind_label(kind: &str) -> &'static str {
    match kind {
        "preflight" => "Preflight",
        "manual-before" => "Before the migration",
        "idmap" => "Rows found by key",
        "migrate" => "Migrate",
        "associate" => "Associate",
        "fixup" => "Fix up",
        "manual-after" => "After the migration",
        _ => "Counts after",
    }
}

/// the actions and their groups, as they are made one after the other
struct Actions {
    action_list: Vec<Value>,
    group_by: Map<String, Value>,
    retry_max: Value,
}

impl Actions {
    fn group(&mut self, gid: &str, kind: &str, label: &str, table: Option<&str>, depends: &[String]) {
        if !self.group_by.contains_key(gid) {
            self.group_by.insert(gid.into(), json!({ "id": gid, "kind": kind, "label": label, "table": table, "actionIdList": [], "dependsOn": depends }));
        }
    }

    fn action(&mut self, aid: &str, kind: &str, label: &str, gid: &str, depends: &[String], operators: &[String], param: Value, more: Option<(&str, Value)>) {
        let mut unique: Vec<String> = Vec::new();
        for one in depends {
            if !unique.contains(one) {
                unique.push(one.clone());
            }
        }
        let mut one = json!({ "id": aid, "kind": kind, "label": label, "group": gid, "dependsOn": unique, "operatorList": operators, "param": param,
                              "onError": { "retryMax": self.retry_max, "then": "pause" } });
        if let Some((key, value)) = more {
            one[key] = value;
        }
        self.action_list.push(one);
        if let Some(Value::Array(list)) = self.group_by.get_mut(gid).and_then(|group| group.get_mut("actionIdList")) {
            list.push(json!(aid));
        }
    }
}

fn strings(list: &[&str]) -> Vec<String> {
    list.iter().map(|one| one.to_string()).collect()
}

fn action_list_of(table_list: &[Value], option: &Value, manual_list: &[Value]) -> (Vec<Value>, Vec<Value>) {
    let mut made = Actions { action_list: Vec::new(), group_by: Map::new(), retry_max: option.get("retryMax").cloned().unwrap_or(Value::Null) };
    let by_key: Map<String, Value> = table_list.iter().map(|table| (text_at(table, "key").to_string(), table.clone())).collect();
    let name_of = |table: &Value, side: &str| text_of(&table[side]["name"]);
    made.group("preflight", "preflight", group_kind_label("preflight"), None, &[]);
    for side in ["source", "target"] {
        made.action(&format!("preflight-connection.{side}"), "preflight-connection", &format!("The {side} answers"), "preflight", &[], &[format!("preflight.connection.{side}")], json!({ "side": side }), None);
        made.action(
            &format!("preflight-account.{side}"),
            "preflight-account",
            &format!("The accounts of the {side} answer"),
            "preflight",
            &[format!("preflight-connection.{side}")],
            &[format!("preflight.account.{side}")],
            json!({ "side": side }),
            Some(("isPerRun", json!(true))),
        );
        let mut tables: Vec<String> = table_list.iter().map(|table| text_of(&table[side]["logical"])).collect();
        tables.sort();
        tables.dedup();
        made.action(
            &format!("preflight-table.{side}"),
            "preflight-table",
            &format!("The tables of the {side} are as the plan says"),
            "preflight",
            &[format!("preflight-connection.{side}")],
            &[format!("preflight.table.{side}")],
            json!({ "side": side, "tableList": tables }),
            None,
        );
    }
    for table in table_list {
        if text_at(table, "write") == "create" {
            let key = text_at(table, "key");
            made.action(
                &format!("preflight-target.{key}"),
                "preflight-target",
                &format!("What {} holds already", name_of(table, "target")),
                "preflight",
                &strings(&["preflight-connection.target"]),
                &[format!("preflight.target.{key}")],
                json!({ "table": key }),
                None,
            );
        }
    }
    let mut before = strings(&["preflight"]);
    let manual_before: Vec<&Value> = manual_list.iter().filter(|one| one.get("place").filter(|value| truthy(Some(value))).map(text_of).as_deref().unwrap_or("before") == "before").collect();
    let manual_after: Vec<&Value> = manual_list.iter().filter(|one| text_at(one, "place") == "after").collect();
    if !manual_before.is_empty() {
        made.group("manual-before", "manual", group_kind_label("manual-before"), None, &strings(&["preflight"]));
        for one in &manual_before {
            let label = one.get("label").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| "A step done by hand".into());
            made.action(&format!("manual.{}", text_at(one, "id")), "manual", &label, "manual-before", &strings(&["preflight"]), &[], json!({ "text": text_at(one, "text") }), None);
        }
        before.push("manual-before".into());
    }
    let range_list = range_list_fixed(option["rangeCount"].as_i64().unwrap_or(1));
    // the tables found by key and written by nobody: their id map before what refers to them
    for table in table_list {
        if text_at(table, "match") == "key" && text_at(table, "write") != "create" {
            let key = text_at(table, "key");
            made.group("idmap", "idmap", group_kind_label("idmap"), None, &before);
            made.action(&format!("idmap-build.{key}"), "idmap-build", &format!("Find the rows of {} by key", name_of(table, "target")), "idmap", &before, &[format!("read.{key}"), format!("idmap.{key}")], json!({ "table": key }), None);
        }
    }
    // what the records of a table need first: the id maps and the records of what they refer to
    let needs_of = |table: &Value, column_list: &[Value], phase: &str| -> Vec<String> {
        let mut out = Vec::new();
        for column in column_list {
            if text_at(column, "phase") != phase {
                continue;
            }
            let lookup = column.get("lookup").cloned().unwrap_or_else(|| json!({}));
            let other_key = lookup.get("mapSource").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default();
            let Some(other) = by_key.get(&other_key) else { continue };
            if other["key"] == table["key"] && phase == "main" {
                continue;
            }
            if text_at(&lookup, "strategy") == "idmap" {
                out.push(format!("idmap-build.{}", text_of(&other["key"])));
            } else if text_at(other, "write") == "create" && text_at(other, "match") != "pair" && other["key"] != table["key"] {
                out.push(format!("migrate.{}", text_of(&other["key"])));
            }
        }
        out
    };
    let mut later: Vec<String> = Vec::new();
    let mut ordered: Vec<&Value> = table_list.iter().collect();
    ordered.sort_by(|one, two| (one["rank"].as_i64().unwrap_or(0), text_at(one, "key")).cmp(&(two["rank"].as_i64().unwrap_or(0), text_at(two, "key"))));
    for table in ordered {
        let key = text_at(table, "key");
        if text_at(table, "match") == "pair" || text_at(table, "write") != "create" {
            continue;
        }
        let gid = format!("migrate.{key}");
        let mut need = before.clone();
        need.extend(needs_of(table, list_at(table, "columnList"), "main"));
        made.group(&gid, "migrate", &format!("Migrate {}", name_of(table, "target")), Some(key), &need);
        let operators = [format!("read.{key}"), format!("convert.{key}"), format!("write.{key}")];
        for one in &range_list {
            let index = one["index"].as_i64().unwrap_or(0);
            let mut depends = need.clone();
            depends.push(format!("preflight-target.{key}"));
            made.action(
                &format!("{gid}.{index}"),
                "batch-migrate",
                &format!("{} · range {} of {}", name_of(table, "source"), index + 1, text_of(&one["count"])),
                &gid,
                &depends,
                &operators,
                json!({ "table": key, "range": one }),
                None,
            );
        }
        later.push(gid.clone());
        if text_at(table, "match") == "key" {
            made.group("idmap", "idmap", group_kind_label("idmap"), None, &before);
            made.action(&format!("idmap-build.{key}"), "idmap-build", &format!("Find the rows of {} by key", name_of(table, "target")), "idmap", &[gid.clone()], &[format!("read.{key}"), format!("idmap.{key}")], json!({ "table": key }), None);
        }
    }
    for table in table_list {
        let key = text_at(table, "key");
        let fixup: Vec<&Value> = list_at(table, "columnList").iter().filter(|column| text_at(column, "phase") == "fixup").collect();
        if fixup.is_empty() || text_at(table, "write") != "create" {
            continue;
        }
        let gid = format!("fixup.{key}");
        let need = needs_of(table, list_at(table, "columnList"), "fixup");
        let mut group_need = vec![format!("migrate.{key}")];
        group_need.extend(need.clone());
        made.group(&gid, "fixup", &format!("Fix up {}", name_of(table, "target")), Some(key), &group_need);
        let fixup_said = fixup.iter().map(|column| text_of(&column["target"])).collect::<Vec<_>>().join(", ");
        for one in &range_list {
            let index = one["index"].as_i64().unwrap_or(0);
            let mut depends = vec![format!("migrate.{key}.{index}")];
            depends.extend(need.clone());
            made.action(
                &format!("{gid}.{index}"),
                "batch-fixup",
                &format!("{} · range {} of {}: {fixup_said}", name_of(table, "source"), index + 1, text_of(&one["count"])),
                &gid,
                &depends,
                &[format!("read.{key}"), format!("convert.{key}")],
                json!({ "table": key, "range": one }),
                None,
            );
        }
        later.push(gid);
    }
    for table in table_list {
        if text_at(table, "match") != "pair" || !truthy(table.get("relationship")) {
            continue;
        }
        let key = text_at(table, "key");
        let gid = format!("associate.{key}");
        let mut need = before.clone();
        for column in list_at(table, "columnList") {
            need.extend(needs_of(table, std::slice::from_ref(column), text_at(column, "phase")));
        }
        made.group(&gid, "associate", &format!("Associate {}", name_of(table, "target")), Some(key), &need);
        for one in &range_list {
            let index = one["index"].as_i64().unwrap_or(0);
            made.action(
                &format!("{gid}.{index}"),
                "batch-associate",
                &format!("{} · range {} of {}", name_of(table, "source"), index + 1, text_of(&one["count"])),
                &gid,
                &need,
                &[format!("read.{key}"), format!("associate.{key}")],
                json!({ "table": key, "range": one }),
                None,
            );
        }
        later.push(gid);
    }
    let mut after = if later.is_empty() { before.clone() } else { later.clone() };
    if !manual_after.is_empty() {
        made.group("manual-after", "manual", group_kind_label("manual-after"), None, &after);
        for one in &manual_after {
            let label = one.get("label").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| "A step done by hand".into());
            made.action(&format!("manual.{}", text_at(one, "id")), "manual", &label, "manual-after", &after, &[], json!({ "text": text_at(one, "text") }), None);
        }
        after = strings(&["manual-after"]);
    }
    let migrated: Vec<&Value> = table_list.iter().filter(|table| text_at(table, "write") == "create" || text_at(table, "match") == "pair").collect();
    if !migrated.is_empty() {
        made.group("post", "post", group_kind_label("post"), None, &after);
        for table in migrated {
            let key = text_at(table, "key");
            let mut own: Vec<String> = [format!("migrate.{key}"), format!("fixup.{key}"), format!("associate.{key}")].into_iter().filter(|gid| made.group_by.contains_key(gid)).collect();
            if !manual_after.is_empty() {
                own.push("manual-after".into());
            }
            made.action(&format!("count-compare.{key}"), "count-compare", &format!("Every record of {} accounted for", name_of(table, "source")), "post", &own, &[format!("read.{key}")], json!({ "table": key }), None);
        }
    }
    // a dependency on a group that does not exist (nothing of it was needed) is dropped
    let mut id_set: HashSet<String> = made.action_list.iter().map(|one| text_of(&one["id"])).collect();
    id_set.extend(made.group_by.keys().cloned());
    let keep = |list: &Value| -> Value { json!(list.as_array().into_iter().flatten().filter(|dep| id_set.contains(&text_of(dep))).cloned().collect::<Vec<_>>()) };
    for one in made.action_list.iter_mut() {
        one["dependsOn"] = keep(&one["dependsOn"]);
    }
    let mut group_list: Vec<Value> = made.group_by.values().cloned().collect();
    for one in group_list.iter_mut() {
        one["dependsOn"] = keep(&one["dependsOn"]);
    }
    (made.action_list, group_list)
}

fn table_summary(table: &Value) -> Value {
    let column_list = list_at(table, "columnList");
    json!({ "key": table["key"], "source": table["source"], "target": table["target"], "match": table["match"], "write": table["write"], "rank": table.get("rank"),
            "columnCount": column_list.len(), "fixupCount": column_list.iter().filter(|column| text_at(column, "phase") == "fixup").count(), "leftCount": list_at(table, "leftList").len() })
}

/// the actions with their dependencies on groups written out as the actions of those groups: what the engine runs
pub fn action_expand(compiled: &Value) -> Vec<Value> {
    let group_action: Map<String, Value> = list_at(compiled, "groupList").iter().map(|group| (text_of(&group["id"]), json!(list_at(group, "actionIdList")))).collect();
    list_at(compiled, "actionList")
        .iter()
        .map(|one| {
            let id = text_of(&one["id"]);
            let mut depends: Vec<String> = Vec::new();
            for dep in list_at(one, "dependsOn").iter().map(text_of) {
                let expanded: Vec<String> = match group_action.get(&dep) {
                    Some(list) => list_at(&json!({ "list": list }), "list").iter().map(text_of).collect(),
                    None => vec![dep.clone()],
                };
                for each in expanded {
                    if each != id && !depends.contains(&each) {
                        depends.push(each);
                    }
                }
            }
            let mut out = one.clone();
            out["dependsOn"] = json!(depends);
            out
        })
        .collect()
}
