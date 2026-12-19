//! The actions of a check plan written (`dmt/check/check_plan.py`: action_check, action_write, _action_add,
//! plan_action_*): an action as it may be written, put into the plan with what it expects of its tables, the
//! tables it names to take taken into the plan, the tables its lookups by record refer to copied in.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_core::plan::table::python_str;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::ids::id_new;
use dmt_core::plan::document::PlanDocument;
use dmt_core::plan::table::{choice_used_of, table_new, version_get, version_latest};
use dmt_core::plan::take::{choice_take, read_table, side_check, side_definition, sides_take, table_put};
use dmt_core::resource::Store;
use dmt_check::pipeline::pipeline_table_list;
use dmt_etl::filter::filter_check;
use dmt_logic as logic;

use crate::depend::expect_update;
use crate::plan::{option_resolve, plan_get, plan_open, plan_resolve};
use crate::resolve::{ACTION_KIND_LIST, MigSaved, PARAM_MIG_PLAN, PlanResolver};
use crate::rowset::row_set_check;
use crate::rule::{identify_check, identify_of_table_map, rule_check, rule_list_of_table_map, rule_list_propose};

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

/// a table a lookup refers to, copied into the plan from its database as read, when the plan has it not
fn referred_put(data: &mut Value, resolver: &mut PlanResolver, param: &str, named: &str) {
    if resolver.base.tables.find(param, named).is_some() {
        return;
    }
    let Ok((read, read_from)) = read_table(&mut resolver.base, param, "", named) else { return };
    let Ok(made) = table_new(param, &read, Some(&read_from), "a lookup refers to it", "") else { return };
    if table_put(data, &mut resolver.base, made, "", "").is_ok() {
        choice_take(data, &mut resolver.base, param, &choice_used_of(Some(&read)), "", "");
    }
}

/// the tables the lookups of an action compared by their records refer to, copied into the plan from the
/// databases as read when it has them not
fn referred_take(data: &mut Value, resolver: &mut PlanResolver, action: &Value) {
    for rule in action.get("column").map(|one| list_at(one, "columnList").to_vec()).unwrap_or_default() {
        if text_at(&rule, "compare") == "pipeline" {
            // the tables its steps read records of, one after another: which table the second lookup refers to is known
            // once the first is there
            for side in ["source", "target"] {
                let reference = action.get(side).cloned().unwrap_or_else(|| json!({}));
                let Some(table) = resolver.base.tables.get(&reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()).cloned() else { continue };
                let param = text_at(&table, "param").to_string();
                let own = version_get(&table, reference.get("version")).cloned().unwrap_or_else(|| version_latest(&table).clone());
                let named_list = pipeline_table_list(&rule, side, &mut |named, logical| {
                    let version = match named {
                        None => own.clone(),
                        Some(named) => {
                            referred_put(data, resolver, &param, named);
                            resolver.base.tables.find(&param, named).map(|table| version_latest(table).clone()).unwrap_or(Value::Null)
                        }
                    };
                    version.get("definition").and_then(|definition| list_at(definition, "columnList").iter().find(|one| text_at(one, "logical") == logical).cloned())
                });
                for named in named_list {
                    referred_put(data, resolver, &param, &named);
                }
            }
            continue;
        }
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
            if !named.is_empty() {
                referred_put(data, resolver, &param, &named);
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
    // the rules an action taking them from a table map means: what it names
    let mut rule_list = None;
    if action.get("column").is_some_and(|said| text_at(said, "from") == "table-map") && !table_by["source"].is_null() && !table_by["target"].is_null() {
        if let Some((mig, view)) = resolver.table_map(&action["column"], "action") {
            rule_list = Some(rule_list_of_table_map(&view, &table_by["source"], &table_by["target"], &mig.view_by_target(), &python_str(action["column"].get("param"))).0);
        }
    }
    let expect_before = before.as_ref().unwrap_or(&action).get("expect").cloned();
    let expect = expect_update(expect_before.as_ref(), &Value::Object(written.clone()), &table_by, rule_list.as_deref(), is_accepted);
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
    dmt_core::suggest::column_exclude_list(&store.project, said)
}

pub(crate) fn action_add_into(store: &Store, data: &mut Value, resolver: &mut PlanResolver, add: &Value) -> Result<Vec<String>> {
    let mut made: Vec<(String, Value)> = Vec::new();
    if text_at(add, "from") == "table-map" {
        let param_id = add.get("param").filter(|one| truthy(Some(one))).map(python_str_of).unwrap_or_default();
        let param = list_at(data, "paramList").iter().find(|one| text_at(one, "id") == param_id && text_at(one, "type") == PARAM_MIG_PLAN).cloned();
        let Some(plan_id) = param.as_ref().and_then(|one| one.get("plan")).filter(|one| truthy(Some(one))).map(text_of) else {
            return Err(invalid(format!("the plan has no migration plan parameter {param_id} bound to a migration plan")));
        };
        let mig = MigSaved::open(store, &plan_id)?;
        let side_source = database_param_of(data, &mig.database_of("source"), "source");
        let side_target = database_param_of(data, &mig.database_of("target"), "target");
        for (key, found) in [("source", &side_source), ("target", &side_target)] {
            if found.is_none() {
                return Err(invalid(format!("the plan has no database parameter of the {key} of the migration plan {}: add it first", mig.name)));
            }
        }
        for map_id in add.get("mapList").and_then(Value::as_array).into_iter().flatten().map(python_str_of) {
            let view = mig.view_of(&map_id).cloned().ok_or_else(|| not_found(format!("the migration plan has no table map {map_id}")))?;
            let label = view.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| map_id.clone());
            if !truthy(view.get("target")) || truthy(view.get("isSkipped")) {
                return Err(invalid(format!("{label} is not migrated by the migration plan: there is nothing to check it against")));
            }
            if Some(text_at(&view, "match")).filter(|one| !one.is_empty()).unwrap_or("guid") == "pair" {
                return Err(invalid(format!("{label}: the rows of an N:N relationship are not checked yet")));
            }
            let reference = json!({ "from": "table-map", "param": param_id, "map": map_id });
            let action = json!({ "kind": "row-compare", "name": "", "source": { "param": side_source, "table": view["source"] }, "target": { "param": side_target, "table": view["target"] },
                                 "identify": reference, "column": reference });
            made.push((id_new(), sides_take(data, &mut resolver.base, &action, false)?));
        }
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

/// the resolver of the data of a plan
pub fn resolver_of<'a>(store: &'a Store, data: &Value) -> Result<PlanResolver<'a>> {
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

fn python_str_of(value: &Value) -> String {
    python_str(Some(value))
}

/// the database parameter of the plan bound to a database: the one preferred when it is, else the first
pub(crate) fn database_param_of(data: &Value, database: &str, prefer: &str) -> Option<String> {
    let found: Vec<String> = list_at(data, "paramList").iter().filter(|one| text_at(one, "type") == "database" && one.get("database").and_then(Value::as_str) == Some(database)).map(|one| text_of(&one["id"])).collect();
    if found.iter().any(|one| one == prefer) { Some(prefer.to_string()) } else { found.into_iter().next() }
}

/// what an action takes from a table map written into it: its rules and how rows are found, as the map means
/// them now
pub(crate) fn action_inline(data: &mut Value, resolver: &mut PlanResolver, aid: &str) -> Result<()> {
    let found = list_at(data, "actionList").iter().find(|one| text_at(one, "id") == aid).cloned().ok_or_else(|| not_found(format!("the plan has no action {aid}")))?;
    let action = Value::Object(found.as_object().into_iter().flatten().filter(|(key, _)| *key != "id").map(|(key, value)| (key.clone(), value.clone())).collect());
    let spec = resolver.action_resolve(aid, &action);
    let mut next = action.clone();
    for key in ["identify", "column"] {
        let said = action.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        if text_at(&said, "from") != "table-map" {
            continue;
        }
        let Some((_, view)) = resolver.table_map(&said, "action") else {
            let message = resolver.base.problem_list.last().map(|one| text_at(one, "message").to_string()).unwrap_or_default();
            return Err(invalid(message));
        };
        if key == "identify" {
            let mut made = Map::new();
            made.insert("from".into(), json!("inline"));
            made.extend(identify_of_table_map(&view)?.as_object().cloned().unwrap_or_default());
            next[key] = Value::Object(made);
        } else {
            let Some(rule_list) = spec.as_ref().and_then(|one| one.get("ruleList")).cloned() else {
                let name = action.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| aid.to_string());
                return Err(invalid(format!("the action {name} cannot be resolved as it is: see its problems")));
            };
            next[key] = json!({ "from": "inline", "columnList": rule_list });
        }
    }
    action_write(data, resolver, aid, &action_check(&next)?, false)?;
    Ok(())
}

/// what an action takes from a table map written into it (its rules, how rows are found), so it can be changed
pub fn plan_action_inline(store: &mut Store, pid: &str, aid: &str) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    plan_here(store, &plan)?;
    if !list_at(&plan.data, "actionList").iter().any(|one| text_at(one, "id") == aid) {
        return Err(not_found(format!("the plan has no action {aid}")));
    }
    let mut data = plan.data.clone();
    {
        let mut resolver = resolver_of(store, &data)?;
        action_inline(&mut data, &mut resolver, aid)?;
    }
    plan.data = data;
    plan.write(store, "rules written into the action")?;
    plan_action_get(store, pid, aid)
}

