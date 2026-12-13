//! The check execution (doc/chk_impl.md#the-execution), as python keeps it (`dmt/check/check_exec.py`): a
//! check plan run as it was when the execution was made. Its items (in the data folder of its plan) say
//! what it is; its run folder what happened:
//!
//! ```text
//! {id}           check-exec          { name, from, derivedFrom?, hash, note, timeCreated }
//! {id}.frozen    check-plan-frozen   the plan as frozen: every action compiled (its spec)
//! {id}.report    check-report        its report, once it is complete
//!
//! run/{folder}/{id}/   journal.jsonl, run.lock, control.json, run.log   the engine's (dmt-core run/)
//!                      prepare/{action}.json   its batches (ranges of ids), the index of the target in short
//!                      key/{action}.json       for rows found by a key or by an expression, that index
//!                      outcome/{action}/{batch}.jsonl   the outcome of every row of a batch
//! ```
//!
//! It runs on the engine (dmt-core run/engine.rs) in three kinds of step, and **what an action means is
//! rust-common/check's**: the batches cut, the index of the target read, every row judged, by the code the
//! Migration check execution tool runs.
//!
//! ```text
//! step connect.{param}     every worker of a parameter asked whether it answers, by every run
//! step prepare.{action}    the batches of the action cut (and the index of the target read)
//! step batch.{action}      one task per batch: the rows of its range judged, their outcomes written
//! ```
//!
//! What it does not do yet is python's: an execution made or derived (a plan resolved and frozen), and a
//! run through a connection whose way Rust has not (exec_run passes it on).

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use dmt_base::error::{Error, Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::action::{Batch, BatchEnv, BatchError, IndexStat, TableSet, TargetIndex, batch_run, count_run, source_cut, target_index_build};
use dmt_check::compile::{ActionSpec, Identify};
use dmt_core::api::pass_on;
use dmt_core::fileio::{hash_data, json_read, json_write_atomic};
use dmt_core::ids::time_now;
use dmt_core::project::Project;
use dmt_core::resource::Store;
use dmt_core::run::engine::{Admit, Engine, Lease, RunContext, StepHandler, TaskContext, TaskError, data_of};
use dmt_core::run::instance::{Instance, InstanceState, RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_RUNNING, exec_version_problem, task_key};
use dmt_core::run::journal::{jsonl_iter, jsonl_write_atomic};
use dmt_core::run::run_log::{journal_log, process_log_of};
use dmt_core::run::worker::{CHECK_MAX_SEC_DEFAULT, Probe, Worker, WorkerPool};
use dmt_core::workspace::{Put, Workspace, folder_describe};
use dmt_driver::auth::Connection;
use dmt_driver::connection::{ConnectionConfig, SecretMap};
use dmt_driver::webapi::Driver;
use dmt_driver::{DriverError, Stop};

use crate::receipt::{count_add, count_empty, key_file, outcome_file, outcome_list_of, prepare_file, receipt_build, receipt_finish, side_said};
use crate::spec::{KIND_ROW_COMPARE, action_spec_of, identify_reads_target, table_set_of, worker_need};
use crate::teller::{CheckTeller, row_error_list};

pub const KIND_EXEC: &str = "check-exec";
pub const KIND_FROZEN: &str = "check-plan-frozen";
pub const KIND_REPORT: &str = "check-report";
pub const FROZEN_FORMAT: &str = "dmt.check-plan-frozen/3";
/// the report (doc/chk_impl.md#the-report); /1 is still read
pub const REPORT_FORMAT: &str = "dmt.check-report/2";
const ROOT_PATH: &str = "/check";

pub const STATE_BEFORE: &str = "before";
pub const STATE_ONGOING: &str = "ongoing";
pub const STATE_PAUSED: &str = "paused";
pub const STATE_COMPLETE: &str = "complete";

/// at most how long an unhealthy worker waits before it is asked again (the plan option workerCheckMaxSec)
const WORKER_CHECK_MAX_SEC: f64 = 120.0;
const WORKER_KEY_LIST: [&str; 15] = ["id", "param", "database", "connection", "connectionName", "user", "pool", "label", "state", "failCount", "error", "timeChecked", "timeNextCheck", "taskDone", "requeueCount"];

pub fn exec_path(eid: &str, part: &[&str]) -> String {
    let mut out = format!("{ROOT_PATH}/exec/{eid}");
    for one in part {
        out.push('/');
        out.push_str(one);
    }
    out
}

pub fn key_frozen(eid: &str) -> String {
    format!("{eid}.frozen")
}

pub fn key_report(eid: &str) -> String {
    format!("{eid}.report")
}

/// the run folder of an execution in a data folder: run/{folder}/{id}
pub fn run_dir(project: &Project, folder: &str, eid: &str) -> PathBuf {
    folder.split('/').fold(project.path(&["run"]), |path, part| path.join(part)).join(eid)
}

fn message_of(error: &Error) -> String {
    error.message.clone()
}

// ---------- the execution

pub struct CheckExec {
    pub store: Store,
    pub id: String,
    pub folder: String,
    pub data: Value,
    pub dir: PathBuf,
    pub instance: Instance,
}

impl CheckExec {
    pub fn open(store: Store, eid: &str) -> Result<CheckExec> {
        let record = store.workspace.record(eid).filter(|one| one.kind == KIND_EXEC).ok_or_else(|| not_found(format!("no check execution {eid}")))?;
        let folder = record.folder.clone();
        let data = store.workspace.data(eid)?.filter(Value::is_object).unwrap_or_else(|| json!({}));
        let dir = run_dir(&store.project, &folder, eid);
        let instance = Instance::new(&dir);
        Ok(CheckExec { store, id: eid.to_string(), folder, data, dir, instance })
    }

    fn workspace(&self) -> &Workspace {
        &self.store.workspace
    }

    pub fn name(&self) -> String {
        Some(text_at(&self.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id).to_string()
    }

    // ----- what it runs
    fn frozen_read(&self) -> Option<Value> {
        self.workspace().data(&key_frozen(&self.id)).ok().flatten()
    }

    /// '' for an execution of the current shape; else why it cannot be run
    pub fn version_problem(&self, frozen: Option<&Value>) -> String {
        let read;
        let frozen = match frozen {
            Some(one) => Some(one),
            None => {
                read = self.frozen_read();
                read.as_ref()
            }
        };
        exec_version_problem(&self.name(), &self.data, frozen, FROZEN_FORMAT)
    }

    /// the plan it froze, held to the hash it was made with: an execution never runs another plan
    pub fn frozen(&self) -> Result<Value> {
        let frozen = self.frozen_read();
        let why = self.version_problem(frozen.as_ref());
        if !why.is_empty() {
            return Err(conflict(why));
        }
        let Some(frozen) = frozen.filter(|one| truthy(Some(one))) else {
            return Err(not_found(format!("the check execution {} lost the plan it froze", self.id)));
        };
        let body: Map<String, Value> = frozen.as_object().into_iter().flatten().filter(|(key, _)| *key != "time" && *key != "hash").map(|(key, value)| (key.clone(), value.clone())).collect();
        if Some(hash_data(&Value::Object(body))) != self.data.get("hash").and_then(Value::as_str).map(str::to_string) {
            return Err(conflict(format!("the plan the execution {} froze changed since: an execution never runs another plan", self.id)));
        }
        Ok(frozen)
    }

    // ----- its state
    pub fn state(&self) -> InstanceState {
        self.instance.state()
    }

    /// { state, reason, detail }: before | ongoing | paused (why) | complete
    pub fn state_of(&self, st: &InstanceState) -> Map<String, Value> {
        let (state, reason, detail) = match st.status.as_str() {
            STATUS_COMPLETED => (STATE_COMPLETE, "", String::new()),
            STATUS_CREATED => (STATE_BEFORE, "", String::new()),
            STATUS_RUNNING => (STATE_ONGOING, "", String::new()),
            STATUS_INTERRUPTED => (STATE_PAUSED, "crash", "the run ended without saying: it goes on from where it was".to_string()),
            STATUS_FAILED => {
                let failed: Vec<String> = st.step_by_id.values().filter(|step| text_at(step, "status") == "failed").take(3).map(|step| format!("{}: {}", text_at(step, "id"), text_at(step, "error"))).collect();
                let detail = if failed.is_empty() { st.run_list.last().and_then(|run| run.get("error")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default() } else { failed.join("; ") };
                (STATE_PAUSED, "failed", detail)
            }
            _ => (STATE_PAUSED, "paused", String::new()),
        };
        data_of([("state", json!(state)), ("reason", json!(reason)), ("detail", json!(detail))])
    }

    /// one action as the journal says it: its state, its batches each with its state and counts, the
    /// counts summed
    pub fn action_state(&self, spec: &Value, st: &InstanceState, is_ongoing: bool) -> Value {
        let aid = text_at(spec, "id").to_string();
        let kind = text_at(spec, "kind").to_string();
        let pending = json!({ "status": "pending" });
        let prepare = st.step_get(&format!("prepare.{aid}")).cloned().unwrap_or_else(|| pending.clone());
        let prepare_task = st.task_get(&format!("prepare.{aid}"), "run").cloned().unwrap_or_else(|| json!({}));
        let batch_step = st.step_get(&format!("batch.{aid}")).cloned().unwrap_or_else(|| pending.clone());
        let prepared = if text_at(&prepare, "status") == "done" { json_read(&prepare_file(&self.dir, &aid)).ok().flatten() } else { None };
        let mut batch_list: Vec<Value> = Vec::new();
        let mut count = if kind == KIND_ROW_COMPARE { count_empty() } else { json!({}) };
        for batch in prepared.as_ref().map(|one| list_at(one, "batchList")).unwrap_or(&[]) {
            let index = batch.get("index").cloned().unwrap_or(Value::Null);
            let task = st.task_get(&format!("batch.{aid}"), &text_of(&index)).cloned().unwrap_or_else(|| json!({}));
            let status = Some(text_at(&task, "status")).filter(|one| !one.is_empty()).unwrap_or("pending");
            let state = match status {
                "done" => "done",
                "failed" => "failed",
                "running" if is_ongoing => "running",
                _ => "pending",
            };
            let result = task.get("result").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            if state == "done" {
                count_add(&mut count, result.get("count"));
            }
            let mut one = Map::new();
            one.insert("index".into(), index);
            one.insert("state".into(), json!(state));
            one.insert("result".into(), if state == "done" { result } else { Value::Null });
            one.insert("rowCount".into(), batch.get("rowCount").cloned().unwrap_or(Value::Null));
            if let Some(error) = task.get("error").filter(|one| truthy(Some(one))).filter(|_| state != "done") {
                one.insert("error".into(), error.clone());
            }
            batch_list.push(Value::Object(one));
        }
        let done = batch_list.iter().filter(|one| text_at(one, "state") == "done").count();
        let failed = batch_list.iter().filter(|one| text_at(one, "state") == "failed").count();
        let error = if text_at(&prepare, "status") != "done" {
            prepare.get("error").filter(|one| truthy(Some(one))).or_else(|| prepare_task.get("error")).cloned().unwrap_or(Value::Null)
        } else {
            batch_step.get("error").cloned().unwrap_or(Value::Null)
        };
        let state = if text_at(&prepare, "status") == "failed" {
            "failed"
        } else if text_at(&prepare, "status") != "done" {
            // cutting its batches only while its task runs: a step started whose task waits for a worker is waiting
            if text_at(&prepare_task, "status") == "running" && is_ongoing { "preparing" } else { "pending" }
        } else if !batch_list.is_empty() && done == batch_list.len() {
            "done"
        } else if failed > 0 {
            "failed"
        } else if batch_list.iter().any(|one| text_at(one, "state") == "running") {
            "running"
        } else if done == 0 {
            "pending"
        } else if !is_ongoing {
            "paused"
        } else {
            "running"
        };
        let mut mini = json!({ "state": state, "count": count.clone(), "isClean": false, "summary": "" });
        receipt_finish(&kind, &mut mini);
        let mut out = Map::new();
        out.insert("id".into(), json!(aid));
        out.insert("kind".into(), json!(kind));
        out.insert("name".into(), json!(Some(text_at(spec, "name")).filter(|one| !one.is_empty()).unwrap_or(&aid)));
        out.insert("source".into(), side_said(spec.get("source").unwrap_or(&Value::Null)));
        out.insert("target".into(), side_said(spec.get("target").unwrap_or(&Value::Null)));
        out.insert("state".into(), json!(state));
        out.insert("isClean".into(), mini["isClean"].clone());
        out.insert("summary".into(), mini["summary"].clone());
        out.insert("rowCount".into(), prepared.as_ref().and_then(|one| one.get("rowCount")).cloned().unwrap_or(Value::Null));
        out.insert("batchTotal".into(), json!(batch_list.len()));
        out.insert("batchDone".into(), json!(done));
        out.insert("batchFailed".into(), json!(failed));
        out.insert("count".into(), count);
        out.insert("error".into(), error);
        out.insert("batchList".into(), json!(batch_list));
        out.insert("prepared".into(), prepared.unwrap_or(Value::Null));
        Value::Object(out)
    }

    /// what its runs did, from its journal: { runList, logList, errorList }
    pub fn journal_log(&self, frozen: Option<&Value>) -> Value {
        let name_by_action: HashMap<String, String> = frozen
            .map(|one| list_at(one, "actionList"))
            .unwrap_or(&[])
            .iter()
            .map(|spec| (text_at(spec, "id").to_string(), Some(text_at(spec, "name")).filter(|one| !one.is_empty()).unwrap_or(text_at(spec, "id")).to_string()))
            .collect();
        journal_log(&self.instance.event_list(), &CheckTeller { name_by_action })
    }

    pub fn describe(&self, is_detailed: bool) -> Value {
        let st = self.state();
        let state = self.state_of(&st);
        let is_ongoing = state["state"] == json!(STATE_ONGOING);
        let mut out = Map::new();
        out.insert("id".into(), json!(self.id));
        out.insert("name".into(), json!(self.name()));
        out.insert("note".into(), json!(text_at(&self.data, "note")));
        out.insert("from".into(), self.data.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        if let Some(derived) = self.data.get("derivedFrom").filter(|one| truthy(Some(one))) {
            out.insert("derivedFrom".into(), derived.clone());
        }
        out.extend(folder_describe(&self.folder));
        out.insert("timeCreated".into(), self.data.get("timeCreated").cloned().unwrap_or(Value::Null));
        out.extend(state.clone());
        out.insert("runCount".into(), json!(st.run_list.len()));
        out.insert("hasReport".into(), json!(self.workspace().has(&key_report(&self.id))));
        let frozen = match self.frozen() {
            Ok(frozen) => frozen,
            Err(error) => {
                out.insert("problem".into(), json!(message_of(&error)));
                out.insert("count".into(), count_empty());
                out.insert("progress".into(), json!({ "actionDone": 0, "actionTotal": 0, "batchDone": 0, "batchTotal": 0 }));
                out.insert("actionList".into(), json!([]));
                // made by an earlier version of the tool: a state, looked at and never run, not an error
                if !self.version_problem(None).is_empty() {
                    out.insert("isEarlierVersion".into(), json!(true));
                }
                // what its runs did is told by its journal, whatever became of its plan
                if is_detailed {
                    if let Value::Object(said) = self.journal_log(None) {
                        out.extend(said);
                    }
                }
                return Value::Object(out);
            }
        };
        let action_list: Vec<Value> = list_at(&frozen, "actionList").iter().map(|spec| self.action_state(spec, &st, is_ongoing)).collect();
        let mut count = count_empty();
        for one in &action_list {
            if text_at(one, "kind") == KIND_ROW_COMPARE {
                count_add(&mut count, one.get("count"));
            }
        }
        out.insert("count".into(), count);
        let sum = |key: &str| action_list.iter().map(|one| one.get(key).and_then(Value::as_u64).unwrap_or(0)).sum::<u64>();
        out.insert(
            "progress".into(),
            json!({ "actionDone": action_list.iter().filter(|one| text_at(one, "state") == "done").count(), "actionTotal": action_list.len(), "batchDone": sum("batchDone"), "batchTotal": sum("batchTotal") }),
        );
        let clean_count = action_list.iter().filter(|one| truthy(one.get("isClean"))).count();
        out.insert("actionCleanCount".into(), json!(clean_count));
        out.insert("isClean".into(), json!(state["state"] == json!(STATE_COMPLETE) && clean_count == action_list.len()));
        out.insert(
            "databaseList".into(),
            json!(list_at(&frozen, "paramList").iter().filter(|one| text_at(one, "type") == "database").map(|one| json!({ "param": one.get("id"), "database": one.get("database") })).collect::<Vec<_>>()),
        );
        if !is_detailed {
            return Value::Object(out);
        }
        out.insert(
            "actionList".into(),
            json!(action_list.iter().map(|one| Value::Object(one.as_object().into_iter().flatten().filter(|(key, _)| *key != "prepared").map(|(key, value)| (key.clone(), value.clone())).collect())).collect::<Vec<_>>()),
        );
        out.insert("paramList".into(), json!(list_at(&frozen, "paramList")));
        out.insert("option".into(), frozen.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        out.insert("timeFrozen".into(), frozen.get("time").cloned().unwrap_or(Value::Null));
        out.insert("leftOutList".into(), json!(list_at(&frozen, "leftOutList")));
        out.insert("dependCount".into(), json!(list_at(&frozen, "dependList").len()));
        let connect_list: Vec<Value> = st
            .step_by_id
            .iter()
            .filter(|(step_id, _)| step_id.starts_with("connect."))
            .map(|(step_id, step)| {
                let mut one = Map::new();
                one.insert("param".into(), json!(&step_id["connect.".len()..]));
                one.insert("status".into(), step.get("status").cloned().unwrap_or(Value::Null));
                one.insert("error".into(), step.get("error").cloned().unwrap_or(Value::Null));
                if let Some(result) = st.task_get(step_id, "run").and_then(|task| task.get("result")).and_then(Value::as_object) {
                    one.extend(result.clone());
                }
                Value::Object(one)
            })
            .collect();
        out.insert("connectList".into(), json!(connect_list));
        out.insert("workerList".into(), json!(worker_list_described(&st, &frozen)));
        let said = self.journal_log(Some(&frozen));
        out.insert("runList".into(), said["runList"].clone());
        out.insert("logList".into(), said["logList"].clone());
        let mut error_list = list_at(&said, "errorList").to_vec();
        error_list.extend(row_error_list(out["actionList"].as_array().map(Vec::as_slice).unwrap_or(&[])));
        out.insert("errorList".into(), json!(error_list));
        out.insert("dir".into(), json!(self.dir.strip_prefix(&self.store.project.root).map(|one| one.to_string_lossy().into_owned()).unwrap_or_else(|_| self.dir.to_string_lossy().into_owned())));
        Value::Object(out)
    }

    // ----- running
    fn check_runnable(&self) -> Result<()> {
        let state = self.state_of(&self.state());
        if state["state"] == json!(STATE_ONGOING) {
            return Err(conflict(format!("the check execution {} is going already", self.name())));
        }
        if state["state"] == json!(STATE_COMPLETE) {
            return Err(conflict(format!("the check execution {} is complete: make a new one to check again", self.name())));
        }
        Ok(())
    }

    /// whether Rust can run it: every connection its parameters are reached through has a way Rust has
    /// (local, the Web API with a sign-in kept in the workspace); else python runs it
    pub fn runnable_here(&self) -> Result<()> {
        let frozen = self.frozen()?;
        for param in param_used_list(&frozen) {
            for connection_id in connection_list_of_param(&self.store, &param)? {
                let Some(raw) = self.store.find("connection", &connection_id) else { continue };
                let method = Some(text_at(&Value::Object(raw.clone()), "method")).filter(|one| !one.is_empty()).unwrap_or("webapi").to_string();
                let auth = raw.get("auth").map(|auth| text_at(auth, "kind").to_string()).unwrap_or_default();
                if method != "local" && method != "webapi" {
                    return Err(pass_on(format!("a connection of the method {method}")));
                }
                if method == "webapi" && auth == "entra-user" {
                    return Err(pass_on("a connection signed in as a person (entra-user): its tokens are python's"));
                }
            }
        }
        Ok(())
    }

    /// A run: every step not done yet, until all are done, a pause or a failure. Complete, its report is
    /// written as its item
    pub fn run(mut self, on_event: Option<Box<dyn Fn(&Value) + Send + Sync>>) -> Result<Value> {
        self.check_runnable()?;
        let frozen = self.frozen()?;
        self.runnable_here()?;
        let option = frozen.get("option").filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}));
        let stop = Stop::new();
        let param_list: Vec<Value> = param_used_list(&frozen);
        let (worker_list, connection_by) = worker_list_of(&self.store, &param_list, &stop)?;
        let step_list = step_list_of(&frozen);
        let reopen_list: Vec<String> = step_list.iter().filter(|step| truthy(step.get("isPerRun"))).map(|step| text_at(step, "id").to_string()).collect();
        let option_of = |key: &str, default: u64| option.get(key).and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(default);
        let check_max_sec = option.get("workerCheckMaxSec").and_then(Value::as_f64).filter(|one| *one > 0.0).unwrap_or(WORKER_CHECK_MAX_SEC);
        let instance = Instance::new(&self.dir);
        let mut handler_by: HashMap<String, Arc<dyn StepHandler>> = HashMap::new();
        // the pool and the handlers need the context of the engine: made in two steps
        let mut engine = Engine::new(instance, step_list, HashMap::new(), json!({ "maxConcurrency": option_of("maxConcurrency", 4), "taskRetryMax": option_of("retryMax", 3) }), json!({}), reopen_list, on_event);
        let ctx = Arc::clone(&engine.ctx);
        let event_ctx = Arc::clone(&ctx);
        let pool = WorkerPool::new(worker_list, if check_max_sec > 0.0 { check_max_sec } else { CHECK_MAX_SEC_DEFAULT }, Some(Arc::new(move |kind: &str, data: Map<String, Value>| event_ctx.event(kind, data))));
        let stopping = stop.clone();
        ctx.on_stop(Box::new(move || stopping.ask()));
        let shared = Arc::new(CheckRun::new(&frozen, Arc::clone(&pool), option.clone(), self.dir.clone(), stop.clone()));
        handler_by.insert("check-connect".into(), Arc::new(ConnectHandler(Arc::clone(&shared))));
        handler_by.insert("check-prepare".into(), Arc::new(PrepareHandler(Arc::clone(&shared))));
        handler_by.insert("check-batch".into(), Arc::new(BatchHandler(Arc::clone(&shared))));
        engine.handler_set(handler_by);
        let starting = Arc::clone(&pool);
        engine.run_start_hook = Some(Box::new(move || starting.start()));
        let stopped = Arc::clone(&pool);
        engine.close_list.push(Box::new(move || stopped.stop()));
        engine.stat_of = Some(Box::new(move || {
            Value::Object(
                connection_by
                    .iter()
                    .map(|(id, connection)| {
                        let mut stat = connection.stat.snapshot();
                        stat["rowWritten"] = json!(0);
                        stat["waitSec"] = json!(0.0);
                        (id.clone(), stat)
                    })
                    .collect(),
            )
        }));
        let end = engine.run()?;
        let mut result = end.value();
        if self.state().status == STATUS_COMPLETED {
            // what the store read before the run is read again: the run wrote nothing of the workspace object
            if let Err(error) = self.report_write() {
                result["reportError"] = json!(message_of(&error));
            }
        }
        Ok(result)
    }

    /// a run in a process of its own (no window), what it prints kept in run.log: this executable, told to
    /// run the execution (`--dmt-run check-exec run {id} --project {root}`)
    pub fn run_detached(&self) -> Result<Value> {
        self.check_runnable()?;
        self.frozen()?;
        self.runnable_here()?;
        std::fs::create_dir_all(&self.dir).map_err(|error| dmt_core::fileio::disk_error(&self.dir, error))?;
        let root = self.store.project.root.to_string_lossy().into_owned();
        let exe = std::env::current_exe().map_err(|error| dmt_base::error::external(format!("this program cannot be found to run the execution: {error}")))?;
        let log_path = self.dir.join(RUN_LOG_FILE);
        let mut log = std::fs::OpenOptions::new().create(true).append(true).open(&log_path).map_err(|error| dmt_core::fileio::disk_error(&log_path, error))?;
        use std::io::Write;
        let _ = write!(log, "\n--- {} dmt --project {root} check-exec run {}\n", time_now(), self.id);
        let _ = log.flush();
        let mut command = std::process::Command::new(exe);
        command.args(["--dmt-run", "check-exec", "run", &self.id, "--project", &root]).current_dir(&self.store.project.root).stdin(std::process::Stdio::null());
        command.stdout(log.try_clone().map_err(|error| dmt_core::fileio::disk_error(&log_path, error))?).stderr(log);
        let child = dmt_core::process::detached_spawn(&mut command).map_err(|error| dmt_base::error::external(format!("the run could not be started: {error}")))?;
        Ok(json!({ "pid": child, "isDetached": true }))
    }

    /// the batches going end at their next page and are done again by the next run
    pub fn pause(&self, by: &str) -> Result<Value> {
        if self.state().status != STATUS_RUNNING {
            return Err(conflict(format!("the check execution {} is not going", self.name())));
        }
        self.instance.control_request("stop", by)?;
        Ok(json!({ "requested": "pause" }))
    }

    // ----- what it found
    fn spec(&self, action_id: &str) -> Result<Value> {
        list_at(&self.frozen()?, "actionList").iter().find(|one| text_at(one, "id") == action_id).cloned().ok_or_else(|| not_found(format!("the execution has no action {action_id}")))
    }

    pub fn outcome_of(&self, action_id: &str, index: i64) -> Vec<Value> {
        jsonl_iter(&outcome_file(&self.dir, action_id, index))
    }

    /// the receipt of one action, from what its batches left
    pub fn receipt(&self, action_id: &str, st: Option<&InstanceState>, sample_max: Option<usize>) -> Result<Value> {
        let spec = self.spec(action_id)?;
        let read;
        let st = match st {
            Some(st) => st,
            None => {
                read = self.state();
                &read
            }
        };
        let found = self.action_state(&spec, st, self.state_of(st)["state"] == json!(STATE_ONGOING));
        let sample = match sample_max {
            Some(sample) => sample,
            None => self.frozen()?.get("option").and_then(|option| option.get("sampleMax")).and_then(Value::as_u64).unwrap_or(100) as usize,
        };
        let is_unprepared = found["prepared"].is_null();
        let state = is_unprepared.then(|| if text_at(&found, "state") == "failed" { "failed" } else { "pending" });
        let prepared = found.get("prepared").filter(|one| !one.is_null());
        let error = found.get("error").filter(|one| truthy(Some(one)));
        Ok(receipt_build(&spec, prepared, list_at(&found, "batchList"), &|index| self.outcome_of(action_id, index), sample, state, error))
    }

    pub fn outcome_list(&self, action: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize) -> Result<Value> {
        let spec = self.spec(action)?;
        Ok(outcome_list_of(&self.dir, text_at(&spec, "id"), wanted, batch, limit, offset))
    }

    /// The report (doc/chk_impl.md#the-report): the receipt of every action and their counts summed, the
    /// runs, the log of what they did, every error met, what a detached run printed. Built from what the
    /// runs left, at any moment, whatever its state
    pub fn report_build(&self) -> Result<Value> {
        let st = self.state();
        let state = self.state_of(&st);
        let time_list: Vec<String> = st.run_list.iter().filter_map(|one| one.get("timeStart").filter(|one| truthy(Some(one))).map(text_of)).collect();
        let mut exec = Map::new();
        exec.insert("key".into(), json!(self.id));
        exec.insert("name".into(), json!(self.name()));
        exec.insert("note".into(), json!(text_at(&self.data, "note")));
        exec.insert("timeCreated".into(), self.data.get("timeCreated").cloned().unwrap_or(Value::Null));
        if let Some(derived) = self.data.get("derivedFrom").filter(|one| truthy(Some(one))) {
            exec.insert("derivedFrom".into(), derived.clone());
        }
        let mut out = Map::new();
        out.insert("format".into(), json!(REPORT_FORMAT));
        out.insert("exec".into(), Value::Object(exec));
        out.insert("from".into(), self.data.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        out.insert("time".into(), json!(time_now()));
        out.insert("timeStart".into(), json!(time_list.iter().min()));
        out.insert("timeEnd".into(), st.run_list.last().and_then(|run| run.get("timeEnd")).cloned().unwrap_or(Value::Null));
        out.extend(state.clone());
        out.insert("isComplete".into(), json!(state["state"] == json!(STATE_COMPLETE)));
        let frozen = match self.frozen() {
            Ok(frozen) => frozen,
            Err(error) => {
                out.insert("problem".into(), json!(message_of(&error)));
                for (key, value) in [
                    ("isClean", json!(false)),
                    ("actionCount", json!(0)),
                    ("actionCleanCount", json!(0)),
                    ("batchCount", json!(0)),
                    ("count", count_empty()),
                    ("progress", json!({ "actionDone": 0, "actionTotal": 0, "batchDone": 0, "batchTotal": 0 })),
                    ("option", json!({})),
                    ("paramList", json!([])),
                    ("leftOutList", json!([])),
                ] {
                    out.insert(key.into(), value);
                }
                if let Value::Object(said) = self.journal_log(None) {
                    out.extend(said);
                }
                out.insert("processLog".into(), process_log_of(&self.dir));
                out.insert("actionList".into(), json!([]));
                return Ok(Value::Object(out));
            }
        };
        let mut receipt_list = Vec::new();
        for spec in list_at(&frozen, "actionList") {
            receipt_list.push(self.receipt(text_at(spec, "id"), Some(&st), None)?);
        }
        let mut count = count_empty();
        for receipt in &receipt_list {
            if text_at(receipt, "kind") == KIND_ROW_COMPARE {
                count_add(&mut count, receipt.get("count"));
            }
        }
        let said = self.journal_log(Some(&frozen));
        let batch_list: Vec<&Value> = receipt_list.iter().flat_map(|receipt| list_at(receipt, "batchList")).collect();
        let mut from = frozen.get("from").and_then(Value::as_object).cloned().unwrap_or_default();
        from.insert("hash".into(), frozen.get("hash").cloned().unwrap_or(Value::Null));
        out.insert("from".into(), Value::Object(from));
        out.insert("isClean".into(), json!(state["state"] == json!(STATE_COMPLETE) && receipt_list.iter().all(|receipt| truthy(receipt.get("isClean")))));
        out.insert("actionCount".into(), json!(receipt_list.len()));
        out.insert("actionCleanCount".into(), json!(receipt_list.iter().filter(|receipt| truthy(receipt.get("isClean"))).count()));
        out.insert("batchCount".into(), json!(batch_list.len()));
        out.insert("count".into(), count);
        out.insert(
            "progress".into(),
            json!({ "actionDone": receipt_list.iter().filter(|receipt| text_at(receipt, "state") == "done").count(), "actionTotal": receipt_list.len(),
                    "batchDone": batch_list.iter().filter(|batch| text_at(batch, "state") == "done").count(), "batchTotal": batch_list.len() }),
        );
        out.insert("option".into(), frozen.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        let param_list: Vec<Value> = list_at(&frozen, "paramList")
            .iter()
            .map(|one| {
                Value::Object(
                    ["id", "type", "database", "plan", "name", "throughName", "connection", "pool", "reading", "planTable", "versionByKey"]
                        .iter()
                        .filter_map(|key| one.get(*key).filter(|value| !value.is_null()).map(|value| (key.to_string(), value.clone())))
                        .collect(),
                )
            })
            .collect();
        out.insert("paramList".into(), json!(param_list));
        out.insert("leftOutList".into(), json!(list_at(&frozen, "leftOutList")));
        out.insert("runList".into(), said["runList"].clone());
        out.insert("logList".into(), said["logList"].clone());
        let mut error_list = list_at(&said, "errorList").to_vec();
        error_list.extend(row_error_list(&receipt_list));
        out.insert("errorList".into(), json!(error_list));
        out.insert("processLog".into(), process_log_of(&self.dir));
        out.insert("actionList".into(), json!(receipt_list));
        Ok(Value::Object(out))
    }

    pub fn report_write(&mut self) -> Result<Value> {
        let report = self.report_build()?;
        let name = format!("{}: report", self.name());
        let path_list = vec![exec_path(&self.id, &["report"])];
        let folder = self.folder.clone();
        // the workspace object as it is now: what was read before the run is read again
        self.store.workspace = Workspace::open(&self.store.project)?;
        self.store.workspace.put(
            &mut self.store.project,
            KIND_REPORT,
            &key_report(&self.id),
            &report,
            &Put { folder: Some(&folder), lang: "json", name: Some(&name), path_list: Some(&path_list), note: "complete", ..Default::default() },
        )?;
        Ok(report)
    }

    /// the report: the item written when it completed, else as it is now (isLive)
    pub fn report(&self) -> Result<Value> {
        let found = self.workspace().data(&key_report(&self.id))?;
        if let Some(found) = found.as_ref().filter(|one| text_at(one, "format") == REPORT_FORMAT) {
            let mut out = found.as_object().cloned().unwrap_or_default();
            out.insert("isLive".into(), json!(false));
            out.insert("versionId".into(), json!(self.workspace().version_head(&key_report(&self.id))));
            return Ok(Value::Object(out));
        }
        let mut out = self.report_build()?;
        out["isLive"] = json!(found.is_none());
        Ok(out)
    }
}

/// the workers of the last run as the journal says them: their health, and what each works on now
fn worker_list_described(st: &InstanceState, frozen: &Value) -> Vec<Value> {
    let name_by: HashMap<String, String> = list_at(frozen, "actionList").iter().map(|spec| (text_at(spec, "id").to_string(), Some(text_at(spec, "name")).filter(|one| !one.is_empty()).unwrap_or(text_at(spec, "id")).to_string())).collect();
    st.worker_list()
        .into_iter()
        .map(|one| {
            let doing = one.get("task").filter(|task| truthy(Some(task))).map(|task| {
                let step_id = text_at(task, "stepId");
                let (kind, action) = step_id.split_once('.').unwrap_or((step_id, ""));
                let task_id = text_at(task, "taskId");
                let mut said = Map::new();
                said.insert("kind".into(), json!(kind));
                said.insert("action".into(), json!(action));
                said.insert("actionName".into(), json!(name_by.get(action).map(String::as_str).unwrap_or(action)));
                if kind == "batch" && !task_id.is_empty() && task_id.chars().all(|one| one.is_ascii_digit()) {
                    said.insert("index".into(), json!(task_id.parse::<i64>().unwrap_or(0)));
                }
                Value::Object(said)
            });
            let mut out: Map<String, Value> = WORKER_KEY_LIST.iter().map(|key| (key.to_string(), one.get(*key).cloned().unwrap_or(Value::Null))).collect();
            out.insert("doing".into(), doing.unwrap_or(Value::Null));
            Value::Object(out)
        })
        .collect()
}

/// the database parameters an action of a frozen plan reads
fn param_used_list(frozen: &Value) -> Vec<Value> {
    let mut used: Vec<String> = Vec::new();
    for spec in list_at(frozen, "actionList") {
        for side in ["source", "target"] {
            let param = spec.get(side).map(|one| text_at(one, "param").to_string()).unwrap_or_default();
            if !used.contains(&param) {
                used.push(param);
            }
        }
    }
    list_at(frozen, "paramList").iter().filter(|param| used.iter().any(|one| one == text_at(param, "id"))).cloned().collect()
}

/// the steps of a frozen plan: a connect per database parameter an action names, then a prepare and its
/// batches per action
pub fn step_list_of(frozen: &Value) -> Vec<Value> {
    let mut param_used: Vec<String> = Vec::new();
    for spec in list_at(frozen, "actionList") {
        for side in ["source", "target"] {
            let param = text_at(spec.get(side).unwrap_or(&Value::Null), "param").to_string();
            if !param_used.contains(&param) {
                param_used.push(param);
            }
        }
    }
    // asked by every run: the accounts may have changed, and a worker that did not answer may now
    let mut out: Vec<Value> = param_used.iter().map(|param| json!({ "id": format!("connect.{param}"), "kind": "check-connect", "dependsOn": [], "param": { "param": param }, "isPerRun": true })).collect();
    for spec in list_at(frozen, "actionList") {
        let aid = text_at(spec, "id");
        let mut need: Vec<String> = Vec::new();
        for side in ["source", "target"] {
            let one = format!("connect.{}", text_at(spec.get(side).unwrap_or(&Value::Null), "param"));
            if !need.contains(&one) {
                need.push(one);
            }
        }
        out.push(json!({ "id": format!("prepare.{aid}"), "kind": "check-prepare", "dependsOn": need, "param": { "action": aid } }));
        out.push(json!({ "id": format!("batch.{aid}"), "kind": "check-batch", "dependsOn": [format!("prepare.{aid}")], "param": { "action": aid } }));
    }
    out
}

// ---------- the workers

/// how many workers a database parameter has: a connection works perConnection times at once (the
/// parameter's workerPerConnection, else 1); a pool, each of its connections as the parameter says, else
/// as the pool says
fn per_connection_of(param: &Value, pool: Option<&Value>) -> usize {
    let said = |value: Option<&Value>| value.and_then(Value::as_u64).filter(|one| *one > 0);
    let per = if truthy(param.get("pool")) { said(param.get("workerPerConnection")).or_else(|| said(pool.and_then(|pool| pool.get("workerPerConnection")))) } else { said(param.get("workerPerConnection")) };
    per.unwrap_or(1) as usize
}

fn connection_list_of_param(store: &Store, param: &Value) -> Result<Vec<String>> {
    let list = if truthy(param.get("pool")) {
        let pool = store.pool_get(text_at(param, "pool"))?;
        list_at(&pool, "connectionList").iter().map(text_of).collect()
    } else if truthy(param.get("connection")) {
        vec![text_at(param, "connection").to_string()]
    } else {
        Vec::new()
    };
    if list.is_empty() {
        return Err(invalid(format!("the parameter {} is reached through no connection", text_at(param, "id"))));
    }
    Ok(list)
}

/// the way of a worker to its database: opened when first asked, and asked again while it cannot be
/// (its folder or its sign-in missing a moment), failing as a database failing would
pub struct WorkerDriver {
    connection_id: String,
    connection: Arc<Connection>,
    stop: Stop,
    opened: Mutex<Option<Arc<Driver>>>,
}

impl WorkerDriver {
    pub fn driver(&self) -> std::result::Result<Arc<Driver>, DriverError> {
        let mut opened = self.opened.lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(driver) = opened.as_ref() {
            return Ok(Arc::clone(driver));
        }
        let driver = Driver::new(Arc::clone(&self.connection), self.stop.clone()).map_err(|error| DriverError { message: format!("the connection {} cannot be opened: {}", self.connection_id, error.message), ..error })?;
        let driver = Arc::new(driver);
        *opened = Some(Arc::clone(&driver));
        Ok(driver)
    }
}

impl Probe for WorkerDriver {
    fn who_am_i(&self) -> std::result::Result<Value, String> {
        self.driver().and_then(|driver| driver.who_am_i()).map_err(|error| error.message)
    }
}

/// a connection of the workspace as rust-common/driver reaches it: a local database named relative to
/// the workspace is found in it; the secrets of a sign-in read from where the workspace keeps them
pub fn connection_of(store: &Store, connection_id: &str) -> Result<Connection> {
    let raw = Value::Object(store.connection_raw(connection_id)?);
    let method = Some(text_at(&raw, "method")).filter(|one| !one.is_empty()).unwrap_or("webapi").to_string();
    let mut url = text_at(&raw, "url").to_string();
    // a local database named relative to the workspace travels with it
    if method == "local" && !url.is_empty() && !url.starts_with("file://") {
        let expanded = if url.starts_with('~') { dmt_core::fileio::path_absolute(&url) } else { PathBuf::from(&url) };
        url = if expanded.is_absolute() { expanded } else { normalize(&store.project.root.join(&url)) }.to_string_lossy().into_owned();
    }
    let mut secret = SecretMap::new();
    if method == "webapi" {
        for key in ["password", "clientSecret", "token", "refreshToken"] {
            if let Some(value) = store.connection_secret_get(connection_id, key)? {
                secret.insert(key.to_string(), value);
            }
        }
    }
    let config = ConnectionConfig {
        name: Some(text_at(&raw, "name")).filter(|one| !one.is_empty()).unwrap_or(connection_id).to_string(),
        key: connection_id.to_string(),
        method,
        url: url.trim().trim_end_matches('/').to_string(),
        api_version: raw.get("apiVersion").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "9.2".into()),
        auth: raw.get("auth").cloned().unwrap_or_else(|| json!({ "kind": "none" })),
        option: raw.get("option").cloned().unwrap_or_else(|| json!({})),
        path: String::new(),
        text: String::new(),
    };
    Ok(Connection::new(config, secret))
}

/// a path with its `.` and `..` taken away (python's normpath)
fn normalize(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for part in path.components() {
        match part {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

type ConnectionBy = Vec<(String, Arc<Connection>)>;

/// the workers of a run, by database parameter, and the account of each connection they work through
fn worker_list_of(store: &Store, param_list: &[Value], stop: &Stop) -> Result<(Vec<Worker<WorkerDriver>>, ConnectionBy)> {
    let mut connection_by: ConnectionBy = Vec::new();
    let mut out = Vec::new();
    for param in param_list {
        let pool = if truthy(param.get("pool")) { Some(store.pool_get(text_at(param, "pool"))?) } else { None };
        let connection_list = connection_list_of_param(store, param)?;
        let per = per_connection_of(param, pool.as_ref());
        let param_id = text_at(param, "id").to_string();
        for connection_id in connection_list {
            let connection = match connection_by.iter().find(|(id, _)| *id == connection_id) {
                Some((_, connection)) => Arc::clone(connection),
                None => {
                    let connection = Arc::new(connection_of(store, &connection_id)?);
                    connection_by.push((connection_id.clone(), Arc::clone(&connection)));
                    connection
                }
            };
            let raw = store.find("connection", &connection_id).map(Value::Object).unwrap_or_else(|| json!({}));
            let name = Some(text_at(&raw, "name")).filter(|one| !one.is_empty()).unwrap_or(&connection_id).to_string();
            for index in 0..per {
                let info = data_of([
                    ("param", json!(param_id)),
                    ("database", param.get("database").cloned().unwrap_or(Value::Null)),
                    ("connection", json!(connection_id)),
                    ("connectionName", json!(name)),
                    ("user", json!(raw.get("auth").map(|auth| text_at(auth, "user")).unwrap_or(""))),
                    ("pool", pool.as_ref().and_then(|pool| pool.get("id")).cloned().unwrap_or(Value::Null)),
                    ("label", json!(if per == 1 { name.clone() } else { format!("{name} #{}", index + 1) })),
                ]);
                let driver = WorkerDriver { connection_id: connection_id.clone(), connection: Arc::clone(&connection), stop: stop.clone(), opened: Mutex::new(None) };
                out.push(Worker::new(format!("{param_id}:{connection_id}:{}", index + 1), param_id.clone(), driver, info));
            }
        }
    }
    Ok((out, connection_by))
}

// ---------- the steps

/// what the three kinds of step of a run share: the specs, the workers, the index of each action's target
struct CheckRun {
    spec_by_id: HashMap<String, Value>,
    action_by_id: HashMap<String, (ActionSpec, TableSet)>,
    pool: Arc<WorkerPool<WorkerDriver>>,
    option: Value,
    dir: PathBuf,
    stop: Stop,
    index_by_action: Mutex<HashMap<String, Arc<TargetIndex>>>,
}

/// the workers a task hired, by side
struct Hire {
    side_list: Vec<&'static str>,
    worker_list: Vec<Arc<Worker<WorkerDriver>>>,
}

impl CheckRun {
    fn new(frozen: &Value, pool: Arc<WorkerPool<WorkerDriver>>, option: Value, dir: PathBuf, stop: Stop) -> CheckRun {
        let spec_list = list_at(frozen, "actionList");
        CheckRun {
            spec_by_id: spec_list.iter().map(|spec| (text_at(spec, "id").to_string(), spec.clone())).collect(),
            action_by_id: spec_list.iter().enumerate().map(|(index, spec)| (text_at(spec, "id").to_string(), (action_spec_of(spec, index + 1), table_set_of(spec)))).collect(),
            pool,
            option,
            dir,
            stop,
            index_by_action: Mutex::new(HashMap::new()),
        }
    }

    fn spec_of(&self, step: &Value) -> std::result::Result<(&Value, &ActionSpec, &TableSet), TaskError> {
        let aid = text_at(step.get("param").unwrap_or(&Value::Null), "action");
        match (self.spec_by_id.get(aid), self.action_by_id.get(aid)) {
            (Some(spec), Some((action, table))) => Ok((spec, action, table)),
            _ => Err(TaskError::Fatal(format!("the execution has no action {aid}"))),
        }
    }

    fn acquire(&self, step: &Value, task: &Value, purpose: &str) -> Admit {
        let Ok((spec, _, _)) = self.spec_of(step) else { return Admit::Go(None) };
        let side_list = worker_need(spec, purpose);
        if side_list.is_empty() {
            return Admit::Go(None);
        }
        let need: Vec<String> = side_list.iter().map(|side| text_at(spec.get(*side).unwrap_or(&Value::Null), "param").to_string()).collect();
        match self.pool.hire(&need, &task_key(text_at(step, "id"), text_at(task, "id"))) {
            None => Admit::NotNow,
            Some(worker_list) => Admit::Go(Some(Arc::new(Hire { side_list, worker_list }) as Lease)),
        }
    }

    fn release(&self, lease: &Lease) {
        if let Some(hire) = lease.downcast_ref::<Hire>() {
            self.pool.release(&hire.worker_list);
        }
    }

    fn describe(&self, lease: &Lease) -> Option<Vec<String>> {
        let hire = lease.downcast_ref::<Hire>()?;
        let mut out: Vec<String> = Vec::new();
        for one in &hire.worker_list {
            if !out.contains(&one.id) {
                out.push(one.id.clone());
            }
        }
        Some(out)
    }

    /// the drivers of the workers a task hired, by side, and the workers
    fn driver_by_side(&self, ctx: &TaskContext) -> std::result::Result<Vec<(&'static str, Arc<Driver>, Arc<Worker<WorkerDriver>>)>, TaskError> {
        let Some(hire) = ctx.lease.as_ref().and_then(|lease| lease.downcast_ref::<Hire>()) else { return Ok(Vec::new()) };
        let mut out = Vec::new();
        for (side, worker) in hire.side_list.iter().zip(&hire.worker_list) {
            match worker.driver.driver() {
                Ok(driver) => out.push((*side, driver, Arc::clone(worker))),
                Err(error) => return Err(self.pool.guard_error(worker, TaskError::failed("DriverError", error.message.clone()), &error.message)),
            }
        }
        Ok(out)
    }

    /// a failure of a database through the workers of a task: given back when one of them stopped answering
    fn driver_failed(&self, error: DriverError, worker_list: &[Arc<Worker<WorkerDriver>>]) -> TaskError {
        if error.is_stopped {
            return TaskError::Cancelled;
        }
        let failed = TaskError::failed("DriverError", error.message.clone());
        for worker in worker_list {
            let said = self.pool.guard_error(worker, failed.clone(), &error.message);
            if matches!(said, TaskError::Requeue { .. }) {
                return said;
            }
        }
        failed
    }

    fn batch_failed(&self, error: BatchError, worker_list: &[Arc<Worker<WorkerDriver>>]) -> TaskError {
        match error {
            BatchError::Stopped => TaskError::Cancelled,
            BatchError::Driver(error) => self.driver_failed(error, worker_list),
            BatchError::Other(message) => TaskError::failed("RuntimeError", message),
        }
    }

    /// the index of the target of an action, read from its file once for every batch
    fn index_of(&self, spec: &Value, action: &ActionSpec) -> std::result::Result<Arc<TargetIndex>, TaskError> {
        let aid = text_at(spec, "id").to_string();
        let mut by = self.index_by_action.lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(found) = by.get(&aid) {
            return Ok(Arc::clone(found));
        }
        let said = json_read(&key_file(&self.dir, &aid)).map_err(|error| TaskError::failed("RuntimeError", error.message))?.unwrap_or_else(|| json!({}));
        let index = Arc::new(index_of_file(action, &said));
        by.insert(aid, Arc::clone(&index));
        Ok(index)
    }
}

/// the index of the target as its file holds it (python's form: idListByKey, or idListByValue and idList)
pub fn index_of_file(action: &ActionSpec, said: &Value) -> TargetIndex {
    let stat = IndexStat {
        row_count: said.get("rowCount").and_then(Value::as_u64).unwrap_or(0),
        empty_count: said.get("emptyCount").and_then(Value::as_u64).unwrap_or(0),
        duplicate_count: said.get("duplicateCount").and_then(Value::as_u64).unwrap_or(0),
    };
    match &action.identify {
        Identify::Guid => TargetIndex::None,
        Identify::Key(_) => TargetIndex::Key {
            id_list_by_key: said.get("idListByKey").and_then(Value::as_object).map(|map| map.iter().map(|(key, list)| (key.clone(), list.as_array().into_iter().flatten().map(text_of).collect())).collect()).unwrap_or_default(),
            stat,
        },
        Identify::Expression { pair_list, .. } => {
            let id_list: Vec<String> = list_at(said, "idList").iter().map(text_of).collect();
            let place_by: HashMap<&str, u32> = id_list.iter().enumerate().map(|(place, id)| (id.as_str(), place as u32)).collect();
            let mut column_list: Vec<String> = Vec::new();
            for pair in pair_list {
                if !column_list.contains(&pair.target) {
                    column_list.push(pair.target.clone());
                }
            }
            let by_value = column_list
                .iter()
                .map(|column| {
                    said.get("idListByValue")
                        .and_then(|by| by.get(column))
                        .and_then(Value::as_object)
                        .map(|map| {
                            map.iter()
                                .map(|(value, list)| {
                                    let mut place_list: Vec<u32> = list.as_array().into_iter().flatten().filter_map(|id| place_by.get(text_of(id).as_str()).copied()).collect();
                                    place_list.sort_unstable();
                                    (value.clone(), place_list)
                                })
                                .collect()
                        })
                        .unwrap_or_default()
                })
                .collect();
            TargetIndex::Expression { column_list, by_value, id_list, stat }
        }
    }
}

/// the index of the target as its file is written, as python writes it: the keys (or the values) in the
/// order their first row was read
pub fn index_file_of(index: &TargetIndex) -> Value {
    let stat_of = |stat: &IndexStat| [("rowCount", json!(stat.row_count)), ("emptyCount", json!(stat.empty_count)), ("duplicateCount", json!(stat.duplicate_count))];
    match index {
        TargetIndex::None => Value::Null,
        TargetIndex::Key { id_list_by_key, stat } => {
            let mut key_list: Vec<(&String, &Vec<String>)> = id_list_by_key.iter().collect();
            key_list.sort_by_cached_key(|(_, id_list)| id_list.first().map(|id| dmt_base::guid::guid_sort_key(id)).unwrap_or_default());
            let mut out = Map::new();
            out.insert("idListByKey".into(), Value::Object(key_list.into_iter().map(|(key, id_list)| (key.clone(), json!(id_list))).collect()));
            out.extend(stat_of(stat).into_iter().map(|(key, value)| (key.to_string(), value)));
            Value::Object(out)
        }
        TargetIndex::Expression { column_list, by_value, id_list, stat } => {
            let mut by_column = Map::new();
            for (column, by) in column_list.iter().zip(by_value) {
                let mut value_list: Vec<(&String, &Vec<u32>)> = by.iter().collect();
                value_list.sort_by_key(|(_, place_list)| place_list.first().copied().unwrap_or(u32::MAX));
                by_column.insert(column.clone(), Value::Object(value_list.into_iter().map(|(value, place_list)| (value.clone(), json!(place_list.iter().map(|place| &id_list[*place as usize]).collect::<Vec<_>>()))).collect()));
            }
            let mut out = Map::new();
            out.insert("idListByValue".into(), Value::Object(by_column));
            out.insert("idList".into(), json!(id_list));
            out.extend(stat_of(stat).into_iter().map(|(key, value)| (key.to_string(), value)));
            Value::Object(out)
        }
    }
}

/// the batches of a cut as python writes them: { index, count, lo, hi, rowCount, idList? }
pub fn batch_list_of(batch_list: &[Batch]) -> Vec<Value> {
    let count = batch_list.len();
    batch_list
        .iter()
        .map(|batch| {
            let mut one = data_of([("index", json!(batch.index)), ("count", json!(count)), ("lo", json!(batch.lo)), ("hi", json!(batch.hi)), ("rowCount", json!(batch.row_count))]);
            if let Some(id_list) = &batch.id_list {
                one.insert("idList".into(), json!(id_list));
            }
            Value::Object(one)
        })
        .collect()
}

/// One batch of an action, as a run does it and as a trial does it: the rows the Migration check keeps (every
/// row judged, not those its conditions leave out) and the result of the batch, { index, count, columnDiff,
/// timeStart, timeEnd }. row_max: the first rows alone
#[allow(clippy::too_many_arguments)]
pub fn batch_execute(action: &ActionSpec, table: &TableSet, batch_said: &Value, source: &Driver, target: &Driver, target_index: &TargetIndex, page_size: usize, stop: &Stop, row_max: Option<usize>) -> std::result::Result<(Value, Vec<Value>), BatchError> {
    let index = batch_said.get("index").and_then(Value::as_i64).unwrap_or(0);
    let time_start = time_now();
    let mut outcome_list: Vec<Value> = Vec::new();
    let mut column_diff: Map<String, Value> = Map::new();
    let count = if action.kind == KIND_ROW_COMPARE {
        let batch = Batch {
            index: index.max(0) as usize,
            lo: batch_said.get("lo").filter(|one| !one.is_null()).map(text_of),
            hi: batch_said.get("hi").filter(|one| !one.is_null()).map(text_of),
            row_count: batch_said.get("rowCount").and_then(Value::as_u64).unwrap_or(0),
            id_list: batch_said.get("idList").and_then(Value::as_array).map(|list| list.iter().map(text_of).collect()),
        };
        let env = BatchEnv { source, target, table, index: target_index, source_page_size: page_size, target_page_size: page_size, stop, row_max };
        let mut sink = |row: &Map<String, Value>| -> std::result::Result<(), String> {
            let outcome = row.get("outcome").and_then(Value::as_str).unwrap_or("");
            if outcome == dmt_check::action::OUTCOME_FILTERED || outcome == dmt_check::action::OUTCOME_FILTERED_TARGET {
                return Ok(());
            }
            if outcome == "different" {
                for one in row.get("diff").and_then(Value::as_array).into_iter().flatten() {
                    let column = text_at(one, "column").to_string();
                    let before = column_diff.get(&column).and_then(Value::as_i64).unwrap_or(0);
                    column_diff.insert(column, json!(before + 1));
                }
            }
            outcome_list.push(Value::Object(row.clone()));
            Ok(())
        };
        let result = batch_run(action, &batch, &env, &mut sink)?;
        serde_json::to_value(&result.count).unwrap_or_else(|_| count_empty())
    } else {
        let counted = count_run(action, source, target, table, stop, &|_| {})?;
        serde_json::to_value(&counted).unwrap_or_else(|_| json!({}))
    };
    Ok((json!({ "index": index, "count": count, "columnDiff": column_diff, "timeStart": time_start, "timeEnd": time_now() }), outcome_list))
}

struct ConnectHandler(Arc<CheckRun>);
struct PrepareHandler(Arc<CheckRun>);
struct BatchHandler(Arc<CheckRun>);

impl StepHandler for ConnectHandler {
    fn task_list(&self, _step: &Value, _ctx: &RunContext) -> std::result::Result<Vec<Value>, String> {
        Ok(vec![json!({ "id": "run" })])
    }

    fn step_finish(&self, _step: &Value, _ctx: &RunContext, result_by_task: &Map<String, Value>) -> Value {
        result_by_task.values().next().filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}))
    }

    /// every worker of a parameter asked whether it answers: those that do not are asked again later, and
    /// the run goes on with the others; none answering ends the run
    fn task_run(&self, step: &Value, _task: &Value, _ctx: &TaskContext) -> std::result::Result<Value, TaskError> {
        let param = text_at(step.get("param").unwrap_or(&Value::Null), "param").to_string();
        let worker_list = self.0.pool.of_type(&param);
        let answering = self.0.pool.probe_type(&param);
        let Some(first) = answering.first() else {
            let said: Vec<String> = worker_list.iter().map(|one| format!("{}: {}", one.label(), one.last_error().unwrap_or_else(|| "None".into()))).collect();
            let said = if said.is_empty() { "it has no worker".to_string() } else { said.join("; ") };
            return Err(TaskError::Fatal(format!("the database of the parameter {param} does not answer through any of its {} workers: {said}", worker_list.len())));
        };
        let who = first.driver.driver().and_then(|driver| driver.who_am_i()).unwrap_or_else(|_| json!({}));
        let user = [who.get("userId"), who.get("UserId")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        Ok(json!({ "param": param, "user": user, "version": who.get("version"), "workerCount": worker_list.len(), "workerHealthy": answering.len() }))
    }
}

impl StepHandler for PrepareHandler {
    fn task_list(&self, _step: &Value, _ctx: &RunContext) -> std::result::Result<Vec<Value>, String> {
        Ok(vec![json!({ "id": "run" })])
    }

    fn step_finish(&self, _step: &Value, _ctx: &RunContext, result_by_task: &Map<String, Value>) -> Value {
        result_by_task.values().next().filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}))
    }

    fn task_acquire(&self, step: &Value, task: &Value, _ctx: &RunContext) -> Admit {
        self.0.acquire(step, task, "prepare")
    }

    fn task_release(&self, _step: &Value, _task: &Value, _ctx: &RunContext, lease: &Lease) {
        self.0.release(lease);
    }

    fn lease_describe(&self, lease: &Lease) -> Option<Vec<String>> {
        self.0.describe(lease)
    }

    /// what is decided when a table is about to be checked: its batches, the index of the target
    fn task_run(&self, step: &Value, _task: &Value, ctx: &TaskContext) -> std::result::Result<Value, TaskError> {
        let (spec, action, table) = self.0.spec_of(step)?;
        let aid = text_at(spec, "id");
        let mut prepared = Map::new();
        let mut key_stat: Option<Value> = None;
        if action.kind == KIND_ROW_COMPARE {
            let driver_list = self.0.driver_by_side(ctx)?;
            let worker_list: Vec<Arc<Worker<WorkerDriver>>> = driver_list.iter().map(|(_, _, worker)| Arc::clone(worker)).collect();
            let driver_of = |side: &str| driver_list.iter().find(|(one, _, _)| *one == side).map(|(_, driver, _)| Arc::clone(driver));
            let source = driver_of("source").ok_or_else(|| TaskError::failed("RuntimeError", "no worker of the source was hired"))?;
            let cut = source_cut(action, &source, &table.source, &self.0.stop).map_err(|error| self.0.driver_failed(error, &worker_list))?;
            prepared.insert("rowCount".into(), json!(cut.row_count));
            prepared.insert("batchList".into(), json!(batch_list_of(&cut.batch_list)));
            if identify_reads_target(spec) {
                let target = driver_of("target").ok_or_else(|| TaskError::failed("RuntimeError", "no worker of the target was hired"))?;
                let index = target_index_build(action, &target, &table.target, &self.0.stop).map_err(|error| self.0.driver_failed(error, &worker_list))?;
                json_write_atomic(&key_file(&self.0.dir, aid), &index_file_of(&index)).map_err(|error| TaskError::failed("OSError", error.message))?;
                let stat = index.stat().cloned().unwrap_or_default();
                let said = json!({ "rowCount": stat.row_count, "emptyCount": stat.empty_count, "duplicateCount": stat.duplicate_count });
                prepared.insert("keyIndex".into(), said.clone());
                key_stat = Some(said);
                self.0.index_by_action.lock().unwrap_or_else(|poison| poison.into_inner()).insert(aid.to_string(), Arc::new(index));
            }
        } else {
            prepared.insert("rowCount".into(), Value::Null);
            prepared.insert("batchList".into(), json!([{ "index": 0, "count": 1, "lo": null, "hi": null }]));
        }
        prepared.insert("time".into(), json!(time_now()));
        let batch_count = prepared.get("batchList").and_then(Value::as_array).map(Vec::len).unwrap_or(0);
        let row_count = prepared.get("rowCount").cloned().unwrap_or(Value::Null);
        json_write_atomic(&prepare_file(&self.0.dir, aid), &Value::Object(prepared)).map_err(|error| TaskError::failed("OSError", error.message))?;
        let mut out = data_of([("rowCount", row_count), ("batchCount", json!(batch_count))]);
        if let Some(stat) = key_stat {
            out.insert("keyIndex".into(), stat);
        }
        Ok(Value::Object(out))
    }
}

impl StepHandler for BatchHandler {
    /// the batches of an action, a task each, as they were cut by its prepare step
    fn task_list(&self, step: &Value, ctx: &RunContext) -> std::result::Result<Vec<Value>, String> {
        let aid = text_at(step.get("param").unwrap_or(&Value::Null), "action");
        let prepared = json_read(&prepare_file(&ctx.dir, aid)).map_err(|error| error.message)?.unwrap_or_else(|| json!({}));
        Ok(list_at(&prepared, "batchList")
            .iter()
            .map(|batch| {
                let mut task = Map::new();
                task.insert("id".into(), json!(text_of(batch.get("index").unwrap_or(&Value::Null))));
                task.extend(batch.as_object().cloned().unwrap_or_default());
                Value::Object(task)
            })
            .collect())
    }

    fn task_acquire(&self, step: &Value, task: &Value, _ctx: &RunContext) -> Admit {
        self.0.acquire(step, task, "batch")
    }

    fn task_release(&self, _step: &Value, _task: &Value, _ctx: &RunContext, lease: &Lease) {
        self.0.release(lease);
    }

    fn lease_describe(&self, lease: &Lease) -> Option<Vec<String>> {
        self.0.describe(lease)
    }

    fn task_run(&self, step: &Value, task: &Value, ctx: &TaskContext) -> std::result::Result<Value, TaskError> {
        let (spec, action, table) = self.0.spec_of(step)?;
        let aid = text_at(spec, "id");
        let driver_list = self.0.driver_by_side(ctx)?;
        let worker_list: Vec<Arc<Worker<WorkerDriver>>> = driver_list.iter().map(|(_, _, worker)| Arc::clone(worker)).collect();
        let driver_of = |side: &str| driver_list.iter().find(|(one, _, _)| *one == side).map(|(_, driver, _)| Arc::clone(driver)).ok_or_else(|| TaskError::failed("RuntimeError", format!("no worker of the {side} was hired")));
        let (source, target) = (driver_of("source")?, driver_of("target")?);
        let index = task.get("index").and_then(Value::as_i64).unwrap_or(0);
        let target_index = if action.kind == KIND_ROW_COMPARE && identify_reads_target(spec) { self.0.index_of(spec, action)? } else { Arc::new(TargetIndex::None) };
        let page_size = self.0.option.get("pageSize").and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(500) as usize;
        let (result, outcome_list) = batch_execute(action, table, task, &source, &target, &target_index, page_size, &self.0.stop, None).map_err(|error| self.0.batch_failed(error, &worker_list))?;
        let file = outcome_file(&self.0.dir, aid, index);
        jsonl_write_atomic(&file, outcome_list.iter()).map_err(|error| TaskError::failed("OSError", error.message))?;
        Ok(result)
    }

    fn step_finish(&self, _step: &Value, _ctx: &RunContext, result_by_task: &Map<String, Value>) -> Value {
        let mut count = json!({});
        for result in result_by_task.values() {
            count_add(&mut count, result.get("count"));
        }
        json!({ "count": count, "batchCount": result_by_task.len() })
    }
}

// ---------- the store

pub fn exec_list(project: &Project) -> Result<Vec<Value>> {
    let key_list: Vec<(String, String)> = Workspace::open(project)?.records(Some(KIND_EXEC)).iter().map(|record| (record.key.clone(), record.name.clone())).collect();
    let mut out = Vec::new();
    for (key, name) in key_list {
        match Store::open(project.clone()).and_then(|store| CheckExec::open(store, &key)) {
            Ok(one) => out.push(one.describe(false)),
            Err(error) => out.push(json!({ "id": key, "name": if name.is_empty() { key.clone() } else { name }, "problem": message_of(&error) })),
        }
    }
    Ok(out)
}

/// An execution of a plan as it is now (its changes not saved included): the plan resolved and frozen into a
/// resource of its own; the version it was made from kept as it was from then on
pub fn exec_create(project: &Project, plan_id: &str, name: &str) -> Result<Value> {
    let mut store = Store::open(project.clone())?;
    let plan = crate::plan::plan_open(&store, plan_id, "")?;
    crate::plan::here_check(&store, plan_id, &plan.data)?;
    let frozen = crate::plan::plan_freeze(&store, &plan)?;
    let name = if name.trim().is_empty() {
        let name_list: Vec<String> = exec_list(project)?.iter().map(|one| text_of(one.get("name").unwrap_or(&Value::Null))).collect();
        dmt_core::resource::name_default("Check execution", &name_list)
    } else {
        name.trim().to_string()
    };
    let eid = exec_put(&mut store, &frozen, &name, &plan.partition.clone(), None)?;
    let from = &frozen["from"];
    if !truthy(from.get("isUnsaved")) && truthy(from.get("versionId")) {
        plan.version_lock(&mut store, &text_of(&from["versionId"]))?;
    }
    Ok(CheckExec::open(Store::open(project.clone())?, &eid)?.describe(true))
}

/// An execution made of a plan as frozen, in a data folder: its item, the plan as frozen beside it, its run
/// folder with its journal begun. Answers its id
pub fn exec_put(store: &mut Store, frozen: &Value, name: &str, folder: &str, extra: Option<&Map<String, Value>>) -> Result<String> {
    let eid = dmt_core::ids::id_new();
    let mut data = Map::new();
    data.insert("name".into(), json!(name));
    data.insert("from".into(), frozen["from"].clone());
    if let Some(extra) = extra {
        data.extend(extra.clone());
    }
    data.insert("hash".into(), frozen["hash"].clone());
    data.insert("note".into(), json!(""));
    data.insert("timeCreated".into(), json!(time_now()));
    let data = Value::Object(data);
    let path_exec = vec![exec_path(&eid, &[])];
    let path_frozen = vec![exec_path(&eid, &["frozen"])];
    let frozen_name = format!("{name}: the plan as frozen");
    {
        let Store { project, workspace } = store;
        workspace.put(project, KIND_EXEC, &eid, &data, &Put { folder: Some(folder), name: Some(name), path_list: Some(&path_exec), note: "made", ..Default::default() })?;
        workspace.put(project, KIND_FROZEN, &key_frozen(&eid), frozen, &Put { folder: Some(folder), lang: "json", name: Some(&frozen_name), path_list: Some(&path_frozen), note: "frozen", ..Default::default() })?;
    }
    // its run data beside the folder it lies in
    let record_folder = store.workspace.record(&eid).map(|one| one.folder.clone()).unwrap_or_else(|| folder.to_string());
    let dir = run_dir(&store.project, &record_folder, &eid);
    std::fs::create_dir_all(&dir).map_err(|error| dmt_core::fileio::disk_error(&dir, error))?;
    let journal = dmt_core::run::journal::Journal::new(&dir.join("journal.jsonl"));
    journal.open_for_append()?;
    let mut event = Map::new();
    event.insert("type".into(), json!("instance-create"));
    event.insert("time".into(), json!(time_now()));
    event.insert("from".into(), data["from"].clone());
    if let Some(derived) = data.get("derivedFrom").filter(|one| truthy(Some(one))) {
        event.insert("derivedFrom".into(), derived.clone());
    }
    journal.append(&Value::Object(event), true)?;
    journal.close();
    Ok(eid)
}

pub fn exec_update(project: &Project, eid: &str, name: Option<&str>, note: Option<&str>) -> Result<Value> {
    let mut one = CheckExec::open(Store::open(project.clone())?, eid)?;
    for (key, value) in [("name", name), ("note", note)] {
        if let Some(value) = value {
            one.data[key] = json!(value);
        }
    }
    if text_at(&one.data, "name").trim().is_empty() {
        return Err(invalid("a check execution has a name"));
    }
    let name = text_at(&one.data, "name").to_string();
    let path_list = vec![exec_path(eid, &[])];
    let data = one.data.clone();
    one.store.workspace.put(&mut one.store.project, KIND_EXEC, eid, &data, &Put { name: Some(&name), path_list: Some(&path_list), note: "named", ..Default::default() })?;
    Ok(CheckExec::open(Store::open(project.clone())?, eid)?.describe(false))
}

pub fn exec_remove(project: &Project, eid: &str) -> Result<()> {
    let mut one = CheckExec::open(Store::open(project.clone())?, eid)?;
    if one.state_of(&one.state())["state"] == json!(STATE_ONGOING) {
        return Err(conflict("a check execution going is paused first"));
    }
    one.store.workspace.remove_prefix(&format!("{eid}."))?;
    one.store.workspace.remove(eid)?;
    let _ = std::fs::remove_dir_all(&one.dir);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_steps_of_a_frozen_plan() {
        let frozen = json!({ "actionList": [
            { "id": "a1", "source": { "param": "source" }, "target": { "param": "target" } },
            { "id": "a2", "source": { "param": "source" }, "target": { "param": "source" } } ] });
        let step_list = step_list_of(&frozen);
        let id_list: Vec<&str> = step_list.iter().map(|step| text_at(step, "id")).collect();
        assert_eq!(id_list, vec!["connect.source", "connect.target", "prepare.a1", "batch.a1", "prepare.a2", "batch.a2"]);
        assert_eq!(step_list[4]["dependsOn"], json!(["connect.source"]));
    }

    #[test]
    fn an_index_is_written_as_python_writes_it_and_read_back() {
        let spec = json!({ "id": "a", "kind": "row-compare", "source": { "table": { "logical": "s" } }, "target": { "table": { "logical": "t" } },
                           "identify": { "by": "expression", "expression": { "op": "or", "itemList": [{ "source": "x", "target": "tx" }, { "source": "y", "target": "ty" }] } } });
        let action = action_spec_of(&spec, 1);
        let said = json!({ "idListByValue": { "tx": { "b": ["i2"], "a": ["i1", "i3"] }, "ty": { "z": ["i3"] } }, "idList": ["i1", "i2", "i3"], "rowCount": 3, "emptyCount": 0, "duplicateCount": 0 });
        let index = index_of_file(&action, &said);
        let TargetIndex::Expression { by_value, .. } = &index else { panic!("an expression") };
        assert_eq!(by_value[0]["a"], vec![0, 2]);
        // the values in the order their first row was read
        assert_eq!(dmt_base::json_text::json_line(&index_file_of(&index)), dmt_base::json_text::json_line(&json!({ "idListByValue": { "tx": { "a": ["i1", "i3"], "b": ["i2"] }, "ty": { "z": ["i3"] } }, "idList": ["i1", "i2", "i3"], "rowCount": 3, "emptyCount": 0, "duplicateCount": 0 })));
    }
}
