//! The actions of a migration plan as steps of the engine (`dmt/mig/mig_exec_handler.py`,
//! doc/dmt_core_mig_plan.md#actions): one step per action, one task per step, so the engine's concurrency is the
//! number of actions at once.
//!
//! ```text
//! preflight-connection   the first connection of a side answers (WhoAmI)
//! preflight-account      every account bound to a side answers, as whom (done again by every run)
//! preflight-table        the tables and columns the plan names are what the database has (read now)
//! preflight-target       how many records a target table holds already
//! manual                 waits until a person says it is done (manual/{action}.json of the run folder)
//! idmap-build            the id map of a table found by key: idmap/{table}.json
//! batch-migrate          the records of one range of ids, a page at a time: read, converted, the target asked
//!                        for the same ids: same | conflict (never overwritten) | created | failed
//! batch-fixup            the columns of phase fixup of the records its batch created, by update
//! batch-associate        the rows of an intersect table, as associations
//! count-compare          the records read against their outcomes
//! ```
//!
//! A batch writes the outcome of every record (outcome/{action}.jsonl) before its checkpoint { lastId, count,
//! outcomeSize }; resumed, it goes on after lastId, and the records of a page done but not checkpointed are found
//! again and keep the outcome they had.

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::io::{Read as _, Seek as _, SeekFrom, Write as _};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};

use dmt_base::value::{Row, list_at, py_str, text_at, text_of, truthy};
use dmt_core::fileio::{json_read, json_write_atomic};
use dmt_core::run::engine::{RunContext, StepHandler, TaskContext, TaskError};
use dmt_driver::webapi::{Driver, TableRef};
use dmt_driver::{DriverError, ReadColumn};
use dmt_etl::compare::value_equal;
use dmt_etl::op::{RowError, step_list_apply};

pub const OUTCOME_LIST: [&str; 4] = ["created", "same", "conflict", "failed"];

pub fn outcome_file(folder: &Path, action_id: &str) -> PathBuf {
    folder.join("outcome").join(format!("{action_id}.jsonl"))
}

pub fn idmap_file(folder: &Path, table_key: &str) -> PathBuf {
    folder.join("idmap").join(format!("{table_key}.json"))
}

pub fn manual_file(folder: &Path, action_id: &str) -> PathBuf {
    folder.join("manual").join(format!("{action_id}.json"))
}

pub fn count_empty() -> Map<String, Value> {
    OUTCOME_LIST.iter().map(|one| (one.to_string(), json!(0))).collect()
}

/// the outcomes an action wrote: every line read that is JSON (the first `size` bytes alone, when said)
pub fn outcome_read(folder: &Path, action_id: &str, size: Option<u64>) -> Vec<Value> {
    let file = outcome_file(folder, action_id);
    let Ok(mut opened) = std::fs::File::open(&file) else { return Vec::new() };
    let mut byte = Vec::new();
    let _ = match size {
        Some(size) => std::io::Read::by_ref(&mut opened).take(size).read_to_end(&mut byte),
        None => opened.read_to_end(&mut byte),
    };
    String::from_utf8_lossy(&byte).split('\n').filter(|line| !line.trim().is_empty()).filter_map(|line| serde_json::from_str::<Value>(line).ok()).collect()
}

/// the outcomes of one action, appended a page at a time; resumed, what was written after the last checkpoint is
/// read (its records keep their outcome when done again) and cut off
struct OutcomeLog {
    file: PathBuf,
    before: HashMap<String, Value>,
    size: u64,
}

impl OutcomeLog {
    fn new(folder: &Path, action_id: &str, size: u64) -> OutcomeLog {
        let file = outcome_file(folder, action_id);
        if let Some(parent) = file.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let mut before = HashMap::new();
        if let Ok(mut opened) = std::fs::OpenOptions::new().read(true).write(true).open(&file) {
            let mut rest = Vec::new();
            if opened.seek(SeekFrom::Start(size)).is_ok() {
                let _ = opened.read_to_end(&mut rest);
            }
            for line in String::from_utf8_lossy(&rest).split('\n') {
                if let Ok(one) = serde_json::from_str::<Value>(line) {
                    if truthy(one.get("id")) {
                        before.insert(py_str(&one["id"]).to_lowercase(), one);
                    }
                }
            }
            let _ = opened.set_len(size);
        }
        OutcomeLog { file, before, size }
    }

    /// a record done again: created by the attempt that died, it is still created
    fn earlier(&self, rid: &str, outcome: Value) -> Value {
        match self.before.get(&rid.to_lowercase()) {
            Some(found) if text_at(found, "outcome") == "created" && text_at(&outcome, "outcome") == "same" => found.clone(),
            _ => outcome,
        }
    }

    fn append(&mut self, outcome_list: &[Value]) -> std::io::Result<()> {
        if outcome_list.is_empty() {
            return Ok(());
        }
        let text: String = outcome_list.iter().map(|one| dmt_base::json_text::json_text(one, None, false) + "\n").collect();
        let mut opened = std::fs::OpenOptions::new().create(true).append(true).open(&self.file)?;
        opened.write_all(text.as_bytes())?;
        opened.flush()?;
        opened.sync_all()?;
        self.size = std::fs::metadata(&self.file)?.len();
        Ok(())
    }
}

