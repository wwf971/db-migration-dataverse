//! The rows of actions side by side, as an Excel workbook (doc/chk_impl.md#the-rows-as-an-excel-workbook):
//! what `sides.rs` answers written as sheets, one an action, after a sheet Summary. Written once for every
//! Rust program writing such a workbook: the migration check of the app (rust-check `excel_export.rs`: of an
//! execution, of a report) and the Migration check execution tool (rust-check-exec `export.rs`: of an output
//! folder). The app's python writes the same sheets cell for cell (backend/dmt/check/check_excel_export.py on
//! dmt/util/fast_xlsx.py; backend/tests/test_rust_parity.py holds the two together): a word, a rule or a
//! cell changed here is changed there.
//!
//! ```text
//! language_check(said)                 en | ja
//! sides_with_same(outcome page)        the groups of a page, the rows that are the same among them
//! sheet_name_list(names, summary?)     the names of the sheets: ones Excel takes, each once
//! workbook_build(summary?, sheets, language, same_cell)   the file: { bytes, row_count, is_cut }
//!   Summary { title, meta, fact_list, head_list, width_list, row_list }   the table its caller says
//!   SheetData { name, source_table, target_table, outcomes, sides }        an action: its rows side by side
//!   SameCell::Value | Equal            a cell with nothing wrong: what it holds (when the run kept it), or ＝
//! ```

use rust_xlsxwriter::{Color, Format, FormatAlign, FormatBorder, Workbook, Worksheet, XlsxError};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

use dmt_base::error::{Result, external, invalid};
use dmt_base::value::{list_at, text_at, text_of};

const SHEET_NAME_MAX: usize = 31;
/// a sheet of Excel holds 1 048 576 rows: cut before
pub const SHEET_ROW_MAX: u32 = 1_000_000;
/// the rows whose words a column is made wide enough for: the first of them, as python measures
const WIDTH_SAMPLE: usize = 200;

/// What a cell with nothing wrong in it says (a column the same on both sides, the key a row was found by)
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SameCell {
    /// what it holds, when the run kept it (rust-common/check action.rs `row_same_list`); ＝ where it kept nothing
    Value,
    /// ＝, whatever it holds
    Equal,
}

impl SameCell {
    pub const SAID_LIST: [&'static str; 2] = ["value", "equal"];

    /// `value` when none is said
    pub fn of(said: Option<&Value>) -> Result<SameCell> {
        match said {
            None | Some(Value::Null) => Ok(SameCell::Value),
            Some(Value::String(text)) if text == "value" => Ok(SameCell::Value),
            Some(Value::String(text)) if text == "equal" => Ok(SameCell::Equal),
            Some(_) => Err(invalid("a cell with nothing wrong says its value or an equal sign: sameCell is value or equal")),
        }
    }

    pub fn said(&self) -> &'static str {
        match self {
            SameCell::Value => "value",
            SameCell::Equal => "equal",
        }
    }
}

/// the language of a workbook: en when none is said
pub fn language_check(language: Option<&Value>) -> Result<&str> {
    match language {
        None => Ok("en"),
        Some(Value::String(text)) if text == "en" || text == "ja" => Ok(text.as_str()),
        Some(_) => Err(invalid("Excel language must be en or ja")),
    }
}

fn xlsx_error(error: XlsxError) -> dmt_base::error::Error {
    external(format!("the workbook could not be written: {error}"))
}

/// a word of a workbook in its language (python: LABELS_JA of check_excel_export.py)
pub fn word<'a>(language: &str, english: &'a str) -> &'a str {
    if language != "ja" {
        return english;
    }
    match english {
        "Summary" => "概要",
        "Migration check result" => "移行検証結果",
        "Execution" => "実行",
        "Report" => "レポート",
        "State" => "状態",
        "No." => "No.",
        "Check item" => "検証項目",
        "Sheet" => "シート",
        "Source table" => "移行元テーブル",
        "Target table" => "移行先テーブル",
        "Checked" => "検証",
        "Same" => "一致",
        "Different" => "不一致",
        "Missing" => "欠落",
        "Ambiguous" => "複数該当",
        "Not judged" => "判定不可",
        "Exported outcomes" => "出力対象",
        "Exported rows" => "出力行数",
        "Outcome" => "判定",
        "Source" => "移行元",
        "Target" => "移行先",
        "Source row" => "移行元の行",
        "Target row" => "移行先の行",
        "Finds the row" => "行の特定",
        "Its name" => "名前",
        "(empty)" => "(空)",
        "The record is not there" => "参照先レコードなし",
        "A step refused it" => "ステップが拒否",
        "Empty: the row was not looked for" => "空：行を検索せず",
        "No row of the target" => "移行先に行なし",
        "different" => "不一致",
        "missing" => "欠落",
        "ambiguous" => "複数該当",
        "failed" => "判定不可",
        "same" => "一致",
        "complete" => "完了",
        "ongoing" => "実行中",
        "paused" => "一時停止",
        "before" => "未実行",
        "Rows were truncated at the Excel sheet limit." => "シートの行数上限のため、以降の行を省略しました。",
        other => other,
    }
}

