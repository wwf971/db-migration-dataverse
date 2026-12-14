//! A report of an execution as a file (doc/dmt_impl_execution.md#a-report-as-a-file), whatever runs on the
//! engine, as python's `dmt/run/report_file.py`: a migration check execution report and a migration
//! execution report are each a `ReportSpec`, and share how a report is written as a file and read again. A
//! report is written at any moment of its execution (not run yet, going, paused, failed, over) as a
//! resource of its own:
//!
//! ```text
//! report_pack_build(spec, exec, isPlan, isExec)   the report as a pack (file_pack) of kind spec.kind: the
//!                         report, and as the person chooses: the plan as the execution froze it ({key}.plan),
//!                         the execution as it was ({key}.exec) and its run folder (a zip)
//! report_export(…)        that resource written as a pack of one, locked when asked: to a path, or for a
//!                         browser to download
//! ```
//!
//! A report read from a file (opened as External, or imported) is a resource of its own, read only:
//!
//! ```text
//! {key}          {kind}         the report
//! {key}.plan     {kind plan}    the plan as the execution froze it, when written with it
//! {key}.exec     {kind exec}    the execution as it was: { item, view, time }, when written with it
//! run/{folder}/{key}/           its run folder as it was
//! ```
//!
//! **It says, and follows none of it**: which execution it is of, where the plan came from, on which
//! databases it ran. Its needList is empty, so it relates to nothing.

use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, text_of, truthy};
use dmt_pack::write::{EXTENSION, pack_zip_write};

use crate::export_file::{export_write, file_name_check};
use crate::file_pack::{container_check, file_write_whole, pack_bytes_build, pack_envelope, resource_file_name, run_file_list, side_path, splitext};
use crate::fileio::{path_real, yaml_read};
use crate::ids::{id_new, time_now};
use crate::resource::Store;
use crate::workspace::folder_describe;

pub const PART_PLAN: &str = ".plan";
pub const PART_EXEC: &str = ".exec";
pub const EXPORT_FOLDER: [&str; 2] = ["export", "pack"];
/// what describe says of the folder of an execution: nothing of it holds in a file
pub const FOLDER_KEY_LIST: [&str; 6] = ["partition", "isExample", "example", "isExternal", "external", "dir"];
/// the header of pack.yaml of a report (python's input_pack.MANIFEST_HEADER, which writes it)
pub const MANIFEST_HEADER: &str = "A pack of db-migration-tool (doc/dmt_impl_pack.md), written by Migration check input (doc/chk_impl_input_format.md):\neach thing a file beside this one. Read by the input tool, or by the Migration check to make its plans of.";
/// a file of the folder of the files opened as External, beside the file a report is written over
const BACK_WORD: &str = "-back";
const REGISTRY_FOLDER: &str = "external";

/// What a kind of report is: its kinds, where it is drawn, the words said of it, how its rows are read
pub trait ReportSpec {
    /// the report (an item under its execution, {exec}.report; and a file read back)
    fn kind(&self) -> &'static str;
    fn kind_plan(&self) -> &'static str;
    fn kind_exec(&self) -> &'static str;
    /// the tools taking a file of it
    fn tool_list(&self) -> &'static [&'static str];
    /// where the reports read from files are: /check/report, /mig-report
    fn report_path(&self) -> &'static str;
    /// how a message calls it
    fn word(&self) -> &'static str;
    fn format_prefix(&self) -> &'static str;
    /// how many rows the execution as it was read
    fn row_count(&self, view: &Value) -> i64;
    /// the outcomes of the rows of an action from a run folder: of the outcomes wanted (none: all), of a batch
    fn outcome_list(&self, folder: &Path, action: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize) -> Value;
    /// what the list of reports says of one besides its state
    fn summary_more(&self, data: &Value) -> Map<String, Value>;
    fn is_format_before(&self, format_said: &str) -> bool;

    fn path(&self, key: &str, part: &[&str]) -> String {
        std::iter::once(format!("{}/{key}", self.report_path())).chain(part.iter().map(|one| one.to_string())).collect::<Vec<_>>().join("/")
    }

    fn action_id_list(&self, view: &Value) -> Vec<String> {
        list_at(view, "actionList").iter().map(|one| text_of(one.get("id").unwrap_or(&Value::Null))).collect()
    }
}