/// the target id of what a lookup refers to: the same id, or through the id map of a table found by key
pub struct IdResolver {
    folder: PathBuf,
    idmap_by: Mutex<HashMap<String, Arc<HashMap<String, String>>>>,
}

impl IdResolver {
    pub fn new(folder: &Path) -> IdResolver {
        IdResolver { folder: folder.to_path_buf(), idmap_by: Mutex::new(HashMap::new()) }
    }

    fn idmap(&self, table_key: &str) -> Arc<HashMap<String, String>> {
        let mut by = self.idmap_by.lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(found) = by.get(table_key) {
            return Arc::clone(found);
        }
        let data = json_read(&idmap_file(&self.folder, table_key)).ok().flatten().unwrap_or_else(|| json!({}));
        let map: HashMap<String, String> = data.get("map").and_then(Value::as_object).into_iter().flatten().map(|(key, value)| (key.to_lowercase(), py_str(value))).collect();
        let map = Arc::new(map);
        by.insert(table_key.to_string(), Arc::clone(&map));
        map
    }

    pub fn lookup(&self, lookup: &Value, value: &Value) -> Result<Option<String>, RowError> {
        if value.is_null() || value.as_str() == Some("") {
            return Ok(None);
        }
        if text_at(lookup, "strategy") == "idmap" {
            let table_key = text_at(lookup, "idmap").trim_start_matches("idmap.").to_string();
            if let Some(found) = self.idmap(&table_key).get(&py_str(value).to_lowercase()).filter(|one| !one.is_empty()) {
                return Ok(Some(found.clone()));
            }
            if Some(text_at(lookup, "onMissing")).filter(|one| !one.is_empty()).unwrap_or("fail") == "null" {
                return Ok(None);
            }
            return Err(RowError(format!("{}: no record found by key for {}", text_at(lookup, "table"), py_str(value))));
        }
        Ok(Some(py_str(value).to_lowercase()))
    }
}

pub fn column_value(column: &Value, row: &Row) -> Result<Value, RowError> {
    let value = if truthy(column.get("source")) { row.get(&text_of(&column["source"])).cloned().unwrap_or(Value::Null) } else { Value::Null };
    step_list_apply(value, list_at(column, "stepList"), row)
}

fn phase_of(column: &Value) -> &str {
    Some(text_at(column, "phase")).filter(|one| !one.is_empty()).unwrap_or("main")
}

/// the values and lookups a source record writes in a phase
pub fn values_of(table: &Value, row: &Row, resolver: &IdResolver, phase: &str) -> Result<(Map<String, Value>, Map<String, Value>), RowError> {
    let mut values = Map::new();
    let mut lookups = Map::new();
    for column in list_at(table, "columnList") {
        if phase_of(column) != phase {
            continue;
        }
        let value = column_value(column, row)?;
        let target = text_at(column, "target").to_string();
        if let Some(lookup) = column.get("lookup").filter(|one| truthy(Some(one))) {
            match resolver.lookup(lookup, &value)? {
                Some(found) => {
                    lookups.insert(target, json!({ "table": lookup["table"], "entitySet": lookup["entitySet"], "navigation": lookup["navigation"], "id": found }));
                }
                None => {
                    values.insert(target, Value::Null);
                }
            }
            continue;
        }
        values.insert(target, value);
    }
    Ok((values, lookups))
}

/// the columns where the record in the target differs from what would be written
pub fn diff_of(table: &Value, values: &Map<String, Value>, lookups: &Map<String, Value>, found: &Row, phase: &str) -> Vec<Value> {
    let mut out = Vec::new();
    for column in list_at(table, "columnList") {
        if phase_of(column) != phase {
            continue;
        }
        let name = text_at(column, "target");
        let read = if name == "overriddencreatedon" { "createdon" } else { name };
        let (expected, kind) = if truthy(column.get("lookup")) {
            (lookups.get(name).and_then(|one| one.get("id")).cloned().unwrap_or(Value::Null), "Lookup".to_string())
        } else {
            (values.get(name).cloned().unwrap_or(Value::Null), text_at(column, "type").to_string())
        };
        let actual = found.get(read).cloned().unwrap_or(Value::Null);
        if !value_equal(&expected, &actual, &kind) {
            out.push(json!({ "column": name, "target": actual, "migration": expected }));
        }
    }
    out
}

/// the columns of the target asked for when a record is compared
pub fn read_column_list(table: &Value, phase: &str) -> Vec<ReadColumn> {
    list_at(table, "columnList")
        .iter()
        .filter(|column| phase_of(column) == phase)
        .map(|column| {
            let target = text_at(column, "target");
            ReadColumn { logical: if target == "overriddencreatedon" { "createdon".into() } else { target.to_string() }, is_lookup: truthy(column.get("lookup")), is_name_wanted: false }
        })
        .collect()
}

fn read_of(name_list: &[Value]) -> Vec<ReadColumn> {
    name_list.iter().map(|name| ReadColumn { logical: text_of(name), is_lookup: false, is_name_wanted: false }).collect()
}

