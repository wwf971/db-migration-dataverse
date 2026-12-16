//! A migration check execution report as a file (doc/chk_impl.md#a-report-as-a-file), as python's
//! `dmt/check/check_report.py`: what an execution found, written at any moment of it as a resource of its
//! own (a pack of kind check-report) and read again. The machinery is rust-core `run/report_file.rs`; what
//! is said here is what a check report is.
//!
//! ```text
//! {key}          check-report         the report (format dmt.check-report/2; a file of /1 is read too)
//! {key}.plan     check-report-plan    the plan as the execution froze it, when written with it
//! {key}.exec     check-report-exec    the execution as it was: { item, view, time }, when written with it
//! run/{folder}/{key}/                 its run folder as it was
//! ```

use std::path::Path;

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, number_of};
use dmt_core::resource::Store;
use dmt_core::run::report_file::{self, ExportAsk, ReportExec, ReportSpec};

use crate::exec::CheckExec;
use crate::receipt::outcome_list_of;

pub struct CheckReportSpec;

pub static SPEC: CheckReportSpec = CheckReportSpec;

impl ReportSpec for CheckReportSpec {
    fn kind(&self) -> &'static str {
        "check-report"
    }

    fn kind_plan(&self) -> &'static str {
        "check-report-plan"
    }

    fn kind_exec(&self) -> &'static str {
        "check-report-exec"
    }

    fn tool_list(&self) -> &'static [&'static str] {
        &["check"]
    }

    fn report_path(&self) -> &'static str {
        "/check/report"
    }

    fn word(&self) -> &'static str {
        "migration check execution report"
    }

    fn format_prefix(&self) -> &'static str {
        "dmt.check-report/"
    }

    /// how many rows the execution as it was read: of each action, read (else checked)
    fn row_count(&self, view: &Value) -> i64 {
        list_at(view, "actionList")
            .iter()
            .map(|spec| {
                let count = spec.get("count").cloned().unwrap_or(Value::Null);
                let said = [count.get("read"), count.get("checked")].into_iter().flatten().find(|one| dmt_base::value::truthy(Some(one)));
                said.and_then(number_of).unwrap_or(0.0) as i64
            })
            .sum()
    }

    fn outcome_list(&self, folder: &Path, action: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize) -> Value {
        outcome_list_of(folder, action, wanted, batch, limit, offset)
    }

    fn summary_more(&self, data: &Value) -> Map<String, Value> {
        let or_zero = |key: &str| data.get(key).filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(0));
        let mut out = Map::new();
        out.insert("actionCount".into(), or_zero("actionCount"));
        out.insert("actionCleanCount".into(), or_zero("actionCleanCount"));
        out
    }

    fn is_format_before(&self, format_said: &str) -> bool {
        !format_said.ends_with("/2")
    }
}

impl ReportExec for CheckExec {
    fn id(&self) -> &str {
        &self.id
    }

    fn data(&self) -> &Value {
        &self.data
    }

    fn folder(&self) -> &str {
        &self.folder
    }

    fn dir(&self) -> &Path {
        &self.dir
    }

    fn report_build(&self) -> Result<Value> {
        CheckExec::report_build(self)
    }

    fn frozen(&self) -> Result<Value> {
        CheckExec::frozen(self)
    }

    fn version_problem(&self) -> String {
        CheckExec::version_problem(self, None)
    }

    fn describe_detailed(&self) -> Value {
        self.describe(true)
    }
}

/// the report of an execution written as a pack of one: to a path, or for a browser to download
pub fn report_export(one: &CheckExec, ask: &ExportAsk) -> Result<Value> {
    report_file::report_export(&SPEC, &one.store, one, ask)
}

/// what the execution as it was adds to a report file: its run folder (how many files, how large, how many rows)
pub fn export_size(one: &CheckExec) -> Value {
    report_file::export_size(&SPEC, one)
}

pub fn report_list(store: &Store) -> Result<Vec<Value>> {
    report_file::report_list(&SPEC, store)
}

pub fn report_get(store: &Store, key: &str) -> Result<Value> {
    report_file::report_get(&SPEC, store, key)
}

pub fn report_plan(store: &Store, key: &str) -> Result<Value> {
    report_file::report_plan(&SPEC, store, key)
}

pub fn report_exec(store: &Store, key: &str) -> Result<Value> {
    report_file::report_exec(&SPEC, store, key)
}

/// the receipt of one action of a report, as the file holds it; isRowRead: whether every row of it can be
/// read (the file holds the execution, its run folder), else only the first rows of each outcome
pub fn report_receipt(store: &Store, key: &str, action: &str) -> Result<Value> {
    report_file::report_require(&SPEC, store, key)?;
    let data = store.workspace.data(key)?.filter(Value::is_object).unwrap_or_else(|| json!({}));
    let found = list_at(&data, "actionList").iter().find(|one| one.get("action").and_then(|action| action.get("id")).and_then(Value::as_str) == Some(action)).cloned();
    let Some(found) = found else { return Err(dmt_base::error::not_found(format!("the report has no action {action}"))) };
    let mut out = found.as_object().cloned().unwrap_or_default();
    out.insert("isRowRead".into(), json!(store.workspace.has(&format!("{key}{}", report_file::PART_EXEC))));
    Ok(Value::Object(out))
}

pub fn report_outcome_list(store: &Store, key: &str, action: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize, is_side_by_side: bool) -> Result<Value> {
    let mut out = report_file::report_outcome_list(&SPEC, store, key, action, wanted, batch, limit, offset)?;
    if is_side_by_side {
        // the action as the report keeps it: its receipt
        let shape = dmt_check::sides::shape_of_spec(&report_receipt(store, key, action)?);
        out["sideBySide"] = dmt_check::sides::side_by_side(&shape, list_at(&out, "outcomeList"));
    }
    Ok(out)
}

pub fn report_remove(store: &mut Store, key: &str) -> Result<Value> {
    report_file::report_remove(&SPEC, store, key)
}
