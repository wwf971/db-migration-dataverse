//! A check plan written in the format of the input (`dmt.check-input/1`, doc/chk_impl_run_folder.md), the
//! format the Migration check execution tool reads: the Rust version of what `dmt/check/check_run_folder.py`
//! makes of a plan (`_Run`, `action_format`, and the versioned plan `run_folder_build` puts around the
//! actions). **It works from the specs of the actions** (the plan resolved, resolve.rs), never from their
//! text, so the execution tool judges every row as the Migration check does.
//!
//! ```text
//! PlanRun::of(store, document)      a plan resolved: its actions as specs, those that do not run and why
//! action_format(run, spec)          an action as the format says it, whole; refused when it has no words for it
//! plan_input_of(run, said)          one versioned plan of the format holding one version, and what is left out
//! plan_resource_read(resource)      the same of a resource file alone (dmt.resource/1, kind check-plan: a plan
//!                                   as the app keeps it), resolved over a workspace holding nothing
//! store_of_nothing()               that workspace
//! ```
//!
//! **A file alone holds its plan and nothing the plan names** (doc/dmt_core_principle.md#the-model, depend by
//! name): a database parameter bound to nothing is how it is (the execution tool binds its sides to the
//! connections a person chooses); an action that needs what is not there (rules taken from a table map of a
//! migration plan) is left out and said with why, a rule that does (a mapping of a migration plan, a table a
//! lookup refers to) is not compared with why, and the rest runs.

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_base::yaml::format_number_of;
use dmt_check::format::{FORMAT as INPUT_FORMAT, KIND_VERSIONED_PLAN, LOGIC_OP_LIST, PLAN_OPTION_LIMIT, id_check, inline_action_check, resource_check};
use dmt_core::plan::depend::SIDE_LIST;
use dmt_core::plan::table::{python_str, version_get, version_latest};
use dmt_core::project::{PROJECT_FILE_NAME, Project};
use dmt_core::resource::Store;
use dmt_etl::op::STEP_PARAM_BY_OP;

use crate::plan::{KIND_PLAN, PLAN_FORMAT, Resolved, document_of, is_before_tables, plan_resolve};
use crate::resolve::PARAM_MIG_PLAN;

const RESOURCE_FORMAT_PREFIX: &str = "dmt.resource/";
const RESOURCE_FORMAT_NUMBER: i64 = 1;
const PLAN_FORMAT_PREFIX: &str = "dmt.check-plan/";
const PLAN_FORMAT_NUMBER: i64 = 3;
const COLUMN_KEY_LIST: [&str; 7] = ["logical", "name", "type", "choice", "targetList", "isRequired", "maxLength"];
const TABLE_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];
/// an id of the format: lowercase letters, digits and "-", so many characters at most
const ID_LENGTH_MAX: usize = 64;

// ---------- what is run: a plan as it is read now

/// a plan resolved: its actions as specs, the tables and option sets they read
pub struct PlanRun<'a> {
    resolved: Resolved<'a>,
    /// the plan as its document holds it
    pub data: Value,
    pub name: String,
    /// the specs of the actions that run, in the order of the plan
    pub spec_list: Vec<Value>,
    /// the actions that do not: [{ id, name, kind, why, isDisabled, abnormal? }] (abnormal: the kind of what
    /// was not found as expected, when that leaves it out)
    pub left_out: Vec<Value>,
    param_by_id: Map<String, Value>,
    /// of a plan read from a file alone: the names of what it names outside itself, by key, as the file
    /// says them (needList); None: a plan of a workspace, whose parameters say what they are bound to
    pub named: Option<Map<String, Value>>,
    /// the id each action has in the format, by its id in the plan (an id the format does not take is given
    /// one it does)
    id_by: HashMap<String, String>,
}

/// An id as the format of the input takes one, made of an id of the app (which may hold "_" and "."): as
/// it is when the format takes it, else what it does not take written "-", a number after it while another
/// has it
fn id_safe(said: &str, fallback: &str, taken: &[String]) -> String {
    if id_check(Some(&json!(said)), "").is_ok() && !taken.iter().any(|one| one == said) {
        return said.to_string();
    }
    let mut base = String::new();
    for one in said.trim().chars().map(|one| one.to_ascii_lowercase()) {
        if one.is_ascii_lowercase() || one.is_ascii_digit() {
            base.push(one);
        } else if !base.is_empty() && !base.ends_with('-') {
            base.push('-');
        }
    }
    base.truncate(ID_LENGTH_MAX - 4);
    let base = Some(base.trim_end_matches('-')).filter(|one| !one.is_empty()).unwrap_or(fallback).to_string();
    let mut out = base.clone();
    let mut count = 2;
    while taken.iter().any(|one| *one == out) {
        out = format!("{base}-{count}");
        count += 1;
    }
    out
}

