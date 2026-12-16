//! The demonstration (doc/chk_impl_exec_tool_demo.md): an example check plan run against two
//! databases simulated inside the tool, so that a person sees what the tool does with nothing but an
//! output folder to choose.
//!
//! **It is apart from everything else and changes none of it.** It makes what a person would bring
//! (a plan file, the connection of each side) and a place those connections reach (a Web API answered
//! inside the tool, on 127.0.0.1 alone), and then sets them up through the public apis by their names,
//! as the window would: from there the run is a run like any other, by the same engine, the same
//! driver, into an output folder of the same format. Nothing else of the core knows it is there; a
//! build without the feature `demo` has none of it.
//!
//! ```text
//! data      the two simulated databases (legacy, cloud) and the slips placed in the cloud, counted
//! pack      the example plan as Migration check input writes one, with the connections of the two
//! server    the simulated Web API
//! ```
//!
//! ```text
//! demo/start    the Web API started (once), the pack written into a temporary folder, the setup replaced
//!               by it: the plan opened, the connections set before removed, the two of the pack added
//!               and asked who they are                                  → { setup, demo }
//! demo/leave    the plan of the demonstration closed, its connections removed, its temporary folder
//!               removed                                                        → { setup, demo }
//! demo/state    { planId, planPath, url, tempList }: what a page needs to say that what it shows is the
//!               demonstration, and its temporary folders there now
//! demo/clean    its temporary folders removed, this window's and those other windows left, but the one
//!               in use                                                         → { removedList, keptList, demo }
//! demo/config-sample { path }   a config folder whose databases are the demonstration's, written into a
//!               folder that holds none (config.yaml, the example plan, an example of real connections
//!               to copy from: sample/)                                         → { path, fileList }
//! (the window ending: its own folder removed, exit below, through Api::exit)
//! ```
//!
//! **A config folder may say its databases are the demonstration's** (`connection: demonstration`,
//! src/config.rs): its plan is then the example plan, opened from the folder by the core at launch, and
//! the page starts the demonstration as ever (demo/start), which then keeps that plan and adds the two
//! connections by files of their own in its temporary folder (the plan file there carries none). The
//! setup stays fixed by the folder: demo/leave is refused.
mod data;
mod pack;
mod server;

use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::Mutex;

use crate::api::Api;
use crate::error::{CODE_OK, Error, Result, conflict, external, invalid, not_found};
use crate::value::{list_at, text_at};

pub use pack::PLAN_ID;

struct Started {
    port: u16,
    path: PathBuf,
}

/// the Web API of this process once started, and where its pack is written
static STARTED: Mutex<Option<Started>> = Mutex::new(None);

pub fn call(api: &Api, name: &str, param: &Value) -> Result<Value> {
    match name {
        "demo/start" => start(api),
        "demo/leave" => leave(api),
        "demo/state" => Ok(state()),
        "demo/clean" => clean(api),
        "demo/config-sample" => config_sample(param),
        other => Err(not_found(format!("no api {other}"))),
    }
}

// ---------- its temporary files

/// what the demonstration writes into the temporary folder of the system: a folder a window that
/// started it (its pack, a few kilobytes), named so
const TEMP_PREFIX: &str = "migration-check-exec-demo-";

/// the temporary folders of the demonstration there now, of this window or of others (one left by a
/// window that ended without removing its own)
fn temp_folder_list() -> Vec<PathBuf> {
    let Ok(entry_list) = std::fs::read_dir(std::env::temp_dir()) else { return Vec::new() };
    let mut out: Vec<PathBuf> = entry_list
        .filter_map(|entry| entry.ok())
        .filter(|entry| entry.file_name().to_string_lossy().starts_with(TEMP_PREFIX) && entry.path().is_dir())
        .map(|entry| entry.path())
        .collect();
    out.sort();
    out
}

/// this window's folder, where its pack is written
fn own_folder() -> Option<PathBuf> {
    let slot = STARTED.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    slot.as_ref().and_then(|one| one.path.parent().map(PathBuf::from))
}

