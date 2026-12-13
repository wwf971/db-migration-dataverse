//! An instance: a folder whose state is its journal (doc/dmt_impl_execution.md#the-journal), as python keeps
//! it (`dmt/run/instance.py`), file for file, so a run begun by either is gone on with by the other. A check
//! execution and a migration execution are both instances.
//!
//! ```text
//! {instance}/
//!   journal.jsonl     every event, appended: the truth of what was done
//!   run.lock          who runs it now: { pid, host, runId, heartbeat, timeStart }; absent while nothing runs
//!   control.json      a request to the run: { request: pause | stop, time, by }; anyone may write it
//!   run.log           what a detached run printed
//! ```
//!
//! The state is never written: it is the replay of the journal (state_replay). What was started and not
//! journaled as done is done again.

use serde_json::{Map, Value, json};
use std::io::Write;
use std::path::{Path, PathBuf};

use dmt_base::error::{Error, Result};
use dmt_base::json_text::json_text;
use dmt_base::value::{text_at, text_of, truthy};

use super::journal::{Journal, jsonl_read};
use crate::fileio::{disk_error, json_read, json_write_atomic};
use crate::ids::time_now;
use crate::process::{host_name, pid_alive};

pub const JOURNAL_FILE: &str = "journal.jsonl";
pub const LOCK_FILE: &str = "run.lock";
pub const CONTROL_FILE: &str = "control.json";
pub const RUN_LOG_FILE: &str = "run.log";

pub const HEARTBEAT_SEC: f64 = 2.0;
pub const HEARTBEAT_STALE_SEC: f64 = 20.0;

pub const STATUS_CREATED: &str = "created";
pub const STATUS_RUNNING: &str = "running";
pub const STATUS_PAUSED: &str = "paused";
pub const STATUS_STOPPED: &str = "stopped";
pub const STATUS_INTERRUPTED: &str = "interrupted";
pub const STATUS_FAILED: &str = "failed";
pub const STATUS_COMPLETED: &str = "completed";

/// seconds since the epoch, as python's time.time()
pub fn time_epoch() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|time| time.as_secs_f64()).unwrap_or(0.0)
}

/// the lock of a run: made only when absent, kept alive by a heartbeat, taken over when its holder is gone
pub struct RunLock {
    pub file: PathBuf,
}

impl RunLock {
    pub fn new(folder: &Path) -> RunLock {
        RunLock { file: folder.join(LOCK_FILE) }
    }

    /// its holder; None when nothing holds it; a file that cannot be read is a holder long gone
    pub fn read(&self) -> Option<Value> {
        match std::fs::read_to_string(&self.file) {
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => None,
            Err(_) => Some(json!({ "pid": -1, "host": "", "heartbeat": 0 })),
            Ok(text) => match serde_json::from_str::<Value>(&text) {
                Ok(value) => Some(value),
                Err(_) => Some(json!({ "pid": -1, "host": "", "heartbeat": 0 })),
            },
        }
    }

    pub fn holder_alive(&self, holder: Option<&Value>) -> bool {
        let read;
        let holder = match holder {
            Some(holder) => Some(holder),
            None => {
                read = self.read();
                read.as_ref()
            }
        };
        let Some(holder) = holder.filter(|one| truthy(Some(one))) else { return false };
        let heartbeat = holder.get("heartbeat").and_then(Value::as_f64).unwrap_or(0.0);
        if time_epoch() - heartbeat > HEARTBEAT_STALE_SEC {
            return false;
        }
        if text_at(holder, "host") == host_name() {
            let pid = holder.get("pid").and_then(Value::as_i64).unwrap_or(0);
            return pid > 0 && pid <= u32::MAX as i64 && pid_alive(pid as u32);
        }
        true
    }

