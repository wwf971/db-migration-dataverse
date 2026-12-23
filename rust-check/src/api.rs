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
use crate::plan::{plan_discard, plan_get, plan_list, plan_save, plan_update, plan_version_checkout, plan_move, plan_remove, plan_version_alias_set, plan_version_list, plan_version_remove};
use crate::receipt::OUTCOME_LIST;

fn api_check_graph(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    crate::graph::check_graph(&mut Store::open(project_of(ctx.project_root.as_deref())?)?)
}

fn api_etl_op_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let declare = dmt_etl::op::op_declare();
    Ok(json!({ "opList": declare["opList"], "groupList": declare["groupList"], "filterOpList": declare["filterOpList"], "typeClassList": declare["typeClassList"] }))
}

/// a pipeline tried on a value: the value after every step, or the step that refused it
fn api_etl_step_apply(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    let step_list = param_of(param, "stepList").and_then(Value::as_array).cloned().unwrap_or_default();
    for step in &step_list {
        if let Some(problem) = dmt_etl::op::step_check(step) {
            return Err(invalid(problem));
        }
    }
    let row = param_of(param, "row").and_then(Value::as_object).cloned().unwrap_or_default();
    match dmt_etl::op::step_list_apply(param_of(param, "value").cloned().unwrap_or(Value::Null), &step_list, &row) {
        Ok(value) => Ok(json!({ "value": value, "isRefused": false })),
        Err(error) => Ok(json!({ "value": null, "isRefused": true, "reason": error.0 })),
    }
}

/// a path of the migration check given another name (dmt/core/resource_rename.py): a plan, a table of its own,
/// an execution. Ok(false) when it is not one
fn rename(ctx: &ApiContext, part: &[String], name: &str) -> Result<bool> {
    let named = json!({ "name": name });
    match part.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
        ["check", "plan", plan] => drop(plan_update(&mut Store::open(project_of(ctx.project_root.as_deref())?)?, plan, &named)?),
        ["check", "exec", exec] => drop(exec_update(&project_of(ctx.project_root.as_deref())?, exec, Some(name), None)?),
        // a table of a plan's own: the name its latest version says (the versions before keep theirs)
        ["check", "plan", plan, "table", table] => drop(crate::tables::plan_table_set(&mut Store::open(project_of(ctx.project_root.as_deref())?)?, plan, table, &named)?),
        _ => return Ok(false),
    }
    Ok(true)
}

