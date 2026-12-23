//! What a run found, written for people (doc/chk_impl_exec_tool.md#exported-for-people): the results of
//! its actions, read from an output folder as it lies (examine.rs). Nothing is computed again: the results
//! of the actions are the truth, and this is a copy of them.
//!
//! ```text
//! xlsx   combined   one workbook: Summary (the run, its plan, whether its results came from it; a row a
//!                   check item of the run, its state and its counts), then a sheet a check item chosen:
//!                   its rows that are not the same, side by side
//!        separate   a workbook a check item chosen: the same summary of it alone, and its sheet
//! json   one value: the run as examined, each action with its result and its rows that are not the same
//! ```
//!
//! **Only what was run is exported**: a check item that is not done has no result. The sheets are those
//! the migration check of the app writes (rust-common/check `sides_excel.rs`, `sides.rs`): the source at the
//! left, the rows it found at the right, a cell that differs filled; a cell with nothing wrong says what it
//! holds (as the run kept it) or ＝ (`same_cell`). **Where**: the file (the folder, of separate workbooks)
//! said, else `export/` of the run under the time it is written, so nothing is asked and nothing replaced.

use serde_json::{Value, json};
use std::path::{Path, PathBuf};

use crate::error::{Result, external, invalid};
use crate::examine::folder_examine;
use crate::output::{ROWS_NAME, file_write, rows_index_build, rows_page, time_now};
use crate::value::{list_at, text_at, text_of};
use dmt_check::sides_excel::{SameCell, SheetData, Summary, SummaryCell, sheet_name_list, workbook_build};

pub const EXPORT_FORMAT: &str = "dmt.check-exec-export/1";
/// the folder of a run its exports are written into, when no place is said
pub const EXPORT_DIR: &str = "export";
/// the rows of one action a json export carries, unless more are asked for
const JSON_ROW_MAX_DEFAULT: usize = 100_000;
const PAGE: usize = 5000;
/// the outcomes of the rows a sheet holds: those that are not the same, what differs first
const OUTCOME_LIST: [&str; 4] = ["different", "missing", "ambiguous", "failed"];

/// What an export is asked with
pub struct ExportAsked {
    /// xlsx | json
    pub format: String,
    /// of a workbook: one each check item, instead of one of them all
    pub is_separate: bool,
    /// the check items exported, by their places in the run (none said: every one that is done)
    pub order_list: Option<Vec<usize>>,
    pub language: String,
    pub same_cell: SameCell,
    /// where: the file (of separate workbooks, the folder); none: export/ of the run, under the time it is written
    pub path: Option<PathBuf>,
    /// of json: the most rows of an action it carries
    pub row_max: Option<usize>,
    /// of separate workbooks: what the name of each begins with, before the place and the name of its check item
    pub name_prefix: String,
}

/// the words of the workbook, in the language it is written in
fn word<'a>(language: &str, english: &'a str) -> &'a str {
    if language != "ja" {
        return english;
    }
    match english {
        "Summary" => "概要",
        "Check item" => "検証項目",
        "Sheet" => "シート",
        "left out" => "対象外",
        "not run" => "未実行",
        "Migration check execution: result" => "移行検証実行 結果",
        "Plan" => "検証計画",
        "Version" => "版",
        "Alias" => "別名",
        "Hash of the plan" => "計画のハッシュ",
        "Plan file" => "計画ファイル",
        "Locked" => "ロック日時",
        "Hash of the pack" => "パックのハッシュ",
        "Changed since it was locked" => "ロック後に変更されています",
        "Run" => "実行 ID",
        "Made" => "作成日時",
        "Made by" => "実行者",
        "Tool" => "ツール",
        "Output folder" => "出力フォルダー",
        "Source" => "移行元",
        "Target" => "移行先",
        "Connection" => "接続",
        "State" => "状態",
        "complete" => "完了",
        "not complete" => "未完了",
        "Result" => "結果",
        "Check items done" => "完了した検証項目",
        "Check items clean" => "問題なしの検証項目",
        "clean" => "問題なし",
        "with differences" => "差分あり",
        "Where the results came from" => "結果の由来",
        "every result came from this plan" => "すべての結果がこの計画から作られています",
        "some results did not come from this plan: see below" => "この計画から作られていない結果があります（下記参照）",
        "Exported" => "エクスポート日時",
        "No." => "No.",
        "Kind" => "種類",
        "Count comparison" => "件数比較",
        "Data comparison" => "データ比較",
        "Source table" => "移行元テーブル",
        "Target table" => "移行先テーブル",
        "Rows read" => "読み取り件数",
        "Checked" => "検証件数",
        "Same" => "一致",
        "Different" => "不一致",
        "Missing" => "欠落",
        "Ambiguous" => "複数該当",
        "Not judged" => "判定不可",
        "Rows of the source" => "移行元の件数",
        "Rows of the target" => "移行先の件数",
        "Started" => "開始",
        "Ended" => "終了",
        "Note" => "備考",
        "done" => "完了",
        "failed" => "失敗",
        "stopped" => "中断",
        "pending" => "未実行",
        "running" => "実行中",
        "different" => "不一致",
        "missing" => "欠落",
        "ambiguous" => "複数該当",
        "not judged" => "判定不可",
        "switched off in the plan" => "計画で無効化",
        "What the plan was told" => "計画についての指摘",
        other => other,
    }
}

