//! The apis of the tool (doc/chk_impl_exec_tool.md#the-apis): every capability by a name, taking
//! one value and answering `{ code, message, data }`. The window calls them through one command of
//! its own, the command line through `chkexec call` and `chkexec serve`: a transport adds no logic.
//!
//! What the tool holds while its window is open is here, in memory alone: the plan file read, the
//! plan chosen and compiled, the connections with the secrets typed for them, the run going. Nothing
//! of it is written anywhere but into an output folder a person chose (and no secret ever).
//!
//! **A config folder found at launch fixes the setup** (`config_load`, src/config.rs,
//! doc/chk_impl_exec_tool.md#the-config-folder): the plan and the connections it names are set up
//! through the apis below, then every api changing them is refused, saying the folder; each run is
//! written into a new folder of it named by its time. A secret, a sign-in and a test stay a person's.
//!
//! ```text
//! app/info                       format/list (the lists of the input format as this tool reads it)
//! plan/open { path }             plan/choose { kind, id, version? }      plan/close
//! connection/add { side, path | carried }      connection/remove { id }
//! connection/secret/set { id, secret }         connection/test { id }
//! connection/option/set { id, workerPerConnection?, rowsPerRequest? }   (auto | a number)
//! connection/signin/start { id }               connection/signin/poll { id, deviceCode }
//! setup/get                      output/check { path }
//! run/start { outDir, workerCount? }           run/state            run/close
//! run/action/start { order? }    run/action/stop
//! run/rows { order, outcomeList?, offset?, limit? }
//! examine/open { path }          examine/rows { order, … }          examine/close
//! export { from: run | examine, format: xlsx | json, path, language? }
//! pack/check { path }            a pack held against its lock: { isLocked, packHash, isIntact?, … }
//! config/state                   the config folder found at launch, what it fixes, what is wrong with it (null: none)
//! demo/start   demo/leave   demo/state   demo/clean   demo/config-sample { path } (feature demo: src/demo/)
//! ```

use serde_json::{Value, json};
use std::cell::Cell;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};

use crate::compile::{Compiled, Registry, plan_compile, registry_build};
use crate::config::{ConnectionSaid, Found, Problem};
use crate::driver::auth::Connection;
use crate::driver::connection::{ConnectionConfig, SecretMap, connection_file_open, connection_of_resource, text_without_secret};
use crate::engine::{Run, RunOption, RunSetup, WORKER_COUNT_MAX, who_ask};
use crate::error::{CODE_OK, Error, Result, conflict, external, invalid, not_found, refused};
use crate::examine::folder_examine;
use crate::export::export;
use crate::output::{self, ROWS_NAME, RowsIndex, TOOL_NAME, TOOL_VERSION, folder_state, id_new, rows_index_build, rows_page};
use crate::plan::{PlanFile, plan_file_read, plan_hash, plan_run_build};
use crate::throughput::WorkerPlan;
use crate::value::{list_at, text_at};

struct Chosen {
    kind: String,
    id: String,
    plan_run: Value,
    plan_hash: String,
    compiled: Compiled,
    registry: Registry,
    note_list: Vec<String>,
}

struct Slot {
    id: String,
    side: String,
    connection: Arc<Connection>,
    /// who it reaches its database as, once asked
    who: Option<Value>,
    error: String,
}

#[derive(Default)]
struct Inner {
    plan_file: Option<PlanFile>,
    chosen: Option<Chosen>,
    slot_list: Vec<Slot>,
    run: Option<Arc<Run>>,
    examined: Option<PathBuf>,
    rows_index: HashMap<PathBuf, RowsIndex>,
    /// the config folder found at launch: the setup fixed by it (none: the tool as ever)
    config: Option<Found>,
}

thread_local! {
    /// while the demonstration a config folder names sets the setup up (demo/start, by the apis by their
    /// names, on this thread): the changes the config folder fixes are let through for it alone
    static SETUP_BY_CONFIG: Cell<bool> = const { Cell::new(false) };
}

/// the setup let be set up by what a config folder names, for as long as it is held (this thread alone)
struct SetupByConfig(bool);

impl SetupByConfig {
    fn open() -> SetupByConfig {
        SetupByConfig(SETUP_BY_CONFIG.with(|open| open.replace(true)))
    }
}

impl Drop for SetupByConfig {
    fn drop(&mut self) {
        SETUP_BY_CONFIG.with(|open| open.set(self.0));
    }
}

#[derive(Default)]
pub struct Api {
    inner: Mutex<Inner>,
}

