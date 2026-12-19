//! The config folder (doc/chk_impl_exec_tool.md#the-config-folder; the mechanism, which the other tools
//! of db-migration-tool take later: doc/dmt_impl_config.md#a-config-folder-beside-the-executable): **a
//! folder named `config` beside the executable**, holding a config file (`config.yaml`, in the format
//! `dmt.check-exec-config/1`) and the files it names by their paths inside the folder. Found at launch,
//! it puts the tool into the mode its `mode` says; none found, the tool is as ever.
//!
//! ```text
//! {folder of the executable}/
//!   MigrationCheckExec.exe
//!   config/
//!     config.yaml               format, mode, description?, plan { file, id?, version? },
//!                               connection: { source: FILE | [FILE…], target: FILE | [FILE…] } | demonstration
//!     check-plan.zip            the files it names, by their paths inside the folder
//!     source.yaml, target.yaml
//!     2026-12-16_14-30-05+09/   a run of the mode fixed-run: a folder a Start, named by its time
//! ```
//!
//! Where it is looked for, the first found: `--config DIR` of `chkexec serve` (said), the environment
//! (`CHK_CONFIG_DIR`), the folder `config` beside the executable (beside the `.app` on macOS). A config
//! that is wrong is never a crash: what is wrong is said (a problem each, by a code the page words), and
//! the tool stays in the mode, running nothing. The first mode is **fixed-run**: the plan and the
//! connections the folder names filled in and fixed, each Start written into a new folder of it (the
//! refusals are `api.rs`'s, which holds what is read here). **A connection file of the folder may carry its
//! secrets** (`secret`, as the app prepares the folder: doc/chk_impl_run_folder.md): they are used, so nobody
//! types them, and go nowhere else.

use chrono::{DateTime, Local, Offset, TimeZone};
use serde_json::{Value, json};
use std::path::{Component, Path, PathBuf};

use crate::value::{text_at, text_of};

/// the name of the folder looked for beside the executable
pub const DIR_NAME: &str = "config";
/// the config file in it
pub const FILE_NAME: &str = "config.yaml";
pub const FORMAT: &str = "dmt.check-exec-config/1";
pub const FORMAT_PREFIX: &str = "dmt.check-exec-config/";
pub const FORMAT_NUMBER: i64 = 1;
/// the folder said by the environment, before the one beside the executable (a test, the page in a browser)
pub const ENV_DIR: &str = "CHK_CONFIG_DIR";
/// the plan and the connections fixed by the folder, the output folder a new folder of it each Start
pub const MODE_FIXED_RUN: &str = "fixed-run";
pub const MODE_LIST: [&str; 1] = [MODE_FIXED_RUN];
/// `connection: demonstration`: the databases are the demonstration's, simulated inside the tool, which
/// the page sets up through the apis as ever (doc/chk_impl_exec_tool_demo.md)
pub const CONNECTION_DEMONSTRATION: &str = "demonstration";
const KEY_LIST: [&str; 5] = ["format", "mode", "description", "plan", "connection"];
const PLAN_KEY_LIST: [&str; 3] = ["file", "id", "version"];
const SIDE_LIST: [&str; 2] = ["source", "target"];

// ---------- what is wrong

/// Something wrong with the config folder: its code (worded by the page, `view/Config.jsx`), the key
/// of the config file it is about, the value said there, and what a reader of a file said of it
#[derive(Clone, Debug, PartialEq)]
pub struct Problem {
    pub code: &'static str,
    pub key: String,
    pub value: String,
    pub detail: String,
}

impl Problem {
    pub fn new(code: &'static str, key: &str, value: &str) -> Problem {
        Problem { code, key: key.into(), value: value.into(), detail: String::new() }
    }

    pub fn with_detail(mut self, detail: impl Into<String>) -> Problem {
        self.detail = detail.into();
        self
    }

