//! What the runs of a check execution did, told from its journal as python tells it
//! (`dmt/check/check_log.py`): its steps are connect.{param}, prepare.{action}, batch.{action} (a task a
//! batch). The runs, the log and the errors are dmt-core's (run/run_log.rs); this says what a step is about.

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_base::value::{text_at, text_of};
use dmt_core::run::run_log::{LEVEL_ERROR, Teller};

/// ('batch', 'a1') of batch.a1; ('connect', 'source') of connect.source
fn step_of(step_id: &str) -> (&str, &str) {
    step_id.split_once('.').unwrap_or((step_id, ""))
}

/// the counts of rows, in words: 30 checked: 28 same, 2 missing
pub fn count_text(count: &Value) -> String {
    if count.get("sourceCount").is_some() {
        return format!("{} rows in the source, {} in the target", text_of(count.get("sourceCount").unwrap_or(&Value::Null)), text_of(count.get("targetCount").unwrap_or(&Value::Null)));
    }
    let part: Vec<String> = ["same", "different", "missing", "ambiguous", "failed"]
        .iter()
        .filter(|key| count.get(**key).is_some_and(|one| dmt_base::value::truthy(Some(one))))
        .map(|key| format!("{} {key}", text_of(&count[*key])))
        .collect();
    let checked = count.get("checked").map(text_of).unwrap_or_else(|| "0".into());
    format!("{checked} checked{}", if part.is_empty() { String::new() } else { format!(": {}", part.join(", ")) })
}

/// the steps of a check execution, and the names of its actions
pub struct CheckTeller {
    pub name_by_action: HashMap<String, String>,
}

impl Teller for CheckTeller {
    fn about(&self, step_id: &str, task_id: Option<&str>) -> Map<String, Value> {
        let (kind, rest) = step_of(step_id);
        let mut out = Map::new();
        out.insert("step".into(), json!(kind));
        if kind == "connect" {
            out.insert("param".into(), json!(rest));
        } else if kind == "prepare" || kind == "batch" {
            out.insert("action".into(), json!(rest));
            out.insert("actionName".into(), json!(self.name_by_action.get(rest).map(String::as_str).unwrap_or(rest)));
            if let Some(index) = task_id.filter(|_| kind == "batch").filter(|task| !task.is_empty() && task.chars().all(|one| one.is_ascii_digit())).and_then(|task| task.parse::<i64>().ok()) {
                out.insert("batch".into(), json!(index));
            }
        }
        out
    }

    fn where_of(&self, about: &Map<String, Value>) -> String {
        let text = |key: &str| about.get(key).map(text_of).unwrap_or_else(|| "None".into());
        match about.get("step").and_then(Value::as_str) {
            Some("connect") => return format!("the workers of {}", text("param")),
            Some("prepare") => return format!("{}, cutting its batches", text("actionName")),
            _ => {}
        }
        if let Some(batch) = about.get("batch").and_then(Value::as_i64) {
            return format!("{}, batch {}", text("actionName"), batch + 1);
        }
        if about.get("action").is_some_and(|one| dmt_base::value::truthy(Some(one))) {
            return text("actionName");
        }
        "the run".into()
    }

    fn done(&self, step_id: &str, stat: &Value, about: &Map<String, Value>) -> Option<Map<String, Value>> {
        let (step, rest) = step_of(step_id);
        let name = about.get("actionName").map(text_of).unwrap_or_default();
        let number = |key: &str| stat.get(key).filter(|one| dmt_base::value::truthy(Some(one))).map(text_of).unwrap_or_else(|| "0".into());
        let (kind, text, value) = match step {
            "connect" => {
                let user = text_at(stat, "user");
                let text = format!("{rest}: {} of {} workers answer{}", stat.get("workerHealthy").map(text_of).unwrap_or_else(|| "0".into()), stat.get("workerCount").map(text_of).unwrap_or_else(|| "0".into()), if user.is_empty() { String::new() } else { format!(", as {user}") });
                ("connect-done", text, json!({ "workerHealthy": stat.get("workerHealthy"), "workerCount": stat.get("workerCount"), "user": stat.get("user") }))
            }
            "prepare" => ("prepare-done", format!("{name}: {} rows in {} batches", number("rowCount"), number("batchCount")), json!({ "rowCount": stat.get("rowCount"), "batchCount": stat.get("batchCount") })),
            "batch" => (
                "batch-all-done",
                format!("{name}: every batch done, {}", count_text(stat.get("count").filter(|one| !one.is_null()).unwrap_or(&json!({})))),
                json!({ "count": stat.get("count"), "batchCount": stat.get("batchCount") }),
            ),
            _ => return None,
        };
        let mut out = Map::new();
        out.insert("kind".into(), json!(kind));
        out.insert("text".into(), json!(text));
        out.insert("value".into(), value);
        Some(out)
    }

    fn error_kind(&self, about: &Map<String, Value>) -> String {
        match about.get("step").and_then(Value::as_str) {
            Some("batch") => "batch".into(),
            Some(step) if !step.is_empty() => step.into(),
            _ => "task".into(),
        }
    }
}

/// the rows that could not be judged (outcome failed), by action: { level, kind: row, where, action,
/// actionName, count, message } with the reason of the first, when a receipt says it
pub fn row_error_list(action_list: &[Value]) -> Vec<Value> {
    let mut out = Vec::new();
    for one in action_list {
        let action = one.get("action").filter(|one| one.is_object()).unwrap_or(one);
        let count = one.get("count").and_then(|count| count.get("failed")).and_then(Value::as_i64).unwrap_or(0);
        if count == 0 {
            continue;
        }
        let first = one.get("sampleList").and_then(|sample| sample.get("failed")).and_then(Value::as_array).and_then(|list| list.first()).cloned().unwrap_or_else(|| json!({}));
        let name = [action.get("name"), action.get("id")].into_iter().flatten().find(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(Value::Null);
        let reason = first.get("reason").filter(|one| dmt_base::value::truthy(Some(one))).map(text_of);
        out.push(json!({
            "level": LEVEL_ERROR, "kind": "row", "where": format!("{}, its rows", text_of(&name)), "action": action.get("id"), "actionName": name, "count": count,
            "message": format!("{count} rows could not be judged{}", reason.map(|reason| format!("; the first: {reason}")).unwrap_or_default()),
        }));
    }
    out
}
