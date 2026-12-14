//! The engine running the steps of an instance (doc/dmt_impl_execution.md#the-engine), as python's
//! (`dmt/run/engine.py`) runs them and journals them, event for event, so a run either began is gone on
//! with by the other.
//!
//! A plan is a graph of steps (dependsOn); a step is a list of tasks, fixed when the step starts and
//! journaled with it. The engine starts every step whose dependencies are done, and runs the tasks of all
//! started steps side by side, at most maxConcurrency at once (a thread each); a step whose tasks are all
//! done is finished by its handler.
//!
//! ```text
//! run            the steps in scope until nothing is left, a pause, a stop, a failure, the scope reached
//! pause          no new task; the tasks in flight finish; run-end paused
//! stop           the tasks in flight are told to stop (is_cancelled); what they did not finish is done
//!                again by the next run
//! a task fails   tried again (taskRetryMax, waiting longer each time); then its step fails and the run
//!                ends failed. A next run tries again
//! admission      a task starts only once its handler admits it (task_acquire: the workers it needs
//!                hired); what it was given is released however it ends (task_release)
//! given back     a task answering Requeue is pending again, journaled task-requeue, its attempt not counted
//! killed         the next run finds the lock of a dead process, journals run-interrupted, goes on
//! per run        steps done again by every run (reopenList): until they are, no task of another step starts
//! ```
//!
//! A handler (StepHandler) knows a kind of step; the engine knows none.

use serde_json::{Map, Value, json};
use std::any::Any;
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of};

use super::instance::{HEARTBEAT_SEC, Instance, InstanceState, state_replay, task_key};
use super::journal::Journal;
use crate::ids::{id_new, time_now};
use crate::process::host_name;

/// a task given back waits so long before it may be admitted again
const REQUEUE_WAIT_SEC: f64 = 0.5;

/// what a task was given to start: the workers it hired, as its handler keeps them
pub type Lease = Arc<dyn Any + Send + Sync>;

/// whether a task may start now
pub enum Admit {
    /// not now: it stays pending, and the next tasks of its step wait with it
    NotNow,
    /// admitted, with what it was given (None: it needs nothing)
    Go(Option<Lease>),
}

/// how a task ended without its result
#[derive(Debug, Clone)]
pub enum TaskError {
    /// told to stop: done again by the next run
    Cancelled,
    /// trying again cannot help: its step fails at once
    Fatal(String),
    /// its work given back through no fault of its own (a worker it hired stopped answering): pending
    /// again, its attempt not counted, nothing it did kept
    Requeue { message: String, worker: Option<String> },
    /// it failed: tried again. kind: the name the error is said by (DriverError, RuntimeError, …)
    Failed { kind: String, message: String },
}

impl TaskError {
    pub fn failed(kind: &str, message: impl Into<String>) -> TaskError {
        TaskError::Failed { kind: kind.to_string(), message: message.into() }
    }

    fn kind_and_message(&self) -> (String, String) {
        match self {
            TaskError::Cancelled => ("Cancelled".into(), String::new()),
            TaskError::Fatal(message) => ("TaskFatal".into(), message.clone()),
            TaskError::Requeue { message, .. } => ("TaskRequeue".into(), message.clone()),
            TaskError::Failed { kind, message } => (kind.clone(), message.clone()),
        }
    }
}

pub trait StepHandler: Send + Sync {
    /// the tasks of a step, when it starts: [{ id, … }]; deterministic from what is done before it
    fn task_list(&self, _step: &Value, _ctx: &RunContext) -> std::result::Result<Vec<Value>, String> {
        Ok(vec![json!({ "id": "all" })])
    }

    /// does a task; writes what it makes whole before answering; answers its result
    fn task_run(&self, step: &Value, task: &Value, ctx: &TaskContext) -> std::result::Result<Value, TaskError>;

    /// once every task is done: the stat of the step
    fn step_finish(&self, _step: &Value, _ctx: &RunContext, _result_by_task: &Map<String, Value>) -> Value {
        json!({})
    }

    /// at most how many tasks of the step at once; 0: no limit of its own
    fn task_concurrency(&self, _step: &Value) -> usize {
        0
    }

    /// what a task needs before it starts (the workers it hires)
    fn task_acquire(&self, _step: &Value, _task: &Value, _ctx: &RunContext) -> Admit {
        Admit::Go(None)
    }

    /// what a task was given, given back, however it ended
    fn task_release(&self, _step: &Value, _task: &Value, _ctx: &RunContext, _lease: &Lease) {}

    /// what a lease names, journaled with the start of its task (the workers); None: nothing
    fn lease_describe(&self, _lease: &Lease) -> Option<Vec<String>> {
        None
    }
}

/// what a handler reaches: the folder of the instance, the journal, whether the run stops
pub struct RunContext {
    pub dir: PathBuf,
    pub run_id: String,
    journal: Journal,
    is_pausing: AtomicBool,
    is_stopping: AtomicBool,
    on_event: Option<Box<dyn Fn(&Value) + Send + Sync>>,
    task_by_step: Mutex<HashMap<String, Map<String, Value>>>,
    stop_hook_list: Mutex<Vec<Box<dyn Fn() + Send + Sync>>>,
}

