//! Workers (doc/dmt_impl_execution.md#workers), as python's (`dmt/run/worker.py`): who does the tasks of a
//! run that reach a database.
//!
//! A worker is one account working for one type of work, one task at a time: in a check execution the
//! type is a database parameter of the frozen plan, and its workers are the connections it is reached
//! through, each as many times as it is said to work at once. A task starts only once it has **hired** the
//! workers it needs (StepHandler.task_acquire), so what runs at once is what the workers can carry.
//!
//! Health: a worker is untested until it is asked (who_am_i), healthy while it answers, unhealthy when it
//! does not. An unhealthy worker is hired by nobody and asked again later, waiting longer each time it
//! fails (base CHECK_BASE_SEC, doubled per failure, at most checkMaxSec), until it answers again. A failure
//! of the database through a hired worker asks at once whether it still answers (guard_error): if not, the
//! task gives its work back (Requeue), and another worker does it again.
//!
//! Nothing here knows what a task does or what a check is: a worker's way to its database is a `Probe`.

use serde_json::{Map, Value, json};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use super::engine::{TaskError, data_of};
use crate::ids::time_now;

pub const STATE_UNTESTED: &str = "untested";
pub const STATE_HEALTHY: &str = "healthy";
pub const STATE_UNHEALTHY: &str = "unhealthy";

const CHECK_BASE_SEC: f64 = 2.0;
pub const CHECK_MAX_SEC_DEFAULT: f64 = 120.0;
const CHECK_POLL_SEC: f64 = 0.2;

/// how a worker is asked whether it answers
pub trait Probe: Send + Sync {
    fn who_am_i(&self) -> Result<Value, String>;
}

/// how long an unhealthy worker waits before it is asked again, after so many failures in a row
pub fn check_delay(fail_count: u64, max_sec: f64) -> f64 {
    max_sec.min(CHECK_BASE_SEC * 2f64.powi(fail_count.max(1) as i32 - 1))
}

/// a time so many seconds from now, as time_now writes one (its zone with it)
fn time_after(sec: f64) -> String {
    (chrono::Local::now() + chrono::Duration::milliseconds((sec * 1000.0) as i64)).format("%Y-%m-%dT%H:%M:%S%.3f%:z").to_string()
}

struct Health {
    state: &'static str,
    fail_count: u64,
    last_error: Option<String>,
    time_checked: Option<String>,
    time_next_check: Option<String>,
    next_at: Option<Instant>,
    holder: Option<String>,
    is_checking: bool,
}

pub struct Worker<D: Probe> {
    pub id: String,
    /// the type of work it does (a database parameter)
    pub kind: String,
    pub driver: D,
    /// what it is: { param, database, connection, connectionName, user, pool, label }
    pub info: Map<String, Value>,
    health: Mutex<Health>,
}

impl<D: Probe> Worker<D> {
    pub fn new(id: String, kind: String, driver: D, info: Map<String, Value>) -> Worker<D> {
        Worker {
            id,
            kind,
            driver,
            info,
            health: Mutex::new(Health { state: STATE_UNTESTED, fail_count: 0, last_error: None, time_checked: None, time_next_check: None, next_at: None, holder: None, is_checking: false }),
        }
    }

    fn health(&self) -> std::sync::MutexGuard<'_, Health> {
        self.health.lock().unwrap_or_else(|poison| poison.into_inner())
    }

    pub fn describe(&self) -> Value {
        let mut out = Map::new();
        out.insert("id".into(), json!(self.id));
        out.insert("type".into(), json!(self.kind));
        out.extend(self.info.clone());
        Value::Object(out)
    }

    pub fn label(&self) -> String {
        self.info.get("label").and_then(Value::as_str).filter(|label| !label.is_empty()).unwrap_or(&self.id).to_string()
    }

    pub fn last_error(&self) -> Option<String> {
        self.health().last_error.clone()
    }

    fn health_value(&self, health: &Health) -> Map<String, Value> {
        data_of([
            ("workerId", json!(self.id)),
            ("state", json!(health.state)),
            ("failCount", json!(health.fail_count)),
            ("error", json!(health.last_error)),
            ("timeChecked", json!(health.time_checked)),
            ("timeNextCheck", json!(health.time_next_check)),
        ])
    }
}

pub type EventFn = Arc<dyn Fn(&str, Map<String, Value>) + Send + Sync>;

pub struct WorkerPool<D: Probe> {
    pub worker_list: Vec<Arc<Worker<D>>>,
    check_max_sec: f64,
    on_event: Option<EventFn>,
    /// hiring takes and gives workers under one lock
    hire_lock: Mutex<()>,
    stop: Arc<AtomicBool>,
    thread: Mutex<Option<std::thread::JoinHandle<()>>>,
}

