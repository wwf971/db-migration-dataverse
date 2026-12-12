//! The windows working on one data folder at once (`dmt/core/app_instance.py`,
//! doc/dmt_impl_config.md#several-windows-on-one-data-folder): **one window writes an area at a time**,
//! the one holding the lease of that area; the areas are the workspaces of the tools (`data`) and the
//! workspace of Migration check input (`input`).
//!
//! ```text
//! {data}/instance/{id}.json           a backend serving a window: { id, pid, target, name, area, timeStart,
//!                                     timeBeat }, beaten every 3 s; gone when it ends, stale when its process
//!                                     is gone or it has not beaten for 15 s (removed by whoever finds it so)
//! {data}/instance/lease.json          { id, time }: the backend that may write the workspaces of the tools
//! {data}/instance/lease-input.json    { id, time }: the one that may write the input workspace
//! ```
//!
//! The Rust `dmt serve` registers its window here and beats it; the python backend it starts beside
//! itself takes the same id (DMT_INSTANCE_ID), registers nothing and asks the same files before it
//! writes, so the two are one window (doc/dmt_impl_rust.md#passing-on). The files are python's, byte for
//! byte (`json.dump`).

use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use dmt_base::error::{Result, conflict};
use dmt_base::json_text::json_text;

use crate::fileio::text_write_atomic;
use crate::home::{input_dir, path_same};
use crate::process::pid_alive;

pub const BEAT_SECOND: u64 = 3;
pub const STALE_SECOND: f64 = 15.0;
const FOLDER: &str = "instance";
pub const AREA_DATA: &str = "data";
pub const AREA_INPUT: &str = "input";

fn lease_file_name(area: &str) -> &'static str {
    if area == AREA_INPUT { "lease-input.json" } else { "lease.json" }
}

/// the area of a workspace: input for the workspace of Migration check input, data for any other
pub fn area_of_root(home: &Path, root: Option<&Path>) -> &'static str {
    match root {
        Some(root) if !root.as_os_str().is_empty() && path_same(root, &input_dir(home)) => AREA_INPUT,
        _ => AREA_DATA,
    }
}

fn time_now() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|time| time.as_secs_f64()).unwrap_or(0.0)
}

/// the id of a backend in its data folder, in the form python gives one (`{pid}-{milliseconds}`)
pub fn instance_id_new() -> String {
    let millisecond = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|time| time.as_millis()).unwrap_or(0);
    format!("{}-{}", std::process::id(), millisecond % 100_000_000)
}

fn json_file_read(path: &Path) -> Option<serde_json::Map<String, Value>> {
    let text = std::fs::read_to_string(path).ok()?;
    serde_json::from_str::<Value>(&text).ok()?.as_object().cloned()
}

/// written whole or not at all, as python's `json.dump` writes it
fn json_file_write(path: &Path, data: &Value) -> Result<()> {
    text_write_atomic(path, &json_text(data, None, true))
}

#[derive(Default)]
struct Said {
    target: String,
    name: String,
    /// the area of the workspace its window shows, said at every instance/state ('' until then: data)
    area: String,
}

/// the backend of one window, registered in its data folder
pub struct AppInstance {
    dir: PathBuf,
    home: PathBuf,
    pub id: String,
    time_start: f64,
    said: Mutex<Said>,
    stop: Arc<AtomicBool>,
}

impl AppInstance {
    /// registered and beaten until stopped; a lease is taken when its window first asks for the area it
    /// shows (state): a backend does not know before which workspace its window shows
    pub fn start(home: &Path, id: &str) -> Arc<AppInstance> {
        let instance = Arc::new(AppInstance { dir: home.join(FOLDER), home: home.to_path_buf(), id: id.to_string(), time_start: time_now(), said: Mutex::new(Said::default()), stop: Arc::new(AtomicBool::new(false)) });
        let _ = instance.beat();
        let beating = Arc::clone(&instance);
        std::thread::Builder::new()
            .name("dmt-instance-beat".into())
            .spawn(move || {
                while !beating.stop.load(Ordering::SeqCst) {
                    std::thread::sleep(Duration::from_secs(BEAT_SECOND));
                    if !beating.stop.load(Ordering::SeqCst) {
                        let _ = beating.beat();
                    }
                }
            })
            .ok();
        instance
    }