impl RunContext {
    /// an event journaled: { type, time, runId, …data } (data may say another runId: it is kept in its place)
    pub fn event(&self, kind: &str, data: Map<String, Value>) {
        let mut event = Map::new();
        event.insert("type".into(), json!(kind));
        event.insert("time".into(), json!(time_now()));
        event.insert("runId".into(), json!(self.run_id));
        event.extend(data);
        let event = Value::Object(event);
        if let Err(error) = self.journal.append(&event, !matches!(kind, "task-start" | "task-checkpoint")) {
            eprintln!("the journal could not be written: {error}");
        }
        if let Some(on_event) = &self.on_event {
            on_event(&event);
        }
    }

    pub fn path(&self, part_list: &[&str]) -> PathBuf {
        part_list.iter().fold(self.dir.clone(), |path, part| path.join(part))
    }

    pub fn is_stopping(&self) -> bool {
        self.is_stopping.load(Ordering::SeqCst)
    }

    pub fn pause(&self) {
        self.is_pausing.store(true, Ordering::SeqCst);
    }

    pub fn stop(&self) {
        self.is_pausing.store(true, Ordering::SeqCst);
        if !self.is_stopping.swap(true, Ordering::SeqCst) {
            for hook in self.stop_hook_list.lock().unwrap_or_else(|poison| poison.into_inner()).iter() {
                hook();
            }
        }
    }

    /// what is told when the run stops: the drivers of its workers, so a request waiting stops waiting
    pub fn on_stop(&self, hook: Box<dyn Fn() + Send + Sync>) {
        self.stop_hook_list.lock().unwrap_or_else(|poison| poison.into_inner()).push(hook);
    }

    fn is_pausing(&self) -> bool {
        self.is_pausing.load(Ordering::SeqCst)
    }
}

