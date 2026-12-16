//! One row of an action whole (doc/chk_impl_ui.md#a-row-whole), as python's `dmt/check/check_row.py` answers it
//! for an execution and for a report read from a file: what is read and judged is rust-common/check's
//! (`dmt_check::row`); what is said here is where an execution of the workspace finds the row, the tables of
//! its plan and the way to its databases.
//!
//! ```text
//! exec_row(one, action, row)          read again now through what the parameters of the plan as frozen are
//!                                     bound to, as its runs reach them (a connection of a way Rust has not:
//!                                     passed on to python)
//! report_row(store, key, action, row) a report reaches no database: what its run recorded of the row
//! ```

use serde_json::{Value, json};
use std::path::Path;

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::row::{WHY_REPORT, column_list_of, row_whole, row_whole_read};
use dmt_core::fileio::json_read;
use dmt_core::plan::table::version_get;
use dmt_core::resource::Store;
use dmt_core::run::journal::jsonl_iter;
use dmt_core::run::report_file::{self, PART_PLAN};
use dmt_core::schema::{SchemaIndex, reading_active};
use dmt_driver::Stop;

use crate::exec::CheckExec;
use crate::receipt::{outcome_file, prepare_file};
use crate::report::{SPEC, report_receipt};
use crate::spec::{KIND_ROW_COUNT, action_spec_of, table_set_of};

/// the table a side of an action reads, as the plan's own tables keep it: the version the spec says of the table
/// it says (a plan frozen before its tables: None)
fn definition_of_side<'a>(document: &'a Value, spec: &Value, side: &str) -> Option<&'a Value> {
    let said = spec.get(side).unwrap_or(&Value::Null);
    let table = list_at(document, "tableList").iter().find(|one| one.get("id").is_some() && one.get("id") == said.get("tableId"))?;
    if list_at(table, "versionList").is_empty() {
        return None;
    }
    version_get(table, said.get("version")).and_then(|found| found.get("definition"))
}

/// a table as the active reading of the database a parameter is bound to has it; None when nothing of it was read
fn reading_table_of(store: &Store, param: Option<&Value>, logical: &str) -> Option<Value> {
    let param = param?;
    let kind = Some(text_at(param, "type")).filter(|one| !one.is_empty()).unwrap_or("database");
    let database_id = if kind == "database" { param.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default() } else { String::new() };
    if database_id.is_empty() || store.find("database", &database_id).is_none() {
        return None;
    }
    let reading = reading_active(&store.workspace, &database_id).ok()?;
    SchemaIndex::new(reading.get("schema").unwrap_or(&Value::Null)).table(logical).cloned()
}

/// the line of a row among the outcomes of an action (a run folder), with its batch; None when no batch holds it
pub fn outcome_find(folder: &Path, action_id: &str, row_id: &str) -> Option<Value> {
    let wanted = row_id.to_lowercase();
    let prepared = json_read(&prepare_file(folder, action_id)).ok().flatten().unwrap_or(Value::Null);
    for one in list_at(&prepared, "batchList") {
        let index = one.get("index").and_then(Value::as_i64).unwrap_or(0);
        for row in jsonl_iter(&outcome_file(folder, action_id, index)) {
            if row.get("id").map(text_of).unwrap_or_default().to_lowercase() == wanted {
                let mut row = row.as_object().cloned().unwrap_or_default();
                row.insert("batch".into(), json!(index));
                return Some(Value::Object(row));
            }
        }
    }
    None
}

fn column_by_of(document: &Value, spec: &Value, read_of: &dyn Fn(&str) -> Option<Value>) -> [Vec<Value>; 2] {
    let side = |side: &str| {
        let table = spec.get(side).and_then(|one| one.get("table")).unwrap_or(&Value::Null);
        let definition = definition_of_side(document, spec, side);
        let read = read_of(side);
        column_list_of(definition.map(|one| list_at(one, "columnList")).unwrap_or(&[]), text_at(table, "primaryId"), read.as_ref())
    };
    [side("source"), side("target")]
}