pub fn api_register(registry: &mut Registry) {
    dmt_core::hook::rename_add("check", rename);
    let list: [ApiEntry; 72] = [
        ApiEntry { name: "check/graph", description: "the resources of the tool Migration check as a graph of the root /check: the databases and what reaches them, the check plans, the check executions with their reports", is_project: true, param_list: &[], is_open: false, call: api_check_graph },
        ApiEntry { name: "etl/op/list", description: "the ETL operators as declared: those of a value (a step of a pipeline) and the conditions of a row filter", is_project: false, param_list: &[], is_open: false, call: api_etl_op_list },
        ApiEntry { name: "etl/step/apply", description: "a pipeline tried on a value: the value after every step, or the step that refused it", is_project: false, param_list: const { &[need("stepList"), may("value"), may("row")] }, is_open: false, call: api_etl_step_apply },
        ApiEntry { name: "check/plan/localize", description: "what a check plan takes from a parameter copied into it: of a database (whose tables are the plan's already), the option sets their columns use (choiceList; none named: all) and the scopes of the database it is narrowed by; of a migration plan, the rules and mappings its actions take from it. No action changes", is_project: true, param_list: const { &[need("id"), need("param"), may("tableList"), may("choiceList"), may("isScopeTaken")] }, is_open: false, call: api_check_plan_localize },
        ApiEntry { name: "check/plan/table-map/list", description: "the table maps and option set mappings of a migration plan parameter: what an action may take its rules from", is_project: true, param_list: const { &[need("id"), need("param")] }, is_open: false, call: api_check_plan_table_map_list },
        ApiEntry { name: "check/plan/action/inline", description: "what an action takes from a table map written into it (its rules, how rows are found), so it can be changed", is_project: true, param_list: const { &[need("id"), need("action")] }, is_open: false, call: api_check_plan_action_inline },
        ApiEntry { name: "check/plan/choice/import", description: "an option set mapping of a migration plan parameter copied into the plan under a name of its own (name: an alias): its option sets those of the database parameters standing for the migration plan's databases", is_project: true, param_list: const { &[need("id"), need("param"), need("key"), may("name")] }, is_open: false, call: api_check_plan_choice_import },
        ApiEntry {
            name: "check/exec/derive",
            description: "an execution derived from another: the rows of some outcomes it found (outcomeList; none: those that are a problem) gathered across its batches into a set of rows per action, checked again by the actions chosen (actionList; none: every one holding such rows, and a row count that differed), in the plan it froze narrowed to them. It says where it came from and follows none of it. isPreview: what would be made, nothing made. Refused for an execution holding no plan as frozen, or going",
            is_project: true,
            param_list: const { &[need("id"), may("outcomeList"), may("actionList"), may("name"), may("isPreview")] },
            is_open: false,
            call: api_check_exec_derive,
        },
        ApiEntry {
            name: "check/plan/action/run",
            description: "an action of a plan run now as the function it is, nothing kept: its receipt. rowMax: the first rows alone, as one batch (a trial)",
            is_project: true,
            param_list: const { &[need("id"), need("action"), may("rowMax")] },
            is_open: false,
            call: api_check_plan_action_run,
        },
        ApiEntry {
            name: "check/action/run",
            description: "a check action run with everything it needs given, nothing kept: spec { paramList, tableList?, choiceList?, choiceMapList?, option?, action } → its receipt (a side { param, table } is taken from its database as read)",
            is_project: true,
            param_list: const { &[need("spec"), may("rowMax")] },
            is_open: false,
            call: api_check_action_run,
        },
        ApiEntry {
            name: "check/exec/create",
            description: "an execution of a check plan as it is now: the plan resolved and frozen into a resource of its own, which says where it came from (the plan, its version) and depends on nothing of it; the version is kept as it was from then on; refused while the plan has an error",
            is_project: true,
            param_list: const { &[need("plan"), may("name")] },
            is_open: false,
            call: api_check_exec_create,
        },
        ApiEntry { name: "check/plan/depend/rebind", description: "what the actions of a check plan depend on pointed at another: the actions reading a table of the plan (table: its id) read another (to: a table of the plan; version: one of its versions, else the latest) or another version of it (version alone); with column, a column of it named instead (to: the column), on the side said or on either", is_project: true, param_list: const { &[need("id"), need("table"), may("to"), may("column"), may("side"), may("version")] }, is_open: false, call: api_check_plan_depend_rebind },
        ApiEntry { name: "check/plan/depend/accept", description: "what is found now taken as what the actions of a check plan expect (of one action, of the actions reading a table of the plan, or of all): a column changed, a table of another name, are no longer said", is_project: true, param_list: const { &[need("id"), may("action"), may("table")] }, is_open: false, call: api_check_plan_depend_accept },
        ApiEntry { name: "check/plan/depend/drop", description: "the rules naming a column of a table of the plan taken out of every action reading it (a column that is gone); a key or a condition naming it is not", is_project: true, param_list: const { &[need("id"), need("table"), need("column"), may("side")] }, is_open: false, call: api_check_plan_depend_drop },
        ApiEntry { name: "check/plan/choice/get", description: "an option set of a database parameter with its options, as the active reading of the database has it", is_project: true, param_list: const { &[need("id"), need("param"), need("choice")] }, is_open: false, call: api_check_plan_choice_get },
        ApiEntry { name: "check/plan/choice/propose", description: "an option set map proposed for two option sets of database parameters: options paired by value, then by label", is_project: true, param_list: const { &[need("id"), need("source"), need("target")] }, is_open: false, call: api_check_plan_choice_propose },
        ApiEntry { name: "check/plan/choice/set", description: "an option set map of the plan made or replaced: { name, source: { param, choice }, target: { param, choice }, optionList, onMissing }", is_project: true, param_list: const { &[need("id"), need("map"), may("key")] }, is_open: false, call: api_check_plan_choice_set },
        ApiEntry { name: "check/plan/choice/remove", description: "an option set map of the plan no action uses taken out", is_project: true, param_list: const { &[need("id"), need("key")] }, is_open: false, call: api_check_plan_choice_remove },
        ApiEntry { name: "check/plan/table/list", description: "without param, the tables of a check plan (each a table of its own, assumed to be in a database parameter, kept in versions, with the actions reading it and what it is against its database as read); with a database parameter, what a form offers of it: its tables and option sets of concern, the plan's own there over its database as read", is_project: true, param_list: const { &[need("id"), may("param")] }, is_open: false, call: api_check_plan_table_list },
        ApiEntry { name: "check/plan/table/get", description: "a table of a check plan (table: its id) with its versions, the definition of one (version; not said: the latest), the actions reading it, what differs from its database as read; or with param and a logical name, that table among the definitions of the parameter (the plan's first, then its database as read): the table a lookup refers to", is_project: true, param_list: const { &[need("id"), need("table"), may("param"), may("version")] }, is_open: false, call: api_check_plan_table_get },
        ApiEntry { name: "check/plan/table/add", description: "a table taken into a check plan, assumed to be in a database parameter (param), copied once and following none of it: copyFrom { param | database, table } (a database as read), { table, version? } (another table of the plan), { definition, file? } (written whole: a table of a file); none: written new with its logical name", is_project: true, param_list: const { &[need("id"), need("param"), may("copyFrom"), may("logical"), may("name"), may("note")] }, is_open: false, call: api_check_plan_table_add },
        ApiEntry { name: "check/plan/table/set", description: "a table of a check plan changed: patch { param? (another database parameter it is assumed to be in), note?, logical?, name?, entitySet?, primaryId?, primaryName? } (of its latest version; the versions before are kept as they were)", is_project: true, param_list: const { &[need("id"), need("table"), need("patch")] }, is_open: false, call: api_check_plan_table_set },
        ApiEntry { name: "check/plan/table/column/set", description: "a column of the latest version of a table of a check plan written: data { logical, name, type, choice?, targetList? }; column: its logical name before (none: a new column)", is_project: true, param_list: const { &[need("id"), need("table"), need("data"), may("column")] }, is_open: false, call: api_check_plan_table_column_set },
        ApiEntry { name: "check/plan/table/column/remove", description: "a column taken out of the latest version of a table of a check plan", is_project: true, param_list: const { &[need("id"), need("table"), need("column")] }, is_open: false, call: api_check_plan_table_column_remove },
        ApiEntry { name: "check/plan/table/version/add", description: "a new version of a table of a check plan, the latest from then on: the latest copied, or (isRead) copied again from its database as read; isMoved: every action reading the table reads it", is_project: true, param_list: const { &[need("id"), need("table"), may("note"), may("isRead"), may("isMoved")] }, is_open: false, call: api_check_plan_table_version_add },
        ApiEntry { name: "check/plan/table/use", description: "the actions reading a table of a check plan (actionList: those alone; side: on that side) moved to one of its versions: what each expects is held against it", is_project: true, param_list: const { &[need("id"), need("table"), need("version"), may("actionList"), may("side")] }, is_open: false, call: api_check_plan_table_use },
        ApiEntry { name: "check/plan/table/remove", description: "a table taken out of a check plan; refused while an action reads it", is_project: true, param_list: const { &[need("id"), need("table")] }, is_open: false, call: api_check_plan_table_remove },
        ApiEntry { name: "check/plan/choice/copy", description: "option sets copied into a check plan from the database a parameter is bound to, as read (choiceList: their names), assumed to be in that parameter", is_project: true, param_list: const { &[need("id"), need("param"), need("choiceList")] }, is_open: false, call: api_check_plan_choice_copy },
        ApiEntry {
            name: "check/plan/create",
            description: "a migration check plan made at once: empty, with paramList, or from a migration plan (migPlan: its two databases and itself as parameters, an action per table map)",
            is_project: true,
            param_list: const { &[may("name"), may("description"), may("migPlan"), may("paramList")] },
            is_open: false,
            call: api_check_plan_create,
        },
        ApiEntry {
            name: "check/plan/param/set",
            description: "a parameter of a check plan added, or the one of its id bound anew (to another instance of its type, or to none): { id?, type: database, database?, connection? | pool? } or { id?, type: mig-plan, plan? }",
            is_project: true,
            param_list: const { &[need("id"), need("param")] },
            is_open: false,
            call: api_check_plan_param_set,
        },
        ApiEntry { name: "check/plan/param/remove", description: "a parameter nothing of the plan uses taken out", is_project: true, param_list: const { &[need("id"), need("param")] }, is_open: false, call: api_check_plan_param_remove },
        ApiEntry {
            name: "check/plan/action/add",
            description: "actions added: { from: table-map, param, mapList } one per table map of a migration plan parameter; { source: { param, table }, target: { param, table }, kind? } one for a pair of tables, its rules proposed from the names; { action } one written whole",
            is_project: true,
            param_list: const { &[need("id"), need("add")] },
            is_open: false,
            call: api_check_plan_action_add,
        },
        ApiEntry {
            name: "check/plan/action/get",
            description: "one action as written and as resolved, its problems, its two tables with the option sets their columns use",
            is_project: true,
            param_list: const { &[need("id"), need("action")] },
            is_open: false,
            call: api_check_plan_action_get,
        },
        ApiEntry {
            name: "check/plan/action/set",
            description: "an action written whole: { kind, name?, source, target, filter?, identify, column, batchSize?, isDisabled?, note? }",
            is_project: true,
            param_list: const { &[need("id"), need("action"), need("data")] },
            is_open: false,
            call: api_check_plan_action_set,
        },
        ApiEntry { name: "check/plan/action/remove", description: "an action taken out of its plan", is_project: true, param_list: const { &[need("id"), need("action")] }, is_open: false, call: api_check_plan_action_remove },
        ApiEntry {
            name: "check/plan/save",
            description: "the changes of a check plan saved: into the version checked out (refused when it is kept as it was: an execution was made from it), or with isNewVersion as a new version, the head from then on",
            is_project: true,
            param_list: const { &[need("id"), may("isNewVersion"), may("note")] },
            is_open: false,
            call: api_check_plan_save,
        },
        ApiEntry {
            name: "check/plan/discard",
            description: "the changes of a check plan not saved yet thrown away: the version checked out, as it was saved",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_plan_discard,
        },
        ApiEntry {
            name: "check/plan/version/checkout",
            description: "a version of a check plan checked out: what is read and changed from then on (by its id, or v{number}); refused with changes not saved unless isDiscarded",
            is_project: true,
            param_list: const { &[need("id"), need("version"), may("isDiscarded")] },
            is_open: false,
            call: api_check_plan_version_checkout,
        },
        ApiEntry {
            name: "check/plan/update",
            description: "the name, description, note of a check plan; its options (batchSize, pageSize, maxConcurrency, sampleMax, retryMax); the order of its actions",
            is_project: true,
            param_list: const { &[need("id"), may("name"), may("description"), may("note"), may("option"), may("actionIdList")] },
            is_open: false,
            call: api_check_plan_update,
        },
        ApiEntry { name: "check/plan/list", description: "the check plans of the workspace", is_project: true, param_list: &[], is_open: false, call: api_check_plan_list },
        ApiEntry {
            name: "check/plan/get",
            description: "a check plan as a person works on it (its changes not saved included): its parameters with what each stands for, its actions as written and as resolved, its own option set maps, its problems and what is not found as expected (dependList); version: a version of it, read alone",
            is_project: true,
            param_list: const { &[need("id"), may("version")] },
            is_open: false,
            call: api_check_plan_get,
        },
        ApiEntry {
            name: "check/plan/version/list",
            description: "the versions of a check plan, the latest first, each numbered: when it was saved, its note, whether it is checked out, whether it is kept as it was",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_plan_version_list,
        },
        ApiEntry {
            name: "check/plan/version/alias/set",
            description: "a version of a check plan given a name for people (alias: 1 to 64 characters, one version each, as a tag names a commit), renamed, or its name taken away (empty); it changes nothing of the version. version: its id, v{number} or its alias",
            is_project: true,
            param_list: const { &[need("id"), need("version"), may("alias")] },
            is_open: false,
            call: api_check_plan_version_alias_set,
        },
        ApiEntry {
            name: "check/plan/version/remove",
            description: "a version of a check plan removed (never the one read now, never a locked one, never the only one)",
            is_project: true,
            param_list: const { &[need("id"), need("version")] },
            is_open: false,
            call: api_check_plan_version_remove,
        },
        ApiEntry {
            name: "check/plan/version/compare",
            description: "two versions of a check plan compared: as lines of their text (git style), and its actions matched one to one (the same id, else the same kind of two tables, else alike), each pair compared key by key; a difference of spacing alone said apart (isSpacing). before, after: an id, v{number}, an alias, or unsaved (the plan as read now); after not said: the version read (its changes not saved, when it has some), before: the version before it. context: lines kept around a change (null: every line)",
            is_project: true,
            param_list: const { &[need("id"), may("before"), may("after"), may("context")] },
            is_open: false,
            call: api_check_plan_version_compare,
        },
        ApiEntry {
            name: "check/plan/move",
            description: "a check plan put in another place among the check plans of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the plans it passes), kept beside its versions: no version and no change of it",
            is_project: true,
            param_list: const { &[need("id"), may("before"), may("after")] },
            is_open: false,
            call: api_check_plan_move,
        },
        ApiEntry {
            name: "check/plan/remove",
            description: "a check plan taken out with its versions and its scopes; the executions made from it keep what they froze, and depend on nothing of it",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_plan_remove,
        },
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
            description: "the outcomes of the rows of an action: of an outcome (same, different, missing, ambiguous, failed) or of several (outcomeList), of a batch; with how many rows of each outcome the action or the batch holds (countByOutcome); isSideBySide: with the rows that are not the same side by side (sideBySide)",
            is_project: true,
            param_list: const { &[need("id"), need("action"), may("outcome"), may("batch"), may("limit"), may("offset"), may("outcomeList"), may("isSideBySide")] },
            is_open: false,
            call: api_check_exec_outcome_list,
        },
        ApiEntry {
            name: "check/exec/row",
            description: "one row of an action whole (row: the id of its row of the source): what its run recorded of it (row), and the row of the source and the rows of the target it was held against read again now through what the parameters of the execution are bound to, every column of each table as the plan's tables describe it, each pair of columns judged again as a batch judges it (same, differs, not judged, not compared; how a row is found first); now: how it judges now, isChanged: otherwise than when it was checked. A database that cannot be reached is said (readWhy), never an error",
            is_project: true,
            param_list: const { &[need("id"), need("action"), need("row")] },
            is_open: false,
            call: api_check_exec_row,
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
        ApiEntry {
            name: "check/exec/export",
            description: "the report of a check execution written as a pack of one, at any moment (complete or not): to a path, or for a browser to download (pack/download); with the plan as frozen (isPlan) and the execution as it was with every row (isExec), each as asked; isLocked: the pack locked (the hash of every file kept in it)",
            is_project: true,
            param_list: const { &[need("id"), may("isPlan"), may("isExec"), may("container"), may("path"), may("fileName"), may("isLocked")] },
            is_open: false,
            call: api_check_exec_export,
        },
        ApiEntry {
            name: "check/exec/excel/export",
            description: "the selected actions of a check execution exported to an Excel workbook (.xlsx), one sheet per action in a side-by-side layout",
            is_project: true,
            param_list: const { &[need("id"), need("actionList"), may("language"), may("includeSummary"), may("sameCell"), may("path"), may("fileName")] },
            is_open: false,
            call: api_check_exec_excel_export,
        },
        ApiEntry {
            name: "check/exec/export/size",
            description: "what the execution as it was adds to a report file: its run folder (how many files, how large, how many rows)",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_check_exec_export_size,
        },
        ApiEntry {
            name: "check/report/list",
            description: "the check reports read from files here (opened as External, or imported): what each says of itself, and what its file holds with it",
            is_project: true,
            param_list: const { &[] },
            is_open: false,
            call: api_check_report_list,
        },
        ApiEntry {
            name: "check/report/get",
            description: "a check report read from a file: the report as it was written (its receipts, runs, log, errors), and whether its file holds the plan and the execution",
            is_project: true,
            param_list: const { &[need("key")] },
            is_open: false,
            call: api_check_report_get,
        },
        ApiEntry {
            name: "check/report/plan",
            description: "the plan the execution of a report froze, as its file holds it (refused when it was written without it)",
            is_project: true,
            param_list: const { &[need("key")] },
            is_open: false,
            call: api_check_report_plan,
        },
        ApiEntry {
            name: "check/report/exec",
            description: "the execution of a report as it was when the report was written: what its page drew then (refused when it was written without it)",
            is_project: true,
            param_list: const { &[need("key")] },
            is_open: false,
            call: api_check_report_exec,
        },
        ApiEntry {
            name: "check/report/receipt",
            description: "the receipt of one action of a check report read from a file; isRowRead: whether every row of it can be read (its file holds the execution)",
            is_project: true,
            param_list: const { &[need("key"), need("action")] },
            is_open: false,
            call: api_check_report_receipt,
        },
        ApiEntry {
            name: "check/report/outcome/list",
            description: "the outcomes of the rows of an action of a report, from the run folder its file carries (written with the execution): of an outcome or of several (outcomeList), of a batch; with countByOutcome; isSideBySide: with the rows that are not the same side by side (sideBySide)",
            is_project: true,
            param_list: const { &[need("key"), need("action"), may("outcome"), may("batch"), may("limit"), may("offset"), may("outcomeList"), may("isSideBySide")] },
            is_open: false,
            call: api_check_report_outcome_list,
        },
        ApiEntry {
            name: "check/report/excel/export",
            description: "the selected actions of a check report exported to an Excel workbook (.xlsx), one sheet per action in a side-by-side layout",
            is_project: true,
            param_list: const { &[need("key"), need("actionList"), may("language"), may("includeSummary"), may("sameCell"), may("path"), may("fileName")] },
            is_open: false,
            call: api_check_report_excel_export,
        },
        ApiEntry {
            name: "check/excel/download",
            description: "an exported check Excel workbook downloaded by exportId",
            is_project: true,
            param_list: const { &[need("exportId")] },
            is_open: false,
            call: api_check_excel_download,
        },
        ApiEntry {
            name: "check/report/row",
            description: "one row of an action of a check report read from a file whole (row: the id of its row of the source): a report reaches no database, so what its run recorded of the row (row: from the run folder its file carries, else the first rows of each outcome its receipt carries), its pairs of columns as recorded, the columns of each table of the plan as frozen when the file holds it, and why the rest cannot be read (readWhy)",
            is_project: true,
            param_list: const { &[need("key"), need("action"), need("row")] },
            is_open: false,
            call: api_check_report_row,
        },
        ApiEntry {
            name: "check/report/remove",
            description: "a check report imported taken out, with its run folder (one opened from its file is closed instead)",
            is_project: true,
            param_list: const { &[need("key")] },
            is_open: false,
            call: api_check_report_remove,
        },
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
    one.outcome_list(&text_param(param, "action")?, &wanted, whole_number(param, "batch")?, limit, offset, truth_of(param, "isSideBySide"))
}

fn api_check_exec_row(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    crate::row::exec_row(&one, &text_param(param, "action")?, &text_param(param, "row")?)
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

fn truth_of(param: &Value, name: &str) -> bool {
    param_of(param, name).is_some_and(|one| dmt_base::value::truthy(Some(one)))
}

/// a text given (null and left out: none)
fn text_given<'a>(param: &'a Value, name: &str) -> Result<Option<&'a str>> {
    match param_of(param, name) {
        None => Ok(None),
        Some(Value::String(text)) => Ok(Some(text.as_str())),
        Some(_) => Err(dmt_base::error::invalid(format!("{name} is a text"))),
    }
}

