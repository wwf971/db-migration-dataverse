//! The actions of a check plan written (`dmt/check/check_plan.py`: action_check, action_write, _action_add,
//! plan_action_*): an action as it may be written, put into the plan with what it expects of its tables, the
//! tables it names to take taken into the plan, the tables its lookups by record refer to copied in.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::ids::id_new;
use dmt_core::plan::document::PlanDocument;
use dmt_core::plan::table::{choice_used_of, table_new, version_get};
use dmt_core::plan::take::{choice_take, read_table, side_check, side_definition, sides_take, table_put};
use dmt_core::resource::Store;
use dmt_etl::filter::filter_check;
use dmt_logic as logic;

use crate::depend::expect_update;
use crate::plan::{option_resolve, plan_get, plan_open, plan_resolve};
use crate::resolve::{ACTION_KIND_LIST, PlanResolver, resolvable_check};
use crate::rowset::row_set_check;
use crate::rule::{identify_check, rule_check, rule_list_propose};

const RULE_FROM_LIST: [&str; 2] = ["inline", "table-map"];

/// an action as it may be written: refused otherwise. Answers it in its full form
pub fn action_check(action: &Value) -> Result<Value> {
    if !action.is_object() {
        return Err(invalid("an action is { kind, source: { table, version }, target: { table, version }, ... }"));
    }
    let kind = Some(text_at(action, "kind")).filter(|one| !one.is_empty()).unwrap_or("row-compare").to_string();
    if !ACTION_KIND_LIST.contains(&kind.as_str()) {
        return Err(invalid(format!("an action is one of {}", ACTION_KIND_LIST.join(", "))));
    }
    let mut out = Map::new();
    out.insert("kind".into(), json!(kind));
    out.insert("name".into(), json!(action.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()));
    for side in ["source", "target"] {
        out.insert(side.into(), side_check(action.get(side).unwrap_or(&Value::Null), side, "action")?);
    }
    for key in ["filter", "targetFilter"] {
        let node = action.get(key).cloned().unwrap_or(Value::Null);
        if !logic::is_empty(&node) {
            if let Some(problem) = filter_check(&node, None).into_iter().find(|one| one.level == "error") {
                return Err(invalid(problem.message));
            }
            out.insert(key.into(), node);
        }
    }
    // which rows of the source are read: a set given by their ids, instead of every row of its table
    if let Some(row_set) = action.get("rowSet").filter(|one| !one.is_null() && one.as_str() != Some("") && one.as_object().is_none_or(|map| !map.is_empty())) {
        if kind != "row-compare" {
            return Err(invalid("a set of rows is of a row comparison: a row count counts its two tables whole"));
        }
        out.insert("rowSet".into(), row_set_check(row_set)?);
    }
    if kind == "row-compare" {
        for key in ["identify", "column"] {
            let said = action.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let source = Some(text_at(&said, "from")).filter(|one| !one.is_empty()).unwrap_or("inline");
            if !RULE_FROM_LIST.contains(&source) {
                return Err(invalid(format!("{key}.from is one of {}", dmt_core::plan::table::python_list(&RULE_FROM_LIST))));
            }
            if source == "table-map" {
                if !truthy(said.get("param")) || !truthy(said.get("map")) {
                    return Err(invalid(format!("{key} taken from a table map names the parameter of the migration plan and the map: {{ from: table-map, param, map }}")));
                }
                out.insert(key.into(), json!({ "from": "table-map", "param": text_of(&said["param"]), "map": text_of(&said["map"]) }));
            } else if key == "identify" {
                let mut made = Map::new();
                made.insert("from".into(), json!("inline"));
                made.extend(identify_check(&said)?.as_object().cloned().unwrap_or_default());
                out.insert(key.into(), Value::Object(made));
            } else {
                let rule_list = list_at(&said, "columnList").iter().map(rule_check).collect::<Result<Vec<_>>>()?;
                out.insert(key.into(), json!({ "from": "inline", "columnList": rule_list }));
            }
        }
        if let Some(size) = action.get("batchSize").filter(|one| !one.is_null() && one.as_str() != Some("")) {
            if !size.as_i64().is_some_and(|number| (1..=100000).contains(&number)) || size.is_boolean() || size.is_f64() {
                return Err(invalid("the batch size of an action is a whole number from 1 to 100000"));
            }
            out.insert("batchSize".into(), size.clone());
        }
    }
    if truthy(action.get("isDisabled")) {
        out.insert("isDisabled".into(), json!(true));
    }
    if let Some(note) = action.get("note").filter(|one| truthy(Some(one))) {
        out.insert("note".into(), json!(text_of(note)));
    }
    Ok(Value::Object(out))
}