impl<D: Probe + 'static> WorkerPool<D> {
    pub fn new(worker_list: Vec<Worker<D>>, check_max_sec: f64, on_event: Option<EventFn>) -> Arc<WorkerPool<D>> {
        Arc::new(WorkerPool {
            worker_list: worker_list.into_iter().map(Arc::new).collect(),
            check_max_sec: if check_max_sec > 0.0 { check_max_sec.max(0.1) } else { CHECK_MAX_SEC_DEFAULT },
            on_event,
            hire_lock: Mutex::new(()),
            stop: Arc::new(AtomicBool::new(false)),
            thread: Mutex::new(None),
        })
    }

    pub fn of_type(&self, kind: &str) -> Vec<Arc<Worker<D>>> {
        self.worker_list.iter().filter(|one| one.kind == kind).cloned().collect()
    }

    pub fn describe(&self) -> Vec<Value> {
        self.worker_list.iter().map(|one| one.describe()).collect()
    }

    fn event(&self, kind: &str, data: Map<String, Value>) {
        if let Some(on_event) = &self.on_event {
            on_event(kind, data);
        }
    }

    /// The workers of a task, one for each type it names, in that order; None: not now (none of a type
    /// is healthy, or those that are work on something else). A type named twice (the two sides of a
    /// check on one database) is two workers when two of the type are healthy, else the one serves both
    pub fn hire(&self, need: &[String], holder: &str) -> Option<Vec<Arc<Worker<D>>>> {
        let _held = self.hire_lock.lock().unwrap_or_else(|poison| poison.into_inner());
        let mut count_by: Vec<(String, usize)> = Vec::new();
        for one in need {
            match count_by.iter_mut().find(|(kind, _)| kind == one) {
                Some((_, count)) => *count += 1,
                None => count_by.push((one.clone(), 1)),
            }
        }
        let mut taken_by: Vec<(String, Vec<Arc<Worker<D>>>)> = Vec::new();
        for (kind, count) in &count_by {
            let healthy: Vec<&Arc<Worker<D>>> = self.worker_list.iter().filter(|one| one.kind == *kind && { let health = one.health(); health.state == STATE_HEALTHY && !health.is_checking }).collect();
            let want = (*count).min(healthy.len());
            let idle: Vec<Arc<Worker<D>>> = healthy.into_iter().filter(|one| one.health().holder.is_none()).cloned().collect();
            if want == 0 || idle.len() < want {
                return None;
            }
            taken_by.push((kind.clone(), idle.into_iter().take(want).collect()));
        }
        for (_, taken) in &taken_by {
            for one in taken {
                one.health().holder = Some(holder.to_string());
            }
        }
        let mut seen: Vec<(String, usize)> = Vec::new();
        let mut out = Vec::new();
        for one in need {
            let index = match seen.iter_mut().find(|(kind, _)| kind == one) {
                Some((_, index)) => {
                    *index += 1;
                    *index - 1
                }
                None => {
                    seen.push((one.clone(), 1));
                    0
                }
            };
            let taken = &taken_by.iter().find(|(kind, _)| kind == one)?.1;
            out.push(Arc::clone(&taken[index % taken.len()]));
        }
        Some(out)
    }

    pub fn release(&self, worker_list: &[Arc<Worker<D>>]) {
        let _held = self.hire_lock.lock().unwrap_or_else(|poison| poison.into_inner());
        for one in worker_list {
            one.health().holder = None;
        }
    }

    /// asks the worker whether it answers, now: its health set by what it says
    pub fn probe(&self, worker: &Worker<D>, cause: Option<&str>) -> bool {
        worker.health().is_checking = true;
        let answer = worker.driver.who_am_i();
        worker.health().is_checking = false;
        match answer {
            Ok(_) => self.health_set(worker, true, None, cause),
            Err(error) => self.health_set(worker, false, Some(error), cause),
        }
    }

    /// every worker of a type asked; answers those that answer
    pub fn probe_type(&self, kind: &str) -> Vec<Arc<Worker<D>>> {
        self.of_type(kind).into_iter().filter(|one| self.probe(one, None)).collect()
    }

    fn health_set(&self, worker: &Worker<D>, ok: bool, error: Option<String>, cause: Option<&str>) -> bool {
        let (changed, value) = {
            let mut health = worker.health();
            let before = (health.state, health.fail_count);
            health.time_checked = Some(time_now());
            if ok {
                health.state = STATE_HEALTHY;
                health.fail_count = 0;
                health.last_error = None;
                health.time_next_check = None;
                health.next_at = None;
            } else {
                health.state = STATE_UNHEALTHY;
                health.fail_count += 1;
                let error = error.unwrap_or_default();
                health.last_error = Some(match cause {
                    None => error,
                    Some(cause) => format!("{cause}; asked again: {error}"),
                });
                let delay = check_delay(health.fail_count, self.check_max_sec);
                health.next_at = Some(Instant::now() + Duration::from_secs_f64(delay));
                health.time_next_check = Some(time_after(delay));
            }
            (before != (health.state, health.fail_count), worker.health_value(&health))
        };
        if changed {
            self.event("worker-health", value);
        }
        ok
    }

    /// what a failure of the database through a hired worker means for its task: the worker answers, the
    /// failure is the task's own (as it was); it does not, the task gives its work back
    pub fn guard_error(&self, worker: &Worker<D>, error: TaskError, said: &str) -> TaskError {
        if self.probe(worker, Some(said)) {
            return error;
        }
        TaskError::Requeue { message: format!("the worker {} stopped answering: {said}", worker.label()), worker: Some(worker.id.clone()) }
    }

    fn check_due(&self) {
        let now = Instant::now();
        let due: Vec<Arc<Worker<D>>> = self
            .worker_list
            .iter()
            .filter(|one| {
                let health = one.health();
                health.state == STATE_UNHEALTHY && health.holder.is_none() && !health.is_checking && health.next_at.is_none_or(|at| at <= now)
            })
            .cloned()
            .collect();
        for one in due {
            if self.stop.load(Ordering::SeqCst) {
                return;
            }
            self.probe(&one, None);
        }
    }

    /// the workers said, and the thread asking the unhealthy ones again started
    pub fn start(self: &Arc<Self>) {
        self.event("worker-list", data_of([("workerList", json!(self.describe()))]));
        let mut thread = self.thread.lock().unwrap_or_else(|poison| poison.into_inner());
        if thread.is_none() {
            let pool = Arc::clone(self);
            *thread = std::thread::Builder::new()
                .name("worker-check".into())
                .spawn(move || {
                    while !pool.stop.load(Ordering::SeqCst) {
                        std::thread::sleep(Duration::from_secs_f64(CHECK_POLL_SEC));
                        if !pool.stop.load(Ordering::SeqCst) {
                            pool.check_due();
                        }
                    }
                })
                .ok();
        }
    }

    pub fn stop(&self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(thread) = self.thread.lock().unwrap_or_else(|poison| poison.into_inner()).take() {
            let _ = thread.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Answering(Arc<AtomicBool>);

    impl Probe for Answering {
        fn who_am_i(&self) -> Result<Value, String> {
            if self.0.load(Ordering::SeqCst) { Ok(json!({})) } else { Err("away".into()) }
        }
    }

    #[test]
    fn a_task_hires_a_healthy_worker_of_each_type_it_needs() {
        let up = Arc::new(AtomicBool::new(true));
        let worker = |id: &str, kind: &str| Worker::new(id.into(), kind.into(), Answering(Arc::clone(&up)), Map::new());
        let event_list: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
        let said = Arc::clone(&event_list);
        let pool = WorkerPool::new(vec![worker("s1", "source"), worker("t1", "target"), worker("t2", "target")], 1.0, Some(Arc::new(move |kind: &str, _| said.lock().unwrap().push(kind.to_string()))));
        // untested: nobody is hired
        assert!(pool.hire(&["source".into()], "a").is_none());
        assert_eq!(pool.probe_type("source").len(), 1);
        assert_eq!(pool.probe_type("target").len(), 2);
        let hired = pool.hire(&["source".into(), "target".into()], "a").unwrap();
        assert_eq!(hired.iter().map(|one| one.id.as_str()).collect::<Vec<_>>(), vec!["s1", "t1"]);
        // the one source worker works on something else
        assert!(pool.hire(&["source".into()], "b").is_none());
        pool.release(&hired);
        // one database on both sides: two workers when two answer
        let both = pool.hire(&["target".into(), "target".into()], "c").unwrap();
        assert_eq!(both.iter().map(|one| one.id.as_str()).collect::<Vec<_>>(), vec!["t1", "t2"]);
        pool.release(&both);
        up.store(false, Ordering::SeqCst);
        let error = pool.guard_error(&pool.worker_list[0], TaskError::failed("DriverError", "x"), "x");
        assert!(matches!(error, TaskError::Requeue { .. }));
        assert_eq!(pool.worker_list[0].last_error().as_deref(), Some("x; asked again: away"));
        assert_eq!(event_list.lock().unwrap().iter().filter(|kind| *kind == "worker-health").count(), 4);
        assert_eq!(check_delay(1, 120.0), 2.0);
        assert_eq!(check_delay(4, 10.0), 10.0);
    }
}
