//! The migration execution (`dmt/mig/mig_exec.py`, doc/dmt_core_mig_exec.md): a migration plan frozen into a
//! resource of its own and run. What it is are its items (in the data folder of its plan); what happened, its run
//! folder:
//!
//! ```text
//! {id}           mig-exec          { name, from, hash, binding, maxConcurrency?, abnormal?, exited?, note, timeCreated }
//! {id}.frozen    mig-plan-frozen   the plan as frozen (plan.rs plan_freeze): what the engine runs (compiled)
//! {id}.report    mig-report        its report (report.rs), once it is over
//! run/{folder}/{id}/               journal.jsonl, run.lock, control.json, run.log,
//!                                  outcome/{action}.jsonl, idmap/{table}.json, manual/{action}.json, exit.json
//! ```
//!
//! It follows none of where its plan came from. Its state is replayed from the journal (rust-core run/): before,
//! ongoing, paused (why), exited (finished, or ended by a person). Its actions run on the engine (handler.rs).

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::Arc;

use dmt_base::error::{Error, Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::fileio::{hash_data, json_read, json_write_atomic};
use dmt_core::ids::{id_new, time_now};
use dmt_core::resource::Store;
use dmt_core::run::engine::{Engine, StepHandler};
use dmt_core::run::instance::{Instance, InstanceState, RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_RUNNING, exec_version_problem, task_key};
use dmt_core::run::report_file::run_dir_of;
use dmt_core::workspace::{Put, folder_describe};
use dmt_driver::Stop;
use dmt_driver::webapi::Driver;

use crate::compile::action_expand;
use crate::handler::{ActionHandler, IdResolver, KIND_LIST, MigRun, OUTCOME_LIST, SideDriver, manual_file, outcome_read};
use crate::plan::{FROZEN_FORMAT, plan_freeze, plan_open};

pub const KIND_EXEC: &str = "mig-exec";
pub const KIND_FROZEN: &str = "mig-plan-frozen";
pub const KIND_REPORT: &str = "mig-report";
const EXIT_FILE: &str = "exit.json";
const SIDE_LIST: [&str; 2] = ["source", "target"];

pub const STATE_BEFORE: &str = "before";
pub const STATE_ONGOING: &str = "ongoing";
pub const STATE_PAUSED: &str = "paused";
pub const STATE_EXITED: &str = "exited";

pub fn exec_path(eid: &str, part: &[&str]) -> String {
    std::iter::once(format!("/mig-exec/{eid}")).chain(part.iter().map(|one| one.to_string())).collect::<Vec<_>>().join("/")
}

pub fn key_frozen(eid: &str) -> String {
    format!("{eid}.frozen")
}

pub fn key_report(eid: &str) -> String {
    format!("{eid}.report")
}

fn message_of(error: &Error) -> String {
    error.message.clone()
}

pub struct MigExec {
    pub store: Store,
    pub id: String,
    pub folder: String,
    pub data: Value,
    pub dir: PathBuf,
    pub instance: Instance,
}

impl MigExec {
    pub fn open(store: Store, eid: &str) -> Result<MigExec> {
        let record = store.workspace.record(eid).filter(|one| one.kind == KIND_EXEC).ok_or_else(|| not_found(format!("no migration execution {eid}")))?;
        let folder = if record.folder.is_empty() { "real".to_string() } else { record.folder.clone() };
        let data = store.workspace.data(eid)?.filter(Value::is_object).unwrap_or_else(|| json!({}));
        let dir = run_dir_of(&store, &folder, eid);
        let instance = Instance::new(&dir);
        Ok(MigExec { store, id: eid.to_string(), folder, data, dir, instance })
    }

    pub fn name(&self) -> String {
        Some(text_at(&self.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id).to_string()
    }

    // ---------- the plan it runs: frozen into a resource of its own
    fn frozen_read(&self) -> Option<Value> {
        if self.store.workspace.has(&key_frozen(&self.id)) { self.store.workspace.data(&key_frozen(&self.id)).ok().flatten() } else { None }
    }

    pub fn frozen(&self) -> Result<Value> {
        let found = self.frozen_read();
        let why = self.version_problem(found.as_ref());
        if !why.is_empty() {
            return Err(conflict(why));
        }
        let Some(found) = found.filter(|one| truthy(Some(one))) else {
            return Err(not_found(format!("the execution {} lost the plan it froze ({})", self.name(), key_frozen(&self.id))));
        };
        let body: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| *key != "time" && *key != "hash").map(|(key, value)| (key.clone(), value.clone())).collect();
        if Some(hash_data(&Value::Object(body))) != self.data.get("hash").and_then(Value::as_str).map(str::to_string) {
            return Err(conflict(format!("the plan the execution {} froze changed since: an execution never runs another plan", self.name())));
        }
        Ok(found)
    }

    /// '' for an execution of the current shape; else why it cannot be run
    pub fn version_problem(&self, found: Option<&Value>) -> String {
        let read;
        let found = match found {
            Some(one) => Some(one),
            None => {
                read = self.frozen_read();
                read.as_ref()
            }
        };
        exec_version_problem(&self.name(), &self.data, found, FROZEN_FORMAT)
    }

    pub fn compiled(&self) -> Result<Value> {
        Ok(self.frozen()?["compiled"].clone())
    }

    pub fn step_list(&self) -> Result<Vec<Value>> {
        Ok(action_expand(&self.compiled()?))
    }

    // ---------- its state
    pub fn state(&self) -> InstanceState {
        self.instance.state()
    }

    pub fn exited(&self) -> Option<Value> {
        self.data.get("exited").filter(|one| truthy(Some(one))).cloned().or_else(|| json_read(&self.dir.join(EXIT_FILE)).ok().flatten().filter(|one| truthy(Some(one))))
    }

    /// { state, reason, detail }: before | ongoing | paused (why) | exited (finished | ended)
    pub fn state_of(&self, st: &InstanceState) -> Map<String, Value> {
        let said = |state: &str, reason: &str, detail: String| -> Map<String, Value> {
            let mut out = Map::new();
            out.insert("state".into(), json!(state));
            out.insert("reason".into(), json!(reason));
            out.insert("detail".into(), json!(detail));
            out
        };
        if st.status == STATUS_COMPLETED {
            return said(STATE_EXITED, "finished", String::new());
        }
        if let Some(exited) = self.exited() {
            return said(STATE_EXITED, "ended", text_at(&exited, "note").to_string());
        }
        if st.status == STATUS_CREATED {
            return said(STATE_BEFORE, "", String::new());
        }
        if st.status == STATUS_RUNNING {
            let waiting: Vec<String> = st.step_by_id.iter().filter(|(id, step)| text_at(step, "status") == "running" && id.starts_with("manual.")).map(|(id, _)| id.clone()).collect();
            return said(STATE_ONGOING, if waiting.is_empty() { "" } else { "waiting" }, waiting.join(", "));
        }
        let last = st.run_list.last().cloned().unwrap_or_default();
        if st.status == STATUS_INTERRUPTED {
            return said(STATE_PAUSED, "crash", "the run ended without saying: it goes on from where it was".into());
        }
        if st.status == STATUS_FAILED {
            let failed: Vec<&Value> = st.step_by_id.values().filter(|step| text_at(step, "status") == "failed").collect();
            let text = failed.iter().take(3).map(|step| format!("{}: {}", text_at(step, "id"), step.get("error").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default())).collect::<Vec<_>>().join("; ");
            let detail = if text.is_empty() { last.get("error").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default() } else { text.clone() };
            return said(STATE_PAUSED, if text.contains("abnormal") { "abnormal" } else { "failed" }, detail);
        }
        if last.get("reason").and_then(Value::as_str) == Some("scope") {
            return said(STATE_PAUSED, "scope", String::new());
        }
        said(STATE_PAUSED, "paused", String::new())
    }

    // ---------- what it says
    pub fn binding(&self) -> Value {
        self.data.get("binding").filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}))
    }

    pub fn database_of(&self, side: &str) -> String {
        self.compiled().ok().and_then(|compiled| compiled.get(side).and_then(|one| one.get("database")).filter(|one| truthy(Some(one))).map(py_str)).unwrap_or_default()
    }

    /// per side what works it: a pool with its accounts, a connection, else the connection of the database
    pub fn binding_describe(&self) -> Value {
        let mut out = Map::new();
        let mut worker = 0i64;
        let binding = self.binding();
        for side in SIDE_LIST {
            let one = binding.get(side).filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}));
            let mut entry = Map::new();
            entry.insert("database".into(), json!(self.database_of(side)));
            entry.extend(one.as_object().cloned().unwrap_or_default());
            entry.insert("workerCount".into(), json!(1));
            let found: Result<()> = (|| {
                if truthy(one.get("pool")) {
                    let pool = self.store.pool_get(&py_str(&one["pool"]))?;
                    entry.insert("name".into(), pool["name"].clone());
                    entry.insert("workerCount".into(), pool.get("workerCount").cloned().unwrap_or(json!(1)));
                    entry.insert("connectionCount".into(), json!(list_at(&pool, "connectionList").len()));
                } else if truthy(one.get("connection")) {
                    entry.insert("name".into(), self.store.connection_get(&py_str(&one["connection"]))?.get("name").cloned().unwrap_or(Value::Null));
                } else {
                    let database = self.store.database_get(&self.database_of(side))?;
                    let connection = database.get("connection").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
                    entry.insert("connection".into(), json!(connection));
                    entry.insert("isDefault".into(), json!(true));
                    if !connection.is_empty() {
                        entry.insert("name".into(), self.store.connection_get(&connection)?.get("name").cloned().unwrap_or(Value::Null));
                    }
                }
                Ok(())
            })();
            if let Err(error) = found {
                entry.insert("problem".into(), json!(message_of(&error)));
            }
            worker = worker.max(entry.get("workerCount").and_then(Value::as_i64).unwrap_or(1));
            out.insert(side.into(), Value::Object(entry));
        }
        let said = self.data.get("maxConcurrency").filter(|one| truthy(Some(one))).cloned();
        let plan_max = self.compiled().ok().and_then(|compiled| compiled["option"].get("maxConcurrency").cloned()).unwrap_or(json!(8));
        let has_pool = SIDE_LIST.iter().any(|side| binding.get(*side).is_some_and(|one| truthy(one.get("pool"))));
        let at_once = said.clone().or_else(|| if has_pool { Some(json!(worker)) } else { Some(plan_max).filter(|one| truthy(Some(one))) }).and_then(|one| one.as_i64()).unwrap_or(8);
        out.insert("actionAtOnce".into(), json!(at_once));
        out.insert("actionAtOnceFrom".into(), json!(if said.is_some() { "execution" } else if has_pool { "pool" } else { "plan" }));
        Value::Object(out)
    }

    /// every action of the plan as frozen with its state as the journal says it
    pub fn action_state(&self, st: &InstanceState, state: &Map<String, Value>) -> Result<Map<String, Value>> {
        let mut out = Map::new();
        for step in self.step_list()? {
            let id = text_of(&step["id"]);
            let one = st.step_by_id.get(&id).cloned().unwrap_or_else(|| json!({ "status": "pending" }));
            let task = st.task_by_key.get(&task_key(&id, "run")).cloned().unwrap_or_else(|| json!({}));
            let result = task.get("result").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let checkpoint = task.get("checkpoint").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let got = [result.get("count"), checkpoint.get("count")].into_iter().flatten().find(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null);
            let mut status = text_at(&one, "status").to_string();
            if status == "running" && text_at(&task, "status") != "running" && state.get("state").and_then(Value::as_str) != Some(STATE_ONGOING) {
                status = "paused".into();
            }
            let error = [one.get("error"), task.get("error")].into_iter().flatten().find(|value| truthy(Some(value))).cloned().unwrap_or(Value::Null);
            out.insert(
                id,
                json!({ "status": status, "count": if truthy(Some(&got)) { got } else { Value::Null }, "attempt": task.get("attempt").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0)),
                        "error": error, "result": if status == "done" { result } else { Value::Null }, "timeStart": one.get("timeStart"), "timeEnd": one.get("timeEnd") }),
            );
        }
        Ok(out)
    }

    pub fn describe(&self, is_detailed: bool) -> Value {
        let st = self.state();
        let mut state = self.state_of(&st);
        let mut count: Map<String, Value> = OUTCOME_LIST.iter().map(|one| (one.to_string(), json!(0))).collect();
        let (action_by_id, kind_by) = match self.action_state(&st, &state).and_then(|by| self.step_list().map(|step_list| (by, step_list))) {
            Ok((by, step_list)) => (by, step_list.iter().map(|step| (text_of(&step["id"]), text_of(&step["kind"]))).collect::<HashMap<String, String>>()),
            Err(error) => {
                state.insert("problem".into(), json!(message_of(&error)));
                // made by an earlier version of the tool: a state, looked at and never run, not an error
                if !self.version_problem(None).is_empty() {
                    state.insert("isEarlierVersion".into(), json!(true));
                }
                (Map::new(), HashMap::new())
            }
        };
        for (action_id, one) in &action_by_id {
            if matches!(kind_by.get(action_id).map(String::as_str), Some("batch-migrate") | Some("batch-associate")) {
                for key in OUTCOME_LIST {
                    let now = count.get(key).and_then(Value::as_i64).unwrap_or(0);
                    let more = one.get("count").and_then(|said| said.get(key)).and_then(Value::as_i64).unwrap_or(0);
                    count.insert(key.into(), json!(now + more));
                }
            }
        }
        let mut out = Map::new();
        out.insert("id".into(), json!(self.id));
        out.insert("name".into(), json!(self.name()));
        out.insert("note".into(), json!(text_at(&self.data, "note")));
        out.insert("from".into(), self.data.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        out.extend(folder_describe(&self.folder));
        out.insert("timeCreated".into(), self.data.get("timeCreated").cloned().unwrap_or(Value::Null));
        out.extend(state.clone());
        out.insert("binding".into(), self.binding());
        out.insert("count".into(), Value::Object(count));
        let done = action_by_id.values().filter(|one| text_at(one, "status") == "done").count();
        out.insert("progress".into(), json!({ "actionDone": done, "actionTotal": action_by_id.len() }));
        out.insert("runCount".into(), json!(st.run_list.len()));
        out.insert("maxConcurrency".into(), self.data.get("maxConcurrency").cloned().unwrap_or(Value::Null));
        out.insert("abnormal".into(), self.data.get("abnormal").cloned().unwrap_or(Value::Null));
        out.insert("source".into(), json!({ "database": self.database_of("source") }));
        out.insert("target".into(), json!({ "database": self.database_of("target") }));
        out.insert("hasReport".into(), json!(self.store.workspace.has(&key_report(&self.id))));
        if is_detailed {
            let told = crate::report::journal_log_of(self);
            let started: HashMap<String, Value> = self.instance.event_list().into_iter().filter(|event| text_at(event, "type") == "run-start").map(|event| (text_at(&event, "runId").to_string(), event)).collect();
            let run_list: Vec<Value> = list_at(&told, "runList")
                .iter()
                .map(|run| {
                    let mut run = run.clone();
                    run["binding"] = started.get(text_at(&run, "runId")).and_then(|event| event.get("binding")).cloned().unwrap_or(Value::Null);
                    run
                })
                .collect();
            let waiting: Vec<String> = action_by_id
                .iter()
                .filter(|(id, info)| id.starts_with("manual.") && matches!(text_at(info, "status"), "running" | "paused") && !manual_file(&self.dir, id).is_file())
                .map(|(id, _)| id.clone())
                .collect();
            out.insert("actionById".into(), Value::Object(action_by_id));
            out.insert("bindingDescribe".into(), self.binding_describe());
            out.insert("runList".into(), json!(run_list));
            out.insert("logList".into(), told["logList"].clone());
            out.insert("errorList".into(), told["errorList"].clone());
            out.insert("manualWaitingList".into(), json!(waiting));
            let relative = self.dir.strip_prefix(&self.store.project.root).map(|one| one.to_string_lossy().into_owned()).unwrap_or_else(|_| self.dir.to_string_lossy().into_owned());
            out.insert("dir".into(), json!(relative));
        }
        Value::Object(out)
    }

    // ---------- running
    fn check_runnable(&self) -> Result<()> {
        let state = self.state_of(&self.state());
        match state.get("state").and_then(Value::as_str) {
            Some(STATE_ONGOING) => Err(conflict(format!("the execution {} is going already", self.name()))),
            Some(STATE_EXITED) => Err(conflict(format!("the execution {} is over ({}): make a new one to go on", self.name(), text_of(&state["reason"])))),
            _ => Ok(()),
        }
    }

    /// whether Rust reaches every connection a run works through: else python runs it
    fn runnable_here(&self, compiled: &Value) -> Result<()> {
        let binding = self.binding();
        for side in SIDE_LIST {
            let database = text_of(compiled[side].get("database").unwrap_or(&Value::Null));
            let one = binding.get(side).cloned().unwrap_or_else(|| json!({}));
            let mut connection_list: Vec<String> = Vec::new();
            if truthy(one.get("pool")) {
                if let Ok(pool) = self.store.pool_get(&py_str(&one["pool"])) {
                    connection_list.extend(list_at(&pool, "connectionList").iter().map(text_of));
                }
            } else if truthy(one.get("connection")) {
                connection_list.push(py_str(&one["connection"]));
            }
            if let Ok(found) = self.store.database_get(&database) {
                if let Some(connection) = found.get("connection").filter(|one| truthy(Some(one))) {
                    connection_list.push(py_str(connection));
                }
            }
            for connection_id in connection_list {
                if let Some(raw) = self.store.find("connection", &connection_id) {
                    dmt_core::connect::reached_here(&Value::Object(raw))?;
                }
            }
        }
        Ok(())
    }

    fn side_driver(&self, side: &str, compiled: &Value, stop: &Stop) -> Result<SideDriver> {
        let one = self.binding().get(side).cloned().unwrap_or_else(|| json!({}));
        let database = text_of(compiled[side].get("database").unwrap_or(&Value::Null));
        if truthy(one.get("pool")) {
            let pool = self.store.pool_get(&py_str(&one["pool"]))?;
            let connection_list: Vec<String> = list_at(&pool, "connectionList").iter().map(text_of).collect();
            if connection_list.is_empty() {
                return Err(invalid(format!("the pool {} holds no connection", text_of(&pool["name"]))));
            }
            let member_list = connection_list.iter().map(|id| dmt_core::connect::driver_of_connection(&self.store, id, stop).map(Arc::new)).collect::<Result<Vec<_>>>()?;
            let per = pool.get("workerPerConnection").and_then(Value::as_i64).unwrap_or(1).max(1) as usize;
            let count = member_list.len() * per;
            return Ok(SideDriver::new(member_list, count));
        }
        let driver = if truthy(one.get("connection")) {
            dmt_core::connect::driver_of_connection(&self.store, &py_str(&one["connection"]), stop)?
        } else {
            dmt_core::connect::driver_of_database(&self.store, &database, stop)?
        };
        Ok(SideDriver::new(vec![Arc::new(driver)], 1))
    }

    /// A run: every action not done yet, until all are done, a pause, a failure, or the scope reached
    pub fn run(&self, scope: Value, on_event: Option<Box<dyn Fn(&Value) + Send + Sync>>) -> Result<Value> {
        self.check_runnable()?;
        let compiled = self.compiled()?;
        self.runnable_here(&compiled)?;
        let binding = self.binding();
        let stop = Stop::new();
        let mut driver_by_side: HashMap<String, SideDriver> = HashMap::new();
        let mut first_by_side: HashMap<String, Arc<Driver>> = HashMap::new();
        for side in SIDE_LIST {
            driver_by_side.insert(side.into(), self.side_driver(side, &compiled, &stop)?);
            let database = text_of(compiled[side].get("database").unwrap_or(&Value::Null));
            first_by_side.insert(side.into(), Arc::new(dmt_core::connect::driver_of_database(&self.store, &database, &stop)?));
        }
        let worker = driver_by_side.values().map(|one| one.worker_count).max().unwrap_or(1);
        let has_pool = SIDE_LIST.iter().any(|side| binding.get(*side).is_some_and(|one| truthy(one.get("pool"))));
        let at_once = self
            .data
            .get("maxConcurrency")
            .filter(|one| truthy(Some(one)))
            .and_then(Value::as_i64)
            .or_else(|| if has_pool { Some(worker as i64) } else { compiled["option"].get("maxConcurrency").filter(|one| truthy(Some(one))).and_then(Value::as_i64) })
            .unwrap_or(8);
        let retry_max = compiled["option"].get("retryMax").filter(|one| truthy(Some(one))).and_then(Value::as_i64).unwrap_or(3);
        let step_list = action_expand(&compiled);
        let reopen: Vec<String> = step_list.iter().filter(|step| truthy(step.get("isPerRun"))).map(|step| text_of(&step["id"])).collect();
        let stat_list: Vec<(String, Arc<dmt_driver::auth::Connection>)> =
            driver_by_side.values().flat_map(|side| side.member_list.iter().map(|driver| (driver.connection.config.key.clone(), Arc::clone(&driver.connection)))).collect();
        let shared = Arc::new(MigRun {
            plan: compiled.clone(),
            driver_by_side,
            first_by_side,
            binding_by_side: binding.clone(),
            abnormal: self.data.get("abnormal").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})),
            dir: self.dir.clone(),
            resolver: IdResolver::new(&self.dir),
        });
        let mut handler_by: HashMap<String, Arc<dyn StepHandler>> = HashMap::new();
        for kind in KIND_LIST {
            handler_by.insert(kind.to_string(), Arc::new(ActionHandler { kind, run: Arc::clone(&shared) }));
        }
        let mut engine = Engine::new(Instance::new(&self.dir), step_list, handler_by, json!({ "maxConcurrency": at_once, "taskRetryMax": retry_max }), scope, reopen, on_event);
        let mut start = Map::new();
        start.insert("binding".into(), binding);
        engine.run_start_set(start);
        let stopping = stop.clone();
        engine.ctx.on_stop(Box::new(move || stopping.ask()));
        engine.stat_of = Some(Box::new(move || {
            let mut out = Map::new();
            for (id, connection) in &stat_list {
                out.insert(id.clone(), connection.stat.snapshot());
            }
            Value::Object(out)
        }));
        let end = engine.run()?;
        let mut result = end.value();
        if self.state().status == STATUS_COMPLETED {
            let mut reopened = MigExec::open(Store::open(self.store.project.clone())?, &self.id)?;
            result["reportError"] = json!(reopened.report_keep());
        }
        Ok(result)
    }

    /// a run in a process of its own (no window), what it prints kept in run.log: this executable, told to run the
    /// execution (`--dmt-run mig-exec run {id} --project {root}`)
    pub fn run_detached(&self, until_action: Option<&str>, action_limit: Option<i64>) -> Result<Value> {
        self.check_runnable()?;
        let compiled = self.compiled()?;
        self.runnable_here(&compiled)?;
        std::fs::create_dir_all(&self.dir).map_err(|error| dmt_core::fileio::disk_error(&self.dir, error))?;
        let root = self.store.project.root.to_string_lossy().into_owned();
        let exe = std::env::current_exe().map_err(|error| dmt_base::error::external(format!("this program cannot be found to run the execution: {error}")))?;
        let log_path = self.dir.join(RUN_LOG_FILE);
        let mut log = std::fs::OpenOptions::new().create(true).append(true).open(&log_path).map_err(|error| dmt_core::fileio::disk_error(&log_path, error))?;
        let mut arg_list = vec!["--dmt-run".to_string(), "mig-exec".into(), "run".into(), self.id.clone(), "--project".into(), root.clone()];
        if let Some(until) = until_action {
            arg_list.extend(["--until-action".to_string(), until.to_string()]);
        }
        if let Some(limit) = action_limit {
            arg_list.extend(["--action-limit".to_string(), limit.to_string()]);
        }
        use std::io::Write;
        let _ = write!(log, "\n--- {} dmt --project {root} mig-exec run {}\n", time_now(), self.id);
        let _ = log.flush();
        let mut command = std::process::Command::new(exe);
        command.args(&arg_list).current_dir(&self.store.project.root).stdin(std::process::Stdio::null());
        command.stdout(log.try_clone().map_err(|error| dmt_core::fileio::disk_error(&log_path, error))?).stderr(log);
        let child = dmt_core::process::detached_spawn(&mut command).map_err(|error| dmt_base::error::external(format!("the run could not be started: {error}")))?;
        Ok(json!({ "pid": child, "isDetached": true }))
    }

    /// the actions running end at their next page, with their checkpoint: the next run goes on
    pub fn pause(&self, by: &str) -> Result<Value> {
        if self.state().status != STATUS_RUNNING {
            return Err(conflict(format!("the execution {} is not going", self.name())));
        }
        self.instance.control_request("stop", by)?;
        Ok(json!({ "requested": "pause" }))
    }

    fn journal_note(&self, kind: &str, data: Map<String, Value>) -> Result<()> {
        let mut event = Map::new();
        event.insert("type".into(), json!(kind));
        event.insert("time".into(), json!(time_now()));
        event.extend(data);
        let journal = self.instance.journal();
        journal.open_for_append()?;
        journal.append(&Value::Object(event), true)?;
        journal.close();
        Ok(())
    }

    /// an execution ended by a person: no run after it
    pub fn exit(&mut self, note: &str) -> Result<Value> {
        let state = self.state_of(&self.state());
        match state.get("state").and_then(Value::as_str) {
            Some(STATE_ONGOING) => return Err(conflict("an execution going is paused first, then ended")),
            Some(STATE_EXITED) => return Err(conflict(format!("the execution is over already ({})", text_of(&state["reason"])))),
            _ => {}
        }
        let exited = json!({ "time": time_now(), "note": note });
        json_write_atomic(&self.dir.join(EXIT_FILE), &exited)?;
        let mut data = Map::new();
        data.insert("note".into(), json!(note));
        self.journal_note("exec-exit", data)?;
        self.data["exited"] = exited;
        self.write("ended")?;
        self.report_keep();
        Ok(self.describe(false))
    }

    /// a manual action said done: the actions after it go on
    pub fn manual_done(&self, action_id: &str, note: &str, by: &str) -> Result<Value> {
        let step = self.step_list()?.into_iter().find(|one| text_at(one, "id") == action_id);
        if step.as_ref().is_none_or(|one| text_at(one, "kind") != "manual") {
            return Err(invalid(format!("{action_id} is no manual action of the plan")));
        }
        json_write_atomic(&manual_file(&self.dir, action_id), &json!({ "time": time_now(), "note": note, "by": by }))?;
        Ok(self.describe(true))
    }

    /// what works each side from the next run on; refused while a run goes
    pub fn bind(&mut self, binding: Option<&Value>, max_concurrency: Option<&Value>, abnormal: Option<&Value>) -> Result<Value> {
        let state = self.state_of(&self.state());
        match state.get("state").and_then(Value::as_str) {
            Some(STATE_ONGOING) => return Err(conflict("the accounts of an execution are changed while no run goes: pause it first")),
            Some(STATE_EXITED) => return Err(conflict("the execution is over")),
            _ => {}
        }
        if let Some(binding) = binding {
            let mut out = Map::new();
            for (side, one) in binding.as_object().into_iter().flatten() {
                if !SIDE_LIST.contains(&side.as_str()) {
                    return Err(invalid("a side is one of ['source', 'target']"));
                }
                let one: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(_, value)| truthy(Some(value))).map(|(key, value)| (key.clone(), value.clone())).collect();
                if let Some(pool_id) = one.get("pool") {
                    let pool = self.store.pool_get(&py_str(pool_id))?;
                    if text_of(pool.get("database").unwrap_or(&Value::Null)) != self.database_of(side) {
                        return Err(invalid(format!("the pool {} is of another database than the {side}", text_of(&pool["name"]))));
                    }
                    out.insert(side.clone(), json!({ "pool": pool_id }));
                } else if let Some(connection_id) = one.get("connection") {
                    let connection = self.store.connection_get(&py_str(connection_id))?;
                    if !list_at(&connection, "databaseList").iter().any(|one| text_of(one) == self.database_of(side)) {
                        return Err(invalid(format!("the connection {} does not reach the {side}", text_of(&connection["name"]))));
                    }
                    out.insert(side.clone(), json!({ "connection": connection_id }));
                }
            }
            self.data["binding"] = Value::Object(out);
        }
        if let Some(said) = max_concurrency {
            self.data["maxConcurrency"] = if truthy(Some(said)) { json!(said.as_f64().map(|one| one.trunc() as i64).unwrap_or(0)) } else { Value::Null };
        }
        if let Some(said) = abnormal {
            self.data["abnormal"] = if truthy(Some(said)) { said.clone() } else { Value::Null };
        }
        self.write("bound")?;
        Ok(self.describe(true))
    }

    pub fn write(&mut self, note: &str) -> Result<()> {
        let body: Map<String, Value> = self.data.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect();
        let body = Value::Object(body);
        let name = self.name();
        let path_list = vec![exec_path(&self.id, &[])];
        let Store { project, workspace } = &mut self.store;
        workspace.put(project, KIND_EXEC, &self.id, &body, &Put { lang: "json", name: Some(&name), path_list: Some(&path_list), note, ..Default::default() })?;
        Ok(())
    }

    // ---------- reading
    pub fn event_list(&self, since: usize, limit: usize) -> Value {
        let event_list = self.instance.event_list();
        let total = event_list.len();
        let part: Vec<Value> = event_list.into_iter().skip(since).take(limit).collect();
        json!({ "eventList": part, "next": total.min(since + limit), "total": total })
    }

    pub fn outcome_list(&self, action: Option<&str>, outcome: Option<&str>, table: Option<&str>, limit: usize) -> Value {
        outcome_list_of(&self.dir, action, outcome, table, limit, 0)
    }

    /// its report: the one kept once it is over, else built now (live)
    pub fn report(&self) -> Result<Value> {
        if self.store.workspace.has(&key_report(&self.id)) {
            return Ok(self.store.workspace.data(&key_report(&self.id))?.unwrap_or_else(|| json!({})));
        }
        let mut out = crate::report::report_build(self);
        out["isLive"] = json!(true);
        Ok(out)
    }

    /// its report kept as an item of its own under it, once it is over; answers an error in words ('' when none)
    pub fn report_keep(&mut self) -> String {
        let report = crate::report::report_build(self);
        let name = format!("{}: report", self.name());
        let path_list = vec![exec_path(&self.id, &["report"])];
        let folder = self.folder.clone();
        let key = key_report(&self.id);
        let Store { project, workspace } = &mut self.store;
        match workspace.put(project, KIND_REPORT, &key, &report, &Put { folder: Some(&folder), lang: "json", name: Some(&name), path_list: Some(&path_list), note: "the execution is over", ..Default::default() }) {
            Ok(_) => String::new(),
            Err(error) => message_of(&error),
        }
    }
}