fn api_check_exec_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let one = exec_open(ctx, param)?;
    let ask = dmt_core::run::report_file::ExportAsk {
        is_plan: truth_of(param, "isPlan"),
        is_exec: truth_of(param, "isExec"),
        container: text_given(param, "container")?,
        path: text_given(param, "path")?,
        file_name: param.get("fileName"),
        is_locked: truth_of(param, "isLocked"),
    };
    crate::report::report_export(&one, &ask)
}

fn api_check_exec_export_size(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(crate::report::export_size(&exec_open(ctx, param)?))
}

fn api_check_report_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "reportList": crate::report::report_list(&store_of(ctx)?)? }))
}

fn api_check_report_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_get(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_check_report_plan(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_plan(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_check_report_exec(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_exec(&store_of(ctx)?, &text_param(param, "key")?)
}

fn api_check_report_receipt(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_receipt(&store_of(ctx)?, &text_param(param, "key")?, &text_param(param, "action")?)
}

fn api_check_report_outcome_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let wanted: Vec<String> = match text_list_param(param, "outcomeList")? {
        Some(list) => list,
        None => param_of(param, "outcome").map(text_of).into_iter().collect(),
    };
    let limit = whole_number(param, "limit")?.unwrap_or(500).max(0) as usize;
    let offset = whole_number(param, "offset")?.unwrap_or(0).max(0) as usize;
    crate::report::report_outcome_list(&store_of(ctx)?, &text_param(param, "key")?, &text_param(param, "action")?, &wanted, whole_number(param, "batch")?, limit, offset, truth_of(param, "isSideBySide"))
}

fn api_check_report_row(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::row::report_row(&store_of(ctx)?, &text_param(param, "key")?, &text_param(param, "action")?, &text_param(param, "row")?)
}

fn api_check_report_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::report::report_remove(&mut store_of(ctx)?, &text_param(param, "key")?)
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn api_check_plan_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "planList": plan_list(&store_of(ctx)?)? }))
}