fn param_text<'a>(param: &'a Value, key: &str) -> &'a str {
    param.get(key).and_then(Value::as_str).unwrap_or("").trim()
}

fn param_need<'a>(param: &'a Value, key: &str) -> Result<&'a str> {
    Some(param_text(param, key)).filter(|said| !said.is_empty()).ok_or_else(|| invalid(format!("{key} is not said")))
}

// what a config folder fixes, said when a change of it is refused ({dir}: the folder)
const PLAN_FIXED: &str = "the check plan is fixed by the config folder {dir}: the tool runs the plan it names, and no other";
const CONNECTION_FIXED: &str = "the connections are fixed by the config folder {dir}: the tool reaches the databases its files name, and no other";
const OPTION_FIXED: &str = "how much a connection carries is fixed by the config folder {dir}: as its connection file says";
const OUTPUT_FIXED: &str = "the output folder is fixed by the config folder {dir}: each run is written into a new folder of it, named by the time it starts";
#[cfg(feature = "demo")]
const DEMO_FIXED: &str = "the setup is fixed by the config folder {dir}: the demonstration does not take its place";
#[cfg(feature = "demo")]
const DEMO_LEAVE_FIXED: &str = "the setup is fixed by the config folder {dir}: the demonstration it names is not left";

fn side_check(side: &str) -> Result<()> {
    if side == "source" || side == "target" { Ok(()) } else { Err(invalid("a connection is of the source or of the target")) }
}

impl Api {
    pub fn new() -> Api {
        Api::default()
    }

    fn lock(&self) -> MutexGuard<'_, Inner> {
        self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// **The config folder found at launch** (config.rs `launch_find`; the window and `chkexec serve`
    /// call this once, before anything else): what it names is set up through the apis by their names
    /// (plan/open, plan/choose, connection/add: the plan file, the plan and the version of it, the
    /// connection files of each side), before the setup is fixed; what goes wrong is added to its
    /// problems, and from then on the setup is fixed by it. Never fails: a folder
    /// that is wrong is held so, said by `setup/get`, and nothing runs. None: the tool as ever
    pub fn config_load(&self, found: Option<Found>) {
        let Some(mut found) = found else { return };
        if let Some(config) = found.config.clone() {
            let problem_list = self.config_apply(&config);
            found.problem_list.extend(problem_list);
        }
        self.lock().config = Some(found);
    }

    fn config_apply(&self, config: &crate::config::Config) -> Vec<Problem> {
        let plan = &config.plan;
        let mut out = Vec::new();
        // everything wrong is said at once: a plan file that cannot be read leaves the connections read still
        let is_read = match self.dispatch("plan/open", &json!({ "path": plan.path.to_string_lossy() })) {
            Ok(_) => true,
            Err(error) => {
                out.push(Problem::new("plan-unread", "plan.file", &plan.file).with_detail(error.message));
                false
            }
        };
        // which plan of the file: the one plan.id says, else the only one
        let key_list = self.lock().plan_file.as_ref().map(|file| file.plan_key_list.clone()).unwrap_or_default();
        let key = match &plan.id {
            _ if !is_read => None,
            Some(id) => key_list.iter().find(|(_, one)| one == id).cloned().or_else(|| {
                out.push(Problem::new("plan-absent", "plan.id", id));
                None
            }),
            None if key_list.len() == 1 => key_list.first().cloned(),
            None => {
                out.push(Problem::new("plan-which", "plan.id", &key_list.iter().map(|(_, id)| id.as_str()).collect::<Vec<_>>().join(", ")));
                None
            }
        };
        if let Some((kind, id)) = key {
            let mut param = json!({ "kind": kind, "id": id });
            if let Some(version) = plan.version {
                param["version"] = json!(version);
            }
            if let Err(error) = self.dispatch("plan/choose", &param) {
                out.push(Problem::new("plan-unchosen", if plan.version.is_some() { "plan.version" } else { "plan" }, "").with_detail(error.message));
            }
        }
        // the connection files of each side; the demonstration's are set up by the demonstration (demo/start)
        if let ConnectionSaid::File { source, target } = &config.connection {
            for (side, list) in [("source", source), ("target", target)] {
                for (said, path) in list {
                    // the secrets a file carries are used here alone: who prepared the folder put them into it
                    if let Err(error) = self.connection_add(&json!({ "side": side, "path": path.to_string_lossy() }), true) {
                        out.push(Problem::new("connection-unread", &format!("connection.{side}"), said).with_detail(error.message));
                    }
                }
            }
        }
        out
    }