/// the outcomes of records, from a run folder: of an action, of a table, of an outcome
pub fn outcome_list_of(folder: &std::path::Path, action: Option<&str>, outcome: Option<&str>, table: Option<&str>, limit: usize, offset: usize) -> Value {
    let base = folder.join("outcome");
    let mut out = Vec::new();
    let mut total = 0usize;
    let mut name_list: Vec<String> = std::fs::read_dir(&base).map(|read| read.filter_map(|one| one.ok()).map(|one| one.file_name().to_string_lossy().into_owned()).collect()).unwrap_or_default();
    name_list.sort();
    for name in name_list {
        let action_id = name.strip_suffix(".jsonl").unwrap_or(&name).to_string();
        if action.is_some_and(|wanted| !wanted.is_empty() && wanted != action_id) {
            continue;
        }
        if let Some(table) = table.filter(|one| !one.is_empty()) {
            if !["migrate", "fixup", "associate"].iter().any(|kind| action_id.starts_with(&format!("{kind}.{table}."))) {
                continue;
            }
        }
        for one in outcome_read(folder, &action_id, None) {
            if outcome.is_some_and(|wanted| !wanted.is_empty() && text_at(&one, "outcome") != wanted) {
                continue;
            }
            total += 1;
            if total > offset && out.len() < limit {
                let mut said = one.clone();
                said["action"] = json!(action_id);
                out.push(said);
            }
        }
    }
    json!({ "outcomeList": out, "total": total })
}