fn api_check_plan_version_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_list(&store_of(ctx)?, &text_param(param, "id")?)
}

fn api_check_plan_version_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_check_plan_version_alias_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_alias_set(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "version")?, &text_param(param, "alias")?)
}

/// context: 3 when not said; null or below 0: every line
fn api_check_plan_version_compare(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let context = match param.get("context") {
        None => Some(3),
        Some(Value::Null) => None,
        Some(one) => dmt_base::value::number_of(one).filter(|number| *number >= 0.0).map(|number| number as usize),
    };
    // a version said by nothing (left out, null) is the one taken by default
    let version_of = |name: &str| param_of(param, name).filter(|one| !one.is_null()).map(dmt_base::value::text_of).unwrap_or_default();
    crate::plan::plan_compare(&store_of(ctx)?, &text_param(param, "id")?, &version_of("before"), &version_of("after"), context)
}

fn api_check_plan_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_move(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_check_plan_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_remove(&mut store_of(ctx)?, &text_param(param, "id")?)
}

fn api_check_plan_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_get(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_check_plan_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_new = param_of(param, "isNewVersion").is_some_and(|one| dmt_base::value::truthy(Some(one)));
    plan_save(&mut store_of(ctx)?, &text_param(param, "id")?, is_new, &text_param(param, "note")?)
}

