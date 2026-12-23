//! An output folder examined (doc/chk_impl_exec_tool.md#an-output-folder-examined): read as it
//! lies, by nothing but its files, and **held against the plan it says it came from**, level by level:
//!
//! ```text
//! the plan      plan/plan.json hashes to what the manifest says; the plan file kept hashes to what it
//!               says; the plan compiled again gives the actions the manifest lists, each of its hash
//! an action     its result says the hash of the plan and its own hash; its rows are the file the
//!               result says (their number, their hash) and as many as its batches read
//! a batch       each batch file still there says the plan and the action it was run for, and is the
//!               file its result says (its hash)
//! ```
//!
//! What does not hold is said (`integrity.checkList`), never mended: a result that is not of the
//! plan is a finding of whoever examines the folder.

use serde_json::{Value, json};
use std::path::Path;

use crate::action::Count;
use crate::compile::plan_compile;
use crate::engine::{ActionState, action_state_of_result};
use crate::error::Result;
use crate::output::{RESULT_NAME, batch_file_read, file_hash, json_file_read, manifest_read, yaml_file_read};
use crate::plan::plan_hash;
use crate::value::{list_at, text_at};

struct Checks {
    list: Vec<Value>,
}

impl Checks {
    fn add(&mut self, level: &str, at: &str, message: impl Into<String>) {
        self.list.push(json!({ "level": level, "where": at, "message": message.into() }));
    }
}

/// a run as its folder says it, with what holds and what does not of where its results came from
pub fn folder_examine(out_dir: &Path) -> Result<Value> {
    let manifest = manifest_read(out_dir)?;
    let mut checks = Checks { list: Vec::new() };
    let said_hash = text_at(&manifest["plan"], "hash").to_string();

    // ----- the plan
    let plan_path = out_dir.join(Some(text_at(&manifest["plan"], "run")).filter(|said| !said.is_empty()).unwrap_or("plan/plan.json"));
    let mut hash_by_id: Option<Vec<(String, String)>> = None;
    match json_file_read(&plan_path) {
        Err(error) => checks.add("error", "plan", format!("the plan as run is not in the folder: {}", error.message)),
        Ok(plan_run) => {
            let hash = plan_hash(&plan_run);
            if hash != said_hash {
                checks.add("error", "plan", format!("the plan kept in the folder is not the plan the run was made of: it hashes to {}, the manifest says {}", short(&hash), short(&said_hash)));
            } else {
                checks.add("ok", "plan", format!("the plan kept in the folder is the plan the run was made of ({})", short(&hash)));
            }
            let compiled = plan_compile(&plan_run);
            hash_by_id = Some(compiled.action_list.iter().map(|spec| (spec.id.clone(), spec.hash.clone())).collect());
        }
    }
    let stored = text_at(&manifest["plan"]["file"], "stored");
    if !stored.is_empty() {
        match file_hash(&out_dir.join(stored)) {
            Err(_) => checks.add("warning", "plan", format!("the plan file as it was given ({stored}) is not in the folder any more")),
            Ok(hash) if hash != text_at(&manifest["plan"]["file"], "hash") => checks.add("error", "plan", format!("the plan file kept in the folder ({stored}) is not the file the run was given")),
            Ok(_) => {}
        }
    }

    // ----- the actions
    let mut state_list: Vec<ActionState> = Vec::new();
    for said in list_at(&manifest, "actionList") {
        let mut state = ActionState::of_manifest(said);
        let at = format!("action {} {}", state.order, state.name);
        if let Some(hash_by_id) = &hash_by_id {
            match hash_by_id.iter().find(|(id, _)| *id == state.id) {
                None => checks.add("error", &at, "the plan kept in the folder has no such action"),
                Some((_, hash)) if *hash != state.hash => checks.add("error", &at, "the plan kept in the folder says this action otherwise than the run was made of"),
                Some(_) => {}
            }
        }
        let dir = out_dir.join(&state.folder);
        let result_path = dir.join(RESULT_NAME);
        if !result_path.is_file() {
            state_list.push(state);
            continue;
        }
        let result = match yaml_file_read(&result_path) {
            Ok(result) => result,
            Err(error) => {
                checks.add("error", &at, format!("its result cannot be read: {}", error.message));
                state_list.push(state);
                continue;
            }
        };
        let (result_plan, result_action) = (text_at(&result["plan"], "hash"), text_at(&result["action"], "hash"));
        if result_plan != said_hash {
            checks.add("error", &at, format!("its result came from another plan ({}), not the plan of this run ({})", short(result_plan), short(&said_hash)));
            state_list.push(state);
            continue;
        }
        if result_action != state.hash {
            checks.add("error", &at, "its result came from an action said otherwise than the plan of this run says it");
            state_list.push(state);
            continue;
        }
        if text_at(&result, "run") != text_at(&manifest, "id") {
            checks.add("warning", &at, "its result was written by another run than the one this folder was made by");
        }
        action_state_of_result(&mut state, &result, &said_hash);
        // its rows: the file its result says
        if let Some(rows) = &state.rows {
            let rows_path = dir.join(text_at(rows, "file"));
            match file_hash(&rows_path) {
                Err(_) => checks.add("error", &at, format!("its rows ({}) are not in the folder", text_at(rows, "file"))),
                Ok(hash) if hash != text_at(rows, "hash") => checks.add("error", &at, "its rows were changed since its result was written (their hash differs)"),
                Ok(_) => {
                    if state.state == "done" && rows.get("lineCount").and_then(Value::as_u64) != Some(state.count.read) {
                        checks.add("error", &at, format!("its rows are {} lines, and its batches read {} rows", rows.get("lineCount").and_then(Value::as_u64).unwrap_or(0), state.count.read));
                    }
                }
            }
        } else if state.state == "done" && state.count_of_tables.is_none() {
            checks.add("error", &at, "its result says it is done and names no rows");
        }
        // its batch files, those still there: each of this plan and this action, and the file its result says
        let mut batch_checked = 0usize;
        let mut batch_gone = 0usize;
        for batch in state.batch_list.iter().filter(|batch| batch.state == "done" && !batch.file.is_empty()) {
            let path = dir.join(&batch.file);
            if !path.is_file() {
                batch_gone += 1;
                continue;
            }
            batch_checked += 1;
            match batch_file_read(&path) {
                Err(error) => checks.add("error", &at, format!("the file of batch {} cannot be read: {}", batch.index, error.message)),
                Ok(file) => {
                    if text_at(&file.header, "planHash") != said_hash || text_at(&file.header, "actionHash") != state.hash {
                        checks.add("error", &at, format!("the file of batch {} ({}) was run for another plan or another action", batch.index, batch.file));
                    } else if !file.is_done() {
                        checks.add("error", &at, format!("the file of batch {} ({}) does not say it ended done", batch.index, batch.file));
                    } else if !batch.file_hash.is_empty() && file_hash(&path).map(|hash| hash != batch.file_hash).unwrap_or(true) {
                        checks.add("error", &at, format!("the file of batch {} ({}) was changed since its result was written", batch.index, batch.file));
                    }
                }
            }
        }
        if state.state == "done" {
            let batches = if batch_gone == 0 { format!("{batch_checked} batch files") } else { format!("{batch_checked} batch files ({batch_gone} removed since)") };
            if !checks.list.iter().any(|one| text_at(one, "where") == at && text_at(one, "level") == "error") {
                checks.add("ok", &at, format!("its result, its rows and {batches} came from this plan and this action"));
            }
        }
        state_list.push(state);
    }

    let done = state_list.iter().filter(|one| one.state == "done").count();
    let clean = state_list.iter().filter(|one| one.is_clean == Some(true)).count();
    let mut total = Count::default();
    for one in state_list.iter().filter(|one| one.state == "done") {
        total.add(&one.count);
    }
    let error_count = checks.list.iter().filter(|one| text_at(one, "level") == "error").count();
    let warning_count = checks.list.iter().filter(|one| text_at(one, "level") == "warning").count();
    Ok(json!({
        "runId": manifest["id"],
        "outDir": out_dir.to_string_lossy(),
        "isExamined": true,
        "tool": manifest["tool"],
        "by": manifest["by"],
        "plan": {
            "kind": manifest["plan"]["kind"], "id": manifest["plan"]["id"], "name": manifest["plan"]["name"],
            "version": manifest["plan"]["version"].get("number"), "versionCount": manifest["plan"]["version"].get("count"), "alias": manifest["plan"]["version"].get("alias"),
            "hash": said_hash, "file": manifest["plan"]["file"],
        },
        "side": manifest["side"],
        // of a run of one check item alone: which one of its plan
        "only": manifest.get("only").cloned().unwrap_or(Value::Null),
        "timeCreated": manifest["timeCreated"],
        "option": manifest["option"],
        "leftOutList": manifest["leftOutList"],
        "problemList": manifest["problemList"],
        "going": null,
        "nextOrder": state_list.iter().find(|one| one.state != "done").map(|one| one.order),
        "actionCount": state_list.len(),
        "actionDoneCount": done,
        "actionCleanCount": clean,
        "isComplete": done == state_list.len(),
        "isClean": done == state_list.len() && clean == state_list.len(),
        "count": total,
        "integrity": { "isSound": error_count == 0, "errorCount": error_count, "warningCount": warning_count, "checkList": checks.list },
        "actionList": state_list,
    }))
}

