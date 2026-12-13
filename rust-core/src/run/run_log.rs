//! What the runs of an execution did, told from its journal (doc/dmt_impl_execution.md#what-the-runs-did),
//! as python tells it (`dmt/run/run_log.py`): the runs (when each started and stopped, where, how it ended),
//! the log of what they did, and every error met. Nothing of it is kept: it is the journal read again. What a
//! kind of execution says of its steps is its teller's (a check execution: rust-check's).
//!
//! A line of the log is { index, time, run, level, kind, text, …what it is about }; an error is { index,
//! time, run, level, kind, where, message, trace?, … }.

use serde_json::{Map, Value, json};
use std::collections::HashSet;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

use dmt_base::value::{list_at, text_at, text_of, truthy};

pub const LEVEL_INFO: &str = "info";
pub const LEVEL_WARNING: &str = "warning";
pub const LEVEL_ERROR: &str = "error";
/// what of run.log a report carries: its end
pub const PROCESS_LOG_MAX: u64 = 64 * 1024;

pub fn run_end_word(reason: &str) -> &str {
    match reason {
        "completed" => "every action done",
        "paused" | "stopped" | "scope" | "breakpoint" => "paused",
        "failed" => "failed",
        "interrupted" => "ended without saying so",
        other => other,
    }
}

/// the first line of a text, at most `size` characters (python's first_line)
pub fn first_line(text: &str, size: usize) -> String {
    let line = text.trim().split('\n').next().unwrap_or("").to_string();
    if line.chars().count() <= size { line } else { format!("{}…", line.chars().take(size - 1).collect::<String>()) }
}

/// a value as python's str() says it: a text as it is, null as None
fn str_of(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(text)) => text.clone(),
        Some(Value::Bool(flag)) => if *flag { "True".into() } else { "False".into() },
        Some(other) => text_of(other),
    }
}

/// what a step of an execution is about, and how it is said: given by what runs on the engine
pub trait Teller {
    /// { step, action?, actionName?, … }: what a step (and a task of it) is about
    fn about(&self, step_id: &str, task_id: Option<&str>) -> Map<String, Value> {
        let _ = task_id;
        let mut out = Map::new();
        out.insert("step".into(), json!(step_id));
        out
    }

    fn where_of(&self, about: &Map<String, Value>) -> String {
        about.get("actionName").or_else(|| about.get("action")).map(|one| text_of(one)).filter(|one| !one.is_empty()).unwrap_or_else(|| "the run".into())
    }

    /// the line of a step done: { kind, text, level?, value? }, or None for no line
    fn done(&self, step_id: &str, stat: &Value, about: &Map<String, Value>) -> Option<Map<String, Value>> {
        let _ = (step_id, stat, about);
        None
    }

    fn error_kind(&self, about: &Map<String, Value>) -> String {
        about.get("step").map(text_of).filter(|one| !one.is_empty()).unwrap_or_else(|| "task".into())
    }
}

/// a value kept unless it is None or '' (python: `one is not None and one != ''`)
fn kept(value: &Value) -> bool {
    !value.is_null() && value.as_str() != Some("")
}

struct Log {
    run_list: Vec<Map<String, Value>>,
    log_list: Vec<Value>,
    error_list: Vec<Value>,
}

impl Log {
    fn run_of(&self, event: &Value) -> Value {
        let run_id = event.get("runId");
        self.run_list.iter().find(|run| run.get("runId") == run_id && run_id.is_some()).map(|run| run["index"].clone()).unwrap_or(Value::Null)
    }

    fn line(&mut self, event: &Value, level: &str, kind: &str, text: &str, value: Vec<(&str, Value)>) {
        let mut one = Map::new();
        one.insert("index".into(), json!(self.log_list.len()));
        one.insert("time".into(), event.get("time").cloned().unwrap_or(Value::Null));
        one.insert("run".into(), self.run_of(event));
        one.insert("level".into(), json!(level));
        one.insert("kind".into(), json!(kind));
        one.insert("text".into(), json!(text));
        for (key, value) in value {
            if kept(&value) {
                one.insert(key.into(), value);
            }
        }
        self.log_list.push(Value::Object(one));
    }

    fn error(&mut self, event: &Value, level: &str, kind: &str, where_said: &str, message: &str, value: Vec<(&str, Value)>) {
        let mut one = Map::new();
        one.insert("index".into(), json!(self.error_list.len()));
        one.insert("time".into(), event.get("time").cloned().unwrap_or(Value::Null));
        one.insert("run".into(), self.run_of(event));
        one.insert("level".into(), json!(level));
        one.insert("kind".into(), json!(kind));
        one.insert("where".into(), json!(where_said));
        one.insert("message".into(), json!(message.trim()));
        for (key, value) in value {
            if kept(&value) {
                one.insert(key.into(), value);
            }
        }
        self.error_list.push(Value::Object(one));
    }
}

