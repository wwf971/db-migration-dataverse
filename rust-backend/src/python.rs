//! The python backend the Rust one passes on to (doc/dmt_impl_rust.md#passing-on): found, started beside
//! it and ended with it, as the main process of the Electron app finds and starts it
//! (`app/electron/main.js`: `pythonFind`, `backendSpawn`, `backendStart`), so a machine needs the same
//! python for both windows and both remember it in the same place.
//!
//! ```text
//! the python          DMT_PYTHON; else the one that ran it last ({data folder}/app-state.json: python,
//!                     the very value the Electron app keeps there), tried as it is; else what a machine
//!                     usually has (Windows: py -3, python, python3), asked side by side, taken in order:
//!                     3.8 or later, with pyyaml, requests and openpyxl
//! the backend         {backend folder}/dmt: DMT_BACKEND_DIR; else resources/backend beside the executable
//!                     (a delivered build); else backend/ of the checkout holding the executable or the
//!                     current folder
//! started as          python -m dmt serve --port 0 --token {its own}, on 127.0.0.1; ready when it says so
//! one window with it  DMT_INSTANCE_ID, DMT_INSTANCE_PID: it registers in the data folder under the id the
//!                     Rust backend gave and the process of the Rust backend, so the two are one window to
//!                     the lease (dmt/core/app_instance.py), and it ends when that process is gone
//! ```

use serde_json::{Value, json};
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::time::Duration;

/// what a person is told the start is doing: (step, text), as the Electron app tells its pages
pub type StatusFn = std::sync::Arc<dyn Fn(&str, &str) + Send + Sync>;

/// a python able to run the backend, kept as the Electron app keeps it (`app-state.json`: python)
#[derive(Debug, Clone, PartialEq)]
pub struct Python {
    pub command: String,
    pub args: Vec<String>,
    pub exe: String,
    pub version: String,
}

impl Python {
    fn to_value(&self) -> Value {
        json!({ "command": self.command, "args": self.args, "exe": self.exe, "version": self.version })
    }

    fn of_value(value: &Value) -> Option<Python> {
        let text = |key: &str| value.get(key).and_then(Value::as_str).map(str::to_string);
        Some(Python {
            command: text("command")?,
            args: value.get("args").and_then(Value::as_array).map(|list| list.iter().filter_map(|one| one.as_str().map(str::to_string)).collect()).unwrap_or_default(),
            exe: text("exe").unwrap_or_default(),
            version: text("version").unwrap_or_default(),
        })
    }

    /// as the pages show it: the program and its version
    pub fn describe(&self) -> String {
        format!("{} ({})", self.exe, self.version)
    }
}

/// the python backend started: its port and token, the python it runs with; ended when dropped
pub struct PythonBackend {
    pub port: u16,
    pub token: String,
    pub python: Python,
    child: Option<Child>,
}

