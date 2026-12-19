//! What a run found, written as one file (doc/chk_impl_exec_tool.md#exported-as-one-file): the
//! results of its actions merged, read from an output folder as it lies (examine.rs). Nothing is
//! computed again: the results of the actions are the truth, and this is a copy of them for people.
//!
//! ```text
//! xlsx   a workbook: Summary (the run, its plan, whether its results came from it), Actions (a row
//!        an action, its counts), Differences (every row that is not the same, a line a column that
//!        differs), Left out (the actions that did not run, what the plan was told)
//! json   one value: the run as examined, each action with its result and its rows that are not the same
//! ```

use rust_xlsxwriter::{Color, Format, FormatAlign, Workbook, Worksheet, XlsxError};
use serde_json::{Value, json};
use std::path::Path;

use crate::error::{Result, external, invalid};
use crate::examine::folder_examine;
use crate::output::{ROWS_NAME, file_write, rows_index_build, rows_page, time_now};
use crate::value::{list_at, text_at, text_of};

pub const EXPORT_FORMAT: &str = "dmt.check-exec-export/1";
/// a sheet of Excel holds 1 048 576 rows: the differences are cut before
const SHEET_ROW_MAX: u32 = 1_000_000;
/// the rows of one action a json export carries, unless more are asked for
const JSON_ROW_MAX_DEFAULT: usize = 100_000;
const PAGE: usize = 5000;

/// the words of the workbook, in the language it is written in
/// the kind of a difference, as the pages say it whichever way its column is compared (app/frontend/src/shared/diff-why.js):
/// what was said of a column compared through steps, else by the values kept
fn diff_why(diff: &Value) -> &'static str {
    let is_nothing = |value: &Value| value.is_null() || value.as_str() == Some("");
    match (text_at(diff, "why"), text_at(diff, "as")) {
        ("source-unread", "time") => return "The source value is not a date or time",
        ("source-unread", "boolean") => return "The source value is not a yes or no",
        ("source-unread", _) => return "The source value is not a number",
        ("target-unread", "time") => return "The target value is not a date or time",
        ("target-unread", "boolean") => return "The target value is not a yes or no",
        ("target-unread", _) => return "The target value is not a number",
        ("source-empty", _) => return "Empty in the source",
        ("target-empty", _) => return "Empty in the target",
        ("not-contains", _) => return "The source does not contain the target",
        ("not-contained", _) => return "The target does not contain the source",
        _ => {}
    }
    let part = text_at(diff, "part");
    if part == "expression" {
        return "Its conditions do not hold";
    }
    if part == "name" {
        return "The names differ";
    }
    let came = |key: &str, raw: &str| if part == "record" { is_nothing(&diff[raw]) } else { is_nothing(diff.get(key).unwrap_or(&diff[raw])) };
    match (came("expected", "source"), came("actual", "target")) {
        (true, false) => "Empty in the source",
        (false, true) => "Empty in the target",
        _ if part == "record" => "The records referred to differ",
        _ => "The values differ",
    }
}