impl<'a> PlanRun<'a> {
    pub fn of(store: &'a Store, data: &Value) -> Result<PlanRun<'a>> {
        let resolved = plan_resolve(store, data)?;
        let resolver = &resolved.resolver;
        // the ids the format takes stay as they are; the others are given one beside them
        let said_list: Vec<String> = resolved.action_list.iter().map(|one| text_of(&one["id"])).collect();
        let mut taken: Vec<String> = said_list.iter().filter(|one| id_check(Some(&json!(one)), "").is_ok()).cloned().collect();
        let mut id_by: HashMap<String, String> = taken.iter().map(|one| (one.clone(), one.clone())).collect();
        for said in &said_list {
            if !id_by.contains_key(said) {
                let made = id_safe(said, "action", &taken);
                taken.push(made.clone());
                id_by.insert(said.clone(), made);
            }
        }
        let (mut spec_list, mut left_out) = (Vec::new(), Vec::new());
        for one in &resolved.action_list {
            let aid = text_of(&one["id"]);
            let spec = resolved.spec_by_id.get(&aid);
            let name = [one.get("resolved").and_then(|resolved| resolved.get("name")), one.get("name")].into_iter().flatten().find(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| resolver.action_label(one));
            let kind = Some(text_at(one, "kind")).filter(|kind| !kind.is_empty()).unwrap_or("row-compare");
            if truthy(one.get("isDisabled")) {
                left_out.push(json!({ "id": id_by[&aid], "name": name, "kind": kind, "why": "switched off", "isDisabled": true }));
            } else if let Some(spec) = spec {
                spec_list.push(spec.clone());
            } else {
                // an error of the plan itself says where it is (action {name} · {column}): the column goes with why
                let error = list_at(one, "problemList").iter().find(|each| text_at(each, "level") == "error").map(|each| {
                    let place = Some(text_at(each, "where")).filter(|place| place.strip_prefix("action ") != Some(name.as_str())).and_then(|place| place.rsplit_once(" · ")).map(|(_, place)| place);
                    match place {
                        Some(place) => format!("{place}: {}", text_at(each, "message")),
                        None => text_at(each, "message").to_string(),
                    }
                });
                let why = [text_at(one, "leftOutWhy"), error.as_deref().unwrap_or(""), "it cannot be resolved"].into_iter().find(|why| !why.is_empty()).unwrap_or_default();
                // what was not found as expected and leaves it out, by its kind: whoever reads a file alone words it
                let abnormal = resolver.base.abnormal_list.iter().find(|each| text_at(each, "effect") == "action" && each.get("action").map(text_of).as_deref() == Some(aid.as_str()));
                let mut said = json!({ "id": id_by[&aid], "name": name, "kind": kind, "why": why, "isDisabled": false });
                if let Some(abnormal) = abnormal {
                    said["abnormal"] = json!({ "kind": abnormal["kind"], "param": abnormal.get("param") });
                }
                left_out.push(said);
            }
        }
        let param_by_id = resolved.param_list.iter().map(|one| (text_of(one.get("id").unwrap_or(&Value::Null)), one.clone())).collect();
        let name = Some(text_at(data, "name")).filter(|name| !name.is_empty()).unwrap_or("").to_string();
        Ok(PlanRun { resolved, data: data.clone(), name, spec_list, left_out, param_by_id, named: None, id_by })
    }

    /// the id an action has in the format
    fn id_of(&self, aid: &str) -> String {
        self.id_by.get(aid).cloned().unwrap_or_else(|| aid.to_string())
    }

    /// what a parameter stands for, by its name: the database it is bound to. Of a file alone, a database
    /// that is not there is called as the file says it was (needList), or nothing
    fn param_name(&self, param_id: &str) -> String {
        let Some(param) = self.param_by_id.get(param_id) else { return String::new() };
        match &self.named {
            Some(named) if truthy(param.get("isMissing")) => named.get(&text_of(param.get("database").unwrap_or(&Value::Null))).map(text_of).unwrap_or_default(),
            _ => text_at(param, "name").to_string(),
        }
    }

    /// the table a side reads, as rows of it are read
    fn definition(&mut self, side: &Value) -> Result<Value> {
        let base = &mut self.resolved.resolver.base;
        let table = base.tables.get(&side.get("tableId").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()).cloned();
        let version = table.as_ref().and_then(|table| version_get(table, side.get("version")).or_else(|| Some(version_latest(table)))).filter(|version| truthy(Some(version)));
        let Some(version) = version else {
            return Err(invalid(format!("its table {} is not in the plan", text_at(&side["table"], "logical"))));
        };
        Ok(base.readable_of(text_at(side, "param"), &version["definition"]))
    }

    /// a table a lookup of a side refers to, as rows of it are read
    fn referred(&mut self, param: &str, logical: &str) -> Option<Value> {
        let base = &mut self.resolved.resolver.base;
        let found = base.table_read(param, logical)?;
        Some(base.readable_of(param, &found))
    }

    /// an action as the plan holds it
    fn action_written(&self, aid: &str) -> Value {
        list_at(&self.data, "actionList").iter().rev().find(|one| one.get("id").map(text_of).as_deref() == Some(aid)).cloned().unwrap_or_else(|| json!({}))
    }
}

fn pair_of(spec: &Value) -> String {
    format!("{}:{}", text_at(&spec["source"], "param"), text_at(&spec["target"], "param"))
}

// ---------- an action, in the format of the input

/// whether a value is said: neither nothing, nor an empty text, nor an empty list
fn is_said(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::String(text)) => !text.is_empty(),
        Some(Value::Array(list)) => !list.is_empty(),
        Some(_) => true,
    }
}

fn table_of(definition: &Value) -> Value {
    let mut out: Map<String, Value> = TABLE_KEY_LIST.iter().filter(|key| is_said(definition.get(**key)) && !definition[**key].is_array()).map(|key| (key.to_string(), definition[*key].clone())).collect();
    let column_list: Vec<Value> = list_at(definition, "columnList")
        .iter()
        .map(|column| {
            let mut one: Map<String, Value> = COLUMN_KEY_LIST.iter().filter(|key| is_said(column.get(**key))).map(|key| (key.to_string(), column[*key].clone())).collect();
            if column.get("isValidForRead") == Some(&Value::Bool(false)) {
                one.insert("isValidForRead".into(), json!(false));
            }
            Value::Object(one)
        })
        .collect();
    out.insert("columnList".into(), json!(column_list));
    Value::Object(out)
}

/// a side of an action: its table whole, the tables its lookups compared by their records refer to, the
/// option sets their columns use
fn side_of(run: &mut PlanRun, side: &Value, referred_list: &[String]) -> Result<Value> {
    let param = text_at(side, "param").to_string();
    let table = table_of(&run.definition(side)?);
    let mut referred: Vec<Value> = Vec::new();
    let mut seen: Vec<&String> = Vec::new();
    for logical in referred_list {
        if seen.contains(&logical) || logical == text_at(&table, "logical") {
            continue;
        }
        seen.push(logical);
        if let Some(found) = run.referred(&param, logical) {
            referred.push(table_of(&found));
        }
    }
    let choice_by = run.resolved.resolver.base.choice_by(&param);
    let mut name_list: Vec<String> = Vec::new();
    for one in std::iter::once(&table).chain(referred.iter()) {
        for column in list_at(one, "columnList") {
            let name = column.get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if !name.is_empty() && !name_list.contains(&name) {
                name_list.push(name);
            }
        }
    }
    let choice_list: Vec<Value> = name_list
        .iter()
        .filter_map(|name| choice_by.get(name).map(|choice| (name, choice)))
        .map(|(name, choice)| {
            let mut one = Map::new();
            one.insert("name".into(), json!(name));
            if truthy(choice.get("displayName")) {
                one.insert("displayName".into(), choice["displayName"].clone());
            }
            one.insert("isGlobal".into(), json!(truthy(choice.get("isGlobal"))));
            let option_list: Vec<Value> = list_at(choice, "optionList").iter().map(|option| json!({ "value": option.get("value"), "label": option.get("label").filter(|label| truthy(Some(label))).map(text_of).unwrap_or_default() })).collect();
            one.insert("optionList".into(), json!(option_list));
            Value::Object(one)
        })
        .collect();
    let mut out = Map::new();
    out.insert("table".into(), table);
    if !referred.is_empty() {
        out.insert("referredList".into(), json!(referred));
    }
    if !choice_list.is_empty() {
        out.insert("choiceList".into(), json!(choice_list));
    }
    let name = run.param_name(&param);
    out.insert("from".into(), if name.is_empty() { json!({ "kind": "database" }) } else { json!({ "kind": "database", "databaseName": name }) });
    Ok(Value::Object(out))
}

/// steps as the format says them; one it does not say cannot be left out: the value would be another
fn step_list_of(step_list: &[Value], what: &str) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for step in step_list {
        let op = step.get("op").and_then(Value::as_str).unwrap_or("");
        let Some((_, param_list)) = STEP_PARAM_BY_OP.iter().find(|(id, _)| *id == op) else {
            return Err(invalid(format!("{what} goes through the step {}, which the execution tool does not have", python_str(step.get("op")))));
        };
        let mut one = Map::new();
        one.insert("op".into(), json!(op));
        for key in param_list.iter().map(|said| said.trim_end_matches('!')) {
            if let Some(value) = step.get(key).filter(|value| !value.is_null()) {
                one.insert(key.into(), value.clone());
            }
        }
        out.push(Value::Object(one));
    }
    Ok(out)
}

fn pair_said(pair: &Value) -> Result<Value> {
    let step_list = step_list_of(list_at(pair, "stepList"), &format!("the column {} rows are found by", python_str(pair.get("source"))))?;
    let mut out = Map::new();
    out.insert("source".into(), pair.get("source").cloned().unwrap_or(Value::Null));
    out.insert("target".into(), pair.get("target").cloned().unwrap_or(Value::Null));
    if !step_list.is_empty() {
        out.insert("stepList".into(), json!(step_list));
    }
    Ok(Value::Object(out))
}

