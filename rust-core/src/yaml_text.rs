//! The text of a YAML file a person may edit (`dmt/util/yaml_text.py`, doc/dmt_impl_yaml_text.md): what the person
//! wrote around the values stays as it was, the new text being the text before with only the lines of what
//! changed rewritten.
//!
//! That is done by react-doc's YAML utilities, run through their runner (one request as JSON on stdin, one answer
//! as JSON on stdout), as python runs them:
//!
//! ```text
//! the runner    DMT_YAML_RUNNER; else resources/yaml-runner/yaml-runner.cjs beside the executable; else
//!               app/build/yaml-runner/yaml-runner.cjs of the checkout (beside DMT_BACKEND_DIR, or above the
//!               executable or the folder it runs in)
//! the runtime   DMT_NODE_RUNTIME (an Electron run as Node), else DMT_NODE, else node on the path
//! ```
//!
//! Without a runner or a runtime, or when it fails or refuses, the text is the tool's own dump and says so
//! (isKept false, and why). Whatever the runner answers is read back and must be the value, else the dump.

use serde_json::{Value, json};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use dmt_base::yaml_dump::yaml_dump;

const RUNNER_FILE_NAME: &str = "yaml-runner.cjs";
/// the longest the runner may take for one text
const RUNNER_TIMEOUT_SEC: u64 = 20;

/// the text of a YAML file and what became of the text before it
pub struct YamlText {
    pub text: String,
    pub is_kept: bool,
    pub why: String,
}

/// the value of a YAML text (Null for an empty one), times as text; an error when it does not parse
pub fn yaml_text_read(text: &str) -> dmt_base::error::Result<Value> {
    if text.trim().is_empty() {
        return Ok(Value::Null);
    }
    dmt_base::yaml::yaml_read(text)
}

fn checkout_runner(start: &Path) -> Option<PathBuf> {
    start.ancestors().map(|dir| dir.join("app").join("build").join("yaml-runner").join(RUNNER_FILE_NAME)).find(|path| path.is_file())
}

/// the runner of the YAML utilities, None when there is none
pub fn runner_path() -> Option<PathBuf> {
    if let Some(named) = std::env::var_os("DMT_YAML_RUNNER").filter(|one| !one.is_empty()).map(PathBuf::from).filter(|path| path.is_file()) {
        return Some(named);
    }
    let exe_dir = std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_path_buf));
    if let Some(found) = exe_dir.as_ref().map(|dir| dir.join("resources").join("yaml-runner").join(RUNNER_FILE_NAME)).filter(|path| path.is_file()) {
        return Some(found);
    }
    let backend = std::env::var_os("DMT_BACKEND_DIR").filter(|one| !one.is_empty()).map(PathBuf::from);
    backend.into_iter().chain(exe_dir).chain(std::env::current_dir().ok()).find_map(|start| checkout_runner(&start))
}

/// the command starting a Node runtime: (program, whether it is an Electron run as Node); None when there is none
fn runtime_of() -> Option<(PathBuf, bool)> {
    if let Some(electron) = std::env::var_os("DMT_NODE_RUNTIME").filter(|one| !one.is_empty()).map(PathBuf::from).filter(|path| path.is_file()) {
        return Some((electron, true));
    }
    let said = std::env::var_os("DMT_NODE").filter(|one| !one.is_empty()).map(PathBuf::from);
    let found = said.or_else(|| which("node"))?;
    (found.is_file() || which(&found.to_string_lossy()).is_some()).then_some((found, false))
}

/// a program found on the path
fn which(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    let suffix_list: &[&str] = if cfg!(windows) { &[".exe", ".cmd", ""] } else { &[""] };
    std::env::split_paths(&path).flat_map(|dir| suffix_list.iter().map(move |suffix| dir.join(format!("{name}{suffix}")))).find(|path| path.is_file())
}

/// one request answered by the runner: Ok(answer) with its code, or Err(why it could not be run)
fn runner_call(request: &Value) -> std::result::Result<Value, String> {
    let runner = runner_path().ok_or("the runner of the YAML utilities is not built (node script-build/yaml-runner-build.js in app/)")?;
    let (program, is_electron) = runtime_of().ok_or("there is no Node runtime for the YAML utilities (DMT_NODE_RUNTIME, DMT_NODE, or node on the path)")?;
    let mut command = Command::new(program);
    command.arg(&runner).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    if is_electron {
        command.env("ELECTRON_RUN_AS_NODE", "1");
    }
    crate::process::windowless(&mut command);
    let mut child = command.spawn().map_err(|error| format!("the YAML utilities could not be started: {error}"))?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(request.to_string().as_bytes());
    }
    let start = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if start.elapsed() > Duration::from_secs(RUNNER_TIMEOUT_SEC) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("the YAML utilities took longer than {RUNNER_TIMEOUT_SEC} s"));
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(5)),
            Err(error) => return Err(format!("the YAML utilities could not be started: {error}")),
        }
    }
    let output = child.wait_with_output().map_err(|error| format!("the YAML utilities could not be started: {error}"))?;
    let answer: Value = serde_json::from_slice(&output.stdout).unwrap_or(Value::Null);
    if !answer.get("code").is_some_and(Value::is_i64) {
        let said = String::from_utf8_lossy(&output.stderr);
        let last = said.trim().lines().last().unwrap_or("");
        return Err(format!("the YAML utilities answered nothing readable{}", if last.is_empty() { String::new() } else { format!(": {last}") }));
    }
    Ok(answer)
}

fn dump(plain: &Value, why: &str) -> YamlText {
    YamlText { text: yaml_dump(plain), is_kept: false, why: format!("{why}: written as the tool writes it") }
}

/// The text of a YAML file holding value: with text_before (the file as it is) and the runner, the text before with
/// only what differs rewritten (is_kept); else the tool's own dump, why saying what kept it from being kept
pub fn yaml_text_write(value: &Value, text_before: Option<&str>) -> YamlText {
    let Some(before) = text_before.filter(|text| !text.trim().is_empty()) else { return dump(value, "there was no text before") };
    let request = json!({ "op": "update", "text": before, "value": value, "option": { "version": "1.1", "isTimeText": true } });
    let answer = match runner_call(&request) {
        Ok(answer) => answer,
        Err(why) => return dump(value, &why),
    };
    let text = (answer["code"] == 0).then(|| answer["data"]["text"].as_str().map(str::to_string)).flatten();
    let Some(text) = text else {
        let why = answer.get("message").and_then(Value::as_str).filter(|one| !one.is_empty()).unwrap_or("the YAML utilities refused").to_string();
        return dump(value, &why);
    };
    if yaml_text_read(&text).ok().as_ref() != Some(value) {
        return dump(value, "what the YAML utilities wrote did not read back as the value");
    }
    YamlText { text, is_kept: true, why: String::new() }
}