/// a map of data from pairs, for an event
pub fn data_of<const N: usize>(pair_list: [(&str, Value); N]) -> Map<String, Value> {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

pub struct TaskContext {
    pub run: Arc<RunContext>,
    pub step: Value,
    pub task: Value,
    pub checkpoint_last: Mutex<Value>,
    pub attempt: u64,
    pub lease: Option<Lease>,
}

impl TaskContext {
    /// what a long task has done so far, journaled: a resumed task starts from it
    pub fn checkpoint(&self, data: Value) {
        *self.checkpoint_last.lock().unwrap_or_else(|poison| poison.into_inner()) = data.clone();
        self.run.event("task-checkpoint", data_of([("stepId", self.step["id"].clone()), ("taskId", self.task["id"].clone()), ("data", data)]));
    }

    pub fn is_cancelled(&self) -> bool {
        self.run.is_stopping()
    }

    pub fn cancel_check(&self) -> std::result::Result<(), TaskError> {
        if self.is_cancelled() { Err(TaskError::Cancelled) } else { Ok(()) }
    }
}

/// a task in flight: its step, the task, what it was given
struct Flight {
    step_id: String,
    task: Value,
    lease: Option<Lease>,
}

pub struct Engine {
    pub instance: Instance,
    step_list: Vec<Value>,
    handler_by_kind: HashMap<String, Arc<dyn StepHandler>>,
    option: Value,
    scope: Value,
    reopen_list: Vec<String>,
    run_start: Map<String, Value>,
    pub ctx: Arc<RunContext>,
    /// called once a run has started, after its run-start in the journal (the workers of the run say themselves)
    pub run_start_hook: Option<Box<dyn FnOnce() + Send>>,
    /// what the drivers did, said with the end of the run: { connection: { request, rowRead, … } }
    pub stat_of: Option<Box<dyn Fn() -> Value + Send + Sync>>,
    /// what is closed once the run ended (the re-check of the workers)
    pub close_list: Vec<Box<dyn FnOnce() + Send>>,
}

/// how a run ended: { runId, reason, error }
pub struct RunEnd {
    pub run_id: String,
    pub reason: String,
    pub error: Option<String>,
}

impl RunEnd {
    pub fn value(&self) -> Value {
        json!({ "runId": self.run_id, "reason": self.reason, "error": self.error })
    }
}

impl Engine {
    pub fn new(
        instance: Instance,
        step_list: Vec<Value>,
        handler_by_kind: HashMap<String, Arc<dyn StepHandler>>,
        option: Value,
        scope: Value,
        reopen_list: Vec<String>,
        on_event: Option<Box<dyn Fn(&Value) + Send + Sync>>,
    ) -> Engine {
        let reopen_list = reopen_list.into_iter().filter(|one| step_list.iter().any(|step| text_at(step, "id") == one)).collect();
        let ctx = Arc::new(RunContext {
            dir: instance.dir.clone(),
            run_id: id_new(),
            journal: instance.journal(),
            is_pausing: AtomicBool::new(false),
            is_stopping: AtomicBool::new(false),
            on_event,
            task_by_step: Mutex::new(HashMap::new()),
            stop_hook_list: Mutex::new(Vec::new()),
        });
        Engine { instance, step_list, handler_by_kind, option, scope, reopen_list, run_start: Map::new(), ctx, run_start_hook: None, stat_of: None, close_list: Vec::new() }
    }

    /// what the start of every run says besides (python's run_start): what the run is bound to
    pub fn run_start_set(&mut self, data: Map<String, Value>) {
        self.run_start = data;
    }

    /// the handlers of the kinds of step, given once what they need of the run is made (its context)
    pub fn handler_set(&mut self, handler_by_kind: HashMap<String, Arc<dyn StepHandler>>) {
        self.handler_by_kind = handler_by_kind;
    }

    fn step_of(&self, step_id: &str) -> Option<&Value> {
        self.step_list.iter().find(|step| text_at(step, "id") == step_id)
    }

    fn handler_of(&self, step: &Value) -> std::result::Result<Arc<dyn StepHandler>, String> {
        self.handler_by_kind.get(text_at(step, "kind")).cloned().ok_or_else(|| format!("RuntimeError: no handler for the step kind {}", text_at(step, "kind")))
    }

    fn control_poll(&self) {
        let Some(found) = self.instance.control_take() else { return };
        match text_at(&found, "request") {
            "stop" => {
                if !self.ctx.is_stopping() {
                    self.ctx.event("run-stop-request", data_of([("by", found.get("by").cloned().unwrap_or(Value::Null))]));
                }
                self.ctx.stop();
            }
            "pause" => {
                if !self.ctx.is_pausing() {
                    self.ctx.event("run-pause-request", data_of([("by", found.get("by").cloned().unwrap_or(Value::Null))]));
                }
                self.ctx.pause();
            }
            _ => {}
        }
    }

    /// the steps this run may start: those before and of a phase, a step and what it needs
    fn scope_step_id_set(&self) -> std::result::Result<Option<HashSet<String>>, String> {
        let mut allowed: Option<HashSet<String>> = None;
        let until = text_at(&self.scope, "untilStep");
        if !until.is_empty() {
            if self.step_of(until).is_none() {
                return Err(format!("ValueError: no step {until}"));
            }
            let mut found = HashSet::new();
            let mut todo = vec![until.to_string()];
            while let Some(one) = todo.pop() {
                if !found.insert(one.clone()) {
                    continue;
                }
                if let Some(step) = self.step_of(&one) {
                    todo.extend(list_at(step, "dependsOn").iter().map(text_of));
                }
            }
            allowed = Some(found);
        }
        let phase = text_at(&self.scope, "untilPhase");
        if !phase.is_empty() {
            let mut phase_list: Vec<Value> = Vec::new();
            for step in &self.step_list {
                let one = step.get("phase").cloned().unwrap_or(Value::Null);
                if !phase_list.contains(&one) {
                    phase_list.push(one);
                }
            }
            let Some(position) = phase_list.iter().position(|one| one.as_str() == Some(phase)) else {
                return Err(format!("ValueError: no phase {phase}"));
            };
            let keep = &phase_list[..=position];
            let by_phase: HashSet<String> = self.step_list.iter().filter(|step| keep.contains(step.get("phase").unwrap_or(&Value::Null))).map(|step| text_at(step, "id").to_string()).collect();
            allowed = Some(match allowed {
                None => by_phase,
                Some(found) => found.intersection(&by_phase).cloned().collect(),
            });
        }
        Ok(allowed)
    }

    /// A run: every step not done yet, until all are done, a pause, a stop, a failure. Refused while
    /// another process runs it
    pub fn run(&mut self) -> Result<RunEnd> {
        let run_id = self.ctx.run_id.clone();
        let gone = self.instance.lock.acquire(&run_id)?;
        self.ctx.journal.open_for_append()?;
        // a request older than this run is not its own
        let _ = self.instance.control_take();
        let heart_stop = Arc::new(AtomicBool::new(false));
        let heart = {
            let stop = Arc::clone(&heart_stop);
            let lock = super::instance::RunLock::new(&self.instance.dir);
            let run_id = run_id.clone();
            std::thread::spawn(move || {
                let mut waited = 0.0;
                while !stop.load(Ordering::SeqCst) {
                    std::thread::sleep(Duration::from_millis(100));
                    waited += 0.1;
                    if waited >= HEARTBEAT_SEC {
                        waited = 0.0;
                        lock.beat(&run_id);
                    }
                }
            })
        };
        let (reason, error) = match self.run_inner(gone) {
            Ok(found) => found,
            // the engine itself failed: said, and the next run goes on
            Err(error) => ("failed".to_string(), Some(error)),
        };
        let stat = self.stat_of.as_ref().map(|stat_of| stat_of()).unwrap_or_else(|| json!({}));
        self.ctx.event("run-end", data_of([("reason", json!(reason)), ("error", json!(error)), ("stat", stat)]));
        heart_stop.store(true, Ordering::SeqCst);
        let _ = heart.join();
        self.ctx.journal.close();
        self.instance.lock.release(&run_id);
        for close in self.close_list.drain(..) {
            close();
        }
        Ok(RunEnd { run_id, reason, error })
    }

    fn run_inner(&mut self, gone: Option<Value>) -> std::result::Result<(String, Option<String>), String> {
        let state = state_replay(&self.instance.event_list(), None);
        for run in &state.run_list {
            if !dmt_base::value::truthy(run.get("reason")) {
                self.ctx.event("run-interrupted", data_of([("runId", run.get("runId").cloned().unwrap_or(Value::Null)), ("note", json!("found unfinished by the next run"))]));
            }
        }
        let mut data = data_of([
            ("pid", json!(std::process::id())),
            ("host", json!(host_name())),
            ("scope", self.scope.clone()),
            ("lockGone", gone.unwrap_or(Value::Null)),
            ("option", self.option.clone()),
        ]);
        data.extend(self.run_start.clone());
        self.ctx.event("run-start", data);
        for step_id in &self.reopen_list {
            let status = state.step_get(step_id).map(|step| text_at(step, "status").to_string()).unwrap_or_default();
            if matches!(status.as_str(), "done" | "running" | "failed") {
                self.ctx.event("step-reopen", data_of([("stepId", json!(step_id)), ("round", json!(self.ctx.run_id))]));
            }
        }
        if let Some(hook) = self.run_start_hook.take() {
            hook();
        }
        self.run_loop()
    }

    fn release(&self, flight: &Flight) {
        let Some(lease) = &flight.lease else { return };
        let Some(step) = self.step_of(&flight.step_id) else { return };
        if let Ok(handler) = self.handler_of(step) {
            handler.task_release(step, &flight.task, &self.ctx, lease);
        }
    }

    /// the steps of every run not done again yet, with what they depend on: only these run
    /// the steps of every run not done again yet, with what they depend on: only these run. One this run will not
    /// start (out of its scope: allowed, or past its limit of steps: is_start_left) holds nothing back, else a step
    /// it started would wait for it for ever
    fn gate_of(&self, state: &InstanceState, allowed: Option<&HashSet<String>>, is_start_left: bool) -> HashSet<String> {
        let mut out = HashSet::new();
        let is_held = |one: &String| {
            let status = state.step_status(one);
            status == "running" || (status != "done" && is_start_left && allowed.is_none_or(|allowed| allowed.contains(one)))
        };
        let mut todo: Vec<String> = self.reopen_list.iter().filter(|one| is_held(one)).cloned().collect();
        while let Some(one) = todo.pop() {
            if out.contains(&one) {
                continue;
            }
            let Some(step) = self.step_of(&one) else { continue };
            out.insert(one.clone());
            todo.extend(list_at(step, "dependsOn").iter().map(text_of));
        }
        out
    }

    /// the tasks of a started step: as made in this run, or made again (deterministic) on resume
    fn task_by_id(&self, step: &Value, handler: &Arc<dyn StepHandler>) -> std::result::Result<Map<String, Value>, String> {
        let step_id = text_at(step, "id").to_string();
        if let Some(found) = self.ctx.task_by_step.lock().unwrap_or_else(|poison| poison.into_inner()).get(&step_id) {
            return Ok(found.clone());
        }
        let found: Map<String, Value> = handler.task_list(step, &self.ctx)?.into_iter().map(|task| (text_at(&task, "id").to_string(), task)).collect();
        self.ctx.task_by_step.lock().unwrap_or_else(|poison| poison.into_inner()).insert(step_id, found.clone());
        Ok(found)
    }

    fn phase_done(&self, state: &InstanceState, phase: &Value) -> bool {
        self.step_list.iter().filter(|step| step.get("phase").unwrap_or(&Value::Null) == phase).all(|step| state.step_status(text_at(step, "id")) == "done")
    }

    fn run_loop(&mut self) -> std::result::Result<(String, Option<String>), String> {
        let mut state = state_replay(&self.instance.event_list(), None);
        let allowed = self.scope_step_id_set()?;
        let step_limit = self.scope.get("stepLimit").and_then(Value::as_u64);
        let breakpoint_set: HashSet<String> = list_at(&self.scope, "breakpointList").iter().map(text_of).collect();
        let max_concurrency = self.option.get("maxConcurrency").and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(8).max(1) as usize;
        let retry_max = self.option.get("taskRetryMax").and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(3).max(1);
        let mut step_started_count = 0u64;
        let mut attempt_of: HashMap<String, u64> = HashMap::new();
        let mut retry_at: HashMap<String, Instant> = HashMap::new();
        let mut in_flight: HashMap<String, Flight> = HashMap::new();
        let mut step_failed: Option<String> = None;
        let mut reason: Option<String> = None;
        let (sender, receiver): (Sender<(String, std::result::Result<Value, TaskError>)>, Receiver<_>) = channel();
        let mut arrived: Vec<(String, std::result::Result<Value, TaskError>)> = Vec::new();
        let outcome = (|| -> std::result::Result<(String, Option<String>), String> {
            loop {
                self.control_poll();
                let now = Instant::now();
                // finished tasks
                while let Ok(one) = receiver.try_recv() {
                    arrived.push(one);
                }
                for (key, result) in arrived.drain(..) {
                    let Some(flight) = in_flight.remove(&key) else { continue };
                    self.release(&flight);
                    let step_id = flight.step_id.clone();
                    let task_id = text_at(&flight.task, "id").to_string();
                    match result {
                        Ok(result) => {
                            self.ctx.event("task-done", data_of([("stepId", json!(step_id)), ("taskId", json!(task_id)), ("result", result.clone())]));
                            let task_state = state.task(&step_id, &task_id);
                            task_state["status"] = json!("done");
                            task_state["result"] = result;
                            let step = state.step(&step_id);
                            step["taskDone"] = json!(step["taskDone"].as_i64().unwrap_or(0) + 1);
                        }
                        Err(TaskError::Cancelled) => {
                            self.ctx.event("task-cancel", data_of([("stepId", json!(step_id)), ("taskId", json!(task_id))]));
                            state.task(&step_id, &task_id)["status"] = json!("pending");
                        }
                        Err(TaskError::Requeue { message, worker }) => {
                            // given back: not an attempt of its own; tried again a little later, by whoever is hired then
                            let attempt = attempt_of.entry(key.clone()).or_insert(0);
                            *attempt = attempt.saturating_sub(1);
                            self.ctx.event("task-requeue", data_of([("stepId", json!(step_id)), ("taskId", json!(task_id)), ("reason", json!(message)), ("worker", json!(worker))]));
                            state.task(&step_id, &task_id)["status"] = json!("pending");
                            retry_at.insert(key.clone(), now + Duration::from_secs_f64(REQUEUE_WAIT_SEC));
                        }
                        Err(error) => {
                            let attempt = attempt_of.get(&key).copied().unwrap_or(0);
                            let is_final = attempt >= retry_max || matches!(error, TaskError::Fatal(_));
                            let (kind, message) = error.kind_and_message();
                            self.ctx.event(
                                "task-fail",
                                data_of([("stepId", json!(step_id)), ("taskId", json!(task_id)), ("attempt", json!(attempt)), ("isFinal", json!(is_final)), ("error", json!(format!("{kind}: {message}"))), ("trace", json!(""))]),
                            );
                            state.task(&step_id, &task_id)["status"] = json!(if is_final { "failed" } else { "pending" });
                            if is_final {
                                step_failed = step_failed.take().or_else(|| Some(step_id.clone()));
                                self.ctx.event("step-fail", data_of([("stepId", json!(step_id)), ("error", json!(format!("the task {task_id} failed {attempt} times: {message}")))]));
                                state.step(&step_id)["status"] = json!("failed");
                                self.ctx.pause();
                            } else {
                                let wait = 30f64.min(2f64.powi(attempt as i32 - 1));
                                retry_at.insert(key.clone(), now + Duration::from_secs_f64(wait));
                            }
                        }
                    }
                }
                // steps finished
                let running_id_list: Vec<String> = state.step_by_id.iter().filter(|(_, step)| text_at(step, "status") == "running").map(|(id, _)| id.clone()).collect();
                for step_id in running_id_list {
                    let Some(step) = self.step_of(&step_id).cloned() else { continue };
                    let task_list = state.task_list_of(&step_id);
                    if task_list.iter().all(|task| text_at(task, "status") == "done") && !in_flight.values().any(|flight| flight.step_id == step_id) {
                        let handler = self.handler_of(&step)?;
                        let result_by_task: Map<String, Value> = task_list.iter().map(|task| (text_at(task, "taskId").to_string(), task.get("result").cloned().unwrap_or(Value::Null))).collect();
                        let stat = handler.step_finish(&step, &self.ctx, &result_by_task);
                        self.ctx.event("step-done", data_of([("stepId", json!(step_id)), ("stat", stat.clone())]));
                        let step_state = state.step(&step_id);
                        step_state["status"] = json!("done");
                        step_state["stat"] = stat;
                        let phase = step.get("phase").cloned().unwrap_or(Value::Null);
                        let is_phase_break = phase.as_str().is_some_and(|phase| breakpoint_set.contains(phase)) && self.phase_done(&state, &phase);
                        if breakpoint_set.contains(&step_id) || is_phase_break {
                            self.ctx.event("breakpoint", data_of([("stepId", json!(step_id))]));
                            reason = reason.take().or_else(|| Some("breakpoint".into()));
                            self.ctx.pause();
                        }
                    }
                }
                if self.ctx.is_pausing() {
                    if in_flight.is_empty() {
                        let said = reason.clone().unwrap_or_else(|| (if self.ctx.is_stopping() { "stopped" } else if step_failed.is_some() { "failed" } else { "paused" }).to_string());
                        return Ok((said, step_failed.as_ref().map(|step| format!("the step {step} failed"))));
                    }
                    match receiver.recv_timeout(Duration::from_millis(200)) {
                        Ok(one) => arrived.push(one),
                        Err(RecvTimeoutError::Timeout) | Err(RecvTimeoutError::Disconnected) => {}
                    }
                    continue;
                }
                // steps to start
                for step in self.step_list.clone() {
                    let step_id = text_at(&step, "id").to_string();
                    if state.step_status(&step_id) != "pending" {
                        continue;
                    }
                    if allowed.as_ref().is_some_and(|allowed| !allowed.contains(&step_id)) {
                        continue;
                    }
                    if step_limit.is_some_and(|limit| step_started_count >= limit) {
                        continue;
                    }
                    if !list_at(&step, "dependsOn").iter().all(|depend| state.step_status(&text_of(depend)) == "done") {
                        continue;
                    }
                    let handler = self.handler_of(&step)?;
                    let task_list = handler.task_list(&step, &self.ctx)?;
                    let task_id_list: Vec<String> = task_list.iter().map(|task| text_at(task, "id").to_string()).collect();
                    self.ctx.task_by_step.lock().unwrap_or_else(|poison| poison.into_inner()).insert(step_id.clone(), task_list.iter().map(|task| (text_at(task, "id").to_string(), task.clone())).collect());
                    self.ctx.event("step-start", data_of([("stepId", json!(step_id)), ("phase", step.get("phase").cloned().unwrap_or(Value::Null)), ("taskIdList", json!(task_id_list))]));
                    let step_state = state.step(&step_id);
                    step_state["status"] = json!("running");
                    step_state["taskIdList"] = json!(task_id_list);
                    step_state["taskDone"] = json!(0);
                    for task_id in &task_id_list {
                        state.task(&step_id, task_id);
                    }
                    step_started_count += 1;
                }
                // tasks to run: while a step of every run is not done again, only its tasks
                let gate = self.gate_of(&state, allowed.as_ref(), step_limit.is_none_or(|limit| step_started_count < limit));
                let mut slot = max_concurrency.saturating_sub(in_flight.len());
                if slot > 0 {
                    for step in self.step_list.clone() {
                        if slot == 0 {
                            break;
                        }
                        let step_id = text_at(&step, "id").to_string();
                        if state.step_get(&step_id).is_none_or(|one| text_at(one, "status") != "running") {
                            continue;
                        }
                        if !gate.is_empty() && !gate.contains(&step_id) {
                            continue;
                        }
                        let handler = self.handler_of(&step)?;
                        let limit = handler.task_concurrency(&step);
                        let mut running_here = in_flight.values().filter(|flight| flight.step_id == step_id).count();
                        let task_by_id = self.task_by_id(&step, &handler)?;
                        for task_state in state.task_list_of(&step_id) {
                            if slot == 0 || (limit > 0 && running_here >= limit) {
                                break;
                            }
                            if text_at(&task_state, "status") != "pending" {
                                continue;
                            }
                            let task_id = text_at(&task_state, "taskId").to_string();
                            let key = task_key(&step_id, &task_id);
                            if retry_at.get(&key).is_some_and(|at| *at > now) {
                                continue;
                            }
                            let Some(task) = task_by_id.get(&task_id).cloned() else {
                                return Err(format!("RuntimeError: the step {step_id} has no task {task_id} any more"));
                            };
                            // admitted, or not now: the next tasks of the step need the same, so they wait too
                            let lease = match handler.task_acquire(&step, &task, &self.ctx) {
                                Admit::NotNow => break,
                                Admit::Go(lease) => lease,
                            };
                            let attempt = attempt_of.entry(key.clone()).or_insert(0);
                            *attempt += 1;
                            let attempt = *attempt;
                            let worker_list = lease.as_ref().and_then(|lease| handler.lease_describe(lease));
                            let mut data = data_of([("stepId", json!(step_id)), ("taskId", json!(task_id)), ("attempt", json!(attempt))]);
                            if let Some(worker_list) = worker_list.filter(|list| !list.is_empty()) {
                                data.insert("workerList".into(), json!(worker_list));
                            }
                            self.ctx.event("task-start", data);
                            state.task(&step_id, &task_id)["status"] = json!("running");
                            let task_ctx = TaskContext {
                                run: Arc::clone(&self.ctx),
                                step: step.clone(),
                                task: task.clone(),
                                checkpoint_last: Mutex::new(task_state.get("checkpoint").cloned().unwrap_or(Value::Null)),
                                attempt,
                                lease: lease.clone(),
                            };
                            let sender = sender.clone();
                            let handler_of_task = Arc::clone(&handler);
                            let key_of_task = key.clone();
                            let spawned = std::thread::Builder::new().name(format!("task {step_id} {task_id}")).spawn(move || {
                                let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| handler_of_task.task_run(&task_ctx.step, &task_ctx.task, &task_ctx)))
                                    .unwrap_or_else(|panic| {
                                        let said = panic.downcast_ref::<String>().cloned().or_else(|| panic.downcast_ref::<&str>().map(|text| text.to_string())).unwrap_or_else(|| "a task stopped on a fault of the program".into());
                                        Err(TaskError::failed("RuntimeError", said))
                                    });
                                let _ = sender.send((key_of_task, result));
                            });
                            let flight = Flight { step_id: step_id.clone(), task, lease };
                            if let Err(error) = spawned {
                                self.release(&flight);
                                return Err(format!("RuntimeError: a task could not be started: {error}"));
                            }
                            in_flight.insert(key, flight);
                            slot -= 1;
                            running_here += 1;
                        }
                    }
                }
                // done?
                if in_flight.is_empty() {
                    if self.step_list.iter().all(|step| state.step_status(text_at(step, "id")) == "done") {
                        return Ok(("completed".into(), None));
                    }
                    if self.step_list.iter().any(|step| state.step_status(text_at(step, "id")) == "running") {
                        // a step of no task finishes in the next turn; a task waits for its retry
                        std::thread::sleep(Duration::from_millis(50));
                        continue;
                    }
                    // nothing runs and nothing more may start: what is left is out of the scope
                    return Ok(("scope".into(), None));
                }
                match receiver.recv_timeout(Duration::from_millis(200)) {
                    Ok(one) => arrived.push(one),
                    Err(_) => {}
                }
            }
        })();
        // what is still in flight is told to stop, waited for a while, and given back
        if !in_flight.is_empty() {
            self.ctx.stop();
            let until = Instant::now() + Duration::from_secs(30);
            for (key, _) in arrived.drain(..) {
                if let Some(flight) = in_flight.remove(&key) {
                    self.release(&flight);
                }
            }
            while !in_flight.is_empty() && Instant::now() < until {
                if let Ok((key, _)) = receiver.recv_timeout(Duration::from_millis(200)) {
                    if let Some(flight) = in_flight.remove(&key) {
                        self.release(&flight);
                    }
                }
            }
            for (_, flight) in in_flight.drain() {
                self.release(&flight);
            }
        }
        outcome
    }
}