pub fn table_ref(table: &Value) -> TableRef {
    TableRef { logical: text_at(table, "logical").to_string(), entity_set: text_at(table, "entitySet").to_string(), primary_id: text_at(table, "primaryId").to_string() }
}

/// the drivers of a side: one connection, or the connections of a pool (each thread working through one of them,
/// given in turn the first time it asks, the same from then on)
pub struct SideDriver {
    pub member_list: Vec<Arc<Driver>>,
    by_thread: Mutex<HashMap<std::thread::ThreadId, usize>>,
    next: AtomicUsize,
    pub worker_count: usize,
}

impl SideDriver {
    pub fn new(member_list: Vec<Arc<Driver>>, worker_count: usize) -> SideDriver {
        SideDriver { member_list, by_thread: Mutex::new(HashMap::new()), next: AtomicUsize::new(0), worker_count }
    }

    pub fn member(&self) -> Arc<Driver> {
        let id = std::thread::current().id();
        let mut by = self.by_thread.lock().unwrap_or_else(|poison| poison.into_inner());
        let place = *by.entry(id).or_insert_with(|| self.next.fetch_add(1, Ordering::SeqCst) % self.member_list.len().max(1));
        Arc::clone(&self.member_list[place])
    }
}

/// what every action of a run reaches: the plan as compiled, the drivers of each side, where its files lie
pub struct MigRun {
    pub plan: Value,
    pub driver_by_side: HashMap<String, SideDriver>,
    pub first_by_side: HashMap<String, Arc<Driver>>,
    pub binding_by_side: Value,
    pub abnormal: Value,
    pub dir: PathBuf,
    pub resolver: IdResolver,
}

impl MigRun {
    fn table_of(&self, key: &str) -> Value {
        self.plan["table"].get(key).cloned().unwrap_or(Value::Null)
    }

    fn driver(&self, side: &str) -> Arc<Driver> {
        self.driver_by_side[side].member()
    }
}

fn driver_failed(error: DriverError) -> TaskError {
    if error.is_stopped { TaskError::Cancelled } else { TaskError::failed("DriverError", error.message) }
}

fn io_failed(error: std::io::Error) -> TaskError {
    TaskError::failed("OSError", error.to_string())
}

/// too many records failing or in conflict in this attempt: the action stops, the execution pauses
fn abnormal_check(run: &MigRun, count: &Map<String, Value>) -> Result<(), TaskError> {
    let mut abnormal = run.plan["option"].get("abnormal").and_then(Value::as_object).cloned().unwrap_or_default();
    abnormal.extend(run.abnormal.as_object().cloned().unwrap_or_default());
    let number = |key: &str| count.get(key).and_then(Value::as_f64).unwrap_or(0.0);
    let total: f64 = OUTCOME_LIST.iter().map(|key| number(key)).sum();
    let min_count = abnormal.get("minCount").filter(|one| truthy(Some(one))).and_then(Value::as_f64).unwrap_or(50.0);
    if total < min_count {
        return Ok(());
    }
    let rate = |key: &str| abnormal.get(key).and_then(Value::as_f64).unwrap_or(1.0);
    let percent = |value: f64| format!("{:.0}%", value * 100.0);
    if number("failed") / total > rate("failRate") {
        return Err(TaskError::Fatal(format!("abnormal: {} of {total} records failed (more than {})", number("failed") as i64, percent(rate("failRate")))));
    }
    if number("conflict") / total > rate("conflictRate") {
        return Err(TaskError::Fatal(format!("abnormal: {} of {total} records in conflict (more than {})", number("conflict") as i64, percent(rate("conflictRate")))));
    }
    Ok(())
}

fn count_add(count: &mut Map<String, Value>, outcome: &str) {
    let now = count.get(outcome).and_then(Value::as_i64).unwrap_or(0);
    count.insert(outcome.to_string(), json!(now + 1));
}

fn count_from(checkpoint: &Value) -> Map<String, Value> {
    let mut count = count_empty();
    count.extend(checkpoint.get("count").and_then(Value::as_object).cloned().unwrap_or_default());
    count
}

fn count_total(count: &Map<String, Value>) -> i64 {
    count.values().filter_map(Value::as_i64).sum()
}

/// the kinds of action, each one task
pub struct ActionHandler {
    pub kind: &'static str,
    pub run: Arc<MigRun>,
}

impl StepHandler for ActionHandler {
    fn task_list(&self, _step: &Value, _ctx: &RunContext) -> Result<Vec<Value>, String> {
        Ok(vec![json!({ "id": "run" })])
    }

    fn step_finish(&self, _step: &Value, _ctx: &RunContext, result_by_task: &Map<String, Value>) -> Value {
        result_by_task.values().next().filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}))
    }

    fn task_run(&self, step: &Value, _task: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
        let run = &self.run;
        let param = &step["param"];
        match self.kind {
            "preflight-connection" => preflight_connection(run, param),
            "preflight-account" => preflight_account(run, param, ctx),
            "preflight-table" => preflight_table(run, param),
            "preflight-target" => preflight_target(run, param),
            "manual" => manual_wait(run, step, ctx),
            "idmap-build" => idmap_build(run, param, ctx),
            "batch-migrate" => batch_migrate(run, step, ctx),
            "batch-fixup" => batch_fixup(run, step, ctx),
            "batch-associate" => batch_associate(run, step, ctx),
            _ => count_compare(run, param, ctx),
        }
    }
}

