//! The apis of the migration executions and of their reports (`dmt/api/api_mig.py`, doc/dmt_core_mig_exec.md),
//! by the names and words python gives them.

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{number_of, py_str, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_core::run::report_file::ExportAsk;

use crate::exec::{MigExec, exec_create, exec_list, exec_remove, exec_update};

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("mig-exec/list", "the migration executions of the workspace, with their states", [], api_exec_list),
        entry!("mig-exec/get", "a migration execution: its state and why, where its plan came from, its actions with their states and counts, its runs with the accounts each ran with, the log of what they did, every error met", [need("id")], api_exec_get),
        entry!("mig-exec/frozen", "the plan a migration execution froze, a resource of its own: its document, its view (what its page draws), what the engine runs (compiled), where it came from", [need("id")], api_exec_frozen),
        entry!("mig-exec/create", "a migration execution of a plan as it is read now: the plan frozen into a resource of its own, the version it came from kept as it was", [need("plan"), may("name"), may("binding"), may("maxConcurrency")], api_exec_create),
        entry!("mig-exec/update", "the name or note of a migration execution", [need("id"), need("patch")], api_exec_update),
        entry!("mig-exec/bind", "what works each side from the next run on: { source?: { pool | connection }, target?: ... }; refused while a run goes", [need("id"), may("binding"), may("maxConcurrency"), may("abnormal")], api_exec_bind),
        entry!("mig-exec/run", "a run of a migration execution: detached by default (a process of its own); goes on from where the last run was", [need("id"), may("isDetached"), may("untilAction"), may("actionLimit")], api_exec_run),
        entry!("mig-exec/pause", "the run pauses: the actions going end at their next page, with their checkpoint", [need("id")], api_exec_pause),
        entry!("mig-exec/exit", "a migration execution ended by a person: no run after it; what was not done stays listed, its report kept", [need("id"), may("note")], api_exec_exit),
        entry!("mig-exec/manual/done", "a manual action said done: the actions after it go on", [need("id"), need("action"), may("note")], api_exec_manual_done),
        entry!("mig-exec/event/list", "the journal of a migration execution, from an index", [need("id"), may("since"), may("limit")], api_exec_event_list),
        entry!("mig-exec/outcome/list", "the outcomes of records: of an action, a table, an outcome (created, same, conflict, failed)", [need("id"), may("action"), may("outcome"), may("table"), may("limit")], api_exec_outcome_list),
        entry!("mig-exec/report", "the migration execution report: kept once the execution is over, else built now (isLive): counts by table, every action, what the runs did, every error", [need("id")], api_exec_report),
        entry!("mig-exec/export", "the migration execution report written as a pack of one at any moment: with the plan as frozen (isPlan), with the execution as it was and its run folder (isExec); isLocked: the pack locked; to path, else for a browser to download (pack/download)", [need("id"), may("isPlan"), may("isExec"), may("container"), may("path"), may("fileName"), may("isLocked")], api_exec_export),
        entry!("mig-exec/export/size", "what the execution as it was would add to a report file: its run folder, { fileCount, size, rowCount }", [need("id")], api_exec_export_size),
        entry!("mig-exec/remove", "a migration execution taken out, with the plan it froze, its report and its run folder", [need("id")], api_exec_remove),
        entry!("mig-report/list", "the migration execution reports read from files (opened as External, or imported)", [], api_report_list),
        entry!("mig-report/get", "a migration execution report read from a file, whole, read only", [need("key")], api_report_get),
        entry!("mig-report/plan", "the plan the execution of a report froze, as its file holds it", [need("key")], api_report_plan),
        entry!("mig-report/exec", "the execution of a report as it was when the report was written, as its file holds it", [need("key")], api_report_exec),
        entry!("mig-report/outcome/list", "the outcomes of the records of an action of a report, from the run folder its file carries", [need("key"), need("action"), may("outcome"), may("limit"), may("offset")], api_report_outcome_list),
        entry!("mig-report/remove", "a migration execution report imported taken away, with its run folder (one opened from its file is closed instead)", [need("key")], api_report_remove),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn exec_open(ctx: &ApiContext, param: &Value) -> Result<MigExec> {
    MigExec::open(store_of(ctx)?, &text_param(param, "id")?)
}

fn flag(param: &Value, name: &str) -> bool {
    param_of(param, name).is_some_and(|one| truthy(Some(one)))
}

/// a text given (null and left out: none)
fn text_given<'a>(param: &'a Value, name: &str) -> Result<Option<&'a str>> {
    match param_of(param, name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(text)) => Ok(Some(text.as_str())),
        Some(_) => Err(invalid(format!("{name} is a text"))),
    }
}

