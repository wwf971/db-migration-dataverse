//! A run (doc/chk_impl_exec_tool.md#a-run): a plan as run, the connections of its two sides and
//! an output folder, worked one action at a time, each when a person asks for it.
//!
//! ```text
//! Run::create   a new run in a folder that is not there or empty: the manifest, the plan frozen
//! Run::resume   a run found in its folder, of the same plan: gone on with where it stands
//! action_start  one action, in a thread of its own; state() says where it is; action_stop asks it to stop
//! ```
//!
//! An action runs so (action_work):
//!
//! ```text
//! prepare   its two tables asked of the databases (there? their set, their id, the columns read);
//!           its batches cut, or those cut before read again; the batches done before found by
//!           their batch files; for rows found by a key or an expression, the index of the target
//! batches   each batch by one worker (a thread with its own connection to each side), written as
//!           it runs into a batch file of its own: temp/b{batch}_t{attempt}_w{worker}.jsonl. A batch
//!           that fails is tried again (retryMax times a run); one that still fails leaves the
//!           action failed, the other batches done
//! merge     every batch done: their rows written as rows.jsonl in the order of the batches, the
//!           result of the action as result.yaml. That result is the truth of what the action found
//! ```
//!
//! **An action can always be run again**: it runs the batches that are not done and keeps those that
//! are, so a failure, a stop and a closed window lose at most the batches that were going.

use serde::Serialize;
use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, VecDeque};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::action::{Batch, BatchEnv, BatchError, Count, CountOfTables, IndexStat, TableSet, TargetIndex, batch_run, count_run, source_cut, target_index_build};
use crate::compile::{ActionSpec, Compiled, Problem, Registry, action_compile};
use crate::row::{column_list_of, row_whole, row_whole_read_by};
use crate::driver::auth::Connection;
use crate::driver::webapi::{Driver, TableLive, TableRef};
use crate::driver::{DriverError, Stop};
use crate::error::{Result, conflict, external, invalid, not_found};
use crate::etl::compare::is_lookup_type;
use crate::output::{
    self, ACTION_FORMAT, BATCH_FORMAT, BatchFile, BatchWriter, MANIFEST_NAME, OUTPUT_FORMAT, RESULT_NAME, ROWS_NAME, RunLog, TEMP_DIR, TOOL_NAME, TOOL_VERSION, action_folder_name, batch_file_list, batch_file_name,
    cut_read, cut_write, file_hash, file_write, folder_state, id_new, json_write, rows_merge, time_now, yaml_file_read, yaml_write,
};
use crate::plan::PlanFile;
use dmt_check::pipeline::record_key;
use crate::throughput::{WorkerPlan, rows_per_request};
use crate::value::{list_at, text_at};

const RETRY_MAX_DEFAULT: u32 = 3;
pub const WORKER_COUNT_MAX: usize = crate::throughput::WORKER_MAX;

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RunOption {
    /// the batches going at once: each by a worker with its own connection to each side, as many as
    /// the connections carry (throughput.rs), at most the plan's maxConcurrency
    pub worker_count: usize,
    /// the plan's pageSize: the rows a request reads where a connection says none (else a batch)
    pub page_size: Option<usize>,
    /// how often a batch is tried in one run of its action before it is left failed
    pub retry_max: u32,
    /// how the workers were decided: of each connection, how many it carries and whence
    pub worker_plan_view: Value,
    #[serde(skip)]
    pub worker_plan: WorkerPlan,
}

impl RunOption {
    /// the options of a run: what the plan says, the workers the connections of each side carry;
    /// asked_cap: fewer workers asked for (the command line)
    pub fn of_plan(plan_run: &Value, source: &[Arc<Connection>], target: &[Arc<Connection>], asked_cap: Option<usize>) -> RunOption {
        let option = &plan_run["option"];
        let said = |key: &str| option.get(key).and_then(Value::as_u64);
        let worker_plan = WorkerPlan::of(source, target, said("maxConcurrency").map(|count| count as usize), asked_cap);
        RunOption {
            worker_count: worker_plan.count,
            page_size: said("pageSize").map(|size| (size as usize).clamp(1, crate::throughput::ROWS_PER_REQUEST_MAX)),
            retry_max: said("retryMax").map(|count| count as u32).unwrap_or(RETRY_MAX_DEFAULT).clamp(1, 10),
            worker_plan_view: worker_plan.view(),
            worker_plan,
        }
    }
}