pub const KIND_LIST: [&str; 10] = ["preflight-connection", "preflight-account", "preflight-table", "preflight-target", "manual", "idmap-build", "batch-migrate", "batch-fixup", "batch-associate", "count-compare"];

// ---------- the preflight: what is true of the databases before anything is written

fn preflight_connection(run: &MigRun, param: &Value) -> Result<Value, TaskError> {
    let side = text_at(param, "side");
    let who = run.first_by_side[side].who_am_i().map_err(|error| if error.is_stopped { TaskError::Cancelled } else { TaskError::Fatal(format!("the {side} does not answer: {}", error.message)) })?;
    let user = [who.get("userId"), who.get("UserId")].into_iter().flatten().find(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null);
    Ok(json!({ "side": side, "user": user, "version": who.get("version") }))
}

fn preflight_account(run: &MigRun, param: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let side = text_at(param, "side");
    let mut account_list = Vec::new();
    for member in &run.driver_by_side[side].member_list {
        ctx.cancel_check()?;
        let config = &member.connection.config;
        let mut one = json!({ "connection": config.key, "name": if config.name.is_empty() { config.key.clone() } else { config.name.clone() } });
        match member.who_am_i() {
            Ok(who) => {
                one["ok"] = json!(true);
                let user = [who.get("userId"), who.get("UserId")].into_iter().flatten().find(|value| truthy(Some(value))).map(py_str).unwrap_or_default();
                one["user"] = json!(user);
            }
            Err(error) if error.is_stopped => return Err(TaskError::Cancelled),
            Err(error) => {
                one["ok"] = json!(false);
                one["error"] = json!(error.message);
            }
        }
        account_list.push(one);
    }
    let failed: Vec<String> = account_list.iter().filter(|one| one["ok"] != json!(true)).map(|one| text_of(&one["name"])).collect();
    if !failed.is_empty() {
        return Err(TaskError::Fatal(format!("accounts of the {side} do not answer: {}", failed.join(", "))));
    }
    let mut seen: Vec<(String, String)> = Vec::new();
    let mut twice = Vec::new();
    for one in &account_list {
        let user = text_at(one, "user").to_string();
        let name = text_at(one, "name").to_string();
        if !user.is_empty() {
            if let Some((_, first)) = seen.iter().find(|(each, _)| *each == user) {
                twice.push(format!("{first} and {name}"));
            }
        }
        if !seen.iter().any(|(each, _)| *each == user) {
            seen.push((user, name));
        }
    }
    Ok(json!({ "side": side, "accountList": account_list, "binding": run.binding_by_side.get(side), "sameUserList": twice }))
}

fn preflight_table(run: &MigRun, param: &Value) -> Result<Value, TaskError> {
    let side = text_at(param, "side");
    let wanted: Vec<String> = list_at(param, "tableList").iter().map(text_of).collect();
    let schema = run.first_by_side[side]
        .schema_read(if wanted.is_empty() { None } else { Some(&wanted) }, &mut |_| {})
        .map_err(|error| if error.is_stopped { TaskError::Cancelled } else { TaskError::Fatal(format!("the schema of the {side} could not be read: {}", error.message)) })?;
    let index = dmt_core::schema::SchemaIndex::new(&schema);
    let mut problem: Vec<String> = Vec::new();
    for table in run.plan["table"].as_object().into_iter().flat_map(|by| by.values()) {
        let reference = &table[side];
        let logical = text_at(reference, "logical");
        let Some(found) = index.table(logical) else {
            problem.push(format!("the table {logical} is gone"));
            continue;
        };
        for key in ["entitySet", "primaryId"] {
            if truthy(reference.get(key)) && found.get(key) != reference.get(key) {
                problem.push(format!("{logical}: {key} is {}, the plan says {}", py_str(found.get(key).unwrap_or(&Value::Null)), py_str(&reference[key])));
            }
        }
        for column in list_at(table, "columnList") {
            let name = if side == "source" {
                column.get("source").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
            } else if text_at(column, "target") == "overriddencreatedon" {
                "createdon".to_string()
            } else {
                text_at(column, "target").to_string()
            };
            if !name.is_empty() && index.column(logical, &name).is_none() {
                problem.push(format!("{logical}.{name} is gone"));
            } else if side == "target" && truthy(column.get("lookup")) {
                let tcol = index.column(logical, &name).cloned().unwrap_or_else(|| json!({}));
                let navigation = tcol.get("navigationByTarget").and_then(|by| by.get(text_at(&column["lookup"], "table"))).filter(|one| truthy(Some(one))).or(tcol.get("navigation")).filter(|one| truthy(Some(one))).cloned();
                if let Some(navigation) = navigation {
                    if navigation != column["lookup"]["navigation"] {
                        problem.push(format!("{logical}.{name}: its navigation is {}, the plan says {}", py_str(&navigation), py_str(&column["lookup"]["navigation"])));
                    }
                }
            }
        }
    }
    if !problem.is_empty() {
        return Err(TaskError::Fatal(format!(
            "the tables of the {side} are not as the plan says: {} — change the tables of the plan (copy them again from the database as read, a new version), then make a new execution",
            problem.iter().take(12).cloned().collect::<Vec<_>>().join("; ")
        )));
    }
    Ok(json!({ "side": side, "tableCount": wanted.len() }))
}