fn word<'a>(language: &str, english: &'a str) -> &'a str {
    if language != "ja" {
        return english;
    }
    match english {
        "Summary" => "概要",
        "Actions" => "アクション",
        "Differences" => "差異",
        "Left out" => "対象外",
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
        "clean" => "問題なし",
        "with differences" => "差分あり",
        "Actions done" => "完了したアクション",
        "Actions clean" => "問題なしのアクション",
        "Where the results came from" => "結果の由来",
        "every result came from this plan" => "すべての結果がこの計画から作られています",
        "some results did not come from this plan: see below" => "この計画から作られていない結果があります（下記参照）",
        "Exported" => "エクスポート日時",
        "No." => "No.",
        "Kind" => "種類",
        "Count comparison" => "件数比較",
        "Data comparison" => "データ比較",
        "Action" => "アクション",
        "Source table" => "移行元テーブル",
        "Target table" => "移行先テーブル",
        "Rows read" => "読み取り件数",
        "Left out by the source conditions" => "移行元の条件で対象外",
        "Left out by the target conditions" => "移行先の条件で対象外",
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
        "Batches" => "バッチ数",
        "Folder" => "フォルダー",
        "Note" => "備考",
        "done" => "完了",
        "failed" => "失敗",
        "stopped" => "中断",
        "pending" => "未実行",
        "running" => "実行中",
        "Source row id" => "移行元の行 ID",
        "Outcome" => "判定",
        "Target row id" => "移行先の行 ID",
        "Column" => "列",
        "Column name" => "列の表示名",
        "Part" => "比較対象",
        "Source value" => "移行元の値",
        "Expected" => "期待値",
        "Target value" => "移行先の値",
        "Actual" => "比較した値",
        "Reason" => "理由",
        "Key" => "キー",
        "different" => "不一致",
        "missing" => "欠落",
        "ambiguous" => "複数該当",
        "not judged" => "判定不可",
        "The differences are cut here: a sheet holds no more rows. Every row is in rows.jsonl of each action." => "差異はここで打ち切りました（シートの行数上限）。全件は各アクションの rows.jsonl にあります。",
        "Why" => "理由",
        "switched off in the plan" => "計画で無効化",
        "Level" => "レベル",
        "Where" => "箇所",
        "Message" => "内容",
        "Actions left out of the run" => "実行の対象外としたアクション",
        "What the plan was told" => "計画についての指摘",
        "name" => "名前",
        "record" => "レコード",
        "expression" => "条件式",
        "The values differ" => "値が異なる",
        "Empty in the source" => "移行元が空",
        "Empty in the target" => "移行先が空",
        "The source does not contain the target" => "移行元が移行先を含まない",
        "The target does not contain the source" => "移行先が移行元を含まない",
        "The names differ" => "名前が異なる",
        "The records referred to differ" => "参照先レコードが異なる",
        "Its conditions do not hold" => "条件が成立しない",
        "The source value is not a number" => "移行元の値が数値ではない",
        "The source value is not a date or time" => "移行元の値が日時ではない",
        "The source value is not a yes or no" => "移行元の値がはい／いいえではない",
        "The target value is not a number" => "移行先の値が数値ではない",
        "The target value is not a date or time" => "移行先の値が日時ではない",
        "The target value is not a yes or no" => "移行先の値がはい／いいえではない",
        other => other,
    }
}

struct Sheet<'a> {
    sheet: &'a mut Worksheet,
    row: u32,
    head: Format,
    cell: Format,
    title: Format,
    label: Format,
}

fn xlsx_error(error: XlsxError) -> crate::error::Error {
    external(format!("the workbook could not be written: {error}"))
}

/// a value as a cell holds it: a text, cut where a cell of Excel ends
fn cell_text(value: &Value) -> String {
    let text = match value {
        Value::Null => String::new(),
        Value::String(text) => text.clone(),
        Value::Bool(flag) => flag.to_string(),
        Value::Number(_) => text_of(value),
        other => other.to_string(),
    };
    if text.chars().count() > 32000 { format!("{}…", text.chars().take(32000).collect::<String>()) } else { text }
}