    /// in English, as the command line and the log say it
    pub fn message(&self) -> String {
        let (key, value, detail) = (&self.key, &self.value, &self.detail);
        match self.code {
            "folder-missing" => "the config folder is not there".into(),
            "config-missing" => format!("the folder holds no {FILE_NAME}"),
            "config-unreadable" => format!("{FILE_NAME} cannot be read: {detail}"),
            "format-missing" => format!("{FILE_NAME} says no format: it begins with format: {FORMAT}"),
            "format-other" => format!("{FILE_NAME} says the format {value}, not {FORMAT}"),
            "format-later" => format!("{FILE_NAME} is written in the format {value}, which this version of the tool does not read yet: update the tool"),
            "key-unknown" => format!("{key} is no key of a config file of this tool"),
            "key-missing" => format!("{key} is not said"),
            "mode-unknown" => format!("the mode {value} is not one this tool knows ({})", MODE_LIST.join(", ")),
            "plan-shape" => "plan is a mapping: its file, and which plan and which version of it (id, version)".into(),
            "version-wrong" => format!("{key} is the number of a version (1, 2, …), not {value}"),
            "connection-shape" => format!("{key} is the word {CONNECTION_DEMONSTRATION}, or the connection files of the source and of the target"),
            "path-outside" => format!("{key} names {value}: a file of the config folder is named by its path inside the folder"),
            "path-missing" => format!("{key} names {value}, which is not in the config folder"),
            "demo-absent" => format!("{key} says {CONNECTION_DEMONSTRATION}, and this build of the tool has no demonstration"),
            "plan-unread" => format!("the plan file {value} could not be read: {detail}"),
            "plan-which" => format!("the plan file holds several plans: plan.id says which one is run ({value})"),
            "plan-absent" => format!("the plan file holds no plan {value}"),
            "plan-unchosen" => format!("the plan could not be chosen: {detail}"),
            "connection-unread" => format!("the connection file {value} ({key}) could not be read: {detail}"),
            other => format!("{other}: {key} {value} {detail}"),
        }
    }

    pub fn view(&self) -> Value {
        json!({ "code": self.code, "key": self.key, "value": self.value, "detail": self.detail, "message": self.message() })
    }
}

// ---------- what a config file says

/// the plan file of the folder, and which plan and which version of it
#[derive(Clone, Debug)]
pub struct PlanSaid {
    /// as the config file says it, and the whole path
    pub file: String,
    pub path: PathBuf,
    pub id: Option<String>,
    pub version: Option<usize>,
}

#[derive(Clone, Debug)]
pub enum ConnectionSaid {
    /// the connection files of each side, each as the config file says it and its whole path
    File { source: Vec<(String, PathBuf)>, target: Vec<(String, PathBuf)> },
    Demonstration,
}

#[derive(Clone, Debug)]
pub struct Config {
    pub mode: String,
    /// a person's own words of what the folder is for, shown as they are
    pub description: String,
    pub plan: PlanSaid,
    pub connection: ConnectionSaid,
}

/// A config folder found at launch: where, how it was found, what its file says when that could be
/// read, and every problem (of the file, and of what the api met setting it up, added by api.rs)
#[derive(Clone, Debug)]
pub struct Found {
    pub dir: PathBuf,
    /// option (--config), environment (CHK_CONFIG_DIR), beside (the folder beside the executable)
    pub from: &'static str,
    pub config: Option<Config>,
    pub problem_list: Vec<Problem>,
}

impl Found {
    pub fn is_sound(&self) -> bool {
        self.config.is_some() && self.problem_list.is_empty()
    }

    pub fn is_demonstration(&self) -> bool {
        matches!(self.config.as_ref().map(|config| &config.connection), Some(ConnectionSaid::Demonstration))
    }

    /// what the page shows of it (setup/get `config`, config/state)
    pub fn view(&self) -> Value {
        let config = self.config.as_ref();
        let file_list = |side: &str| -> Vec<String> {
            match config.map(|config| &config.connection) {
                Some(ConnectionSaid::File { source, target }) => (if side == "source" { source } else { target }).iter().map(|(said, _)| said.clone()).collect(),
                _ => Vec::new(),
            }
        };
        json!({
            "dir": self.dir.to_string_lossy(),
            "file": self.dir.join(FILE_NAME).to_string_lossy(),
            "from": self.from,
            // fixed: the mode entered; wrong: said, and nothing runs until the folder is put right
            "state": if self.is_sound() { "fixed" } else { "wrong" },
            "mode": config.map(|config| config.mode.clone()),
            "description": config.map(|config| config.description.clone()).unwrap_or_default(),
            "plan": config.map(|config| json!({ "file": config.plan.file, "id": config.plan.id, "version": config.plan.version })),
            "connection": config.map(|config| match config.connection { ConnectionSaid::Demonstration => CONNECTION_DEMONSTRATION, ConnectionSaid::File { .. } => "file" }),
            "connectionFile": { "source": file_list("source"), "target": file_list("target") },
            "problemList": self.problem_list.iter().map(Problem::view).collect::<Vec<_>>(),
            // the name the folder of a run started now would have
            "runFolderExample": run_folder_name(&Local::now()),
        })
    }
}