fn preflight_target(run: &MigRun, param: &Value) -> Result<Value, TaskError> {
    let table = run.table_of(text_at(param, "table"));
    let count = run.first_by_side["target"]
        .count(&table_ref(&table["target"]))
        .map_err(|error| if error.is_stopped { TaskError::Cancelled } else { TaskError::Fatal(format!("{} could not be counted: {}", text_at(&table["target"], "logical"), error.message)) })?;
    Ok(json!({ "table": table["key"], "count": count }))
}

fn manual_wait(run: &MigRun, step: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let file = manual_file(&run.dir, text_at(step, "id"));
    loop {
        if file.is_file() {
            let mut out = json_read(&file).ok().flatten().filter(Value::is_object).unwrap_or_else(|| json!({}));
            out["isManual"] = json!(true);
            return Ok(out);
        }
        ctx.cancel_check()?;
        std::thread::sleep(std::time::Duration::from_millis(500));
    }
}

// ---------- the records

fn idmap_build(run: &MigRun, param: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let table = run.table_of(text_at(param, "table"));
    let (target, source) = (run.driver("target"), run.driver("source"));
    let match_list = list_at(&table, "matchColumnList").to_vec();
    let target_ref = table_ref(&table["target"]);
    let source_ref = table_ref(&table["source"]);
    let target_read: Vec<ReadColumn> = match_list.iter().map(|one| ReadColumn { logical: text_at(one, "target").to_string(), is_lookup: false, is_name_wanted: false }).collect();
    let mut key_by_target: Vec<(Vec<String>, String)> = Vec::new();
    let mut key_index: HashMap<Vec<String>, usize> = HashMap::new();
    let mut twice: Vec<Value> = Vec::new();
    let mut after: Option<String> = None;
    let key_text = |value: Option<&Value>| value.filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default().trim().to_lowercase();
    loop {
        ctx.cancel_check()?;
        let page = target.row_page(&target_ref, &target_read, after.as_deref(), 5000, None, None).map_err(driver_failed)?;
        for row in &page {
            let key: Vec<String> = match_list.iter().map(|one| key_text(row.get(text_at(one, "target")))).collect();
            let rid = py_str(row.get(&target_ref.primary_id).unwrap_or(&Value::Null)).to_lowercase();
            if !key.iter().all(|one| !one.is_empty()) {
                continue;
            }
            if key_index.contains_key(&key) {
                twice.push(json!(key));
            } else {
                key_index.insert(key.clone(), key_by_target.len());
                key_by_target.push((key, rid));
            }
        }
        if page.len() < 5000 {
            break;
        }
        after = page.last().and_then(|row| row.get(&target_ref.primary_id)).map(py_str);
    }
    let mut out = Map::new();
    let mut missing: Vec<Value> = Vec::new();
    let source_read: Vec<ReadColumn> = match_list.iter().map(|one| ReadColumn { logical: text_at(one, "source").to_string(), is_lookup: false, is_name_wanted: false }).collect();
    let mut after: Option<String> = None;
    loop {
        ctx.cancel_check()?;
        let page = source.row_page(&source_ref, &source_read, after.as_deref(), 5000, None, None).map_err(driver_failed)?;
        for row in &page {
            let rid = py_str(row.get(&source_ref.primary_id).unwrap_or(&Value::Null)).to_lowercase();
            let mut key: Vec<String> = Vec::new();
            let mut is_broken = false;
            for one in &match_list {
                match step_list_apply(row.get(text_at(one, "source")).cloned().unwrap_or(Value::Null), list_at(one, "stepList"), row) {
                    Ok(value) => key.push(key_text(Some(&value))),
                    Err(_) => {
                        is_broken = true;
                        break;
                    }
                }
            }
            let found = if !is_broken && !key.is_empty() && key.iter().all(|one| !one.is_empty()) { key_index.get(&key).map(|place| key_by_target[*place].1.clone()) } else { None };
            match found {
                Some(found) => {
                    out.insert(rid, json!(found));
                }
                None => missing.push(json!(rid)),
            }
        }
        if page.len() < 5000 {
            break;
        }
        after = page.last().and_then(|row| row.get(&source_ref.primary_id)).map(py_str);
    }
    let found_count = out.len();
    let (missing_count, twice_count) = (missing.len(), twice.len());
    json_write_atomic(&idmap_file(&run.dir, text_at(&table, "key")), &json!({ "map": out, "missing": missing, "twice": twice })).map_err(|error| TaskError::failed("OSError", error.message))?;
    Ok(json!({ "table": table["key"], "found": found_count, "missing": missing_count, "twice": twice_count }))
}

fn row_id(row: &Row, primary: &str) -> String {
    py_str(row.get(primary).unwrap_or(&Value::Null)).to_lowercase()
}