/// a name Excel takes for a sheet, one the workbook has not yet (python: sheet_name_safe of dmt/util/excel_sheet.py)
pub fn sheet_name_safe(name: &str, taken: &mut Vec<String>) -> String {
    let cleaned: String = name
        .chars()
        .map(|c| if "\\/*?:[]：￥／？＊［］".contains(c) { '_' } else { c })
        .collect();
    let trimmed = cleaned.trim().trim_matches('\'');
    let base = if trimmed.is_empty() { "_" } else { trimmed };
    let take_chars = |s: &str, max: usize| -> String { s.chars().take(max).collect() };
    let mut candidate = take_chars(base, SHEET_NAME_MAX);
    let mut idx = 2usize;
    while taken.iter().any(|one| one.eq_ignore_ascii_case(&candidate)) {
        let suffix = format!(" ({idx})");
        let head = take_chars(base, SHEET_NAME_MAX.saturating_sub(suffix.chars().count()));
        candidate = format!("{head}{suffix}");
        idx += 1;
    }
    taken.push(candidate.clone());
    candidate
}

fn display_width(text: &str) -> f64 {
    let mut best = 0.0f64;
    for line in text.lines() {
        let w: f64 = line
            .chars()
            .map(|c| {
                if c as u32 > 0x2E7F {
                    2.0
                } else if "WMwm@%".contains(c) {
                    1.5
                } else {
                    1.0
                }
            })
            .sum();
        if w > best {
            best = w;
        }
    }
    best
}

fn cell_value_text(value: &Value, language: &str) -> String {
    match value {
        Value::Null => word(language, "(empty)").to_string(),
        Value::String(s) if s.is_empty() => word(language, "(empty)").to_string(),
        Value::String(s) => s.clone(),
        Value::Bool(b) => b.to_string(),
        Value::Number(_) => text_of(value),
        other => other.to_string(),
    }
}

fn format_cell_text(cell: &Value, language: &str, same_cell: SameCell) -> (String, &'static str) {
    // a row holding nothing of the column: an empty cell
    if cell.is_null() {
        return (String::new(), "normal");
    }
    let state = text_at(cell, "state");
    match state {
        // what it holds, when that is asked for and the run kept it; else that it is the same
        "same" => match cell.get("value").filter(|_| same_cell == SameCell::Value) {
            Some(value) => (cell_value_text(value, language), "normal"),
            None => ("＝".to_string(), "same"),
        },
        "differ" => {
            let val = cell_value_text(&cell["value"], language);
            // what it became after its steps, said whenever it had steps (null: it became empty)
            match cell.get("after") {
                Some(after) => (format!("{val}\n→ {}", cell_value_text(after, language)), "differ"),
                None => (val, "differ"),
            }
        }
        "refused" => {
            let val = cell_value_text(&cell["value"], language);
            (format!("{val}\n({})", word(language, "A step refused it")), "warn")
        }
        "not-found" => {
            let val = cell_value_text(&cell["value"], language);
            (format!("{val}\n({})", word(language, "The record is not there")), "warn")
        }
        "empty" => (
            format!("{}\n({})", word(language, "(empty)"), word(language, "Empty: the row was not looked for")),
            "warn",
        ),
        _ => (cell_value_text(&cell["value"], language), "normal"),
    }
}