// ---------- where it is

/// The folder of the executable; on macOS, the folder beside the `.app` (the executable is inside it)
pub fn exe_dir() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?.to_path_buf();
    // {name}.app/Contents/MacOS/{exe}
    if dir.file_name().is_some_and(|name| name == "MacOS")
        && let Some(bundle) = dir.parent().and_then(Path::parent).filter(|bundle| bundle.extension().is_some_and(|ext| ext == "app"))
    {
        return bundle.parent().map(Path::to_path_buf);
    }
    Some(dir)
}

/// Where the config folder is, the first found: said (`--config`), the environment, beside the
/// executable. A folder said is taken even if it is not there (that is said); the one beside the
/// executable only when it is there
pub fn dir_find(said: Option<&Path>) -> Option<(PathBuf, &'static str)> {
    if let Some(said) = said {
        return Some((absolute(said), "option"));
    }
    if let Some(said) = std::env::var_os(ENV_DIR).filter(|said| !said.is_empty()) {
        return Some((absolute(Path::new(&said)), "environment"));
    }
    let beside = exe_dir()?.join(DIR_NAME);
    beside.is_dir().then_some((beside, "beside"))
}

fn absolute(path: &Path) -> PathBuf {
    if path.is_absolute() { path.to_path_buf() } else { std::env::current_dir().map(|dir| dir.join(path)).unwrap_or_else(|_| path.to_path_buf()) }
}

/// the config folder at launch, read: None when there is none
pub fn launch_find(said: Option<&Path>) -> Option<Found> {
    dir_find(said).map(|(dir, from)| read(&dir, from))
}

// ---------- reading it

/// a path the config file says: inside the folder (relative, never climbing out of it), and there
fn path_in(dir: &Path, key: &str, said: &str, problem_list: &mut Vec<Problem>) -> Option<PathBuf> {
    let relative = Path::new(said);
    let is_unix_relative = !said.trim().is_empty() && !said.contains('\\') && relative.components().all(|part| matches!(part, Component::Normal(_) | Component::CurDir));
    let is_inside = is_unix_relative || is_windows_relative(said);
    if !is_inside {
        problem_list.push(Problem::new("path-outside", key, said));
        return None;
    }
    let path = dir.join(said.replace('\\', "/"));
    if !path.is_file() {
        problem_list.push(Problem::new("path-missing", key, said));
        return None;
    }
    Some(path)
}

/// a path written the Windows way (sub\file.yaml), still inside the folder
fn is_windows_relative(said: &str) -> bool {
    said.contains('\\') && !said.contains(':') && !said.starts_with('\\') && said.split(['\\', '/']).all(|part| !part.is_empty() && part != "..")
}

fn keys_check(map: &Value, known: &[&str], prefix: &str, problem_list: &mut Vec<Problem>) {
    for key in map.as_object().map(|map| map.keys().cloned().collect::<Vec<_>>()).unwrap_or_default() {
        if !known.contains(&key.as_str()) {
            problem_list.push(Problem::new("key-unknown", &format!("{prefix}{key}"), ""));
        }
    }
}

/// the connection files of a side: a path, or a list of them (several accounts of one side)
fn side_read(dir: &Path, raw: &Value, side: &str, problem_list: &mut Vec<Problem>) -> Vec<(String, PathBuf)> {
    let key = format!("connection.{side}");
    let said_list: Vec<String> = match raw.get(side) {
        None | Some(Value::Null) => {
            problem_list.push(Problem::new("key-missing", &key, ""));
            return Vec::new();
        }
        Some(Value::String(said)) => vec![said.clone()],
        Some(Value::Array(list)) if !list.is_empty() && list.iter().all(Value::is_string) => list.iter().map(text_of).collect(),
        Some(_) => {
            problem_list.push(Problem::new("connection-shape", &key, ""));
            return Vec::new();
        }
    };
    said_list.into_iter().filter_map(|said| path_in(dir, &key, &said, problem_list).map(|path| (said, path))).collect()
}

