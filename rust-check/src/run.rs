//! A check action run as the function it is, nothing kept (`action_run_once` of `dmt/check/check_action.py`,
//! `spec_of_anonymous` of `check_plan.py`, `check/plan/action/run` and `check/action/run` of `api_check.py`):
//! an action given with everything it needs (its parameters, tables, option sets, maps, options) compiled, its
//! batches cut and run one after the other, its receipt answered. With rowMax, the first rows alone, as one
//! batch: a trial.

use serde_json::{Map, Value, json};
use std::sync::Arc;

use dmt_base::error::{Result, external, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::action::{TargetIndex, id_list_cut, source_cut, target_index_build};
use dmt_core::api::pass_on;
use dmt_core::plan::take::sides_take;
use dmt_core::resource::Store;
use dmt_driver::Stop;
use dmt_driver::webapi::Driver;

use crate::action::action_check;
use crate::exec::{batch_execute, batch_list_of, connection_of, index_file_of};
use crate::plan::{document_of, option_resolve, param_check_list};
use crate::receipt::receipt_build;
use crate::resolve::PlanResolver;
use crate::spec::{KIND_ROW_COMPARE, action_spec_of, identify_reads_target, table_set_of};

/// An action given with everything it needs and kept nowhere: { paramList, tableList?, choiceList?,
/// choiceMapList?, option?, action }. Answers its spec, the parameters described, the problems of the plan
fn spec_of_anonymous(store: &Store, said: &Value) -> Result<(Value, Vec<Value>, Value, Vec<Value>)> {
    let checked = param_check_list(store, list_at(said, "paramList"))?;
    let option = option_resolve(store, said.get("option"))?;
    let map_by: Map<String, Value> = list_at(said, "choiceMapList").iter().map(|one| (dmt_core::plan::table::python_str(one.get("key")), one.clone())).collect();
    let mut resolver = PlanResolver::new(store, &checked, map_by, option.clone(), list_at(said, "tableList"), list_at(said, "choiceList"));
    let param_list = resolver.param_describe_list();
    let action = said.get("action").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let mut holder = document_of(&json!({ "paramList": checked, "tableList": list_at(said, "tableList"), "choiceList": list_at(said, "choiceList") }));
    let mut taken = sides_take(&mut holder, &mut resolver.base, &action_check(&action)?, false)?;
    if let Some(expect) = action.get("expect").filter(|one| truthy(Some(one))) {
        taken["expect"] = expect.clone();
    }
    let spec = resolver.action_resolve("action", &taken);
    let error = resolver.base.problem_list.iter().find(|one| text_at(one, "level") == "error").cloned();
    let Some(spec) = spec.filter(|_| error.is_none()) else {
        let (at, message) = match &error {
            Some(first) => (text_at(first, "where").to_string(), text_at(first, "message").to_string()),
            None => ("action".to_string(), if resolver.base.left_out_why.is_empty() { "it cannot be resolved".to_string() } else { resolver.base.left_out_why.clone() }),
        };
        return Err(invalid(format!("{at}: {message}")));
    };
    for side in ["source", "target"] {
        let param = text_at(&spec[side], "param");
        if let Some(why) = resolver.base.param_unrunnable.get(param) {
            return Err(invalid(text_of(why)));
        }
    }
    Ok((spec, param_list, option, resolver.base.problem_list.clone()))
}

/// the way to the database of a parameter for one run: its connection, or the first of its pool
fn driver_of_param(store: &Store, param: &Value, stop: &Stop) -> Result<Driver> {
    let connection_id = if truthy(param.get("pool")) {
        let pool = store.pool_get(&text_of(&param["pool"]))?;
        let Some(first) = list_at(&pool, "connectionList").first().map(text_of) else {
            return Err(invalid(format!("the pool {} holds no connection", text_of(&pool["name"]))));
        };
        first
    } else {
        param.get("connection").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
    };
    let raw = store.connection_raw(&connection_id)?;
    let method = raw.get("method").map(text_of).filter(|one| !one.is_empty()).unwrap_or_else(|| "webapi".into());
    let auth = raw.get("auth").map(|auth| text_at(auth, "kind").to_string()).unwrap_or_default();
    if method != "local" && method != "webapi" {
        return Err(pass_on(format!("a connection of the method {method}")));
    }
    if method == "webapi" && auth == "entra-user" {
        return Err(pass_on("a connection signed in as a person (entra-user): its tokens are python's"));
    }
    let connection = Arc::new(connection_of(store, &connection_id)?);
    Driver::new(connection, stop.clone()).map_err(|error| external(format!("the connection {connection_id} cannot be opened: {}", error.message)))
}

/// An action run as the function it is: prepared, every batch done one after the other, its receipt answered,
/// nothing kept. row_max: the first rows alone, as one batch
fn action_run_once(store: &Store, spec: &Value, param_list: &[Value], option: &Value, row_max: Option<usize>) -> Result<Value> {
    let stop = Stop::new();
    let param_of = |side: &str| param_list.iter().find(|one| one.get("id") == spec[side].get("param")).cloned().unwrap_or(Value::Null);
    let source = driver_of_param(store, &param_of("source"), &stop)?;
    let same = spec["source"].get("param") == spec["target"].get("param");
    let target_own;
    let target = if same {
        &source
    } else {
        target_own = driver_of_param(store, &param_of("target"), &stop)?;
        &target_own
    };
    let action = action_spec_of(spec, 1);
    let table = table_set_of(spec);
    let failed = |error: dmt_driver::DriverError| Err::<Value, _>(dmt_base::error::Error::new(-1, format!("DriverError: {}", error.message)));
    let page_size = option.get("pageSize").and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(500) as usize;
    let mut prepared = Map::new();
    let mut index = TargetIndex::None;
    let is_compare = action.kind == KIND_ROW_COMPARE;
    if is_compare && row_max.is_some_and(|most| most > 0) {
        let mut batch = Map::new();
        batch.insert("index".into(), json!(0));
        batch.insert("count".into(), json!(1));
        batch.insert("lo".into(), Value::Null);
        batch.insert("hi".into(), Value::Null);
        if let Some(id_list) = &action.row_set {
            let cut = id_list_cut(id_list, id_list.len());
            batch.insert("idList".into(), json!(cut.batch_list.first().and_then(|one| one.id_list.clone()).unwrap_or_default()));
        }
        prepared.insert("rowCount".into(), Value::Null);
        prepared.insert("batchList".into(), json!([Value::Object(batch)]));
    } else if is_compare {
        let cut = match source_cut(&action, &source, &table.source, &stop) {
            Ok(cut) => cut,
            Err(error) => return failed(error),
        };
        prepared.insert("rowCount".into(), json!(cut.row_count));
        prepared.insert("batchList".into(), json!(batch_list_of(&cut.batch_list)));
    } else {
        prepared.insert("rowCount".into(), Value::Null);
        prepared.insert("batchList".into(), json!([{ "index": 0, "count": 1, "lo": null, "hi": null }]));
    }
    if is_compare && identify_reads_target(spec) {
        index = match target_index_build(&action, target, &table.target, &stop) {
            Ok(index) => index,
            Err(error) => return failed(error),
        };
        prepared.insert("keyIndex".into(), index_file_of(&index));
    }
    let prepared = Value::Object(prepared);
    let row_max = if is_compare { row_max.filter(|most| *most > 0) } else { None };
    let mut outcome_by: Vec<(i64, Vec<Value>)> = Vec::new();
    let mut state_list = Vec::new();
    for batch in list_at(&prepared, "batchList") {
        let (result, outcome_list) = match batch_execute(&action, &table, batch, &source, target, &index, page_size, &stop, row_max) {
            Ok(found) => found,
            Err(dmt_check::action::BatchError::Driver(error)) => return failed(error),
            Err(dmt_check::action::BatchError::Other(message)) => return Err(dmt_base::error::Error::new(-1, message)),
            Err(dmt_check::action::BatchError::Stopped) => return Err(dmt_base::error::Error::new(-1, "Cancelled: ")),
        };
        let number = batch.get("index").and_then(Value::as_i64).unwrap_or(0);
        outcome_by.push((number, outcome_list));
        state_list.push(json!({ "index": number, "state": "done", "result": result }));
    }
    let sample_max = option.get("sampleMax").and_then(Value::as_u64).unwrap_or(100) as usize;
    let outcome_of = |number: i64| outcome_by.iter().find(|(one, _)| *one == number).map(|(_, list)| list.clone()).unwrap_or_default();
    Ok(receipt_build(spec, Some(&prepared), &state_list, &outcome_of, sample_max, None, None))
}

fn run(store: &Store, said: &Value, row_max: Option<i64>) -> Result<Value> {
    let (spec, param_list, option, problem_list) = spec_of_anonymous(store, said)?;
    let receipt = action_run_once(store, &spec, &param_list, &option, row_max.map(|most| most.max(0) as usize))?;
    Ok(json!({ "receipt": receipt, "problemList": problem_list }))
}

/// an action of a plan run now as the function it is, nothing kept: its receipt
pub fn plan_action_run(store: &Store, pid: &str, aid: &str, row_max: Option<i64>) -> Result<Value> {
    let plan = crate::plan::plan_open(store, pid, "")?;
    crate::plan::here_check(store, pid, &plan.data)?;
    let found = list_at(&plan.data, "actionList").iter().find(|one| text_at(one, "id") == aid).cloned().ok_or_else(|| invalid(format!("the plan has no action {aid}")))?;
    let choice_map_list: Vec<Value> = crate::plan::choice_map_list_of(&plan.data)
        .into_iter()
        .map(|(key, one)| {
            let mut said = Map::new();
            said.insert("key".into(), json!(key));
            said.extend(one.as_object().cloned().unwrap_or_default());
            Value::Object(said)
        })
        .collect();
    let action: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| *key != "id").map(|(key, value)| (key.clone(), value.clone())).collect();
    let said = json!({
        "paramList": list_at(&plan.data, "paramList"), "choiceMapList": choice_map_list, "option": plan.data.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})),
        "tableList": list_at(&plan.data, "tableList"), "choiceList": list_at(&plan.data, "choiceList"), "action": action,
    });
    run(store, &said, row_max)
}

/// a check action run with everything it needs given, nothing kept
pub fn action_run(store: &Store, said: &Value, row_max: Option<i64>) -> Result<Value> {
    run(store, said, row_max)
}