/// an expression of AND / OR / NOT with every leaf as the format says it
fn logic_said(node: &Value, leaf: &mut dyn FnMut(&Value) -> Result<Value>) -> Result<Value> {
    if LOGIC_OP_LIST.contains(&text_at(node, "op")) && node.get("itemList").is_some() {
        let mut item_list = Vec::new();
        for one in list_at(node, "itemList") {
            item_list.push(logic_said(one, leaf)?);
        }
        return Ok(json!({ "op": node["op"], "itemList": item_list }));
    }
    leaf(node)
}

fn identify_of(identify: &Value) -> Result<Value> {
    match Some(text_at(identify, "by")).filter(|by| !by.is_empty()).unwrap_or("guid") {
        "guid" => Ok(json!({ "by": "guid" })),
        "expression" => Ok(json!({ "by": "expression", "expression": logic_said(&identify["expression"], &mut pair_said)? })),
        _ => {
            let mut column_list = Vec::new();
            for one in list_at(identify, "columnList") {
                column_list.push(pair_said(one)?);
            }
            Ok(json!({ "by": "key", "columnList": column_list }))
        }
    }
}

/// an option set mapping a rule goes through, written into the rule: { optionList, onMissing }
fn map_of(run: &PlanRun, reference: &Value, compiled: Option<&Value>) -> Result<Value> {
    let on_missing = |said: &Value| Some(text_at(said, "onMissing")).filter(|one| !one.is_empty()).unwrap_or("fail").to_string();
    if text_at(reference, "from") != PARAM_MIG_PLAN {
        let (found, why) = run.resolved.resolver.choice_map_get(reference);
        let Some(found) = found else {
            return Err(invalid(if why.is_empty() { "its option set mapping is not there".to_string() } else { why }));
        };
        let option_list: Vec<Value> = list_at(&found, "optionList").iter().map(|one| json!({ "source": one.get("source"), "target": one.get("target") })).collect();
        return Ok(json!({ "optionList": option_list, "onMissing": on_missing(&found) }));
    }
    // one of a migration plan: as it was when the action was resolved
    let Some(step) = compiled.and_then(|compiled| list_at(compiled, "stepList").iter().find(|one| text_at(one, "op") == "map")) else {
        return Err(invalid("the option set mapping of its migration plan is not there"));
    };
    let is_whole = |key: &str| !key.is_empty() && key.strip_prefix('-').unwrap_or(key).chars().all(|one| one.is_ascii_digit()) && key != "-";
    let option_list: Vec<Value> = step
        .get("map")
        .and_then(Value::as_object)
        .into_iter()
        .flatten()
        .map(|(key, value)| json!({ "source": if is_whole(key) { key.parse::<i64>().map(Value::from).unwrap_or_else(|_| json!(key)) } else { json!(key) }, "target": value }))
        .collect();
    Ok(json!({ "optionList": option_list, "onMissing": on_missing(step) }))
}