    /// A change of what the config folder fixes, refused in its mode, saying the folder (`what` says
    /// what is fixed, and how); let through while the demonstration it names sets the setup up
    fn fixed_refuse(&self, what: &str) -> Result<()> {
        if SETUP_BY_CONFIG.with(Cell::get) || self.lock().config.is_none() {
            return Ok(());
        }
        Err(self.fixed_error(what))
    }

    fn fixed_error(&self, what: &str) -> Error {
        let dir = self.lock().config.as_ref().map(|found| found.dir.to_string_lossy().to_string()).unwrap_or_default();
        refused(what.replace("{dir}", &dir))
    }

    /// a config folder that is wrong: nothing runs, and why is said with it
    fn config_wrong_said(&self) -> String {
        let inner = self.lock();
        let Some(found) = &inner.config else { return String::new() };
        let first = found.problem_list.first().map(Problem::message).unwrap_or_default();
        let more = found.problem_list.len().saturating_sub(1);
        format!("the config folder {} is wrong, so nothing is run: {first}{}", found.dir.display(), if more > 0 { format!(" (and {more} more)") } else { String::new() })
    }

    /// The window ends (or the process): what the tool put into the temporary folder of the system is
    /// removed, the demonstration's pack. Best effort; called by the window as it exits
    pub fn exit(&self) {
        #[cfg(feature = "demo")]
        crate::demo::exit();
    }

    /// an api called by its name: `{ code, message, data }`
    pub fn call(&self, name: &str, param: &Value) -> Value {
        match self.dispatch(name, param) {
            Ok(data) => json!({ "code": CODE_OK, "message": "", "data": data }),
            Err(Error { code, message, .. }) => json!({ "code": code, "message": message, "data": null }),
        }
    }

    fn dispatch(&self, name: &str, param: &Value) -> Result<Value> {
        match name {
            "app/info" => Ok(json!({ "name": TOOL_NAME, "version": TOOL_VERSION, "planFormat": crate::format::FORMAT, "outputFormat": output::OUTPUT_FORMAT, "workerCountMax": WORKER_COUNT_MAX })),
            "format/list" => Ok(crate::format::format_list()),
            "setup/get" => Ok(self.setup_view()),
            "config/state" => Ok(self.lock().config.as_ref().map(Found::view).unwrap_or(Value::Null)),
            // what a config folder fixes is refused in its mode (fixed_refuse), saying the folder
            "plan/open" => {
                self.fixed_refuse(PLAN_FIXED)?;
                self.plan_open(param)
            }
            "plan/choose" => {
                self.fixed_refuse(PLAN_FIXED)?;
                self.plan_choose(param)
            }
            "plan/close" => {
                self.fixed_refuse(PLAN_FIXED)?;
                self.plan_close()
            }
            "connection/add" => {
                self.fixed_refuse(CONNECTION_FIXED)?;
                self.connection_add(param, false)
            }
            "connection/remove" => {
                self.fixed_refuse(CONNECTION_FIXED)?;
                self.run_none()?;
                let id = param_need(param, "id")?;
                self.lock().slot_list.retain(|slot| slot.id != id);
                Ok(self.setup_view())
            }
            "connection/secret/set" => self.connection_secret_set(param),
            // how much a run asks of it: workerPerConnection, rowsPerRequest (auto | a number), for as long as the window is open
            "connection/option/set" => {
                self.fixed_refuse(OPTION_FIXED)?;
                self.run_none()?;
                let connection = self.slot_connection(param_need(param, "id")?)?;
                connection.throughput_set(connection.throughput().with(param)?);
                Ok(self.setup_view())
            }
            "connection/test" => self.connection_test(param),
            "connection/signin/start" => {
                let connection = self.slot_connection(param_need(param, "id")?)?;
                connection.signin_start().map_err(|error| external(error.message))
            }
            "connection/signin/poll" => self.connection_signin_poll(param),
            "output/check" => self.output_check(param),
            "run/start" => self.run_start(param),
            "run/state" => Ok(self.run_get()?.state()),
            "run/action/start" => {
                let run = self.run_get()?;
                let order = match param.get("order").and_then(Value::as_u64) {
                    Some(order) => order as usize,
                    None => run.state()["nextOrder"].as_u64().ok_or_else(|| conflict("every action of the run is done"))? as usize,
                };
                run.action_start(order)?;
                Ok(run.state())
            }
            _ => self.dispatch_rest(name, param),
        }
    }

    fn plan_close(&self) -> Result<Value> {
        self.run_none()?;
        let mut inner = self.lock();
        inner.plan_file = None;
        inner.chosen = None;
        drop(inner);
        Ok(self.setup_view())
    }