/// What a report is written of: an execution, as its kind reads it
pub trait ReportExec {
    fn id(&self) -> &str;
    /// what it is kept as (its name, …)
    fn data(&self) -> &Value;
    /// its data folder: real, example/{instance}, external/{id}
    fn folder(&self) -> &str;
    /// its run folder
    fn dir(&self) -> &Path;
    fn report_build(&self) -> Result<Value>;
    fn frozen(&self) -> Result<Value>;
    /// '' for an execution of the current shape; else why it cannot be run
    fn version_problem(&self) -> String;
    fn describe_detailed(&self) -> Value;
}

/// the run folder of a key in a data folder: run/{folder}/{key}
pub fn run_dir_of(store: &Store, folder: &str, key: &str) -> PathBuf {
    let folder = if folder.is_empty() { "real" } else { folder };
    folder.split('/').fold(store.project.path(&["run"]), |path, part| path.join(part)).join(key)
}

// ---------- written

/// The report of an execution as it is now, as a pack of its own (a new key): with the plan as frozen, with
/// the execution as it was and its run folder, as asked. Answers the pack and where the files of its run
/// folder lie
pub fn report_pack_build(spec: &dyn ReportSpec, one: &dyn ReportExec, is_plan: bool, is_exec: bool) -> Result<(Value, Vec<crate::file_pack::RunFile>)> {
    let report = one.report_build()?;
    let key = id_new();
    let name = one.data().get("name").filter(|name| truthy(Some(name))).map(text_of).unwrap_or_else(|| one.id().to_string());
    let mut data = report.as_object().cloned().unwrap_or_default();
    data.insert("bundle".into(), json!({ "plan": is_plan, "exec": is_exec }));
    let mut item_list = vec![json!({ "part": "", "kind": spec.kind(), "name": name, "lang": "json", "pathList": [spec.path(&key, &[])], "data": data })];
    let mut file_list = Vec::new();
    if is_plan {
        let frozen = match one.frozen() {
            Ok(frozen) => frozen,
            Err(error) => {
                // made by an earlier version of the tool: it lost nothing, its plan is frozen in a shape not read now
                if !one.version_problem().is_empty() {
                    return Err(invalid(format!("the execution {name} was made by an earlier version of the tool: write the report without its plan")));
                }
                return Err(invalid(format!("the execution {name} lost the plan it froze ({}): write the report without it", error.message)));
            }
        };
        item_list.push(json!({ "part": PART_PLAN, "kind": spec.kind_plan(), "name": format!("{name}: the plan as frozen"), "lang": "json", "pathList": [], "data": frozen }));
    }
    if is_exec {
        let view: Map<String, Value> = one.describe_detailed().as_object().into_iter().flatten().filter(|(key, _)| !FOLDER_KEY_LIST.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        item_list.push(json!({ "part": PART_EXEC, "kind": spec.kind_exec(), "name": format!("{name}: the execution as it was"), "lang": "json", "pathList": [spec.path(&key, &["exec"])],
                               "data": { "item": one.data(), "view": view, "time": report.get("time").cloned().unwrap_or(Value::Null) } }));
        file_list = run_file_list(one.dir());
    }
    let pack = pack_envelope(spec.kind(), &name, &key, spec.tool_list(), item_list, one.folder(), Vec::new(), &file_list);
    Ok((pack, file_list))
}

/// what the execution as it was would add to a report file: its run folder, { fileCount, size, rowCount }
pub fn export_size(spec: &dyn ReportSpec, one: &dyn ReportExec) -> Value {
    let file_list = run_file_list(one.dir());
    json!({ "fileCount": file_list.len(), "size": file_list.iter().map(|one| one.size).sum::<u64>(), "rowCount": spec.row_count(&one.describe_detailed()) })
}

/// a name as a file may be called: the characters no system takes made '-', at most 120
fn name_safe(name: &str) -> String {
    let mut out = String::new();
    let mut is_run = false;
    for one in name.chars() {
        if "<>:\"/\\|?*".contains(one) || (one as u32) < 0x20 {
            if !is_run {
                out.push('-');
            }
            is_run = true;
        } else {
            out.push(one);
            is_run = false;
        }
    }
    let text: String = out.trim_matches([' ', '.', '-']).chars().take(120).collect();
    if text.is_empty() { "report".into() } else { text }
}

/// the files opened as External here: where each lies
fn external_path_list(store: &Store) -> Vec<String> {
    let folder = store.project.path(&[REGISTRY_FOLDER]);
    let Ok(read) = std::fs::read_dir(&folder) else { return Vec::new() };
    let mut name_list: Vec<String> = read.flatten().map(|entry| entry.file_name().to_string_lossy().into_owned()).filter(|name| name.ends_with(".yaml")).collect();
    name_list.sort();
    name_list
        .into_iter()
        .filter_map(|name| {
            let entry = yaml_read(&folder.join(&name)).ok().flatten()?;
            (entry.get("id").and_then(Value::as_str) == Some(&name[..name.len() - 5])).then(|| text_of(entry.get("path").unwrap_or(&Value::Null)))
        })
        .collect()
}

/// the path a pack is written to: a zip, whatever was asked (plan.yaml -> plan.zip, plan -> plan.zip)
pub fn pack_path_of(path: &str) -> PathBuf {
    let target = path_real(path).to_string_lossy().into_owned();
    let (stem, extension) = splitext(&target);
    let extension = extension.to_lowercase();
    if extension == EXTENSION {
        return PathBuf::from(target);
    }
    PathBuf::from(format!("{}{EXTENSION}", if matches!(extension.as_str(), ".yaml" | ".yml" | ".json") { stem } else { &target }))
}

/// What report_export is asked
pub struct ExportAsk<'a> {
    pub is_plan: bool,
    pub is_exec: bool,
    pub container: Option<&'a str>,
    pub path: Option<&'a str>,
    pub file_name: Option<&'a Value>,
    pub is_locked: bool,
}