// ---------- the store

pub fn exec_list(store: &Store) -> Vec<Value> {
    let mut out = Vec::new();
    let key_list: Vec<(String, String)> = store.workspace.records(Some(KIND_EXEC)).iter().map(|one| (one.key.clone(), one.name.clone())).collect();
    for (key, name) in key_list {
        match Store::open(store.project.clone()).and_then(|opened| MigExec::open(opened, &key)) {
            Ok(one) => out.push(one.describe(false)),
            Err(error) => out.push(json!({ "id": key, "name": if name.is_empty() { key.clone() } else { name }, "problem": message_of(&error) })),
        }
    }
    out
}

/// An execution of a plan as it is read now: the plan frozen into a resource of its own, the version it came
/// from kept as it was from then on (locked). In the data folder of the plan
pub fn exec_create(store: &mut Store, plan_id: &str, name: &str, binding: Option<&Value>, max_concurrency: Option<&Value>) -> Result<Value> {
    let plan = plan_open(store, plan_id, "")?;
    crate::plan::here_check(store, plan_id)?;
    let frozen = plan_freeze(store, &plan)?;
    let eid = id_new();
    let folder = plan.partition.clone();
    let name = if name.trim().is_empty() {
        let taken: Vec<String> = exec_list(store).iter().map(|one| text_of(one.get("name").unwrap_or(&Value::Null))).collect();
        dmt_core::resource::name_default("Execution", &taken)
    } else {
        name.trim().to_string()
    };
    let came = frozen["from"].clone();
    let data = json!({ "name": name, "from": came, "hash": frozen["hash"], "binding": {}, "note": "", "timeCreated": time_now() });
    {
        let frozen_name = format!("{name}: the plan as frozen");
        let empty: Vec<String> = Vec::new();
        let Store { project, workspace } = store;
        workspace.put(project, KIND_FROZEN, &key_frozen(&eid), &frozen, &Put { folder: Some(&folder), lang: "json", name: Some(&frozen_name), path_list: Some(&empty), note: "frozen", ..Default::default() })?;
        let path_list = vec![exec_path(&eid, &[])];
        workspace.put(project, KIND_EXEC, &eid, &data, &Put { folder: Some(&folder), name: Some(&name), path_list: Some(&path_list), note: "made", ..Default::default() })?;
    }
    if !truthy(came.get("isUnsaved")) && truthy(came.get("versionId")) {
        plan.version_lock(store, &text_of(&came["versionId"]))?;
    }
    let dir = run_dir_of(store, &folder, &eid);
    std::fs::create_dir_all(&dir).map_err(|error| dmt_core::fileio::disk_error(&dir, error))?;
    let journal = Instance::new(&dir).journal();
    journal.open_for_append()?;
    journal.append(&json!({ "type": "instance-create", "time": time_now(), "from": came }), true)?;
    journal.close();
    let mut one = MigExec::open(Store::open(store.project.clone())?, &eid)?;
    if binding.is_some_and(|one| truthy(Some(one))) || max_concurrency.is_some_and(|one| truthy(Some(one))) {
        return one.bind(binding.filter(|one| truthy(Some(one))), max_concurrency.filter(|one| truthy(Some(one))), None);
    }
    Ok(one.describe(true))
}

pub fn exec_update(store: &Store, eid: &str, patch: &Value) -> Result<Value> {
    let mut one = MigExec::open(Store::open(store.project.clone())?, eid)?;
    for key in ["name", "note"] {
        if let Some(value) = patch.get(key).filter(|one| !one.is_null()) {
            one.data[key] = json!(py_str(value));
        }
    }
    if text_at(&one.data, "name").trim().is_empty() {
        return Err(invalid("a migration execution has a name"));
    }
    one.write("changed")?;
    Ok(one.describe(false))
}

pub fn exec_remove(store: &mut Store, eid: &str) -> Result<()> {
    let one = MigExec::open(Store::open(store.project.clone())?, eid)?;
    if one.state_of(&one.state()).get("state").and_then(Value::as_str) == Some(STATE_ONGOING) {
        return Err(conflict("an execution going is paused first"));
    }
    store.workspace.remove_prefix(&format!("{eid}."))?;
    store.workspace.remove(eid)?;
    if one.dir.is_dir() {
        let _ = std::fs::remove_dir_all(&one.dir);
    }
    Ok(())
}