fn batch_migrate(run: &MigRun, step: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let param = &step["param"];
    let table = run.table_of(text_at(param, "table"));
    let bound = &param["range"];
    let (source, target) = (run.driver("source"), run.driver("target"));
    let checkpoint = ctx.checkpoint_last.lock().unwrap_or_else(|poison| poison.into_inner()).clone();
    let mut last_id: Option<String> = checkpoint.get("lastId").filter(|one| truthy(Some(one))).map(py_str);
    let mut count = count_from(&checkpoint);
    let mut page_count = checkpoint.get("pageCount").and_then(Value::as_i64).unwrap_or(0);
    let mut log = OutcomeLog::new(&run.dir, text_at(step, "id"), checkpoint.get("outcomeSize").and_then(Value::as_u64).unwrap_or(0));
    let mut attempt = count_empty();
    let page_size = run.plan["option"].get("pageSize").filter(|one| truthy(Some(one))).and_then(Value::as_u64).unwrap_or(500) as usize;
    let read = read_of(list_at(&table, "readColumnList"));
    let compare = read_column_list(&table, "main");
    let (source_ref, target_ref) = (table_ref(&table["source"]), table_ref(&table["target"]));
    let is_by_key = text_at(&table, "match") == "key";
    let lo = bound.get("lo").filter(|one| truthy(Some(one))).map(py_str);
    let hi = bound.get("hi").filter(|one| truthy(Some(one))).map(py_str);
    loop {
        ctx.cancel_check()?;
        let rows = source.row_page(&source_ref, &read, last_id.as_deref(), page_size, lo.as_deref(), hi.as_deref()).map_err(driver_failed)?;
        if rows.is_empty() {
            break;
        }
        let mut outcome_list: Vec<Value> = Vec::new();
        let mut pending: Vec<(&Row, String, Map<String, Value>, Map<String, Value>)> = Vec::new();
        for row in &rows {
            let rid = row_id(row, &source_ref.primary_id);
            match values_of(&table, row, &run.resolver, "main") {
                Ok((values, lookups)) => pending.push((row, rid, values, lookups)),
                Err(error) => outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": error.0 })),
            }
        }
        // the target asked for the same records: by id, or by key for a table found by key
        let mut found_by: HashMap<String, Row> = HashMap::new();
        let mut target_id_of: HashMap<String, String> = HashMap::new();
        if is_by_key {
            for (row, rid, _, _) in &pending {
                let mut where_said: Vec<(String, Value)> = Vec::new();
                let mut is_broken = false;
                for one in list_at(&table, "matchColumnList") {
                    match step_list_apply(row.get(text_at(one, "source")).cloned().unwrap_or(Value::Null), list_at(one, "stepList"), row) {
                        Ok(value) => where_said.push((text_at(one, "target").to_string(), value)),
                        Err(error) => return Err(TaskError::failed("RowError", error.0)),
                    }
                }
                if where_said.iter().any(|(_, value)| value.is_null() || value.as_str() == Some("")) {
                    is_broken = true;
                }
                let found = if is_broken { Vec::new() } else { target.row_find(&target_ref, &where_said, &compare).map_err(driver_failed)? };
                if let Some(first) = found.into_iter().next() {
                    let tid = row_id(&first, &target_ref.primary_id);
                    target_id_of.insert(rid.clone(), tid.clone());
                    found_by.insert(tid, first);
                }
            }
        } else if !pending.is_empty() {
            let id_list: Vec<String> = pending.iter().map(|one| one.1.clone()).collect();
            found_by = target.row_get_many(&target_ref, &id_list, &compare).map_err(driver_failed)?;
        }
        let mut op_list = Vec::new();
        let mut op_of = Vec::new();
        for (_, rid, values, lookups) in &pending {
            let tid = target_id_of.get(rid).cloned().unwrap_or_else(|| rid.clone());
            if let Some(found) = found_by.get(&tid) {
                let diff = diff_of(&table, values, lookups, found, "main");
                let outcome = if diff.is_empty() { json!({ "id": rid, "outcome": "same", "targetId": tid }) } else { json!({ "id": rid, "outcome": "conflict", "targetId": tid, "diff": diff }) };
                outcome_list.push(log.earlier(rid, outcome));
                continue;
            }
            op_list.push(json!({ "op": "create", "table": table["target"], "id": rid, "values": values, "lookups": lookups }));
            op_of.push(rid.clone());
        }
        let mut transient: Vec<String> = Vec::new();
        if !op_list.is_empty() {
            for (rid, result) in op_of.iter().zip(target.write(&op_list)) {
                if result["ok"] == json!(true) && truthy(result.get("isExisting")) {
                    outcome_list.push(log.earlier(rid, json!({ "id": rid, "outcome": "same", "targetId": rid, "note": "made meanwhile" })));
                } else if result["ok"] == json!(true) {
                    let id = result.get("id").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_else(|| rid.clone()).to_lowercase();
                    outcome_list.push(json!({ "id": rid, "outcome": "created", "targetId": id }));
                } else if truthy(result.get("isTransient")) {
                    transient.push(py_str(result.get("error").unwrap_or(&Value::Null)));
                } else {
                    let reason = result.get("error").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("refused"));
                    outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": reason, "code": result.get("code") }));
                }
            }
        }
        log.append(&outcome_list).map_err(io_failed)?;
        if let Some(first) = transient.first() {
            // what was written is logged (beyond the checkpoint): the page is done again by the retry, and the
            // records created now keep their outcome
            return Err(TaskError::failed("RuntimeError", format!("the target refused {} records for a reason that passes: {first}", transient.len())));
        }
        for one in &outcome_list {
            count_add(&mut count, text_at(one, "outcome"));
            count_add(&mut attempt, text_at(one, "outcome"));
        }
        last_id = rows.last().and_then(|row| row.get(&source_ref.primary_id)).map(py_str);
        page_count += 1;
        ctx.checkpoint(json!({ "lastId": last_id, "count": count, "pageCount": page_count, "outcomeSize": log.size }));
        abnormal_check(run, &attempt)?;
        if rows.len() < page_size {
            break;
        }
    }
    let total = count_total(&count);
    Ok(json!({ "table": table["key"], "range": bound["index"], "count": count, "pageCount": page_count, "total": total }))
}