fn rule_of(run: &PlanRun, rule: &Value, compiled: Option<&Value>, left_out: Option<&Value>) -> Result<Value> {
    let compare = Some(text_at(rule, "compare")).filter(|one| !one.is_empty()).unwrap_or("same").to_string();
    let column = [rule.get("source"), rule.get("target")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let mut out = Map::new();
    for key in SIDE_LIST {
        if truthy(rule.get(key)) {
            out.insert(key.into(), rule[key].clone());
        }
    }
    let finish = |mut out: Map<String, Value>| -> Result<Value> {
        if truthy(rule.get("note")) {
            out.insert("note".into(), json!(text_of(&rule["note"])));
        }
        Ok(Value::Object(out))
    };
    // left out of the check here (what it needs is not there), or a pipeline that abandons its column: not compared there either
    if let Some(left_out) = left_out {
        out.insert("compare".into(), json!("ignore"));
        out.insert("reason".into(), json!(left_out.get("why").filter(|why| truthy(Some(why))).map(text_of).unwrap_or_else(|| "left out of the plan".into())));
        return finish(out);
    }
    if compare == "ignore" || list_at(rule, "stepList").iter().any(|step| text_at(step, "op") == "abandon") {
        out.insert("compare".into(), json!("ignore"));
        if truthy(rule.get("reason")) {
            out.insert("reason".into(), json!(text_of(&rule["reason"])));
        }
        return finish(out);
    }
    out.insert("compare".into(), json!(compare));
    match compare.as_str() {
        "pipeline" => {
            let comparison_of = |said: &Value| -> Result<Map<String, Value>> {
                let mut made: Map<String, Value> = ["test", "as"].iter().filter(|key| truthy(said.get(**key))).map(|key| (key.to_string(), said[*key].clone())).collect();
                for key in ["stepList", "targetStepList"] {
                    let step_list = step_list_of(list_at(said, key), &format!("the column {column}"))?;
                    if !step_list.is_empty() {
                        made.insert(key.into(), json!(step_list));
                    }
                }
                Ok(made)
            };
            if truthy(rule.get("match")) {
                let made = logic_said(&rule["match"], &mut |leaf| {
                    let mut one: Map<String, Value> = SIDE_LIST.iter().filter(|side| truthy(leaf.get(**side))).map(|side| (side.to_string(), leaf[*side].clone())).collect();
                    one.extend(comparison_of(leaf)?);
                    Ok(Value::Object(one))
                })?;
                out.insert("match".into(), made);
            } else {
                out.extend(comparison_of(rule)?);
            }
        }
        "lookup" => {
            let lookup = rule.get("lookup").cloned().unwrap_or(Value::Null);
            let by = Some(text_at(&lookup, "by")).filter(|one| !one.is_empty()).unwrap_or("id").to_string();
            let mut said = Map::new();
            said.insert("by".into(), json!(by));
            if by == "id" && truthy(lookup.get("isNameChecked")) {
                said.insert("isNameChecked".into(), json!(true));
            }
            if by == "record" {
                let table: Map<String, Value> = SIDE_LIST.iter().filter(|side| truthy(lookup.get("table").and_then(|table| table.get(**side)))).map(|side| (side.to_string(), lookup["table"][*side].clone())).collect();
                if !table.is_empty() {
                    said.insert("table".into(), Value::Object(table));
                }
                let empty = json!({});
                let match_said = lookup.get("match").filter(|one| truthy(Some(one))).unwrap_or(&empty);
                said.insert("match".into(), logic_said(match_said, &mut |leaf| Ok(json!({ "source": leaf.get("source"), "target": leaf.get("target") })))?);
            }
            out.insert("lookup".into(), Value::Object(said));
        }
        "choice" => {
            let choice = rule.get("choice").cloned().unwrap_or(Value::Null);
            let by = Some(text_at(&choice, "by")).filter(|one| !one.is_empty()).unwrap_or("value").to_string();
            let mut said = Map::new();
            said.insert("by".into(), json!(by));
            if by == "map" {
                said.insert("map".into(), map_of(run, choice.get("map").unwrap_or(&Value::Null), compiled)?);
            }
            out.insert("choice".into(), Value::Object(said));
        }
        _ => {}
    }
    finish(out)
}

/// An action of the Migration check as the format of the input says it, whole; refused (invalid) when the
/// format has no words for it
pub fn action_format(run: &mut PlanRun, spec: &Value) -> Result<Value> {
    let aid = text_at(spec, "id").to_string();
    let written = run.action_written(&aid);
    let mut out = Map::new();
    out.insert("id".into(), json!(run.id_of(&aid)));
    out.insert("name".into(), json!(text_at(spec, "name")));
    out.insert("check".into(), spec["kind"].clone());
    if truthy(written.get("note")) {
        out.insert("note".into(), json!(text_of(&written["note"])));
    }
    let compiled_by: HashMap<&str, &Value> = list_at(spec, "columnList").iter().map(|one| (text_at(one, "id"), one)).collect();
    let left_by: HashMap<u64, &Value> = list_at(spec, "leftOutList").iter().filter_map(|one| one.get("index").and_then(Value::as_u64).map(|index| (index, one))).collect();
    let rule_list = list_at(spec, "ruleList");
    // the tables its lookups compared by their records, and the steps of its comparisons, refer to
    let mut referred: [Vec<String>; 2] = [Vec::new(), Vec::new()];
    for index in 0..rule_list.len() {
        let Some(compiled) = compiled_by.get(format!("c{index}").as_str()) else { continue };
        for read in list_at(compiled, "recordRead") {
            if let Some(place) = SIDE_LIST.iter().position(|side| *side == text_at(read, "side")) {
                referred[place].push(text_at(read, "key").to_string());
            }
        }
        let lookup = &compiled["lookup"];
        for (place, side) in SIDE_LIST.iter().enumerate() {
            let logical = text_at(&lookup[format!("{side}Table")], "logical");
            if text_at(lookup, "by") == "record" && !logical.is_empty() {
                referred[place].push(logical.to_string());
            }
        }
    }
    for (place, side) in SIDE_LIST.iter().enumerate() {
        out.insert((*side).into(), side_of(run, &spec[*side], &referred[place])?);
    }
    for key in ["filter", "targetFilter"] {
        if truthy(spec.get(key)) {
            out.insert(key.into(), spec[key].clone());
        }
    }
    if text_at(spec, "kind") == "row-compare" {
        if truthy(spec.get("rowSet")) {
            out.insert("rowSet".into(), json!({ "idList": list_at(&spec["rowSet"], "idList") }));
        }
        out.insert("identify".into(), identify_of(&spec["identify"])?);
        let mut column_list = Vec::new();
        for (index, rule) in rule_list.iter().enumerate() {
            column_list.push(rule_of(run, rule, compiled_by.get(format!("c{index}").as_str()).copied(), left_by.get(&(index as u64)).copied())?);
        }
        out.insert("columnList".into(), json!(column_list));
        if let Some(size) = written.get("batchSize").filter(|size| truthy(Some(size))) {
            // a whole number said as a text or with a fraction of nothing is the number
            let whole = size.as_i64().or_else(|| size.as_f64().map(|number| number as i64)).or_else(|| size.as_str().and_then(|text| text.trim().parse().ok()));
            out.insert("batchSize".into(), whole.map(Value::from).unwrap_or_else(|| size.clone()));
        }
    }
    inline_action_check(&Value::Object(out))
}

// ---------- the plan, in the format of the input

/// what a plan of the format is said to be beside what its document says: its id, and when the one version
/// it holds was written
#[derive(Debug, Clone, Default)]
pub struct PlanSaid {
    pub id: String,
    /// when its version was written (empty: not said)
    pub time: String,
    /// when the plan was made (empty: not said)
    pub time_created: String,
}

/// a check plan in the format of the input
#[derive(Debug, Clone)]
pub struct PlanInput {
    /// one versioned plan of the format (`dmt.check-input/1`, kind versioned-plan) holding one version, in its form
    pub resource: Value,
    /// the actions of the plan it does not hold, each with why: [{ id, name, kind, why, isDisabled }]
    pub left_out_list: Vec<Value>,
    /// the id each action has in the format, by its id in the plan as written (what a reader of the file
    /// itself says of an action, it says by the id written there)
    pub id_by: HashMap<String, String>,
}

/// The plan as one versioned plan of the format, holding one version: every action the format has words
/// for, of the pair of databases most of its actions read (the execution tool runs one pair). What it
/// leaves out is said with why; refused when nothing is left to run
pub fn plan_input_of(run: &mut PlanRun, said: &PlanSaid) -> Result<PlanInput> {
    // the pairs of databases its actions read, in the order they are met: the one of the most actions is run
    let mut pair_list: Vec<(String, usize)> = Vec::new();
    for spec in &run.spec_list {
        let key = pair_of(spec);
        match pair_list.iter_mut().find(|(one, _)| *one == key) {
            Some((_, count)) => *count += 1,
            None => pair_list.push((key, 1)),
        }
    }
    let most = pair_list.iter().map(|(_, count)| *count).max().unwrap_or(0);
    let chosen = pair_list.iter().find(|(_, count)| *count == most).map(|(key, _)| key.clone()).unwrap_or_default();
    let side_name: Vec<String> = chosen.split(':').map(|param| Some(run.param_name(param)).filter(|name| !name.is_empty()).unwrap_or_else(|| param.to_string())).collect();
    let side_name = [side_name.first().cloned().unwrap_or_default(), side_name.get(1).cloned().unwrap_or_default()];
    let mut left_out_list: Vec<Value> = run.left_out.iter().map(|one| Value::Object(one.as_object().into_iter().flatten().filter(|(key, _)| *key != "abnormal").map(|(key, value)| (key.clone(), value.clone())).collect())).collect();
    let mut action_list = Vec::new();
    for spec in run.spec_list.clone() {
        let id = run.id_of(text_at(&spec, "id"));
        let left_out = |why: String| json!({ "id": id, "name": Some(text_at(&spec, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(&spec, "id")), "kind": spec["kind"], "why": why, "isDisabled": false });
        if pair_of(&spec) != chosen {
            let other: Vec<String> = SIDE_LIST.iter().map(|side| text_at(&spec[*side], "param")).map(|param| Some(run.param_name(param)).filter(|name| !name.is_empty()).unwrap_or_else(|| param.to_string())).collect();
            left_out_list.push(left_out(format!("it checks {} against {}, and the execution tool runs one pair of databases: {} against {} here", other[0], other[1], side_name[0], side_name[1])));
            continue;
        }
        match action_format(run, &spec) {
            Ok(action) => action_list.push(action),
            Err(error) => left_out_list.push(left_out(error.message)),
        }
    }
    if action_list.is_empty() {
        let first = left_out_list.iter().find(|one| !truthy(one.get("isDisabled"))).or(left_out_list.first());
        return Err(invalid(match first {
            None => "it holds no action".to_string(),
            Some(one) if left_out_list.len() == 1 => format!("its one action cannot be run by the execution tool: {}: {}", text_at(one, "name"), text_at(one, "why")),
            Some(one) => format!("none of its {} actions can be run by the execution tool: {}: {}", left_out_list.len(), text_at(one, "name"), text_at(one, "why")),
        }));
    }
    // the options go with it: what the plan resolved to for a batch, a page and the attempts, then what it says itself
    let resolved = &run.resolved.resolver.option;
    let mut option: Map<String, Value> = ["batchSize", "pageSize", "retryMax"].iter().filter(|key| truthy(resolved.get(**key))).map(|key| (key.to_string(), resolved[*key].clone())).collect();
    for (key, value) in run.data.get("option").and_then(Value::as_object).into_iter().flatten() {
        if PLAN_OPTION_LIMIT.iter().any(|(one, _, _)| one == key) && !value.is_null() && value.as_str() != Some("") {
            option.insert(key.clone(), value.clone());
        }
    }
    let name = Some(run.name.clone()).filter(|name| !name.is_empty()).unwrap_or_else(|| said.id.clone());
    let mut version = Map::new();
    if !said.time.is_empty() {
        version.insert("time".into(), json!(said.time));
    }
    version.insert("isLocked".into(), json!(true));
    version.insert(
        "plan".into(),
        json!({ "name": name, "description": text_at(&run.data, "description"), "note": text_at(&run.data, "note"), "source": { "name": side_name[0] }, "target": { "name": side_name[1] },
                "option": option, "actionList": action_list }),
    );
    let mut resource = Map::new();
    resource.insert("format".into(), json!(INPUT_FORMAT));
    resource.insert("kind".into(), json!(KIND_VERSIONED_PLAN));
    resource.insert("id".into(), json!(said.id));
    resource.insert("name".into(), json!(name));
    if !said.time_created.is_empty() {
        resource.insert("timeCreated".into(), json!(said.time_created));
    }
    if !said.time.is_empty() {
        resource.insert("timeUpdated".into(), json!(said.time));
    }
    resource.insert("versionList".into(), json!([version]));
    Ok(PlanInput { resource: resource_check(&Value::Object(resource), KIND_VERSIONED_PLAN)?, left_out_list, id_by: run.id_by.clone() })
}

// ---------- a resource file alone

/// a workspace holding nothing: what a plan read from a file alone is resolved over (here, and by whoever
/// describes such a plan: the Migration check execution tool reading one). Nothing is made on the disk: its
/// folder is one that is not there, so whatever is looked up in it is not found
pub fn store_of_nothing() -> Result<Store> {
    let root = std::env::temp_dir().join(format!("dmt-no-workspace-{}-{}", std::process::id(), dmt_core::ids::id_new()));
    Store::open(Project { file: root.join(PROJECT_FILE_NAME), root, data: Map::new() })
}

/// a text a file says under a key ("" when it says none, or no text)
fn said_text(map: &Value, key: &str) -> String {
    map.get(key).filter(|one| one.is_string() || one.is_number()).map(text_of).unwrap_or_default().trim().to_string()
}

/// A migration check plan as the app keeps it, handed over as one resource file (`dmt.resource/1`, kind
/// check-plan: what Export… of the page of a plan writes as YAML), in the format of the input: **the file
/// alone, nothing of a workspace**. Its id is the last part of the path it had there (`/check/plan/{id}`),
/// else its key, else its name, as the format takes an id; its one version is as old as the file
/// (`written.time`), else as the plan. Refused: no such file, a plan of another format, nothing left to run
pub fn plan_resource_read(resource: &Value) -> Result<PlanInput> {
    let said_format = said_text(resource, "format");
    match format_number_of(resource.get("format"), RESOURCE_FORMAT_PREFIX) {
        None => return Err(invalid(format!("a resource file says the format {RESOURCE_FORMAT_PREFIX}{RESOURCE_FORMAT_NUMBER}, not {}", if said_format.is_empty() { "nothing" } else { &said_format }))),
        Some(number) if number > RESOURCE_FORMAT_NUMBER => {
            return Err(invalid(format!("written in the format {said_format}, which this version of the tool does not read yet (it reads up to {RESOURCE_FORMAT_PREFIX}{RESOURCE_FORMAT_NUMBER}): update the tool")));
        }
        Some(_) => {}
    }
    if text_at(resource, "kind") != KIND_PLAN {
        return Err(invalid(format!("a migration check plan is expected here (kind {KIND_PLAN}), not {}", python_str(resource.get("kind")))));
    }
    let item = list_at(resource, "itemList").first().filter(|item| item.is_object() && !truthy(item.get("part")) && item.get("data").is_some_and(Value::is_object));
    let Some(item) = item else {
        return Err(invalid("it holds no migration check plan (itemList, its first item with its data)"));
    };
    let data = &item["data"];
    let plan_format = said_text(data, "format");
    match format_number_of(data.get("format"), PLAN_FORMAT_PREFIX) {
        None => return Err(invalid(format!("its plan says the format {}, not {PLAN_FORMAT}", if plan_format.is_empty() { "nothing" } else { &plan_format }))),
        Some(number) if number > PLAN_FORMAT_NUMBER => {
            return Err(invalid(format!("its plan is written in the format {plan_format}, which this version of the tool does not read yet (it reads {PLAN_FORMAT}): update the tool")));
        }
        Some(number) if number < PLAN_FORMAT_NUMBER || is_before_tables(data) => {
            return Err(invalid(format!("its plan is written in the format {plan_format}, of before a plan held its tables: open it in the app, which makes them, and export it again")));
        }
        Some(_) => {}
    }
    let document = document_of(data);
    let store = store_of_nothing()?;
    let mut run = PlanRun::of(&store, &document).map_err(|error| invalid(format!("its plan cannot be read: {}", error.message)))?;
    // what it names outside itself, as the file says each was called
    let named: Map<String, Value> = list_at(resource, "needList").iter().filter(|one| truthy(one.get("key")) && truthy(one.get("name"))).map(|one| (text_of(&one["key"]), json!(text_of(&one["name"])))).collect();
    // an action taking its rules from a migration plan: the file does not hold that plan, and says so in its own words
    for one in run.left_out.iter_mut() {
        if text_at(&one["abnormal"], "kind") != "table-map-missing" {
            continue;
        }
        let param_id = text_of(one["abnormal"].get("param").unwrap_or(&Value::Null));
        let plan_key = run.param_by_id.get(&param_id).and_then(|param| param.get("plan")).filter(|plan| truthy(Some(plan))).map(text_of).unwrap_or_default();
        let whose = match named.get(&plan_key) {
            Some(name) => format!("the migration plan {}", text_of(name)),
            None => format!("the migration plan of the parameter {param_id}"),
        };
        one["why"] = json!(format!("it takes its rules from a table map of {whose}, which the file does not hold: copy them into the plan in the app (Localize…) and export it again"));
    }
    run.named = Some(named);
    let path = list_at(item, "pathList").first().and_then(Value::as_str).unwrap_or("");
    let said_id = [path.trim_end_matches('/').rsplit('/').next().unwrap_or(""), &said_text(resource, "key"), &run.name].into_iter().map(|one| id_safe(one, "", &[])).find(|one| !one.is_empty());
    let written = resource.get("written").cloned().unwrap_or(Value::Null);
    let time_created = said_text(data, "timeCreated");
    let said = PlanSaid { id: said_id.unwrap_or_else(|| "check-plan".into()), time: Some(said_text(&written, "time")).filter(|time| !time.is_empty()).unwrap_or_else(|| time_created.clone()), time_created };
    plan_input_of(&mut run, &said)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// a plan as the app keeps it, as its resource file: two tables a side, an option set a side, a mapping
    /// of its own, and the actions given
    fn resource_of(action_list: Value, param_extra: Value) -> Value {
        let column = |logical: &str, kind: &str| json!({ "logical": logical, "name": logical.to_uppercase(), "type": kind });
        let table = |id: &str, param: &str, logical: &str, column_list: Value| {
            json!({ "id": id, "param": param, "name": logical, "versionList": [{ "number": 1, "definition": {
                "logical": logical, "name": format!("Table {logical}"), "entitySet": format!("{logical}s"), "primaryId": format!("{logical}id"), "primaryName": "new_name", "columnList": column_list } }] })
        };
        let member = |param: &str| {
            let mut kind = column("new_kind", "Picklist");
            kind["choice"] = json!("new_kind");
            let mut owner = column("new_ownerid", "Lookup");
            owner["targetList"] = json!(["new_person"]);
            table(&format!("t-{param}-member"), param, "new_member", json!([column("new_memberid", "Uniqueidentifier"), column("new_name", "String"), column("new_code", "String"), column("new_mail", "String"), kind, owner, column("new_memo", "Memo")]))
        };
        let person = |param: &str| table(&format!("t_{param}.person"), param, "new_person", json!([column("new_personid", "Uniqueidentifier"), column("new_name", "String"), column("new_mail", "String")]));
        let choice = |param: &str| json!({ "param": param, "name": "new_kind", "displayName": "Kind", "isGlobal": true, "optionList": [{ "value": 1, "label": "One" }, { "value": 2, "label": 2 }] });
        let mut param_list = vec![json!({ "id": "source", "type": "database", "database": null }), json!({ "id": "target", "type": "database", "database": null })];
        param_list.extend(param_extra.as_array().cloned().unwrap_or_default());
        json!({
            "format": "dmt.resource/1", "kind": "check-plan", "name": "Members", "key": "p_Members.1", "toolList": ["check"],
            "written": { "time": "2026-12-22T16:07:14.218+09:00", "by": "db-migration-tool", "version": "0.1.0", "folder": "real" },
            "needList": [{ "key": "mig1", "kind": "mig-plan", "name": "Legacy to Cloud" }],
            "itemList": [{ "part": "", "kind": "check-plan", "name": "Members", "lang": "json", "pathList": ["/check/plan/hp5pmpystx"], "data": {
                "format": "dmt.check-plan/3", "name": "Members", "description": "Every member", "note": "kept by hand",
                "paramList": param_list,
                "tableList": [member("source"), member("target"), person("source"), person("target")],
                "choiceList": [choice("source"), choice("target")],
                "option": { "pageSize": 200, "maxConcurrency": 2 },
                "actionList": action_list,
                "choiceMapList": [{ "key": "kinds", "name": "Kinds", "source": { "param": "source", "choice": "new_kind" }, "target": { "param": "target", "choice": "new_kind" },
                                    "optionList": [{ "source": 1, "target": 2 }, { "source": 2, "target": 1 }], "onMissing": "null" }],
                "timeCreated": "2026-12-17T17:03:45.298+09:00" } }],
        })
    }

    fn side(param: &str, table: &str) -> Value {
        json!({ "table": format!("t-{param}-{table}"), "version": 1 })
    }

    fn compare(id: &str, identify: Value, column_list: Value) -> Value {
        json!({ "kind": "row-compare", "name": format!("Members {id}"), "source": side("source", "member"), "target": side("target", "member"), "identify": identify,
                "column": { "from": "inline", "columnList": column_list }, "id": id })
    }

    fn plan_of(made: &PlanInput) -> &Value {
        &made.resource["versionList"][0]["plan"]
    }

    #[test]
    fn a_plan_of_a_file_is_one_version_of_a_versioned_plan() {
        let made = plan_resource_read(&resource_of(json!([compare("a1", json!({ "from": "inline", "by": "guid" }), json!([{ "source": "new_name", "target": "new_name", "compare": "same" }]))]), json!([]))).unwrap();
        let resource = &made.resource;
        // its id is the last part of the path it had, its version as old as the file, the plan as its document says it
        assert_eq!((text_at(resource, "format"), text_at(resource, "kind"), text_at(resource, "id"), text_at(resource, "name")), ("dmt.check-input/1", "versioned-plan", "hp5pmpystx", "Members"));
        assert_eq!((text_at(resource, "timeCreated"), text_at(resource, "timeUpdated")), ("2026-12-17T17:03:45.298+09:00", "2026-12-22T16:07:14.218+09:00"));
        assert_eq!(resource["versionList"].as_array().map(Vec::len), Some(1));
        let version = &resource["versionList"][0];
        assert_eq!((text_at(version, "time"), &version["isLocked"]), ("2026-12-22T16:07:14.218+09:00", &json!(true)));
        let plan = plan_of(&made);
        assert_eq!((text_at(plan, "name"), text_at(plan, "description"), text_at(plan, "note")), ("Members", "Every member", "kept by hand"));
        // parameters bound to nothing: the sides are called as the parameters are, and a table says no database
        assert_eq!((text_at(&plan["source"], "name"), text_at(&plan["target"], "name")), ("source", "target"));
        // the options: what a batch, a page and the attempts resolve to, then what the plan says itself
        assert_eq!(plan["option"], json!({ "batchSize": 1000, "pageSize": 200, "retryMax": 3, "maxConcurrency": 2 }));
        let action = &plan["actionList"][0];
        assert_eq!((text_at(action, "id"), text_at(action, "name"), text_at(action, "check")), ("a1", "Members a1", "row-compare"));
        assert_eq!(action["source"]["from"], json!({ "kind": "database" }));
        let table = &action["source"]["table"];
        assert_eq!((text_at(table, "logical"), text_at(table, "entitySet"), text_at(table, "primaryId"), table["columnList"].as_array().map(Vec::len)), ("new_member", "new_members", "new_memberid", Some(7)));
        assert_eq!(table["columnList"][5], json!({ "logical": "new_ownerid", "name": "NEW_OWNERID", "type": "Lookup", "targetList": ["new_person"] }));
        // the option set a column of the table uses goes with the side, a label as a text
        assert_eq!(action["target"]["choiceList"], json!([{ "name": "new_kind", "displayName": "Kind", "isGlobal": true, "optionList": [{ "value": 1, "label": "One" }, { "value": 2, "label": "2" }] }]));
        assert_eq!(action["identify"], json!({ "by": "guid" }));
        assert_eq!(action["columnList"], json!([{ "source": "new_name", "target": "new_name", "compare": "same" }]));
        assert!(made.left_out_list.is_empty());
        // the same file read again is the same plan
        assert_eq!(plan_resource_read(&resource_of(json!([compare("a1", json!({ "from": "inline", "by": "guid" }), json!([{ "source": "new_name", "target": "new_name", "compare": "same" }]))]), json!([]))).unwrap().resource, made.resource);
    }

    #[test]
    fn a_row_finds_its_row_by_a_key_or_an_expression() {
        let rule = json!([{ "source": "new_name", "target": "new_name", "compare": "same" }]);
        let made = plan_resource_read(&resource_of(
            json!([
                compare("by-key", json!({ "from": "inline", "by": "key", "columnList": [{ "source": "new_code", "target": "new_code" }, { "source": "new_mail", "target": "new_mail", "stepList": [{ "op": "lower" }, { "op": "replace", "pattern": " ", "with": "", "name": "no space" }] }] }), rule.clone()),
                compare("by-expression", json!({ "from": "inline", "by": "expression", "expression": { "op": "or", "itemList": [
                    { "source": "new_code", "target": "new_code" }, { "op": "and", "itemList": [{ "source": "new_name", "target": "new_name", "stepList": [{ "op": "trim" }] }, { "op": "not", "itemList": [{ "source": "new_mail", "target": "new_mail" }] }] }] } }), rule),
            ]),
            json!([]),
        ))
        .unwrap();
        let action_list = &plan_of(&made)["actionList"];
        // a step says its operator and its parameters, nothing else
        assert_eq!(
            action_list[0]["identify"],
            json!({ "by": "key", "columnList": [{ "source": "new_code", "target": "new_code" }, { "source": "new_mail", "target": "new_mail", "stepList": [{ "op": "lower" }, { "op": "replace", "pattern": " ", "with": "" }] }] })
        );
        assert_eq!(
            action_list[1]["identify"],
            json!({ "by": "expression", "expression": { "op": "or", "itemList": [
                { "source": "new_code", "target": "new_code" }, { "op": "and", "itemList": [{ "source": "new_name", "target": "new_name", "stepList": [{ "op": "trim" }] }, { "op": "not", "itemList": [{ "source": "new_mail", "target": "new_mail" }] }] }] } })
        );
        assert!(made.left_out_list.is_empty());
    }

    #[test]
    fn every_way_a_column_is_compared() {
        let made = plan_resource_read(&resource_of(
            json!([compare(
                "a1",
                json!({ "from": "inline", "by": "guid" }),
                json!([
                    { "source": "new_name", "target": "new_name", "compare": "same", "note": "as it is" },
                    { "source": "new_memo", "target": "new_memo", "compare": "ignore", "reason": "written anew" },
                    { "source": "new_code", "target": "new_code", "compare": "pipeline", "stepList": [{ "op": "trim" }, { "op": "upper" }], "targetStepList": [{ "op": "upper" }], "test": "contains" },
                    { "source": "new_mail", "target": "new_mail", "compare": "pipeline", "match": { "op": "or", "itemList": [
                        { "source": "new_mail", "target": "new_mail", "stepList": [{ "op": "lower" }], "as": "text" },
                        { "source": "new_ownerid", "target": "new_ownerid", "stepList": [{ "op": "lookup", "column": "new_mail" }], "targetStepList": [{ "op": "lookup", "column": "new_mail" }] }] } },
                    { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "id", "isNameChecked": true } },
                    { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "name" } },
                    { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "record", "match": { "source": "new_mail", "target": "new_mail" } } },
                    { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "value" } },
                    { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "label" } },
                    { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "from": "plan", "key": "kinds" } } },
                    { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "from": "inline", "optionList": [{ "source": 1, "target": 1 }] } } },
                    { "source": "new_name", "target": "new_name", "compare": "pipeline", "stepList": [{ "op": "abandon" }] },
                ]),
            )]),
            json!([]),
        ))
        .unwrap();
        let action = &plan_of(&made)["actionList"][0];
        assert_eq!(
            action["columnList"],
            json!([
                { "source": "new_name", "target": "new_name", "compare": "same", "note": "as it is" },
                { "source": "new_memo", "target": "new_memo", "compare": "ignore", "reason": "written anew" },
                { "source": "new_code", "target": "new_code", "compare": "pipeline", "test": "contains", "stepList": [{ "op": "trim" }, { "op": "upper" }], "targetStepList": [{ "op": "upper" }] },
                { "source": "new_mail", "target": "new_mail", "compare": "pipeline", "match": { "op": "or", "itemList": [
                    { "source": "new_mail", "target": "new_mail", "as": "text", "stepList": [{ "op": "lower" }] },
                    { "source": "new_ownerid", "target": "new_ownerid", "stepList": [{ "op": "lookup", "column": "new_mail" }], "targetStepList": [{ "op": "lookup", "column": "new_mail" }] }] } },
                { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "id", "isNameChecked": true } },
                { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "name" } },
                { "source": "new_ownerid", "target": "new_ownerid", "compare": "lookup", "lookup": { "by": "record", "match": { "source": "new_mail", "target": "new_mail" } } },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "value" } },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "label" } },
                // a mapping of the plan's own is written into the rule
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "optionList": [{ "source": 1, "target": 2 }, { "source": 2, "target": 1 }], "onMissing": "null" } } },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "optionList": [{ "source": 1, "target": 1 }], "onMissing": "fail" } } },
                // a column whose steps abandon it is not compared
                { "source": "new_name", "target": "new_name", "compare": "ignore" },
            ])
        );
        // the table the lookups by their records and the steps of a comparison refer to goes with each side, once
        for name in ["source", "target"] {
            let referred: Vec<&str> = action[name]["referredList"].as_array().unwrap().iter().map(|table| text_at(table, "logical")).collect();
            assert_eq!(referred, ["new_person"], "{name}");
        }
        // what the tool makes of it compiles without a problem of the plan
        let file_plan = json!({ "plan": { "kind": "versioned-plan", "id": "p" }, "version": null, "source": plan_of(&made)["source"], "target": plan_of(&made)["target"], "option": {}, "actionList": plan_of(&made)["actionList"], "choiceMapList": [] });
        let compiled = dmt_check::compile::plan_compile(&file_plan);
        assert_eq!((compiled.action_list.len(), compiled.error_count()), (1, 0), "{:?}", compiled.problem_list);
        assert_eq!(compiled.action_list[0].column_list.len(), 12);
    }

    #[test]
    fn a_row_count_and_the_rows_checked() {
        let mut counted = json!({ "kind": "row-count", "name": "Members counted", "source": side("source", "member"), "target": side("target", "member"), "id": "count_Members.1", "note": "every evening",
                                  "filter": { "column": "new_code", "op": "is-not-empty" }, "targetFilter": { "op": "and", "itemList": [{ "column": "new_name", "op": "contains", "value": "a" }] } });
        let mut compared = compare("a1", json!({ "from": "inline", "by": "guid" }), json!([]));
        compared["rowSet"] = json!({ "idList": ["00000000-0000-4000-8000-000000000001"], "from": { "kind": "typed" } });
        compared["batchSize"] = json!(40);
        let mut off = compare("off", json!({ "from": "inline", "by": "guid" }), json!([]));
        off["isDisabled"] = json!(true);
        let made = plan_resource_read(&resource_of(json!([counted.take(), compared, off]), json!([]))).unwrap();
        let action_list = &plan_of(&made)["actionList"];
        assert_eq!(action_list.as_array().map(Vec::len), Some(2));
        // an id the format does not take is given one it does
        assert_eq!((text_at(&action_list[0], "id"), text_at(&action_list[0], "check"), text_at(&action_list[0], "note")), ("count-members-1", "row-count", "every evening"));
        assert_eq!(action_list[0]["filter"], json!({ "column": "new_code", "op": "is-not-empty" }));
        assert_eq!(action_list[0]["targetFilter"], json!({ "op": "and", "itemList": [{ "column": "new_name", "op": "contains", "value": "a" }] }));
        assert!(action_list[0].get("identify").is_none() && action_list[0].get("columnList").is_none());
        assert_eq!((&action_list[1]["rowSet"], &action_list[1]["batchSize"]), (&json!({ "idList": ["00000000-0000-4000-8000-000000000001"] }), &json!(40)));
        // an action switched off is left out, said so
        assert_eq!(made.left_out_list, vec![json!({ "id": "off", "name": "Members off", "kind": "row-compare", "why": "switched off", "isDisabled": true })]);
    }

    #[test]
    fn what_the_file_alone_cannot_say_is_left_out_with_why() {
        let from_map = json!({ "kind": "row-compare", "name": "From the migration", "source": side("source", "member"), "target": side("target", "member"),
                               "identify": { "from": "table-map", "param": "migration", "map": "m1" }, "column": { "from": "table-map", "param": "migration", "map": "m1" }, "id": "a-map" });
        let key_gone = compare("a-key", json!({ "from": "inline", "by": "key", "columnList": [{ "source": "nowhere", "target": "new_code" }] }), json!([]));
        let step_unknown = compare("a-step", json!({ "from": "inline", "by": "guid" }), json!([{ "source": "new_code", "target": "new_code", "compare": "pipeline", "stepList": [{ "op": "map", "map": { "1": 2 } }] }]));
        let no_lookup = compare("a-name", json!({ "from": "inline", "by": "guid" }), json!([{ "source": "new_code", "target": "new_code", "compare": "lookup", "lookup": { "by": "name" } }]));
        let kept = compare(
            "a-kept",
            json!({ "from": "inline", "by": "guid" }),
            json!([
                { "source": "new_name", "target": "new_name", "compare": "same" },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "from": "mig-plan", "param": "migration", "key": "kinds" } } },
                { "source": "nowhere", "target": "new_code", "compare": "same" },
            ]),
        );
        let made = plan_resource_read(&resource_of(json!([from_map.clone(), key_gone, step_unknown, no_lookup, kept]), json!([{ "id": "migration", "type": "mig-plan", "plan": "mig1" }]))).unwrap();
        let action_list = &plan_of(&made)["actionList"];
        assert_eq!(action_list.as_array().unwrap().iter().map(|action| text_at(action, "id")).collect::<Vec<_>>(), ["a-kept"]);
        // a rule that needs what is not there is not compared, saying why; the others are
        let rule_list = &action_list[0]["columnList"];
        assert_eq!(rule_list[0], json!({ "source": "new_name", "target": "new_name", "compare": "same" }));
        assert_eq!((text_at(&rule_list[1], "compare"), text_at(&rule_list[2], "compare")), ("ignore", "ignore"));
        assert!(text_at(&rule_list[1], "reason").contains("its option set mapping kinds is not known"), "{}", rule_list[1]);
        assert_eq!(text_at(&rule_list[2], "reason"), "the source table has no column nowhere");
        let why: Vec<(&str, &str)> = made.left_out_list.iter().map(|one| (text_at(one, "id"), text_at(one, "why"))).collect();
        assert_eq!(
            why,
            [
                ("a-map", "it takes its rules from a table map of the migration plan Legacy to Cloud, which the file does not hold: copy them into the plan in the app (Localize…) and export it again"),
                ("a-key", "the source table has no column nowhere"),
                // what the plan says wrongly itself keeps its action from running, said with its column
                ("a-name", "new_code: not a lookup on both sides: a name is only known of a lookup"),
                ("a-step", "the column new_code goes through the step map, which the execution tool does not have"),
            ]
        );
        assert!(made.left_out_list.iter().all(|one| one["isDisabled"] == json!(false) && one.get("abnormal").is_none()));
        // nothing left to run: refused, saying the first of them
        let error = plan_resource_read(&resource_of(json!([from_map]), json!([{ "id": "migration", "type": "mig-plan", "plan": null }]))).unwrap_err();
        assert_eq!(
            error.message,
            "its one action cannot be run by the execution tool: From the migration: it takes its rules from a table map of the migration plan of the parameter migration, which the file does not hold: copy them into the plan in the app (Localize…) and export it again"
        );
        assert_eq!(plan_resource_read(&resource_of(json!([]), json!([]))).unwrap_err().message, "it holds no action");
    }

    #[test]
    fn one_pair_of_databases_is_run_and_a_database_is_called_as_the_file_says() {
        let mut resource = resource_of(
            json!([
                compare("a1", json!({ "from": "inline", "by": "guid" }), json!([])),
                compare("a2", json!({ "from": "inline", "by": "guid" }), json!([])),
                { "kind": "row-count", "name": "The source against itself", "source": side("source", "member"), "target": side("source", "member"), "id": "a3" },
            ]),
            json!([]),
        );
        resource["itemList"][0]["data"]["paramList"] = json!([{ "id": "source", "type": "database", "database": "db-legacy" }, { "id": "target", "type": "database", "database": "db-cloud" }]);
        resource["needList"] = json!([{ "key": "db-legacy", "kind": "database", "name": "Legacy" }]);
        resource["itemList"][0]["pathList"] = json!([]);
        let made = plan_resource_read(&resource).unwrap();
        let plan = plan_of(&made);
        // without a path, its key as the format takes an id
        assert_eq!(text_at(&made.resource, "id"), "p-members-1");
        assert_eq!((text_at(&plan["source"], "name"), text_at(&plan["target"], "name")), ("Legacy", "target"));
        assert_eq!(plan["actionList"][0]["source"]["from"], json!({ "kind": "database", "databaseName": "Legacy" }));
        assert_eq!(plan["actionList"][0]["target"]["from"], json!({ "kind": "database" }));
        assert_eq!(plan["actionList"].as_array().map(Vec::len), Some(2));
        assert_eq!(
            made.left_out_list,
            vec![json!({ "id": "a3", "name": "The source against itself", "kind": "row-count", "isDisabled": false,
                         "why": "it checks Legacy against Legacy, and the execution tool runs one pair of databases: Legacy against target here" })]
        );
    }

    #[test]
    fn what_is_no_plan_of_the_app_is_refused_saying_why() {
        let good = resource_of(json!([compare("a1", json!({ "from": "inline", "by": "guid" }), json!([]))]), json!([]));
        let changed = |change: &dyn Fn(&mut Value)| {
            let mut resource = good.clone();
            change(&mut resource);
            plan_resource_read(&resource).unwrap_err().message
        };
        assert_eq!(changed(&|one| one["format"] = json!("dmt.resource/2")), "written in the format dmt.resource/2, which this version of the tool does not read yet (it reads up to dmt.resource/1): update the tool");
        assert_eq!(changed(&|one| one["format"] = json!("dmt.pack/1")), "a resource file says the format dmt.resource/1, not dmt.pack/1");
        assert_eq!(changed(&|one| one["kind"] = json!("mig-plan")), "a migration check plan is expected here (kind check-plan), not mig-plan");
        assert_eq!(changed(&|one| one["itemList"] = json!([])), "it holds no migration check plan (itemList, its first item with its data)");
        assert_eq!(changed(&|one| one["itemList"][0]["data"]["format"] = json!("dmt.check-plan/4")), "its plan is written in the format dmt.check-plan/4, which this version of the tool does not read yet (it reads dmt.check-plan/3): update the tool");
        assert_eq!(changed(&|one| one["itemList"][0]["data"]["format"] = json!("dmt.check-plan/2")), "its plan is written in the format dmt.check-plan/2, of before a plan held its tables: open it in the app, which makes them, and export it again");
        assert_eq!(changed(&|one| one["itemList"][0]["data"]["option"] = json!({ "speed": 3 })), "its plan cannot be read: a check plan has no option speed: ['batchSize', 'maxConcurrency', 'pageSize', 'retryMax', 'sampleMax', 'workerCheckMaxSec']");
        // an action of no table of the plan is left out, and with it nothing is left
        assert!(changed(&|one| one["itemList"][0]["data"]["tableList"] = json!([])).starts_with("its one action cannot be run by the execution tool: Members a1: the source table"));
    }

    #[test]
    fn nothing_is_made_on_the_disk() {
        let store = store_of_nothing().unwrap();
        let root = store.project.root.clone();
        let document = document_of(&resource_of(json!([compare("a1", json!({ "from": "inline", "by": "guid" }), json!([]))]), json!([]))["itemList"][0]["data"]);
        let mut run = PlanRun::of(&store, &document).unwrap();
        plan_input_of(&mut run, &PlanSaid { id: "p".into(), ..Default::default() }).unwrap();
        assert!(!root.exists(), "{} was made", root.display());
    }
}
