//! The migration execution report (`dmt/mig/mig_report.py`, doc/dmt_core_mig_exec.md#its-report): what an
//! execution did, at any moment of it: its counts by table, every action with its state, what its runs did (told
//! from its journal: rust-core run/run_log.rs), what was left out of the plan and why. Once the execution is over
//! it is an item of its own under it ({exec}.report); before, it is built from what the runs left so far (isLive).
//! Written as a file of its own and read again as rust-core run/report_file.rs says.

use serde_json::{Map, Value, json};
use std::path::Path;

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::ids::time_now;
use dmt_core::resource::Store;
use dmt_core::run::report_file::{self, ExportAsk, ReportExec, ReportSpec};
use dmt_core::run::run_log::{LEVEL_ERROR, LEVEL_WARNING, Teller, journal_log, process_log_of};

use crate::exec::{KIND_REPORT, MigExec, STATE_EXITED, outcome_list_of};
use crate::handler::OUTCOME_LIST;

pub const REPORT_FORMAT: &str = "dmt.mig-report/1";
const BATCH_KIND_LIST: [&str; 3] = ["batch-migrate", "batch-associate", "batch-fixup"];

/// the counts of records, in words: 40 created, 2 same, 1 conflict
pub fn count_text(count: Option<&Value>) -> String {
    let part: Vec<String> = OUTCOME_LIST
        .iter()
        .filter_map(|key| count.and_then(|one| one.get(*key)).filter(|value| truthy(Some(value))).map(|value| format!("{} {key}", text_of(value))))
        .collect();
    if part.is_empty() { "no record".into() } else { part.join(", ") }
}

/// the steps of a migration execution: one step per action of the plan, one task of it (run)
pub struct MigTeller {
    action_by_id: Map<String, Value>,
}

impl Teller for MigTeller {
    fn about(&self, step_id: &str, _task_id: Option<&str>) -> Map<String, Value> {
        let action = self.action_by_id.get(step_id).cloned().unwrap_or_else(|| json!({}));
        let mut out = Map::new();
        out.insert("step".into(), json!(Some(text_at(&action, "kind")).filter(|one| !one.is_empty()).unwrap_or("action")));
        out.insert("action".into(), json!(step_id));
        out.insert("actionName".into(), json!(Some(text_at(&action, "label")).filter(|one| !one.is_empty()).unwrap_or(step_id)));
        if let Some(group) = action.get("group").filter(|one| truthy(Some(one))) {
            out.insert("group".into(), group.clone());
        }
        out
    }

    fn done(&self, _step_id: &str, stat: &Value, about: &Map<String, Value>) -> Option<Map<String, Value>> {
        let kind = about.get("step").and_then(Value::as_str).unwrap_or("");
        let name = about.get("actionName").map(text_of).unwrap_or_default();
        let mut out = Map::new();
        out.insert("kind".into(), json!("action-done"));
        if BATCH_KIND_LIST.contains(&kind) {
            out.insert("text".into(), json!(format!("{name}: done, {}", count_text(stat.get("count")))));
            out.insert("value".into(), json!({ "count": stat.get("count") }));
        } else if kind == "count-compare" {
            let missing = stat.get("missing").and_then(Value::as_i64).unwrap_or(0);
            let number = |key: &str| stat.get(key).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "0".into());
            out.insert("level".into(), if missing > 0 { json!(LEVEL_WARNING) } else { Value::Null });
            let tail = if missing > 0 { format!(", {missing} not") } else { String::new() };
            out.insert("text".into(), json!(format!("{name}: {} of {} records accounted for{tail}", number("accounted"), number("sourceCount"))));
            out.insert("value".into(), json!({ "count": stat.get("count"), "missing": missing }));
        } else if kind == "manual" {
            let by = stat.get("by").filter(|one| truthy(Some(one))).map(|one| format!(" by {}", text_of(one))).unwrap_or_default();
            out.insert("text".into(), json!(format!("{name}: said done{by}")));
        } else {
            out.insert("text".into(), json!(format!("{name}: done")));
        }
        Some(out)
    }

    fn error_kind(&self, about: &Map<String, Value>) -> String {
        if about.get("step").and_then(Value::as_str).is_some_and(|kind| BATCH_KIND_LIST.contains(&kind)) { "batch".into() } else { "action".into() }
    }
}