/// one attempt of a batch, as the result of its action keeps it
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AttemptState {
    pub attempt: u32,
    pub worker: usize,
    /// done | failed | stopped | cut-off
    pub state: String,
    pub file: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub error: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub time_start: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub time_end: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchState {
    pub index: usize,
    pub lo: Option<String>,
    pub hi: Option<String>,
    pub row_count: u64,
    pub is_set: bool,
    /// pending | running | done | failed | stopped
    pub state: String,
    /// the attempt its result is of (done), or the one going or last tried
    pub attempt: u32,
    pub worker: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub count: Option<Count>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub column_diff: BTreeMap<String, u64>,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub error: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub file: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub file_hash: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub time_start: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub time_end: String,
    pub attempt_list: Vec<AttemptState>,
}

/// where an action stands, and what it found
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ActionState {
    pub order: usize,
    pub id: String,
    pub name: String,
    pub kind: String,
    pub folder: String,
    pub hash: String,
    pub source_table: String,
    pub source_table_name: String,
    pub target_table: String,
    pub target_table_name: String,
    /// pending | running | done | failed | stopped
    pub state: String,
    /// of a running action: prepare | index | batches | merge
    pub phase: String,
    pub error: String,
    pub is_clean: Option<bool>,
    pub summary: String,
    pub time_start: String,
    pub time_end: String,
    /// the rows of the source table when its batches were cut
    pub row_count: Option<u64>,
    pub count: Count,
    pub count_of_tables: Option<CountOfTables>,
    pub column_diff_list: Vec<Value>,
    pub key_index: Option<IndexStat>,
    pub batch_list: Vec<BatchState>,
    /// the rows handed on by the batches of this run of the action, those still going too
    pub row_now: u64,
    pub note_list: Vec<String>,
    /// the two tables as the databases said they are
    pub live: Value,
    /// its rows as a file: { file, lineCount, hash }
    pub rows: Option<Value>,
    /// what the action checks and how, in short
    pub spec: Value,
}

impl ActionState {
    fn of_spec(spec: &ActionSpec, folder: &str) -> ActionState {
        ActionState {
            order: spec.order,
            id: spec.id.clone(),
            name: spec.name.clone(),
            kind: spec.kind.clone(),
            folder: folder.to_string(),
            hash: spec.hash.clone(),
            source_table: spec.source.logical.clone(),
            source_table_name: spec.source.label().to_string(),
            target_table: spec.target.logical.clone(),
            target_table_name: spec.target.label().to_string(),
            state: "pending".into(),
            phase: String::new(),
            error: String::new(),
            is_clean: None,
            summary: String::new(),
            time_start: String::new(),
            time_end: String::new(),
            row_count: None,
            count: Count::default(),
            count_of_tables: None,
            column_diff_list: Vec::new(),
            key_index: None,
            batch_list: Vec::new(),
            row_now: 0,
            note_list: Vec::new(),
            live: Value::Null,
            rows: None,
            spec: spec.summary(),
        }
    }

    /// an action as the manifest of a run says it, before its result is read (a folder examined)
    pub fn of_manifest(said: &Value) -> ActionState {
        ActionState {
            order: said.get("order").and_then(Value::as_u64).unwrap_or(0) as usize,
            id: text_at(said, "id").to_string(),
            name: text_at(said, "name").to_string(),
            kind: text_at(said, "kind").to_string(),
            folder: text_at(said, "folder").to_string(),
            hash: text_at(said, "hash").to_string(),
            source_table: text_at(&said["source"], "table").to_string(),
            source_table_name: text_at(&said["source"], "tableName").to_string(),
            target_table: text_at(&said["target"], "table").to_string(),
            target_table_name: text_at(&said["target"], "tableName").to_string(),
            state: "pending".into(),
            phase: String::new(),
            error: String::new(),
            is_clean: None,
            summary: String::new(),
            time_start: String::new(),
            time_end: String::new(),
            row_count: None,
            count: Count::default(),
            count_of_tables: None,
            column_diff_list: Vec::new(),
            key_index: None,
            batch_list: Vec::new(),
            row_now: 0,
            note_list: Vec::new(),
            live: Value::Null,
            rows: None,
            spec: Value::Null,
        }
    }

    fn batch_done_count(&self) -> usize {
        self.batch_list.iter().filter(|batch| batch.state == "done").count()
    }

    /// the counts of the batches done, and how many rows differ in each column, the most often first
    fn sum(&mut self) {
        let mut count = Count::default();
        let mut column_diff: BTreeMap<String, u64> = BTreeMap::new();
        for batch in self.batch_list.iter().filter(|batch| batch.state == "done") {
            if let Some(more) = &batch.count {
                count.add(more);
            }
            for (column, number) in &batch.column_diff {
                *column_diff.entry(column.clone()).or_insert(0) += number;
            }
        }
        self.count = count;
        let mut list: Vec<(String, u64)> = column_diff.into_iter().collect();
        list.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
        self.column_diff_list = list.into_iter().map(|(column, count)| json!({ "column": column, "count": count })).collect();
    }

    /// what the counts mean: clean or not, in a sentence
    fn conclude(&mut self) {
        if self.state != "done" {
            self.is_clean = None;
            self.summary = String::new();
            return;
        }
        if let Some(count) = &self.count_of_tables {
            let (source, target) = (count.source_count, count.target_count);
            self.is_clean = Some(source == target);
            self.summary = format!("{source} rows in the source, {target} in the target")
                + &if source == target { String::new() } else { format!(": {} {} in the target", source.abs_diff(target), if target < source { "fewer" } else { "more" }) };
            return;
        }
        let count = &self.count;
        self.is_clean = Some(count.problem() == 0);
        let part: Vec<String> = [("same", count.same), ("different", count.different), ("missing", count.missing), ("ambiguous", count.ambiguous), ("failed", count.failed)]
            .iter()
            .filter(|(_, number)| *number > 0)
            .map(|(word, number)| format!("{number} {word}"))
            .collect();
        self.summary = format!("{} rows checked: {}", count.checked, if part.is_empty() { "none".to_string() } else { part.join(", ") });
    }
}

/// what a run is made of
/// The batches of an action not done yet, for its workers: each takes the one of the lowest place that
/// is ready; one that failed is put back, ready again after its wait. A worker with nothing ready waits
/// while others go (what they give back may be its next), and ends once nothing is left nor going.
struct Schedule {
    state: Mutex<ScheduleState>,
    changed: std::sync::Condvar,
}

struct ScheduleState {
    /// a batch not taken yet, by its place: when it is ready
    ready_at: BTreeMap<usize, Instant>,
    going: usize,
}

impl Schedule {
    fn new(index_list: impl Iterator<Item = usize>) -> Schedule {
        let now = Instant::now();
        Schedule { state: Mutex::new(ScheduleState { ready_at: index_list.map(|index| (index, now)).collect(), going: 0 }), changed: std::sync::Condvar::new() }
    }

    /// the batch of the lowest place that is ready, taken; None once nothing is left nor going, or the run stops
    fn take(&self, stop: &Stop) -> Option<usize> {
        let mut state = self.state.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        loop {
            if stop.is_asked() {
                return None;
            }
            let now = Instant::now();
            if let Some(index) = state.ready_at.iter().find(|(_, at)| **at <= now).map(|(index, _)| *index) {
                state.ready_at.remove(&index);
                state.going += 1;
                return Some(index);
            }
            if state.ready_at.is_empty() && state.going == 0 {
                return None;
            }
            // until the first batch waiting is ready, or another worker ends one; and now and then, to see a stop
            let soonest = state.ready_at.values().min().map(|at| at.saturating_duration_since(now)).unwrap_or(Duration::from_millis(250));
            state = self.changed.wait_timeout(state, soonest.min(Duration::from_millis(250))).map(|(state, _)| state).unwrap_or_else(|poisoned| poisoned.into_inner().0);
        }
    }

    /// a batch taken has ended; again: put back, ready after a wait
    fn end(&self, again: Option<(usize, Duration)>) {
        let mut state = self.state.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        state.going = state.going.saturating_sub(1);
        if let Some((index, wait)) = again {
            state.ready_at.insert(index, Instant::now() + wait);
        }
        drop(state);
        self.changed.notify_all();
    }
}

pub struct RunSetup<'a> {
    pub out_dir: &'a Path,
    pub plan_file: &'a PlanFile,
    pub plan_run: &'a Value,
    pub plan_hash: &'a str,
    pub compiled: &'a Compiled,
    pub registry: &'a Registry,
    pub note_list: &'a [String],
    pub source: Vec<Arc<Connection>>,
    pub target: Vec<Arc<Connection>>,
    /// who each connection reaches its database as, as asked when the run starts
    pub who: Value,
    pub option: RunOption,
    /// the workbook of a check item written as it ends; None: not written
    pub auto_excel: Option<AutoExcel>,
    /// of a run of one check item alone: which one of its plan ({ id, order, count, name, isInItemFolder }: its
    /// place among those that run in the plan, of how many; whether the run stands in the folder of the check
    /// item); None: a run of every check item
    pub only: Option<Value>,
}

/// The workbook of a check item written as the item ends (doc/chk_impl_exec_tool.md#written-as-a-check-item-ends):
/// in which language, what a cell with nothing wrong says, and where: the folder the check item names in its
/// plan file (folder_by, by the id of the action: relative to root, the output folder, or whole), else
/// export/ of the run
#[derive(Debug, Clone)]
pub struct AutoExcel {
    pub language: String,
    pub same_cell: dmt_check::sides_excel::SameCell,
    pub root: PathBuf,
    pub folder_by: std::collections::HashMap<String, String>,
}

pub struct Run {
    pub out_dir: PathBuf,
    pub run_id: String,
    pub manifest: Value,
    plan_run: Value,
    plan_hash: String,
    registry: Registry,
    spec_list: Vec<ActionSpec>,
    source: Vec<Arc<Connection>>,
    target: Vec<Arc<Connection>>,
    pub option: RunOption,
    state: Mutex<Vec<ActionState>>,
    /// the action going, and what asks it to stop
    going: Mutex<Option<(usize, Stop)>>,
    row_now: AtomicU64,
    log: RunLog,
    auto_excel: Option<AutoExcel>,
    /// the workbook written of each action as it ended, in this window: { path, name, dir, rowCount, isCut } | { error, dir }
    auto_export_by: Mutex<std::collections::HashMap<usize, Value>>,
    /// the folder held for this run alone, until the run is dropped (output::folder_hold)
    _hold: output::FolderHold,
}

/// the machine a run is made on, as it calls itself
fn host_name() -> String {
    if let Ok(name) = std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")) {
        if !name.is_empty() {
            return name;
        }
    }
    std::process::Command::new("hostname").output().ok().filter(|output| output.status.success()).map(|output| String::from_utf8_lossy(&output.stdout).trim().to_string()).unwrap_or_default()
}

fn user_name() -> String {
    std::env::var("USERNAME").or_else(|_| std::env::var("USER")).unwrap_or_default()
}

fn plan_said(plan_run: &Value, plan_hash: &str) -> Value {
    json!({
        "kind": plan_run["plan"]["kind"], "id": plan_run["plan"]["id"], "name": plan_run["plan"]["name"],
        "version": plan_run["version"].get("number"), "versionCount": plan_run["version"].get("count"), "alias": plan_run["version"].get("alias"),
        "hash": plan_hash,
    })
}