fn api_check_plan_discard(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_discard(&mut store_of(ctx)?, &text_param(param, "id")?)
}

fn api_check_plan_version_checkout(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_discarded = param_of(param, "isDiscarded").is_some_and(|one| dmt_base::value::truthy(Some(one)));
    plan_version_checkout(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "version")?, is_discarded)
}

fn api_check_plan_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let patch = json!({ "name": param_of(param, "name"), "description": param_of(param, "description"), "note": param_of(param, "note"), "option": param_of(param, "option"), "actionIdList": param_of(param, "actionIdList") });
    plan_update(&mut store_of(ctx)?, &text_param(param, "id")?, &patch)
}

fn api_check_plan_action_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_action_add(&mut store_of(ctx)?, &text_param(param, "id")?, param_of(param, "add").unwrap_or(&Value::Null))
}

fn api_check_plan_action_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_action_get(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?)
}

fn api_check_plan_action_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_action_set(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?, param_of(param, "data").unwrap_or(&Value::Null))
}

fn api_check_plan_action_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_action_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?)
}

fn api_check_plan_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::plan::plan_create(&mut store_of(ctx)?, &text_param(param, "name")?, &text_param(param, "description")?, &text_param(param, "migPlan")?, param_of(param, "paramList"))
}

fn api_check_plan_param_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::plan::plan_param_set(&mut store_of(ctx)?, &text_param(param, "id")?, param_of(param, "param").unwrap_or(&Value::Null))
}