    fn dispatch_rest(&self, name: &str, param: &Value) -> Result<Value> {
        match name {
            "run/action/stop" => {
                let run = self.run_get()?;
                run.action_stop()?;
                Ok(run.state())
            }
            "run/rows" => {
                let run = self.run_get()?;
                let order = param.get("order").and_then(Value::as_u64).ok_or_else(|| invalid("order is not said"))? as usize;
                self.rows(&run.action_dir(order)?, param)
            }
            // one row of an action whole: read again now through the connections of the run (rust-common/check row.rs)
            "run/row" => {
                let run = self.run_get()?;
                let order = param.get("order").and_then(Value::as_u64).ok_or_else(|| invalid("order is not said"))? as usize;
                run.row_whole(order, param_need(param, "row")?)
            }
            "run/close" => {
                let mut inner = self.lock();
                if inner.run.as_ref().is_some_and(|run| run.is_going()) {
                    return Err(conflict("an action is going: stop it first, or let it end"));
                }
                inner.run = None;
                drop(inner);
                Ok(self.setup_view())
            }
            "examine/open" => {
                let path = PathBuf::from(param_need(param, "path")?);
                let view = folder_examine(&path)?;
                self.lock().examined = Some(path);
                Ok(view)
            }
            "examine/rows" => {
                let Some(out_dir) = self.lock().examined.clone() else { return Err(conflict("no folder is examined")) };
                let order = param.get("order").and_then(Value::as_u64).ok_or_else(|| invalid("order is not said"))? as usize;
                let manifest = output::manifest_read(&out_dir)?;
                let folder = list_at(&manifest, "actionList").iter().find(|one| one.get("order").and_then(Value::as_u64) == Some(order as u64)).map(|one| text_at(one, "folder").to_string());
                let folder = folder.ok_or_else(|| not_found(format!("the run has no action {order}")))?;
                self.rows(&out_dir.join(folder), param)
            }
            // one row of an action of a folder examined whole: a folder reaches no database, so what its run recorded
            "examine/row" => {
                let Some(out_dir) = self.lock().examined.clone() else { return Err(conflict("no folder is examined")) };
                let order = param.get("order").and_then(Value::as_u64).ok_or_else(|| invalid("order is not said"))? as usize;
                crate::examine::folder_row(&out_dir, order, param_need(param, "row")?)
            }
            "examine/close" => {
                self.lock().examined = None;
                Ok(Value::Null)
            }
            "export" => self.export(param),
            // a pack held against its lock, nothing else read of it (the command line's pack-check)
            "pack/check" => Ok(crate::pack_lock::pack_file_check(param_need(param, "path")?)?.view()),
            // the demonstration: apart, and a client of the apis above (src/demo/). In the mode of a config
            // folder it may set the setup up only when the folder says its databases are the demonstration's
            #[cfg(feature = "demo")]
            demo if demo.starts_with("demo/") => {
                let config = self.lock().config.as_ref().map(|found| (found.is_demonstration(), found.is_sound()));
                match (demo, config) {
                    (_, None) | ("demo/state" | "demo/clean" | "demo/config-sample", _) => crate::demo::call(self, demo, param),
                    ("demo/start", Some((true, true))) => {
                        let _open = SetupByConfig::open();
                        crate::demo::call(self, demo, param)
                    }
                    ("demo/start", Some((true, false))) => Err(refused(self.config_wrong_said())),
                    ("demo/start", _) => Err(self.fixed_error(DEMO_FIXED)),
                    ("demo/leave", _) => Err(self.fixed_error(DEMO_LEAVE_FIXED)),
                    _ => crate::demo::call(self, demo, param),
                }
            }
            other => Err(not_found(format!("no api {other}"))),
        }
    }

    // ---------- views

    fn run_none(&self) -> Result<()> {
        if self.lock().run.is_some() { Err(conflict("a run is open: close it first")) } else { Ok(()) }
    }

    fn run_get(&self) -> Result<Arc<Run>> {
        self.lock().run.clone().ok_or_else(|| conflict("no run is open"))
    }

    fn slot_view(slot: &Slot, share: Option<&Value>) -> Value {
        let mut out = slot.connection.config.describe();
        // how much a run asks of it: its two settings, what its database recommends, the workers it carries
        out["throughput"] = slot.connection.throughput().view();
        out["dopHint"] = json!(slot.connection.dop_hint());
        out["workers"] = share.cloned().unwrap_or(Value::Null);
        out["id"] = json!(slot.id);
        out["side"] = json!(slot.side);
        out["lack"] = json!(slot.connection.lack());
        out["secretGiven"] = json!(["password", "clientSecret", "token", "refreshToken"].iter().filter(|key| slot.connection.secret_get(key).is_some()).collect::<Vec<_>>());
        out["who"] = slot.who.clone().unwrap_or(Value::Null);
        out["error"] = json!(slot.error);
        out
    }