/// The config folder read: what its file says, and every problem of it (none: the mode is entered).
/// What the files it names hold is read by the api setting the setup up (api.rs `config_load`)
pub fn read(dir: &Path, from: &'static str) -> Found {
    let mut problem_list = Vec::new();
    let config = config_read(dir, &mut problem_list);
    // a file with anything wrong in it is not followed at all: the folder is wrong, and said so
    let config = if problem_list.is_empty() { config } else { None };
    Found { dir: dir.to_path_buf(), from, config, problem_list }
}

fn config_read(dir: &Path, problem_list: &mut Vec<Problem>) -> Option<Config> {
    if !dir.is_dir() {
        problem_list.push(Problem::new("folder-missing", "", ""));
        return None;
    }
    let path = dir.join(FILE_NAME);
    if !path.is_file() {
        problem_list.push(Problem::new("config-missing", "", FILE_NAME));
        return None;
    }
    let text = match std::fs::read(&path).map_err(|error| error.to_string()).and_then(|bytes| String::from_utf8(bytes).map_err(|_| "it is not a text in UTF-8".to_string())) {
        Ok(text) => text,
        Err(why) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail(why));
            return None;
        }
    };
    let raw = match dmt_base::yaml::yaml_read(&text) {
        Ok(raw) if raw.is_object() => raw,
        Ok(_) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail("a config file is a mapping: format, mode, plan, connection"));
            return None;
        }
        Err(error) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail(error.message));
            return None;
        }
    };
    // its format first: a later one is not read further
    let format = raw.get("format").map(text_of).unwrap_or_default();
    match dmt_base::yaml::format_number_of(raw.get("format"), FORMAT_PREFIX) {
        _ if format.is_empty() => problem_list.push(Problem::new("format-missing", "format", "")),
        None => problem_list.push(Problem::new("format-other", "format", &format)),
        Some(number) if number > FORMAT_NUMBER => {
            problem_list.push(Problem::new("format-later", "format", &format));
            return None;
        }
        Some(_) => {}
    }
    keys_check(&raw, &KEY_LIST, "", problem_list);
    let mode = text_at(&raw, "mode").trim().to_string();
    if mode.is_empty() {
        problem_list.push(Problem::new("key-missing", "mode", ""));
    } else if !MODE_LIST.contains(&mode.as_str()) {
        problem_list.push(Problem::new("mode-unknown", "mode", &mode));
    }
    // the plan: its file, and which plan and version of it
    let plan = match raw.get("plan") {
        None | Some(Value::Null) => {
            problem_list.push(Problem::new("key-missing", "plan", ""));
            None
        }
        Some(plan) if plan.is_object() => {
            keys_check(plan, &PLAN_KEY_LIST, "plan.", problem_list);
            let file = plan.get("file").map(text_of).unwrap_or_default();
            let path = if file.trim().is_empty() {
                problem_list.push(Problem::new("key-missing", "plan.file", ""));
                None
            } else {
                path_in(dir, "plan.file", &file, problem_list)
            };
            let id = plan.get("id").map(text_of).map(|id| id.trim().to_string()).filter(|id| !id.is_empty());
            let version = match plan.get("version") {
                None | Some(Value::Null) => None,
                Some(said) => match said.as_u64().filter(|number| *number >= 1) {
                    Some(number) => Some(number as usize),
                    None => {
                        problem_list.push(Problem::new("version-wrong", "plan.version", &text_of(said)));
                        None
                    }
                },
            };
            path.map(|path| PlanSaid { file, path, id, version })
        }
        Some(_) => {
            problem_list.push(Problem::new("plan-shape", "plan", ""));
            None
        }
    };
    // the connections: the files of each side, or the demonstration's
    let connection = match raw.get("connection") {
        None | Some(Value::Null) => {
            problem_list.push(Problem::new("key-missing", "connection", ""));
            None
        }
        Some(Value::String(said)) if said.trim() == CONNECTION_DEMONSTRATION => {
            if cfg!(feature = "demo") {
                Some(ConnectionSaid::Demonstration)
            } else {
                problem_list.push(Problem::new("demo-absent", "connection", said));
                None
            }
        }
        Some(said) if said.is_object() => {
            keys_check(said, &SIDE_LIST, "connection.", problem_list);
            let source = side_read(dir, said, "source", problem_list);
            let target = side_read(dir, said, "target", problem_list);
            Some(ConnectionSaid::File { source, target })
        }
        Some(_) => {
            problem_list.push(Problem::new("connection-shape", "connection", ""));
            None
        }
    };
    Some(Config { mode, description: text_at(&raw, "description").trim().to_string(), plan: plan?, connection: connection? })
}