/// a whole number given, else the default
fn number_given(param: &Value, name: &str, default: usize) -> usize {
    param_of(param, name).filter(|one| !one.is_null()).and_then(number_of).map(|one| one.max(0.0) as usize).unwrap_or(default)
}

fn api_exec_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "execList": exec_list(&store_of(ctx)?) }))
}

fn api_exec_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(exec_open(ctx, param)?.describe(true))
}

fn api_exec_frozen(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.frozen()
}

fn api_exec_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_create(&mut store_of(ctx)?, &text_param(param, "plan")?, &text_param(param, "name")?, param_of(param, "binding"), param_of(param, "maxConcurrency"))
}

fn api_exec_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let patch = param_of(param, "patch").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    exec_update(&store_of(ctx)?, &text_param(param, "id")?, &patch)
}

fn api_exec_bind(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.bind(param_of(param, "binding").filter(|one| !one.is_null()), param_of(param, "maxConcurrency").filter(|one| !one.is_null()), param_of(param, "abnormal").filter(|one| !one.is_null()))
}

fn api_exec_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    let is_detached = param_of(param, "isDetached").is_none_or(|value| truthy(Some(value)));
    let until = param_of(param, "untilAction").filter(|one| truthy(Some(one))).map(py_str);
    let limit = param_of(param, "actionLimit").filter(|one| !one.is_null()).and_then(number_of).map(|one| one as i64);
    if is_detached {
        return one.run_detached(until.as_deref(), limit);
    }
    let mut scope = serde_json::Map::new();
    if let Some(until) = until {
        scope.insert("untilStep".into(), json!(until));
    }
    if let Some(limit) = limit {
        scope.insert("stepLimit".into(), json!(limit));
    }
    one.run(Value::Object(scope), None)
}

fn api_exec_pause(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.pause(&ctx.caller)
}

fn api_exec_exit(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.exit(&text_param(param, "note")?)
}

fn api_exec_manual_done(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.manual_done(&text_param(param, "action")?, &text_param(param, "note")?, &ctx.caller)
}

fn api_exec_event_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(exec_open(ctx, param)?.event_list(number_given(param, "since", 0), number_given(param, "limit", 500)))
}

fn api_exec_outcome_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    Ok(one.outcome_list(text_given(param, "action")?, text_given(param, "outcome")?, text_given(param, "table")?, number_given(param, "limit", 500)))
}

fn api_exec_report(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.report()
}

fn api_exec_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    let ask = ExportAsk {
        is_plan: flag(param, "isPlan"),
        is_exec: flag(param, "isExec"),
        container: text_given(param, "container")?,
        path: text_given(param, "path")?,
        file_name: param.get("fileName"),
        is_locked: flag(param, "isLocked"),
    };
    crate::report::report_export(&one, &ask)
}

fn api_exec_export_size(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(crate::report::export_size(&exec_open(ctx, param)?))
}

fn api_exec_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    exec_remove(&mut store_of(ctx)?, &id)?;
    Ok(json!({ "id": id }))
}

fn api_report_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "reportList": crate::report::report_list(&store_of(ctx)?)? }))
}

fn api_report_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_get(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_report_plan(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_plan(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_report_exec(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_exec(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_report_outcome_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_outcome_list(&store_of(ctx)?, &text_param(param, "key")?, &text_param(param, "action")?, text_given(param, "outcome")?, number_given(param, "limit", 500), number_given(param, "offset", 0))
}

fn api_report_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_remove(&mut store_of(ctx)?, &text_param(param, "key")?)
}