fn batch_fixup(run: &MigRun, step: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let param = &step["param"];
    let table = run.table_of(text_at(param, "table"));
    let index = param["range"]["index"].clone();
    let created: Vec<String> = outcome_read(&run.dir, &format!("migrate.{}.{}", text_at(&table, "key"), py_str(&index)), None)
        .iter()
        .filter(|one| text_at(one, "outcome") == "created")
        .map(|one| py_str(&one["id"]))
        .collect();
    let (source, target) = (run.driver("source"), run.driver("target"));
    let checkpoint = ctx.checkpoint_last.lock().unwrap_or_else(|poison| poison.into_inner()).clone();
    let mut done = checkpoint.get("done").and_then(Value::as_u64).unwrap_or(0) as usize;
    let mut count = count_from(&checkpoint);
    let mut log = OutcomeLog::new(&run.dir, text_at(step, "id"), checkpoint.get("outcomeSize").and_then(Value::as_u64).unwrap_or(0));
    let read = read_of(list_at(&table, "readColumnList"));
    let compare = read_column_list(&table, "fixup");
    let page = run.plan["option"].get("pageSize").filter(|one| truthy(Some(one))).and_then(Value::as_u64).unwrap_or(500) as usize;
    let (source_ref, target_ref) = (table_ref(&table["source"]), table_ref(&table["target"]));
    while done < created.len() {
        ctx.cancel_check()?;
        let id_list: Vec<String> = created[done..(done + page).min(created.len())].to_vec();
        let rows = source.row_get_many(&source_ref, &id_list, &read).map_err(driver_failed)?;
        let found_by = target.row_get_many(&target_ref, &id_list, &compare).map_err(driver_failed)?;
        let mut outcome_list = Vec::new();
        let mut op_list = Vec::new();
        let mut op_of = Vec::new();
        for rid in &id_list {
            let Some(row) = rows.get(rid).filter(|one| !one.is_empty()) else {
                outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": "gone from the source" }));
                continue;
            };
            let (values, lookups) = match values_of(&table, row, &run.resolver, "fixup") {
                Ok(found) => found,
                Err(error) => {
                    outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": error.0 }));
                    continue;
                }
            };
            if diff_of(&table, &values, &lookups, found_by.get(rid).unwrap_or(&Row::new()), "fixup").is_empty() {
                outcome_list.push(log.earlier(rid, json!({ "id": rid, "outcome": "same" })));
                continue;
            }
            // the record was created by this execution: its own columns are set, nothing of anyone else
            op_list.push(json!({ "op": "update", "table": table["target"], "id": rid, "values": values, "lookups": lookups }));
            op_of.push(rid.clone());
        }
        let result_list = if op_list.is_empty() { Vec::new() } else { target.write(&op_list) };
        for (rid, result) in op_of.iter().zip(result_list) {
            if result["ok"] == json!(true) {
                outcome_list.push(json!({ "id": rid, "outcome": "created" }));
            } else {
                outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": result.get("error") }));
            }
        }
        log.append(&outcome_list).map_err(io_failed)?;
        for one in &outcome_list {
            count_add(&mut count, text_at(one, "outcome"));
        }
        done += id_list.len();
        ctx.checkpoint(json!({ "done": done, "count": count, "outcomeSize": log.size }));
    }
    let total = count_total(&count);
    Ok(json!({ "table": table["key"], "range": index, "count": count, "total": total }))
}

