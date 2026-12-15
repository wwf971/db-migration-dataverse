//! A plugin run through its host by the Rust main program (doc/dmt_core_resource.md#either-main-program-runs-any-plugin;
//! python's `HostedResource` of `dmt/kind/kind_host.py`): the host of the plugin started as a child process, once a
//! workspace and kind, kept while used, and asked over its standard input and output, a JSON object a line each way.
//! What the plugin takes is resolved here, by the main program (kind_find.rs input_resolve), and handed over: a plugin
//! never asks back.
//!
//! ```text
//! host_start_set(start)          how a host is started: the python found by the backend, the folder of the backend,
//!                                its environment (the data folder, the lease of this window: DMT_INSTANCE_ID, …)
//! host_call(store, kind, name, param)   one question asked of the host of a plugin in the workspace of the store
//! host_stop_all()                every host ended
//! ```
//!
//! A program that started no python (`dmt call`) has no host: what needs the code of a plugin is passed on.

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Mutex, RwLock};

use serde_json::{Value, json};

use dmt_base::error::{Error, Result, external};
use dmt_base::value::{text_at, text_of};

use crate::resource::Store;

/// how a host is started: the python of the machine and what the backend gives the python it starts
#[derive(Clone, Debug)]
pub struct HostStart {
    pub command: String,
    pub arg_list: Vec<String>,
    pub backend_dir: PathBuf,
    pub env_list: Vec<(String, String)>,
}

static START: RwLock<Option<HostStart>> = RwLock::new(None);

pub fn host_start_set(start: HostStart) {
    *START.write().unwrap_or_else(|poison| poison.into_inner()) = Some(start);
}

fn host_start() -> Option<HostStart> {
    START.read().unwrap_or_else(|poison| poison.into_inner()).clone()
}

struct Running {
    child: Child,
    stdin: ChildStdin,
    stdout: BufReader<ChildStdout>,
}

struct Host {
    workspace: PathBuf,
    kind: Value,
    running: Option<Running>,
    count: u64,
}