/// a folder of the demonstration removed, whole: what was left in it is said
fn folder_remove(folder: &PathBuf) -> std::result::Result<(), String> {
    // a folder of the demonstration alone: never anything else of the temporary folder
    if !folder.file_name().is_some_and(|name| name.to_string_lossy().starts_with(TEMP_PREFIX)) {
        return Err(format!("{} is not a folder of the demonstration", folder.display()));
    }
    std::fs::remove_dir_all(folder).map_err(|error| format!("{}: {error}", folder.display()))
}

/// Every temporary folder of the demonstration removed, but this window's while its plan is open
/// (shown in the setup): { removedList, keptList: [{ path, why }] }
fn clean(api: &Api) -> Result<Value> {
    let in_use = own_folder().filter(|folder| {
        let setup = ask(api, "setup/get", json!({})).unwrap_or(Value::Null);
        std::path::Path::new(text_at(&setup["plan"]["file"], "path")).parent() == Some(folder.as_path())
    });
    let mut removed = Vec::new();
    let mut kept = Vec::new();
    for folder in temp_folder_list() {
        if Some(&folder) == in_use.as_ref() {
            kept.push(json!({ "path": folder.to_string_lossy(), "why": "in use: the demonstration is open in this window" }));
            continue;
        }
        match folder_remove(&folder) {
            Ok(()) => removed.push(json!(folder.to_string_lossy())),
            Err(why) => kept.push(json!({ "path": folder.to_string_lossy(), "why": why })),
        }
    }
    Ok(json!({ "removedList": removed, "keptList": kept, "demo": state() }))
}

/// The window ends: its own temporary folder removed (what other windows left is theirs, or for
/// demo/clean). Best effort: nothing of it stops the window from ending
pub fn exit() {
    if let Some(folder) = own_folder() {
        let _ = folder_remove(&folder);
    }
}

/// an api of the core, as any client calls it
fn ask(api: &Api, name: &str, param: Value) -> Result<Value> {
    let answer = api.call(name, &param);
    if answer["code"] == json!(CODE_OK) {
        Ok(answer["data"].clone())
    } else {
        Err(Error::new(answer["code"].as_i64().unwrap_or(-1) as i32, text_at(&answer, "message")))
    }
}

/// the Web API started once a process, and the pack written (again) with its port
fn started() -> Result<(u16, PathBuf)> {
    let mut slot = STARTED.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    if slot.is_none() {
        let port = server::start(data::world()).map_err(|error| external(format!("the simulated databases could not be started on this machine: {error}")))?;
        // a folder of its own a port: two windows of the tool each have their own
        let path = std::env::temp_dir().join(format!("migration-check-exec-demo-{port}")).join("demo-check-plan.zip");
        *slot = Some(Started { port, path });
    }
    let started = slot.as_ref().map(|one| (one.port, one.path.clone())).unwrap_or_default();
    drop(slot);
    let bytes = pack::pack_bytes(started.0)?;
    if let Some(folder) = started.1.parent() {
        std::fs::create_dir_all(folder).map_err(|error| external(format!("the example plan could not be written into {}: {error}", folder.display())))?;
    }
    crate::output::file_write(&started.1, &bytes)?;
    Ok(started)
}

fn state() -> Value {
    let slot = STARTED.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    let own = slot.as_ref().and_then(|one| one.path.parent().map(PathBuf::from));
    drop(slot);
    let temp_list: Vec<Value> = temp_folder_list().into_iter().map(|folder| json!({ "path": folder.to_string_lossy(), "isOwn": Some(&folder) == own.as_ref() })).collect();
    let slot = STARTED.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    json!({
        "planId": PLAN_ID,
        "planPath": slot.as_ref().map(|one| one.path.to_string_lossy().to_string()),
        "url": slot.as_ref().map(|one| format!("http://127.0.0.1:{}", one.port)),
        // the temporary folders of the demonstration there now (TEMP_PREFIX), this window's and others'
        "tempList": temp_list,
    })
}

fn id_list_of(setup: &Value) -> Vec<String> {
    list_at(setup, "connectionList").iter().map(|one| text_at(one, "id").to_string()).collect()
}