impl<'a> Sheet<'a> {
    fn new(sheet: &'a mut Worksheet, font: &str) -> Sheet<'a> {
        let base = Format::new().set_font_name(font).set_font_size(11);
        Sheet {
            sheet,
            row: 0,
            head: base.clone().set_bold().set_background_color(Color::RGB(0xE7EEF7)).set_align(FormatAlign::Top).set_text_wrap(),
            cell: base.clone().set_align(FormatAlign::Top),
            title: base.clone().set_bold().set_font_size(14),
            label: base.set_bold().set_align(FormatAlign::Top),
        }
    }

    fn widths(&mut self, width_list: &[f64]) -> Result<()> {
        for (column, width) in width_list.iter().enumerate() {
            self.sheet.set_column_width(column as u16, *width).map_err(xlsx_error)?;
        }
        Ok(())
    }

    fn title(&mut self, text: &str) -> Result<()> {
        self.sheet.write_string_with_format(self.row, 0, text, &self.title).map_err(xlsx_error)?;
        self.row += 2;
        Ok(())
    }

    fn head(&mut self, text_list: &[&str]) -> Result<()> {
        for (column, text) in text_list.iter().enumerate() {
            self.sheet.write_string_with_format(self.row, column as u16, *text, &self.head).map_err(xlsx_error)?;
        }
        self.row += 1;
        Ok(())
    }

    /// a row of cells: a number as a number, anything else as a text (never a formula)
    fn line(&mut self, value_list: &[Value]) -> Result<()> {
        for (column, value) in value_list.iter().enumerate() {
            match value {
                Value::Null => {}
                Value::Number(number) if number.is_u64() || number.is_i64() => {
                    self.sheet.write_number_with_format(self.row, column as u16, number.as_f64().unwrap_or(0.0), &self.cell).map_err(xlsx_error)?;
                }
                other => {
                    self.sheet.write_string_with_format(self.row, column as u16, cell_text(other), &self.cell).map_err(xlsx_error)?;
                }
            }
        }
        self.row += 1;
        Ok(())
    }

    fn pair(&mut self, label: &str, value: impl Into<Value>) -> Result<()> {
        self.sheet.write_string_with_format(self.row, 0, label, &self.label).map_err(xlsx_error)?;
        let value: Value = value.into();
        self.sheet.write_string_with_format(self.row, 1, cell_text(&value), &self.cell).map_err(xlsx_error)?;
        self.row += 1;
        Ok(())
    }
}

fn kind_label<'a>(language: &str, kind: &str) -> &'a str {
    word(language, if kind == crate::format::CHECK_ROW_COUNT { "Count comparison" } else { "Data comparison" })
}

fn outcome_label<'a>(language: &str, outcome: &'a str) -> &'a str {
    word(language, if outcome == "failed" { "not judged" } else { outcome })
}

fn connection_text(side: &Value) -> String {
    list_at(side, "connectionList").iter().map(|one| format!("{} ({}{})", text_at(one, "name"), text_at(one, "url"), if text_at(one, "user").is_empty() { String::new() } else { format!(", {}", text_at(one, "user")) })).collect::<Vec<_>>().join("; ")
}