impl Run {
    /// A new run, in a folder that is not there or empty: the folder made, the plan frozen into it
    /// (the file as given, the plan as run, the connection files), the manifest written
    pub fn create(setup: RunSetup) -> Result<Arc<Run>> {
        let out_dir = setup.out_dir;
        match folder_state(out_dir)? {
            ("new", _) | ("empty", _) => {}
            ("run", _) => return Err(conflict(format!("{} holds a run already", out_dir.display()))),
            _ => return Err(conflict(format!("{} is not empty: a run is written into a folder that is empty, or not there yet", out_dir.display()))),
        }
        if setup.compiled.error_count() > 0 {
            return Err(invalid("the plan has errors: it does not run until it has none"));
        }
        if setup.compiled.action_list.is_empty() {
            return Err(invalid("the plan has no action that runs"));
        }
        std::fs::create_dir_all(out_dir).map_err(|error| external(format!("the folder {} could not be made: {error}", out_dir.display())))?;
        // held before anything is written: two runs made at once in one empty folder, and one is refused
        let hold = output::folder_hold(out_dir)?;
        let run_id = id_new();
        // the plan, frozen: the file as it was given, and the plan as run (what its hash is the hash of)
        let stored = format!("plan/source.{}", setup.plan_file.container);
        file_write(&out_dir.join(&stored), &setup.plan_file.bytes)?;
        json_write(&out_dir.join("plan/plan.json"), setup.plan_run)?;
        let mut side = Map::new();
        for (name, connection_list) in [("source", &setup.source), ("target", &setup.target)] {
            let mut said_list = Vec::new();
            for (index, connection) in connection_list.iter().enumerate() {
                let config = &connection.config;
                let file = format!("plan/connection/{name}-{:02}.yaml", index + 1);
                if !config.text.is_empty() {
                    file_write(&out_dir.join(&file), config.text.as_bytes())?;
                }
                // how much the run asked of it: its two settings as said, the workers it carried and whence
                let share = &setup.option.worker_plan_view[name][index];
                said_list.push(json!({ "name": config.name, "url": config.url, "authKind": config.auth_kind(), "user": config.user_text(), "file": if config.text.is_empty() { Value::Null } else { json!(file) },
                                       "throughput": connection.throughput().view(), "dopHint": connection.dop_hint(), "workerCount": share["workerCount"], "workerFrom": share["from"] }));
            }
            side.insert(name.into(), json!({ "name": setup.plan_run[name]["name"], "connectionList": said_list, "who": setup.who[name] }));
        }
        let folder_list: Vec<String> = setup.compiled.action_list.iter().map(|spec| format!("action/{}", action_folder_name(spec, setup.compiled.action_list.len()))).collect();
        let action_list: Vec<Value> = setup
            .compiled
            .action_list
            .iter()
            .zip(&folder_list)
            .map(|(spec, folder)| {
                json!({ "order": spec.order, "id": spec.id, "name": spec.name, "kind": spec.kind, "folder": folder, "hash": spec.hash,
                        "source": { "table": spec.source.logical, "tableName": spec.source.label() }, "target": { "table": spec.target.logical, "tableName": spec.target.label() } })
            })
            .collect();
        // the file as it was given; a pack with what it is to its lock (pack_lock.rs): a locked pack changed
        // since it was locked runs all the same, and the run keeps the warning first among its problems
        let mut file_said = json!({ "name": setup.plan_file.file_name, "hash": setup.plan_file.file_hash, "container": setup.plan_file.container, "stored": stored });
        let mut problem_list = setup.compiled.problem_list.clone();
        if let Some(integrity) = &setup.plan_file.integrity {
            file_said["integrity"] = integrity.view();
            if let Some(warning) = integrity.warning() {
                problem_list.insert(0, Problem { level: "error".into(), at: "plan file".into(), message: warning });
            }
        }
        let mut manifest = json!({
            "format": OUTPUT_FORMAT,
            "id": run_id,
            "tool": { "name": TOOL_NAME, "version": TOOL_VERSION },
            "timeCreated": time_now(),
            "by": { "host": host_name(), "user": user_name() },
            "plan": {
                "kind": setup.plan_run["plan"]["kind"], "id": setup.plan_run["plan"]["id"], "name": setup.plan_run["plan"]["name"],
                "version": setup.plan_run["version"],
                "hash": setup.plan_hash,
                "file": file_said,
                "run": "plan/plan.json",
            },
            "side": side,
            "option": setup.option,
            "actionList": action_list,
            "leftOutList": setup.compiled.left_out_list,
            "problemList": problem_list,
            "noteList": setup.note_list,
        });
        // a run of one check item alone says which one of its plan (a key added: optional)
        if let Some(only) = &setup.only {
            manifest["only"] = only.clone();
        }
        yaml_write(
            &out_dir.join(MANIFEST_NAME),
            &manifest,
            "A run of the Migration check execution tool (doc/chk_impl_exec_tool_output.md): written once, when the run was made.\nThe results of its actions are in action/{folder}/result.yaml; each says the hash of the plan it came from.",
        )?;
        let run = Run::of(out_dir, manifest, setup.plan_run, setup.plan_hash, setup.compiled, setup.registry, setup.source, setup.target, setup.option, setup.auto_excel, hold)?;
        run.log.add("run-create", json!({ "run": run.run_id, "tool": TOOL_VERSION, "host": host_name(), "user": user_name(), "plan": plan_said(&run.plan_run, &run.plan_hash), "who": setup.who }));
        Ok(run)
    }

    /// A run found in its folder and gone on with: of the same plan as run (its hash), each action
    /// where its result says it stands
    pub fn resume(setup: RunSetup) -> Result<Arc<Run>> {
        let manifest = output::manifest_read(setup.out_dir)?;
        let said = text_at(&manifest["plan"], "hash");
        if said != setup.plan_hash {
            return Err(conflict(format!(
                "{} holds a run of another plan (or of another version of it): {} · {}. A run goes on with the plan it was made of",
                setup.out_dir.display(),
                text_at(&manifest["plan"], "name"),
                &said[..said.len().min(12)]
            )));
        }
        let hold = output::folder_hold(setup.out_dir)?;
        let run = Run::of(setup.out_dir, manifest, setup.plan_run, setup.plan_hash, setup.compiled, setup.registry, setup.source, setup.target, setup.option, setup.auto_excel, hold)?;
        run.log.add("run-resume", json!({ "run": run.run_id, "tool": TOOL_VERSION, "host": host_name(), "user": user_name(), "who": setup.who }));
        Ok(run)
    }

    #[allow(clippy::too_many_arguments)]
    fn of(out_dir: &Path, manifest: Value, plan_run: &Value, plan_hash: &str, compiled: &Compiled, registry: &Registry, source: Vec<Arc<Connection>>, target: Vec<Arc<Connection>>, option: RunOption, auto_excel: Option<AutoExcel>, hold: output::FolderHold) -> Result<Arc<Run>> {
        if source.is_empty() || target.is_empty() {
            return Err(invalid("a run reaches its two databases: a connection of the source and one of the target"));
        }
        // each action where the folder says it stands: the manifest names its folder, its result its state
        let mut state_list = Vec::new();
        for spec in &compiled.action_list {
            let said = list_at(&manifest, "actionList").iter().find(|one| text_at(one, "id") == spec.id);
            let Some(said) = said.filter(|one| text_at(one, "hash") == spec.hash) else {
                return Err(conflict(format!("the run in {} does not hold the action {} as the plan says it now", out_dir.display(), spec.name)));
            };
            let mut state = ActionState::of_spec(spec, text_at(said, "folder"));
            let result_path = out_dir.join(&state.folder).join(RESULT_NAME);
            if result_path.is_file() {
                if let Ok(result) = yaml_file_read(&result_path) {
                    action_state_of_result(&mut state, &result, plan_hash);
                }
            }
            state_list.push(state);
        }
        let log = RunLog::open(out_dir);
        if let Some(lack) = &hold.lack {
            log.add("run-unheld", json!({ "message": lack }));
        }
        Ok(Arc::new(Run {
            out_dir: out_dir.to_path_buf(),
            run_id: text_at(&manifest, "id").to_string(),
            manifest,
            plan_run: plan_run.clone(),
            plan_hash: plan_hash.to_string(),
            registry: registry.clone(),
            spec_list: compiled.action_list.clone(),
            source,
            target,
            option,
            state: Mutex::new(state_list),
            going: Mutex::new(None),
            row_now: AtomicU64::new(0),
            log,
            auto_excel,
            auto_export_by: Mutex::new(std::collections::HashMap::new()),
            _hold: hold,
        }))
    }

