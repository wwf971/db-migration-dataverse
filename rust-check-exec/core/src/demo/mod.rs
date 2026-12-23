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
//! demo/folder-sample { path }   a folder for the tool as its guide prepares one (folder/create), with
//!               examples in it: the example plan as a plan file, two connection files to write over
//!               (the command line's `chkexec folder-sample DIR`; the build writes one)   → { path, fileList }
//! (the window ending: its own folder removed, exit below, through Api::exit)
//! ```
//!
//! With a config file found, the demonstration takes the place of what was chosen as ever, and is run
//! into the output folder the config file names like any other plan.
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
        "demo/folder-sample" => folder_sample(api, param),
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

// ---------- a folder for the tool, with examples

/// the examples of connection files in the sample (sample/), each under its name in the connection folder
const SAMPLE_CONNECTION_LIST: [(&str, &str); 2] = [
    ("example-移行元-オンプレミス.yaml", include_str!("sample/example-real-source-legacy.yaml")),
    ("example-移行先-Dataverse.yaml", include_str!("sample/example-real-target-cloud.yaml")),
];
/// the example plan in the sample: a plan file, under a name a person would give it
pub const SAMPLE_PLAN_NAME: &str = "example-デモ用の移行検証計画.yaml";
/// the folders of the sample, as a person would name them
pub const SAMPLE_FOLDER_LIST: [&str; 3] = ["01.コネクション", "02.検証計画", "03.アウトプット"];