/// the table maps of a migration plan parameter, each with whether it can be checked, and its option set mappings
pub fn plan_table_map_list(store: &Store, pid: &str, param: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let resolver = resolver_of(store, &plan.data)?;
    let Some(mig) = resolver.mig_plan(param) else {
        return Err(invalid(format!("the plan has no migration plan parameter {param} bound to a migration plan that is there")));
    };
    let used: Vec<Value> = list_at(&plan.data, "actionList")
        .iter()
        .filter(|action| action.get("column").and_then(|said| said.get("param")).and_then(Value::as_str) == Some(param))
        .map(|action| action["column"].get("map").cloned().unwrap_or(Value::Null))
        .collect();
    let map_list: Vec<Value> = mig
        .view_list
        .iter()
        .map(|one| {
            let match_said = Some(text_at(one, "match")).filter(|value| !value.is_empty()).unwrap_or("guid");
            let reason = if truthy(one.get("isSkipped")) {
                "not migrated"
            } else if !truthy(one.get("target")) {
                "no target table yet"
            } else if match_said == "pair" {
                "an N:N relationship: not checked yet"
            } else {
                ""
            };
            let or_empty = |key: &str| one.get(key).filter(|value| truthy(Some(value))).cloned().unwrap_or(json!(""));
            json!({ "id": one["id"], "name": or_empty("name"), "source": or_empty("source"), "target": or_empty("target"), "match": match_said,
                    "columnCount": list_at(one, "columnList").len(), "isUsed": used.contains(&one["id"]), "reason": reason })
        })
        .collect();
    let choice_map_list: Vec<Value> = dmt_migration::plan::choice_map_list_of(&mig.data)
        .into_iter()
        .map(|(key, one)| {
            let name = one.get("name").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!(key));
            json!({ "key": key, "name": name, "source": one.get("source").and_then(|side| side.get("choice")), "target": one.get("target").and_then(|side| side.get("choice")) })
        })
        .collect();
    Ok(json!({ "tableMapList": map_list, "choiceMapList": choice_map_list }))
}
