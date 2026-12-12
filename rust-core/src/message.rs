//! The messages of a workspace (`dmt/core/message.py`, doc/dmt_impl_message.md): one log of what was asked
//! of the tool and what it answered, `message/message.jsonl`, a line appended per message and never
//! rewritten (but by `message/clear`), each line as python writes it.
//!
//! ```text
//! message/list, note, stat, clear     answered here
//! message/send, message/action/list   python's: an action is a function of a tool (a connection tested,
//!                                     a database scanned), registered by its kind
//! ```
//!
//! A line is appended whole by either process (one write in append mode); python's lock keeps two of its
//! own threads apart, a lock of this process keeps Rust's.

use serde_json::{Map, Value, json};
use std::io::Write;
use std::path::PathBuf;
use std::sync::Mutex;

use dmt_base::error::{Result, invalid};
use dmt_base::json_text::json_text;

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use crate::fileio::disk_error;
use crate::ids::{id_new, time_now};
use crate::project::{Project, project_of};

const STATUS_LIST: [&str; 3] = ["ok", "error", "info"];

fn lock() -> std::sync::MutexGuard<'static, ()> {
    static LOCK: Mutex<()> = Mutex::new(());
    LOCK.lock().unwrap_or_else(|poison| poison.into_inner())
}

fn log_file(project: &Project) -> PathBuf {
    project.path(&["message", "message.jsonl"])
}

/// a message kept: its id, its time, then what it says; a thread of its own unless said
pub fn message_append(project: &Project, message: Map<String, Value>) -> Result<Value> {
    let mut record = Map::new();
    let id = id_new();
    record.insert("id".into(), json!(id));
    record.insert("time".into(), json!(time_now()));
    record.extend(message);
    record.entry("thread").or_insert(json!(id));
    record.entry("content").or_insert(json!([]));
    let record = Value::Object(record);
    let file = log_file(project);
    let _held = lock();
    if let Some(parent) = file.parent() {
        std::fs::create_dir_all(parent).map_err(|error| disk_error(parent, error))?;
    }
    let mut handle = std::fs::OpenOptions::new().create(true).append(true).open(&file).map_err(|error| disk_error(&file, error))?;
    handle.write_all((json_text(&record, None, false) + "\n").as_bytes()).map_err(|error| disk_error(&file, error))?;
    Ok(record)
}

fn line_list(project: &Project) -> Result<Vec<String>> {
    match std::fs::read_to_string(log_file(project)) {
        Ok(text) => Ok(text.lines().map(str::to_string).collect()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(Vec::new()),
        Err(error) => Err(disk_error(&log_file(project), error)),
    }
}

fn relative(project: &Project) -> String {
    log_file(project).strip_prefix(&project.root).map(|path| path.to_string_lossy().into_owned()).unwrap_or_default()
}

/// how much the log holds: { count, byteCount, file }
pub fn message_stat(project: &Project) -> Result<Value> {
    let count = line_list(project)?.iter().filter(|line| !line.trim().is_empty()).count();
    let byte_count = std::fs::metadata(log_file(project)).map(|meta| meta.len()).unwrap_or(0);
    Ok(json!({ "count": count, "byteCount": byte_count, "file": relative(project) }))
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 4] = [
        ApiEntry { name: "message/list", description: "the latest messages, oldest first: all, those of a resource and of what it holds (target), or of one thread", is_project: true, param_list: const { &[may("target"), may("thread"), may("limit")] }, is_open: false, call: api_message_list },
        ApiEntry {
            name: "message/note",
            description: "a message nobody asked for, kept in the log: { target, title, content, status }",
            is_project: true,
            param_list: const { &[need("title"), may("target"), may("content"), may("status"), may("kind"), may("thread")] },
            is_open: false,
            call: api_message_note,
        },
        ApiEntry { name: "message/stat", description: "how much the log holds: { count, byteCount, file }", is_project: true, param_list: &[], is_open: false, call: api_message_stat },
        ApiEntry {
            name: "message/clear",
            description: "the log emptied, to give its room back: every message, or all but the latest keep. What is removed is gone for good: { removed, count, byteCount }",
            is_project: true,
            param_list: const { &[may("keep")] },
            is_open: false,
            call: api_message_clear,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn whole_number(param: &Value, name: &str, default: i64) -> Result<i64> {
    match param_of(param, name) {
        None => Ok(default),
        Some(value) => value.as_i64().or_else(|| value.as_f64().map(|number| number as i64)).or_else(|| value.as_str().and_then(|text| text.trim().parse().ok())).ok_or_else(|| invalid(format!("ValueError: invalid literal for int(): {value}"))),
    }
}

/// the latest messages, oldest first: all, those sent to a resource (its path and the paths under it), or
/// those of one thread
fn api_message_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let (target, thread) = (text_param(param, "target")?, text_param(param, "thread")?);
    let limit = whole_number(param, "limit", 300)?.max(1) as usize;
    let mut out = Vec::new();
    for line in line_list(&project)? {
        // a line cut by a process that died: the log goes on after it
        let Ok(message) = serde_json::from_str::<Value>(&line) else { continue };
        if !thread.is_empty() && message.get("thread").and_then(Value::as_str) != Some(thread.as_str()) {
            continue;
        }
        let path = message.get("target").map(dmt_base::value::text_of).unwrap_or_default();
        if !target.is_empty() && !(path == target || path.starts_with(&format!("{}/", target.trim_end_matches('/')))) {
            continue;
        }
        out.push(message);
    }
    let start = out.len().saturating_sub(limit);
    Ok(json!({ "messageList": out.split_off(start) }))
}

/// something worth keeping that nobody asked for (or said under a thread)
fn api_message_note(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let status = param_of(param, "status").map(dmt_base::value::text_of).unwrap_or_else(|| "info".into());
    if !STATUS_LIST.contains(&status.as_str()) {
        return Err(invalid("the status of a message is one of ['ok', 'error', 'info']"));
    }
    let target = param.get("target").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!("/"));
    let mut message = Map::new();
    message.insert("role".into(), json!("note"));
    message.insert("kind".into(), param.get("kind").cloned().unwrap_or(json!("note")));
    message.insert("target".into(), target);
    message.insert("status".into(), json!(status));
    message.insert("title".into(), param.get("title").cloned().unwrap_or(Value::Null));
    message.insert("content".into(), param.get("content").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!([])));
    if let Some(thread) = param.get("thread").filter(|one| dmt_base::value::truthy(Some(one))) {
        message.insert("thread".into(), thread.clone());
        message.insert("replyTo".into(), thread.clone());
    }
    message_append(&project, message)
}

fn api_message_stat(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    message_stat(&project_of(ctx.project_root.as_deref())?)
}

/// the log emptied, to give its room back: every message, or all but the latest `keep`; what is removed
/// is gone for good
fn api_message_clear(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let keep = whole_number(param, "keep", 0)?.max(0) as usize;
    let file = log_file(&project);
    let removed = {
        let _held = lock();
        if !file.is_file() {
            0
        } else {
            let line_list: Vec<String> = line_list(&project)?.into_iter().filter(|line| !line.trim().is_empty()).collect();
            let kept: Vec<String> = if keep > 0 { line_list[line_list.len().saturating_sub(keep)..].to_vec() } else { Vec::new() };
            let text: String = kept.iter().map(|line| format!("{line}\n")).collect();
            crate::fileio::text_write_atomic(&file, &text)?;
            line_list.len() - kept.len()
        }
    };
    let mut out = json!({ "removed": removed });
    for (key, value) in message_stat(&project)?.as_object().into_iter().flatten() {
        out[key] = value.clone();
    }
    Ok(out)
}