fn kind_label<'a>(language: &str, kind: &str) -> &'a str {
    word(language, if kind == crate::format::CHECK_ROW_COUNT { "Count comparison" } else { "Data comparison" })
}

fn connection_text(side: &Value) -> String {
    list_at(side, "connectionList").iter().map(|one| format!("{} ({}{})", text_at(one, "name"), text_at(one, "url"), if text_at(one, "user").is_empty() { String::new() } else { format!(", {}", text_at(one, "user")) })).collect::<Vec<_>>().join("; ")
}

/// a number of a result as a cell of the summary: nothing where it says none
fn number_cell(value: &Value) -> SummaryCell {
    match value.as_f64() {
        Some(number) => SummaryCell::Number(number),
        None => SummaryCell::Text(String::new()),
    }
}

/// What a run found, written. Answers { format, mode, dir, fileList: [{ path, name, order?, rowCount,
/// isCut, size }], rowCount (the lines of rows that are not the same), isCut, isDefaultPlace }
pub fn export(out_dir: &Path, asked: &ExportAsked) -> Result<Value> {
    let mut view = folder_examine(out_dir)?;
    // a check item run alone is the first and only of its run: what is written for people says its place in its plan
    if let Some(order) = view["only"]["order"].as_u64() {
        for action in view["actionList"].as_array_mut().into_iter().flatten() {
            action["orderShown"] = json!(order);
        }
    }
    // the time it is written, as the folder of a run is named: files of one run sort by when they were made
    let stamp = crate::config::run_folder_name(&chrono::Local::now());
    let default_dir = out_dir.join(EXPORT_DIR);
    let file_list = match asked.format.as_str() {
        "xlsx" => export_xlsx(out_dir, &view, asked, &default_dir, &stamp)?,
        "json" => {
            let path = asked.path.clone().unwrap_or_else(|| default_dir.join(format!("{stamp}.json")));
            vec![export_json(out_dir, &view, &path, asked.row_max.unwrap_or(JSON_ROW_MAX_DEFAULT))?]
        }
        other => return Err(invalid(format!("a run is exported as xlsx or json, not as {other}"))),
    };
    let dir = file_list.first().and_then(|one| Path::new(text_at(one, "path")).parent().map(|dir| dir.to_string_lossy().to_string())).unwrap_or_default();
    Ok(json!({
        "format": asked.format, "mode": if asked.format == "xlsx" && asked.is_separate { "separate" } else { "combined" },
        "dir": dir,
        "rowCount": file_list.iter().filter_map(|one| one["rowCount"].as_u64()).sum::<u64>(),
        "isCut": file_list.iter().any(|one| one["isCut"] == json!(true)),
        "isDefaultPlace": asked.path.is_none(),
        "fileList": file_list,
    }))
}