struct Palette {
    title: Format,
    meta: Format,
    head_left: Format,
    head_right: Format,
    head_outcome: Format,
    col_head: Format,
    normal: Format,
    dim: Format,
    differ: Format,
    warn: Format,
    empty_row: Format,
    link: Format,
    out_different: Format,
    out_missing: Format,
    out_ambiguous: Format,
    out_failed: Format,
    out_same: Format,
}

impl Palette {
    fn new(language: &str) -> Self {
        let font = if language == "ja" { "Yu Gothic UI" } else { "Calibri" };
        let base = Format::new().set_font_name(font).set_font_size(10);
        let bordered = base
            .clone()
            .set_border(FormatBorder::Thin)
            .set_border_color(Color::RGB(0xD9D9D9))
            .set_align(FormatAlign::Top)
            .set_text_wrap();
        let outcome_base = bordered.clone().set_bold().set_align(FormatAlign::Center);
        Self {
            title: base.clone().set_bold().set_font_size(13),
            meta: base.clone().set_font_color(Color::RGB(0x555555)),
            head_left: bordered.clone().set_bold().set_background_color(Color::RGB(0xDCE6F1)).set_align(FormatAlign::Left),
            head_right: bordered.clone().set_bold().set_background_color(Color::RGB(0xFCE4D6)).set_align(FormatAlign::Left),
            head_outcome: bordered.clone().set_bold().set_background_color(Color::RGB(0xE9EDF4)).set_align(FormatAlign::Center),
            col_head: bordered.clone().set_bold().set_background_color(Color::RGB(0xF2F4F8)),
            normal: bordered.clone(),
            dim: bordered.clone().set_font_color(Color::RGB(0x7F8C8D)),
            differ: bordered.clone().set_background_color(Color::RGB(0xFADBD8)).set_font_color(Color::RGB(0x922B21)),
            warn: bordered.clone().set_background_color(Color::RGB(0xFEF5E7)).set_font_color(Color::RGB(0x9A7D0A)),
            empty_row: bordered.clone().set_background_color(Color::RGB(0xF4F6F7)).set_font_color(Color::RGB(0x7F8C8D)),
            link: bordered.clone().set_font_color(Color::RGB(0x0563C1)).set_underline(rust_xlsxwriter::FormatUnderline::Single),
            out_different: outcome_base.clone().set_background_color(Color::RGB(0xFDEBD0)).set_font_color(Color::RGB(0xB9770E)),
            out_missing: outcome_base.clone().set_background_color(Color::RGB(0xFADBD8)).set_font_color(Color::RGB(0x922B21)),
            out_ambiguous: outcome_base.clone().set_background_color(Color::RGB(0xEBDEF0)).set_font_color(Color::RGB(0x6C3483)),
            out_failed: outcome_base.clone().set_background_color(Color::RGB(0xFCF3CF)).set_font_color(Color::RGB(0x7D6608)),
            out_same: outcome_base.set_background_color(Color::RGB(0xE8F8F5)).set_font_color(Color::RGB(0x117864)),
        }
    }

    fn outcome_format(&self, outcome: &str) -> &Format {
        match outcome {
            "different" => &self.out_different,
            "missing" => &self.out_missing,
            "ambiguous" => &self.out_ambiguous,
            "failed" => &self.out_failed,
            "same" => &self.out_same,
            _ => &self.normal,
        }
    }

    fn cell_format(&self, kind: &str) -> &Format {
        match kind {
            "differ" => &self.differ,
            "warn" => &self.warn,
            "same" => &self.dim,
            _ => &self.normal,
        }
    }
}

/// An action as a sheet: its name and its two tables (the title), the outcomes written (said under it),
/// and its rows side by side (`sides_with_same`)
pub struct SheetData {
    pub name: String,
    pub source_table: String,
    pub target_table: String,
    pub outcomes: Vec<String>,
    pub sides: Value,
}

impl SheetData {
    /// the source rows it holds
    pub fn row_count(&self) -> usize {
        list_at(&self.sides, "groupList").len()
    }
}