/// { runList, logList, errorList } of an execution, told from its journal
pub fn journal_log_of(one: &MigExec) -> Value {
    let action_by_id: Map<String, Value> = one.compiled().map(|compiled| list_at(&compiled, "actionList").iter().map(|action| (text_of(&action["id"]), action.clone())).collect()).unwrap_or_default();
    journal_log(&one.instance.event_list(), &MigTeller { action_by_id })
}

/// the records that failed or are in conflict, by table: an error, a warning, with the reason of the first
fn record_error_list(one: &MigExec, table_list: &[Value]) -> Vec<Value> {
    let mut out = Vec::new();
    for table in table_list {
        for (outcome, level) in [("failed", LEVEL_ERROR), ("conflict", LEVEL_WARNING)] {
            let count = table.get(outcome).and_then(Value::as_i64).unwrap_or(0);
            if count == 0 {
                continue;
            }
            let key = text_at(table, "key");
            let found = outcome_list_of(&one.dir, None, Some(outcome), Some(key), 1, 0);
            let first = list_at(&found, "outcomeList").first().cloned().unwrap_or_else(|| json!({}));
            let said = if truthy(first.get("reason")) {
                text_of(&first["reason"])
            } else if truthy(first.get("diff")) {
                list_at(&first, "diff").iter().map(|diff| text_at(diff, "column").to_string()).collect::<Vec<_>>().join(", ")
            } else {
                String::new()
            };
            let what = if outcome == "failed" { "failed" } else { "in conflict (never overwritten)" };
            let tail = if said.is_empty() { String::new() } else { format!("; the first: {said}") };
            let name = Some(text_at(table, "name")).filter(|one| !one.is_empty()).unwrap_or(key);
            out.push(json!({ "level": level, "kind": "record", "where": format!("{name}, its records"), "table": key, "outcome": outcome, "count": count,
                             "message": format!("{count} records {what}{tail}") }));
        }
    }
    out
}