// ---------- the folders of the runs

/// The name of the folder of a run started at a time: its local time, sortable, with its zone, as every
/// time the tools show carries it (`2026-12-16_14-30-05+09`; `+0530` of a zone not of whole hours)
pub fn run_folder_name<Tz: TimeZone>(time: &DateTime<Tz>) -> String {
    let offset = time.offset().fix().local_minus_utc();
    let (sign, offset) = if offset < 0 { ('-', -offset) } else { ('+', offset) };
    let (hour, minute) = (offset / 3600, offset % 3600 / 60);
    let zone = if minute == 0 { format!("{sign}{hour:02}") } else { format!("{sign}{hour:02}{minute:02}") };
    format!("{}{zone}", time.naive_local().format("%Y-%m-%d_%H-%M-%S"))
}

/// The folder a run started now is written into: a new folder of the config folder, named by the time;
/// two started in one second, the second `_2` after it, so a run never meets another
pub fn run_folder_new(dir: &Path) -> PathBuf {
    let name = run_folder_name(&Local::now());
    let mut path = dir.join(&name);
    let mut count = 2;
    while path.exists() {
        path = dir.join(format!("{name}_{count}"));
        count += 1;
    }
    path
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::FixedOffset;

    fn folder(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("chkexec-test-config-{name}-{}", crate::output::id_new()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn code_list(found: &Found) -> Vec<(&str, &str)> {
        found.problem_list.iter().map(|one| (one.code, one.key.as_str())).collect()
    }

    const GOOD: &str = "format: dmt.check-exec-config/1\nmode: fixed-run\ndescription: rehearsal 2\nplan:\n  file: plan.zip\n  id: p1\n  version: 2\nconnection:\n  source: legacy.yaml\n  target: [cloud-1.yaml, sub/cloud-2.yaml]\n";

    fn good_folder() -> PathBuf {
        let dir = folder("good");
        for file in ["plan.zip", "legacy.yaml", "cloud-1.yaml", "sub/cloud-2.yaml"] {
            std::fs::create_dir_all(dir.join(file).parent().unwrap()).unwrap();
            std::fs::write(dir.join(file), b"x").unwrap();
        }
        std::fs::write(dir.join(FILE_NAME), GOOD).unwrap();
        dir
    }

    #[test]
    fn a_config_folder_is_read() {
        let dir = good_folder();
        let found = read(&dir, "option");
        assert!(found.is_sound(), "{:?}", found.problem_list);
        let config = found.config.as_ref().unwrap();
        assert_eq!((config.mode.as_str(), config.description.as_str()), ("fixed-run", "rehearsal 2"));
        assert_eq!((config.plan.path.clone(), config.plan.id.as_deref(), config.plan.version), (dir.join("plan.zip"), Some("p1"), Some(2)));
        let ConnectionSaid::File { source, target } = &config.connection else { panic!("not the files") };
        assert_eq!((source.len(), target.len()), (1, 2));
        assert_eq!(target[1].1, dir.join("sub/cloud-2.yaml"));
        let view = found.view();
        assert_eq!((text_at(&view, "state"), text_at(&view, "connection")), ("fixed", "file"));
        assert_eq!(view["connectionFile"]["target"], json!(["cloud-1.yaml", "sub/cloud-2.yaml"]));
        // a folder said is the one taken, before the environment and the one beside the executable
        assert_eq!(dir_find(Some(&dir)), Some((dir.clone(), "option")));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn what_is_wrong_is_said_never_a_crash() {
        // no folder, no file, no YAML, not a mapping
        assert_eq!(code_list(&read(Path::new("/no/such/chkexec/config"), "option")), [("folder-missing", "")]);
        let dir = folder("wrong");
        assert_eq!(code_list(&read(&dir, "beside")), [("config-missing", "")]);
        std::fs::write(dir.join(FILE_NAME), "format: [unclosed\n").unwrap();
        assert_eq!(code_list(&read(&dir, "beside")), [("config-unreadable", "")]);
        std::fs::write(dir.join(FILE_NAME), "- a list\n").unwrap();
        assert_eq!(code_list(&read(&dir, "beside")), [("config-unreadable", "")]);
        // a later format is not read further; another one is said, and the rest read
        std::fs::write(dir.join(FILE_NAME), "format: dmt.check-exec-config/2\nmode: x\n").unwrap();
        assert_eq!(code_list(&read(&dir, "beside")), [("format-later", "format")]);
        // every key wrong, each said
        std::fs::write(dir.join(FILE_NAME), "format: dmt.resource/1\nmode: free\ncolour: red\nplan:\n  file: ../plan.zip\n  version: zero\n  what: 1\nconnection:\n  source: /etc/legacy.yaml\n  target: missing.yaml\n  third: x.yaml\n").unwrap();
        let found = read(&dir, "beside");
        assert!(found.config.is_none());
        assert_eq!(
            code_list(&found),
            [
                ("format-other", "format"),
                ("key-unknown", "colour"),
                ("mode-unknown", "mode"),
                ("key-unknown", "plan.what"),
                ("path-outside", "plan.file"),
                ("version-wrong", "plan.version"),
                ("key-unknown", "connection.third"),
                ("path-outside", "connection.source"),
                ("path-missing", "connection.target"),
            ]
        );
        assert!(found.problem_list[4].message().contains("../plan.zip"));
        let view = found.view();
        assert_eq!(text_at(&view, "state"), "wrong");
        assert_eq!(view["problemList"].as_array().map(Vec::len), Some(9));
        // what is missing, and a connection said of neither form
        std::fs::write(dir.join(FILE_NAME), "connection: somewhere\n").unwrap();
        assert_eq!(code_list(&read(&dir, "beside")), [("format-missing", "format"), ("key-missing", "mode"), ("key-missing", "plan"), ("connection-shape", "connection")]);
        std::fs::write(dir.join(FILE_NAME), "format: dmt.check-exec-config/1\nmode: fixed-run\nplan: plan.zip\nconnection: { source: [] }\n").unwrap();
        assert_eq!(code_list(&read(&dir, "beside")), [("plan-shape", "plan"), ("connection-shape", "connection.source"), ("key-missing", "connection.target")]);
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn the_demonstration_is_a_connection_a_config_can_say() {
        let dir = good_folder();
        std::fs::write(dir.join(FILE_NAME), "format: dmt.check-exec-config/1\nmode: fixed-run\nplan: { file: plan.zip }\nconnection: demonstration\n").unwrap();
        let found = read(&dir, "beside");
        assert!(found.is_sound(), "{:?}", found.problem_list);
        assert!(found.is_demonstration());
        assert_eq!(text_at(&found.view(), "connection"), CONNECTION_DEMONSTRATION);
        std::fs::remove_dir_all(&dir).ok();
    }

    /// the answer of an api: its data, or what it refused
    fn ask(api: &crate::api::Api, name: &str, param: Value) -> std::result::Result<Value, (i64, String)> {
        let answer = api.call(name, &param);
        if answer["code"] == json!(0) { Ok(answer["data"].clone()) } else { Err((answer["code"].as_i64().unwrap_or(0), text_at(&answer, "message").to_string())) }
    }

    /// A folder made of the example of real connections, as a person makes it: the files of
    /// example-real/ copied up, the plan file named as its config.yaml says
    #[cfg(feature = "demo")]
    fn folder_of_real_example() -> PathBuf {
        let dir = folder("real");
        std::fs::remove_dir_all(&dir).ok();
        ask(&crate::api::Api::new(), "demo/config-sample", json!({ "path": dir.to_string_lossy() })).unwrap();
        std::fs::rename(dir.join("demo-check-plan.zip"), dir.join("check-plan.zip")).unwrap();
        for name in [FILE_NAME, "source-legacy.yaml", "target-cloud.yaml"] {
            std::fs::copy(dir.join("example-real").join(name), dir.join(name)).unwrap();
        }
        dir
    }

    /// The mode fixed-run: what the folder names is set up at launch, and every change of it refused,
    /// saying the folder; what is a person's own (a secret typed) is not
    #[cfg(feature = "demo")]
    #[test]
    fn the_setup_is_fixed_by_a_folder_of_connection_files() {
        let dir = folder_of_real_example();
        let found = read(&dir, "option");
        assert!(found.is_sound(), "{:?}", found.problem_list);
        let api = crate::api::Api::new();
        api.config_load(Some(found));
        let setup = ask(&api, "setup/get", json!({})).unwrap();
        assert_eq!((text_at(&setup["config"], "state"), text_at(&setup["config"], "connection")), ("fixed", "file"), "{}", setup["config"]);
        assert_eq!(setup["config"], ask(&api, "config/state", json!({})).unwrap());
        assert_eq!(text_at(&setup["plan"]["chosen"], "id"), "demo-check-plan");
        let connection_list = crate::value::list_at(&setup, "connectionList");
        let said: Vec<(&str, &str, &str)> = connection_list.iter().map(|one| (text_at(one, "side"), text_at(one, "name"), text_at(one, "authKind"))).collect();
        assert_eq!(said, [("source", "移行元（オンプレミス）", "ntlm"), ("target", "移行先（Dataverse）", "oauth-client-credentials")]);
        let id = text_at(&connection_list[0], "id").to_string();
        for (name, param) in [
            ("plan/open", json!({ "path": dir.join("check-plan.zip").to_string_lossy() })),
            ("plan/choose", json!({ "kind": "versioned-plan", "id": "demo-check-plan", "version": 1 })),
            ("plan/close", json!({})),
            ("connection/add", json!({ "side": "target", "path": dir.join("target-cloud.yaml").to_string_lossy() })),
            ("connection/remove", json!({ "id": id })),
            ("connection/option/set", json!({ "id": id, "workerPerConnection": 2 })),
            ("run/start", json!({ "outDir": dir.join("elsewhere").to_string_lossy() })),
            ("demo/start", json!({})),
            ("demo/leave", json!({})),
        ] {
            let (code, message) = ask(&api, name, param).unwrap_err();
            assert_eq!(code, crate::error::CODE_REFUSED as i64, "{name}: {message}");
            assert!(message.contains(&*dir.to_string_lossy()), "{name}: {message}");
        }
        // what the folder does not fix: a secret typed, the setup read
        let setup = ask(&api, "connection/secret/set", json!({ "id": id, "secret": { "password": "typed" } })).unwrap();
        assert_eq!(setup["connectionList"][0]["secretGiven"], json!(["password"]));
        assert_eq!(crate::value::list_at(&setup, "connectionList").len(), 2);
        std::fs::remove_dir_all(&dir).ok();
    }

    /// A folder the app prepared with the secrets of its connections: nobody types them; a file added by hand
    /// keeps its secrets to itself
    #[cfg(feature = "demo")]
    #[test]
    fn the_secrets_a_folder_carries_are_used_and_never_shown() {
        let dir = folder_of_real_example();
        let path = dir.join("source-legacy.yaml");
        let text = std::fs::read_to_string(&path).unwrap();
        std::fs::write(&path, format!("{}\nsecret:\n  password: carried-in-the-file\n", text.trim_end())).unwrap();
        let api = crate::api::Api::new();
        api.config_load(launch_find(Some(&dir)));
        let setup = ask(&api, "setup/get", json!({})).unwrap();
        assert_eq!(text_at(&setup["config"], "state"), "fixed", "{}", setup["config"]);
        assert_eq!((setup["connectionList"][0]["secretGiven"].clone(), text_at(&setup["connectionList"][0], "lack")), (json!(["password"]), ""));
        assert_eq!(setup["connectionList"][1]["secretGiven"], json!([]));
        assert!(!setup.to_string().contains("carried-in-the-file"));
        // the same file chosen by a person in the window, with no config folder: its password is typed
        let api = crate::api::Api::new();
        let setup = ask(&api, "connection/add", json!({ "side": "source", "path": path.to_string_lossy() })).unwrap();
        assert_eq!(setup["connectionList"][0]["secretGiven"], json!([]));
        std::fs::remove_dir_all(&dir).ok();
    }

    /// What the folder names and cannot be read is said, everything at once, and nothing runs
    #[cfg(feature = "demo")]
    #[test]
    fn a_folder_naming_what_cannot_be_read_is_wrong_and_runs_nothing() {
        let dir = folder_of_real_example();
        std::fs::write(dir.join("check-plan.zip"), b"not a pack").unwrap();
        std::fs::write(dir.join("target-cloud.yaml"), "format: dmt.resource/1\nkind: database\nitemList: []\n").unwrap();
        let api = crate::api::Api::new();
        api.config_load(launch_find(Some(&dir)));
        let state = ask(&api, "config/state", json!({})).unwrap();
        assert_eq!(text_at(&state, "state"), "wrong");
        let code_list: Vec<(&str, &str)> = crate::value::list_at(&state, "problemList").iter().map(|one| (text_at(one, "code"), text_at(one, "key"))).collect();
        assert_eq!(code_list, [("plan-unread", "plan.file"), ("connection-unread", "connection.target")]);
        let (code, message) = ask(&api, "run/start", json!({})).unwrap_err();
        assert_eq!(code, crate::error::CODE_REFUSED as i64);
        assert!(message.contains("is wrong, so nothing is run") && message.contains("(and 1 more)"), "{message}");
        assert_eq!(ask(&api, "plan/close", json!({})).unwrap_err().0, crate::error::CODE_REFUSED as i64);
        // a plan the file does not hold
        let dir_2 = folder_of_real_example();
        let text = std::fs::read_to_string(dir_2.join(FILE_NAME)).unwrap().replace("  file: check-plan.zip\n", "  file: check-plan.zip\n  id: no-such-plan\n");
        std::fs::write(dir_2.join(FILE_NAME), text).unwrap();
        let api = crate::api::Api::new();
        api.config_load(launch_find(Some(&dir_2)));
        let state = ask(&api, "config/state", json!({})).unwrap();
        assert_eq!(state["problemList"][0]["code"], json!("plan-absent"), "{state}");
        // none found: the tool as ever
        let api = crate::api::Api::new();
        api.config_load(None);
        assert!(ask(&api, "config/state", json!({})).unwrap().is_null());
        assert_eq!(ask(&api, "plan/close", json!({})).unwrap()["config"], Value::Null);
        std::fs::remove_dir_all(&dir).ok();
        std::fs::remove_dir_all(&dir_2).ok();
    }

    #[test]
    fn a_run_folder_is_named_by_its_local_time_with_its_zone() {
        let at = |offset: i32| FixedOffset::east_opt(offset).unwrap().with_ymd_and_hms(2026, 12, 16, 14, 30, 5).unwrap();
        assert_eq!(run_folder_name(&at(9 * 3600)), "2026-12-16_14-30-05+09");
        assert_eq!(run_folder_name(&at(5 * 3600 + 1800)), "2026-12-16_14-30-05+0530");
        assert_eq!(run_folder_name(&at(-3 * 3600)), "2026-12-16_14-30-05-03");
        assert_eq!(run_folder_name(&at(0)), "2026-12-16_14-30-05+00");
        // sortable: a later time a later name
        assert!(run_folder_name(&at(9 * 3600)) < run_folder_name(&(at(9 * 3600) + chrono::TimeDelta::seconds(60))));
        // two in one second never meet
        let dir = folder("runs");
        let first = run_folder_new(&dir);
        std::fs::create_dir_all(&first).unwrap();
        let second = run_folder_new(&dir);
        assert_ne!(first, second);
        assert_eq!(second.parent(), Some(dir.as_path()));
        std::fs::remove_dir_all(&dir).ok();
    }
}
