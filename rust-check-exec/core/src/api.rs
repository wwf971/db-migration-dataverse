//! The apis of the tool (doc/chk_impl_exec_tool.md#the-apis): every capability by a name, taking
//! one value and answering `{ code, message, data }`. The window calls them through one command of
//! its own, the command line through `chkexec call` and `chkexec serve`: a transport adds no logic.
//!
//! What the tool holds while its window is open is here, in memory alone: the plan file read, the
//! plan chosen and compiled, the connections with the secrets typed for them, the run going. Nothing
//! of it is written anywhere but into an output folder a person chose (and no secret ever).
//!
//! **A config file found at launch names the folders the tool works in** (`config_load`, src/config.rs,
//! doc/chk_impl_exec_tool.md#the-config-file): what its connection folder and its plan folder hold is
//! listed (src/library.rs) for a person to choose from, the output folder is the one it says (shown, fixed
//! or hidden), and a run is written into `{output}/{folder of the plan}/{its time}`. None found: a person
//! chooses each file through the system's dialogs, and the output folder too.
//!
//! ```text
//! app/info                       format/list (the lists of the input format as this tool reads it)
//! placeholder/list               the placeholders of a folder of results: { plan, action, number }
//! setup/get                      what is set, and what there is to choose from: { plan, connectionList, workerPlan,
//!                                library: { planList, connectionList, otherList }, config, output, environmentProblem }
//! library/scan                   the folders read again
//! plan/open { path, id?, kind?, version? }   a plan file chosen (of the list, or any other)   plan/choose { kind, id, version? }   plan/close
//! plan/view { from?: setup | run | examine }   the plan as the app's views read one (src/plan_view.rs)
//! connection/list/add, connection/file/get | update | copy | delete, connection/draft/environment/list, connection/draft/signin/start | poll   (src/api_connection.rs)
//! connection/add { side, path | carried }      connection/remove { id }
//! connection/secret/set { id, secret }         connection/test { id }
//! connection/option/set { id, workerPerConnection?, rowsPerRequest? }   (auto | a number)
//! connection/signin/start { id }               connection/signin/poll { id, deviceCode }
//! connection/draft/test { connection, secret? }    a connection being made, tried: { who }
//! connection/create { connection, secret?, isSecretKept?, fileName? | path? }   written as a connection file
//! output/check { path?, actionId? }   where a run started now would be written (actionId: of that check item alone), and the last run there
//! run/start { outDir?, runDir?, workerCount?, autoExcel?, language?, actionId? }  run/state            run/close
//!                                (actionId: that check item alone, into a folder of its own)
//! run/action/start { order? }    run/action/stop
//! run/rows { order, outcomeList?, offset?, limit? }
//! examine/open { path }          examine/rows { order, … }          examine/close
//! export { from: run | examine, format: xlsx | json, mode?: combined | separate, orderList?, language?, sameCell?, path? }
//! pack/check { path }            a pack held against its lock: { isLocked, packHash, isIntact?, … }
//! config/state                   the config file found at launch, what it says, what is wrong with it (null: none)
//! config/open { path }           another config file followed from now on (a folder prepared, looked at before the tool is put in it)
//! folder/create { dir, connectionFolder, planFolder, outputFolder, … }   a folder for the tool prepared: its folders, its config file
//! demo/start   demo/leave   demo/state   demo/clean   (feature demo: src/demo/)
//! ```

use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};

use crate::compile::{Compiled, Registry, plan_compile, registry_build};
use crate::config::{Found, PathValue, Problem, base_dir, folder_name_safe, path_expand, path_of, plan_dir_of, run_folder_at, run_folder_name, run_folder_new};
use crate::driver::auth::Connection;
use crate::driver::connection::{ConnectionConfig, SecretMap, connection_file_open, connection_of_resource, text_without_secret};
use crate::engine::{Run, RunOption, RunSetup, WORKER_COUNT_MAX, who_ask};
use crate::error::{CODE_OK, Error, Result, conflict, external, invalid, not_found, refused};
use crate::examine::folder_examine;
use crate::export::{ExportAsked, export};
use crate::library::{environment_key, file_view, library_scan};
use crate::output::{self, ROWS_NAME, RowsIndex, TOOL_NAME, TOOL_VERSION, folder_state, id_new, rows_index_build, rows_page};
use crate::check_plan::plan_file_open;
use crate::plan::{PlanFile, plan_hash, plan_run_build};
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
    /// the file it was read from ("" when the plan file carried it)
    path: String,
    connection: Arc<Connection>,
    /// who it reaches its database as, once asked
    who: Option<Value>,
    error: String,
    /// a version of the Web API its database answers, found when the one its file says did not ("": none asked for)
    api_version_found: String,
}

#[derive(Default)]
struct Inner {
    plan_file: Option<PlanFile>,
    chosen: Option<Chosen>,
    slot_list: Vec<Slot>,
    run: Option<Arc<Run>>,
    examined: Option<PathBuf>,
    rows_index: HashMap<PathBuf, RowsIndex>,
    /// the config file found at launch: the folders the tool works in (none: every file chosen by hand)
    config: Option<Found>,
    /// what the folders of the config file hold (library.rs), as read last
    library: Value,
    /// the plan files and the connection files a person chose from elsewhere, for as long as the window is
    /// open: listed with those of the folders
    extra_plan: Vec<Value>,
    extra_connection: Vec<Value>,
    /// the connection being made, in memory, once Microsoft was asked as its account (api_connection.rs): it
    /// holds what a sign-in left, until the window closes
    draft: Option<Arc<Connection>>,
}

#[path = "api_connection.rs"]
mod connection_file;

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

// said when another output folder is asked for than the one a config file fixes ({file}: the config file)
const OUTPUT_FIXED: &str = "the output folder is fixed by the config file {file}: the results are written under the folder it names, and no other";

/// a file a person chose from elsewhere, as the files of the folders are shown: by its name alone
fn extra_view(path: &Path) -> Value {
    let name = path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default();
    let mut view = file_view(path, &name);
    if view.is_object() {
        view["isExtra"] = json!(true);
    }
    view
}