    fn file(&self) -> PathBuf {
        self.dir.join(format!("{}.json", self.id))
    }

    fn lease_file(&self, area: &str) -> PathBuf {
        self.dir.join(lease_file_name(area))
    }

    fn beat(&self) -> Result<()> {
        let said = self.said.lock().unwrap_or_else(|poison| poison.into_inner());
        let data = json!({ "id": self.id, "pid": std::process::id(), "target": said.target, "name": said.name, "area": said.area, "timeStart": self.time_start, "timeBeat": time_now() });
        drop(said);
        json_file_write(&self.file(), &data)
    }

    /// no window any more: its file goes, and the leases it holds
    pub fn stop(&self) {
        self.stop.store(true, Ordering::SeqCst);
        let mut path_list = vec![self.file()];
        for area in [AREA_DATA, AREA_INPUT] {
            if json_file_read(&self.lease_file(area)).and_then(|lease| lease.get("id").and_then(Value::as_str).map(str::to_string)).as_deref() == Some(self.id.as_str()) {
                path_list.push(self.lease_file(area));
            }
        }
        for path in path_list {
            let _ = std::fs::remove_file(path);
        }
    }

    /// every backend of the data folder still serving a window: its file beaten lately, its process there
    pub fn live_list(&self) -> Vec<serde_json::Map<String, Value>> {
        let mut out = Vec::new();
        let now = time_now();
        let Ok(read) = std::fs::read_dir(&self.dir) else { return out };
        for entry in read.flatten() {
            let name = entry.file_name().to_string_lossy().into_owned();
            if !name.ends_with(".json") || name == lease_file_name(AREA_DATA) || name == lease_file_name(AREA_INPUT) {
                continue;
            }
            let Some(data) = json_file_read(&entry.path()) else { continue };
            if data.get("id").and_then(Value::as_str).unwrap_or("").is_empty() {
                continue;
            }
            let time_beat = data.get("timeBeat").and_then(Value::as_f64).unwrap_or(0.0);
            let pid = data.get("pid").and_then(Value::as_u64).unwrap_or(0) as u32;
            if now - time_beat > STALE_SECOND || !pid_alive(pid) {
                // gone without saying: its file is left over
                let _ = std::fs::remove_file(entry.path());
                continue;
            }
            out.push(data);
        }
        out
    }

    /// the window holding the lease of an area: alive and showing that area (one gone, or showing another
    /// area now, leaves it free)
    pub fn lease_holder_alive(&self, area: &str) -> Option<String> {
        let holder = json_file_read(&self.lease_file(area))?.get("id").and_then(Value::as_str).filter(|id| !id.is_empty())?.to_string();
        if holder == self.id {
            return Some(holder);
        }
        let is_alive = self.live_list().iter().any(|one| one.get("id").and_then(Value::as_str) == Some(holder.as_str()) && area_said(one) == area);
        is_alive.then_some(holder)
    }

    pub fn take(&self, area: &str) -> Result<()> {
        json_file_write(&self.lease_file(area), &json!({ "id": self.id, "time": time_now() }))
    }

    /// what the window says it is (its build target, its name), written at once when it changed
    pub fn said_set(&self, target: &str, name: &str) {
        let is_changed = {
            let mut said = self.said.lock().unwrap_or_else(|poison| poison.into_inner());
            let is_changed = said.target != target || said.name != name;
            said.target = target.to_string();
            said.name = name.to_string();
            is_changed
        };
        if is_changed {
            let _ = self.beat();
        }
    }

    fn area_set(&self, area: &str) {
        let is_changed = {
            let mut said = self.said.lock().unwrap_or_else(|poison| poison.into_inner());
            let is_changed = said.area != area;
            said.area = area.to_string();
            is_changed
        };
        if is_changed {
            let _ = self.beat();
        }
    }

    pub fn target(&self) -> String {
        self.said.lock().unwrap_or_else(|poison| poison.into_inner()).target.clone()
    }