    fn plan_view(inner: &Inner) -> Value {
        let Some(file) = &inner.plan_file else { return Value::Null };
        let carried: Vec<Value> = file
            .connection_list
            .iter()
            .filter_map(|raw| connection_of_resource(raw, "the plan file").ok())
            .map(|config| json!({ "key": config.key, "name": config.name, "url": config.url, "authKind": config.auth_kind(), "user": config.user_text() }))
            .collect();
        let chosen = inner.chosen.as_ref().map(|chosen| {
            let run = &chosen.plan_run;
            json!({
                "kind": chosen.kind, "id": chosen.id, "name": run["plan"]["name"], "description": run["plan"].get("description"),
                "version": run["version"], "hash": chosen.plan_hash,
                "sideName": { "source": run["source"]["name"], "target": run["target"]["name"] },
                "option": run["option"],
                "actionList": chosen.compiled.action_list.iter().map(|spec| spec.summary()).collect::<Vec<_>>(),
                "leftOutList": chosen.compiled.left_out_list,
                "problemList": chosen.compiled.problem_list,
                "noteList": chosen.note_list,
                "errorCount": chosen.compiled.error_count(),
                "warningCount": chosen.compiled.warning_count(),
            })
        });
        json!({
            // integrity: of a pack, whether it is locked and holds to its lock (pack_lock.rs); null of a plan file (yaml)
            "file": { "path": file.path, "name": file.file_name, "hash": file.file_hash, "container": file.container, "manifest": file.manifest,
                      "integrity": file.integrity.as_ref().map(|integrity| integrity.view()) },
            "planList": file.plan_describe_list(),
            "refusedList": file.refused_list,
            "noteList": file.note_list,
            "carriedConnectionList": carried,
            "chosen": chosen,
        })
    }

    /// the workers a run of what is set would have (throughput.rs): of each connection, and in all
    fn worker_plan_of(inner: &Inner) -> Option<WorkerPlan> {
        let of_side = |side: &str| -> Vec<Arc<Connection>> { inner.slot_list.iter().filter(|slot| slot.side == side).map(|slot| Arc::clone(&slot.connection)).collect() };
        let (source, target) = (of_side("source"), of_side("target"));
        if source.is_empty() || target.is_empty() {
            return None;
        }
        let plan_cap = inner.chosen.as_ref().and_then(|chosen| chosen.plan_run["option"].get("maxConcurrency").and_then(Value::as_u64)).map(|count| count as usize);
        Some(WorkerPlan::of(&source, &target, plan_cap, None))
    }

    /// what is set so far: the plan file and the plan chosen, the connections of each side, the workers a
    /// run of them would have, whether a run is open
    fn setup_view(&self) -> Value {
        let inner = self.lock();
        let plan = Self::worker_plan_of(&inner).map(|plan| plan.view());
        // each connection with its share of the workers: its place among the connections of its side
        let mut place_by: HashMap<&str, usize> = HashMap::new();
        let connection_list: Vec<Value> = inner
            .slot_list
            .iter()
            .map(|slot| {
                let place = place_by.entry(slot.side.as_str()).or_insert(0);
                let share = plan.as_ref().and_then(|plan| plan[slot.side.as_str()].get(*place));
                *place += 1;
                Self::slot_view(slot, share)
            })
            .collect();
        json!({
            "plan": Self::plan_view(&inner),
            "connectionList": connection_list,
            "workerPlan": plan,
            "isRunOpen": inner.run.is_some(),
            // the config folder found at launch (config.rs Found::view): the setup fixed by it; null: none
            "config": inner.config.as_ref().map(Found::view),
        })
    }

    // ---------- the plan

    fn plan_open(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let file = plan_file_read(param_need(param, "path")?)?;
        // a file holding one plan needs no choice: its latest version is chosen
        let only = if file.plan_key_list.len() == 1 { file.plan_key_list.first().cloned() } else { None };
        {
            let mut inner = self.lock();
            inner.chosen = None;
            inner.plan_file = Some(file);
        }
        if let Some((kind, id)) = only {
            return self.plan_choose(&json!({ "kind": kind, "id": id }));
        }
        Ok(self.setup_view())
    }