/// whether a path lies in a folder (the folder itself excluded): by its parts, as they are written
fn is_inside(path: &Path, dir: &Path) -> bool {
    path != dir && path.starts_with(dir)
}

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

    /// **The config file found at launch** (config.rs `launch_find`; the window and `chkexec serve` call
    /// this once, before anything else): held, and what its folders hold read. Never fails: a file that is
    /// wrong is held so, said by `setup/get`, and nothing runs. None: every file is chosen by hand
    pub fn config_load(&self, found: Option<Found>) {
        self.lock().config = found;
        self.library_read();
    }

    /// what the folders of the config file hold, read again (and the files chosen from elsewhere with them)
    fn library_read(&self) {
        let (folder, extra_plan, extra_connection) = {
            let inner = self.lock();
            let folder = inner.config.as_ref().and_then(|found| found.config.as_ref()).map(|config| (config.connection.path.clone(), config.plan.path.clone(), config.output.as_ref().map(|output| output.path.clone())));
            (folder, inner.extra_plan.clone(), inner.extra_connection.clone())
        };
        let library = match folder {
            Some((connection, plan, output)) => library_scan(&connection, &plan, &output.into_iter().collect::<Vec<_>>()),
            None => Value::Null,
        };
        let again = |list: Vec<Value>, kind: &str| -> Vec<Value> {
            list.iter().map(|one| extra_view(Path::new(text_at(one, "path")))).filter(|one| text_at(one, "kind") == kind).collect()
        };
        let mut inner = self.lock();
        inner.library = library;
        inner.extra_plan = again(extra_plan, "plan");
        inner.extra_connection = again(extra_connection, "connection");
    }

    /// what there is to choose from: the files of the folders, then those chosen from elsewhere
    fn library_view(inner: &Inner) -> Value {
        let of = |key: &str, extra: &[Value]| -> Vec<Value> { list_at(&inner.library, key).iter().chain(extra.iter()).cloned().collect() };
        json!({ "planList": of("planList", &inner.extra_plan), "connectionList": of("connectionList", &inner.extra_connection), "otherList": list_at(&inner.library, "otherList") })
    }

    /// a config file that is wrong: nothing runs, and why is said with it
    fn config_wrong_said(found: &Found) -> String {
        let first = found.problem_list.first().map(Problem::message).unwrap_or_default();
        let more = found.problem_list.len().saturating_sub(1);
        format!("the config file {} is wrong, so nothing is run: {first}{}", found.file.display(), if more > 0 { format!(" (and {more} more)") } else { String::new() })
    }

    /// what a relative path a person types is relative to: the folder of the config file, else of the executable
    fn base_of(inner: &Inner) -> PathBuf {
        inner.config.as_ref().map(|found| found.dir.clone()).unwrap_or_else(base_dir)
    }

    /// The folder the results are written under: the one a config file fixes (shown as fixed, or hidden),
    /// else the one said, else the one the config file starts with. Refused: a config file that is wrong,
    /// another folder than the fixed one, none said at all
    fn output_root(&self, said: &str) -> Result<PathBuf> {
        let inner = self.lock();
        if let Some(found) = inner.config.as_ref().filter(|found| !found.is_sound()) {
            return Err(refused(Self::config_wrong_said(found)));
        }
        let base = Self::base_of(&inner);
        let config = inner.config.as_ref().and_then(|found| found.config.as_ref());
        let named = config.and_then(|config| config.output.as_ref()).map(|output| output.path.clone());
        match (config.map(|config| config.output_field.as_str()), named) {
            (Some("fixed" | "hidden"), Some(fixed)) => {
                if !said.is_empty() && path_of(&base, said) != fixed {
                    let file = inner.config.as_ref().map(|found| found.file.to_string_lossy().to_string()).unwrap_or_default();
                    return Err(refused(OUTPUT_FIXED.replace("{file}", &file)));
                }
                Ok(fixed)
            }
            (_, named) if said.is_empty() => named.ok_or_else(|| invalid("the output folder is not said")),
            _ => Ok(path_of(&base, said)),
        }
    }

    /// why the connections chosen for a side are not accounts of one database ("" when they are, or when
    /// there is one): each reaches an environment, told by its url
    fn environment_problem(inner: &Inner, side: &str) -> String {
        let mut seen: Vec<(String, &str)> = Vec::new();
        for slot in inner.slot_list.iter().filter(|slot| slot.side == side) {
            let key = environment_key(&slot.connection.config.url);
            if !seen.iter().any(|(one, _)| *one == key) {
                seen.push((key, slot.connection.config.name.as_str()));
            }
        }
        if seen.len() < 2 {
            return String::new();
        }
        format!(
            "the connections of the {side} do not reach one environment: {} reaches {}, {} reaches {}. Several connections of one side are accounts of the same database",
            seen[0].1, seen[0].0, seen[1].1, seen[1].0
        )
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
            "placeholder/list" => Ok(crate::config::placeholder_list()),
            "setup/get" => Ok(self.setup_view()),
            "config/state" => Ok(self.lock().config.as_ref().map(Found::view).unwrap_or(Value::Null)),
            "config/open" => self.config_open(param),
            "folder/create" => self.folder_create(param),
            "library/scan" => {
                self.library_read();
                // a connection under a side whose file is gone, or is no connection file any more, is taken out
                let gone = self.slot_gone_drop();
                let mut setup = self.setup_view();
                setup["goneList"] = json!(gone);
                Ok(setup)
            }
            "connection/list/add" => self.connection_list_add(param),
            "connection/file/get" => self.connection_file_get(param),
            "connection/file/update" => self.connection_file_update(param),
            "connection/file/copy" => self.connection_file_copy(param),
            "connection/file/delete" => self.connection_file_delete(param),
            "connection/draft/environment/list" => self.connection_draft_environment_list(param),
            "connection/draft/signin/start" => self.connection_draft_signin_start(param),
            "connection/draft/signin/poll" => self.connection_draft_signin_poll(param),
            "plan/open" => self.plan_open(param),
            "plan/choose" => self.plan_choose(param),
            "plan/close" => self.plan_close(),
            "plan/view" => { let inner = self.lock(); crate::plan_view::plan_view(param, inner.plan_file.as_ref().zip(inner.chosen.as_ref().map(|chosen| &chosen.plan_run)), inner.run.as_ref().map(|run| run.out_dir.as_path()), inner.examined.as_deref()) }
            "connection/add" => self.connection_add(param),
            "connection/remove" => {
                self.run_none()?;
                let id = param_need(param, "id")?;
                self.lock().slot_list.retain(|slot| slot.id != id);
                Ok(self.setup_view())
            }
            "connection/draft/test" => self.connection_draft_test(param),
            "connection/create" => self.connection_create(param),
            "connection/secret/set" => self.connection_secret_set(param),
            // how much a run asks of it: workerPerConnection, rowsPerRequest (auto | a number), for as long as the window is open
            "connection/option/set" => {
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
            // the demonstration: apart, and a client of the apis above (src/demo/)
            #[cfg(feature = "demo")]
            demo if demo.starts_with("demo/") => crate::demo::call(self, demo, param),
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
        out["path"] = json!(slot.path);
        out["environment"] = json!(environment_key(&slot.connection.config.url));
        out["lack"] = json!(slot.connection.lack());
        out["secretGiven"] = json!(["password", "clientSecret", "token", "refreshToken"].iter().filter(|key| slot.connection.secret_get(key).is_some()).collect::<Vec<_>>());
        out["who"] = slot.who.clone().unwrap_or(Value::Null);
        out["error"] = json!(slot.error);
        out["apiVersionFound"] = json!(slot.api_version_found);
        out
    }

    /// the connections under a side whose file is no longer a connection file there: taken out, their names said
    fn slot_gone_drop(&self) -> Vec<String> {
        let mut inner = self.lock();
        let mut gone = Vec::new();
        inner.slot_list.retain(|slot| {
            let is_there = slot.path.is_empty() || connection_file_open(&slot.path).is_ok();
            if !is_there {
                gone.push(slot.connection.config.name.clone());
            }
            is_there
        });
        gone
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
                // the folder its runs are written into, as its file says it (none: its name)
                "outputFolder": file.output_folder,
                "version": run["version"], "hash": chosen.plan_hash,
                "sideName": { "source": run["source"]["name"], "target": run["target"]["name"] },
                "option": run["option"],
                // each with the folder its workbook goes into, when its plan file names one (outputFolder of the action)
                "actionList": chosen.compiled.action_list.iter().map(|spec| {
                    let mut one = spec.summary();
                    // (its placeholders filled in but the run's, which is not started; as written when one is wrong)
                    one["outputFolder"] = json!(Self::action_output_dir(inner, file, chosen, spec, "${run}").unwrap_or_else(|_| file.action_output_folder(run["version"]["number"].as_i64(), &spec.id)));
                    one
                }).collect::<Vec<_>>(),
                "leftOutList": chosen.compiled.left_out_list,
                "problemList": chosen.compiled.problem_list,
                "noteList": chosen.note_list,
                "errorCount": chosen.compiled.error_count(),
                "warningCount": chosen.compiled.warning_count(),
            })
        });
        json!({
            // integrity: of a pack, whether it is locked and holds to its lock (pack_lock.rs); null of a plan file (yaml);
            // source: check-plan of a plan as the app keeps it (check_plan.rs), else ""
            "file": { "path": file.path, "name": file.file_name, "hash": file.file_hash, "container": file.container, "source": file.source, "manifest": file.manifest,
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

    /// what is set so far (the plan file and the plan chosen, the connections of each side, the workers a
    /// run of them would have, whether a run is open) and what there is to choose from (library)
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
        let config = inner.config.as_ref().and_then(|found| found.config.as_ref());
        json!({
            "plan": Self::plan_view(&inner),
            "connectionList": connection_list,
            "workerPlan": plan,
            "isRunOpen": inner.run.is_some(),
            // the config file found at launch (config.rs Found::view); null: none
            "config": inner.config.as_ref().map(Found::view),
            "library": Self::library_view(&inner),
            // the output folder of the first page: field shown | fixed | hidden; dir: what it starts with
            // (null: none said); base: what a relative path typed there is relative to
            "output": {
                "field": config.map(|config| config.output_field.clone()).unwrap_or_else(|| "shown".into()),
                "dir": config.and_then(|config| config.output.as_ref()).map(|output| output.path.to_string_lossy().to_string()),
                "base": Self::base_of(&inner).to_string_lossy(),
            },
            // several connections of a side are accounts of one database: said when they are not
            "environmentProblem": { "source": Self::environment_problem(&inner, "source"), "target": Self::environment_problem(&inner, "target") },
            "excelSameCell": config.map(|config| config.excel_same_cell.said()).unwrap_or("value"),
            // the workbook of a check item written as it ends: on, unless the config file says no
            "autoExcel": config.is_none_or(|config| config.is_auto_excel),
        })
    }

    // ---------- the plan

    /// a plan file chosen: one of the list, or any other (then listed with them for as long as the window is
    /// open). id (kind, version): which plan of it; a file holding one plan needs none
    fn plan_open(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let path = {
            let inner = self.lock();
            path_of(&Self::base_of(&inner), param_need(param, "path")?)
        };
        let whole = path.to_string_lossy().to_string();
        let file = plan_file_open(&whole)?;
        // a file holding one plan needs no choice: its latest version is chosen
        let only = if file.plan_key_list.len() == 1 { file.plan_key_list.first().cloned() } else { None };
        let said = Some(param_text(param, "id")).filter(|id| !id.is_empty()).map(|id| {
            let kind = file.plan_key_list.iter().find(|(kind, one)| one == id && (param_text(param, "kind").is_empty() || kind == param_text(param, "kind"))).map(|(kind, _)| kind.clone());
            (kind, id.to_string())
        });
        {
            let mut inner = self.lock();
            inner.chosen = None;
            inner.plan_file = Some(file);
            let is_listed = list_at(&inner.library, "planList").iter().chain(inner.extra_plan.iter()).any(|one| text_at(one, "path") == whole);
            if !is_listed {
                inner.extra_plan.push(extra_view(&path));
            }
        }
        let chosen = match said {
            Some((Some(kind), id)) => Some((kind, id)),
            Some((None, id)) => return Err(not_found(format!("the plan file holds no plan {id}"))),
            None => only,
        };
        if let Some((kind, id)) = chosen {
            let mut choose = json!({ "kind": kind, "id": id });
            if let Some(version) = param.get("version").filter(|version| !version.is_null()) {
                choose["version"] = version.clone();
            }
            return self.plan_choose(&choose);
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
        let mut compiled = plan_compile(&plan_run);
        // of a plan as the app keeps it: the actions its file alone cannot say are left out too, each with why
        compiled.left_out_list.extend(file.left_out_list.iter().cloned());
        inner.chosen = Some(Chosen { kind, id, plan_hash: plan_hash(&plan_run), plan_run, compiled, registry, note_list });
        drop(inner);
        Ok(self.setup_view())
    }

    // ---------- connections

    fn slot_connection(&self, id: &str) -> Result<Arc<Connection>> {
        self.lock().slot_list.iter().find(|slot| slot.id == id).map(|slot| Arc::clone(&slot.connection)).ok_or_else(|| not_found("no such connection is chosen"))
    }

    /// A connection chosen for a side: a file of the list, any other file (then listed with them), or one
    /// the plan file carries. **The secrets a file of the connection folder carries are used** (who put it
    /// there put them into it so that nobody types them); those of a file chosen from elsewhere are left
    /// in it, and a person types them
    fn connection_add(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let side = param_need(param, "side")?.to_string();
        side_check(&side)?;
        let (config, secret, path): (ConnectionConfig, SecretMap, Option<PathBuf>) = if !param_text(param, "carried").is_empty() {
            let key = param_text(param, "carried");
            let inner = self.lock();
            let Some(file) = &inner.plan_file else { return Err(conflict("no plan file is open")) };
            let found = file.connection_list.iter().find(|raw| text_at(raw, "key") == key).ok_or_else(|| not_found(format!("the plan file carries no connection {key}")))?;
            let mut config = connection_of_resource(found, &file.file_name)?;
            config.text = text_without_secret(found);
            (config, SecretMap::new(), None)
        } else {
            let (path, is_of_folder) = {
                let inner = self.lock();
                let path = path_of(&Self::base_of(&inner), param_need(param, "path")?);
                let folder = inner.config.as_ref().and_then(|found| found.config.as_ref()).map(|config| config.connection.path.clone());
                let is_of_folder = folder.is_some_and(|folder| is_inside(&path, &folder));
                (path, is_of_folder)
            };
            let (config, secret) = connection_file_open(&path.to_string_lossy())?;
            (config, if is_of_folder { secret } else { SecretMap::new() }, Some(path))
        };
        let whole = path.as_ref().map(|path| path.to_string_lossy().to_string()).unwrap_or_default();
        // what the sign-in of a connection just made left is its own, when it is of the same account
        let mut secret = secret;
        for (key, value) in self.draft_secret_for(&config.auth) {
            secret.entry(key).or_insert_with(|| value.as_str().unwrap_or("").to_string());
        }
        let mut inner = self.lock();
        // a connection file stands under one side at a time: under the other, it is taken out there first
        if let Some(other) = inner.slot_list.iter().find(|slot| !whole.is_empty() && slot.path == whole && slot.side != side) {
            return Err(conflict(format!("the connection {} is under the {}: take it out there first (a connection is under one side at a time; a copy of its file is another connection)", config.name, other.side)));
        }
        let is_chosen = inner.slot_list.iter().any(|slot| {
            slot.side == side && ((!whole.is_empty() && slot.path == whole) || (slot.connection.config.url == config.url && slot.connection.config.user_text() == config.user_text() && slot.connection.config.name == config.name))
        });
        if is_chosen {
            // its file ticked twice, or another file of the same account: several of a side are different accounts
            return Err(conflict(format!("the connection {} is chosen for the {side} already (the same account of the same database): several connections of one side are different accounts", config.name)));
        }
        if let Some(path) = &path {
            let is_listed = list_at(&inner.library, "connectionList").iter().chain(inner.extra_connection.iter()).any(|one| text_at(one, "path") == whole);
            if !is_listed {
                inner.extra_connection.push(extra_view(path));
            }
        }
        inner.slot_list.push(Slot { id: id_new(), side, path: whole, connection: Arc::new(Connection::new(config, secret)), who: None, error: String::new(), api_version_found: String::new() });
        drop(inner);
        Ok(self.setup_view())
    }

    // ---------- a connection made here (connection_new.rs)

    /// a connection being made, tried before it is written: who it reaches its database as
    fn connection_draft_test(&self, param: &Value) -> Result<Value> {
        let data = crate::connection_new::said_check(param.get("connection").unwrap_or(&Value::Null))?;
        let mut secret = crate::connection_new::secret_check(&data, param.get("secret"))?;
        // of a file of the list being changed (path): what its file keeps to sign in with stands for what is not typed
        if !param_text(param, "path").is_empty() {
            for (key, value) in self.connection_file_secret(param)? {
                secret.entry(key).or_insert(value);
            }
        }
        let connection = Arc::new(crate::connection_new::connection_of(&data, secret)?);
        let lack = connection.lack();
        if !lack.is_empty() {
            return Err(invalid(format!("the connection cannot be asked yet: {lack}")));
        }
        match who_ask(&connection) {
            Ok(who) => Ok(json!({ "who": who, "environment": environment_key(&connection.config.url) })),
            // not answered in the version of the Web API said: when another is, it is said (not refused), to be taken
            Err(error) => match connection_file::api_version_probe(&connection, &error) {
                Some(found) => Ok(json!({ "who": null, "error": error.message, "apiVersionFound": found })),
                None => Err(external(error.message)),
            },
        }
    }

    /// A connection made here written as a connection file: into the connection folder of the config file
    /// under a file name of the person's own (fileName; none: made of its name), or wherever path says.
    /// isSecretKept: what it signs in with is written into the file, in clear; else typed each time
    fn connection_create(&self, param: &Value) -> Result<Value> {
        let data = crate::connection_new::said_check(param.get("connection").unwrap_or(&Value::Null))?;
        let secret = crate::connection_new::secret_check(&data, param.get("secret"))?;
        let is_kept = param.get("isSecretKept").and_then(Value::as_bool).unwrap_or(false);
        let (path, is_of_folder) = {
            let inner = self.lock();
            let folder = inner.config.as_ref().filter(|found| found.is_sound()).and_then(|found| found.config.as_ref()).map(|config| config.connection.path.clone());
            if !param_text(param, "path").is_empty() {
                let path = path_of(&Self::base_of(&inner), param_text(param, "path"));
                let name = crate::connection_new::file_name_check(&path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default())?;
                let path = path.with_file_name(name);
                let is_of_folder = folder.as_ref().is_some_and(|folder| is_inside(&path, folder));
                (path, is_of_folder)
            } else {
                let Some(folder) = folder else { return Err(invalid("no config file names a folder of connections: choose where the file is saved")) };
                let said = param_text(param, "fileName");
                let name = if said.is_empty() { crate::connection_new::file_name_default(text_at(&data, "name")) } else { crate::connection_new::file_name_check(said)? };
                (folder.join(name), true)
            }
        };
        if path.exists() {
            return Err(conflict(format!("{} is there already: give the file another name", path.display())));
        }
        let mut kept = if is_kept { secret.clone() } else { SecretMap::new() };
        if is_kept {
            // what a sign-in on Microsoft's page left for it is kept with the rest
            for (key, value) in self.draft_secret_for(&data["auth"]) {
                kept.insert(key, value.as_str().unwrap_or("").to_string());
            }
        }
        let text = crate::connection_new::file_text(&data, &id_new(), &kept)?;
        output::file_write(&path, text.as_bytes())?;
        if !is_of_folder {
            self.lock().extra_connection.push(extra_view(&path));
        }
        self.library_read();
        Ok(json!({ "path": path.to_string_lossy(), "file": path.file_name().map(|name| name.to_string_lossy().to_string()), "isSecretKept": is_kept && !secret.is_empty(), "isOfFolder": is_of_folder, "setup": self.setup_view() }))
    }

    // ---------- the config file followed, a folder prepared

    /// another config file followed from now on (its folder said: the file in it): what was chosen is let go
    fn config_open(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let said = path_of(&base_dir(), param_need(param, "path")?);
        let file = if said.is_dir() { said.join(crate::config::FILE_NAME) } else { said };
        {
            let mut inner = self.lock();
            inner.plan_file = None;
            inner.chosen = None;
            inner.slot_list.clear();
            inner.extra_plan.clear();
            inner.extra_connection.clear();
        }
        self.config_load(Some(crate::config::read(&file, "chosen")));
        Ok(self.setup_view())
    }

    /// A folder for the tool prepared (doc/chk_impl_exec_tool.md#a-folder-prepared): its folders made, its
    /// config file written with every key said above it; only the tool itself is then missing from it.
    /// Never over a folder that holds a config file already
    fn folder_create(&self, param: &Value) -> Result<Value> {
        let dir = path_of(&base_dir(), param_need(param, "dir")?);
        let file = dir.join(crate::config::FILE_NAME);
        if file.exists() {
            return Err(conflict(format!("{} holds a {} already: a folder is prepared where there is none, and nothing of a folder is replaced", dir.display(), crate::config::FILE_NAME)));
        }
        if dir.is_file() {
            return Err(invalid(format!("{} is a file: a folder is prepared", dir.display())));
        }
        let folder = |key: &str, default: &str| -> String { Some(param_text(param, key)).filter(|said| !said.is_empty()).unwrap_or(default).to_string() };
        let (connection, plan, out) = (folder("connectionFolder", "connection"), folder("planFolder", "plan"), folder("outputFolder", "output"));
        let field = folder("outputFolderField", "shown");
        if !crate::config::OUTPUT_FIELD_LIST.contains(&field.as_str()) {
            return Err(invalid(format!("outputFolderField is {}, not {field}", crate::config::OUTPUT_FIELD_LIST.join(", "))));
        }
        let same_cell = dmt_check::sides_excel::SameCell::of(param.get("excelSameCell"))?;
        let mut folder_list = Vec::new();
        for (key, said) in [("connectionFolder", &connection), ("planFolder", &plan), ("outputFolder", &out)] {
            let path = path_of(&dir, said);
            if path.is_file() {
                return Err(invalid(format!("{key} names {said}, which is a file")));
            }
            std::fs::create_dir_all(&path).map_err(|error| external(format!("the folder {} could not be made: {error}", path.display())))?;
            folder_list.push(json!({ "key": key, "said": said, "path": path.to_string_lossy() }));
        }
        let text = crate::config::config_text(&crate::config::ConfigSaid {
            description: param_text(param, "description"),
            connection_folder: &connection,
            plan_folder: &plan,
            output_folder: &out,
            output_field: &field,
            excel_same_cell: same_cell,
            is_auto_excel: param.get("autoExcel").and_then(Value::as_bool).unwrap_or(true),
        });
        output::file_write(&file, text.as_bytes())?;
        Ok(json!({ "dir": dir.to_string_lossy(), "file": file.to_string_lossy(), "folderList": folder_list }))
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
        // a database that does not answer the version of the Web API its file says is asked the others: the
        // one it answers is said with the refusal, to be put into its file
        let mut found = String::new();
        let answer = if lack.is_empty() {
            who_ask(&connection).map_err(|error| {
                found = connection_file::api_version_probe(&connection, &error).unwrap_or_default();
                error.message
            })
        } else {
            Err(format!("the connection {} cannot be asked yet: {lack}", connection.config.name))
        };
        let mut inner = self.lock();
        if let Some(slot) = inner.slot_list.iter_mut().find(|slot| slot.id == id) {
            slot.api_version_found = found;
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

    /// what a folder of a run says of itself, for whoever may go on with it
    fn run_said(inner: &Inner, path: &Path, manifest: &Value) -> Value {
        let hash = text_at(&manifest["plan"], "hash");
        let mut done = 0;
        for one in list_at(manifest, "actionList") {
            if let Ok(result) = output::yaml_file_read(&path.join(text_at(one, "folder")).join(output::RESULT_NAME)) {
                if text_at(&result, "state") == "done" && text_at(&result["plan"], "hash") == hash {
                    done += 1;
                }
            }
        }
        let count = list_at(manifest, "actionList").len();
        json!({
            "path": path.to_string_lossy(), "name": path.file_name().map(|name| name.to_string_lossy().to_string()),
            "id": manifest["id"], "timeCreated": manifest["timeCreated"], "planName": manifest["plan"]["name"], "planHash": hash,
            "version": manifest["plan"]["version"].get("number"), "alias": manifest["plan"]["version"].get("alias"),
            "actionCount": count, "actionDoneCount": done, "isComplete": count > 0 && done == count,
            "isSamePlan": inner.chosen.as_ref().is_some_and(|chosen| chosen.plan_hash == hash),
        })
    }

    /// the place of the plan chosen among the plans listed on the first page (those of the folder, then those
    /// chosen from elsewhere), from 1; a plan that is not listed is the first and only
    fn plan_index(inner: &Inner) -> i64 {
        let (Some(file), Some(chosen)) = (inner.plan_file.as_ref(), inner.chosen.as_ref()) else { return 1 };
        let mut index = 0;
        for listed in list_at(&Self::library_view(inner), "planList") {
            for plan in list_at(listed, "planList") {
                index += 1;
                if text_at(listed, "path") == file.path && text_at(plan, "id") == chosen.id {
                    return index;
                }
            }
        }
        1
    }

    /// what the placeholders of the folder of a plan stand for (doc/chk_impl_exec_tool.md#placeholders-of-a-path)
    fn plan_var_list(inner: &Inner, chosen: &Chosen) -> Vec<(&'static str, PathValue)> {
        let run = &chosen.plan_run;
        crate::config::plan_var_list(Self::plan_index(inner), text_at(&run["plan"], "name"), &chosen.id, run["version"]["number"].as_i64().unwrap_or(1))
    }

    /// what the placeholders of the folder of a check item stand for; run: the name of the folder of the run
    fn action_var_list(inner: &Inner, chosen: &Chosen, spec: &crate::compile::ActionSpec, run: &str) -> Vec<(&'static str, PathValue)> {
        let plan_run = &chosen.plan_run;
        crate::config::action_var_list(&crate::config::ActionSaid {
            index: spec.order as i64,
            name: &spec.name,
            id: &spec.id,
            kind: &spec.kind,
            source_table: &spec.source.logical,
            target_table: &spec.target.logical,
            plan: text_at(&plan_run["plan"], "name"),
            plan_index: Self::plan_index(inner),
            version: plan_run["version"]["number"].as_i64().unwrap_or(1),
            run,
        })
    }

    /// the folder a check item names for what is written of it for people, its placeholders filled in
    /// ("": it names none); refused when a placeholder of it is wrong, saying whose it is
    fn action_output_dir(inner: &Inner, file: &PlanFile, chosen: &Chosen, spec: &crate::compile::ActionSpec, run: &str) -> Result<String> {
        let said = file.action_output_folder(chosen.plan_run["version"]["number"].as_i64(), &spec.id);
        if said.is_empty() {
            return Ok(said);
        }
        path_expand(&said, &Self::action_var_list(inner, chosen, spec, run)).map_err(|why| invalid(format!("the folder of the results of the check item {} is not one: {why}", spec.name)))
    }

    /// The folder of a check item run alone, in which each of its runs is a new folder: the one it names in
    /// its plan file (its placeholders filled in; relative to the output folder), else a folder of its own in
    /// the folder of its plan, named by its place in the plan and its name (`03.取引先担当者`)
    fn only_dir(&self, file: &PlanFile, spec: &crate::compile::ActionSpec, plan_dir: &Path, root: Option<&Path>, run: &str) -> Result<PathBuf> {
        let inner = self.lock();
        let Some(chosen) = inner.chosen.as_ref() else { return Err(conflict("no plan is chosen")) };
        let said = Self::action_output_dir(&inner, file, chosen, spec, run)?;
        Ok(match (said.is_empty(), root) {
            (false, Some(root)) => path_of(root, &said),
            _ => plan_dir.join(format!("{:02}.{}", spec.order, Some(folder_name_safe(&spec.name)).filter(|name| !name.is_empty()).unwrap_or_else(|| spec.id.clone()))),
        })
    }

    /// the folder of the plan chosen under an output folder (none chosen: null), the placeholders of the one its
    /// file says filled in; refused when one of them is wrong
    fn plan_dir(inner: &Inner, root: &Path) -> Result<Option<PathBuf>> {
        let (Some(file), Some(chosen)) = (inner.plan_file.as_ref(), inner.chosen.as_ref()) else { return Ok(None) };
        let said = path_expand(&file.output_folder, &Self::plan_var_list(inner, chosen)).map_err(|why| invalid(format!("the folder of the results of the plan is not one: {why}")))?;
        Ok(Some(plan_dir_of(root, &said, text_at(&chosen.plan_run["plan"], "name"), &chosen.id)))
    }

    /// Where a run started now would be written: the output folder (path: the one typed; none: the one of
    /// the config file), the folder of the plan chosen under it, the name a run started now would have;
    /// and the last run of the plan there, which may be gone on with when it is of this plan and not complete
    fn output_check(&self, param: &Value) -> Result<Value> {
        let root = self.output_root(param_text(param, "path"))?;
        if root.is_file() {
            return Err(invalid(format!("{} is a file: the results are written into a folder", root.display())));
        }
        // of one check item run alone (actionId): the folder of that check item, in which its runs are
        let only_id = param_text(param, "actionId").to_string();
        let only_dir = if only_id.is_empty() {
            None
        } else {
            let (file, spec, plan_dir) = {
                let inner = self.lock();
                let (Some(file), Some(chosen)) = (inner.plan_file.clone(), inner.chosen.as_ref()) else { return Err(conflict("no plan is chosen")) };
                let Some(spec) = chosen.compiled.action_list.iter().find(|spec| spec.id == only_id).cloned() else { return Err(not_found(format!("the plan has no check item {only_id} that runs"))) };
                let Some(plan_dir) = Self::plan_dir(&inner, &root)? else { return Err(conflict("no plan is chosen")) };
                (file, spec, plan_dir)
            };
            Some(self.only_dir(&file, &spec, &plan_dir, Some(&root), &run_folder_name(&chrono::Local::now()))?)
        };
        let inner = self.lock();
        let plan_dir = match only_dir {
            Some(dir) => Some(dir),
            None => Self::plan_dir(&inner, &root)?,
        };
        // the folder of every check item too: one that is no folder is said before anything is started
        if let (Some(file), Some(chosen)) = (inner.plan_file.as_ref(), inner.chosen.as_ref()) {
            for spec in &chosen.compiled.action_list {
                Self::action_output_dir(&inner, file, chosen, spec, "run")?;
            }
        }
        let mut out = json!({
            "actionId": only_id,
            "root": root.to_string_lossy(), "rootState": if root.is_dir() { "folder" } else { "new" },
            "planDir": plan_dir.as_ref().map(|dir| dir.to_string_lossy().to_string()),
            "runFolderExample": run_folder_name(&chrono::Local::now()),
            "lastRun": null,
        });
        if let Some(plan_dir) = plan_dir.filter(|dir| dir.is_dir()) {
            let mut run_list: Vec<PathBuf> = std::fs::read_dir(&plan_dir).into_iter().flatten().filter_map(|entry| entry.ok().map(|entry| entry.path())).filter(|path| path.join(output::MANIFEST_NAME).is_file()).collect();
            run_list.sort();
            // the last run there of what would be run now: of every check item, or of this one alone
            let last = run_list.iter().rev().filter_map(|path| output::manifest_read(path).ok().map(|manifest| (path, manifest))).find(|(_, manifest)| text_at(&manifest["only"], "id") == only_id);
            if let Some((last, manifest)) = last {
                out["lastRun"] = Self::run_said(&inner, last, &manifest);
            }
        }
        Ok(out)
    }

    /// A run started: a new folder of the folder of the plan under the output folder (outDir: the one
    /// typed; none: the one of the config file), named by its time. runDir: exactly that folder instead,
    /// a run of this plan found there gone on with (the command line and its tests; *Go on with it*)
    fn run_start(&self, param: &Value) -> Result<Value> {
        self.run_none()?;
        let exact = {
            let inner = self.lock();
            if let Some(found) = inner.config.as_ref().filter(|found| !found.is_sound()) {
                return Err(refused(Self::config_wrong_said(found)));
            }
            Some(param_text(param, "runDir")).filter(|said| !said.is_empty()).map(|said| path_of(&Self::base_of(&inner), said))
        };
        let root = if exact.is_none() { Some(self.output_root(param_text(param, "outDir"))?) } else { None };
        if let Some(root) = root.as_ref().filter(|root| root.is_file()) {
            return Err(invalid(format!("{} is a file: the results are written into a folder", root.display())));
        }
        let worker_count = param.get("workerCount").and_then(Value::as_u64).map(|count| count as usize);
        // what the run is made of, taken out of what is set; nothing is held while the databases are asked
        let (plan_file, plan_run, hash, mut compiled, registry, note_list, slot_list, plan_dir, is_config) = {
            let inner = self.lock();
            let (Some(file), Some(chosen)) = (&inner.plan_file, &inner.chosen) else { return Err(conflict("no plan is chosen")) };
            if chosen.compiled.error_count() > 0 {
                return Err(invalid(format!("the plan has {} errors: it does not run until it has none", chosen.compiled.error_count())));
            }
            if chosen.compiled.action_list.is_empty() {
                return Err(invalid("the plan has no action that runs"));
            }
            for side in ["source", "target"] {
                let problem = Self::environment_problem(&inner, side);
                if !problem.is_empty() {
                    return Err(invalid(problem));
                }
            }
            let slot_list: Vec<(String, String, Arc<Connection>)> = inner.slot_list.iter().map(|slot| (slot.id.clone(), slot.side.clone(), Arc::clone(&slot.connection))).collect();
            let plan_dir = match root.as_ref() {
                Some(root) => Self::plan_dir(&inner, root)?,
                None => None,
            };
            (file.clone(), chosen.plan_run.clone(), chosen.plan_hash.clone(), chosen.compiled.clone(), chosen.registry.clone(), chosen.note_list.clone(), slot_list, plan_dir, inner.config.is_some())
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
        // exactly a folder: new, empty, or a run of this plan gone on with; where a config file says where
        // the results go, only a run found there
        let state = match &exact {
            Some(dir) => folder_state(dir)?.0,
            None => "new",
        };
        if state == "taken" {
            return Err(conflict(format!("{} is not empty: a run is written into a folder that is empty, or not there yet", exact.as_deref().unwrap_or(Path::new("")).display())));
        }
        if is_config && exact.is_some() && state != "run" {
            return Err(refused("a run is written where the config file says: only a run found in its folder is gone on with there"));
        }
        // One check item alone (actionId; of a run gone on with: the one its manifest says): the run holds that
        // check item and no other, the first and only of it, and says which one of its plan it is
        let only_kept = match (&exact, state) {
            (Some(dir), "run") => Some(output::manifest_read(dir).ok().map(|manifest| manifest["only"].clone()).unwrap_or(Value::Null)),
            _ => None,
        };
        let only_said = match &only_kept {
            Some(kept) => text_at(kept, "id").to_string(),
            None => param_text(param, "actionId").to_string(),
        };
        // (in the folder of its check item: one the tool placed, not one named whole by runDir)
        let is_in_item_folder = match &only_kept {
            Some(kept) => kept["isInItemFolder"] == json!(true),
            None => exact.is_none(),
        };
        let mut only: Option<(crate::compile::ActionSpec, Value)> = None;
        if !only_said.is_empty() {
            let count = compiled.action_list.len();
            let Some(found) = compiled.action_list.iter().find(|spec| spec.id == only_said).cloned() else {
                return Err(not_found(format!("the plan has no check item {only_said} that runs")));
            };
            let mut alone = found.clone();
            alone.order = 1;
            compiled.action_list = vec![alone];
            let said = json!({ "id": found.id, "order": found.order, "count": count, "name": found.name, "isInItemFolder": is_in_item_folder });
            only = Some((found, said));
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
        // several connections of a side are accounts of one database: each said which organization it reached
        for side in ["source", "target"] {
            let said: Vec<(&str, &str)> = list_at(&who, side).iter().map(|one| (text_at(one, "connection"), text_at(one, "organizationId"))).filter(|(_, organization)| !organization.is_empty()).collect();
            if let Some(other) = said.iter().find(|(_, organization)| *organization != said[0].1) {
                return Err(refused(format!(
                    "the connections of the {side} reach different environments: {} reached the organization {}, {} the organization {}. Several connections of one side are accounts of the same database",
                    said[0].0, said[0].1, other.0, other.1
                )));
            }
        }
        let out_dir = match (exact, plan_dir, &only) {
            (Some(dir), _, _) => dir,
            (None, Some(plan_dir), None) => run_folder_new(&plan_dir),
            // one check item alone: into a folder of its own, a new folder a run as ever
            (None, Some(plan_dir), Some((spec, _))) => {
                let stamp = run_folder_name(&chrono::Local::now());
                let item_dir = self.only_dir(&plan_file, spec, &plan_dir, root.as_deref(), &stamp)?;
                run_folder_at(&item_dir, &stamp)
            }
            (None, None, _) => return Err(conflict("no plan is chosen")),
        };
        let of_side = |side: &str| -> Vec<Arc<Connection>> { slot_list.iter().filter(|(_, one, _)| one == side).map(|(_, _, connection)| Arc::clone(connection)).collect() };
        // the workbook of a check item written as it ends (autoExcel: as said, else as the config file says, else
        // on): into the folder the check item names in its plan file, relative to the output folder (with none,
        // a run in a folder chosen by hand: to that folder), else into export/ of the run
        let auto_excel = {
            let inner = self.lock();
            let config = inner.config.as_ref().and_then(|found| found.config.as_ref());
            let is_on = param.get("autoExcel").and_then(Value::as_bool).unwrap_or_else(|| config.is_none_or(|config| config.is_auto_excel));
            let language = dmt_check::sides_excel::language_check(param.get("language").filter(|said| !said.is_null())).map(str::to_string).unwrap_or_else(|_| "ja".into());
            // the folder each check item names, its placeholders filled in (the run's: the name of its folder)
            let run_name = out_dir.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default();
            let mut folder_by = std::collections::HashMap::new();
            if let (true, Some(chosen)) = (is_on, inner.chosen.as_ref()) {
                for spec in &compiled.action_list {
                    // a check item run alone, in its own folder: its workbook beside the folder of the run there
                    if let (Some((found, _)), true, Some(item_dir)) = (&only, is_in_item_folder, out_dir.parent()) {
                        folder_by.insert(found.id.clone(), item_dir.to_string_lossy().to_string());
                        continue;
                    }
                    // (one run alone elsewhere: as it stands in its plan, its place there)
                    let spec = only.as_ref().map(|(found, _)| found).filter(|found| found.id == spec.id).unwrap_or(spec);
                    let folder = Self::action_output_dir(&inner, &plan_file, chosen, spec, &run_name)?;
                    if !folder.is_empty() {
                        folder_by.insert(spec.id.clone(), folder);
                    }
                }
            }
            let root = root.clone().or_else(|| config.and_then(|config| config.output.as_ref()).map(|output| output.path.clone())).unwrap_or_else(|| out_dir.clone());
            is_on.then(|| crate::engine::AutoExcel { language, same_cell: config.map(|config| config.excel_same_cell).unwrap_or(dmt_check::sides_excel::SameCell::Value), root, folder_by })
        };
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
            auto_excel,
            only: only.as_ref().map(|(_, said)| said.clone()),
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

    /// what a run found written for people: one workbook (a sheet a check item), a workbook each, or one
    /// JSON file; where path says, else into export/ of the run under the time it is written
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
        let (base, same_cell_default) = {
            let inner = self.lock();
            (Self::base_of(&inner), inner.config.as_ref().and_then(|found| found.config.as_ref()).map(|config| config.excel_same_cell))
        };
        let same_cell = match param.get("sameCell").filter(|said| !said.is_null()) {
            Some(said) => dmt_check::sides_excel::SameCell::of(Some(said))?,
            None => same_cell_default.unwrap_or(dmt_check::sides_excel::SameCell::Value),
        };
        let asked = ExportAsked {
            format: Some(param_text(param, "format")).filter(|said| !said.is_empty()).unwrap_or("xlsx").to_string(),
            is_separate: param_text(param, "mode") == "separate",
            order_list: param.get("orderList").and_then(Value::as_array).map(|list| list.iter().filter_map(Value::as_u64).map(|order| order as usize).collect()),
            language: dmt_check::sides_excel::language_check(param.get("language").filter(|said| !said.is_null()))?.to_string(),
            same_cell,
            path: Some(param_text(param, "path")).filter(|said| !said.is_empty()).map(|said| path_of(&base, said)),
            row_max: param.get("rowMax").and_then(Value::as_u64).map(|count| count as usize),
            name_prefix: String::new(),
        };
        export(&out_dir, &asked)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// the answer of an api: its data, or what it refused
    fn ask(api: &Api, name: &str, param: Value) -> std::result::Result<Value, (i64, String)> {
        let answer = api.call(name, &param);
        if answer["code"] == json!(0) { Ok(answer["data"].clone()) } else { Err((answer["code"].as_i64().unwrap_or(0), text_at(&answer, "message").to_string())) }
    }

    fn connection_said(name: &str, url: &str) -> Value {
        json!({ "name": name, "url": url, "auth": { "kind": "ntlm", "domain": "CORP", "user": "migrator" } })
    }

    const PLAN: &str = "format: dmt.check-input/1\nkind: versioned-plan\nid: p1\nname: マスタ比較\noutputFolder: 01.マスタ比較/郵便番号\nversionList:\n- plan:\n    name: マスタ比較\n    source: { name: 旧 }\n    target: { name: 新 }\n    actionList: []\n";

    /// The connection files of the list, changed from the first page: one read to be changed (never its
    /// secret), renamed, copied, removed; the connection under a side follows its file; a file stands under
    /// one side at a time; a file removed by hand is taken out when the folders are read again
    #[test]
    fn connection_files_are_changed_from_the_list() {
        let dir = std::env::temp_dir().join(format!("chkexec-test-api-files-{}", id_new()));
        let api = Api::new();
        ask(&api, "folder/create", json!({ "dir": dir.to_string_lossy(), "connectionFolder": "c", "planFolder": "p", "outputFolder": "o" })).unwrap();
        ask(&api, "config/open", json!({ "path": dir.to_string_lossy() })).unwrap();
        let made = ask(&api, "connection/create", json!({ "connection": connection_said("移行元 A", "http://crm.example/org"), "secret": { "password": "in-the-file" }, "isSecretKept": true })).unwrap();
        let path = text_at(&made, "path").to_string();
        // read to be changed: what its file says, which secrets it keeps, never one of them
        let got = ask(&api, "connection/file/get", json!({ "path": path })).unwrap();
        assert_eq!((text_at(&got["connection"], "name"), text_at(&got["connection"]["auth"], "user"), got["secretKept"].clone()), ("移行元 A", "migrator", json!(["password"])));
        assert!(!got.to_string().contains("in-the-file"));
        assert!(ask(&api, "connection/file/get", json!({ "path": dir.join("config.yaml").to_string_lossy() })).unwrap_err().1.contains("no connection file of the list"));

        // under the source; the same file is not put under the target too, a copy of it is
        let setup = ask(&api, "connection/add", json!({ "side": "source", "path": path })).unwrap();
        let slot_id = text_at(&setup["connectionList"][0], "id").to_string();
        assert!(ask(&api, "connection/add", json!({ "side": "target", "path": path })).unwrap_err().1.contains("is under the source"));
        let copied = ask(&api, "connection/file/copy", json!({ "path": path, "name": "移行先 A" })).unwrap();
        assert_eq!(text_at(&copied, "file"), "移行先 A.yaml");
        let setup = ask(&api, "connection/add", json!({ "side": "target", "path": text_at(&copied, "path") })).unwrap();
        assert_eq!(list_at(&setup, "connectionList").iter().map(|one| (text_at(one, "side"), text_at(one, "name"), one["secretGiven"].clone())).collect::<Vec<_>>(),
            [("source", "移行元 A", json!(["password"])), ("target", "移行先 A", json!(["password"]))]);
        assert!(ask(&api, "connection/file/copy", json!({ "path": path, "name": "移行先 A" })).unwrap_err().1.contains("is there already"));

        // renamed, with the version of the Web API its database answers: its file under another name, its key and
        // its secret kept, and the connection under the source follows it (the same place, what it is called now)
        let updated = ask(&api, "connection/file/update", json!({ "path": path, "connection": { "name": "移行元 本番", "apiVersion": "9.1" }, "fileName": "01_移行元-本番" })).unwrap();
        assert_eq!(text_at(&updated, "file"), "01_移行元-本番.yaml");
        assert!(!Path::new(&path).exists());
        let renamed = text_at(&updated, "path").to_string();
        let source = &updated["setup"]["connectionList"][0];
        assert_eq!((text_at(source, "id"), text_at(source, "name"), text_at(source, "apiVersion"), text_at(source, "path"), source["secretGiven"].clone()), (&*slot_id, "移行元 本番", "9.1", &*renamed, json!(["password"])));
        let text = std::fs::read_to_string(&renamed).unwrap();
        assert!(text.contains("apiVersion: '9.1'") || text.contains("apiVersion: \"9.1\"") || text.contains("apiVersion: 9.1"), "{text}");
        assert!(text.contains("in-the-file") && text.contains("user: migrator"));
        // its secret no longer kept in the file: typed again, and the one in memory stays for this window
        let updated = ask(&api, "connection/file/update", json!({ "path": renamed, "isSecretKept": false })).unwrap();
        assert!(!std::fs::read_to_string(&renamed).unwrap().contains("in-the-file"));
        assert_eq!(updated["setup"]["connectionList"][0]["secretGiven"], json!(["password"]));
        assert_eq!(updated["setup"]["library"]["connectionList"][0]["secretKept"], json!([]));
        // a name no file takes, a url that is none: refused, nothing written
        assert!(ask(&api, "connection/file/update", json!({ "path": renamed, "fileName": "a/b" })).unwrap_err().1.contains("file name"));
        assert!(ask(&api, "connection/file/update", json!({ "path": renamed, "connection": { "url": "crm" } })).unwrap_err().1.contains("https://"));

        // removed: its file gone, taken out of its side; one removed by hand is taken out when the folders are read again
        let setup = ask(&api, "connection/file/delete", json!({ "path": renamed })).unwrap();
        assert!(!Path::new(&renamed).exists());
        assert_eq!(list_at(&setup, "connectionList").iter().map(|one| text_at(one, "side")).collect::<Vec<_>>(), ["target"]);
        std::fs::remove_file(text_at(&copied, "path")).unwrap();
        let setup = ask(&api, "library/scan", json!({})).unwrap();
        assert_eq!((list_at(&setup, "connectionList").len(), setup["goneList"].clone(), list_at(&setup["library"], "connectionList").len()), (0, json!(["移行先 A"]), 0));

        // the environments of an account are asked for a Microsoft account alone, and as that account
        assert!(ask(&api, "connection/draft/environment/list", json!({ "connection": connection_said("x", "") })).unwrap_err().1.contains("listed for a Microsoft account"));
        assert!(ask(&api, "connection/draft/environment/list", json!({ "connection": { "name": "", "url": "", "auth": { "kind": "entra-user", "user": "a@b.example" } } })).unwrap_err().1.contains("sign in, or type its user and its password"));
        std::fs::remove_dir_all(&dir).ok();
    }

    /// A folder prepared (folder/create), followed (config/open), filled by hand and from the tool: what
    /// its folders hold is listed, a connection made here is saved into it under a name of a person's
    /// own, the secrets of its files are used and never said, and a run is written where it says
    #[test]
    fn a_folder_prepared_is_worked_in() {
        let dir = std::env::temp_dir().join(format!("chkexec-test-api-folder-{}", id_new()));
        let api = Api::new();
        let made = ask(&api, "folder/create", json!({ "dir": dir.to_string_lossy(), "connectionFolder": "01.コネクション", "planFolder": "02.検証計画", "outputFolder": "03.アウトプット",
            "outputFolderField": "fixed", "excelSameCell": "equal", "description": "リハーサル" })).unwrap();
        assert_eq!(list_at(&made, "folderList").len(), 3);
        assert!(dir.join("01.コネクション").is_dir() && dir.join("02.検証計画").is_dir() && dir.join("03.アウトプット").is_dir());
        // never over a folder that holds a config file; a word that is no choice refused before anything is made
        assert_eq!(ask(&api, "folder/create", json!({ "dir": dir.to_string_lossy() })).unwrap_err().0, crate::error::CODE_CONFLICT as i64);
        let other = dir.with_extension("other");
        assert!(ask(&api, "folder/create", json!({ "dir": other.to_string_lossy(), "outputFolderField": "locked" })).unwrap_err().1.contains("outputFolderField"));
        assert!(!other.exists());

        // followed from now on: its folders listed, its output folder fixed, its choice of ＝ the one an export starts with
        let setup = ask(&api, "config/open", json!({ "path": dir.to_string_lossy() })).unwrap();
        assert_eq!((text_at(&setup["config"], "state"), text_at(&setup["config"], "from"), text_at(&setup["config"], "description")), ("sound", "chosen", "リハーサル"), "{}", setup["config"]);
        assert_eq!((text_at(&setup["output"], "field"), text_at(&setup["output"], "dir"), text_at(&setup, "excelSameCell")), ("fixed", &*dir.join("03.アウトプット").to_string_lossy(), "equal"));
        assert_eq!((list_at(&setup["library"], "planList").len(), list_at(&setup["library"], "connectionList").len()), (0, 0));

        // a plan file put there by hand, under any name: listed once the folders are read again, chosen by its file
        std::fs::write(dir.join("02.検証計画/検証計画-マスタ-郵便番号.yaml"), PLAN).unwrap();
        let setup = ask(&api, "library/scan", json!({})).unwrap();
        let plan = &setup["library"]["planList"][0];
        assert_eq!((text_at(plan, "file"), text_at(plan, "outputFolder")), ("検証計画-マスタ-郵便番号.yaml", "01.マスタ比較/郵便番号"));
        let setup = ask(&api, "plan/open", json!({ "path": text_at(plan, "path") })).unwrap();
        assert_eq!((text_at(&setup["plan"]["chosen"], "id"), text_at(&setup["plan"]["chosen"], "outputFolder")), ("p1", "01.マスタ比較/郵便番号"));
        assert_eq!(list_at(&setup["library"], "planList").len(), 1, "a file of the folder is not listed twice");

        // a connection made here: saved into the connection folder under a name of the person's own, its password in it when said so
        let said = connection_said("本番 移行元", "http://crm.example/org");
        assert!(ask(&api, "connection/draft/test", json!({ "connection": said })).unwrap_err().1.contains("its password is not given"));
        let created = ask(&api, "connection/create", json!({ "connection": said, "secret": { "password": "kept-in-the-file" }, "isSecretKept": true, "fileName": "コネクション-本番-移行元" })).unwrap();
        assert_eq!((text_at(&created, "file"), created["isSecretKept"].clone(), created["isOfFolder"].clone()), ("コネクション-本番-移行元.yaml", json!(true), json!(true)));
        assert!(dir.join("01.コネクション/コネクション-本番-移行元.yaml").is_file());
        assert_eq!(ask(&api, "connection/create", json!({ "connection": said, "fileName": "コネクション-本番-移行元" })).unwrap_err().0, crate::error::CODE_CONFLICT as i64);
        assert!(ask(&api, "connection/create", json!({ "connection": said, "fileName": "a/b" })).unwrap_err().1.contains("file name"));
        // no file name said: made of its name; its password not kept: typed each time
        let second = ask(&api, "connection/create", json!({ "connection": connection_said("本番 移行元 2", "http://CRM.example/org/"), "secret": { "password": "typed" } })).unwrap();
        assert_eq!((text_at(&second, "file"), second["isSecretKept"].clone()), ("本番 移行元 2.yaml", json!(false)));
        let listed = list_at(&second["setup"]["library"], "connectionList");
        assert_eq!(listed.iter().map(|one| (text_at(one, "file"), one["secretKept"].clone())).collect::<Vec<_>>(), [("コネクション-本番-移行元.yaml", json!(["password"])), ("本番 移行元 2.yaml", json!([]))]);
        assert!(!second.to_string().contains("kept-in-the-file") && !second.to_string().contains("typed"));

        // chosen for a side: the secret its file carries is used; one of the same database is another account of it
        let setup = ask(&api, "connection/add", json!({ "side": "source", "path": text_at(&listed[0], "path") })).unwrap();
        assert_eq!((setup["connectionList"][0]["secretGiven"].clone(), text_at(&setup["connectionList"][0], "lack")), (json!(["password"]), ""));
        let setup = ask(&api, "connection/add", json!({ "side": "source", "path": text_at(&listed[1], "path") })).unwrap();
        assert_eq!((text_at(&setup["connectionList"][1], "lack"), text_at(&setup["environmentProblem"], "source")), ("its password is not given", ""));
        assert_eq!(ask(&api, "connection/add", json!({ "side": "source", "path": text_at(&listed[1], "path") })).unwrap_err().0, crate::error::CODE_CONFLICT as i64);
        // one saved elsewhere: listed with the others, its secret left in its file; of another database, it is no account of this side
        let elsewhere = dir.join("elsewhere").join("other.yaml");
        let third = ask(&api, "connection/create", json!({ "connection": connection_said("別環境", "http://crm.example/other"), "secret": { "password": "x" }, "isSecretKept": true, "path": elsewhere.to_string_lossy() })).unwrap();
        assert_eq!((third["isOfFolder"].clone(), list_at(&third["setup"]["library"], "connectionList").len()), (json!(false), 3));
        let setup = ask(&api, "connection/add", json!({ "side": "source", "path": elsewhere.to_string_lossy() })).unwrap();
        assert_eq!(setup["connectionList"][2]["secretGiven"], json!([]));
        assert!(text_at(&setup["environmentProblem"], "source").contains("do not reach one environment"), "{}", setup["environmentProblem"]);
        let setup = ask(&api, "connection/remove", json!({ "id": text_at(&setup["connectionList"][2], "id") })).unwrap();
        assert_eq!(text_at(&setup["environmentProblem"], "source"), "");

        // where a run started now would be written: the folder the plan says under the output folder, named by its time
        let said = ask(&api, "output/check", json!({})).unwrap();
        assert_eq!((text_at(&said, "root"), text_at(&said, "planDir")), (&*dir.join("03.アウトプット").to_string_lossy(), &*dir.join("03.アウトプット/01.マスタ比較/郵便番号").to_string_lossy()));
        assert!(said["lastRun"].is_null());
        // the output folder is fixed: another is refused, saying the config file; the same said is the same
        let (code, message) = ask(&api, "output/check", json!({ "path": dir.join("elsewhere").to_string_lossy() })).unwrap_err();
        assert_eq!(code, crate::error::CODE_REFUSED as i64);
        assert!(message.contains("config.yaml"), "{message}");
        assert!(ask(&api, "output/check", json!({ "path": "03.アウトプット" })).is_ok());
        std::fs::remove_dir_all(&dir).ok();
    }

    /// With no config file, as ever: each file chosen by hand (and listed from then on), the output folder
    /// said; a config file that is wrong runs nothing
    #[test]
    fn with_no_config_file_every_file_is_chosen_by_hand() {
        let dir = std::env::temp_dir().join(format!("chkexec-test-api-free-{}", id_new()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("my plan.yaml"), PLAN).unwrap();
        let api = Api::new();
        api.config_load(None);
        let setup = ask(&api, "setup/get", json!({})).unwrap();
        assert!(setup["config"].is_null());
        assert_eq!((text_at(&setup["output"], "field"), setup["output"]["dir"].clone()), ("shown", Value::Null));
        let setup = ask(&api, "plan/open", json!({ "path": dir.join("my plan.yaml").to_string_lossy() })).unwrap();
        assert_eq!(setup["library"]["planList"][0]["isExtra"], json!(true));
        assert!(ask(&api, "connection/create", json!({ "connection": connection_said("x", "http://crm.example/org") })).unwrap_err().1.contains("choose where the file is saved"));
        // no output folder said anywhere
        assert!(ask(&api, "output/check", json!({})).unwrap_err().1.contains("the output folder is not said"));
        let said = ask(&api, "output/check", json!({ "path": dir.join("out").to_string_lossy() })).unwrap();
        assert_eq!(text_at(&said, "planDir"), dir.join("out/01.マスタ比較/郵便番号").to_string_lossy());
        // a config file that is wrong: said, and nothing runs
        std::fs::write(dir.join("config.yaml"), "format: dmt.check-exec-config/1\nmode: fixed-run\n").unwrap();
        let setup = ask(&api, "config/open", json!({ "path": dir.join("config.yaml").to_string_lossy() })).unwrap();
        assert_eq!((text_at(&setup["config"], "state"), text_at(&setup["config"]["problemList"][0], "code")), ("wrong", "format-before"));
        let (code, message) = ask(&api, "run/start", json!({})).unwrap_err();
        assert_eq!(code, crate::error::CODE_REFUSED as i64);
        assert!(message.contains("is wrong, so nothing is run"), "{message}");
        std::fs::remove_dir_all(&dir).ok();
    }
}

