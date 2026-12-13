//! The apis of the migration check answered in Rust, by the names and words of python's
//! (`dmt/api/api_check.py`): the check executions once made (their state, their runs, what they found) and
//! the kinds of check actions. Every other api of the tool is python's, passed on by rust-backend.

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::text_of;
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_list_param, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::exec::{CheckExec, exec_list, exec_remove, exec_update};
use crate::receipt::OUTCOME_LIST;

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 11] = [
        ApiEntry { name: "check/action/kind/list", description: "the kinds of check actions", is_project: false, param_list: &[], is_open: false, call: api_check_action_kind_list },
        ApiEntry { name: "check/exec/list", description: "the check executions of the workspace, with their states and counts", is_project: true, param_list: &[], is_open: false, call: api_check_exec_list },
        ApiEntry {
            name: "check/exec/get",
            description: "a check execution: its state and why, its actions each with its batches and counts, its runs",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_exec_get,
        },
        ApiEntry { name: "check/exec/update", description: "the name or the note of a check execution", is_project: true, param_list: const { &[need("id"), may("name"), may("note")] }, is_open: false, call: api_check_exec_update },
        ApiEntry {
            name: "check/exec/run",
            description: "a run of a check execution: detached by default (a process of its own); goes on from where the last run was",
            is_project: true,
            param_list: const { &[need("id"), may("isDetached")] },
            is_open: false,
            call: api_check_exec_run,
        },
        ApiEntry {
            name: "check/exec/pause",
            description: "the run pauses: the batches going end at their next page, and are done again by the next run",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_exec_pause,
        },
        ApiEntry {
            name: "check/exec/frozen",
            description: "the plan a check execution froze, a resource of its own: where it came from, its document with every definition it used, its parameters, the spec of every action, what was left out and why, the plan as its page draws it (view)",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_exec_frozen,
        },
        ApiEntry {
            name: "check/exec/receipt",
            description: "the receipt of one action of a check execution: its batches, its counts, the first rows of each outcome that is a problem",
            is_project: true,
            param_list: const { &[need("id"), need("action")] },
            is_open: false,
            call: api_check_exec_receipt,
        },
        ApiEntry {
            name: "check/exec/outcome/list",
            description: "the outcomes of the rows of an action: of an outcome (same, different, missing, ambiguous, failed) or of several (outcomeList), of a batch; with how many rows of each outcome the action or the batch holds (countByOutcome)",
            is_project: true,
            param_list: const { &[need("id"), need("action"), may("outcome"), may("batch"), may("limit"), may("offset"), may("outcomeList")] },
            is_open: false,
            call: api_check_exec_outcome_list,
        },
        ApiEntry {
            name: "check/exec/report",
            description: "the report of a check execution: the item written when it completed, else as it is now (isLive)",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_exec_report,
        },
        ApiEntry { name: "check/exec/remove", description: "a check execution taken out, with its run folder", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_check_exec_remove },
    ];
    for entry in list {
        registry.add(entry);
    }
}

/// a whole number given, its default when left out (python passes what it was given to int())
fn whole_number(param: &Value, name: &str) -> Result<Option<i64>> {
    match param_of(param, name) {
        None => Ok(None),
        Some(value) => value
            .as_i64()
            .or_else(|| value.as_f64().filter(|one| one.fract() == 0.0).map(|one| one as i64))
            .or_else(|| value.as_str().and_then(|text| text.trim().parse().ok()))
            .map(Some)
            .ok_or_else(|| invalid(format!("ValueError: invalid literal for int() with base 10: '{}'", text_of(value)))),
    }
}

fn exec_open(ctx: &ApiContext, param: &Value) -> Result<CheckExec> {
    let store = Store::open(project_of(ctx.project_root.as_deref())?)?;
    CheckExec::open(store, &text_param(param, "id")?)
}

fn api_check_action_kind_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({
        "kindList": [
            { "id": "row-compare", "label": "Rows compared", "description": "Every row of the source table has its row in the target table, and the two are the same, column by column." },
            { "id": "row-count", "label": "Rows counted", "description": "The source table and the target table hold as many rows (of each, those its filter keeps)." },
        ],
        "outcomeList": OUTCOME_LIST,
        "compareList": ["same", "pipeline", "lookup", "choice", "ignore"],
        "identifyByList": ["guid", "key", "expression"],
        "lookupByList": ["id", "name", "record"],
        "choiceByList": ["value", "label", "map"],
    }))
}

fn api_check_exec_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    Ok(json!({ "execList": exec_list(&project)? }))
}

fn api_check_exec_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(exec_open(ctx, param)?.describe(true))
}

fn api_check_exec_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let said = |name: &str| param_of(param, name).map(text_of);
    exec_update(&project, &text_param(param, "id")?, said("name").as_deref(), said("note").as_deref())
}

fn api_check_exec_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    let is_detached = param_of(param, "isDetached").is_none_or(|value| dmt_base::value::truthy(Some(value)));
    if is_detached { one.run_detached() } else { one.run(None) }
}

fn api_check_exec_pause(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.pause(&ctx.caller)
}

fn api_check_exec_frozen(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.frozen()
}

fn api_check_exec_receipt(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.receipt(&text_param(param, "action")?, None, None)
}

fn api_check_exec_outcome_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    let wanted: Vec<String> = match text_list_param(param, "outcomeList")? {
        Some(list) => list,
        None => param_of(param, "outcome").map(text_of).into_iter().collect(),
    };
    let limit = whole_number(param, "limit")?.unwrap_or(500).max(0) as usize;
    let offset = whole_number(param, "offset")?.unwrap_or(0).max(0) as usize;
    one.outcome_list(&text_param(param, "action")?, &wanted, whole_number(param, "batch")?, limit, offset)
}

fn api_check_exec_report(ctx: &ApiContext, param: &Value) -> Result<Value> {
    exec_open(ctx, param)?.report()
}

fn api_check_exec_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let id = text_param(param, "id")?;
    exec_remove(&project, &id)?;
    Ok(json!({ "id": id }))
}