    /// the lock taken; answers the holder found gone (a run interrupted), or refuses while one is alive
    pub fn acquire(&self, run_id: &str) -> Result<Option<Value>> {
        let record = json!({ "pid": std::process::id(), "host": host_name(), "runId": run_id, "heartbeat": time_epoch(), "timeStart": time_now() });
        let mut gone = None;
        for _ in 0..3 {
            match std::fs::OpenOptions::new().write(true).create_new(true).open(&self.file) {
                Ok(mut file) => {
                    file.write_all(json_text(&record, None, true).as_bytes()).and_then(|_| file.flush()).and_then(|_| file.sync_all()).map_err(|error| disk_error(&self.file, error))?;
                    return Ok(gone);
                }
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                    let holder = self.read();
                    if self.holder_alive(holder.as_ref()) {
                        let holder = holder.unwrap_or(Value::Null);
                        return Err(Error::new(-1, format!("RuntimeError: it runs already: pid {} on {}, run {}", text_of(&holder["pid"]), text_of(&holder["host"]), text_of(&holder["runId"]))));
                    }
                    gone = holder;
                    let _ = std::fs::remove_file(&self.file);
                }
                Err(error) => return Err(disk_error(&self.file, error)),
            }
        }
        Err(Error::new(-1, "RuntimeError: the lock could not be taken"))
    }

    pub fn beat(&self, run_id: &str) {
        let Some(mut holder) = self.read().filter(Value::is_object) else { return };
        if text_at(&holder, "runId") != run_id {
            return;
        }
        holder["heartbeat"] = json!(time_epoch());
        let _ = json_write_atomic(&self.file, &holder);
    }

    pub fn release(&self, run_id: &str) {
        let holder = self.read().unwrap_or(Value::Null);
        if text_at(&holder, "runId") == run_id && self.file.exists() {
            let _ = std::fs::remove_file(&self.file);
        }
    }
}

pub struct Instance {
    pub dir: PathBuf,
    pub journal_file: PathBuf,
    pub lock: RunLock,
    pub control_file: PathBuf,
}

impl Instance {
    pub fn new(folder: &Path) -> Instance {
        Instance { dir: folder.to_path_buf(), journal_file: folder.join(JOURNAL_FILE), lock: RunLock::new(folder), control_file: folder.join(CONTROL_FILE) }
    }

    pub fn journal(&self) -> Journal {
        Journal::new(&self.journal_file)
    }

    pub fn event_list(&self) -> Vec<Value> {
        jsonl_read(&self.journal_file).0
    }

    pub fn control_request(&self, request: &str, by: &str) -> Result<()> {
        if request != "pause" && request != "stop" {
            return Err(dmt_base::error::invalid("ValueError: a request is pause or stop"));
        }
        json_write_atomic(&self.control_file, &json!({ "request": request, "time": time_now(), "by": by }))
    }

    /// the request written to the run, taken away
    pub fn control_take(&self) -> Option<Value> {
        if !self.control_file.exists() {
            return None;
        }
        let found = json_read(&self.control_file).ok().flatten();
        let _ = std::fs::remove_file(&self.control_file);
        found
    }

    pub fn state(&self) -> InstanceState {
        state_replay(&self.event_list(), Some(&self.lock))
    }
}

/// what the journal says now: the runs, the steps and their tasks, the workers of the last run, each as
/// python's dicts are (the keys they are written with)
#[derive(Debug, Default)]
pub struct InstanceState {
    pub created: Option<Value>,
    pub run_list: Vec<Map<String, Value>>,
    pub step_by_id: Map<String, Value>,
    pub task_by_key: Map<String, Value>,
    pub status: String,
    pub event_count: usize,
    pub lock_holder: Option<Value>,
    pub worker_by_id: Map<String, Value>,
}

fn step_new(step_id: &str) -> Value {
    json!({ "id": step_id, "status": "pending", "taskIdList": [], "taskDone": 0, "taskFailed": 0, "stat": {}, "error": null })
}

fn task_new(step_id: &str, task_id: &str) -> Value {
    json!({ "stepId": step_id, "taskId": task_id, "status": "pending", "attempt": 0, "checkpoint": null, "result": null, "error": null })
}