    fn plan_choose(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let (kind, id) = (param_need(param, "kind")?.to_string(), param_need(param, "id")?.to_string());
        let version = param.get("version").and_then(Value::as_u64).map(|number| number as usize);
        let mut inner = self.lock();
        let Some(file) = &inner.plan_file else { return Err(conflict("no plan file is open")) };
        let (plan_run, note_list) = plan_run_build(file, &kind, &id, version)?;
        let registry = registry_build(&plan_run, &mut Vec::new());
        let compiled = plan_compile(&plan_run);
        inner.chosen = Some(Chosen { kind, id, plan_hash: plan_hash(&plan_run), plan_run, compiled, registry, note_list });
        drop(inner);
        Ok(self.setup_view())
    }

    // ---------- connections

    fn slot_connection(&self, id: &str) -> Result<Arc<Connection>> {
        self.lock().slot_list.iter().find(|slot| slot.id == id).map(|slot| Arc::clone(&slot.connection)).ok_or_else(|| not_found("no such connection is chosen"))
    }

    /// a connection chosen for a side. is_secret_taken: the secrets its file carries are used (the files a config
    /// folder names); else they are left in the file, and a person types them
    fn connection_add(&self, param: &Value, is_secret_taken: bool) -> Result<Value> {
        self.run_none()?;
        let side = param_need(param, "side")?.to_string();
        side_check(&side)?;
        let (config, secret): (ConnectionConfig, SecretMap) = if !param_text(param, "carried").is_empty() {
            let key = param_text(param, "carried");
            let inner = self.lock();
            let Some(file) = &inner.plan_file else { return Err(conflict("no plan file is open")) };
            let found = file.connection_list.iter().find(|raw| text_at(raw, "key") == key).ok_or_else(|| not_found(format!("the plan file carries no connection {key}")))?;
            let mut config = connection_of_resource(found, &file.file_name)?;
            config.text = text_without_secret(found);
            (config, SecretMap::new())
        } else {
            let (config, secret) = connection_file_open(param_need(param, "path")?)?;
            (config, if is_secret_taken { secret } else { SecretMap::new() })
        };
        let mut inner = self.lock();
        if inner.slot_list.iter().any(|slot| slot.side == side && slot.connection.config.url == config.url && slot.connection.config.user_text() == config.user_text() && slot.connection.config.name == config.name) {
            return Err(conflict(format!("the connection {} is chosen for the {side} already", config.name)));
        }
        inner.slot_list.push(Slot { id: id_new(), side, connection: Arc::new(Connection::new(config, secret)), who: None, error: String::new() });
        drop(inner);
        Ok(self.setup_view())
    }

    fn connection_secret_set(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let id = param_need(param, "id")?;
        let connection = self.slot_connection(id)?;
        let Some(secret) = param.get("secret").and_then(Value::as_object) else { return Err(invalid("secret is a mapping: { password: … }")) };
        for (key, value) in secret {
            if !["password", "clientSecret", "token"].contains(&key.as_str()) {
                return Err(invalid(format!("a connection takes no secret {key}")));
            }
            connection.secret_set(key, value.as_str().unwrap_or(""));
        }
        // asked with another secret, it is another answer
        let mut inner = self.lock();
        if let Some(slot) = inner.slot_list.iter_mut().find(|slot| slot.id == id) {
            slot.who = None;
            slot.error = String::new();
        }
        drop(inner);
        Ok(self.setup_view())
    }

    /// who the connection reaches its database as (WhoAmI): nothing is held while it is asked
    fn connection_test(&self, param: &Value) -> Result<Value> {
        let id = param_need(param, "id")?.to_string();
        let connection = self.slot_connection(&id)?;
        let lack = connection.lack();
        let answer = if lack.is_empty() { who_ask(&connection).map_err(|error| error.message) } else { Err(format!("the connection {} cannot be asked yet: {lack}", connection.config.name)) };
        let mut inner = self.lock();
        if let Some(slot) = inner.slot_list.iter_mut().find(|slot| slot.id == id) {
            match &answer {
                Ok(who) => {
                    slot.who = Some(who.clone());
                    slot.error = String::new();
                }
                Err(message) => {
                    slot.who = None;
                    slot.error = message.clone();
                }
            }
        }
        drop(inner);
        Ok(self.setup_view())
    }