/// The report of an execution written as a pack of one (doc/dmt_impl_pack.md): to path (a file there before
/// kept beside it as {stem}-back), or into the export folder for a browser to download (pack/download
/// { exportId }). Its entry is the report's resource file: a zip when it holds the execution (its run
/// folder), else one YAML file (container: which). is_locked: the pack locked, the hash of every file kept in it
pub fn report_export(spec: &dyn ReportSpec, store: &Store, one: &dyn ReportExec, ask: &ExportAsk) -> Result<Value> {
    let (pack, run_file) = report_pack_build(spec, one, ask.is_plan, ask.is_exec)?;
    let state = pack["itemList"][0]["data"].clone();
    let has_file = pack.get("fileList").and_then(Value::as_array).is_some_and(|list| !list.is_empty());
    let inner = if has_file { "zip".to_string() } else { container_check(ask.container, "", "zip")? };
    let entry_data = pack_bytes_build(&pack, &inner, &run_file)?;
    let key = text_of(&pack["key"]);
    let name = text_of(&pack["name"]);
    let entry_file = resource_file_name(spec.kind(), &key, &inner);
    let manifest = json!({ "format": dmt_pack::write::PACK_FORMAT, "name": name, "description": "",
                           "written": { "time": time_now(), "by": "db-migration-tool", "version": crate::TOOL_VERSION },
                           "entryList": [{ "type": "resource", "kind": spec.kind(), "id": key, "name": name, "file": entry_file }] });
    let lock_mark = ask.is_locked.then(|| json!({ "time": time_now(), "by": "db-migration-tool", "version": crate::TOOL_VERSION }));
    let data = pack_zip_write(&manifest, &[(entry_file, entry_data)], lock_mark.as_ref(), MANIFEST_HEADER)?;
    let mut out = Map::new();
    out.insert("key".into(), json!(key));
    out.insert("name".into(), json!(name));
    out.insert("container".into(), json!("pack"));
    out.insert("entryContainer".into(), json!(inner));
    out.insert("kind".into(), json!(spec.kind()));
    out.insert("state".into(), state.get("state").cloned().unwrap_or(Value::Null));
    out.insert("reason".into(), state.get("reason").cloned().unwrap_or(Value::Null));
    out.insert("isComplete".into(), json!(truthy(state.get("isComplete"))));
    out.insert("isPlan".into(), json!(ask.is_plan));
    out.insert("isExec".into(), json!(ask.is_exec));
    out.insert("fileCount".into(), json!(run_file.len()));
    out.insert("integrity".into(), dmt_pack::pack_integrity(&data)?.view());
    if let Some(path) = ask.path.filter(|one| !one.is_empty()) {
        let target = pack_path_of(path);
        let file_name = target.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
        if external_path_list(store).iter().any(|other| path_real(other) == target) {
            return Err(conflict(format!("{file_name} is open here: close it first, or write the report to another file")));
        }
        let mut back = None;
        if target.is_file() {
            let before = std::fs::read(&target).map_err(|error| crate::fileio::disk_error(&target, error))?;
            let path_back = side_path(&target, BACK_WORD);
            file_write_whole(&path_back, &before)?;
            back = Some(path_back);
        }
        file_write_whole(&target, &data)?;
        out.insert("path".into(), json!(target.to_string_lossy()));
        out.insert("fileName".into(), json!(file_name));
        out.insert("size".into(), json!(data.len()));
        if let Some(back) = back {
            out.insert("backPath".into(), json!(back.to_string_lossy()));
        }
        return Ok(Value::Object(out));
    }
    let file_name = file_name_check(ask.file_name, EXTENSION, "the file name")?.unwrap_or_else(|| format!("{} report{EXTENSION}", name_safe(&name)));
    let export_id = export_write(&store.project, &EXPORT_FOLDER, &data, EXTENSION, &json!({ "fileName": file_name, "kind": spec.kind(), "key": key, "exec": one.id() }))?;
    out.insert("exportId".into(), json!(export_id));
    out.insert("fileName".into(), json!(file_name));
    out.insert("size".into(), json!(data.len()));
    Ok(Value::Object(out))
}