fn api_check_plan_param_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::plan::plan_param_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?)
}

fn flag(param: &Value, name: &str) -> bool {
    param_of(param, name).is_some_and(|one| dmt_base::value::truthy(Some(one)))
}

fn api_check_plan_table_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_list(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?)
}

fn api_check_plan_table_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_get(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &text_param(param, "param")?, param_of(param, "version"))
}

fn api_check_plan_table_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_add(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?, param_of(param, "copyFrom"), &text_param(param, "logical")?, &text_param(param, "name")?, &text_param(param, "note")?)
}

fn api_check_plan_table_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_set(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, param_of(param, "patch").unwrap_or(&json!({})))
}

fn api_check_plan_table_column_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_column_set(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, param_of(param, "data").unwrap_or(&Value::Null), &text_param(param, "column")?)
}

fn api_check_plan_table_column_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_column_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &text_param(param, "column")?)
}

fn api_check_plan_table_version_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_version_add(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &text_param(param, "note")?, flag(param, "isRead"), flag(param, "isMoved"))
}

fn api_check_plan_table_use(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let version = param_of(param, "version").cloned().unwrap_or(Value::Null);
    crate::tables::plan_table_use(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &version, text_list_param(param, "actionList")?, &text_param(param, "side")?)
}

fn api_check_plan_table_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_table_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?)
}