fn number_add(map: &mut Value, key: &str, amount: i64) {
    let now = map.get(key).and_then(Value::as_i64).unwrap_or(0);
    map[key] = json!(now + amount);
}

pub fn task_key(step_id: &str, task_id: &str) -> String {
    format!("{step_id}\t{task_id}")
}

impl InstanceState {
    pub fn step(&mut self, step_id: &str) -> &mut Value {
        self.step_by_id.entry(step_id.to_string()).or_insert_with(|| step_new(step_id))
    }

    pub fn step_get(&self, step_id: &str) -> Option<&Value> {
        self.step_by_id.get(step_id)
    }

    pub fn step_status(&self, step_id: &str) -> String {
        self.step_by_id.get(step_id).map(|step| text_at(step, "status").to_string()).unwrap_or_else(|| "pending".into())
    }

    pub fn task(&mut self, step_id: &str, task_id: &str) -> &mut Value {
        self.task_by_key.entry(task_key(step_id, task_id)).or_insert_with(|| task_new(step_id, task_id))
    }

    pub fn task_get(&self, step_id: &str, task_id: &str) -> Option<&Value> {
        self.task_by_key.get(&task_key(step_id, task_id))
    }

    /// the ids of the tasks of a step, in their order
    pub fn task_id_list_of(&self, step_id: &str) -> Vec<String> {
        self.step_by_id.get(step_id).map(|step| dmt_base::value::list_at(step, "taskIdList").iter().map(text_of).collect()).unwrap_or_default()
    }

    /// the tasks of a step, each made when the journal named none of it
    pub fn task_list_of(&mut self, step_id: &str) -> Vec<Value> {
        self.task_id_list_of(step_id).iter().map(|task_id| self.task(step_id, task_id).clone()).collect()
    }

    /// the workers of the last run, each with the task it works on now (stepId, taskId) or none
    pub fn worker_list(&self) -> Vec<Value> {
        let mut busy: Map<String, Value> = Map::new();
        if self.status == STATUS_RUNNING {
            for task in self.task_by_key.values() {
                if text_at(task, "status") == "running" {
                    for worker in dmt_base::value::list_at(task, "workerList") {
                        busy.insert(text_of(worker), json!({ "stepId": task["stepId"], "taskId": task["taskId"] }));
                    }
                }
            }
        }
        self.worker_by_id
            .values()
            .map(|one| {
                let mut out = one.clone();
                out["task"] = busy.get(text_at(one, "id")).cloned().unwrap_or(Value::Null);
                out
            })
            .collect()
    }

    pub fn describe(&self) -> Value {
        json!({ "status": self.status, "eventCount": self.event_count, "runCount": self.run_list.len(), "runLast": self.run_list.last(),
                "lockHolder": self.lock_holder, "stepList": self.step_by_id.values().collect::<Vec<_>>() })
    }
}