impl PythonBackend {
    pub fn stop(&mut self) {
        if let Some(mut child) = self.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    /// the process is still there
    pub fn is_running(&mut self) -> bool {
        self.child.as_mut().is_some_and(|child| matches!(child.try_wait(), Ok(None)))
    }
}

impl Drop for PythonBackend {
    fn drop(&mut self) {
        self.stop();
    }
}

/// what starting it is given
pub struct PythonStart {
    pub data_dir: PathBuf,
    pub backend_dir: PathBuf,
    /// the project its calls work on when they name none (`dmt --project`)
    pub project_root: Option<PathBuf>,
    /// the id of this backend in the data folder (DMT_INSTANCE_ID)
    pub instance_id: String,
    /// more of its environment (DMT_VIEWER_DIR, DMT_YAML_RUNNER …)
    pub env_list: Vec<(String, String)>,
    pub status: Option<StatusFn>,
}

/// the python of the machine started as the backend: the one remembered, else the one found; what was
/// tried and what it lacked is the error
pub fn python_backend_start(start: &PythonStart) -> Result<PythonBackend, String> {
    let status = |step: &str, text: &str| {
        if let Some(status) = &start.status {
            status(step, text);
        }
    };
    let state_file = start.data_dir.join("app-state.json");
    let is_named = std::env::var_os("DMT_PYTHON").is_some_and(|value| !value.is_empty());
    // the python that ran the backend last time is tried as it is, without being asked again: the start then
    // costs one process. When it no longer runs the backend, a python is looked for
    if !is_named {
        if let Some(remembered) = state_read(&state_file).get("python").and_then(Python::of_value) {
            status("backend", "Starting the backend…");
            match backend_spawn(start, &remembered) {
                Ok(backend) => return Ok(backend),
                Err(_) => state_write(&state_file, "python", Value::Null),
            }
        }
    }
    status("python", "Looking for python…");
    let python = python_find()?;
    status("backend", "Starting the backend…");
    let backend = backend_spawn(start, &python)?;
    // DMT_PYTHON says which one: nothing to remember
    if !is_named {
        state_write(&state_file, "python", python.to_value());
    }
    Ok(backend)
}

// ---------- the python of the machine

/// what a python is asked: where it is, its version, which of the libraries of the backend it lacks
/// (the same lines as app/electron/main.js PYTHON_CHECK)
const PYTHON_CHECK: &str = r#"import json, sys
missing = []
for name in ("yaml", "requests", "openpyxl"):
    try: __import__(name)
    except Exception: missing.append({"yaml": "pyyaml"}.get(name, name))
print(json.dumps({"exe": sys.executable, "version": list(sys.version_info[:3]), "missing": missing}))"#;

struct PythonSeen {
    exe: String,
    version: Vec<u64>,
    missing: Vec<String>,
}

fn command_of(command: &str, arg_list: &[String]) -> Command {
    let mut out = Command::new(command);
    out.args(arg_list);
    window_hide(&mut out);
    out
}

/// a program started from the window opens no console of its own (Windows)
pub fn window_hide(command: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = command;
}

/// one python asked (ten seconds at most): None when it does not run or says nothing readable
fn python_ask(command: &str, arg_list: &[String]) -> Option<PythonSeen> {
    let mut child = command_of(command, &[arg_list, &["-c".to_string(), PYTHON_CHECK.to_string()]].concat()).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().ok()?;
    let mut stdout = child.stdout.take()?;
    let (send, receive) = mpsc::channel();
    std::thread::spawn(move || {
        let mut out = String::new();
        let _ = stdout.read_to_string(&mut out);
        let _ = send.send(out);
    });
    let Ok(out) = receive.recv_timeout(Duration::from_secs(10)) else {
        let _ = child.kill();
        let _ = child.wait();
        return None;
    };
    if !child.wait().ok()?.success() {
        return None;
    }
    let value: Value = serde_json::from_str(out.trim().lines().last()?).ok()?;
    Some(PythonSeen {
        exe: value.get("exe")?.as_str()?.to_string(),
        version: value.get("version")?.as_array()?.iter().filter_map(Value::as_u64).collect(),
        missing: value.get("missing")?.as_array()?.iter().filter_map(|one| one.as_str().map(str::to_string)).collect(),
    })
}

/// a python able to run the backend: DMT_PYTHON first, then what a machine usually has, asked side by
/// side and taken in order. What was found and what it lacks is the error (the words of the Electron app)
pub fn python_find() -> Result<Python, String> {
    let mut candidate_list: Vec<(String, Vec<String>)> = Vec::new();
    if let Some(named) = std::env::var_os("DMT_PYTHON").filter(|value| !value.is_empty()) {
        candidate_list.push((named.to_string_lossy().into_owned(), vec![]));
    }
    if cfg!(windows) {
        candidate_list.extend([("py".to_string(), vec!["-3".to_string()]), ("python".to_string(), vec![]), ("python3".to_string(), vec![])]);
    } else {
        candidate_list.extend(["python3", "python", "/usr/local/bin/python3", "/opt/homebrew/bin/python3"].map(|one| (one.to_string(), vec![])));
    }
    let handle_list: Vec<_> = candidate_list.iter().cloned().map(|(command, arg_list)| std::thread::spawn(move || python_ask(&command, &arg_list))).collect();
    let mut found_list = Vec::new();
    for ((command, arg_list), handle) in candidate_list.into_iter().zip(handle_list) {
        let Some(seen) = handle.join().ok().flatten() else { continue };
        let is_new = seen.version.first().copied().unwrap_or(0) > 3 || (seen.version.first() == Some(&3) && seen.version.get(1).copied().unwrap_or(0) >= 8);
        let version = seen.version.iter().map(u64::to_string).collect::<Vec<_>>().join(".");
        if is_new && seen.missing.is_empty() {
            return Ok(Python { command, args: arg_list, exe: seen.exe, version });
        }
        found_list.push((seen, version, is_new));
    }
    if found_list.is_empty() {
        return Err("No python was found. Install python 3.8 or later (python.org; on Windows tick \"Add python.exe to PATH\"), then: python -m pip install pyyaml requests openpyxl".into());
    }
    let text = found_list
        .iter()
        .map(|(seen, version, is_new)| format!("  {} ({version}){}{}", seen.exe, if *is_new { "" } else { " is older than 3.8" }, if seen.missing.is_empty() { String::new() } else { format!(", lacks {}", seen.missing.join(", ")) }))
        .collect::<Vec<_>>()
        .join("\n");
    let hint = match found_list.iter().find(|(_, _, is_new)| *is_new) {
        Some((usable, _, _)) => format!("\n\nInstall what it lacks:\n  \"{}\" -m pip install pyyaml requests openpyxl", usable.exe),
        None => "\n\nInstall python 3.8 or later.".to_string(),
    };
    Err(format!("No python could run the backend:\n{text}{hint}\n\n(DMT_PYTHON names a python to use.)"))
}

// ---------- the backend started

/// a token nobody else can guess: the python backend's (nobody but this process calls it), the window's
pub fn token_new() -> String {
    use std::hash::{BuildHasher, Hasher};
    let mut text = String::new();
    for index in 0..3u64 {
        let mut hasher = std::collections::hash_map::RandomState::new().build_hasher();
        hasher.write_u64(index);
        hasher.write_u128(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|time| time.as_nanos()).unwrap_or(0));
        hasher.write_u32(std::process::id());
        text.push_str(&format!("{:016x}", hasher.finish()));
    }
    text
}