// ---------- read

/// a report resource: a report of a key of its own (the report of an execution here is {exec}.report)
fn is_report(spec: &dyn ReportSpec, store: &Store, key: &str) -> bool {
    store.workspace.record(key).is_some_and(|record| record.kind == spec.kind()) && !key.contains('.')
}

pub fn report_require<'a>(spec: &dyn ReportSpec, store: &'a Store, key: &str) -> Result<&'a crate::workspace::Record> {
    if !is_report(spec, store, key) {
        return Err(not_found(format!("there is no {} {key}: open its file (drop it on the window), or import it", spec.word())));
    }
    store.workspace.record(key).ok_or_else(|| not_found(format!("there is no {} {key}", spec.word())))
}

fn object_or_empty(value: Option<Value>) -> Value {
    value.filter(Value::is_object).unwrap_or_else(|| json!({}))
}

fn report_summary(spec: &dyn ReportSpec, store: &Store, record: &crate::workspace::Record, data: &Value) -> Map<String, Value> {
    let key = record.key.as_str();
    let format_said = data.get("format").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let exec = data.get("exec").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let name = if !record.name.is_empty() {
        record.name.clone()
    } else {
        exec.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| key.to_string())
    };
    let mut out = Map::new();
    out.insert("key".into(), json!(key));
    out.insert("id".into(), json!(key));
    out.insert("name".into(), json!(name));
    out.insert("format".into(), json!(format_said));
    out.insert("isFormatBefore".into(), json!(spec.is_format_before(&format_said)));
    out.insert("exec".into(), exec);
    out.insert("from".into(), data.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
    out.insert("state".into(), data.get("state").cloned().unwrap_or(Value::Null));
    out.insert("reason".into(), data.get("reason").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!("")));
    out.insert("isComplete".into(), json!(truthy(data.get("isComplete"))));
    out.insert("isClean".into(), json!(truthy(data.get("isClean"))));
    out.insert("time".into(), data.get("time").cloned().unwrap_or(Value::Null));
    out.insert("count".into(), data.get("count").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
    out.insert("errorCount".into(), json!(list_at(data, "errorList").iter().filter(|one| one.get("level").and_then(Value::as_str) == Some("error")).count()));
    out.insert("hasPlan".into(), json!(store.workspace.has(&format!("{key}{PART_PLAN}"))));
    out.insert("hasExec".into(), json!(store.workspace.has(&format!("{key}{PART_EXEC}"))));
    out.extend(spec.summary_more(data));
    out.extend(folder_describe(&record.folder));
    out
}