/// what a run in a terminal prints of its events (a detached run: into its run.log), as python's
/// _progress_printer of dmt/cli.py prints them
pub fn progress_printer() -> Box<dyn Fn(&Value) + Send + Sync> {
    let last = Mutex::new(Instant::now() - Duration::from_secs(10));
    Box::new(move |event: &Value| {
        let kind = text_at(event, "type");
        let time = text_at(event, "time");
        let stamp = time.get(11..19).unwrap_or("");
        let step = text_at(event, "stepId");
        match kind {
            "step-start" => println!("{stamp}  start  {step}  ({} tasks)", list_at(event, "taskIdList").len()),
            "step-done" => {
                let text: Vec<String> = event.get("stat").and_then(Value::as_object).into_iter().flatten().filter(|(_, value)| !value.is_object() && !value.is_array()).map(|(key, value)| format!("{key} {}", text_of(value))).collect();
                println!("{stamp}  done   {step}  {}", text.join(", "));
            }
            "task-fail" => println!("{stamp}  fail   {step} / {} (attempt {}): {}", text_at(event, "taskId"), text_of(event.get("attempt").unwrap_or(&Value::Null)), text_of(event.get("error").unwrap_or(&Value::Null))),
            "step-fail" => println!("{stamp}  FAILED {step}: {}", text_of(event.get("error").unwrap_or(&Value::Null))),
            "run-start" | "run-end" | "run-interrupted" | "breakpoint" | "run-pause-request" | "run-stop-request" => {
                let rest: Map<String, Value> = event.as_object().into_iter().flatten().filter(|(key, value)| ["reason", "error", "runId", "stepId", "by"].contains(&key.as_str()) && dmt_base::value::truthy(Some(value))).map(|(key, value)| (key.clone(), value.clone())).collect();
                println!("{stamp}  {kind}  {}", dmt_base::json_text::json_text(&Value::Object(rest), None, false));
            }
            "task-done" => {
                let mut last = last.lock().unwrap_or_else(|poison| poison.into_inner());
                if last.elapsed() > Duration::from_secs(2) {
                    *last = Instant::now();
                    let row_count = event.get("result").and_then(|result| result.get("rowCount")).map(text_of).unwrap_or_default();
                    println!("{stamp}  …      {step} / {}  {row_count} rows", text_at(event, "taskId"));
                }
            }
            _ => {}
        }
        use std::io::Write;
        let _ = std::io::stdout().flush();
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;

    struct Count {
        failing: AtomicUsize,
    }

    impl StepHandler for Count {
        fn task_list(&self, step: &Value, _ctx: &RunContext) -> std::result::Result<Vec<Value>, String> {
            Ok((0..text_at(step, "id").len().min(3)).map(|index| json!({ "id": index.to_string() })).collect())
        }

        fn task_run(&self, step: &Value, task: &Value, ctx: &TaskContext) -> std::result::Result<Value, TaskError> {
            ctx.cancel_check()?;
            if text_at(step, "id") == "b" && self.failing.load(Ordering::SeqCst) > 0 {
                self.failing.fetch_sub(1, Ordering::SeqCst);
                return Err(TaskError::failed("DriverError", "the database is away"));
            }
            Ok(json!({ "step": step["id"], "task": task["id"] }))
        }

        fn step_finish(&self, _step: &Value, _ctx: &RunContext, result_by_task: &Map<String, Value>) -> Value {
            json!({ "taskCount": result_by_task.len() })
        }
    }

    fn engine_of(folder: &std::path::Path, failing: usize) -> Engine {
        let handler: Arc<dyn StepHandler> = Arc::new(Count { failing: AtomicUsize::new(failing) });
        let step_list = vec![json!({ "id": "a", "kind": "count", "dependsOn": [] }), json!({ "id": "b", "kind": "count", "dependsOn": ["a"] }), json!({ "id": "ccc", "kind": "count", "dependsOn": ["b"] })];
        Engine::new(Instance::new(folder), step_list, HashMap::from([("count".to_string(), handler)]), json!({ "maxConcurrency": 2, "taskRetryMax": 1 }), json!({}), vec!["a".into()], None)
    }

    #[test]
    fn a_run_that_failed_is_gone_on_with_by_the_next() {
        let folder = std::env::temp_dir().join(format!("dmt-engine-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&folder);
        std::fs::create_dir_all(&folder).unwrap();
        let end = engine_of(&folder, 1).run().unwrap();
        assert_eq!((end.reason.as_str(), end.error.as_deref()), ("failed", Some("the step b failed")));
        let state = Instance::new(&folder).state();
        assert_eq!(state.status, "failed");
        assert_eq!(state.step_by_id["a"]["status"], json!("done"));
        assert_eq!(state.step_by_id["a"]["stat"], json!({ "taskCount": 1 }));
        let end = engine_of(&folder, 0).run().unwrap();
        assert_eq!(end.reason, "completed");
        let state = Instance::new(&folder).state();
        assert_eq!(state.status, "completed");
        assert_eq!(state.step_by_id["ccc"]["stat"], json!({ "taskCount": 3 }));
        // the step of every run was done again by the second
        let event_list = Instance::new(&folder).event_list();
        assert!(event_list.iter().any(|event| event["type"] == "step-reopen" && event["stepId"] == "a"));
        assert!(event_list.iter().all(|event| event["runId"].is_string()));
        assert!(!folder.join("run.lock").exists());
        let _ = std::fs::remove_dir_all(&folder);
    }

    /// a run in a scope ends once its scope is reached: a step of every run it will not start holds nothing back
    #[test]
    fn a_run_in_a_scope_ends_however_its_step_of_every_run_lies() {
        let step_list = vec![
            json!({ "id": "connect", "kind": "count", "dependsOn": [] }),
            json!({ "id": "account", "kind": "count", "dependsOn": ["connect"], "isPerRun": true }),
            json!({ "id": "table", "kind": "count", "dependsOn": ["connect"] }),
            json!({ "id": "record", "kind": "count", "dependsOn": ["table", "account"] }),
        ];
        let run_with = |folder: &std::path::Path, scope: Value| {
            let handler: Arc<dyn StepHandler> = Arc::new(Count { failing: AtomicUsize::new(0) });
            let mut engine = Engine::new(Instance::new(folder), step_list.clone(), HashMap::from([("count".to_string(), handler)]), json!({ "maxConcurrency": 1 }), scope, vec!["account".into()], None);
            let (send, receive) = std::sync::mpsc::channel();
            std::thread::spawn(move || {
                let _ = send.send(engine.run().map(|end| end.reason));
            });
            receive.recv_timeout(std::time::Duration::from_secs(20)).expect("the run in a scope never ended").unwrap()
        };
        let done_list = |folder: &std::path::Path| {
            let state = Instance::new(folder).state();
            let mut out: Vec<String> = state.step_by_id.iter().filter(|(_, step)| step["status"] == "done").map(|(id, _)| id.clone()).collect();
            out.sort();
            out
        };
        for (name, scope, done) in [("until", json!({ "untilStep": "table" }), vec!["connect", "table"]), ("limit", json!({ "stepLimit": 2 }), vec!["account", "connect"])] {
            let folder = std::env::temp_dir().join(format!("dmt-engine-scope-{name}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&folder);
            std::fs::create_dir_all(&folder).unwrap();
            assert_eq!(run_with(&folder, scope), "scope");
            assert_eq!(done_list(&folder), done);
            assert_eq!(run_with(&folder, json!({})), "completed");
            assert_eq!(done_list(&folder), vec!["account", "connect", "record", "table"]);
            let _ = std::fs::remove_dir_all(&folder);
        }
    }
}