/// the report of an execution as it is now, whatever its state
pub fn report_build(one: &MigExec) -> Value {
    let info = one.describe(true);
    let mut out = Map::new();
    out.insert("format".into(), json!(REPORT_FORMAT));
    out.insert("exec".into(), json!({ "key": one.id, "name": info["name"], "note": text_at(&info, "note"), "timeCreated": info.get("timeCreated") }));
    out.insert("from".into(), info.get("from").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({})));
    out.insert("time".into(), json!(time_now()));
    out.insert("state".into(), info["state"].clone());
    out.insert("reason".into(), json!(text_at(&info, "reason")));
    out.insert("detail".into(), json!(text_at(&info, "detail")));
    out.insert("progress".into(), info["progress"].clone());
    out.insert("count".into(), info["count"].clone());
    out.insert("binding".into(), info.get("bindingDescribe").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({})));
    let (frozen, compiled) = match one.frozen() {
        Ok(frozen) => {
            let compiled = frozen["compiled"].clone();
            (frozen, compiled)
        }
        Err(error) => {
            out.insert("problem".into(), json!(error.message));
            (json!({}), json!({}))
        }
    };
    let action_by_id = info.get("actionById").cloned().unwrap_or_else(|| json!({}));
    let mut by_table: Vec<(String, Value)> = Vec::new();
    for (key, table) in compiled.get("table").and_then(Value::as_object).into_iter().flatten() {
        let mut one_table = json!({ "key": key, "name": table["source"].get("name").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!(key)),
                                    "source": table["source"].get("logical"), "target": table["target"].get("logical"), "match": table.get("match") });
        for outcome in OUTCOME_LIST {
            one_table[outcome] = json!(0);
        }
        by_table.push((key.clone(), one_table));
    }
    let mut action_list = Vec::new();
    for action in list_at(&compiled, "actionList") {
        let id = text_of(&action["id"]);
        let state = action_by_id.get(&id).cloned().unwrap_or_else(|| json!({}));
        let table = action["param"].get("table").cloned().unwrap_or(Value::Null);
        action_list.push(json!({
            "id": id, "kind": action["kind"], "label": Some(text_at(action, "label")).filter(|one| !one.is_empty()).unwrap_or(&id), "group": action.get("group"),
            "table": table, "status": Some(text_at(&state, "status")).filter(|one| !one.is_empty()).unwrap_or("pending"), "count": state.get("count"),
            "attempt": state.get("attempt").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!(0)), "error": state.get("error"), "timeStart": state.get("timeStart"), "timeEnd": state.get("timeEnd"),
        }));
        if matches!(text_at(action, "kind"), "batch-migrate" | "batch-associate") {
            if let Some((_, found)) = by_table.iter_mut().find(|(key, _)| Some(key.as_str()) == table.as_str()) {
                for outcome in OUTCOME_LIST {
                    let now = found[outcome].as_i64().unwrap_or(0);
                    let more = state.get("count").and_then(|count| count.get(outcome)).and_then(Value::as_i64).unwrap_or(0);
                    found[outcome] = json!(now + more);
                }
            }
        }
    }
    let mut group_list = Vec::new();
    for group in list_at(&compiled, "groupList") {
        let status_list: Vec<String> = list_at(group, "actionIdList")
            .iter()
            .map(|aid| action_by_id.get(text_of(aid)).map(|state| text_at(state, "status").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| "pending".into()))
            .collect();
        group_list.push(json!({ "id": group["id"], "kind": group["kind"], "label": Some(text_at(group, "label")).filter(|one| !one.is_empty()).map(Value::from).unwrap_or_else(|| group["id"].clone()),
                                "table": group.get("table"), "actionCount": status_list.len(), "doneCount": status_list.iter().filter(|one| *one == "done").count(),
                                "failedCount": status_list.iter().filter(|one| *one == "failed").count() }));
    }
    let run_list = list_at(&info, "runList").to_vec();
    by_table.sort_by(|(one, _), (two, _)| one.cmp(two));
    let table_list: Vec<Value> = by_table.into_iter().map(|(_, one)| one).collect();
    let is_complete = text_at(&info, "state") == STATE_EXITED && text_at(&info, "reason") == "finished";
    out.insert("timeStart".into(), run_list.first().and_then(|run| run.get("timeStart")).cloned().unwrap_or(Value::Null));
    out.insert("timeEnd".into(), run_list.last().and_then(|run| run.get("timeEnd")).cloned().unwrap_or(Value::Null));
    out.insert("isComplete".into(), json!(is_complete));
    out.insert("tableList".into(), json!(table_list));
    out.insert("groupList".into(), json!(group_list));
    out.insert("actionList".into(), json!(action_list));
    let param_list: Vec<Value> = list_at(&frozen, "paramList")
        .iter()
        .map(|param| {
            Value::Object(["id", "type", "database", "name", "binding"].iter().filter_map(|key| param.get(*key).filter(|value| !value.is_null()).map(|value| (key.to_string(), value.clone()))).collect())
        })
        .collect();
    out.insert("paramList".into(), json!(param_list));
    out.insert("leftOutList".into(), json!(list_at(&frozen, "leftOutList")));
    out.insert("option".into(), compiled.get("option").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({})));
    out.insert("runList".into(), json!(run_list));
    out.insert("logList".into(), json!(list_at(&info, "logList")));
    let mut error_list = list_at(&info, "errorList").to_vec();
    error_list.extend(record_error_list(one, &table_list));
    out.insert("errorList".into(), json!(error_list));
    out.insert("processLog".into(), process_log_of(&one.dir));
    let count = &info["count"];
    let is_clean = is_complete && !truthy(count.get("failed")) && !truthy(count.get("conflict"));
    out.insert("isClean".into(), json!(is_clean));
    Value::Object(out)
}