/// the reports read from files here (opened as External, or imported): what each says of itself, the latest first
pub fn report_list(spec: &dyn ReportSpec, store: &Store) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for record in store.workspace.records(Some(spec.kind())) {
        if record.key.contains('.') {
            continue;
        }
        let data = object_or_empty(store.workspace.data(&record.key)?);
        out.push(Value::Object(report_summary(spec, store, record, &data)));
    }
    let time_of = |one: &Value| one.get("time").filter(|time| truthy(Some(time))).map(text_of).unwrap_or_default();
    out.sort_by_key(|one| std::cmp::Reverse(time_of(one)));
    Ok(out)
}

/// a report read from a file, whole: the report as it was written, and what the file holds with it
pub fn report_get(spec: &dyn ReportSpec, store: &Store, key: &str) -> Result<Value> {
    let record = report_require(spec, store, key)?;
    let data = object_or_empty(store.workspace.data(key)?);
    if !data.get("format").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().starts_with(spec.format_prefix()) {
        let name = if record.name.is_empty() { key } else { record.name.as_str() };
        return Err(invalid(format!("{name} holds no {}", spec.word())));
    }
    let mut out = data.as_object().cloned().unwrap_or_default();
    out.extend(report_summary(spec, store, record, &data));
    out.insert("path".into(), json!(spec.path(key, &[])));
    Ok(Value::Object(out))
}

/// the plan the execution froze, as the file holds it
pub fn report_plan(spec: &dyn ReportSpec, store: &Store, key: &str) -> Result<Value> {
    report_require(spec, store, key)?;
    store.workspace.data(&format!("{key}{PART_PLAN}"))?.filter(|one| truthy(Some(one))).ok_or_else(|| not_found("the file of this report holds no plan: it was written without it"))
}

/// the execution as it was when the report was written: { item, view, time, hasRunFolder }
pub fn report_exec(spec: &dyn ReportSpec, store: &Store, key: &str) -> Result<Value> {
    let record = report_require(spec, store, key)?;
    let found = store.workspace.data(&format!("{key}{PART_EXEC}"))?.filter(|one| truthy(Some(one))).ok_or_else(|| not_found("the file of this report holds no execution: it was written without it"))?;
    let mut out = found.as_object().cloned().unwrap_or_default();
    out.insert("hasRunFolder".into(), json!(run_dir_of(store, &record.folder, key).is_dir()));
    out.insert("reportKey".into(), json!(key));
    out.insert("path".into(), json!(spec.path(key, &["exec"])));
    Ok(Value::Object(out))
}