fn about_pairs(about: &Map<String, Value>) -> Vec<(&str, Value)> {
    about.iter().map(|(key, value)| (key.as_str(), value.clone())).collect()
}

/// { runList, logList, errorList } of the events of a journal, in their order; what a step is about and
/// how it is said is the teller's
pub fn journal_log(event_list: &[Value], teller: &dyn Teller) -> Value {
    let mut log = Log { run_list: Vec::new(), log_list: Vec::new(), error_list: Vec::new() };
    let mut worker_by: Map<String, Value> = Map::new();
    let mut step_failed_final: HashSet<String> = HashSet::new();
    for event in event_list {
        let kind = text_at(event, "type");
        match kind {
            "instance-create" => {
                let came = event.get("from").cloned().unwrap_or_else(|| json!({}));
                let plan = [str_of(came.get("planName")), str_of(came.get("plan"))].into_iter().find(|one| !one.is_empty()).unwrap_or_else(|| "its plan".into());
                let version = came.get("versionNumber").filter(|one| truthy(Some(one)));
                let said = format!("{plan}{}", version.map(|one| format!(", version {}", text_of(one))).unwrap_or_default());
                let is_unsaved = truthy(came.get("isUnsaved"));
                let text = format!("made from {said}{}", if is_unsaved { " with changes not saved" } else { "" });
                log.line(event, LEVEL_INFO, "made", &text, vec![("planName", came.get("planName").cloned().unwrap_or(Value::Null)), ("versionNumber", came.get("versionNumber").cloned().unwrap_or(Value::Null)), ("isUnsaved", if is_unsaved { json!(true) } else { Value::Null })]);
            }
            "run-start" => {
                let mut run = Map::new();
                run.insert("index".into(), json!(log.run_list.len() + 1));
                run.insert("runId".into(), event.get("runId").cloned().unwrap_or(Value::Null));
                run.insert("timeStart".into(), event.get("time").cloned().unwrap_or(Value::Null));
                run.insert("timeEnd".into(), Value::Null);
                run.insert("reason".into(), Value::Null);
                run.insert("host".into(), event.get("host").cloned().unwrap_or(Value::Null));
                run.insert("pid".into(), event.get("pid").cloned().unwrap_or(Value::Null));
                run.insert("error".into(), Value::Null);
                run.insert("requestCount".into(), json!(0));
                let index = log.run_list.len() + 1;
                log.run_list.push(run);
                worker_by = Map::new();
                let host = Some(str_of(event.get("host"))).filter(|one| !one.is_empty()).unwrap_or_else(|| "a machine".into());
                let pid = match event.get("pid") {
                    None | Some(Value::Null) => "None".to_string(),
                    Some(one) => text_of(one),
                };
                log.line(event, LEVEL_INFO, "run-start", &format!("run {index} started on {host} (process {pid})"), vec![("host", event.get("host").cloned().unwrap_or(Value::Null)), ("pid", event.get("pid").cloned().unwrap_or(Value::Null))]);
            }
            "run-interrupted" => {
                let found = log.run_list.iter_mut().find(|run| run.get("runId") == event.get("runId"));
                let index = match found {
                    Some(run) => {
                        if !truthy(run.get("reason")) {
                            run.insert("reason".into(), json!("interrupted"));
                            run.insert("timeEnd".into(), event.get("time").cloned().unwrap_or(Value::Null));
                        }
                        text_of(&run["index"])
                    }
                    None => "?".into(),
                };
                log.line(event, LEVEL_WARNING, "run-interrupted", &format!("run {index} ended without saying so: the process was killed, or the machine went down"), vec![]);
                log.error(event, LEVEL_WARNING, "crash", "the run", "it ended without saying so: the process was killed, or the machine went down; the next run went on from where it was", vec![]);
            }
            "worker-list" => {
                worker_by = Map::new();
                for one in list_at(event, "workerList") {
                    let id = text_at(one, "id");
                    if !one.is_object() || id.is_empty() {
                        continue;
                    }
                    let label = Some(text_at(one, "label")).filter(|one| !one.is_empty()).unwrap_or(id);
                    let param = one.get("param").filter(|one| truthy(Some(one))).or_else(|| one.get("type")).cloned().unwrap_or(Value::Null);
                    worker_by.insert(id.to_string(), json!({ "label": label, "param": param, "state": "untested" }));
                }
                let label_list: Vec<Value> = worker_by.values().map(|one| one["label"].clone()).collect();
                let text = format!("{} workers: {}", label_list.len(), label_list.iter().map(text_of).collect::<Vec<_>>().join(", "));
                log.line(event, LEVEL_INFO, "worker-list", &text, vec![("workerCount", json!(label_list.len())), ("workerLabelList", json!(label_list))]);
            }
            "worker-health" => {
                let worker_id = text_at(event, "workerId").to_string();
                let worker = worker_by.entry(worker_id.clone()).or_insert_with(|| json!({ "label": event.get("workerId").cloned().unwrap_or(Value::Null), "param": "", "state": "untested" }));
                let before = text_at(worker, "state").to_string();
                worker["state"] = event.get("state").cloned().unwrap_or(Value::Null);
                let label = text_of(&worker["label"]);
                let param = worker.get("param").cloned().unwrap_or(Value::Null);
                let said = vec![("worker", event.get("workerId").cloned().unwrap_or(Value::Null)), ("workerLabel", json!(label)), ("param", param)];
                let state = text_at(event, "state");
                if state == "unhealthy" && event.get("failCount").and_then(Value::as_i64).unwrap_or(0) == 1 {
                    let error = first_line(&str_of(event.get("error")), 300);
                    let mut value = vec![("error", json!(error)), ("timeNextCheck", event.get("timeNextCheck").cloned().unwrap_or(Value::Null))];
                    value.extend(said.clone());
                    log.line(event, LEVEL_WARNING, "worker-down", &format!("{label} does not answer: {error}"), value);
                    log.error(event, LEVEL_WARNING, "worker", &format!("the worker {label}"), &str_of(event.get("error")), said);
                } else if state == "healthy" && before == "unhealthy" {
                    log.line(event, LEVEL_INFO, "worker-up", &format!("{label} answers again"), said);
                }
            }
            "step-done" => {
                let step_id = text_at(event, "stepId");
                let said = teller.about(step_id, None);
                if let Some(told) = teller.done(step_id, event.get("stat").filter(|one| !one.is_null()).unwrap_or(&json!({})), &said) {
                    let mut value: Map<String, Value> = told.get("value").and_then(Value::as_object).cloned().unwrap_or_default();
                    value.extend(said.clone());
                    let level = told.get("level").and_then(Value::as_str).unwrap_or(LEVEL_INFO).to_string();
                    log.line(event, &level, text_at(&Value::Object(told.clone()), "kind"), text_at(&Value::Object(told.clone()), "text"), value.iter().map(|(key, value)| (key.as_str(), value.clone())).collect());
                }
            }
            "exec-exit" => {
                let note = str_of(event.get("note"));
                log.line(event, LEVEL_INFO, "exit", &format!("ended by a person{}", if note.is_empty() { String::new() } else { format!(": {note}") }), vec![("note", if note.is_empty() { Value::Null } else { json!(note) })]);
            }
            "task-fail" => {
                let step_id = text_at(event, "stepId");
                let said = teller.about(step_id, Some(text_at(event, "taskId")));
                let is_final = truthy(event.get("isFinal"));
                let attempt = event.get("attempt").cloned().unwrap_or(Value::Null);
                let where_said = teller.where_of(&said);
                let error = first_line(&str_of(event.get("error")), 300);
                let attempt_text = match &attempt {
                    Value::Null => "None".to_string(),
                    other => text_of(other),
                };
                let text = format!("{where_said}: failed (attempt {attempt_text}), {}: {error}", if is_final { "given up" } else { "tried again" });
                let level = if is_final { LEVEL_ERROR } else { LEVEL_WARNING };
                let mut value = vec![("attempt", attempt.clone()), ("isFinal", json!(is_final)), ("error", json!(error))];
                value.extend(about_pairs(&said));
                log.line(event, level, "task-fail", &text, value);
                let trace = str_of(event.get("trace")).trim().to_string();
                let mut value = vec![("attempt", attempt), ("isFinal", json!(is_final)), ("trace", if trace.is_empty() { Value::Null } else { json!(trace) })];
                value.extend(about_pairs(&said));
                log.error(event, level, &teller.error_kind(&said), &where_said, &str_of(event.get("error")), value);
                if is_final {
                    step_failed_final.insert(step_id.to_string());
                }
            }
            "step-fail" => {
                let step_id = text_at(event, "stepId");
                if step_failed_final.contains(step_id) {
                    continue;
                }
                let said = teller.about(step_id, None);
                let where_said = teller.where_of(&said);
                let error = first_line(&str_of(event.get("error")), 300);
                let mut value = vec![("error", json!(error))];
                value.extend(about_pairs(&said));
                log.line(event, LEVEL_ERROR, "step-fail", &format!("{where_said}: {error}"), value);
                let kind = said.get("step").map(text_of).filter(|one| !one.is_empty()).unwrap_or_else(|| "step".into());
                log.error(event, LEVEL_ERROR, &kind, &where_said, &str_of(event.get("error")), about_pairs(&said));
            }
            "task-requeue" => {
                let said = teller.about(text_at(event, "stepId"), Some(text_at(event, "taskId")));
                let worker = text_at(event, "worker");
                let label = worker_by.get(worker).map(|one| text_of(&one["label"])).filter(|one| !one.is_empty()).or_else(|| Some(worker.to_string()).filter(|one| !one.is_empty())).unwrap_or_else(|| "a worker".into());
                let where_said = teller.where_of(&said);
                let mut value = vec![("worker", event.get("worker").cloned().unwrap_or(Value::Null)), ("workerLabel", json!(label))];
                value.extend(about_pairs(&said));
                log.line(event, LEVEL_WARNING, "task-requeue", &format!("{where_said}: given back by {label}, which stopped answering; done again by another worker"), value.clone());
                let reason = Some(str_of(event.get("reason"))).filter(|one| !one.is_empty()).unwrap_or_else(|| format!("{label} stopped answering"));
                log.error(event, LEVEL_WARNING, "requeue", &where_said, &reason, value);
            }
            "run-pause-request" | "run-stop-request" => {
                let by = str_of(event.get("by"));
                let text = format!("a pause was asked{}", if by.is_empty() { String::new() } else { format!(" by {by}") });
                log.line(event, LEVEL_INFO, if kind == "run-pause-request" { "pause-request" } else { "stop-request" }, &text, vec![("by", json!(by))]);
            }
            "run-end" => {
                let request: i64 = event.get("stat").and_then(Value::as_object).map(|stat| stat.values().filter(|one| one.is_object()).map(|one| one.get("request").and_then(Value::as_i64).unwrap_or(0)).sum()).unwrap_or(0);
                let found = log.run_list.iter_mut().find(|run| run.get("runId") == event.get("runId"));
                let index = match found {
                    Some(run) => {
                        run.insert("reason".into(), event.get("reason").cloned().unwrap_or(Value::Null));
                        run.insert("timeEnd".into(), event.get("time").cloned().unwrap_or(Value::Null));
                        run.insert("error".into(), event.get("error").cloned().unwrap_or(Value::Null));
                        run.insert("requestCount".into(), json!(request));
                        text_of(&run["index"])
                    }
                    None => "?".into(),
                };
                let reason = str_of(event.get("reason"));
                let error = event.get("error").filter(|one| truthy(Some(one))).map(|one| str_of(Some(one)));
                let text = format!("run {index} ended: {}{}", run_end_word(&reason), error.as_ref().map(|one| format!(": {}", first_line(one, 300))).unwrap_or_default());
                let level = if reason == "failed" && error.is_some() { LEVEL_ERROR } else { LEVEL_INFO };
                log.line(event, level, "run-end", &text, vec![("reason", json!(reason)), ("requestCount", json!(request)), ("error", error.as_ref().map(|one| json!(first_line(one, 300))).unwrap_or(Value::Null))]);
                // the error of a run that failed whole (its engine, not a batch: those are said by their task)
                if let Some(error) = &error {
                    if step_failed_final.is_empty() {
                        log.error(event, LEVEL_ERROR, "run", "the run", error, vec![]);
                    }
                }
                step_failed_final = HashSet::new();
            }
            _ => {}
        }
    }
    let run_list: Vec<Value> = log.run_list.into_iter().map(Value::Object).collect();
    json!({ "runList": run_list, "logList": log.log_list, "errorList": log.error_list })
}

/// what the detached runs printed (run.log), its end: { text, size, isCut }; None when none ran detached
pub fn process_log_of(folder: &Path) -> Value {
    let path = folder.join("run.log");
    let Ok(mut file) = std::fs::File::open(&path) else { return Value::Null };
    let Ok(size) = file.metadata().map(|meta| meta.len()) else { return Value::Null };
    if size > PROCESS_LOG_MAX && file.seek(SeekFrom::Start(size - PROCESS_LOG_MAX)).is_err() {
        return Value::Null;
    }
    let mut data = Vec::new();
    if file.read_to_end(&mut data).is_err() {
        return Value::Null;
    }
    let mut text = String::from_utf8_lossy(&data).into_owned();
    if size > PROCESS_LOG_MAX {
        // from the first whole line
        if let Some((_, rest)) = text.split_once('\n') {
            text = rest.to_string();
        }
    }
    json!({ "text": text, "size": size, "isCut": size > PROCESS_LOG_MAX })
}