/// The workbook of one check item, written as the item ends (the engine: doc/chk_impl_exec_tool.md#written-as-a-check-item-ends):
/// its summary and its rows that are not the same, into dir under the time it is written
/// (`{time}_{NN}_{name}.xlsx`), so no workbook replaces another. Answers the file written
pub fn export_item(out_dir: &Path, order: usize, dir: &Path, language: &str, same_cell: SameCell) -> Result<Value> {
    let stamp = crate::config::run_folder_name(&chrono::Local::now());
    let asked = ExportAsked { format: "xlsx".into(), is_separate: true, order_list: Some(vec![order]), language: language.to_string(), same_cell, path: Some(dir.to_path_buf()), row_max: None, name_prefix: format!("{stamp}_") };
    let written = export(out_dir, &asked)?;
    list_at(&written, "fileList").first().cloned().ok_or_else(|| external("no workbook was written"))
}

/// the rows of an action that are not the same, a page at a time, handed to take; false: no more wanted
fn rows_each(out_dir: &Path, action: &Value, take: &mut dyn FnMut(&Value) -> Result<bool>) -> Result<()> {
    if !action["rows"].is_object() {
        return Ok(());
    }
    let rows_path = out_dir.join(text_at(action, "folder")).join(Some(text_at(&action["rows"], "file")).filter(|name| !name.is_empty()).unwrap_or(ROWS_NAME));
    if !rows_path.is_file() {
        return Ok(());
    }
    let index = rows_index_build(&rows_path)?;
    let mut offset = 0;
    loop {
        let (row_list, total) = rows_page(&rows_path, &index, &[], offset, PAGE)?;
        for row in &row_list {
            if !take(row)? {
                return Ok(());
            }
        }
        offset += row_list.len();
        if offset >= total || row_list.is_empty() {
            return Ok(());
        }
    }
}

/// the check items exported, in the order of the run: those asked for (each done, else refused), else
/// every one that is done
fn action_chosen<'a>(view: &'a Value, order_list: Option<&Vec<usize>>) -> Result<Vec<&'a Value>> {
    let action_list = list_at(view, "actionList");
    let order_of = |action: &Value| action["order"].as_u64().unwrap_or(0) as usize;
    let chosen: Vec<&Value> = match order_list {
        None => action_list.iter().filter(|action| text_at(action, "state") == "done").collect(),
        Some(order_list) => {
            for order in order_list {
                match action_list.iter().find(|action| order_of(action) == *order) {
                    None => return Err(invalid(format!("the run has no action {order}"))),
                    Some(action) if text_at(action, "state") != "done" => {
                        return Err(invalid(format!("the action {order} ({}) is not done: only what was run is exported", text_at(action, "name"))));
                    }
                    Some(_) => {}
                }
            }
            action_list.iter().filter(|action| order_list.contains(&order_of(action))).collect()
        }
    };
    if chosen.is_empty() {
        return Err(invalid("no action of the run is done yet: there is nothing to export"));
    }
    Ok(chosen)
}

/// the rows of an action that are not the same, side by side: its sheet (none of a count comparison,
/// which has no rows)
fn sheet_of(out_dir: &Path, action: &Value) -> Result<Option<SheetData>> {
    if text_at(action, "kind") == crate::format::CHECK_ROW_COUNT {
        return Ok(None);
    }
    let mut row_list: Vec<Value> = Vec::new();
    rows_each(out_dir, action, &mut |row| {
        row_list.push(row.clone());
        Ok(true)
    })?;
    // the action as its result says it: its tables, how its rows are found, its columns compared
    let result = crate::output::yaml_file_read(&out_dir.join(text_at(action, "folder")).join(crate::output::RESULT_NAME))?;
    let shape = dmt_check::sides::shape_of_spec(result.get("action").unwrap_or(&Value::Null));
    Ok(Some(SheetData {
        name: text_at(action, "name").to_string(),
        source_table: text_at(action, "sourceTable").to_string(),
        target_table: text_at(action, "targetTable").to_string(),
        outcomes: OUTCOME_LIST.iter().map(|one| one.to_string()).collect(),
        sides: dmt_check::sides::side_by_side(&shape, &row_list),
    }))
}