/// the tables the lookups of an action compared by their records refer to, copied into the plan from the
/// databases as read when it has them not
fn referred_take(data: &mut Value, resolver: &mut PlanResolver, action: &Value) {
    for rule in action.get("column").map(|one| list_at(one, "columnList").to_vec()).unwrap_or_default() {
        let lookup = rule.get("lookup").cloned().unwrap_or_else(|| json!({}));
        if text_at(&lookup, "by") != "record" {
            continue;
        }
        for side in ["source", "target"] {
            let reference = action.get(side).cloned().unwrap_or_else(|| json!({}));
            let table = resolver.base.tables.get(&reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()).cloned();
            let version = table.as_ref().and_then(|table| version_get(table, reference.get("version")).cloned());
            let column = version.as_ref().and_then(|version| list_at(&version["definition"], "columnList").iter().find(|one| one.get("logical") == rule.get(side) && rule.get(side).is_some()).cloned());
            let named = lookup
                .get("table")
                .and_then(|one| one.get(side))
                .filter(|one| truthy(Some(one)))
                .map(text_of)
                .or_else(|| column.as_ref().and_then(|column| list_at(column, "targetList").first().map(text_of)))
                .unwrap_or_default();
            let Some(table) = table else { continue };
            let param = text_at(&table, "param").to_string();
            if named.is_empty() || resolver.base.tables.find(&param, &named).is_some() {
                continue;
            }
            let Ok((read, read_from)) = read_table(&mut resolver.base, &param, "", &named) else { continue };
            let Ok(made) = table_new(&param, &read, Some(&read_from), "a lookup refers to it", "") else { continue };
            if table_put(data, &mut resolver.base, made, "", "").is_ok() {
                choice_take(data, &mut resolver.base, &param, &choice_used_of(Some(&read)), "", "");
            }
        }
    }
}

/// an action put into the plan (replacing the one of its id, else last): its sides tables of the plan, the
/// tables its lookups by record refer to copied in, what it expects of what it reads written by the plan
pub fn action_write(data: &mut Value, resolver: &mut PlanResolver, aid: &str, action: &Value, is_accepted: bool) -> Result<Value> {
    let before = list_at(data, "actionList").iter().find(|one| text_at(one, "id") == aid).cloned();
    let action = sides_take(data, &mut resolver.base, action, false)?;
    referred_take(data, resolver, &action);
    let mut table_by: Map<String, Value> = Map::new();
    for side in ["source", "target"] {
        table_by.insert(side.into(), side_definition(&resolver.base, action.get(side)).unwrap_or(Value::Null));
    }
    let mut written = Map::new();
    written.insert("id".into(), json!(aid));
    for (key, value) in action.as_object().into_iter().flatten() {
        if !["id", "expect", "tableBySide"].contains(&key.as_str()) {
            written.insert(key.clone(), value.clone());
        }
    }
    let expect_before = before.as_ref().unwrap_or(&action).get("expect").cloned();
    let expect = expect_update(expect_before.as_ref(), &Value::Object(written.clone()), &table_by, None, is_accepted);
    written.insert("expect".into(), expect);
    let written = Value::Object(written);
    let mut action_list = list_at(data, "actionList").to_vec();
    if before.is_some() {
        for one in action_list.iter_mut() {
            if text_at(one, "id") == aid {
                *one = written.clone();
            }
        }
    } else {
        action_list.push(written.clone());
    }
    data["actionList"] = json!(action_list);
    Ok(written)
}