/// one row of an action of an execution whole: its line, and the rows read again now through what the
/// parameters of the plan as frozen are bound to, as its runs reach them
pub fn exec_row(one: &CheckExec, action: &str, row: &str) -> Result<Value> {
    let frozen = one.frozen()?;
    let spec = list_at(&frozen, "actionList").iter().find(|spec| text_at(spec, "id") == action).cloned().ok_or_else(|| not_found(format!("the execution has no action {action}")))?;
    let name = Some(text_at(&spec, "name")).filter(|one| !one.is_empty()).unwrap_or(action).to_string();
    if text_at(&spec, "kind") == KIND_ROW_COUNT {
        return Err(invalid(format!("the action {name} counts rows: it has no row of its own")));
    }
    let line = outcome_find(&one.dir, text_at(&spec, "id"), row).ok_or_else(|| not_found(format!("the action {name} has no row {row}")))?;
    let param_of = |param_id: &str| list_at(&frozen, "paramList").iter().find(|param| text_at(param, "id") == param_id).cloned();
    let param_id = |side: &str| spec.get(side).map(|one| text_at(one, "param").to_string()).unwrap_or_default();
    // a connection of a way Rust has not: python reads it (as a run of it is python's)
    for side in ["source", "target"] {
        if let Some(param) = param_of(&param_id(side)) {
            if let Ok(connection_list) = crate::exec::connection_list_of_param(&one.store, &param) {
                if let Some(raw) = connection_list.first().and_then(|id| one.store.find("connection", id)) {
                    dmt_core::connect::reached_here(&Value::Object(raw))?;
                }
            }
        }
    }
    let column_by = column_by_of(frozen.get("document").unwrap_or(&Value::Null), &spec, &|side| {
        let logical = spec.get(side).and_then(|one| one.get("table")).map(|table| text_at(table, "logical").to_string()).unwrap_or_default();
        reading_table_of(&one.store, param_of(&param_id(side)).as_ref(), &logical)
    });
    let action_spec = action_spec_of(&spec, 0);
    let table = table_set_of(&spec);
    let stop = Stop::new();
    let open = |side: &str| -> std::result::Result<dmt_driver::webapi::Driver, String> {
        let param = param_of(&param_id(side)).unwrap_or_else(|| json!({ "id": param_id(side) }));
        let connection_list = crate::exec::connection_list_of_param(&one.store, &param).map_err(|error| error.message)?;
        dmt_core::connect::driver_of_connection(&one.store, &connection_list[0], &stop).map_err(|error| error.message)
    };
    Ok(row_whole_read(&action_spec, &table, &column_by, &line, &open, &stop))
}

/// one row of an action of a report whole, as its file holds it: what the run recorded of the row (from the run
/// folder the file carries, else the first rows of each outcome its receipt carries), with the columns of the
/// plan as frozen when the file holds it
pub fn report_row(store: &Store, key: &str, action: &str, row: &str) -> Result<Value> {
    let record = report_file::report_require(&SPEC, store, key)?.clone();
    let receipt = report_receipt(store, key, action)?;
    let name = receipt.get("action").map(|one| text_at(one, "name").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| action.to_string());
    if text_at(&receipt, "kind") == KIND_ROW_COUNT {
        return Err(invalid(format!("the action {name} counts rows: it has no row of its own")));
    }
    let frozen = store.workspace.data(&format!("{key}{PART_PLAN}"))?.filter(Value::is_object).unwrap_or_else(|| json!({}));
    let spec = match list_at(&frozen, "actionList").iter().find(|one| text_at(one, "id") == action) {
        Some(spec) => spec.clone(),
        None => {
            // the file holds no plan: the action as its receipt says it, its tables by their names
            let side = |said: &Value| {
                let table = text_at(said, "table");
                let table_name = Some(text_at(said, "tableName")).filter(|one| !one.is_empty()).unwrap_or(table);
                json!({ "table": { "logical": table, "name": table_name, "primaryId": format!("{table}id") } })
            };
            json!({
                "id": action, "name": receipt.get("action").map(|one| text_at(one, "name")).unwrap_or(""), "kind": receipt.get("kind").cloned().unwrap_or(Value::Null),
                "source": side(receipt.get("source").unwrap_or(&Value::Null)), "target": side(receipt.get("target").unwrap_or(&Value::Null)),
                "identify": receipt.get("identify").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "by": "guid" })),
                "columnList": receipt.get("columnList").cloned().unwrap_or_else(|| json!([])), "leftOutList": [],
            })
        }
    };
    let mut line = if receipt.get("isRowRead") == Some(&json!(true)) { outcome_find(&report_file::run_dir_of(store, &record.folder, key), action, row) } else { None };
    if line.is_none() {
        let wanted = row.to_lowercase();
        line = receipt.get("sampleList").and_then(Value::as_object).into_iter().flat_map(|by| by.values()).flat_map(|list| list.as_array().cloned().unwrap_or_default()).find(|one| one.get("id").map(text_of).unwrap_or_default().to_lowercase() == wanted);
    }
    let line = line.ok_or_else(|| not_found(format!("the report holds no row {row} of the action {name}")))?;
    let column_by = column_by_of(frozen.get("document").unwrap_or(&Value::Null), &spec, &|_| None);
    Ok(row_whole(&action_spec_of(&spec, 0), &column_by, &line, None, WHY_REPORT, ""))
}