    /// this window in an area: whether it holds its lease, the other windows showing that area
    pub fn state(&self, area: &str) -> Result<Value> {
        self.area_set(area);
        let live = self.live_list();
        let holder = match self.lease_holder_alive(area) {
            Some(holder) => holder,
            None => {
                // nobody alive works there: the one asking takes it at once
                self.take(area)?;
                self.id.clone()
            }
        };
        let other_list: Vec<Value> = live
            .iter()
            .filter(|one| one.get("id").and_then(Value::as_str) != Some(self.id.as_str()) && area_said(one) == area)
            .map(|one| json!({ "id": one.get("id"), "target": one.get("target"), "name": one.get("name"), "timeStart": one.get("timeStart") }))
            .collect();
        Ok(json!({ "id": self.id, "target": self.target(), "area": area, "isHolder": holder == self.id, "holder": holder, "otherList": other_list }))
    }

    /// refused when another live window holds the lease of the area written
    pub fn write_check(&self, root: Option<&Path>) -> Result<()> {
        let area = area_of_root(&self.home, root);
        match self.lease_holder_alive(area) {
            Some(holder) if holder != self.id => Err(conflict("another window works on this data folder now: one window changes it at a time. Click this window to work here")),
            _ => Ok(()),
        }
    }
}

// ---------- the guard of every write of react-doc's files

thread_local! {
    /// the workspace the api call running on this thread works on: what a write is checked against
    static WRITE_ROOT: std::cell::RefCell<Option<PathBuf>> = const { std::cell::RefCell::new(None) };
}

/// the workspace of the call that begins on this thread (the registry says it); answers the one before
pub fn write_root_set(root: Option<PathBuf>) -> Option<PathBuf> {
    WRITE_ROOT.with(|cell| std::mem::replace(&mut *cell.borrow_mut(), root))
}

/// every write of react-doc's files in this process asks the lease of the area it writes first (the
/// workspace of the call: write_root_set), and is refused before anything is written while another
/// window holds it (python's WRITE_GUARD of dmt/schema/frontend_object_write.py)
pub fn write_guard_install(instance: Arc<AppInstance>) {
    react_doc_core::lock::write_guard_set(Some(Arc::new(move || {
        let root = WRITE_ROOT.with(|cell| cell.borrow().clone());
        instance.write_check(root.as_deref()).map_err(|error| react_doc_core::answer::CoreError::changed(error.message))
    })));
}

fn area_said(one: &serde_json::Map<String, Value>) -> &str {
    one.get("area").and_then(Value::as_str).filter(|area| !area.is_empty()).unwrap_or(AREA_DATA)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_first_window_asking_takes_the_lease_and_a_second_is_refused() {
        let home = std::env::temp_dir().join(format!("dmt-core-instance-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&home);
        let one = AppInstance::start(&home, "1-1");
        let two = AppInstance::start(&home, "1-2");
        one.said_set("db-migration-tool", "DB Migration Tool");
        // the second window has said no area yet: it counts as one of the tools (data)
        let state = one.state(AREA_DATA).unwrap();
        assert_eq!((state["isHolder"].clone(), state["otherList"].as_array().unwrap().len()), (json!(true), 1));
        let state = two.state(AREA_DATA).unwrap();
        assert_eq!((state["isHolder"].clone(), state["holder"].clone(), state["otherList"].as_array().unwrap().len()), (json!(false), json!("1-1"), 1));
        assert!(two.write_check(None).is_err());
        assert!(two.write_check(Some(&input_dir(&home))).is_ok());
        two.take(AREA_DATA).unwrap();
        assert!(one.write_check(None).is_err());
        let text = std::fs::read_to_string(home.join("instance").join("1-1.json")).unwrap();
        assert!(text.starts_with(&format!("{{\"id\": \"1-1\", \"pid\": {}, \"target\": \"db-migration-tool\", \"name\": \"DB Migration Tool\", \"area\": \"data\", \"timeStart\": ", std::process::id())));
        one.stop();
        two.stop();
        assert_eq!(std::fs::read_dir(home.join("instance")).unwrap().count(), 0);
        let _ = std::fs::remove_dir_all(&home);
    }
}