fn api_check_plan_choice_copy(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let name_list = text_list_param(param, "choiceList")?.unwrap_or_default();
    crate::tables::plan_choice_copy(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?, &name_list)
}

fn api_check_plan_depend_rebind(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_depend_rebind(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &text_param(param, "to")?, &text_param(param, "column")?, &text_param(param, "side")?, param_of(param, "version"))
}

fn api_check_plan_depend_accept(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_depend_accept(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?, &text_param(param, "table")?)
}

fn api_check_plan_depend_drop(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_depend_drop(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "table")?, &text_param(param, "column")?, &text_param(param, "side")?)
}

fn api_check_plan_choice_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_choice_get(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?, &text_param(param, "choice")?)
}

fn api_check_plan_choice_propose(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_choice_propose(&store_of(ctx)?, &text_param(param, "id")?, param_of(param, "source").unwrap_or(&json!({})), param_of(param, "target").unwrap_or(&json!({})))
}

fn api_check_plan_choice_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_choice_set(&mut store_of(ctx)?, &text_param(param, "id")?, param_of(param, "map").unwrap_or(&json!({})), &text_param(param, "key")?)
}

fn api_check_plan_choice_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_choice_remove(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "key")?)
}

fn api_check_exec_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    crate::exec::exec_create(&project, &text_param(param, "plan")?, &text_param(param, "name")?)
}