fn backend_spawn(start: &PythonStart, python: &Python) -> Result<PythonBackend, String> {
    let token = token_new();
    let mut arg_list = python.args.clone();
    arg_list.extend(["-m", "dmt"].map(str::to_string));
    if let Some(root) = &start.project_root {
        arg_list.extend(["--project".to_string(), root.to_string_lossy().into_owned()]);
    }
    arg_list.extend(["serve", "--port", "0", "--token", &token].map(str::to_string));
    let mut command = command_of(&python.command, &arg_list);
    let python_path = match std::env::var_os("PYTHONPATH").filter(|value| !value.is_empty()) {
        Some(before) => std::env::join_paths(std::iter::once(start.backend_dir.clone().into_os_string()).chain(std::env::split_paths(&before).map(PathBuf::into_os_string))).map(|joined| joined.to_string_lossy().into_owned()).unwrap_or_else(|_| start.backend_dir.to_string_lossy().into_owned()),
        None => start.backend_dir.to_string_lossy().into_owned(),
    };
    command
        .current_dir(&start.backend_dir)
        .env("PYTHONUTF8", "1")
        .env("DMT_DATA_DIR", &start.data_dir)
        .env("PYTHONPATH", python_path)
        .env("DMT_INSTANCE_ID", &start.instance_id)
        .env("DMT_INSTANCE_PID", std::process::id().to_string())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (key, value) in &start.env_list {
        command.env(key, value);
    }
    let mut child = command.spawn().map_err(|error| format!("{} could not be started: {error}", python.exe))?;
    let (send, receive) = mpsc::channel::<Result<u16, ()>>();
    // what it says on its error output is passed on, and its last part kept to say why it did not start
    let error_text = std::sync::Arc::new(std::sync::Mutex::new(String::new()));
    if let Some(stderr) = child.stderr.take() {
        let error_text = std::sync::Arc::clone(&error_text);
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines() {
                let Ok(line) = line else { break };
                eprintln!("[dmt] {line}");
                let mut text = error_text.lock().unwrap_or_else(|poison| poison.into_inner());
                text.push_str(&line);
                text.push('\n');
                if text.len() > 2000 {
                    let cut = text.len() - 2000;
                    let cut = (cut..text.len()).find(|at| text.is_char_boundary(*at)).unwrap_or(text.len());
                    text.drain(..cut);
                }
            }
        });
    }
    // its output: the line saying it is ready, then whatever it prints, read so it never waits on a full pipe
    if let Some(stdout) = child.stdout.take() {
        std::thread::spawn(move || {
            let mut is_said = false;
            for line in BufReader::new(stdout).lines() {
                let Ok(line) = line else { break };
                if is_said {
                    continue;
                }
                let event: Value = serde_json::from_str(&line).unwrap_or(Value::Null);
                if event.get("event").and_then(Value::as_str) == Some("ready") {
                    if let Some(port) = event.get("port").and_then(Value::as_u64) {
                        is_said = true;
                        let _ = send.send(Ok(port as u16));
                    }
                }
            }
            if !is_said {
                let _ = send.send(Err(()));
            }
        });
    }
    let error_said = || error_text.lock().map(|text| text.clone()).unwrap_or_default();
    match receive.recv_timeout(Duration::from_secs(30)) {
        Ok(Ok(port)) => Ok(PythonBackend { port, token, python: python.clone(), child: Some(child) }),
        Ok(Err(())) => {
            let code = child.wait().ok().and_then(|status| status.code()).map(|code| code.to_string()).unwrap_or_else(|| "none".into());
            // the error output is read to its end a moment after the process
            std::thread::sleep(Duration::from_millis(100));
            Err(format!("the backend ended at once (code {code}), with {}:\n{}", python.exe, error_said()))
        }
        Err(_) => {
            let _ = child.kill();
            let _ = child.wait();
            Err(format!("the backend did not say it was ready within 30 s\n{}", error_said()))
        }
    }
}