/// the facts of a run, a line each: its plan, who made it and where, its two databases, where it stands
fn fact_list(view: &Value, language: &str) -> Vec<(String, String)> {
    let w = |english: &'static str| word(language, english).to_string();
    let plan = &view["plan"];
    let mut out: Vec<(String, String)> = vec![(w("Plan"), text_at(plan, "name").to_string())];
    if !plan["version"].is_null() {
        out.push((w("Version"), format!("{} / {}", text_of(&plan["version"]), text_of(&plan["versionCount"]))));
        if !text_at(plan, "alias").is_empty() {
            out.push((w("Alias"), text_at(plan, "alias").to_string()));
        }
    }
    out.push((w("Hash of the plan"), text_at(plan, "hash").to_string()));
    out.push((w("Plan file"), text_at(&plan["file"], "name").to_string()));
    // a locked pack: when it was locked and its hash; changed since, how (doc/dmt_impl_pack.md#the-check)
    let lock = &plan["file"]["integrity"];
    if lock["isLocked"] == json!(true) {
        out.push((w("Locked"), text_at(lock, "lockTime").to_string()));
        out.push((w("Hash of the pack"), text_at(lock, "packHash").to_string()));
        if lock["isIntact"] != json!(true) {
            out.push((w("Changed since it was locked"), list_at(lock, "problemList").iter().map(text_of).collect::<Vec<_>>().join("; ")));
        }
    }
    out.push((w("Run"), text_at(view, "runId").to_string()));
    out.push((w("Made"), text_at(view, "timeCreated").to_string()));
    out.push((w("Made by"), format!("{} @ {}", text_at(&view["by"], "user"), text_at(&view["by"], "host"))));
    out.push((w("Tool"), format!("{} {}", text_at(&view["tool"], "name"), text_at(&view["tool"], "version"))));
    out.push((w("Output folder"), text_at(view, "outDir").to_string()));
    for (side, label) in [("source", "Source"), ("target", "Target")] {
        out.push((w(label), format!("{} · {}", text_at(&view["side"][side], "name"), connection_text(&view["side"][side]))));
    }
    let is_complete = view["isComplete"] == json!(true);
    out.push((w("State"), w(if is_complete { "complete" } else { "not complete" })));
    if is_complete {
        out.push((w("Result"), w(if view["isClean"] == json!(true) { "clean" } else { "with differences" })));
    }
    out.push((w("Check items done"), format!("{} / {}", text_of(&view["actionDoneCount"]), text_of(&view["actionCount"]))));
    out.push((w("Check items clean"), text_of(&view["actionCleanCount"])));
    let integrity = &view["integrity"];
    out.push((w("Where the results came from"), w(if integrity["isSound"] == json!(true) { "every result came from this plan" } else { "some results did not come from this plan: see below" })));
    for check in list_at(integrity, "checkList").iter().filter(|check| text_at(check, "level") != "ok") {
        out.push((format!("  {}", text_at(check, "where")), text_at(check, "message").to_string()));
    }
    for one in list_at(view, "problemList") {
        out.push((w("What the plan was told"), format!("{} · {}: {}", text_at(one, "level"), text_at(one, "where"), text_at(one, "message"))));
    }
    out.push((w("Exported"), time_now()));
    out
}

const SUMMARY_HEAD_LIST: [&str; 20] = [
    "No.", "Check item", "Kind", "State", "Result", "Sheet", "Source table", "Target table", "Rows read", "Checked", "Same", "Different", "Missing", "Ambiguous", "Not judged",
    "Rows of the source", "Rows of the target", "Started", "Ended", "Note",
];
const SUMMARY_WIDTH_LIST: [f64; 20] = [6.0, 34.0, 14.0, 10.0, 14.0, 26.0, 26.0, 26.0, 11.0, 11.0, 10.0, 10.0, 10.0, 10.0, 10.0, 14.0, 14.0, 26.0, 26.0, 44.0];