/// A folder for the tool as its guide prepares one (folder/create), with examples to start from: the
/// example plan as a plan file, two connection files of real kinds to write over. Its connections reach
/// nothing as they are: it shows where things go (the demonstration itself is *Try the demonstration*)
fn folder_sample(api: &Api, param: &Value) -> Result<Value> {
    let said = param.get("path").and_then(Value::as_str).unwrap_or("").trim();
    if said.is_empty() {
        return Err(invalid("path is not said"));
    }
    let made = ask(api, "folder/create", json!({
        "dir": said, "connectionFolder": SAMPLE_FOLDER_LIST[0], "planFolder": SAMPLE_FOLDER_LIST[1], "outputFolder": SAMPLE_FOLDER_LIST[2],
        "description": "サンプル：フォルダーの構成例（コネクションと検証計画は例です。実際のファイルに置き換えてください）",
    }))?;
    let dir = PathBuf::from(text_at(&made, "dir"));
    let plan_text = format!("# An example of a check plan file: the plan of the demonstration (its tables are those of the simulated databases).\n# 検証計画ファイルの例：デモ用の計画です（テーブルはデモ用の模擬データベースのものです）。\n{}", crate::output::yaml_text(&pack::plan_resource())?);
    let mut file_list = vec![(format!("{}/{SAMPLE_PLAN_NAME}", SAMPLE_FOLDER_LIST[1]), plan_text.into_bytes())];
    file_list.extend(SAMPLE_CONNECTION_LIST.iter().map(|(name, text)| (format!("{}/{name}", SAMPLE_FOLDER_LIST[0]), text.as_bytes().to_vec())));
    for (name, bytes) in &file_list {
        crate::output::file_write(&dir.join(name), bytes)?;
    }
    let mut said_list = vec![crate::config::FILE_NAME.to_string()];
    said_list.extend(file_list.iter().map(|(name, _)| name.clone()));
    Ok(json!({ "path": dir.to_string_lossy(), "fileList": said_list }))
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
    // read again: the pack is no longer among what there is to choose from
    Ok(json!({ "setup": ask(api, "library/scan", json!({}))?, "demo": state() }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;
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
        // its pack (a zip chosen as a file from elsewhere is) is listed among the plans, as a plan file is
        let listed = list_at(&started["setup"]["library"], "planList");
        assert_eq!(listed.iter().map(|one| (text_at(one, "kind"), list_at(one, "planList").len())).collect::<Vec<_>>(), [("plan", 1)], "{listed:?}");

        let out = std::env::temp_dir().join(format!("chkexec-test-demo-{}", id_new()));
        let mut run = ask(&api, "run/start", json!({ "runDir": out.to_string_lossy() })).unwrap();
        while let Some(order) = run["nextOrder"].as_u64() {
            ask(&api, "run/action/start", json!({ "order": order })).unwrap();
            loop {
                std::thread::sleep(std::time::Duration::from_millis(30));
                run = ask(&api, "run/state", json!({})).unwrap();
                if run["going"].is_null() {
                    break;
                }
            }
            let ended = &run["actionList"][order as usize - 1];
            assert_eq!(text_at(ended, "state"), "done", "{ended:?}");
            // its workbook was written as it ended, before the next action could start: with nothing said of
            // where, into export/ of the run, under the time and its place in the run
            let written = PathBuf::from(text_at(&ended["autoExport"], "path"));
            assert!(written.is_file() && written.parent() == Some(out.join("export").as_path()), "{:?}", ended["autoExport"]);
            assert!(regex::Regex::new(&format!(r"^\d{{8}}_\d{{8}}[+-]\d{{2,4}}_{order:02}_.+\.xlsx$")).unwrap().is_match(&written.file_name().unwrap().to_string_lossy()), "{}", written.display());
            assert_eq!(text_at(ended, "phase"), "");
        }
        assert_eq!(run["isAutoExcel"], json!(true));
        // a connection saying a version of the Web API the database does not answer: the one it answers is found
        // and said, of one being made and of one under a side, to be put into its file
        let url = format!("{}/legacy", text_at(&state(), "url"));
        let said = json!({ "name": "later", "url": url, "apiVersion": "9.5", "auth": { "kind": "none" } });
        let tried = ask(&api, "connection/draft/test", json!({ "connection": said })).unwrap();
        assert_eq!((tried["who"].clone(), text_at(&tried, "apiVersionFound")), (Value::Null, "9.2"), "{tried}");
        assert!(text_at(&tried, "error").contains("did not answer"), "{tried}");
        let fine = ask(&api, "connection/draft/test", json!({ "connection": { "name": "earlier", "url": url, "apiVersion": "9.1", "auth": { "kind": "none" } } })).unwrap();
        assert!(fine["who"].is_object() && fine.get("apiVersionFound").is_none(), "{fine}");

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

        // what it found, for people: one workbook into export/ of the run (nothing asked, named by its time),
        // then a workbook each check item into a folder said
        let said = ask(&api, "export", json!({ "from": "run" })).unwrap();
        assert_eq!((text_at(&said, "format"), text_at(&said, "mode"), said["isDefaultPlace"].clone()), ("xlsx", "combined", json!(true)), "{said}");
        let file = PathBuf::from(text_at(&said["fileList"][0], "path"));
        assert_eq!(file.parent(), Some(out.join("export").as_path()));
        assert!(std::fs::read(&file).unwrap().starts_with(b"PK"));
        assert!(said["rowCount"].as_u64().unwrap_or(0) > 0, "{said}");
        let each = ask(&api, "export", json!({ "from": "run", "mode": "separate", "orderList": [2, 1], "path": out.join("each").to_string_lossy(), "language": "ja", "sameCell": "equal" })).unwrap();
        let name_list: Vec<&str> = list_at(&each, "fileList").iter().map(|one| text_at(one, "name")).collect();
        assert_eq!(name_list.len(), 2, "{each}");
        assert!(name_list[0].starts_with("01_") && name_list[1].starts_with("02_") && name_list.iter().all(|name| name.ends_with(".xlsx")), "{name_list:?}");
        assert_eq!((text_at(&each, "mode"), text_at(&each, "dir"), each["isDefaultPlace"].clone()), ("separate", &*out.join("each").to_string_lossy(), json!(false)));
        // never over a file that is there; an action the run has not, a word that is no choice: refused
        assert_eq!(api.call("export", &json!({ "from": "run", "path": file.to_string_lossy() }))["code"], json!(crate::error::CODE_CONFLICT));
        assert!(text_at(&api.call("export", &json!({ "from": "run", "orderList": [99] })), "message").contains("no action 99"));
        assert!(text_at(&api.call("export", &json!({ "from": "run", "sameCell": "both" })), "message").contains("value or equal"));
        let json_said = ask(&api, "export", json!({ "from": "run", "format": "json" })).unwrap();
        assert!(text_at(&json_said["fileList"][0], "name").ends_with(".json"));
        // a row that differs keeps what its other compared columns hold, so a sheet says their values
        let kept = (1..=list_at(&manifest, "actionList").len() as u64).any(|order| {
            let rows = ask(&api, "run/rows", json!({ "order": order, "outcomeList": ["different"], "limit": 50 })).unwrap();
            list_at(&rows, "rowList").iter().any(|row| row["same"].as_array().is_some_and(|same| !same.is_empty()))
        });
        assert!(kept, "no row that differs kept the values of its other columns");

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

    /// A folder of the sample (demo/folder-sample) is one the tool works in: its plan and its connections
    /// listed, the demonstration run into the output folder its config file names, each Start a new
    /// folder of the folder of its plan named by its time
    #[test]
    fn a_sample_folder_is_one_the_tool_works_in() {
        let _serial = serial();
        let dir = std::env::temp_dir().join(format!("chkexec-test-demo-folder-{}", id_new()));
        let written = ask(&Api::new(), "demo/folder-sample", json!({ "path": dir.to_string_lossy() })).unwrap();
        assert_eq!(list_at(&written, "fileList").len(), 4, "{written}");
        // never written over a folder holding a config file already
        assert_eq!(Api::new().call("demo/folder-sample", &json!({ "path": dir.to_string_lossy() }))["code"], json!(crate::error::CODE_CONFLICT));

        let api = Api::new();
        api.config_load(crate::config::launch_find(Some(&dir)));
        let setup = ask(&api, "setup/get", json!({})).unwrap();
        assert_eq!(text_at(&setup["config"], "state"), "sound", "{:?}", setup["config"]);
        let plan_list = list_at(&setup["library"], "planList");
        assert_eq!(plan_list.iter().map(|one| text_at(one, "file")).collect::<Vec<_>>(), [SAMPLE_PLAN_NAME]);
        assert_eq!(text_at(&plan_list[0]["planList"][0], "id"), PLAN_ID);
        assert_eq!(list_at(&setup["library"], "connectionList").iter().map(|one| text_at(one, "authKind")).collect::<Vec<_>>(), ["ntlm", "oauth-client-credentials"]);
        assert_eq!(list_at(&setup["library"], "otherList").len(), 0, "{}", setup["library"]["otherList"]);
        // its plan chosen from the list is the demonstration's plan, as a plan file
        let setup = ask(&api, "plan/open", json!({ "path": text_at(&plan_list[0], "path") })).unwrap();
        assert_eq!((text_at(&setup["plan"]["chosen"], "id"), text_at(&setup["plan"]["file"], "container")), (PLAN_ID, "yaml"));

        // the demonstration takes the place of what was chosen; its runs go where the config file says
        let started = ask(&api, "demo/start", json!({})).unwrap();
        assert!(list_at(&started["setup"], "connectionList").iter().all(|one| one["who"].is_object()), "{}", started["setup"]["connectionList"]);
        let name_form = regex::Regex::new(r"^\d{8}_\d{8}[+-]\d{2}(\d{2})?(_\d+)?$").unwrap();
        let plan_dir = dir.join(SAMPLE_FOLDER_LIST[2]).join(pack::PLAN_NAME);
        let mut folder_list = Vec::new();
        for _ in 0..2 {
            let run = ask(&api, "run/start", json!({})).unwrap();
            let out = PathBuf::from(text_at(&run, "outDir"));
            assert_eq!(out.parent(), Some(plan_dir.as_path()));
            assert!(name_form.is_match(&out.file_name().unwrap().to_string_lossy()), "{}", out.display());
            let run = action_run(&api, 1);
            assert_eq!(text_at(&run["actionList"][0], "state"), "done", "{:?}", run["actionList"][0]);
            assert!(out.join("check-exec.yaml").is_file());
            ask(&api, "run/close", json!({})).unwrap();
            folder_list.push(out);
        }
        assert_ne!(folder_list[0], folder_list[1], "two runs met in one folder");
        // the last run of the plan there is said, and gone on with when it is asked for by its folder
        let said = ask(&api, "output/check", json!({})).unwrap();
        assert_eq!((text_at(&said["lastRun"], "path"), said["lastRun"]["isSamePlan"].clone(), said["lastRun"]["isComplete"].clone()), (&*folder_list[1].to_string_lossy(), json!(true), json!(false)));
        let run = ask(&api, "run/start", json!({ "runDir": text_at(&said["lastRun"], "path") })).unwrap();
        assert_eq!((text_at(&run, "outDir"), run["actionDoneCount"].clone()), (&*folder_list[1].to_string_lossy(), json!(1)));
        ask(&api, "run/close", json!({})).unwrap();
        // only what was run is exported: the second action of this run is not done
        let run = ask(&api, "run/start", json!({ "runDir": text_at(&said["lastRun"], "path") })).unwrap();
        assert!(text_at(&api.call("export", &json!({ "from": "run", "orderList": [2] })), "message").contains("is not done"));
        let only = ask(&api, "export", json!({ "from": "run" })).unwrap();
        assert_eq!((list_at(&only, "fileList").len(), PathBuf::from(text_at(&only["fileList"][0], "path")).parent().map(Path::to_path_buf)), (1, Some(PathBuf::from(text_at(&run, "outDir")).join("export"))));
        ask(&api, "run/close", json!({})).unwrap();
        // exactly another folder is no place of a run where a config file says where the results go
        assert_eq!(api.call("run/start", &json!({ "runDir": dir.join("elsewhere").to_string_lossy() }))["code"], json!(crate::error::CODE_REFUSED));

        // a check item naming a folder of its own in the plan file: its workbook goes there, under the output
        // folder; one naming none, where the plan file says for every check item, else into export/ of the run;
        // placeholders stand for the place and the name of the check item, of the plan, for the folder of the
        // run; with the workbooks switched off, none is written
        let plan_path = dir.join(SAMPLE_FOLDER_LIST[1]).join(SAMPLE_PLAN_NAME);
        let text = std::fs::read_to_string(&plan_path).unwrap();
        let first_id = text_at(&ask(&api, "setup/get", json!({})).unwrap()["plan"]["chosen"]["actionList"][0], "id").to_string();
        let marked = text.replacen(&format!("    - id: {first_id}\n"), &format!("    - id: {first_id}\n      outputFolder: 項目別/${{index%2d}}.一つ目\n"), 1);
        assert_ne!(marked, text, "the example plan lists its actions otherwise: {first_id}");
        std::fs::write(&plan_path, &marked).unwrap();
        let before = text_at(&ask(&api, "setup/get", json!({})).unwrap()["plan"]["chosen"], "hash").to_string();
        let setup = ask(&api, "plan/open", json!({ "path": plan_path.to_string_lossy() })).unwrap();
        // where its results go is nothing of the plan as run: the same hash
        assert_eq!(text_at(&setup["plan"]["chosen"], "hash"), before);
        assert_eq!(text_at(&setup["plan"]["chosen"]["actionList"][0], "outputFolder"), "項目別/01.一つ目");
        let run = ask(&api, "run/start", json!({ "language": "ja" })).unwrap();
        let out = PathBuf::from(text_at(&run, "outDir"));
        let run = action_run(&api, 1);
        let own = PathBuf::from(text_at(&run["actionList"][0]["autoExport"], "path"));
        assert_eq!(own.parent(), Some(dir.join(SAMPLE_FOLDER_LIST[2]).join("項目別").join("01.一つ目").as_path()), "{:?}", run["actionList"][0]["autoExport"]);
        assert!(own.is_file());
        let run = action_run(&api, 2);
        assert_eq!(PathBuf::from(text_at(&run["actionList"][1]["autoExport"], "path")).parent(), Some(out.join("export").as_path()));
        ask(&api, "run/close", json!({})).unwrap();

        // the plan file saying the folder of its runs and the folder of every check item, with placeholders:
        // the plan by its place in the list and its name, each check item by the run, its place and its kind
        let both = marked.replacen("\nversionList:", "\noutputFolder: ${index:02}.${name}\nactionOutputFolder: まとめ/${run}/${index:02}_${kind}\nversionList:", 1);
        assert_ne!(both, marked);
        std::fs::write(&plan_path, &both).unwrap();
        let setup = ask(&api, "plan/open", json!({ "path": plan_path.to_string_lossy() })).unwrap();
        assert_eq!(text_at(&setup["plan"]["chosen"], "hash"), before);
        assert_eq!(text_at(&setup["plan"]["chosen"]["actionList"][1], "outputFolder"), "まとめ/${run}/02_row-compare");
        let said = ask(&api, "output/check", json!({})).unwrap();
        assert_eq!(PathBuf::from(text_at(&said, "planDir")), dir.join(SAMPLE_FOLDER_LIST[2]).join(format!("01.{}", pack::PLAN_NAME)));
        let run = ask(&api, "run/start", json!({})).unwrap();
        let out = PathBuf::from(text_at(&run, "outDir"));
        assert_eq!(out.parent(), Some(dir.join(SAMPLE_FOLDER_LIST[2]).join(format!("01.{}", pack::PLAN_NAME)).as_path()));
        let run = action_run(&api, 1);
        assert_eq!(PathBuf::from(text_at(&run["actionList"][0]["autoExport"], "path")).parent(), Some(dir.join(SAMPLE_FOLDER_LIST[2]).join("項目別").join("01.一つ目").as_path()));
        let run = action_run(&api, 2);
        let gathered = dir.join(SAMPLE_FOLDER_LIST[2]).join("まとめ").join(out.file_name().unwrap()).join("02_row-compare");
        assert_eq!(PathBuf::from(text_at(&run["actionList"][1]["autoExport"], "path")).parent(), Some(gathered.as_path()), "{:?}", run["actionList"][1]["autoExport"]);
        ask(&api, "run/close", json!({})).unwrap();
        // a placeholder that is none is said where the run would go, and nothing is started
        std::fs::write(&plan_path, both.replacen("${index:02}_${kind}", "${order:02}_${kind}", 1)).unwrap();
        ask(&api, "plan/open", json!({ "path": plan_path.to_string_lossy() })).unwrap();
        for name in ["output/check", "run/start"] {
            let refused = api.call(name, &json!({}));
            assert!(text_at(&refused, "message").contains("${order} is no placeholder here"), "{name}: {refused}");
        }
        std::fs::write(&plan_path, &both).unwrap();
        ask(&api, "plan/open", json!({ "path": plan_path.to_string_lossy() })).unwrap();

        let run = ask(&api, "run/start", json!({ "autoExcel": false })).unwrap();
        assert_eq!(run["isAutoExcel"], json!(false));
        let run = action_run(&api, 1);
        assert!(run["actionList"][0]["autoExport"].is_null() && !PathBuf::from(text_at(&run, "outDir")).join("export").exists());
        ask(&api, "run/close", json!({})).unwrap();
        ask(&api, "demo/leave", json!({})).unwrap();
        api.exit();
        std::fs::remove_dir_all(&dir).ok();
    }
}