impl Host {
    fn command(&self, start: &HostStart) -> Command {
        let implement = self.kind.get("implement").and_then(Value::as_object);
        // a plugin of another language: its own executable, the same arguments
        let other = implement.into_iter().flatten().find(|(language, how)| language.as_str() != "python" && how.get("host").and_then(Value::as_str).is_some_and(|host| !host.is_empty()));
        let arg_list = ["--workspace".to_string(), self.workspace.to_string_lossy().into_owned(), "--kind".to_string(), text_at(&self.kind, "id").to_string()];
        let mut command = match other {
            Some((_, how)) => {
                let host = PathBuf::from(text_at(how, "host"));
                let host = if host.is_absolute() { host } else { PathBuf::from(text_at(&self.kind, "dir")).join(host) };
                Command::new(host)
            }
            None => {
                let mut command = Command::new(&start.command);
                command.args(&start.arg_list).args(["-m", "dmt.kind.kind_host"]);
                command
            }
        };
        command.args(arg_list);
        let python_path = match std::env::var_os("PYTHONPATH").filter(|value| !value.is_empty()) {
            Some(before) => std::env::join_paths(std::iter::once(start.backend_dir.clone().into_os_string()).chain(std::env::split_paths(&before).map(PathBuf::into_os_string)))
                .map(|joined| joined.to_string_lossy().into_owned())
                .unwrap_or_else(|_| start.backend_dir.to_string_lossy().into_owned()),
            None => start.backend_dir.to_string_lossy().into_owned(),
        };
        command.current_dir(&start.backend_dir).env("PYTHONUTF8", "1").env("PYTHONPATH", python_path).env_remove("DMT_KIND_HOSTED");
        for (key, value) in &start.env_list {
            command.env(key, value);
        }
        command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000);
        }
        command
    }

    fn start(&mut self, start: &HostStart) -> Result<()> {
        let label = text_at(&self.kind, "label").to_string();
        let mut child = self.command(start).spawn().map_err(|error| external(format!("the host of {label} did not start: {error}")))?;
        let stdin = child.stdin.take().ok_or_else(|| external(format!("the host of {label} did not start: no input")))?;
        let mut stdout = BufReader::new(child.stdout.take().ok_or_else(|| external(format!("the host of {label} did not start: no output")))?);
        let mut first = String::new();
        let _ = stdout.read_line(&mut first);
        let said: Value = serde_json::from_str(first.trim()).unwrap_or(Value::Null);
        if text_at(&said, "event") != "ready" {
            let _ = child.kill();
            let _ = child.wait();
            let why = [text_at(&said, "message").to_string(), first.trim().to_string()].into_iter().find(|one| !one.is_empty()).unwrap_or_else(|| "it said nothing".into());
            return Err(external(format!("the host of {label} did not start: {why}")));
        }
        self.running = Some(Running { child, stdin, stdout });
        Ok(())
    }

    /// its input closed, so it ends by itself; killed when it has not in 3 seconds
    fn stop(&mut self) {
        if let Some(mut running) = self.running.take() {
            drop(running.stdin);
            let until = std::time::Instant::now() + std::time::Duration::from_secs(3);
            while matches!(running.child.try_wait(), Ok(None)) && std::time::Instant::now() < until {
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
            if matches!(running.child.try_wait(), Ok(None)) {
                let _ = running.child.kill();
            }
            let _ = running.child.wait();
        }
    }

    fn ask(&mut self, name: &str, param: &Value) -> std::result::Result<Value, ()> {
        let Some(running) = self.running.as_mut() else { return Err(()) };
        self.count += 1;
        let call_id = self.count.to_string();
        let line = dmt_base::json_text::json_text(&json!({ "id": call_id, "name": name, "param": param }), None, false);
        running.stdin.write_all(format!("{line}\n").as_bytes()).map_err(|_| ())?;
        running.stdin.flush().map_err(|_| ())?;
        loop {
            let mut text = String::new();
            if running.stdout.read_line(&mut text).map_err(|_| ())? == 0 {
                return Err(());
            }
            let Ok(said) = serde_json::from_str::<Value>(text.trim()) else { continue };
            if said.get("id").map(text_of) == Some(call_id.clone()) && said.get("answer").is_some() {
                return Ok(said["answer"].clone());
            }
        }
    }

    /// a question asked; a host that ended is started again once: what it kept is its folder
    fn call(&mut self, start: &HostStart, name: &str, param: &Value) -> Result<Value> {
        for attempt in 1..=2 {
            let is_alive = self.running.as_mut().is_some_and(|running| matches!(running.child.try_wait(), Ok(None)));
            if !is_alive {
                self.stop();
                self.start(start)?;
            }
            match self.ask(name, param) {
                Ok(answer) => {
                    let code = answer.get("code").and_then(Value::as_i64).unwrap_or(-1);
                    if code != 0 {
                        let mut error = Error::new(code as i32, text_at(&answer, "message").to_string());
                        error.data = answer.get("data").cloned().unwrap_or(Value::Null);
                        return Err(error);
                    }
                    return Ok(answer.get("data").cloned().unwrap_or(Value::Null));
                }
                Err(()) => {
                    self.stop();
                    if attempt == 2 {
                        return Err(external(format!("the host of {} does not answer", text_at(&self.kind, "label"))));
                    }
                }
            }
        }
        unreachable!("two attempts answer or refuse")
    }
}

impl Drop for Host {
    fn drop(&mut self) {
        self.stop();
    }
}

type HostKey = (PathBuf, String);
type HostMap = HashMap<HostKey, Arc<Mutex<Host>>>;

static HOST_BY: Mutex<Option<HostMap>> = Mutex::new(None);

fn host_of(store: &Store, kind: &Value) -> Arc<Mutex<Host>> {
    let workspace = store.project.root.clone();
    let key = (std::fs::canonicalize(&workspace).unwrap_or_else(|_| workspace.clone()), text_at(kind, "id").to_string());
    let mut by = HOST_BY.lock().unwrap_or_else(|poison| poison.into_inner());
    by.get_or_insert_with(HashMap::new).entry(key).or_insert_with(|| Arc::new(Mutex::new(Host { workspace, kind: kind.clone(), running: None, count: 0 }))).clone()
}

/// every host ended (the window serving them closed); one asked again is started again
pub fn host_stop_all() {
    let taken = HOST_BY.lock().unwrap_or_else(|poison| poison.into_inner()).take();
    for host in taken.into_iter().flat_map(HashMap::into_values) {
        host.lock().unwrap_or_else(|poison| poison.into_inner()).stop();
    }
}

/// one question asked of the host of a plugin; passed on when this program started no python to run one in
pub fn host_call(store: &Store, kind: &Value, name: &str, param: &Value) -> Result<Value> {
    let Some(start) = host_start() else {
        return Err(crate::api::pass_on(format!("{} runs in python: this program started none to run it in", text_at(kind, "label"))));
    };
    let host = host_of(store, kind);
    let mut host = host.lock().unwrap_or_else(|poison| poison.into_inner());
    host.call(&start, name, param)
}

/// what the host of a plugin has code for: { kind, actionList, exportList }
pub fn host_describe(store: &Store, kind: &Value) -> Result<Value> {
    host_call(store, kind, "describe", &json!({}))
}