fn api_check_plan_action_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::run::plan_action_run(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?, whole_number(param, "rowMax")?)
}

fn api_check_action_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::run::action_run(&store_of(ctx)?, param_of(param, "spec").unwrap_or(&json!({})), whole_number(param, "rowMax")?)
}

fn api_check_exec_derive(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let id = text_param(param, "id")?;
    if param_of(param, "isPreview").is_some_and(|one| dmt_base::value::truthy(Some(one))) {
        return crate::derive::derive_preview(&project, &id, param_of(param, "outcomeList"), param_of(param, "actionList"));
    }
    crate::derive::exec_derive(&project, &id, param_of(param, "outcomeList"), param_of(param, "actionList"), &text_param(param, "name")?)
}

fn api_check_plan_localize(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_scope_taken = param_of(param, "isScopeTaken").is_none_or(|one| dmt_base::value::truthy(Some(one)));
    let choice_list = text_list_param(param, "choiceList")?;
    crate::tables::plan_localize(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?, choice_list.as_deref(), is_scope_taken)
}

fn api_check_plan_table_map_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_table_map_list(&store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?)
}

fn api_check_plan_action_inline(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::action::plan_action_inline(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "action")?)
}

fn api_check_plan_choice_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::tables::plan_choice_import(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "param")?, &text_param(param, "key")?, &text_param(param, "name")?)
}

/// what a workbook is asked with (excel_export.rs `Asked`): language, includeSummary, sameCell, path | fileName
fn excel_asked(param: &Value) -> Result<crate::excel_export::Asked<'_>> {
    Ok(crate::excel_export::Asked {
        language: crate::excel_export::language_check(param_of(param, "language"))?,
        include_summary: param_of(param, "includeSummary").is_none_or(|v| dmt_base::value::truthy(Some(v))),
        same_cell: dmt_check::sides_excel::SameCell::of(param_of(param, "sameCell"))?,
        path: param_of(param, "path").and_then(Value::as_str),
        file_name: param_of(param, "fileName"),
    })
}

fn api_check_exec_excel_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let asked = excel_asked(param)?;
    let one = CheckExec::open(store_of(ctx)?, &text_param(param, "id")?)?;
    let action_list = param_of(param, "actionList").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]);
    crate::excel_export::exec_excel_export(&one, action_list, &asked)
}

fn api_check_report_excel_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let asked = excel_asked(param)?;
    let store = store_of(ctx)?;
    let key = text_param(param, "key")?;
    let action_list = param_of(param, "actionList").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]);
    crate::excel_export::report_excel_export(&store, &key, action_list, &asked)
}

fn api_check_excel_download(ctx: &ApiContext, param: &Value) -> Result<Value> {
    dmt_core::export_file::export_read(&project_of(ctx.project_root.as_deref())?, &["check-excel"], &text_param(param, "exportId")?, ".xlsx", "check-result.xlsx", "The exported Excel workbook is no longer there")
}