fn start(api: &Api) -> Result<Value> {
    let setup = ask(api, "setup/get", json!({}))?;
    if setup["isRunOpen"] == json!(true) {
        return Err(conflict("a run is open: close it first"));
    }
    // a config folder saying its databases are the demonstration's: its plan is kept (the example plan,
    // opened from the folder), and only the connections are set up
    let is_of_config = text_at(&setup["config"], "connection") == crate::config::CONNECTION_DEMONSTRATION;
    if is_of_config && text_at(&setup["plan"]["chosen"], "id") != PLAN_ID {
        return Err(conflict(format!("the config folder names another plan than the demonstration's ({PLAN_ID}): its simulated databases hold only what the example plan checks")));
    }
    let (port, path) = started()?;
    // the setup is the demonstration's: whatever was set before gives way to it
    for id in id_list_of(&setup) {
        ask(api, "connection/remove", json!({ "id": id }))?;
    }
    if !is_of_config {
        ask(api, "plan/open", json!({ "path": path.to_string_lossy() }))?;
    }
    let mut setup = Value::Null;
    for (side, key) in [("source", pack::CONNECTION_LEGACY), ("target", pack::CONNECTION_CLOUD)] {
        let before = id_list_of(&ask(api, "setup/get", json!({}))?);
        setup = if is_of_config {
            // the plan file of the config folder carries no connection: each a file beside the pack
            let file = path.with_file_name(format!("{key}.yaml"));
            crate::output::file_write(&file, pack::connection_text(key, port)?.as_bytes())?;
            ask(api, "connection/add", json!({ "side": side, "path": file.to_string_lossy() }))?
        } else {
            ask(api, "connection/add", json!({ "side": side, "carried": key }))?
        };
        if let Some(id) = id_list_of(&setup).into_iter().find(|id| !before.contains(id)) {
            setup = ask(api, "connection/test", json!({ "id": id }))?;
        }
    }
    Ok(json!({ "setup": setup, "demo": state() }))
}

// ---------- a config folder of the demonstration

/// the files of the sample (sample/), each by its path inside the folder written
const SAMPLE_TEXT_LIST: [(&str, &str); 4] = [
    (crate::config::FILE_NAME, include_str!("sample/config.yaml")),
    ("example-real/config.yaml", include_str!("sample/example-real-config.yaml")),
    ("example-real/source-legacy.yaml", include_str!("sample/example-real-source-legacy.yaml")),
    ("example-real/target-cloud.yaml", include_str!("sample/example-real-target-cloud.yaml")),
];
/// the example plan in the sample, as its config.yaml names it
pub const SAMPLE_PACK_NAME: &str = "demo-check-plan.zip";

/// A config folder whose databases are the demonstration's, written into a folder holding none (the
/// command line's `chkexec config-sample DIR`; the build writes one beside the delivered exe): it runs
/// anywhere, and shows the mode as a real folder would. The same bytes every time
fn config_sample(param: &Value) -> Result<Value> {
    let said = param.get("path").and_then(Value::as_str).unwrap_or("").trim();
    if said.is_empty() {
        return Err(invalid("path is not said"));
    }
    let dir = PathBuf::from(said);
    if !dir.is_absolute() {
        return Err(invalid("the folder is said by its whole path"));
    }
    if dir.join(crate::config::FILE_NAME).exists() {
        return Err(conflict(format!("{} holds a {} already: the sample is written into a folder that has none, and nothing of a folder is replaced", dir.display(), crate::config::FILE_NAME)));
    }
    let mut file_list = vec![(SAMPLE_PACK_NAME.to_string(), pack::plan_pack_bytes()?)];
    file_list.extend(SAMPLE_TEXT_LIST.iter().map(|(name, text)| (name.to_string(), text.as_bytes().to_vec())));
    for (name, bytes) in &file_list {
        crate::output::file_write(&dir.join(name), bytes)?;
    }
    Ok(json!({ "path": dir.to_string_lossy(), "fileList": file_list.iter().map(|(name, _)| name.clone()).collect::<Vec<_>>() }))
}