fn write_action_sheet(sheet: &mut Worksheet, data: &SheetData, language: &str, pal: &Palette, same_cell: SameCell) -> Result<(usize, bool)> {
    let w = |k| word(language, k);
    let outcome_desc = data.outcomes.iter().map(|o| word(language, o.as_str())).collect::<Vec<_>>().join(", ");
    let key_list = list_at(&data.sides, "keyList");
    let col_list = list_at(&data.sides, "columnList");
    let group_list = list_at(&data.sides, "groupList");

    let mut is_name_col: HashSet<String> = HashSet::new();
    for group in group_list {
        for (id, cell) in group["source"]["cellBy"].as_object().into_iter().flatten() {
            if text_at(cell, "part") == "name" {
                is_name_col.insert(id.clone());
            }
        }
        for target in list_at(group, "targetList") {
            for (id, cell) in target["cellBy"].as_object().into_iter().flatten() {
                if text_at(cell, "part") == "name" {
                    is_name_col.insert(id.clone());
                }
            }
        }
    }

    let side_cols = 1 + key_list.len() + col_list.len();
    let total_cols = 1 + side_cols * 2;
    let mut widths = vec![14.0f64; total_cols];

    let title_text = format!("{}: {}  ({} → {})", w("Check item"), data.name, data.source_table, data.target_table);
    let meta_text = format!("{}: {}", w("Exported outcomes"), outcome_desc);
    if total_cols > 1 {
        sheet.merge_range(0, 0, 0, (total_cols - 1) as u16, &title_text, &pal.title).map_err(xlsx_error)?;
        sheet.merge_range(1, 0, 1, (total_cols - 1) as u16, &meta_text, &pal.meta).map_err(xlsx_error)?;
    } else {
        sheet.write_string_with_format(0, 0, &title_text, &pal.title).map_err(xlsx_error)?;
        sheet.write_string_with_format(1, 0, &meta_text, &pal.meta).map_err(xlsx_error)?;
    }
    sheet.set_row_height(0, 24.0).map_err(xlsx_error)?;
    sheet.set_row_height(1, 18.0).map_err(xlsx_error)?;
    // a column is as wide as its head and the words of its first rows
    let is_measured = std::cell::Cell::new(true);
    let mut bump = |col: usize, text: &str| {
        if !is_measured.get() {
            return;
        }
        let dw = (display_width(text) + 3.0).clamp(10.0, 42.0);
        if dw > widths[col] {
            widths[col] = dw;
        }
    };

    // Row 2: group header (Outcome | Source | Target)
    let src_title = {
        let s = &data.sides["source"];
        let tname = text_at(s, "tableName");
        let tlog = text_at(s, "table");
        if !tname.is_empty() && tname != tlog { format!("{}: {tname} ({tlog})", w("Source")) } else { format!("{}: {tlog}", w("Source")) }
    };
    let tgt_title = {
        let t = &data.sides["target"];
        let tname = text_at(t, "tableName");
        let tlog = text_at(t, "table");
        if !tname.is_empty() && tname != tlog { format!("{}: {tname} ({tlog})", w("Target")) } else { format!("{}: {tlog}", w("Target")) }
    };
    sheet.write_string_with_format(2, 0, "", &pal.head_outcome).map_err(xlsx_error)?;
    if side_cols > 1 {
        sheet.merge_range(2, 1, 2, side_cols as u16, &src_title, &pal.head_left).map_err(xlsx_error)?;
        sheet.merge_range(2, (1 + side_cols) as u16, 2, (total_cols - 1) as u16, &tgt_title, &pal.head_right).map_err(xlsx_error)?;
    } else {
        // a side of one column (rows found by their ids, no column with anything wrong): nothing to merge
        sheet.write_string_with_format(2, 1, &src_title, &pal.head_left).map_err(xlsx_error)?;
        sheet.write_string_with_format(2, 2, &tgt_title, &pal.head_right).map_err(xlsx_error)?;
    }

    // Row 3: column headers
    let col_header = |item: &Value, side: &str, is_key: bool, is_name: bool| -> String {
        let name_key = if side == "source" { "sourceName" } else { "targetName" };
        let disp = text_at(item, name_key);
        let log = text_at(item, side);
        let mut h = if disp.is_empty() { log.to_string() } else { disp.to_string() };
        if is_name {
            h.push_str(&format!(" [{}]", w("Its name")));
        }
        if is_key {
            h.push_str(&format!("\n[{}]", w("Finds the row")));
        }
        if !log.is_empty() && log != disp {
            h.push_str(&format!("\n{log}"));
        }
        h
    };
    sheet.write_string_with_format(3, 0, w("Outcome"), &pal.col_head).map_err(xlsx_error)?;
    sheet.write_string_with_format(3, 1, w("Source row"), &pal.col_head).map_err(xlsx_error)?;
    bump(1, w("Source row"));
    for (i, k) in key_list.iter().enumerate() {
        let c = 2 + i;
        let h = col_header(k, "source", true, false);
        sheet.write_string_with_format(3, c as u16, &h, &pal.col_head).map_err(xlsx_error)?;
        bump(c, &h);
    }
    for (i, col) in col_list.iter().enumerate() {
        let c = 2 + key_list.len() + i;
        let h = col_header(col, "source", false, is_name_col.contains(text_at(col, "id")));
        sheet.write_string_with_format(3, c as u16, &h, &pal.col_head).map_err(xlsx_error)?;
        bump(c, &h);
    }
    let tgt_start = 1 + side_cols;
    sheet.write_string_with_format(3, tgt_start as u16, w("Target row"), &pal.col_head).map_err(xlsx_error)?;
    bump(tgt_start, w("Target row"));
    for (i, k) in key_list.iter().enumerate() {
        let c = tgt_start + 1 + i;
        let h = col_header(k, "target", true, false);
        sheet.write_string_with_format(3, c as u16, &h, &pal.col_head).map_err(xlsx_error)?;
        bump(c, &h);
    }
    for (i, col) in col_list.iter().enumerate() {
        let c = tgt_start + 1 + key_list.len() + i;
        let h = col_header(col, "target", false, is_name_col.contains(text_at(col, "id")));
        sheet.write_string_with_format(3, c as u16, &h, &pal.col_head).map_err(xlsx_error)?;
        bump(c, &h);
    }
    sheet.set_freeze_panes(4, 0).map_err(xlsx_error)?;

    // Data rows
    let mut row_idx = 4u32;
    let mut written_rows = 0usize;
    let mut is_cut = false;
    for (group_index, group) in group_list.iter().enumerate() {
        is_measured.set(group_index < WIDTH_SAMPLE);
        let outcome = text_at(group, "outcome");
        let outcome_label = w(outcome);
        let src = &group["source"];
        let src_id = text_at(src, "id");
        let target_list = list_at(group, "targetList");
        let repeat = target_list.len().max(1);
        if row_idx + (repeat as u32) > SHEET_ROW_MAX {
            is_cut = true;
            break;
        }
        for r in 0..repeat {
            let cur = row_idx + (r as u32);
            sheet.write_string_with_format(cur, 0, outcome_label, pal.outcome_format(outcome)).map_err(xlsx_error)?;
            bump(0, outcome_label);
            sheet.write_string_with_format(cur, 1, src_id, &pal.normal).map_err(xlsx_error)?;
            bump(1, src_id);
            for (i, k) in key_list.iter().enumerate() {
                let c = 2 + i;
                let (txt, kind) = format_cell_text(&src["keyBy"][text_at(k, "id")], language, same_cell);
                sheet.write_string_with_format(cur, c as u16, &txt, pal.cell_format(kind)).map_err(xlsx_error)?;
                bump(c, &txt);
            }
            for (i, col) in col_list.iter().enumerate() {
                let c = 2 + key_list.len() + i;
                let cell = &src["cellBy"][text_at(col, "id")];
                if cell.is_null() {
                    sheet.write_string_with_format(cur, c as u16, "", &pal.normal).map_err(xlsx_error)?;
                } else {
                    let (txt, kind) = format_cell_text(cell, language, same_cell);
                    sheet.write_string_with_format(cur, c as u16, &txt, pal.cell_format(kind)).map_err(xlsx_error)?;
                    bump(c, &txt);
                }
            }
            if let Some(target) = target_list.get(r) {
                let tid = text_at(target, "id");
                sheet.write_string_with_format(cur, tgt_start as u16, tid, &pal.normal).map_err(xlsx_error)?;
                bump(tgt_start, tid);
                for (i, k) in key_list.iter().enumerate() {
                    let c = tgt_start + 1 + i;
                    // the key a row was found by: said in the words of the source, which is what it was looked for with
                    let (cell, found_by) = (&target["keyBy"][text_at(k, "id")], &src["keyBy"][text_at(k, "id")]);
                    let is_found_by = same_cell == SameCell::Value && text_at(cell, "state") == "same" && cell.get("value").is_none() && text_at(found_by, "state") == "value";
                    let (txt, kind) = if is_found_by { (cell_value_text(&found_by["value"], language), "normal") } else { format_cell_text(cell, language, same_cell) };
                    sheet.write_string_with_format(cur, c as u16, &txt, pal.cell_format(kind)).map_err(xlsx_error)?;
                    bump(c, &txt);
                }
                for (i, col) in col_list.iter().enumerate() {
                    let c = tgt_start + 1 + key_list.len() + i;
                    let cell = &target["cellBy"][text_at(col, "id")];
                    if cell.is_null() {
                        sheet.write_string_with_format(cur, c as u16, "", &pal.normal).map_err(xlsx_error)?;
                    } else {
                        let (txt, kind) = format_cell_text(cell, language, same_cell);
                        sheet.write_string_with_format(cur, c as u16, &txt, pal.cell_format(kind)).map_err(xlsx_error)?;
                        bump(c, &txt);
                    }
                }
            } else {
                let empty_msg = w("No row of the target");
                sheet.write_string_with_format(cur, tgt_start as u16, empty_msg, &pal.empty_row).map_err(xlsx_error)?;
                bump(tgt_start, empty_msg);
                for c in (tgt_start + 1)..total_cols {
                    sheet.write_string_with_format(cur, c as u16, "", &pal.empty_row).map_err(xlsx_error)?;
                }
            }
            written_rows += 1;
        }
        row_idx += repeat as u32;
    }

    if is_cut {
        sheet.write_string_with_format(row_idx, 0, w("Rows were truncated at the Excel sheet limit."), &pal.warn).map_err(xlsx_error)?;
    }

    for (c, width) in widths.iter().enumerate() {
        sheet.set_column_width(c as u16, *width).map_err(xlsx_error)?;
    }
    let last_data_row = row_idx.saturating_sub(1).max(3);
    sheet.autofilter(3, 0, last_data_row, (total_cols - 1) as u16).map_err(xlsx_error)?;
    Ok((written_rows, is_cut))
}