    fn state_lock(&self) -> std::sync::MutexGuard<'_, Vec<ActionState>> {
        self.state.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn update(&self, position: usize, change: impl FnOnce(&mut ActionState)) {
        let mut state = self.state_lock();
        if let Some(one) = state.get_mut(position) {
            change(one);
        }
    }

    pub fn is_going(&self) -> bool {
        self.going.lock().map(|going| going.is_some()).unwrap_or(false)
    }

    /// where the run stands: its actions, which one goes, which one is next
    pub fn state(&self) -> Value {
        let going = self.going.lock().ok().and_then(|going| going.as_ref().map(|(position, stop)| (*position, stop.is_asked())));
        let mut state = self.state_lock().clone();
        if let Some((position, _)) = going {
            if let Some(one) = state.get_mut(position) {
                one.row_now = self.row_now.load(Ordering::Relaxed);
            }
        }
        let done = state.iter().filter(|one| one.state == "done").count();
        let clean = state.iter().filter(|one| one.is_clean == Some(true)).count();
        let next = state.iter().find(|one| one.state != "done").map(|one| one.order);
        let mut total = Count::default();
        for one in state.iter().filter(|one| one.state == "done") {
            total.add(&one.count);
        }
        // each action with the workbook written of it as it ended
        let export_by = self.auto_export_by.lock().map(|by| by.clone()).unwrap_or_default();
        let action_list: Vec<Value> = state
            .iter()
            .enumerate()
            .map(|(position, one)| {
                let mut said = serde_json::to_value(one).unwrap_or(Value::Null);
                said["autoExport"] = export_by.get(&position).cloned().unwrap_or(Value::Null);
                said
            })
            .collect();
        // the plan, with its file as the manifest says it (a pack: integrity, what it was to its lock)
        let mut plan = plan_said(&self.plan_run, &self.plan_hash);
        plan["file"] = self.manifest["plan"]["file"].clone();
        json!({
            "runId": self.run_id,
            "outDir": self.out_dir.to_string_lossy(),
            "plan": plan,
            "side": self.manifest["side"],
            "timeCreated": self.manifest["timeCreated"],
            "option": self.option,
            "leftOutList": self.manifest["leftOutList"],
            "problemList": self.manifest["problemList"],
            "going": going.map(|(position, is_stopping)| json!({ "order": position + 1, "isStopping": is_stopping })),
            "nextOrder": next,
            "actionCount": state.len(),
            "actionDoneCount": done,
            "actionCleanCount": clean,
            "isComplete": done == state.len(),
            "isClean": done == state.len() && clean == state.len(),
            "count": total,
            "isAutoExcel": self.auto_excel.is_some(),
            // of a run of one check item alone: which one of its plan
            "only": self.manifest.get("only").cloned().unwrap_or(Value::Null),
            "actionList": action_list,
        })
    }

    /// the folder of an action
    pub fn action_dir(&self, order: usize) -> Result<PathBuf> {
        let state = self.state_lock();
        let one = state.get(order.wrapping_sub(1)).ok_or_else(|| not_found(format!("the run has no action {order}")))?;
        Ok(self.out_dir.join(&one.folder))
    }