/// the columns left out when the columns of two tables are matched: what is said, else the config of the
/// workspace, else the default
fn column_exclude_list(store: &Store, said: Option<&Value>) -> Result<Vec<String>> {
    if let Some(said) = said.filter(|one| !one.is_null()) {
        let Some(list) = said.as_array().filter(|list| list.iter().all(Value::is_string)) else {
            return Err(invalid("the columns left out are a list of logical or display names"));
        };
        return Ok(list.iter().map(|one| text_of(one).trim().to_string()).filter(|one| !one.is_empty()).collect());
    }
    let mut project = store.project.clone();
    if let Ok(config) = dmt_core::app_config::AppConfig::open(&mut project).and_then(|config| config.get()) {
        if let Some(Value::Array(list)) = config.get("value").and_then(|value| value.get("check.columnMatchExcludeList")) {
            return Ok(list.iter().map(text_of).collect());
        }
    }
    Ok(crate::rule::EXCLUDE_DEFAULT.iter().map(|one| one.to_string()).collect())
}

fn action_add_into(store: &Store, data: &mut Value, resolver: &mut PlanResolver, add: &Value) -> Result<Vec<String>> {
    let mut made: Vec<(String, Value)> = Vec::new();
    if text_at(add, "from") == "table-map" {
        return Err(dmt_core::api::pass_on("actions taken from the table maps of a migration plan"));
    } else if truthy(add.get("action")) {
        let action = action_check(&add["action"])?;
        made.push((id_new(), sides_take(data, &mut resolver.base, &action, false)?));
    } else {
        let pair_list: Vec<Value> = match add.get("pairList").filter(|one| !one.is_null()) {
            Some(Value::Array(list)) if !list.is_empty() => list.clone(),
            Some(_) => return Err(invalid("actions of pairs of tables name their pairs: pairList: [{ source, target }], each side a table of the plan { table } or one to take { param, table }")),
            None => vec![json!({ "source": add.get("source"), "target": add.get("target") })],
        };
        let is_matched = add.get("isColumnMatched") != Some(&Value::Bool(false));
        let exclude_list = if is_matched { column_exclude_list(store, add.get("columnExcludeList"))? } else { Vec::new() };
        for pair in pair_list {
            let kind = Some(text_at(add, "kind")).filter(|one| !one.is_empty()).unwrap_or("row-compare");
            let checked = action_check(&json!({ "kind": kind, "source": pair.get("source"), "target": pair.get("target") }))?;
            let mut action = sides_take(data, &mut resolver.base, &checked, false)?;
            if text_at(&action, "kind") == "row-compare" {
                let readable = |resolver: &mut PlanResolver, reference: Option<&Value>| {
                    let definition = side_definition(&resolver.base, reference)?;
                    let table_id = reference.and_then(|one| one.get("table")).map(text_of).unwrap_or_default();
                    let param = resolver.base.tables.get(&table_id).map(|table| text_at(table, "param").to_string())?;
                    Some(resolver.base.readable_of(&param, &definition))
                };
                let source = readable(resolver, action.get("source"));
                let target = readable(resolver, action.get("target"));
                let (Some(source), Some(target)) = (source, target) else {
                    return Err(invalid("an action of a pair of tables reads two tables of the plan"));
                };
                let rule_list = if is_matched { rule_list_propose(&source, &target, Some(&exclude_list)) } else { Vec::new() };
                action["column"] = json!({ "from": "inline", "columnList": rule_list });
            }
            made.push((id_new(), action));
        }
    }
    let mut id_list = Vec::new();
    for (aid, action) in made {
        action_write(data, resolver, &aid, &action, false)?;
        id_list.push(aid);
    }
    Ok(id_list)
}

fn resolver_of<'a>(store: &'a Store, data: &Value) -> Result<PlanResolver<'a>> {
    let option = option_resolve(store, data.get("option"))?;
    let map_by: Map<String, Value> = crate::plan::choice_map_list_of(data).into_iter().collect();
    Ok(PlanResolver::new(store, list_at(data, "paramList"), map_by, option, list_at(data, "tableList"), list_at(data, "choiceList")))
}

fn plan_here(store: &Store, plan: &PlanDocument) -> Result<()> {
    crate::plan::here_check(store, &plan.id, &plan.data)
}