fn short(hash: &str) -> &str {
    &hash[..hash.len().min(12)]
}

/// one row of an action of an output folder whole (rust-common/check row.rs): a folder reaches no database, so what
/// its run recorded of the row, with the columns of the two tables as the plan kept in the folder describes them
pub fn folder_row(out_dir: &Path, order: usize, row_id: &str) -> Result<Value> {
    let manifest = manifest_read(out_dir)?;
    let said = list_at(&manifest, "actionList").iter().find(|one| one.get("order").and_then(Value::as_u64) == Some(order as u64)).cloned().ok_or_else(|| crate::error::not_found(format!("the run has no action {order}")))?;
    let plan_path = out_dir.join(Some(text_at(&manifest["plan"], "run")).filter(|one| !one.is_empty()).unwrap_or("plan/plan.json"));
    let compiled = plan_compile(&json_file_read(&plan_path)?);
    let spec = compiled.action_list.iter().find(|spec| spec.id == text_at(&said, "id")).ok_or_else(|| crate::error::not_found(format!("the plan kept in the folder has no action {}", text_at(&said, "id"))))?;
    if spec.is_count() {
        return Err(crate::error::invalid(format!("the action {order} counts rows: it has no row of its own")));
    }
    let line = crate::output::row_find(&out_dir.join(text_at(&said, "folder")).join(crate::output::ROWS_NAME), row_id)?.ok_or_else(|| crate::error::not_found(format!("the action {order} has no row {row_id}")))?;
    let column = |table: &crate::compile::TableDef| crate::row::column_list_of(&table.column_list.iter().map(|one| serde_json::to_value(one).unwrap_or(Value::Null)).collect::<Vec<_>>(), &table.primary_id, None);
    Ok(crate::row::row_whole(spec, &[column(&spec.source), column(&spec.target)], &line, None, crate::row::WHY_EXAMINED, ""))
}