/// the outcomes of the rows of an action, from the run folder the file carries (written with the execution)
pub fn report_outcome_list(spec: &dyn ReportSpec, store: &Store, key: &str, action: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize) -> Result<Value> {
    let record = report_require(spec, store, key)?;
    let held = store.workspace.data(&format!("{key}{PART_EXEC}"))?.filter(|one| truthy(Some(one))).ok_or_else(|| not_found("the file of this report holds no execution, so no row but those its report carries"))?;
    if !spec.action_id_list(held.get("view").unwrap_or(&json!({}))).iter().any(|one| one == action) {
        return Err(not_found(format!("the execution of this report has no action {action}")));
    }
    Ok(spec.outcome_list(&run_dir_of(store, &record.folder, key), action, wanted, batch, limit, offset))
}

/// a report imported taken away, with its run folder; one opened as External is closed instead
pub fn report_remove(spec: &dyn ReportSpec, store: &mut Store, key: &str) -> Result<Value> {
    let folder = report_require(spec, store, key)?.folder.clone();
    if store.workspace.is_external(key) {
        return Err(conflict("this report is opened from its file: close the file instead (the file stays where it is)"));
    }
    store.workspace.remove_prefix(&format!("{key}."))?;
    store.workspace.remove(key)?;
    let _ = std::fs::remove_dir_all(run_dir_of(store, &folder, key));
    Ok(json!({ "key": key }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_name_is_made_safe_as_python_makes_it() {
        assert_eq!(name_safe("a/b:c"), "a-b-c");
        assert_eq!(name_safe("a//b"), "a-b");
        assert_eq!(name_safe(" .x. "), "x");
        assert_eq!(name_safe("/"), "report");
        assert_eq!(name_safe("-a-"), "a");
    }
}

/// the nodes of the reports read from files, under the report path of the spec (in the graph of its tool:
/// root, what holds them; label, how the node of them is named)
pub fn report_node_list(spec: &dyn ReportSpec, store: &Store, root: &str, label: &str) -> Result<Vec<Value>> {
    use crate::graph::{count_said, example_mark, more_of, node_of};
    let found = report_list(spec, store)?;
    let mut out = vec![node_of(spec.report_path(), json!(root), spec.kind(), label, &count_said(found.len(), "report", ""), more_of(vec![("isCollection", json!(true))]))];
    for one in &found {
        let (is_clean, is_complete) = (truthy(one.get("isClean")), truthy(one.get("isComplete")));
        let status = if is_clean {
            "completed"
        } else if is_complete {
            "warning"
        } else if one.get("reason").and_then(Value::as_str) == Some("failed") {
            "failed"
        } else {
            "paused"
        };
        let state = one.get("state").filter(|state| truthy(Some(state))).map(text_of).unwrap_or_default();
        let said: Vec<&str> = [if is_complete { "complete" } else { state.as_str() }, if is_clean { "clean" } else { "" }].into_iter().filter(|word| !word.is_empty()).collect();
        let key = text_of(&one["key"]);
        let path = spec.path(&key, &[]);
        let has_exec = truthy(one.get("hasExec"));
        let mut more = more_of(vec![
            ("status", json!(status)),
            ("state", one.get("state").cloned().unwrap_or(Value::Null)),
            ("hasPlan", one.get("hasPlan").cloned().unwrap_or(Value::Null)),
            ("hasExec", json!(has_exec)),
            // its run folder goes into its file: a zip (the app greys out one YAML file, saying why)
            ("hasRunFile", json!(has_exec)),
        ]);
        more.extend(example_mark(one));
        out.push(node_of(&path, json!(spec.report_path()), spec.kind(), &text_of(&one["name"]), &said.join(" · "), more));
        if has_exec {
            let mut more = more_of(vec![("status", json!(status))]);
            more.extend(example_mark(one));
            out.push(node_of(&spec.path(&key, &["exec"]), json!(path), spec.kind_exec(), "The execution as it was", &state, more));
        }
    }
    Ok(out)
}