    /// one action started: in a thread of its own, its state said by state(). Refused while another goes
    pub fn action_start(self: &Arc<Self>, order: usize) -> Result<()> {
        let position = order.wrapping_sub(1);
        if position >= self.spec_list.len() {
            return Err(not_found(format!("the run has no action {order}")));
        }
        let stop = Stop::new();
        {
            let mut going = self.going.lock().map_err(|_| external("the run is not reachable"))?;
            if let Some((other, _)) = going.as_ref() {
                return Err(conflict(format!("the action {} is going: one action runs at a time", other + 1)));
            }
            if self.state_lock()[position].state == "done" {
                return Err(conflict(format!("the action {order} is done: an action done is not run again")));
            }
            *going = Some((position, stop.clone()));
        }
        self.row_now.store(0, Ordering::Relaxed);
        let run = Arc::clone(self);
        let spawned = std::thread::Builder::new().name(format!("action-{order}")).spawn(move || {
            // whatever happens in the action, the run says how it ended and lets the next one start
            let ended = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| run.action_work(position, &stop)));
            let problem = match ended {
                Ok(Ok(())) => None,
                Ok(Err(message)) => Some(message),
                Err(panic) => Some(format!("the tool itself failed in this action ({}): what it wrote so far is kept, run the action again", panic_text(&panic))),
            };
            if let Some(message) = &problem {
                let is_stopped = stop.is_asked();
                run.update(position, |one| {
                    one.state = if is_stopped { "stopped".into() } else { "failed".into() };
                    one.phase = String::new();
                    one.error = if is_stopped { String::new() } else { message.clone() };
                    one.time_end = time_now();
                    for batch in one.batch_list.iter_mut().filter(|batch| batch.state == "running") {
                        batch.state = "pending".into();
                    }
                });
                run.log.add("action-end", json!({ "order": position + 1, "state": if is_stopped { "stopped" } else { "failed" }, "error": message }));
                let _ = run.result_write(position);
            }
            // done: its workbook written before the next action may start (the page waits for it: phase export)
            if problem.is_none() {
                run.auto_export(position);
            }
            if let Ok(mut going) = run.going.lock() {
                *going = None;
            }
        });
        if let Err(error) = spawned {
            if let Ok(mut going) = self.going.lock() {
                *going = None;
            }
            return Err(external(format!("the action could not be started: {error}")));
        }
        Ok(())
    }

    /// The workbook of an action that ended done, written at once when the run says so (AutoExcel): its rows
    /// that are not the same, for people. What it wrote, or why it could not, is said with the action
    /// (`autoExport`); a workbook that cannot be written fails nothing of the action, whose result is the truth
    fn auto_export(&self, position: usize) {
        let Some(auto) = &self.auto_excel else { return };
        if self.state_lock().get(position).is_none_or(|one| one.state != "done") {
            return;
        }
        self.update(position, |one| one.phase = "export".into());
        let said = self.spec_list.get(position).and_then(|spec| auto.folder_by.get(&spec.id)).map(String::as_str).unwrap_or("");
        let dir = if said.trim().is_empty() { self.out_dir.join(crate::export::EXPORT_DIR) } else { crate::config::path_of(&auto.root, said) };
        let view = match crate::export::export_item(&self.out_dir, position + 1, &dir, &auto.language, auto.same_cell) {
            Ok(file) => {
                self.log.add("export-done", json!({ "order": position + 1, "path": file["path"], "rowCount": file["rowCount"] }));
                json!({ "path": file["path"], "name": file["name"], "dir": dir.to_string_lossy(), "rowCount": file["rowCount"], "isCut": file["isCut"] })
            }
            Err(error) => {
                self.log.add("export-failed", json!({ "order": position + 1, "dir": dir.to_string_lossy(), "error": error.message }));
                json!({ "error": error.message, "dir": dir.to_string_lossy() })
            }
        };
        if let Ok(mut by) = self.auto_export_by.lock() {
            by.insert(position, view);
        }
        self.update(position, |one| one.phase = String::new());
    }

    /// the action going asked to stop: its batches end at their next page, those done are kept
    pub fn action_stop(&self) -> Result<()> {
        let going = self.going.lock().map_err(|_| external("the run is not reachable"))?;
        match going.as_ref() {
            Some((position, stop)) => {
                stop.ask();
                self.log.add("stop-asked", json!({ "order": position + 1 }));
                Ok(())
            }
            None => Err(conflict("no action is going")),
        }
    }

    // ---------- one action

    /// the two tables of an action held against the databases, before anything of them is read:
    /// answers the spec as it runs (a column the database says no row answers is not compared),
    /// the tables as their rows are asked, what is said of it, and the tables as the databases said them
    fn live_check(&self, position: usize, source: &Driver, target: &Driver) -> std::result::Result<(ActionSpec, TableSet, Vec<String>, Value, [TableLive; 2]), String> {
        let spec = &self.spec_list[position];
        let mut note_list: Vec<String> = Vec::new();
        let ask = |driver: &Driver, side: &str, logical: &str| -> std::result::Result<TableLive, String> {
            match driver.table_live(logical) {
                Ok(Some(live)) => Ok(live),
                Ok(None) => Err(format!("the {side} database (reached through {}) has no table {logical}", driver.name())),
                Err(error) => Err(format!("the table {logical} could not be asked of the {side} database: {}", error.message)),
            }
        };
        let live_source = ask(source, "source", &spec.source.logical)?;
        let live_target = ask(target, "target", &spec.target.logical)?;
        // a column the database itself says no row answers: marked so, and the action compiled again
        // (a rule comparing it is then not compared and said; a key or a condition needing it cannot run)
        let mut registry = self.registry.clone();
        let mut is_marked = false;
        for (side, table, live) in [("source", &spec.source, &live_source), ("target", &spec.target, &live_target)] {
            let unreadable: Vec<String> = table.column_list.iter().filter(|column| column.is_valid_for_read && live.column_by.get(&column.logical).is_some_and(|(_, is_valid)| !is_valid)).map(|column| column.logical.clone()).collect();
            if !unreadable.is_empty() {
                registry.side_mut(side).unreadable_mark(&table.logical, &unreadable);
                is_marked = true;
            }
        }
        let mut spec = spec.clone();
        if is_marked {
            let action = list_at(&self.plan_run, "actionList").iter().find(|action| text_at(action, "id") == spec.id).cloned().unwrap_or(Value::Null);
            let mut problem_list = Vec::new();
            match action_compile(&self.plan_run, &action, &registry, &mut problem_list) {
                Ok(mut compiled) => {
                    if let Some(error) = problem_list.iter().find(|one| one.level == "error") {
                        return Err(format!("{}: {}", error.at, error.message));
                    }
                    compiled.order = spec.order;
                    note_list.extend(problem_list.iter().filter(|one| one.message.contains("cannot be read")).map(|one| format!("{}: {}", one.at, one.message)));
                    spec = compiled;
                }
                Err(left_out) => {
                    let said = problem_list.iter().find(|one| one.level == "error").map(|one| one.message.clone()).unwrap_or(left_out.why);
                    return Err(format!("the action cannot run against the databases as they are: {said}"));
                }
            }
        }
        // what is read of each table is there, and read as the database holds it
        let check = |side: &str, logical: &str, read: &[crate::compile::ReadColumn], live: &TableLive| -> std::result::Result<(), String> {
            let missing: Vec<&str> = read.iter().filter(|column| !live.column_by.contains_key(&column.logical)).map(|column| column.logical.as_str()).collect();
            if !missing.is_empty() {
                return Err(format!("the {side} table {logical} has no column {} in the database: the plan describes what the database does not hold", missing.join(", ")));
            }
            for column in read {
                let (kind, is_valid) = &live.column_by[&column.logical];
                if is_lookup_type(kind) != column.is_lookup {
                    return Err(format!(
                        "the {side} column {} of {logical} is {} in the database, and the plan describes it as {}: its rows cannot be read as the plan says",
                        column.logical,
                        kind,
                        if column.is_lookup { "a lookup" } else { "no lookup" }
                    ));
                }
                if !is_valid {
                    return Err(format!("the {side} column {} of {logical} is read (by the key, a filter or a step) and the database says no row answers it", column.logical));
                }
            }
            Ok(())
        };
        let mut read_target = spec.read_target.clone();
        for pair in spec.identify.pair_list() {
            if !read_target.iter().any(|column| column.logical == pair.target) {
                read_target.push(crate::compile::ReadColumn { logical: pair.target.clone(), is_lookup: pair.is_target_lookup, is_name_wanted: false });
            }
        }
        check("source", &spec.source.logical, &spec.read_source, &live_source)?;
        check("target", &spec.target.logical, &read_target, &live_target)?;
        let table_ref = |side: &str, plan: &crate::compile::TableDef, live: &TableLive, note_list: &mut Vec<String>| -> std::result::Result<TableRef, String> {
            if live.entity_set.is_empty() || live.primary_id.is_empty() {
                return Err(format!("the {side} database did not say the set or the id of the table {}", plan.logical));
            }
            if !plan.entity_set.is_empty() && plan.entity_set != live.entity_set {
                note_list.push(format!("the plan says the set of the {side} table {} is {}, the database says {}: read as the database says", plan.logical, plan.entity_set, live.entity_set));
            }
            if plan.primary_id != live.primary_id {
                note_list.push(format!("the plan says the id of the {side} table {} is {}, the database says {}: read as the database says", plan.logical, plan.primary_id, live.primary_id));
            }
            Ok(TableRef { logical: plan.logical.clone(), entity_set: live.entity_set.clone(), primary_id: live.primary_id.clone() })
        };
        let mut table = TableSet { source: table_ref("source", &spec.source, &live_source, &mut note_list)?, target: table_ref("target", &spec.target, &live_target, &mut note_list)?, referred: Default::default() };
        // the tables lookups compared by their records refer to
        for column in spec.column_list.iter().filter(|column| column.is_judged) {
            // the tables the steps of a column compared through them read records of
            for one in &column.record_read {
                let live = ask(if one.side == "source" { source } else { target }, one.side, &one.key)?;
                check(one.side, &one.key, &one.column_list, &live)?;
                table.referred.insert((record_key(&column.id, &one.key), one.side), table_ref(one.side, &one.table, &live, &mut note_list)?);
            }
            let Some(record) = column.lookup.as_ref().and_then(|lookup| lookup.record.as_ref()) else { continue };
            for (side, driver, plan, read) in [("source", source, &record.source_table, &record.source_read), ("target", target, &record.target_table, &record.target_read)] {
                let live = ask(driver, side, &plan.logical)?;
                check(side, &plan.logical, read, &live)?;
                table.referred.insert((column.id.clone(), side), table_ref(side, plan, &live, &mut note_list)?);
            }
        }
        let live = json!({
            "source": { "table": live_source.logical, "entitySet": live_source.entity_set, "primaryId": live_source.primary_id, "columnCount": live_source.column_by.len() },
            "target": { "table": live_target.logical, "entitySet": live_target.entity_set, "primaryId": live_target.primary_id, "columnCount": live_target.column_by.len() },
        });
        Ok((spec, table, note_list, live, [live_source, live_target]))
    }

    /// One row of an action whole (doc/chk_impl_ui.md#a-row-whole; rust-common/check row.rs): its line, and the rows
    /// read again now through the connections of the run (the first account of each side), its two tables held
    /// against the databases as an action run holds them, every column each has there and a row answers. What
    /// cannot be reached is said (readWhy), never an error
    pub fn row_whole(&self, order: usize, row_id: &str) -> Result<Value> {
        let position = order.checked_sub(1).filter(|one| *one < self.spec_list.len()).ok_or_else(|| not_found(format!("the run has no action {order}")))?;
        let spec = &self.spec_list[position];
        if spec.is_count() {
            return Err(invalid(format!("the action {order} counts rows: it has no row of its own")));
        }
        let line = output::row_find(&self.action_dir(order)?.join(ROWS_NAME), row_id)?.ok_or_else(|| not_found(format!("the action {order} has no row {row_id}")))?;
        let plan_column = |table: &crate::compile::TableDef| table.column_list.iter().map(|column| serde_json::to_value(column).unwrap_or(Value::Null)).collect::<Vec<Value>>();
        let not_read = |why: String| {
            let column_by = [column_list_of(&plan_column(&spec.source), &spec.source.primary_id, None), column_list_of(&plan_column(&spec.target), &spec.target.primary_id, None)];
            Ok(row_whole(spec, &column_by, &line, None, &why, ""))
        };
        let stop = Stop::new();
        let mut driver_list: Vec<Driver> = Vec::new();
        for (side, list) in [("source", &self.source), ("target", &self.target)] {
            match Driver::new(Arc::clone(self.option.worker_plan.connection_of(list, side, 1)), stop.clone()) {
                Ok(driver) => driver_list.push(driver),
                Err(error) => return not_read(format!("the {side} database cannot be reached now: {}", error.message)),
            }
        }
        let (spec_live, table, _, _, live) = match self.live_check(position, &driver_list[0], &driver_list[1]) {
            Ok(found) => found,
            Err(why) => return not_read(format!("the tables could not be held against the databases now: {why}")),
        };
        // the columns as the database says them: those it has, and those a row answers
        let read_table = |live: &TableLive| json!({ "columnList": live.column_by.iter().map(|(logical, (kind, is_valid))| json!({ "logical": logical, "type": kind, "isValidForRead": is_valid })).collect::<Vec<_>>() });
        let column_by = [
            column_list_of(&plan_column(&spec_live.source), &spec_live.source.primary_id, Some(&read_table(&live[0]))),
            column_list_of(&plan_column(&spec_live.target), &spec_live.target.primary_id, Some(&read_table(&live[1]))),
        ];
        Ok(row_whole_read_by(&spec_live, &table, &column_by, &line, &driver_list[0], &driver_list[1], &stop))
    }

    fn action_work(self: &Arc<Self>, position: usize, stop: &Stop) -> std::result::Result<(), String> {
        let order = position + 1;
        let dir = self.out_dir.join(&self.state_lock()[position].folder);
        let temp = dir.join(TEMP_DIR);
        std::fs::create_dir_all(&temp).map_err(|error| format!("the folder {} could not be made: {error}", temp.display()))?;
        self.update(position, |one| {
            one.state = "running".into();
            one.phase = "prepare".into();
            one.error = String::new();
            one.is_clean = None;
            one.summary = String::new();
            one.time_end = String::new();
            if one.time_start.is_empty() {
                one.time_start = time_now();
            }
        });
        self.log.add("action-start", json!({ "order": order, "id": self.spec_list[position].id, "name": self.spec_list[position].name }));
        let driver_of = |connection: Arc<Connection>| Driver::new(connection, stop.clone()).map_err(|error| error.message);
        let source = driver_of(Arc::clone(self.option.worker_plan.connection_of(&self.source, "source", 1)))?;
        let target = driver_of(Arc::clone(self.option.worker_plan.connection_of(&self.target, "target", 1)))?;
        let (spec, table, note_list, live, _) = self.live_check(position, &source, &target)?;
        self.update(position, |one| {
            one.note_list = note_list.clone();
            one.live = live.clone();
            one.spec = spec.summary();
        });
        // its batches: those cut before (the action run again), else cut now
        let (row_count, batch_list): (Option<u64>, Vec<Batch>) = if spec.is_count() {
            (None, vec![Batch { index: 0, lo: None, hi: None, row_count: 0, id_list: None }])
        } else {
            match cut_read(&temp, &self.plan_hash, &spec) {
                Some((row_count, batch_list)) => (Some(row_count), batch_list),
                None => {
                    let cut = source_cut(&spec, &source, &table.source, stop).map_err(|error| if error.is_stopped { "stopped".to_string() } else { format!("the batches could not be cut: {}", error.message) })?;
                    cut_write(&temp, &self.run_id, &self.plan_hash, &spec, cut.row_count, &cut.batch_list).map_err(|error| error.message)?;
                    self.log.add("cut", json!({ "order": order, "rowCount": cut.row_count, "batchCount": cut.batch_list.len() }));
                    (Some(cut.row_count), cut.batch_list)
                }
            }
        };
        // what the batch files there already say: a batch done before stays done
        let file_list = batch_file_list(&temp).map_err(|error| error.message)?;
        let mut state_list: Vec<BatchState> = batch_list
            .iter()
            .map(|batch| BatchState {
                index: batch.index,
                lo: batch.lo.clone(),
                hi: batch.hi.clone(),
                row_count: batch.row_count,
                is_set: batch.id_list.is_some(),
                state: "pending".into(),
                attempt: 0,
                worker: 0,
                count: None,
                column_diff: BTreeMap::new(),
                error: String::new(),
                file: String::new(),
                file_hash: String::new(),
                time_start: String::new(),
                time_end: String::new(),
                attempt_list: Vec::new(),
            })
            .collect();
        for file in &file_list {
            let Some(state) = state_list.get_mut(file.batch) else { continue };
            let is_ours = text_at(&file.header, "planHash") == self.plan_hash && text_at(&file.header, "actionHash") == spec.hash;
            let footer = file.footer.clone().unwrap_or(Value::Null);
            state.attempt_list.push(AttemptState {
                attempt: file.attempt,
                worker: file.worker,
                state: if is_ours { file.state().to_string() } else { "other-plan".into() },
                file: format!("{TEMP_DIR}/{}", file.name),
                error: text_at(&footer, "error").to_string(),
                time_start: text_at(&file.header, "timeStart").to_string(),
                time_end: text_at(&footer, "timeEnd").to_string(),
            });
            state.attempt = state.attempt.max(file.attempt);
            if is_ours && file.is_done() && state.state != "done" {
                batch_state_done(state, file, &footer);
            }
        }
        let count_of_tables = state_list.first().filter(|_| spec.is_count()).and_then(|batch| if batch.state == "done" { file_list.iter().find(|file| file.batch == 0 && file.is_done()) } else { None }).and_then(|file| {
            file.footer.as_ref().and_then(|footer| serde_json::from_value::<CountOfTables>(footer["countOfTables"].clone()).ok())
        });
        self.update(position, |one| {
            one.row_count = row_count;
            one.batch_list = state_list.clone();
            one.count_of_tables = count_of_tables.clone();
            one.sum();
        });
        let pending: VecDeque<usize> = state_list.iter().filter(|batch| batch.state != "done").map(|batch| batch.index).collect();
        // for rows found by a key or by an expression: the index of the target, read once
        let mut index = TargetIndex::None;
        if !pending.is_empty() && spec.identify.reads_target() && !spec.is_count() {
            self.update(position, |one| one.phase = "index".into());
            index = target_index_build(&spec, &target, &table.target, stop).map_err(|error| if error.is_stopped { "stopped".to_string() } else { format!("the index of the target could not be read: {}", error.message) })?;
            self.log.add("index", json!({ "order": order, "stat": index.stat() }));
        }
        if let Some(stat) = index.stat() {
            let stat = stat.clone();
            self.update(position, |one| one.key_index = Some(stat));
        }
        self.update(position, |one| one.phase = "batches".into());
        // the batches not done, each by one worker: a worker that is free takes the batch of the lowest
        // place that is ready (a batch that failed is ready again after its wait: 2 s, 4 s, … at most 30 s,
        // and meanwhile the next ones are taken), so the batches are done in their order, as the other
        // tools' engine does them (backend/dmt/run/engine.py)
        let schedule = Schedule::new(pending.iter().copied());
        let tries: Mutex<BTreeMap<usize, u32>> = Mutex::new(BTreeMap::new());
        let worker_count = self.option.worker_count.min(pending.len()).max(1);
        if !pending.is_empty() {
            std::thread::scope(|scope| {
                for worker in 1..=worker_count {
                    let (spec, table, index, batch_list, schedule, tries, temp) = (&spec, &table, &index, &batch_list, &schedule, &tries, &temp);
                    scope.spawn(move || {
                        let (source_of, target_of) = (self.option.worker_plan.connection_of(&self.source, "source", worker), self.option.worker_plan.connection_of(&self.target, "target", worker));
                        let made = Driver::new(Arc::clone(source_of), stop.clone()).and_then(|source| Driver::new(Arc::clone(target_of), stop.clone()).map(|target| (source, target)));
                        let (source, target) = match made {
                            Ok(pair) => pair,
                            Err(error) => {
                                self.log.add("worker-fail", json!({ "order": order, "worker": worker, "error": error.message }));
                                return;
                            }
                        };
                        while let Some(batch_index) = schedule.take(stop) {
                            let attempt = self.batch_begin(position, batch_index, worker);
                            let ended = self.batch_attempt(position, spec, &batch_list[batch_index], attempt, worker, &source, &target, table, index, stop, temp);
                            let tried = {
                                let mut tries = tries.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
                                let tried = tries.entry(batch_index).or_insert(0);
                                *tried += 1;
                                *tried
                            };
                            match ended {
                                Ok(()) => schedule.end(None),
                                Err(BatchError::Stopped) => {
                                    schedule.end(None);
                                    break;
                                }
                                Err(error) => {
                                    let message = match error {
                                        BatchError::Driver(error) => error.message,
                                        BatchError::Other(message) => message,
                                        BatchError::Stopped => String::new(),
                                    };
                                    let is_final = tried >= self.option.retry_max;
                                    self.log.add("batch-fail", json!({ "order": order, "batch": batch_index, "attempt": attempt, "worker": worker, "error": message, "isFinal": is_final }));
                                    self.update(position, |one| {
                                        if let Some(batch) = one.batch_list.get_mut(batch_index) {
                                            batch.state = if is_final { "failed".into() } else { "pending".into() };
                                            batch.error = message.clone();
                                        }
                                    });
                                    // tried again a little later each time, by whichever worker is free then
                                    let wait = Duration::from_secs_f64((2f64 * 2f64.powi(tried as i32 - 1)).min(30.0));
                                    schedule.end(if is_final { None } else { Some((batch_index, wait)) });
                                }
                            }
                        }
                    });
                }
            });
        }
        // how it ended: stopped, some batch failed, or every batch done and merged
        let (done, total, first_error) = {
            let state = self.state_lock();
            let one = &state[position];
            (one.batch_done_count(), one.batch_list.len(), one.batch_list.iter().find(|batch| batch.state == "failed").map(|batch| batch.error.clone()))
        };
        if done < total {
            let is_stopped = stop.is_asked();
            let failed = total - done;
            self.update(position, |one| {
                one.sum();
                one.phase = String::new();
                one.time_end = time_now();
                one.state = if is_stopped { "stopped".into() } else { "failed".into() };
                one.error = if is_stopped { String::new() } else { format!("{failed} of {total} batches did not end: {}", first_error.clone().unwrap_or_else(|| "no worker could work".into())) };
                for batch in one.batch_list.iter_mut().filter(|batch| batch.state == "running" || batch.state == "stopped") {
                    batch.state = "pending".into();
                }
                one.conclude();
            });
            self.log.add("action-end", json!({ "order": order, "state": if is_stopped { "stopped" } else { "failed" }, "batchDone": done, "batchTotal": total }));
            return self.result_write(position).map_err(|error| error.message);
        }
        self.update(position, |one| one.phase = "merge".into());
        let mut rows = None;
        if !spec.is_count() {
            let file_list = batch_file_list(&temp).map_err(|error| error.message)?;
            let chosen: Vec<&BatchFile> = {
                let state = self.state_lock();
                state[position].batch_list.iter().filter_map(|batch| file_list.iter().find(|file| file.batch == batch.index && file.attempt == batch.attempt && file.is_done())).collect()
            };
            if chosen.len() != total {
                return Err(format!("{} of the {total} batch files of the action are not there any more: its rows were not merged", total - chosen.len()));
            }
            let (line_count, hash) = rows_merge(&dir.join(ROWS_NAME), &chosen).map_err(|error| error.message)?;
            let read: u64 = self.state_lock()[position].batch_list.iter().filter_map(|batch| batch.count.as_ref()).map(|count| count.read).sum();
            if line_count != read {
                return Err(format!("the rows merged are {line_count}, the batches read {read}: the result was not written"));
            }
            rows = Some(json!({ "file": ROWS_NAME, "lineCount": line_count, "hash": hash }));
        }
        self.update(position, |one| {
            one.sum();
            one.rows = rows.clone();
            one.phase = String::new();
            one.state = "done".into();
            one.time_end = time_now();
            one.conclude();
        });
        self.result_write(position).map_err(|error| error.message)?;
        let (is_clean, summary) = {
            let state = self.state_lock();
            (state[position].is_clean, state[position].summary.clone())
        };
        self.log.add("action-end", json!({ "order": order, "state": "done", "isClean": is_clean, "summary": summary }));
        Ok(())
    }

    /// a batch taken by a worker: its next attempt
    fn batch_begin(&self, position: usize, batch_index: usize, worker: usize) -> u32 {
        let mut attempt = 1;
        self.update(position, |one| {
            if let Some(batch) = one.batch_list.get_mut(batch_index) {
                batch.attempt += 1;
                batch.worker = worker;
                batch.state = "running".into();
                batch.error = String::new();
                batch.time_start = time_now();
                batch.time_end = String::new();
                attempt = batch.attempt;
            }
        });
        attempt
    }

    /// One attempt of a batch by a worker, written into a batch file of its own as it runs. However
    /// it ends, the file says so in its last line (done, failed with why, stopped)
    #[allow(clippy::too_many_arguments)]
    fn batch_attempt(&self, position: usize, spec: &ActionSpec, batch: &Batch, attempt: u32, worker: usize, source: &Driver, target: &Driver, table: &TableSet, index: &TargetIndex, stop: &Stop, temp: &Path) -> std::result::Result<(), BatchError> {
        let name = batch_file_name(batch.index, attempt, worker);
        let path = temp.join(&name);
        let time_start = time_now();
        let header = json!({
            "format": BATCH_FORMAT, "run": self.run_id, "planHash": self.plan_hash,
            "action": { "order": spec.order, "id": spec.id, "name": spec.name, "kind": spec.kind },
            "actionHash": spec.hash,
            "batch": { "index": batch.index, "lo": batch.lo, "hi": batch.hi, "rowCount": batch.row_count, "isSet": batch.id_list.is_some() },
            "attempt": attempt, "worker": worker, "source": source.name(), "target": target.name(), "timeStart": time_start,
        });
        let mut writer = BatchWriter::create(&path, &header).map_err(|error| BatchError::Other(error.message))?;
        self.log.add("batch-start", json!({ "order": spec.order, "batch": batch.index, "attempt": attempt, "worker": worker }));
        let mut count_of_tables: Option<CountOfTables> = None;
        let ended = if spec.is_count() {
            count_run(spec, source, target, table, stop, &|so_far| {
                let so_far = so_far.clone();
                self.update(position, |one| one.count_of_tables = Some(so_far));
            })
            .map(|found| {
                count_of_tables = Some(found);
                crate::action::BatchResult::default()
            })
        } else {
            let env = BatchEnv {
                source,
                target,
                table,
                index,
                source_page_size: rows_per_request(&source.connection, self.option.page_size, spec.batch_size),
                target_page_size: rows_per_request(&target.connection, self.option.page_size, spec.batch_size),
                stop,
                row_max: None,
            };
            batch_run(spec, batch, &env, &mut |row| {
                writer.row(row).map_err(|error| error.message)?;
                self.row_now.fetch_add(1, Ordering::Relaxed);
                Ok(())
            })
        };
        let time_end = time_now();
        let attempt_said = |state: &str, error: &str| AttemptState { attempt, worker, state: state.into(), file: format!("{TEMP_DIR}/{name}"), error: error.into(), time_start: time_start.clone(), time_end: time_end.clone() };
        match ended {
            Ok(result) => {
                let mut footer = json!({ "end": true, "state": "done", "count": result.count, "columnDiff": result.column_diff, "timeEnd": time_end });
                if let Some(found) = &count_of_tables {
                    footer = json!({ "end": true, "state": "done", "countOfTables": found, "timeEnd": time_end });
                }
                writer.finish(&footer).map_err(|error| BatchError::Other(error.message))?;
                let hash = file_hash(&path).unwrap_or_default();
                self.update(position, |one| {
                    if let Some(found) = &count_of_tables {
                        one.count_of_tables = Some(found.clone());
                    }
                    if let Some(state) = one.batch_list.get_mut(batch.index) {
                        state.state = "done".into();
                        state.count = if spec.is_count() { None } else { Some(result.count.clone()) };
                        state.column_diff = result.column_diff.clone();
                        state.file = format!("{TEMP_DIR}/{name}");
                        state.file_hash = hash.clone();
                        state.time_end = time_end.clone();
                        state.attempt_list.push(attempt_said("done", ""));
                    }
                    one.sum();
                });
                self.log.add("batch-end", json!({ "order": spec.order, "batch": batch.index, "attempt": attempt, "worker": worker, "count": result.count }));
                Ok(())
            }
            Err(error) => {
                let (state, message) = match &error {
                    BatchError::Stopped => ("stopped", String::new()),
                    BatchError::Driver(error) => ("failed", error.message.clone()),
                    BatchError::Other(message) => ("failed", message.clone()),
                };
                // said in the file itself; a file that cannot even take its last line is read as cut off
                let _ = writer.finish(&json!({ "end": true, "state": state, "error": message, "timeEnd": time_end }));
                self.update(position, |one| {
                    if let Some(batch_state) = one.batch_list.get_mut(batch.index) {
                        batch_state.state = if state == "stopped" { "pending".into() } else { "running".into() };
                        batch_state.time_end = time_end.clone();
                        batch_state.attempt_list.push(attempt_said(state, &message));
                    }
                });
                Err(error)
            }
        }
    }

    /// the result of an action written as its file: the truth of what the action found
    fn result_write(&self, position: usize) -> Result<()> {
        let state = self.state_lock()[position].clone();
        let dir = self.out_dir.join(&state.folder);
        let mut result = Map::new();
        result.insert("format".into(), json!(ACTION_FORMAT));
        result.insert("run".into(), json!(self.run_id));
        result.insert("plan".into(), plan_said(&self.plan_run, &self.plan_hash));
        result.insert("action".into(), state.spec.clone());
        result.insert("state".into(), json!(state.state));
        result.insert("isClean".into(), json!(state.is_clean));
        result.insert("summary".into(), json!(state.summary));
        if !state.error.is_empty() {
            result.insert("error".into(), json!(state.error));
        }
        result.insert("timeStart".into(), json!(state.time_start));
        result.insert("timeEnd".into(), json!(state.time_end));
        result.insert("timeWritten".into(), json!(time_now()));
        if let Some(count) = &state.count_of_tables {
            result.insert("countOfTables".into(), json!(count));
        } else {
            result.insert("rowCount".into(), json!(state.row_count));
            result.insert("count".into(), json!(state.count));
            result.insert("columnDiffList".into(), json!(state.column_diff_list));
        }
        if let Some(stat) = &state.key_index {
            result.insert("keyIndex".into(), json!(stat));
        }
        if let Some(rows) = &state.rows {
            result.insert("rows".into(), rows.clone());
        }
        result.insert("live".into(), state.live.clone());
        if !state.note_list.is_empty() {
            result.insert("noteList".into(), json!(state.note_list));
        }
        result.insert("batchList".into(), json!(state.batch_list));
        yaml_write(
            &dir.join(RESULT_NAME),
            &Value::Object(result),
            "The result of one check action (doc/chk_impl_exec_tool_output.md#the-result-of-an-action): what it found,\nwhich plan and action it came from (their hashes), its batches each with its attempts.",
        )
    }
}