/// The rows of a page side by side, those that are the same among them: sides.rs answers the rows in which
/// something is wrong, and a row that is the same is kept by a run as its id and the id of the row it found
/// alone, so it is a line of ＝ (its key, and every column shown) between the two
pub fn sides_with_same(mut out: Value) -> Value {
    let mut sides = match out.get_mut("sideBySide").map(Value::take) {
        Some(Value::Object(map)) => map,
        _ => serde_json::Map::new(),
    };
    let same_by = |list: Option<&Value>| -> Value {
        Value::Object(list.and_then(Value::as_array).into_iter().flatten().map(|one| (text_at(one, "id").to_string(), json!({ "state": "same" }))).collect())
    };
    let (key_same, cell_same) = (same_by(sides.get("keyList")), same_by(sides.get("columnList")));
    let mut group_by: HashMap<String, Value> = match sides.remove("groupList") {
        Some(Value::Array(list)) => list.into_iter().map(|group| (text_at(&group, "id").to_string(), group)).collect(),
        _ => HashMap::new(),
    };
    let mut group_list = Vec::new();
    for row in list_at(&out, "outcomeList") {
        let id = text_at(row, "id");
        if text_at(row, "outcome") == "same" {
            let target_id = match text_at(row, "targetId") {
                "" => id,
                found => found,
            };
            group_list.push(json!({ "id": id, "outcome": "same", "source": { "id": id, "keyBy": key_same, "cellBy": cell_same },
                "targetList": [{ "id": target_id, "keyBy": key_same, "cellBy": cell_same }] }));
        } else if let Some(group) = group_by.remove(id) {
            group_list.push(group);
        }
    }
    sides.insert("groupList".into(), Value::Array(group_list));
    Value::Object(sides)
}