/// the state a journal says, played again from its first event; with the lock, whether a run goes now
pub fn state_replay(event_list: &[Value], lock: Option<&RunLock>) -> InstanceState {
    let mut state = InstanceState { event_count: event_list.len(), status: STATUS_CREATED.into(), ..Default::default() };
    for event in event_list {
        let kind = text_at(event, "type");
        let step_id = text_at(event, "stepId");
        let task_id = text_at(event, "taskId");
        match kind {
            "instance-create" => state.created = Some(event.clone()),
            "run-start" => {
                state.worker_by_id = Map::new();
                let mut run = Map::new();
                for (key, from) in [("runId", "runId"), ("timeStart", "time"), ("pid", "pid"), ("host", "host"), ("scope", "scope")] {
                    run.insert(key.into(), event.get(from).cloned().unwrap_or(Value::Null));
                }
                run.insert("reason".into(), Value::Null);
                run.insert("timeEnd".into(), Value::Null);
                state.run_list.push(run);
                // a task left running by a run that ended without saying is pending again, and a task or a
                // step that failed is tried again by the new run
                for task in state.task_by_key.values_mut() {
                    if matches!(text_at(task, "status"), "running" | "failed") {
                        task["status"] = json!("pending");
                    }
                }
                for step in state.step_by_id.values_mut() {
                    step["taskFailed"] = json!(0);
                    if text_at(step, "status") == "failed" {
                        step["status"] = json!("running");
                        step["error"] = Value::Null;
                    }
                }
            }
            "run-interrupted" => {
                for run in state.run_list.iter_mut() {
                    if run.get("runId") == event.get("runId") && !truthy(run.get("reason")) {
                        run.insert("reason".into(), json!("interrupted"));
                        run.insert("timeEnd".into(), event.get("time").cloned().unwrap_or(Value::Null));
                    }
                }
            }
            "run-end" => {
                if let Some(run) = state.run_list.last_mut() {
                    for (key, from) in [("reason", "reason"), ("timeEnd", "time"), ("error", "error"), ("stat", "stat")] {
                        run.insert(key.into(), event.get(from).cloned().unwrap_or(Value::Null));
                    }
                }
                for task in state.task_by_key.values_mut() {
                    if text_at(task, "status") == "running" {
                        task["status"] = json!("pending");
                    }
                }
            }
            "step-start" => {
                let task_id_list: Vec<String> = dmt_base::value::list_at(event, "taskIdList").iter().map(text_of).collect();
                let step = state.step(step_id);
                step["status"] = json!("running");
                step["taskIdList"] = json!(task_id_list);
                step["timeStart"] = event.get("time").cloned().unwrap_or(Value::Null);
                for one in &task_id_list {
                    state.task(step_id, one);
                }
            }
            "task-start" => {
                let task = state.task(step_id, task_id);
                let attempt = event.get("attempt").and_then(Value::as_i64).filter(|one| *one != 0).unwrap_or_else(|| task["attempt"].as_i64().unwrap_or(0) + 1);
                task["status"] = json!("running");
                task["attempt"] = json!(attempt);
                task["workerList"] = json!(dmt_base::value::list_at(event, "workerList"));
            }
            "task-cancel" | "task-requeue" => {
                // stopped, or given back by a worker that stopped answering: pending again, nothing kept
                let task = state.task(step_id, task_id);
                if text_at(task, "status") == "running" {
                    task["status"] = json!("pending");
                }
                if kind == "task-requeue" {
                    number_add(task, "requeueCount", 1);
                    task["requeueReason"] = event.get("reason").cloned().unwrap_or(Value::Null);
                    let worker = text_at(event, "worker").to_string();
                    if let Some(found) = state.worker_by_id.get_mut(&worker) {
                        number_add(found, "requeueCount", 1);
                    }
                }
            }
            "worker-list" => {
                state.worker_by_id = Map::new();
                for one in dmt_base::value::list_at(event, "workerList") {
                    let id = text_at(one, "id");
                    if id.is_empty() {
                        continue;
                    }
                    let mut worker = one.as_object().cloned().unwrap_or_default();
                    for (key, value) in [("state", json!("untested")), ("failCount", json!(0)), ("error", Value::Null), ("timeChecked", Value::Null), ("timeNextCheck", Value::Null), ("taskDone", json!(0)), ("requeueCount", json!(0))] {
                        worker.insert(key.into(), value);
                    }
                    state.worker_by_id.insert(id.to_string(), Value::Object(worker));
                }
            }
            "worker-health" => {
                if let Some(found) = state.worker_by_id.get_mut(text_at(event, "workerId")) {
                    for key in ["state", "failCount", "error", "timeChecked", "timeNextCheck"] {
                        found[key] = event.get(key).cloned().unwrap_or(Value::Null);
                    }
                }
            }
            "task-checkpoint" => {
                state.task(step_id, task_id)["checkpoint"] = event.get("data").cloned().unwrap_or(Value::Null);
            }
            "task-done" => {
                let was_done = text_at(state.task(step_id, task_id), "status") == "done";
                if !was_done {
                    number_add(state.step(step_id), "taskDone", 1);
                }
                let task = state.task(step_id, task_id);
                task["status"] = json!("done");
                task["result"] = event.get("result").cloned().unwrap_or(Value::Null);
                task["error"] = Value::Null;
                let worker_list: Vec<String> = dmt_base::value::list_at(task, "workerList").iter().map(text_of).collect();
                for worker in worker_list {
                    if let Some(found) = state.worker_by_id.get_mut(&worker) {
                        number_add(found, "taskDone", 1);
                    }
                }
            }
            "task-fail" => {
                let is_final = truthy(event.get("isFinal"));
                let task = state.task(step_id, task_id);
                task["error"] = event.get("error").cloned().unwrap_or(Value::Null);
                task["status"] = json!(if is_final { "failed" } else { "pending" });
                if is_final {
                    number_add(state.step(step_id), "taskFailed", 1);
                }
            }
            "step-done" => {
                let step = state.step(step_id);
                step["status"] = json!("done");
                step["stat"] = event.get("stat").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
                step["timeEnd"] = event.get("time").cloned().unwrap_or(Value::Null);
            }
            "step-fail" => {
                let step = state.step(step_id);
                step["status"] = json!("failed");
                step["error"] = event.get("error").cloned().unwrap_or(Value::Null);
            }
            "step-reopen" => {
                // done again: the step and its tasks from the start
                for one in state.task_id_list_of(step_id) {
                    let task = state.task(step_id, &one);
                    for (key, value) in [("status", json!("pending")), ("result", Value::Null), ("checkpoint", Value::Null), ("error", Value::Null)] {
                        task[key] = value;
                    }
                }
                let step = state.step(step_id);
                for (key, value) in [("status", json!("pending")), ("taskDone", json!(0)), ("taskFailed", json!(0)), ("round", event.get("round").cloned().unwrap_or(Value::Null)), ("error", Value::Null)] {
                    step[key] = value;
                }
            }
            _ => {}
        }
    }
    let holder = lock.and_then(RunLock::read);
    state.status = match state.run_list.last() {
        None => STATUS_CREATED.into(),
        Some(last) => {
            let reason = last.get("reason").filter(|one| !one.is_null());
            match reason {
                None => {
                    let is_held = lock.is_some_and(|lock| lock.holder_alive(holder.as_ref())) && holder.as_ref().and_then(|one| one.get("runId")) == last.get("runId");
                    if is_held { STATUS_RUNNING.into() } else { STATUS_INTERRUPTED.into() }
                }
                Some(reason) => match text_of(reason).as_str() {
                    "completed" => STATUS_COMPLETED,
                    "paused" | "scope" | "breakpoint" => STATUS_PAUSED,
                    "stopped" => STATUS_STOPPED,
                    "failed" => STATUS_FAILED,
                    "interrupted" => STATUS_INTERRUPTED,
                    _ => STATUS_PAUSED,
                }
                .into(),
            }
        }
    };
    state.lock_holder = holder;
    state
}