// ---------- app-state.json of the data folder (shared with the Electron app)

fn state_read(file: &Path) -> serde_json::Map<String, Value> {
    std::fs::read_to_string(file).ok().and_then(|text| serde_json::from_str::<Value>(&text).ok()).and_then(|value| value.as_object().cloned()).unwrap_or_default()
}

/// one key changed, the others kept, written whole (a temporary file renamed); a state that cannot be
/// kept is found again at the next start
fn state_write(file: &Path, key: &str, value: Value) {
    let mut state = state_read(file);
    state.insert(key.to_string(), value);
    let temp = file.with_extension("json.tmp");
    if let Ok(text) = serde_json::to_string_pretty(&Value::Object(state)) {
        if std::fs::write(&temp, text).is_ok() {
            let _ = std::fs::rename(&temp, file);
        }
    }
}

// ---------- where things are

/// the folder holding the python package dmt, found as the module head says
pub fn backend_dir_find() -> Result<PathBuf, String> {
    let is_backend = |dir: &Path| dir.join("dmt").join("__init__.py").is_file();
    if let Some(named) = std::env::var_os("DMT_BACKEND_DIR").filter(|value| !value.is_empty()) {
        let dir = PathBuf::from(named);
        return if is_backend(&dir) { Ok(dir) } else { Err(format!("DMT_BACKEND_DIR holds no python package dmt: {}", dir.display())) };
    }
    let exe_dir = std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_path_buf));
    if let Some(dir) = exe_dir.as_ref().map(|dir| dir.join("resources").join("backend")).filter(|dir| is_backend(dir)) {
        return Ok(dir);
    }
    for start in exe_dir.into_iter().chain(std::env::current_dir().ok()) {
        if let Some(root) = repository_root_find(&start) {
            return Ok(root.join("backend"));
        }
    }
    Err("the python backend (its package dmt) is not found: it lies in resources/backend beside the executable, or in backend/ of the checkout; DMT_BACKEND_DIR names it".into())
}

/// the checkout of db-migration-tool holding a folder: the one with app/electron/main.js and backend/dmt
/// (app/electron/data-dir.js finds it so)
pub fn repository_root_find(start: &Path) -> Option<PathBuf> {
    start.ancestors().find(|dir| dir.join("app").join("electron").join("main.js").is_file() && dir.join("backend").join("dmt").join("__init__.py").is_file()).map(Path::to_path_buf)
}

/// what the python backend reads beside itself in a delivered build, said by the environment as the
/// Electron app says it: the viewer of the diagrams (DMT_VIEWER_DIR) and the runner of react-doc's YAML
/// utilities (DMT_YAML_RUNNER, which runs when a Node runtime is found: DMT_NODE, node on the path).
/// From a checkout the backend finds both itself
pub fn resource_env_list(backend_dir: &Path) -> Vec<(String, String)> {
    let mut out = Vec::new();
    let Some(resource_dir) = backend_dir.parent() else { return out };
    for (key, path) in [("DMT_VIEWER_DIR", resource_dir.join("viewer")), ("DMT_YAML_RUNNER", resource_dir.join("yaml-runner").join("yaml-runner.cjs"))] {
        if std::env::var_os(key).is_none() && path.exists() {
            out.push((key.to_string(), path.to_string_lossy().into_owned()));
        }
    }
    out
}
