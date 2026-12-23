//! What a migration check found, as an Excel workbook (doc/chk_impl.md#the-rows-as-an-excel-workbook): of an
//! execution or of a report, a sheet per action chosen, in the order chosen, its rows of the outcomes chosen
//! side by side as the receipt shows them (rust-common/check/src/sides.rs), after a sheet Summary naming each
//! with its counts and a link to it. The sheets are written by rust-common/check `sides_excel.rs`, shared
//! with the Migration check execution tool; here is what is the app's own: the apis, the table of the
//! summary, where the file goes. python writes the same workbook, cell for cell
//! (backend/dmt/check/check_excel_export.py; backend/tests/test_rust_parity.py holds the two together): a
//! word, a rule or a cell changed in either is changed in the other.

use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::Path;

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, text_at, text_of};
use dmt_check::sides_excel::{SHEET_ROW_MAX, SameCell, SheetData, Summary, SummaryCell, sheet_name_list, sides_with_same, word, workbook_build};
use dmt_core::export_file::{export_write, file_name_check};
use dmt_core::fileio::disk_error;
use dmt_core::resource::Store;

pub use dmt_check::sides_excel::language_check;

use crate::exec::CheckExec;
use crate::receipt::{OUTCOME_LIST, OUTCOME_PROBLEM_LIST, ROW_ORDER};
use crate::report::{report_get, report_outcome_list, report_receipt};

const EXPORT_FOLDER: [&str; 1] = ["check-excel"];

/// What a workbook is asked with, beside its actions: its language, whether it begins with the summary,
/// what a cell with nothing wrong says (sameCell: value | equal), where it is written
pub struct Asked<'a> {
    pub language: &'a str,
    pub include_summary: bool,
    pub same_cell: SameCell,
    pub path: Option<&'a str>,
    pub file_name: Option<&'a Value>,
}

/// an action asked for: its sheet, and its counts for the summary
struct ActionData {
    sheet: SheetData,
    count: Value,
}

/// the workbook of the actions asked for: { bytes, sheets, lines of rows, cut }
fn build_workbook(title_label: &str, subject_name: &str, state: &str, action_list: &[ActionData], asked: &Asked) -> Result<(Vec<u8>, usize, usize, bool)> {
    let language = asked.language;
    let w = |k| word(language, k);
    let name_list: Vec<&str> = action_list.iter().map(|one| one.sheet.name.as_str()).collect();
    let sheet_name = sheet_name_list(&name_list, language, asked.include_summary);
    let summary = asked.include_summary.then(|| Summary {
        title: format!("{}: {subject_name}", w("Migration check result")),
        meta: format!("{title_label} · {}: {}", w("State"), w(state)),
        fact_list: Vec::new(),
        head_list: ["No.", "Check item", "Sheet", "Source table", "Target table", "Checked", "Same", "Different", "Missing", "Ambiguous", "Not judged", "Exported outcomes", "Exported rows"]
            .iter()
            .map(|head| w(head).to_string())
            .collect(),
        width_list: vec![6.0, 28.0, 24.0, 24.0, 24.0, 11.0, 11.0, 11.0, 11.0, 11.0, 11.0, 28.0, 13.0],
        row_list: action_list
            .iter()
            .zip(&sheet_name)
            .enumerate()
            .map(|(index, (one, name))| {
                let number = |key: &str| SummaryCell::Number(one.count.get(key).and_then(Value::as_f64).unwrap_or(0.0));
                vec![
                    SummaryCell::Number((index + 1) as f64),
                    SummaryCell::Text(one.sheet.name.clone()),
                    SummaryCell::Link(name.clone()),
                    SummaryCell::Text(one.sheet.source_table.clone()),
                    SummaryCell::Text(one.sheet.target_table.clone()),
                    number("checked"),
                    number("same"),
                    number("different"),
                    number("missing"),
                    number("ambiguous"),
                    number("failed"),
                    SummaryCell::Text(one.sheet.outcomes.iter().map(|outcome| w(outcome.as_str())).collect::<Vec<_>>().join(", ")),
                    SummaryCell::Number(one.sheet.row_count() as f64),
                ]
            })
            .collect(),
    });
    let sheet_list: Vec<(&str, &SheetData)> = sheet_name.iter().map(String::as_str).zip(action_list.iter().map(|one| &one.sheet)).collect();
    let written = workbook_build(summary.as_ref(), &sheet_list, language, asked.same_cell)?;
    Ok((written.bytes, sheet_name.len() + usize::from(asked.include_summary), written.row_count, written.is_cut))
}