fn panic_text(panic: &Box<dyn std::any::Any + Send>) -> String {
    panic.downcast_ref::<&str>().map(|text| text.to_string()).or_else(|| panic.downcast_ref::<String>().cloned()).unwrap_or_else(|| "no words".into())
}

fn batch_state_done(state: &mut BatchState, file: &BatchFile, footer: &Value) {
    state.state = "done".into();
    state.attempt = file.attempt;
    state.worker = file.worker;
    state.count = serde_json::from_value(footer["count"].clone()).ok().filter(|_| footer.get("count").is_some());
    state.column_diff = serde_json::from_value(footer["columnDiff"].clone()).unwrap_or_default();
    state.file = format!("{TEMP_DIR}/{}", file.name);
    state.file_hash = file_hash(&file.path).unwrap_or_default();
    state.time_start = text_at(&file.header, "timeStart").to_string();
    state.time_end = text_at(footer, "timeEnd").to_string();
    state.error = String::new();
}

/// the state of an action as its result says it (a run found in its folder). A result of another
/// plan says nothing: the action is pending
pub fn action_state_of_result(state: &mut ActionState, result: &Value, plan_hash: &str) {
    if text_at(result, "format") != ACTION_FORMAT || text_at(&result["plan"], "hash") != plan_hash || text_at(&result["action"], "hash") != state.hash {
        return;
    }
    state.state = match text_at(result, "state") {
        "done" => "done".into(),
        "failed" => "failed".into(),
        "stopped" => "stopped".into(),
        _ => "pending".into(),
    };
    state.is_clean = result.get("isClean").and_then(Value::as_bool);
    state.summary = text_at(result, "summary").to_string();
    state.error = text_at(result, "error").to_string();
    state.time_start = text_at(result, "timeStart").to_string();
    state.time_end = text_at(result, "timeEnd").to_string();
    state.row_count = result.get("rowCount").and_then(Value::as_u64);
    state.count = serde_json::from_value(result["count"].clone()).unwrap_or_default();
    state.count_of_tables = result.get("countOfTables").and_then(|said| serde_json::from_value(said.clone()).ok());
    state.column_diff_list = list_at(result, "columnDiffList").to_vec();
    state.key_index = result.get("keyIndex").and_then(|said| serde_json::from_value(said.clone()).ok());
    state.rows = result.get("rows").filter(|said| said.is_object()).cloned();
    state.live = result.get("live").cloned().unwrap_or(Value::Null);
    state.note_list = list_at(result, "noteList").iter().filter_map(|one| one.as_str().map(str::to_string)).collect();
    if result["action"].is_object() {
        state.spec = result["action"].clone();
    }
    state.batch_list = list_at(result, "batchList")
        .iter()
        .map(|said| BatchState {
            index: said.get("index").and_then(Value::as_u64).unwrap_or(0) as usize,
            lo: said.get("lo").and_then(Value::as_str).map(str::to_string),
            hi: said.get("hi").and_then(Value::as_str).map(str::to_string),
            row_count: said.get("rowCount").and_then(Value::as_u64).unwrap_or(0),
            is_set: said.get("isSet").and_then(Value::as_bool).unwrap_or(false),
            state: Some(text_at(said, "state")).filter(|state| !state.is_empty()).unwrap_or("pending").to_string(),
            attempt: said.get("attempt").and_then(Value::as_u64).unwrap_or(0) as u32,
            worker: said.get("worker").and_then(Value::as_u64).unwrap_or(0) as usize,
            count: said.get("count").and_then(|count| serde_json::from_value(count.clone()).ok()),
            column_diff: said.get("columnDiff").and_then(|one| serde_json::from_value(one.clone()).ok()).unwrap_or_default(),
            error: text_at(said, "error").to_string(),
            file: text_at(said, "file").to_string(),
            file_hash: text_at(said, "fileHash").to_string(),
            time_start: text_at(said, "timeStart").to_string(),
            time_end: text_at(said, "timeEnd").to_string(),
            attempt_list: list_at(said, "attemptList")
                .iter()
                .map(|one| AttemptState {
                    attempt: one.get("attempt").and_then(Value::as_u64).unwrap_or(0) as u32,
                    worker: one.get("worker").and_then(Value::as_u64).unwrap_or(0) as usize,
                    state: text_at(one, "state").to_string(),
                    file: text_at(one, "file").to_string(),
                    error: text_at(one, "error").to_string(),
                    time_start: text_at(one, "timeStart").to_string(),
                    time_end: text_at(one, "timeEnd").to_string(),
                })
                .collect(),
        })
        .collect();
}

/// who a connection reaches its database as, asked before a run starts
pub fn who_ask(connection: &Arc<Connection>) -> std::result::Result<Value, DriverError> {
    Driver::new(Arc::clone(connection), Stop::new())?.who_am_i()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_free_worker_takes_the_lowest_batch_that_is_ready() {
        let stop = Stop::new();
        let schedule = Schedule::new([0, 1, 2, 3, 4].into_iter());
        assert_eq!((schedule.take(&stop), schedule.take(&stop), schedule.take(&stop)), (Some(0), Some(1), Some(2)));
        // batch 1 failed: it waits, and the next ones go meanwhile
        schedule.end(Some((1, Duration::from_millis(150))));
        assert_eq!(schedule.take(&stop), Some(3));
        // once ready, it comes before the later ones
        std::thread::sleep(Duration::from_millis(200));
        assert_eq!(schedule.take(&stop), Some(1));
        assert_eq!(schedule.take(&stop), Some(4));
        // nothing left: a worker waits while others go, and ends when they end
        for _ in 0..5 {
            schedule.end(None);
        }
        assert_eq!(schedule.take(&stop), None);
    }
}