/// what the side panel says of an execution made by an earlier version
pub const EARLIER_VERSION_TEXT: &str = "made by an earlier version";

/// '' for an execution of the shape the engine runs now; else why it cannot be run: it was made by an
/// earlier version of the tool. Of both kinds of execution: its item `data`, its plan as frozen (None when
/// there is none) and the format the engine runs
pub fn exec_version_problem(name: &str, data: &Value, frozen: Option<&Value>, format_now: &str) -> String {
    let is_shape_before = data.get("hash").is_none() && data.get("plan").is_some_and(Value::is_object);
    let format_said = frozen.map(|one| text_at(one, "format")).unwrap_or("");
    if !is_shape_before && !(!format_said.is_empty() && format_said != format_now) {
        return String::new();
    }
    format!(
        "the execution {name} was made by an earlier version of the tool{}: it can be looked at, not run. Make a new execution from its plan",
        if format_said.is_empty() { String::new() } else { format!(" (its plan frozen as {format_said})") }
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn event(kind: &str, more: Value) -> Value {
        let mut out = json!({ "type": kind, "time": "t", "runId": "r1" });
        for (key, value) in more.as_object().cloned().unwrap_or_default() {
            out[key.as_str()] = value;
        }
        out
    }

    #[test]
    fn the_state_is_the_journal_played_again() {
        let list = vec![
            json!({ "type": "instance-create", "time": "t0" }),
            event("run-start", json!({ "pid": 1, "host": "h" })),
            event("step-start", json!({ "stepId": "batch.a", "taskIdList": ["0", "1"] })),
            event("task-start", json!({ "stepId": "batch.a", "taskId": "0", "attempt": 1, "workerList": ["w1"] })),
            event("task-done", json!({ "stepId": "batch.a", "taskId": "0", "result": { "n": 1 } })),
            event("task-start", json!({ "stepId": "batch.a", "taskId": "1", "attempt": 1 })),
            event("task-fail", json!({ "stepId": "batch.a", "taskId": "1", "attempt": 1, "isFinal": true, "error": "x" })),
            event("step-fail", json!({ "stepId": "batch.a", "error": "the task 1 failed" })),
            event("run-end", json!({ "reason": "failed", "error": "the step batch.a failed" })),
        ];
        let state = state_replay(&list, None);
        assert_eq!(state.status, STATUS_FAILED);
        assert_eq!(state.step_by_id["batch.a"]["taskDone"], json!(1));
        assert_eq!(state.step_by_id["batch.a"]["taskFailed"], json!(1));
        assert_eq!(state.task_by_key["batch.a\t1"]["status"], json!("failed"));
        // the next run tries what failed again
        let mut more = list.clone();
        more.push(json!({ "type": "run-start", "time": "t2", "runId": "r2" }));
        let state = state_replay(&more, None);
        assert_eq!(state.status, STATUS_INTERRUPTED);
        assert_eq!(state.step_by_id["batch.a"]["status"], json!("running"));
        assert_eq!(state.task_by_key["batch.a\t1"]["status"], json!("pending"));
        assert_eq!(state.task_by_key["batch.a\t0"]["status"], json!("done"));
    }

    #[test]
    fn a_lock_is_taken_once_and_given_back() {
        let folder = std::env::temp_dir().join(format!("dmt-lock-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&folder);
        std::fs::create_dir_all(&folder).unwrap();
        let lock = RunLock::new(&folder);
        assert_eq!(lock.acquire("r1").unwrap(), None);
        assert!(lock.holder_alive(None));
        assert!(lock.acquire("r2").unwrap_err().message.starts_with("RuntimeError: it runs already"));
        lock.beat("r1");
        lock.release("r1");
        assert!(lock.read().is_none());
        // a holder whose heart stopped is gone: its lock is taken over
        std::fs::write(&lock.file, json!({ "pid": std::process::id(), "host": host_name(), "runId": "r0", "heartbeat": 1.0 }).to_string()).unwrap();
        assert_eq!(text_at(&lock.acquire("r3").unwrap().unwrap(), "runId"), "r0");
        let _ = std::fs::remove_dir_all(&folder);
    }

    #[test]
    fn an_execution_of_an_earlier_shape_is_said() {
        assert_eq!(exec_version_problem("e", &json!({ "hash": "h" }), Some(&json!({ "format": "f/3" })), "f/3"), "");
        assert!(exec_version_problem("e", &json!({ "hash": "h" }), Some(&json!({ "format": "f/1" })), "f/3").contains("(its plan frozen as f/1)"));
        assert!(exec_version_problem("e", &json!({ "plan": {} }), None, "f/3").starts_with("the execution e was made by an earlier version of the tool: it"));
    }
}