// ---------- as a file, and read again

pub struct MigReportSpec;

pub static SPEC: MigReportSpec = MigReportSpec;

impl ReportSpec for MigReportSpec {
    fn kind(&self) -> &'static str {
        KIND_REPORT
    }

    fn kind_plan(&self) -> &'static str {
        "mig-report-plan"
    }

    fn kind_exec(&self) -> &'static str {
        "mig-report-exec"
    }

    fn tool_list(&self) -> &'static [&'static str] {
        &["migration"]
    }

    fn report_path(&self) -> &'static str {
        "/mig-report"
    }

    fn word(&self) -> &'static str {
        "migration execution report"
    }

    fn format_prefix(&self) -> &'static str {
        "dmt.mig-report/"
    }

    fn row_count(&self, view: &Value) -> i64 {
        view.get("count").and_then(Value::as_object).into_iter().flatten().filter_map(|(_, value)| value.as_i64()).sum()
    }

    fn outcome_list(&self, folder: &Path, action: &str, wanted: &[String], _batch: Option<i64>, limit: usize, offset: usize) -> Value {
        outcome_list_of(folder, Some(action), wanted.first().map(String::as_str), None, limit, offset)
    }

    fn summary_more(&self, data: &Value) -> Map<String, Value> {
        let mut out = Map::new();
        out.insert("tableCount".into(), json!(list_at(data, "tableList").len()));
        out.insert("progress".into(), data.get("progress").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({})));
        out
    }

    fn is_format_before(&self, _format_said: &str) -> bool {
        false
    }

    fn action_id_list(&self, view: &Value) -> Vec<String> {
        view.get("actionById").and_then(Value::as_object).map(|by| by.keys().cloned().collect()).unwrap_or_default()
    }
}

impl ReportExec for MigExec {
    fn id(&self) -> &str {
        &self.id
    }

    fn data(&self) -> &Value {
        &self.data
    }

    fn folder(&self) -> &str {
        &self.folder
    }

    fn dir(&self) -> &Path {
        &self.dir
    }

    fn report_build(&self) -> Result<Value> {
        Ok(report_build(self))
    }

    fn frozen(&self) -> Result<Value> {
        MigExec::frozen(self)
    }

    fn version_problem(&self) -> String {
        MigExec::version_problem(self, None)
    }

    fn describe_detailed(&self) -> Value {
        self.describe(true)
    }
}

pub fn report_export(one: &MigExec, ask: &ExportAsk) -> Result<Value> {
    report_file::report_export(&SPEC, &one.store, one, ask)
}

pub fn export_size(one: &MigExec) -> Value {
    report_file::export_size(&SPEC, one)
}

pub fn report_list(store: &Store) -> Result<Vec<Value>> {
    report_file::report_list(&SPEC, store)
}

pub fn report_get(store: &Store, key: &str) -> Result<Value> {
    report_file::report_get(&SPEC, store, key)
}

pub fn report_plan(store: &Store, key: &str) -> Result<Value> {
    report_file::report_plan(&SPEC, store, key)
}

pub fn report_exec(store: &Store, key: &str) -> Result<Value> {
    report_file::report_exec(&SPEC, store, key)
}

pub fn report_outcome_list(store: &Store, key: &str, action: &str, outcome: Option<&str>, limit: usize, offset: usize) -> Result<Value> {
    let wanted: Vec<String> = outcome.filter(|one| !one.is_empty()).map(|one| vec![one.to_string()]).unwrap_or_default();
    report_file::report_outcome_list(&SPEC, store, key, action, &wanted, None, limit, offset)
}

pub fn report_remove(store: &mut Store, key: &str) -> Result<Value> {
    report_file::report_remove(&SPEC, store, key)
}