    fn connection_signin_poll(&self, param: &Value) -> Result<Value> {
        let id = param_need(param, "id")?.to_string();
        let connection = self.slot_connection(&id)?;
        let is_done = connection.signin_poll(param_need(param, "deviceCode")?).map_err(|error| external(error.message))?;
        if is_done {
            let mut inner = self.lock();
            if let Some(slot) = inner.slot_list.iter_mut().find(|slot| slot.id == id) {
                slot.who = None;
                slot.error = String::new();
            }
        }
        Ok(json!({ "status": if is_done { "done" } else { "pending" }, "setup": self.setup_view() }))
    }

    // ---------- the output folder, the run

    /// what a folder is to a run of the plan chosen: new, empty, taken, or a run (of this plan, or of another)
    fn output_check(&self, param: &Value) -> Result<Value> {
        let path = PathBuf::from(param_need(param, "path")?);
        if !path.is_absolute() {
            return Err(invalid("the output folder is said by its whole path"));
        }
        let (state, manifest) = folder_state(&path)?;
        let mut out = json!({ "path": path.to_string_lossy(), "state": state });
        if let Some(manifest) = manifest {
            let inner = self.lock();
            let hash = text_at(&manifest["plan"], "hash");
            let mut done = 0;
            for one in list_at(&manifest, "actionList") {
                if let Ok(result) = output::yaml_file_read(&path.join(text_at(one, "folder")).join(output::RESULT_NAME)) {
                    if text_at(&result, "state") == "done" && text_at(&result["plan"], "hash") == hash {
                        done += 1;
                    }
                }
            }
            out["run"] = json!({
                "id": manifest["id"], "timeCreated": manifest["timeCreated"], "planName": manifest["plan"]["name"], "planHash": hash,
                "version": manifest["plan"]["version"].get("number"), "alias": manifest["plan"]["version"].get("alias"),
                "actionCount": list_at(&manifest, "actionList").len(), "actionDoneCount": done,
                "isSamePlan": inner.chosen.as_ref().is_some_and(|chosen| chosen.plan_hash == hash),
            });
        }
        Ok(out)
    }

    fn run_start(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        // in the mode of a config folder: no output folder is said, each run is a new folder of it named
        // by the time it starts (made once every connection answered); a folder that is wrong runs nothing
        let fixed_dir = self.lock().config.as_ref().map(|found| (found.dir.clone(), found.is_sound()));
        let mut out_dir = match &fixed_dir {
            Some((_, false)) => return Err(refused(self.config_wrong_said())),
            Some(_) if !param_text(param, "outDir").is_empty() => return Err(self.fixed_error(OUTPUT_FIXED)),
            Some((dir, true)) => dir.clone(),
            None => PathBuf::from(param_need(param, "outDir")?),
        };
        if !out_dir.is_absolute() {
            return Err(invalid("the output folder is said by its whole path"));
        }
        let worker_count = param.get("workerCount").and_then(Value::as_u64).map(|count| count as usize);
        // what the run is made of, taken out of what is set; nothing is held while the databases are asked
        let (plan_file, plan_run, hash, compiled, registry, note_list, slot_list) = {
            let inner = self.lock();
            let (Some(file), Some(chosen)) = (&inner.plan_file, &inner.chosen) else { return Err(conflict("no plan is chosen")) };
            if chosen.compiled.error_count() > 0 {
                return Err(invalid(format!("the plan has {} errors: it does not run until it has none", chosen.compiled.error_count())));
            }
            if chosen.compiled.action_list.is_empty() {
                return Err(invalid("the plan has no action that runs"));
            }
            let slot_list: Vec<(String, String, Arc<Connection>)> = inner.slot_list.iter().map(|slot| (slot.id.clone(), slot.side.clone(), Arc::clone(&slot.connection))).collect();
            (file.clone(), chosen.plan_run.clone(), chosen.plan_hash.clone(), chosen.compiled.clone(), chosen.registry.clone(), chosen.note_list.clone(), slot_list)
        };
        for side in ["source", "target"] {
            if !slot_list.iter().any(|(_, one, _)| one == side) {
                return Err(invalid(format!("no connection of the {side} is chosen")));
            }
        }
        for (_, side, connection) in &slot_list {
            let lack = connection.lack();
            if !lack.is_empty() {
                return Err(invalid(format!("the connection {} of the {side} cannot be used yet: {lack}", connection.config.name)));
            }
        }
        let state = if fixed_dir.is_some() { "new" } else { folder_state(&out_dir)?.0 };
        if state == "taken" {
            return Err(conflict(format!("{} is not empty: a run is written into a folder that is empty, or not there yet", out_dir.display())));
        }
        // every connection asked who it is, before anything is written
        let mut who = json!({ "source": [], "target": [] });
        for (id, side, connection) in &slot_list {
            let answer = who_ask(connection);
            let mut inner = self.lock();
            let slot = inner.slot_list.iter_mut().find(|slot| slot.id == *id);
            match answer {
                Ok(said) => {
                    if let Some(slot) = slot {
                        slot.who = Some(said.clone());
                        slot.error = String::new();
                    }
                    if let Some(list) = who[side.as_str()].as_array_mut() {
                        list.push(json!({ "connection": connection.config.name, "userId": said["userId"], "organizationId": said["organizationId"], "version": said["version"] }));
                    }
                }
                Err(error) => {
                    if let Some(slot) = slot {
                        slot.who = None;
                        slot.error = error.message.clone();
                    }
                    return Err(external(format!("the connection {} of the {side} does not answer: {}", connection.config.name, error.message)));
                }
            }
        }
        if fixed_dir.is_some() {
            out_dir = crate::config::run_folder_new(&out_dir);
        }
        let of_side = |side: &str| -> Vec<Arc<Connection>> { slot_list.iter().filter(|(_, one, _)| one == side).map(|(_, _, connection)| Arc::clone(connection)).collect() };
        let setup = RunSetup {
            out_dir: &out_dir,
            plan_file: &plan_file,
            plan_run: &plan_run,
            plan_hash: &hash,
            compiled: &compiled,
            registry: &registry,
            note_list: &note_list,
            source: of_side("source"),
            target: of_side("target"),
            who,
            option: RunOption::of_plan(&plan_run, &of_side("source"), &of_side("target"), worker_count),
        };
        let run = if state == "run" { Run::resume(setup)? } else { Run::create(setup)? };
        let view = run.state();
        self.lock().run = Some(run);
        Ok(view)
    }