/// actions added to a plan: written whole, or one per pair of tables with its rules proposed
pub fn plan_action_add(store: &mut Store, pid: &str, add: &Value) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    plan_here(store, &plan)?;
    let mut data = plan.data.clone();
    let added = {
        let mut resolver = resolver_of(store, &data)?;
        action_add_into(store, &mut data, &mut resolver, add)?
    };
    resolvable_check(&data)?;
    plan.data = data;
    plan.write(store, "actions added")?;
    let mut out = plan_get(store, pid, "")?;
    out["addedList"] = json!(added);
    Ok(out)
}

/// one action as its form reads it: as written, as resolved, its problems, what it expects and its two tables
/// with the option sets their columns use
pub fn plan_action_get(store: &Store, pid: &str, aid: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    plan_here(store, &plan)?;
    let found = list_at(&plan.data, "actionList").iter().find(|one| text_at(one, "id") == aid).cloned().ok_or_else(|| not_found(format!("the plan has no action {aid}")))?;
    let action = Value::Object(found.as_object().into_iter().flatten().filter(|(key, _)| *key != "id").map(|(key, value)| (key.clone(), value.clone())).collect());
    let mut resolver = resolver_of(store, &plan.data)?;
    resolver.param_describe_list();
    let before = resolver.base.problem_list.len();
    let abnormal_before = resolver.base.abnormal_list.len();
    let spec = resolver.action_resolve(aid, &action);
    let mut table = Map::new();
    let mut choice = Map::new();
    for side in ["source", "target"] {
        let definition = side_definition(&resolver.base, action.get(side));
        let table_id = action.get(side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let param = resolver.base.tables.get(&table_id).map(|one| text_at(one, "param").to_string()).unwrap_or_default();
        let used = choice_used_of(definition.as_ref());
        choice.insert(side.into(), json!(resolver.base.choice_by(&param).into_iter().filter(|(name, _)| used.contains(name)).map(|(_, one)| one).collect::<Vec<_>>()));
        table.insert(side.into(), definition.unwrap_or(Value::Null));
    }
    Ok(json!({
        "id": aid, "plan": pid, "action": action, "tableBySide": crate::plan::table_by_side_of(&resolver, &action),
        "resolved": spec.as_ref().map(crate::plan::spec_summary), "isRunnable": spec.is_some(),
        "isLeftOut": !resolver.base.left_out_why.is_empty(), "leftOutWhy": resolver.base.left_out_why,
        "problemList": resolver.base.problem_list[before..].to_vec(), "dependList": dmt_core::plan::depend::abnormality_group_list(&resolver.base.abnormal_list[abnormal_before..], "action"),
        "table": table, "choice": choice,
    }))
}

/// an action written whole
pub fn plan_action_set(store: &mut Store, pid: &str, aid: &str, action: &Value) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    plan_here(store, &plan)?;
    if !list_at(&plan.data, "actionList").iter().any(|one| text_at(one, "id") == aid) {
        return Err(not_found(format!("the plan has no action {aid}")));
    }
    let checked = action_check(action)?;
    let mut data = plan.data.clone();
    {
        let mut resolver = resolver_of(store, &data)?;
        action_write(&mut data, &mut resolver, aid, &checked, false)?;
    }
    resolvable_check(&data)?;
    plan.data = data;
    plan.write(store, &format!("action {aid}"))?;
    plan_action_get(store, pid, aid)
}

/// an action taken out of its plan
pub fn plan_action_remove(store: &mut Store, pid: &str, aid: &str) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    plan_here(store, &plan)?;
    if !list_at(&plan.data, "actionList").iter().any(|one| text_at(one, "id") == aid) {
        return Err(not_found(format!("the plan has no action {aid}")));
    }
    let kept: Vec<Value> = list_at(&plan.data, "actionList").iter().filter(|one| text_at(one, "id") != aid).cloned().collect();
    plan.data["actionList"] = json!(kept);
    plan.write(store, "action removed")?;
    plan_get(store, pid, "")
}

/// the plan resolved, for whoever reads its specs (an execution made of it)
pub fn plan_specs(store: &Store, data: &Value) -> Result<Map<String, Value>> {
    Ok(plan_resolve(store, data)?.spec_by_id)
}