fn batch_associate(run: &MigRun, step: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let param = &step["param"];
    let table = run.table_of(text_at(param, "table"));
    let rel = table["relationship"].clone();
    let bound = &param["range"];
    let (source, target) = (run.driver("source"), run.driver("target"));
    let checkpoint = ctx.checkpoint_last.lock().unwrap_or_else(|poison| poison.into_inner()).clone();
    let mut last_id: Option<String> = checkpoint.get("lastId").filter(|one| truthy(Some(one))).map(py_str);
    let mut count = count_from(&checkpoint);
    let mut log = OutcomeLog::new(&run.dir, text_at(step, "id"), checkpoint.get("outcomeSize").and_then(Value::as_u64).unwrap_or(0));
    let page = run.plan["option"].get("pageSize").filter(|one| truthy(Some(one))).and_then(Value::as_u64).unwrap_or(500) as usize;
    let read = read_of(list_at(&table, "readColumnList"));
    let (source_ref, target_ref) = (table_ref(&table["source"]), table_ref(&table["target"]));
    let lo = bound.get("lo").filter(|one| truthy(Some(one))).map(py_str);
    let hi = bound.get("hi").filter(|one| truthy(Some(one))).map(py_str);
    let (column1, column2) = (text_at(&rel, "column1").to_string(), text_at(&rel, "column2").to_string());
    loop {
        ctx.cancel_check()?;
        let rows = source.row_page(&source_ref, &read, last_id.as_deref(), page, lo.as_deref(), hi.as_deref()).map_err(driver_failed)?;
        if rows.is_empty() {
            break;
        }
        let mut outcome_list = Vec::new();
        let mut op_list = Vec::new();
        let mut op_of = Vec::new();
        for row in &rows {
            let rid = row_id(row, &source_ref.primary_id);
            let mut id_by: HashMap<String, Option<String>> = HashMap::new();
            let mut failed: Option<String> = None;
            for column in list_at(&table, "columnList") {
                if let Some(lookup) = column.get("lookup").filter(|one| truthy(Some(one))) {
                    match column_value(column, row).and_then(|value| run.resolver.lookup(lookup, &value)) {
                        Ok(found) => {
                            id_by.insert(text_at(column, "target").to_string(), found);
                        }
                        Err(error) => {
                            failed = Some(error.0);
                            break;
                        }
                    }
                }
            }
            let (id1, id2) = (id_by.get(&column1).cloned().flatten(), id_by.get(&column2).cloned().flatten());
            if failed.is_none() && (id1.is_none() || id2.is_none()) {
                let said = |one: &Option<String>| one.clone().unwrap_or_else(|| "None".into());
                failed = Some(format!("an association needs both ids: {column1}={}, {column2}={}", said(&id1), said(&id2)));
            }
            if let Some(reason) = failed {
                outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": reason }));
                continue;
            }
            let (id1, id2) = (id1.unwrap_or_default(), id2.unwrap_or_default());
            let found = target
                .row_find(&target_ref, &[(column1.clone(), json!(id1)), (column2.clone(), json!(id2))], &[ReadColumn { logical: column1.clone(), is_lookup: false, is_name_wanted: false }])
                .map_err(driver_failed)?;
            if !found.is_empty() {
                outcome_list.push(log.earlier(&rid, json!({ "id": rid, "outcome": "same" })));
                continue;
            }
            op_list.push(json!({ "op": "associate", "table": rel["table1"], "id": id1, "navigation": rel["navigation1"], "target": rel["table2"], "targetId": id2 }));
            op_of.push(rid);
        }
        let result_list = if op_list.is_empty() { Vec::new() } else { target.write(&op_list) };
        for (rid, result) in op_of.iter().zip(result_list) {
            if result["ok"] == json!(true) {
                let outcome = if truthy(result.get("isExisting")) { "same" } else { "created" };
                outcome_list.push(log.earlier(rid, json!({ "id": rid, "outcome": outcome })));
            } else {
                outcome_list.push(json!({ "id": rid, "outcome": "failed", "reason": result.get("error") }));
            }
        }
        log.append(&outcome_list).map_err(io_failed)?;
        for one in &outcome_list {
            count_add(&mut count, text_at(one, "outcome"));
        }
        last_id = rows.last().and_then(|row| row.get(&source_ref.primary_id)).map(py_str);
        ctx.checkpoint(json!({ "lastId": last_id, "count": count, "outcomeSize": log.size }));
        if rows.len() < page {
            break;
        }
    }
    let total = count_total(&count);
    Ok(json!({ "table": table["key"], "range": bound["index"], "count": count, "total": total }))
}

fn count_compare(run: &MigRun, param: &Value, ctx: &TaskContext) -> Result<Value, TaskError> {
    let table = run.table_of(text_at(param, "table"));
    let mut state = dmt_core::run::instance::Instance::new(&ctx.run.dir).state();
    let prefix = format!("{}.{}.", if text_at(&table, "match") == "pair" { "associate" } else { "migrate" }, text_at(&table, "key"));
    let mut count = count_empty();
    let step_id_list: Vec<String> = state.step_by_id.keys().filter(|one| one.starts_with(&prefix)).cloned().collect();
    for step_id in step_id_list {
        for one in state.task_list_of(&step_id) {
            for (key, value) in one.get("result").and_then(|result| result.get("count")).and_then(Value::as_object).into_iter().flatten() {
                let now = count.get(key).and_then(Value::as_i64).unwrap_or(0);
                count.insert(key.clone(), json!(now + value.as_i64().unwrap_or(0)));
            }
        }
    }
    let read = run
        .driver("source")
        .count(&table_ref(&table["source"]))
        .map_err(|error| if error.is_stopped { TaskError::Cancelled } else { TaskError::Fatal(format!("{} could not be counted: {}", text_at(&table["source"], "logical"), error.message)) })?;
    let accounted = count_total(&count);
    Ok(json!({ "table": table["key"], "sourceCount": read, "accounted": accounted, "count": count, "isBalanced": accounted == read, "missing": (read - accounted).max(0) }))
}