fn leave(api: &Api) -> Result<Value> {
    let setup = ask(api, "setup/get", json!({}))?;
    if setup["isRunOpen"] == json!(true) {
        return Err(conflict("a run is open: close it first"));
    }
    if let Some(url) = state()["url"].as_str() {
        for one in list_at(&setup, "connectionList") {
            if text_at(one, "url").starts_with(url) {
                ask(api, "connection/remove", json!({ "id": text_at(one, "id") }))?;
            }
        }
    }
    if text_at(&setup["plan"]["chosen"], "id") == PLAN_ID {
        ask(api, "plan/close", json!({}))?;
    }
    // its pack is no longer needed (a run made of it holds it in its folder): written again if it is tried again
    if let Some(folder) = own_folder() {
        let _ = folder_remove(&folder);
    }
    Ok(json!({ "setup": ask(api, "setup/get", json!({}))?, "demo": state() }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::output::{id_new, manifest_read, yaml_file_read};

    /// the tests of the demonstration share its Web API and its temporary folder (of this process): one at a time
    static SERIAL: Mutex<()> = Mutex::new(());

    fn serial() -> std::sync::MutexGuard<'static, ()> {
        SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// an action run to its end by the apis
    fn action_run(api: &Api, order: u64) -> Value {
        ask(api, "run/action/start", json!({ "order": order })).unwrap();
        loop {
            std::thread::sleep(std::time::Duration::from_millis(30));
            let run = ask(api, "run/state", json!({})).unwrap();
            if run["going"].is_null() {
                return run;
            }
        }
    }

    /// The whole of the tool, run by its apis against the simulated databases: every action finds
    /// what the databases were made to hold, and the page failed once makes its batch tried again
    #[test]
    fn the_demonstration_finds_what_was_put_in_it() {
        let _serial = serial();
        let api = Api::new();
        let started = ask(&api, "demo/start", json!({})).unwrap();
        let connection_list = list_at(&started["setup"], "connectionList");
        assert_eq!(connection_list.len(), 2);
        assert!(connection_list.iter().all(|one| one["who"].is_object() && text_at(one, "error").is_empty()), "{connection_list:?}");
        assert_eq!(text_at(&started["setup"]["plan"]["chosen"], "id"), PLAN_ID);

        let out = std::env::temp_dir().join(format!("chkexec-test-demo-{}", id_new()));
        let mut run = ask(&api, "run/start", json!({ "outDir": out.to_string_lossy() })).unwrap();
        while let Some(order) = run["nextOrder"].as_u64() {
            ask(&api, "run/action/start", json!({ "order": order })).unwrap();
            loop {
                std::thread::sleep(std::time::Duration::from_millis(30));
                run = ask(&api, "run/state", json!({})).unwrap();
                if run["going"].is_null() {
                    break;
                }
            }
            assert_eq!(text_at(&run["actionList"][order as usize - 1], "state"), "done", "{:?}", run["actionList"][order as usize - 1]);
        }

        let manifest = manifest_read(&out).unwrap();
        // the workers: the cloud recommends 8 (x-ms-dop-hint), the legacy side says nothing (4): 4, held by the source
        let legacy = &manifest["side"]["source"]["connectionList"][0];
        let cloud = &manifest["side"]["target"]["connectionList"][0];
        assert_eq!((legacy["workerCount"].as_u64(), text_at(legacy, "workerFrom"), cloud["workerCount"].as_u64(), text_at(cloud, "workerFrom")), (Some(4), "default", Some(8), "hint"));
        assert_eq!((manifest["option"]["workerCount"].as_u64(), text_at(&manifest["option"]["workerPlanView"], "limitBy")), (Some(4), "source"));
        for expect in &data::world().expect_list {
            let folder = list_at(&manifest, "actionList").iter().find(|one| text_at(one, "id") == expect.id).map(|one| text_at(one, "folder").to_string()).unwrap();
            let result = yaml_file_read(&out.join(&folder).join("result.yaml")).unwrap();
            if let Some((source, target)) = expect.count_of_tables {
                assert_eq!((result["countOfTables"]["sourceCount"].as_u64(), result["countOfTables"]["targetCount"].as_u64()), (Some(source), Some(target)), "{}", expect.id);
            }
            if let Some(count) = expect.count {
                let said = &result["count"];
                let found: Vec<u64> = ["read", "same", "different", "missing", "ambiguous", "failed"].iter().map(|key| said[*key].as_u64().unwrap_or(0)).collect();
                assert_eq!(found, count.to_vec(), "{}: read, same, different, missing, ambiguous, failed", expect.id);
            }
        }
        // the page of the legacy contacts failed once: its batch was tried again, and ended
        let folder = list_at(&manifest, "actionList").iter().find(|one| text_at(one, "id") == "demo-contact").map(|one| text_at(one, "folder").to_string()).unwrap();
        let result = yaml_file_read(&out.join(&folder).join("result.yaml")).unwrap();
        assert!(list_at(&result, "batchList").iter().any(|batch| list_at(batch, "attemptList").len() == 2), "no batch was tried again");

        // one row of an action whole (rust-common/check row.rs): read again now through the connections of the run,
        // every column of each table, each pair judged again, as when it was checked (nothing changed since)
        let mut outcome_seen: Vec<String> = Vec::new();
        let mut first_row: Option<(u64, String)> = None;
        for (place, said) in list_at(&manifest, "actionList").iter().enumerate() {
            let order = place as u64 + 1;
            let rows = ask(&api, "run/rows", json!({ "order": order, "limit": 200 })).unwrap();
            let mut seen: Vec<String> = Vec::new();
            for line in list_at(&rows, "rowList") {
                let outcome = text_at(line, "outcome").to_string();
                if seen.contains(&outcome) {
                    continue;
                }
                seen.push(outcome.clone());
                let got = ask(&api, "run/row", json!({ "order": order, "row": text_at(line, "id") })).unwrap();
                assert_eq!((got["isRead"].as_bool(), &got["row"]["outcome"], got["isChanged"].as_bool()), (Some(true), &json!(outcome), Some(false)), "{} {got}", text_at(said, "id"));
                assert!(list_at(&got["source"], "columnList").len() > 1 && got["sourceRow"]["valueBy"].as_object().is_some_and(|row| row.len() > 1), "{got}");
                assert_eq!(text_at(&list_at(&got, "pairList")[0], "kind"), "identify");
                if outcome != "ambiguous" && !got["now"].is_null() {
                    assert_eq!(got["now"]["outcome"], json!(outcome), "{got}");
                }
                first_row.get_or_insert((order, text_at(line, "id").to_string()));
                outcome_seen.push(outcome);
            }
        }
        for outcome in ["different", "missing", "ambiguous", "failed"] {
            assert!(outcome_seen.iter().any(|one| one == outcome), "no row {outcome} was read whole");
        }
        assert!(ask(&api, "run/row", json!({ "order": 1, "row": "nothing" })).is_err());
        // a folder examined reaches no database: what its run recorded, and why
        let (order, row) = first_row.unwrap();
        ask(&api, "examine/open", json!({ "path": out.to_string_lossy() })).unwrap();
        let examined = ask(&api, "examine/row", json!({ "order": order, "row": row })).unwrap();
        assert_eq!((examined["isRead"].as_bool(), text_at(&examined, "readWhy")), (Some(false), crate::row::WHY_EXAMINED));
        ask(&api, "examine/close", json!({})).unwrap();

        // left: the setup as before the demonstration, its temporary folder removed
        ask(&api, "run/close", json!({})).unwrap();
        let own = own_folder().unwrap();
        assert!(own.is_dir());
        let left = ask(&api, "demo/leave", json!({})).unwrap();
        assert!(list_at(&left["setup"], "connectionList").is_empty());
        assert!(left["setup"]["plan"].is_null());
        assert!(!own.exists(), "the temporary folder of the demonstration is left behind");
        // one left by a window that ended without removing it: removed on demand, the one in use kept
        let stray = std::env::temp_dir().join(format!("{TEMP_PREFIX}test-{}", id_new()));
        std::fs::create_dir_all(&stray).unwrap();
        std::fs::write(stray.join("demo-check-plan.zip"), b"x").unwrap();
        ask(&api, "demo/start", json!({})).unwrap();
        let cleaned = ask(&api, "demo/clean", json!({})).unwrap();
        assert!(!stray.exists());
        assert!(own.is_dir(), "the folder of the demonstration in use was removed");
        assert!(list_at(&cleaned, "keptList").iter().any(|one| text_at(one, "path") == own.to_string_lossy()));
        ask(&api, "demo/leave", json!({})).unwrap();
        api.exit();
        std::fs::remove_dir_all(&out).ok();
    }

    /// A config folder of the demonstration (demo/config-sample) fixes the setup: its plan opened from
    /// the folder, the demonstration adding the connections as the page asks it, every change refused
    /// saying the folder, and each Start a new folder of it named by its time
    #[test]
    fn a_config_folder_of_the_demonstration_runs_each_start_into_a_folder_of_its_time() {
        let _serial = serial();
        let dir = std::env::temp_dir().join(format!("chkexec-test-demo-config-{}", id_new()));
        let written = ask(&Api::new(), "demo/config-sample", json!({ "path": dir.to_string_lossy() })).unwrap();
        assert_eq!(list_at(&written, "fileList").len(), 5);
        // never written over a folder holding a config already
        assert_eq!(Api::new().call("demo/config-sample", &json!({ "path": dir.to_string_lossy() }))["code"], json!(crate::error::CODE_CONFLICT));

        let api = Api::new();
        api.config_load(crate::config::launch_find(Some(&dir)));
        let setup = ask(&api, "setup/get", json!({})).unwrap();
        assert_eq!((text_at(&setup["config"], "state"), text_at(&setup["config"], "connection")), ("fixed", "demonstration"), "{:?}", setup["config"]);
        assert_eq!(text_at(&setup["plan"]["chosen"], "id"), PLAN_ID);
        assert_eq!(text_at(&setup["plan"]["file"], "path"), dir.join(SAMPLE_PACK_NAME).to_string_lossy());
        // what the folder fixes is refused, saying the folder
        for (name, param) in [
            ("plan/open", json!({ "path": dir.join(SAMPLE_PACK_NAME).to_string_lossy() })),
            ("plan/close", json!({})),
            ("connection/add", json!({ "side": "source", "path": dir.join("example-real/source-legacy.yaml").to_string_lossy() })),
            ("demo/leave", json!({})),
        ] {
            let answer = api.call(name, &param);
            assert_eq!(answer["code"], json!(crate::error::CODE_REFUSED), "{name}: {answer}");
            assert!(text_at(&answer, "message").contains(&*dir.to_string_lossy()), "{name}: {answer}");
        }
        // the demonstration sets the connections up, as the page asks it; the plan stays the folder's
        let started = ask(&api, "demo/start", json!({})).unwrap();
        let connection_list = list_at(&started["setup"], "connectionList");
        assert_eq!(connection_list.len(), 2);
        assert!(connection_list.iter().all(|one| one["who"].is_object()), "{connection_list:?}");
        assert_eq!(text_at(&started["setup"]["plan"]["file"], "path"), dir.join(SAMPLE_PACK_NAME).to_string_lossy());
        assert_eq!(api.call("connection/remove", &json!({ "id": text_at(&connection_list[0], "id") }))["code"], json!(crate::error::CODE_REFUSED));
        assert_eq!(api.call("run/start", &json!({ "outDir": std::env::temp_dir().join("elsewhere").to_string_lossy() }))["code"], json!(crate::error::CODE_REFUSED));

        // each Start: a new folder of the config folder, named by its local time and its zone
        let name_form = regex::Regex::new(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}[+-]\d{2}(\d{2})?(_\d+)?$").unwrap();
        let mut folder_list = Vec::new();
        for _ in 0..2 {
            let run = ask(&api, "run/start", json!({})).unwrap();
            let out = PathBuf::from(text_at(&run, "outDir"));
            assert_eq!(out.parent(), Some(dir.as_path()));
            assert!(name_form.is_match(&out.file_name().unwrap().to_string_lossy()), "{}", out.display());
            let run = action_run(&api, 1);
            assert_eq!(text_at(&run["actionList"][0], "state"), "done", "{:?}", run["actionList"][0]);
            assert!(out.join("check-exec.yaml").is_file());
            ask(&api, "run/close", json!({})).unwrap();
            folder_list.push(out);
        }
        assert_ne!(folder_list[0], folder_list[1], "two runs met in one folder");
        std::fs::remove_dir_all(&dir).ok();
    }
}