/// a check item of the run as a row of the summary; sheet: the name of its sheet in this workbook
fn summary_row(action: &Value, sheet: Option<&str>, language: &str) -> Vec<SummaryCell> {
    let text = |said: &str| SummaryCell::Text(said.to_string());
    let count = &action["count"];
    let of_tables = &action["countOfTables"];
    // a count comparison has no rows; a check item not run yet has counted nothing: both say none, never 0
    let is_count = text_at(action, "kind") == crate::format::CHECK_ROW_COUNT;
    let is_run = text_at(action, "state") != "pending";
    let counted = |key: &str| if is_count || !is_run { SummaryCell::Text(String::new()) } else { number_cell(&count[key]) };
    let result = match action["isClean"].as_bool() {
        Some(true) => word(language, "clean"),
        Some(false) => word(language, "with differences"),
        None => "",
    };
    let note = if text_at(action, "error").is_empty() { list_at(action, "noteList").iter().map(text_of).collect::<Vec<_>>().join(" / ") } else { text_at(action, "error").to_string() };
    vec![
        number_cell(action.get("orderShown").unwrap_or(&action["order"])),
        text(text_at(action, "name")),
        text(kind_label(language, text_at(action, "kind"))),
        text(word(language, text_at(action, "state"))),
        text(result),
        match sheet {
            Some(name) => SummaryCell::Link(name.to_string()),
            None => SummaryCell::Text(String::new()),
        },
        text(&format!("{} ({})", text_at(action, "sourceTableName"), text_at(action, "sourceTable"))),
        text(&format!("{} ({})", text_at(action, "targetTableName"), text_at(action, "targetTable"))),
        counted("read"),
        counted("checked"),
        counted("same"),
        counted("different"),
        counted("missing"),
        counted("ambiguous"),
        counted("failed"),
        number_cell(&of_tables["sourceCount"]),
        number_cell(&of_tables["targetCount"]),
        text(text_at(action, "timeStart")),
        text(text_at(action, "timeEnd")),
        text(&note),
    ]
}

/// an action left out of the run as a row of the summary: what it is, and why
fn summary_row_left_out(one: &Value, language: &str) -> Vec<SummaryCell> {
    let mut row: Vec<SummaryCell> = SUMMARY_HEAD_LIST.iter().map(|_| SummaryCell::Text(String::new())).collect();
    row[1] = SummaryCell::Text(text_at(one, "name").to_string());
    row[2] = SummaryCell::Text(kind_label(language, text_at(one, "kind")).to_string());
    row[3] = SummaryCell::Text(word(language, "left out").to_string());
    row[19] = SummaryCell::Text(word(language, text_at(one, "why")).to_string());
    row
}

fn summary_of(view: &Value, language: &str, row_list: Vec<Vec<SummaryCell>>) -> Summary {
    Summary {
        title: word(language, "Migration check execution: result").to_string(),
        meta: format!("{} · {}", text_at(&view["plan"], "name"), text_at(view, "timeCreated")),
        fact_list: fact_list(view, language),
        head_list: SUMMARY_HEAD_LIST.iter().map(|head| word(language, head).to_string()).collect(),
        width_list: SUMMARY_WIDTH_LIST.to_vec(),
        row_list,
    }
}

/// a workbook written: what is said of its file
fn workbook_write(path: &Path, summary: &Summary, sheet_list: &[(&str, &SheetData)], asked: &ExportAsked, order: Option<&Value>) -> Result<Value> {
    if path.exists() {
        return Err(crate::error::conflict(format!("{} is there already: nothing is written over it", path.display())));
    }
    let written = workbook_build(Some(summary), sheet_list, &asked.language, asked.same_cell)?;
    file_write(path, &written.bytes)?;
    Ok(json!({
        "path": path.to_string_lossy(), "name": path.file_name().map(|name| name.to_string_lossy().to_string()), "order": order.cloned().unwrap_or(Value::Null),
        "rowCount": written.row_count, "isCut": written.is_cut, "size": written.bytes.len(),
    }))
}