    /// the rows of an action that are not the same, a page of them: { rowList, total, offset, limit,
    /// sideBySide? }
    fn rows(&self, action_dir: &Path, param: &Value) -> Result<Value> {
        let rows_path = action_dir.join(ROWS_NAME);
        if !rows_path.is_file() {
            return Ok(json!({ "rowList": [], "total": 0, "offset": 0, "limit": 0, "isThere": false }));
        }
        let len = std::fs::metadata(&rows_path).map(|meta| meta.len()).unwrap_or(0);
        let cached = self.lock().rows_index.get(&rows_path).filter(|index| index.len == len).cloned();
        let index = match cached {
            Some(index) => index,
            None => {
                let index = rows_index_build(&rows_path)?;
                self.lock().rows_index.insert(rows_path.clone(), index.clone());
                index
            }
        };
        let outcome_list: Vec<String> = list_at(param, "outcomeList").iter().filter_map(|one| one.as_str().map(str::to_string)).collect();
        let offset = param.get("offset").and_then(Value::as_u64).unwrap_or(0) as usize;
        let limit = param.get("limit").and_then(Value::as_u64).unwrap_or(50).min(1000) as usize;
        let (row_list, total) = rows_page(&rows_path, &index, &outcome_list, offset, limit)?;
        let mut out = json!({ "rowList": row_list, "total": total, "offset": offset, "limit": limit, "isThere": true });
        // isSideBySide: the rows that are not the same, side by side, of the action as its result says it
        if param.get("isSideBySide").and_then(Value::as_bool).unwrap_or(false) {
            let result = output::yaml_file_read(&action_dir.join(output::RESULT_NAME))?;
            let shape = dmt_check::sides::shape_of_spec(result.get("action").unwrap_or(&Value::Null));
            out["sideBySide"] = dmt_check::sides::side_by_side(&shape, out["rowList"].as_array().map(Vec::as_slice).unwrap_or(&[]));
        }
        Ok(out)
    }

    fn export(&self, param: &Value) -> Result<Value> {
        let out_dir = match param_text(param, "from") {
            "examine" => self.lock().examined.clone().ok_or_else(|| conflict("no folder is examined"))?,
            _ => {
                let run = self.run_get()?;
                if run.is_going() {
                    return Err(conflict("an action is going: export once it ended"));
                }
                run.out_dir.clone()
            }
        };
        let format = Some(param_text(param, "format")).filter(|said| !said.is_empty()).unwrap_or("xlsx");
        let path = PathBuf::from(param_need(param, "path")?);
        if !path.is_absolute() {
            return Err(invalid("the file is said by its whole path"));
        }
        let language = Some(param_text(param, "language")).filter(|said| !said.is_empty()).unwrap_or("en");
        export(&out_dir, format, &path, language, param.get("rowMax").and_then(Value::as_u64).map(|count| count as usize))
    }
}
