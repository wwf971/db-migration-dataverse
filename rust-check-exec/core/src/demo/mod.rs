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
//! (the window ending: its own folder removed, exit below, through Api::exit)
//! ```
mod data;
mod pack;
mod server;

use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::Mutex;

use crate::api::Api;
use crate::error::{CODE_OK, Error, Result, conflict, external, not_found};
use crate::value::{list_at, text_at};

pub use pack::PLAN_ID;

struct Started {
    port: u16,
    path: PathBuf,
}

/// the Web API of this process once started, and where its pack is written
static STARTED: Mutex<Option<Started>> = Mutex::new(None);

pub fn call(api: &Api, name: &str, param: &Value) -> Result<Value> {
    let _ = param;
    match name {
        "demo/start" => start(api),
        "demo/leave" => leave(api),
        "demo/state" => Ok(state()),
        "demo/clean" => clean(api),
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
    let (_, path) = started()?;
    // the setup is the demonstration's: whatever was set before gives way to it
    for id in id_list_of(&setup) {
        ask(api, "connection/remove", json!({ "id": id }))?;
    }
    ask(api, "plan/open", json!({ "path": path.to_string_lossy() }))?;
    let mut setup = Value::Null;
    for (side, key) in [("source", pack::CONNECTION_LEGACY), ("target", pack::CONNECTION_CLOUD)] {
        let before = id_list_of(&ask(api, "setup/get", json!({}))?);
        setup = ask(api, "connection/add", json!({ "side": side, "carried": key }))?;
        if let Some(id) = id_list_of(&setup).into_iter().find(|id| !before.contains(id)) {
            setup = ask(api, "connection/test", json!({ "id": id }))?;
        }
    }
    Ok(json!({ "setup": setup, "demo": state() }))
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

    /// The whole of the tool, run by its apis against the simulated databases: every action finds
    /// what the databases were made to hold, and the page failed once makes its batch tried again
    #[test]
    fn the_demonstration_finds_what_was_put_in_it() {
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
}