fn export_xlsx(out_dir: &Path, view: &Value, asked: &ExportAsked, default_dir: &Path, stamp: &str) -> Result<Vec<Value>> {
    let language = asked.language.as_str();
    let chosen = action_chosen(view, asked.order_list.as_ref())?;
    let mut sheet_list: Vec<Option<SheetData>> = Vec::new();
    for action in &chosen {
        sheet_list.push(sheet_of(out_dir, action)?);
    }
    if asked.is_separate {
        // a workbook each: the summary of it alone, and its sheet
        let dir = asked.path.clone().unwrap_or_else(|| default_dir.join(stamp));
        if dir.is_file() {
            return Err(invalid(format!("{} is a file: workbooks of each check item are written into a folder", dir.display())));
        }
        let mut out = Vec::new();
        for (action, sheet) in chosen.iter().zip(&sheet_list) {
            let name = crate::config::folder_name_safe(text_at(action, "name"));
            let order = action.get("orderShown").unwrap_or(&action["order"]).as_u64().unwrap_or(0);
            let path = dir.join(format!("{}{order:02}_{}.xlsx", asked.name_prefix, if name.is_empty() { "check" } else { &name }));
            let sheet_name = sheet.as_ref().map(|sheet| sheet_name_list(&[sheet.name.as_str()], language, true).remove(0));
            let summary = summary_of(view, language, vec![summary_row(action, sheet_name.as_deref(), language)]);
            let sheets: Vec<(&str, &SheetData)> = sheet.iter().zip(sheet_name.iter()).map(|(sheet, name)| (name.as_str(), sheet)).collect();
            out.push(workbook_write(&path, &summary, &sheets, asked, Some(&action["order"]))?);
        }
        return Ok(out);
    }
    // one workbook: every check item of the run a row of the summary (what was not run is said so), a
    // sheet each of those chosen, then the actions left out of the run
    let path = asked.path.clone().unwrap_or_else(|| default_dir.join(format!("{stamp}.xlsx")));
    let with_sheet: Vec<&SheetData> = sheet_list.iter().flatten().collect();
    let name_list = sheet_name_list(&with_sheet.iter().map(|sheet| sheet.name.as_str()).collect::<Vec<_>>(), language, true);
    let mut name_of: Vec<Option<&str>> = Vec::new();
    let mut next = name_list.iter();
    for sheet in &sheet_list {
        name_of.push(if sheet.is_some() { next.next().map(String::as_str) } else { None });
    }
    let mut row_list: Vec<Vec<SummaryCell>> = Vec::new();
    for action in list_at(view, "actionList") {
        let place = chosen.iter().position(|one| one["order"] == action["order"]);
        row_list.push(summary_row(action, place.and_then(|place| name_of[place]), language));
    }
    row_list.extend(list_at(view, "leftOutList").iter().map(|one| summary_row_left_out(one, language)));
    let summary = summary_of(view, language, row_list);
    let sheets: Vec<(&str, &SheetData)> = name_list.iter().map(String::as_str).zip(with_sheet).collect();
    Ok(vec![workbook_write(&path, &summary, &sheets, asked, None)?])
}

fn export_json(out_dir: &Path, view: &Value, path: &Path, row_max: usize) -> Result<Value> {
    let mut out = view.clone();
    let mut row_count = 0u64;
    let mut is_cut = false;
    if let Some(action_list) = out.get_mut("actionList").and_then(Value::as_array_mut) {
        for action in action_list.iter_mut() {
            let mut row_list: Vec<Value> = Vec::new();
            let mut is_action_cut = false;
            rows_each(out_dir, &action.clone(), &mut |row| {
                if row_list.len() >= row_max {
                    is_action_cut = true;
                    return Ok(false);
                }
                row_list.push(row.clone());
                Ok(true)
            })?;
            row_count += row_list.len() as u64;
            is_cut = is_cut || is_action_cut;
            action["rowList"] = Value::Array(row_list);
            action["isRowListCut"] = json!(is_action_cut);
        }
    }
    let mut said = serde_json::Map::new();
    said.insert("format".into(), json!(EXPORT_FORMAT));
    said.insert("timeExported".into(), json!(time_now()));
    if let Value::Object(view) = out {
        said.extend(view);
    }
    let text = serde_json::to_string_pretty(&Value::Object(said)).map_err(|error| external(format!("the export could not be written: {error}")))?;
    file_write(path, text.as_bytes())?;
    Ok(json!({ "path": path.to_string_lossy(), "name": path.file_name().map(|name| name.to_string_lossy().to_string()), "rowCount": row_count, "isCut": is_cut, "size": text.len() }))
}