// ---------- the summary, the workbook

/// a cell of the table of a summary
pub enum SummaryCell {
    Text(String),
    Number(f64),
    /// the name of a sheet of the workbook, a link to it
    Link(String),
}

/// The first sheet: a title, a line under it, facts a line each (what, its value), then a table its caller
/// says (its heads, the widths of its columns, its rows), its heading frozen and filtered
pub struct Summary {
    pub title: String,
    pub meta: String,
    pub fact_list: Vec<(String, String)>,
    pub head_list: Vec<String>,
    pub width_list: Vec<f64>,
    pub row_list: Vec<Vec<SummaryCell>>,
}

/// the names of the sheets of actions, in their order: none the summary has, each once
pub fn sheet_name_list(name_list: &[&str], language: &str, has_summary: bool) -> Vec<String> {
    let mut taken: Vec<String> = Vec::new();
    if has_summary {
        taken.push(word(language, "Summary").to_string());
    }
    name_list.iter().map(|name| sheet_name_safe(name, &mut taken)).collect()
}

fn write_summary_sheet(sheet: &mut Worksheet, summary: &Summary, language: &str, pal: &Palette) -> Result<()> {
    let last = summary.head_list.len().max(2) as u16 - 1;
    sheet.set_name(word(language, "Summary")).map_err(xlsx_error)?;
    sheet.merge_range(0, 0, 0, last, &summary.title, &pal.title).map_err(xlsx_error)?;
    sheet.merge_range(1, 0, 1, last, &summary.meta, &pal.meta).map_err(xlsx_error)?;
    sheet.set_row_height(0, 24.0).map_err(xlsx_error)?;
    sheet.set_row_height(1, 18.0).map_err(xlsx_error)?;
    // the facts: what at the left, its value over the columns beside it
    let mut row = 2u32;
    for (what, value) in &summary.fact_list {
        sheet.write_string_with_format(row, 0, what, &pal.meta).map_err(xlsx_error)?;
        sheet.merge_range(row, 1, row, last, value, &pal.meta).map_err(xlsx_error)?;
        row += 1;
    }
    // an empty row, then the heads
    let head_row = row + 1;
    for (column, head) in summary.head_list.iter().enumerate() {
        sheet.write_string_with_format(head_row, column as u16, head, &pal.col_head).map_err(xlsx_error)?;
    }
    sheet.set_freeze_panes(head_row + 1, 0).map_err(xlsx_error)?;
    for (column, width) in summary.width_list.iter().enumerate() {
        sheet.set_column_width(column as u16, *width).map_err(xlsx_error)?;
    }
    for (index, cell_list) in summary.row_list.iter().enumerate() {
        let at = head_row + 1 + index as u32;
        for (column, cell) in cell_list.iter().enumerate() {
            let column = column as u16;
            match cell {
                SummaryCell::Text(text) => sheet.write_string_with_format(at, column, text, &pal.normal).map_err(xlsx_error)?,
                SummaryCell::Number(number) => sheet.write_number_with_format(at, column, *number, &pal.normal).map_err(xlsx_error)?,
                SummaryCell::Link(name) => {
                    let url = rust_xlsxwriter::Url::new(format!("internal:'{}'!A1", name.replace('\'', "''"))).set_text(name);
                    sheet.write_url_with_format(at, column, &url, &pal.link).map_err(xlsx_error)?
                }
            };
        }
    }
    sheet.autofilter(head_row, 0, head_row + summary.row_list.len() as u32, last).map_err(xlsx_error)?;
    Ok(())
}

/// what a workbook written holds
pub struct Written {
    pub bytes: Vec<u8>,
    /// the lines of rows of every sheet of an action
    pub row_count: usize,
    /// a sheet was cut at the most rows a sheet holds
    pub is_cut: bool,
}

/// The workbook: the summary when one is said, then a sheet an action under the name given with it
/// (`sheet_name_list`), in their order
pub fn workbook_build(summary: Option<&Summary>, sheet_list: &[(&str, &SheetData)], language: &str, same_cell: SameCell) -> Result<Written> {
    let mut book = Workbook::new();
    let pal = Palette::new(language);
    if let Some(summary) = summary {
        write_summary_sheet(book.add_worksheet(), summary, language, &pal)?;
    }
    let (mut row_count, mut is_cut) = (0usize, false);
    for (name, data) in sheet_list {
        let sheet = book.add_worksheet();
        sheet.set_name(*name).map_err(xlsx_error)?;
        let (rows, cut) = write_action_sheet(sheet, data, language, &pal, same_cell)?;
        row_count += rows;
        is_cut = is_cut || cut;
    }
    Ok(Written { bytes: book.save_to_buffer().map_err(xlsx_error)?, row_count, is_cut })
}