/// what a run found written as one file. format: xlsx | json; language: en | ja (of a workbook).
/// Answers { path, format, rowCount (the rows that are not the same it carries), isCut }
pub fn export(out_dir: &Path, format: &str, path: &Path, language: &str, row_max: Option<usize>) -> Result<Value> {
    let view = folder_examine(out_dir)?;
    match format {
        "xlsx" => export_xlsx(out_dir, &view, path, language),
        "json" => export_json(out_dir, &view, path, row_max.unwrap_or(JSON_ROW_MAX_DEFAULT)),
        other => Err(invalid(format!("a run is exported as xlsx or json, not as {other}"))),
    }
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

fn export_xlsx(out_dir: &Path, view: &Value, path: &Path, language: &str) -> Result<Value> {
    let w = |english: &'static str| word(language, english);
    let font = if language == "ja" { "Yu Gothic UI" } else { "Calibri" };
    let mut workbook = Workbook::new();
    let plan = &view["plan"];
    let integrity = &view["integrity"];

    // ----- Summary
    {
        let mut sheet = Sheet::new(workbook.add_worksheet(), font);
        sheet.sheet.set_name(w("Summary")).map_err(xlsx_error)?;
        sheet.widths(&[30.0, 90.0])?;
        sheet.title(w("Migration check execution: result"))?;
        sheet.pair(w("Plan"), text_at(plan, "name"))?;
        if !plan["version"].is_null() {
            sheet.pair(w("Version"), format!("{} / {}", text_of(&plan["version"]), text_of(&plan["versionCount"])))?;
            sheet.pair(w("Alias"), text_at(plan, "alias"))?;
        }
        sheet.pair(w("Hash of the plan"), text_at(plan, "hash"))?;
        sheet.pair(w("Plan file"), text_at(&plan["file"], "name"))?;
        // a locked pack: when it was locked and its hash; changed since, how (doc/dmt_impl_pack.md#the-check)
        let lock = &plan["file"]["integrity"];
        if lock["isLocked"] == json!(true) {
            sheet.pair(w("Locked"), text_at(lock, "lockTime"))?;
            sheet.pair(w("Hash of the pack"), text_at(lock, "packHash"))?;
            if lock["isIntact"] != json!(true) {
                sheet.pair(w("Changed since it was locked"), list_at(lock, "problemList").iter().map(text_of).collect::<Vec<_>>().join("; "))?;
            }
        }
        sheet.pair(w("Run"), text_at(view, "runId"))?;
        sheet.pair(w("Made"), text_at(view, "timeCreated"))?;
        sheet.pair(w("Made by"), format!("{} @ {}", text_at(&view["by"], "user"), text_at(&view["by"], "host")))?;
        sheet.pair(w("Tool"), format!("{} {}", text_at(&view["tool"], "name"), text_at(&view["tool"], "version")))?;
        sheet.pair(w("Output folder"), text_at(view, "outDir"))?;
        for (side, label) in [("source", "Source"), ("target", "Target")] {
            sheet.pair(w(label), text_at(&view["side"][side], "name"))?;
            sheet.pair(&format!("{} · {}", w(label), w("Connection")), connection_text(&view["side"][side]))?;
        }
        sheet.row += 1;
        let is_complete = view["isComplete"] == json!(true);
        sheet.pair(w("State"), w(if is_complete { "complete" } else { "not complete" }))?;
        if is_complete {
            sheet.pair(w("Result"), w(if view["isClean"] == json!(true) { "clean" } else { "with differences" }))?;
        }
        sheet.pair(w("Actions done"), format!("{} / {}", text_of(&view["actionDoneCount"]), text_of(&view["actionCount"])))?;
        sheet.pair(w("Actions clean"), text_of(&view["actionCleanCount"]))?;
        for (key, label) in [("read", "Rows read"), ("checked", "Checked"), ("same", "Same"), ("different", "Different"), ("missing", "Missing"), ("ambiguous", "Ambiguous"), ("failed", "Not judged")] {
            sheet.pair(w(label), text_of(&view["count"][key]))?;
        }
        sheet.row += 1;
        sheet.pair(w("Where the results came from"), w(if integrity["isSound"] == json!(true) { "every result came from this plan" } else { "some results did not come from this plan: see below" }))?;
        for check in list_at(integrity, "checkList").iter().filter(|check| text_at(check, "level") != "ok") {
            sheet.pair(&format!("  {}", text_at(check, "where")), text_at(check, "message"))?;
        }
        sheet.pair(w("Exported"), time_now())?;
    }

    // ----- Actions
    {
        let mut sheet = Sheet::new(workbook.add_worksheet(), font);
        sheet.sheet.set_name(w("Actions")).map_err(xlsx_error)?;
        sheet.widths(&[6.0, 14.0, 36.0, 28.0, 28.0, 10.0, 14.0, 12.0, 12.0, 12.0, 12.0, 10.0, 10.0, 10.0, 10.0, 10.0, 14.0, 14.0, 10.0, 28.0, 28.0, 44.0, 44.0])?;
        sheet.head(&[
            w("No."), w("Kind"), w("Action"), w("Source table"), w("Target table"), w("State"), w("Result"), w("Rows read"), w("Left out by the source conditions"), w("Left out by the target conditions"), w("Checked"), w("Same"),
            w("Different"), w("Missing"), w("Ambiguous"), w("Not judged"), w("Rows of the source"), w("Rows of the target"), w("Batches"), w("Started"), w("Ended"), w("Folder"), w("Note"),
        ])?;
        sheet.sheet.set_freeze_panes(1, 3).map_err(xlsx_error)?;
        for action in list_at(view, "actionList") {
            let count = &action["count"];
            let of_tables = &action["countOfTables"];
            let is_count = of_tables.is_object();
            let number = |value: &Value| if value.is_null() { Value::Null } else { value.clone() };
            let result = match action["isClean"].as_bool() {
                Some(true) => w("clean"),
                Some(false) => w("with differences"),
                None => "",
            };
            let note = if text_at(action, "error").is_empty() { list_at(action, "noteList").iter().map(text_of).collect::<Vec<_>>().join(" / ") } else { text_at(action, "error").to_string() };
            sheet.line(&[
                number(&action["order"]),
                json!(kind_label(language, text_at(action, "kind"))),
                json!(text_at(action, "name")),
                json!(format!("{} ({})", text_at(action, "sourceTableName"), text_at(action, "sourceTable"))),
                json!(format!("{} ({})", text_at(action, "targetTableName"), text_at(action, "targetTable"))),
                json!(word(language, text_at(action, "state"))),
                json!(result),
                if is_count { Value::Null } else { number(&count["read"]) },
                if is_count { Value::Null } else { number(&count["filtered"]) },
                if is_count { Value::Null } else { number(&count["filteredTarget"]) },
                if is_count { Value::Null } else { number(&count["checked"]) },
                if is_count { Value::Null } else { number(&count["same"]) },
                if is_count { Value::Null } else { number(&count["different"]) },
                if is_count { Value::Null } else { number(&count["missing"]) },
                if is_count { Value::Null } else { number(&count["ambiguous"]) },
                if is_count { Value::Null } else { number(&count["failed"]) },
                number(&of_tables["sourceCount"]),
                number(&of_tables["targetCount"]),
                json!(list_at(action, "batchList").len()),
                json!(text_at(action, "timeStart")),
                json!(text_at(action, "timeEnd")),
                json!(text_at(action, "folder")),
                json!(note),
            ])?;
        }
    }

    // ----- Differences
    let mut row_count = 0u64;
    let mut is_cut = false;
    {
        let mut sheet = Sheet::new(workbook.add_worksheet(), font);
        sheet.sheet.set_name(w("Differences")).map_err(xlsx_error)?;
        sheet.widths(&[6.0, 32.0, 38.0, 12.0, 38.0, 24.0, 20.0, 12.0, 30.0, 30.0, 30.0, 30.0, 50.0, 30.0])?;
        sheet.head(&[w("No."), w("Action"), w("Source row id"), w("Outcome"), w("Target row id"), w("Column"), w("Column name"), w("Part"), w("Source value"), w("Expected"), w("Target value"), w("Actual"), w("Reason"), w("Key")])?;
        sheet.sheet.set_freeze_panes(1, 0).map_err(xlsx_error)?;
        'actions: for action in list_at(view, "actionList") {
            let mut problem: Option<crate::error::Error> = None;
            // the display name of a column, as the plan describes its table: of the target column, else of the source one
            let rule_list = list_at(&action["spec"], "columnList");
            let column_name = |logical: &str| -> String {
                let rule = rule_list.iter().find(|one| text_at(one, "target") == logical).map(|one| text_at(one, "targetName"))
                    .or_else(|| rule_list.iter().find(|one| text_at(one, "source") == logical).map(|one| text_at(one, "sourceName")));
                rule.filter(|name| !name.is_empty() && *name != logical).unwrap_or("").to_string()
            };
            rows_each(out_dir, action, &mut |row| {
                let head = [action["order"].clone(), json!(text_at(action, "name")), row["id"].clone(), json!(outcome_label(language, text_at(row, "outcome"))), row["targetId"].clone()];
                let diff_list = list_at(row, "diff");
                // a row that differs: a line a column that differs; any other: one line
                let line_list: Vec<Vec<Value>> = if diff_list.is_empty() {
                    let column_list: Vec<String> = if row["column"].is_null() { list_at(row, "columnList").iter().map(text_of).collect() } else { vec![text_of(&row["column"])] };
                    let name = column_list.iter().map(|one| column_name(one)).filter(|name| !name.is_empty()).collect::<Vec<_>>().join(", ");
                    vec![vec![json!(column_list.join(", ")), if name.is_empty() { Value::Null } else { json!(name) }, Value::Null, row["value"].clone(), Value::Null, Value::Null, Value::Null, row["reason"].clone(), row["key"].clone()]]
                } else {
                    diff_list
                        .iter()
                        .map(|diff| {
                            let part = text_at(diff, "part");
                            let name = column_name(text_at(diff, "column"));
                            vec![diff["column"].clone(), if name.is_empty() { Value::Null } else { json!(name) }, if part.is_empty() { Value::Null } else { json!(word(language, part)) }, diff["source"].clone(), diff["expected"].clone(), diff["target"].clone(), diff["actual"].clone(), json!(word(language, diff_why(diff))), Value::Null]
                        })
                        .collect()
                };
                for line in line_list {
                    if sheet.row >= SHEET_ROW_MAX {
                        return Ok(false);
                    }
                    let mut value_list: Vec<Value> = head.to_vec();
                    // a value is written as the text a person reads: a number of a database is not a count
                    value_list.extend(line.into_iter().map(|value| if value.is_null() { Value::Null } else { json!(cell_text(&value)) }));
                    value_list[0] = head[0].clone();
                    if let Err(error) = sheet.line(&value_list) {
                        problem = Some(error);
                        return Ok(false);
                    }
                }
                row_count += 1;
                Ok(true)
            })?;
            if let Some(error) = problem {
                return Err(error);
            }
            if sheet.row >= SHEET_ROW_MAX {
                is_cut = true;
                let note = w("The differences are cut here: a sheet holds no more rows. Every row is in rows.jsonl of each action.");
                sheet.line(&[Value::Null, json!(note)])?;
                break 'actions;
            }
        }
    }

    // ----- Left out
    {
        let mut sheet = Sheet::new(workbook.add_worksheet(), font);
        sheet.sheet.set_name(w("Left out")).map_err(xlsx_error)?;
        sheet.widths(&[14.0, 44.0, 90.0])?;
        sheet.title(w("Actions left out of the run"))?;
        sheet.head(&[w("Kind"), w("Action"), w("Why")])?;
        for one in list_at(view, "leftOutList") {
            sheet.line(&[json!(kind_label(language, text_at(one, "kind"))), json!(text_at(one, "name")), json!(word(language, text_at(one, "why")))])?;
        }
        sheet.row += 1;
        sheet.title(w("What the plan was told"))?;
        sheet.head(&[w("Level"), w("Where"), w("Message")])?;
        for one in list_at(view, "problemList") {
            sheet.line(&[json!(text_at(one, "level")), json!(text_at(one, "where")), json!(text_at(one, "message"))])?;
        }
    }

    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|error| external(format!("the folder {} could not be made: {error}", parent.display())))?;
    }
    let bytes = workbook.save_to_buffer().map_err(xlsx_error)?;
    file_write(path, &bytes)?;
    Ok(json!({ "path": path.to_string_lossy(), "format": "xlsx", "rowCount": row_count, "isCut": is_cut, "size": bytes.len() }))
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
    Ok(json!({ "path": path.to_string_lossy(), "format": "json", "rowCount": row_count, "isCut": is_cut, "size": text.len() }))
}