fn finish_export(store: &Store, bytes: Vec<u8>, path: Option<&str>, file_name: Option<&Value>, default_name: &str, sheet_count: usize, row_count: usize, is_cut: bool) -> Result<Value> {
    if let Some(p) = path.filter(|s| !s.trim().is_empty()) {
        let target = Path::new(p);
        if let Some(parent) = target.parent() {
            std::fs::create_dir_all(parent).map_err(|e| disk_error(parent, e))?;
        }
        std::fs::write(target, &bytes).map_err(|e| disk_error(target, e))?;
        return Ok(json!({ "path": p, "sheetCount": sheet_count, "rowCount": row_count, "isCut": is_cut }));
    }
    let name = file_name_check(file_name, ".xlsx", "the file name")?.unwrap_or_else(|| format!("{default_name}.xlsx"));
    let meta = json!({ "fileName": name, "sheetCount": sheet_count, "rowCount": row_count });
    let export_id = export_write(&store.project, &EXPORT_FOLDER, &bytes, ".xlsx", &meta)?;
    Ok(json!({ "exportId": export_id, "fileName": name, "sheetCount": sheet_count, "rowCount": row_count, "isCut": is_cut }))
}

/// the actions asked for, in their order, each with the outcomes of its rows (outcomeList: none said, those
/// that are a problem), in the order the rows are listed in
fn parse_action_requests(action_list: &[Value]) -> Result<Vec<(String, Vec<String>)>> {
    if action_list.is_empty() {
        return Err(invalid("choose at least one action to export"));
    }
    let mut out = Vec::new();
    for one in action_list {
        let id = text_at(one, "id").to_string();
        if id.is_empty() {
            return Err(invalid("each action must have an id"));
        }
        let outcomes: Vec<String> = match one.get("outcomeList").filter(|said| !said.is_null()) {
            None => OUTCOME_PROBLEM_LIST.iter().map(|outcome| outcome.to_string()).collect(),
            Some(said) => {
                let Some(list) = said.as_array().filter(|list| !list.is_empty()) else {
                    return Err(invalid(format!("choose at least one outcome of the rows of {id}: {}", OUTCOME_LIST.join(", "))));
                };
                if let Some(wrong) = list.iter().find(|outcome| !outcome.as_str().is_some_and(|text| OUTCOME_LIST.contains(&text))) {
                    return Err(invalid(format!("an outcome is one of {}, not {}", OUTCOME_LIST.join(", "), text_of(wrong))));
                }
                ROW_ORDER.iter().filter(|outcome| list.iter().any(|said| said.as_str() == Some(**outcome))).map(|outcome| outcome.to_string()).collect()
            }
        };
        out.push((id, outcomes));
    }
    Ok(out)
}

fn action_data(name: &str, id: &str, act: &Value, outcomes: Vec<String>, out: Value) -> ActionData {
    ActionData {
        sheet: SheetData {
            name: if name.is_empty() { id.to_string() } else { name.to_string() },
            source_table: text_at(&act["source"], "table").to_string(),
            target_table: text_at(&act["target"], "table").to_string(),
            outcomes,
            sides: sides_with_same(out),
        },
        count: act["count"].clone(),
    }
}

pub fn exec_excel_export(one: &CheckExec, action_list: &[Value], asked: &Asked) -> Result<Value> {
    let requests = parse_action_requests(action_list)?;
    let desc = one.describe(true);
    let by_id: HashMap<&str, &Value> = list_at(&desc, "actionList").iter().map(|a| (text_at(a, "id"), a)).collect();
    let mut data = Vec::new();
    for (aid, outcomes) in requests {
        let act = *by_id.get(aid.as_str()).ok_or_else(|| invalid(format!("unknown action {aid}")))?;
        let out = one.outcome_list(&aid, &outcomes, None, SHEET_ROW_MAX as usize, 0, true)?;
        data.push(action_data(text_at(act, "name"), &aid, act, outcomes, out));
    }
    let name = match text_at(&desc, "name") {
        "" => one.id.as_str(),
        said => said,
    };
    let (bytes, sheets, rows, is_cut) = build_workbook(word(asked.language, "Execution"), name, text_at(&desc, "state"), &data, asked)?;
    finish_export(&one.store, bytes, asked.path, asked.file_name, &format!("{name} report"), sheets, rows, is_cut)
}

pub fn report_excel_export(store: &Store, key: &str, action_list: &[Value], asked: &Asked) -> Result<Value> {
    let requests = parse_action_requests(action_list)?;
    let report = report_get(store, key)?;
    let by_id: HashMap<&str, &Value> = list_at(&report, "actionList").iter().map(|a| (text_at(&a["action"], "id"), a)).collect();
    let mut data = Vec::new();
    for (aid, outcomes) in requests {
        let _ = report_receipt(store, key, &aid)?;
        let act = *by_id.get(aid.as_str()).ok_or_else(|| invalid(format!("unknown action {aid}")))?;
        let out = report_outcome_list(store, key, &aid, &outcomes, None, SHEET_ROW_MAX as usize, 0, true)?;
        data.push(action_data(text_at(&act["action"], "name"), &aid, act, outcomes, out));
    }
    let name = match text_at(&report, "name") {
        "" => key,
        said => said,
    };
    let (bytes, sheets, rows, is_cut) = build_workbook(word(asked.language, "Report"), name, text_at(&report, "state"), &data, asked)?;
    finish_export(store, bytes, asked.path, asked.file_name, &format!("{name} report"), sheets, rows, is_cut)
}
