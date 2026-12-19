//! One row of an action whole (doc/chk_impl_ui.md#a-row-whole): the row of the source and the rows of the
//! target it was held against, every column of each table, each pair of columns judged again as a batch
//! judges it. What backend/dmt/check/check_row.py answers, key for key: the Rust version of the app
//! (rust-check) and the Migration check execution tool (rust-check-exec) answer it so.
//!
//! ```text
//! pair_list_of(spec)                 the pairs of columns of an action: how its rows are found, then every
//!                                    rule as compiled, then the rules left out
//! row_read(spec, table, …, line, …)  the row of the source and the rows of the target now: by the same id,
//!                                    or those the run found (rows found through an index)
//! row_whole(spec, column_by, line, read?, why, note)   the answer: read (judged now), or not (what the
//!                                    line holds, and why the rest cannot be read)
//! row_whole_read(…)                  read through the drivers given, every column a table reads, else the
//!                                    columns the action reads; nothing read, the line and why
//! ```
//!
//! What it answers, and what a pair judged says: check_row.py.

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use crate::action::{BatchEnv, NotJudged, RecordBy, TableSet, TargetIndex, column_judge, key_text_of, record_by_read, row_get_many, shown_value, steps_apply};
use crate::pipeline::{match_drawn, trace_of};
use crate::compile::{ActionSpec, ColumnDef, Identify, IdentifyPair, ReadColumn, column_unreadable_reason};
use dmt_base::value::{Row, is_empty, text_at, text_of};
use dmt_driver::webapi::Driver;
use dmt_driver::{DriverError, Stop};
use dmt_etl::compare::is_lookup_type;
use dmt_etl::filter::filter_eval;

/// why a row cannot be read, as each place says it
pub const WHY_REPORT: &str = "a report read from a file reaches no database: what its run recorded of the row is shown";
pub const WHY_EXAMINED: &str = "a folder examined reaches no database: what its run recorded of the row is shown";
pub const WHY_NOT_IN_READING: &str = "not in its database as read";
const REASON_SOURCE_GONE: &str = "not in the source any more";
const CAUSE_KEY_NOT_MADE: &str = "key-not-made";
const CAUSE_KEY_EMPTY: &str = "key-empty";
const CAUSE_STEP_REFUSED: &str = "step-refused";
const CAUSE_ROW_GONE: &str = "row-gone";

static NULL: Value = Value::Null;

fn object(pair_list: Vec<(&str, Value)>) -> Map<String, Value> {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

fn said_text(value: &Value, key: &str) -> String {
    value.get(key).filter(|one| !one.is_null()).map(text_of).unwrap_or_default()
}

/// python's truth of a value (`if said.get(key):`)
fn is_true(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::Bool(one)) => *one,
        Some(Value::String(one)) => !one.is_empty(),
        Some(Value::Array(one)) => !one.is_empty(),
        Some(Value::Object(one)) => !one.is_empty(),
        Some(Value::Number(one)) => one.as_f64() != Some(0.0),
    }
}

// ---------- the pairs of columns

/// the pairs of columns of an action, in the order they are drawn: how its rows are found (the same id: the
/// primary ids; a key: its columns; an expression: its pairs, in the order they are met), every rule as
/// compiled (its id), the rules left out (l{index})
pub fn pair_list_of(spec: &ActionSpec) -> Vec<Value> {
    let by = spec.identify.by();
    let mut out: Vec<Value> = Vec::new();
    if matches!(spec.identify, Identify::Guid) {
        out.push(json!({ "id": "id", "kind": "identify", "by": by, "source": spec.source.primary_id, "target": spec.target.primary_id }));
    } else {
        for (index, leaf) in spec.identify.pair_list().iter().enumerate() {
            let mut pair = object(vec![("id", json!(format!("k{index}"))), ("kind", json!("identify")), ("by", json!(by)), ("source", json!(leaf.source)), ("target", json!(leaf.target))]);
            if !leaf.step_list.is_empty() {
                pair.insert("isStepped".into(), json!(true));
            }
            out.push(Value::Object(pair));
        }
    }
    for column in &spec.column_list {
        let judge = if column.is_judged { "equal" } else { "ignore" };
        let mut pair = object(vec![
            ("id", json!(column.id)),
            ("kind", json!("compare")),
            ("source", json!(column.source)),
            ("target", json!(column.target)),
            ("compare", json!(if column.compare.is_empty() { "same" } else { column.compare.as_str() })),
            ("judge", json!(judge)),
            ("label", json!(column.label)),
        ]);
        if let Some(lookup) = column.lookup.as_ref().filter(|lookup| !lookup.by.is_empty()) {
            let mut said = object(vec![("by", json!(lookup.by))]);
            if lookup.is_name_checked {
                said.insert("isNameChecked".into(), json!(true));
            }
            pair.insert("lookup".into(), Value::Object(said));
        }
        if column.is_judged && (!column.step_list.is_empty() || !column.target_step_list.is_empty() || !column.match_tree.is_null()) {
            pair.insert("isStepped".into(), json!(true));
        }
        // through steps: the comparisons of its expression, drawn with the values of the row (trace)
        if column.is_judged && column.compare == "pipeline" {
            pair.insert("match".into(), match_drawn(column));
        }
        if !column.reason.is_empty() {
            pair.insert("reason".into(), json!(column.reason));
        }
        out.push(Value::Object(pair));
    }
    for one in &spec.left_out_list {
        let compare = Some(said_text(one, "compare")).filter(|said| !said.is_empty()).unwrap_or_else(|| "same".into());
        out.push(json!({
            "id": format!("l{}", one.get("index").map(text_of).unwrap_or_default()), "kind": "compare",
            "source": one.get("source").cloned().unwrap_or(Value::Null), "target": one.get("target").cloned().unwrap_or(Value::Null),
            "compare": compare, "judge": "left-out", "label": "", "reason": said_text(one, "why"),
        }));
    }
    out
}

/// the column a difference of a rule is said of (column_judge): its target, else its source
fn pair_name(pair: &Value) -> String {
    let target = said_text(pair, "target");
    if target.is_empty() { said_text(pair, "source") } else { target }
}

fn is_compared(pair: &Value) -> bool {
    text_at(pair, "kind") == "compare" && text_at(pair, "judge") == "equal"
}

// ---------- the rows of the target a row was held against

/// the rows of the target a row is read again with: by the same id, the row of its id; through an index,
/// those the run found (its row, or the first rows an ambiguous row found)
pub fn target_id_list_of(spec: &ActionSpec, line: &Value) -> Vec<String> {
    let rid = said_text(line, "id").to_lowercase();
    if !spec.identify.reads_target() {
        let target = said_text(line, "targetId");
        return if rid.is_empty() { Vec::new() } else { vec![if target.is_empty() { rid } else { target.to_lowercase() }] };
    }
    if text_at(line, "outcome") == "ambiguous" {
        let listed: Vec<Value> = match line.get("candidateList").filter(|one| !one.is_null()) {
            Some(list) => list.as_array().map(|list| list.iter().map(|one| one.get("targetId").cloned().unwrap_or(Value::Null)).collect()).unwrap_or_default(),
            None => line.get("targetIdList").and_then(Value::as_array).cloned().unwrap_or_default(),
        };
        return listed.iter().filter(|one| is_true(Some(one))).map(|one| text_of(one).to_lowercase()).collect();
    }
    if is_true(line.get("targetId")) && text_at(line, "outcome") != "missing" { vec![said_text(line, "targetId").to_lowercase()] } else { Vec::new() }
}

/// what row_read answers: the row of the source (None: not there), the rows of the target by id, the records
/// their lookups compared by record refer to
pub struct RowRead {
    pub source: Option<Row>,
    pub target_by: HashMap<String, Row>,
    pub record_by: RecordBy,
}

/// the row of the source and the rows of the target now, with the records their lookups compared by record
/// refer to. A database refusing answers its error
#[allow(clippy::too_many_arguments)]
pub fn row_read(spec: &ActionSpec, table: &TableSet, source: &Driver, target: &Driver, line: &Value, read_source: &[ReadColumn], read_target: &[ReadColumn], stop: &Stop) -> Result<RowRead, DriverError> {
    let rid = said_text(line, "id").to_lowercase();
    let source_row = row_get_many(source, &table.source, std::slice::from_ref(&rid), read_source, stop)?.remove(&rid);
    let id_list = target_id_list_of(spec, line);
    let target_by = if id_list.is_empty() { HashMap::new() } else { row_get_many(target, &table.target, &id_list, read_target, stop)? };
    let record_by = match &source_row {
        Some(row) if !target_by.is_empty() => {
            let index = TargetIndex::None;
            let env = BatchEnv { source, target, table, index: &index, source_page_size: 1, target_page_size: 1, stop, row_max: None };
            let pair_list: Vec<(&Row, &Row)> = target_by.values().map(|target_row| (row, target_row)).collect();
            record_by_read(spec, &env, &pair_list)?
        }
        _ => HashMap::new(),
    };
    Ok(RowRead { source: source_row, target_by, record_by })
}

// ---------- judging

fn not_judged(error: &NotJudged) -> Value {
    let mut out = object(vec![("state", json!("not-judged")), ("reason", json!(error.message))]);
    out.extend(error.detail.clone());
    Value::Object(out)
}

/// a pair of how rows are found, held as a key holds it: the source value through its steps, the two as
/// texts trimmed and without case
fn identify_judge(pair: &Value, leaf: Option<&IdentifyPair>, source_row: &Row, target_row: &Row) -> Value {
    let Some(leaf) = leaf.filter(|_| text_at(pair, "by") != "guid") else { return json!({ "state": "same" }) };
    let raw = source_row.get(&leaf.source).cloned().unwrap_or(Value::Null);
    let value = match steps_apply(raw.clone(), &leaf.step_list, source_row, &leaf.source, "source") {
        Ok(value) => value,
        Err(error) => return not_judged(&error),
    };
    let text = key_text_of(&[&value]);
    let target_value = target_row.get(&leaf.target).unwrap_or(&NULL);
    if text.is_some() && text == key_text_of(&[target_value]) {
        return json!({ "state": "same" });
    }
    let mut out = object(vec![("state", json!("differ")), ("source", shown_value(&raw)), ("target", shown_value(target_value))]);
    if !leaf.step_list.is_empty() {
        out.insert("expected".into(), shown_value(&value));
    }
    Value::Object(out)
}

/// every pair of a row of the source and a row of the target judged, as a batch judges them (column_judge
/// for each rule compared, each on its own: a refusal of one says nothing of the others)
pub fn pair_judge(spec: &ActionSpec, pair_list: &[Value], source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Map<String, Value> {
    let mut out = Map::new();
    let leaf_list = spec.identify.pair_list();
    for pair in pair_list {
        let id = text_at(pair, "id").to_string();
        if text_at(pair, "kind") == "identify" {
            let index: usize = id.strip_prefix('k').and_then(|one| one.parse().ok()).unwrap_or(0);
            out.insert(id, identify_judge(pair, leaf_list.get(index), source_row, target_row));
            continue;
        }
        if text_at(pair, "judge") != "equal" {
            continue;
        }
        let Some(column) = spec.column_list.iter().find(|column| column.id == id) else { continue };
        let mut judged = match column_judge(column, source_row, target_row, record_by) {
            Err(error) => not_judged(&error),
            Ok(Some(found)) => {
                let mut said = object(vec![("state", json!("differ"))]);
                for (key, value) in found.as_object().cloned().unwrap_or_default() {
                    if key != "column" {
                        said.insert(key, value);
                    }
                }
                Value::Object(said)
            }
            Ok(None) => json!({ "state": "same" }),
        };
        // every value on its way, for a column compared through steps: how the pair was judged, drawn
        if pair.get("match").is_some() {
            judged["trace"] = trace_of(column, source_row, target_row, record_by);
        }
        out.insert(id, judged);
    }
    out
}

/// what a row would be by its pairs judged: not judged at the first rule that could not be (as row_judge stops
/// there), else different, else the same
fn outcome_of_judge(pair_list: &[Value], judge_by: &Map<String, Value>) -> Map<String, Value> {
    let compared: Vec<&Value> = pair_list.iter().filter(|pair| is_compared(pair)).collect();
    for pair in &compared {
        let said = judge_by.get(text_at(pair, "id")).unwrap_or(&NULL);
        if text_at(said, "state") == "not-judged" {
            // as a batch says it: the column the refusal says (a step of the source: its source column)
            let column = Some(said_text(said, "column")).filter(|one| !one.is_empty()).unwrap_or_else(|| pair_name(pair));
            let mut out = object(vec![("outcome", json!("failed")), ("reason", json!(format!("{column}: {}", said_text(said, "reason"))))]);
            for (key, value) in said.as_object().cloned().unwrap_or_default() {
                if key != "state" && key != "reason" && key != "trace" {
                    out.insert(key, value);
                }
            }
            out.insert("column".into(), json!(column));
            return out;
        }
    }
    if compared.iter().any(|pair| text_at(judge_by.get(text_at(pair, "id")).unwrap_or(&NULL), "state") == "differ") {
        return object(vec![("outcome", json!("different"))]);
    }
    object(vec![("outcome", json!("same"))])
}

/// the key of a row of the source made again (rows found through an index): None when it is made, else the row
/// not judged ({ outcome: failed, cause, … }) and its pairs said on the row of the source
fn source_key_judge(spec: &ActionSpec, pair_list: &[Value], source_row: &Row) -> Option<(Map<String, Value>, Map<String, Value>)> {
    if !spec.identify.reads_target() {
        return None;
    }
    let leaf_list = spec.identify.pair_list();
    let identify: Vec<&Value> = pair_list.iter().filter(|pair| text_at(pair, "kind") == "identify").collect();
    let mut judge_by = Map::new();
    let mut value_list: Vec<Value> = Vec::new();
    for (pair, leaf) in identify.iter().zip(leaf_list) {
        match steps_apply(source_row.get(&leaf.source).cloned().unwrap_or(Value::Null), &leaf.step_list, source_row, &leaf.source, "source") {
            Ok(value) => value_list.push(value),
            Err(error) => {
                let detail: Map<String, Value> = error.detail.iter().filter(|(key, _)| key.as_str() != "side").map(|(key, value)| (key.clone(), value.clone())).collect();
                let mut said = object(vec![("state", json!("not-judged")), ("reason", json!(error.message))]);
                said.extend(detail.clone());
                said.insert("cause".into(), json!(CAUSE_KEY_NOT_MADE));
                judge_by.insert(text_at(pair, "id").to_string(), Value::Object(said));
                let mut out = object(vec![("outcome", json!("failed")), ("reason", json!(format!("its key could not be made: {}", error.message)))]);
                out.extend(detail);
                out.insert("cause".into(), json!(CAUSE_KEY_NOT_MADE));
                return Some((out, judge_by));
            }
        }
    }
    let text_list: Vec<Option<String>> = value_list.iter().map(|value| key_text_of(&[value])).collect();
    // as identify_by_key and identify_by_expression say a key empty: of a key, any part; of an expression, every one
    let column_list: Option<Vec<String>> = match &spec.identify {
        Identify::Key(_) if text_list.iter().any(Option::is_none) => Some(leaf_list.iter().zip(&value_list).filter(|(_, value)| is_empty(value)).map(|(leaf, _)| leaf.source.clone()).collect()),
        Identify::Expression { .. } if text_list.iter().all(Option::is_none) => {
            let mut out: Vec<String> = Vec::new();
            for leaf in leaf_list {
                if !out.contains(&leaf.source) {
                    out.push(leaf.source.clone());
                }
            }
            Some(out)
        }
        _ => None,
    };
    let column_list = column_list?;
    let reason = format!("its key is empty: {}", column_list.join(", "));
    for (pair, text) in identify.iter().zip(&text_list) {
        if text.is_none() {
            judge_by.insert(text_at(pair, "id").to_string(), json!({ "state": "not-judged", "reason": reason, "cause": CAUSE_KEY_EMPTY }));
        }
    }
    Some((object(vec![("outcome", json!("failed")), ("reason", json!(reason)), ("cause", json!(CAUSE_KEY_EMPTY)), ("columnList", json!(column_list))]), judge_by))
}

// ---------- what the line holds alone

/// the pairs of a row of the target as the line recorded them: what differs, the rest of what was compared the
/// same (a row judged whole); not judged, the rule that refused and nothing of the others
fn recorded_judge(spec: &ActionSpec, pair_list: &[Value], said: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    let outcome = text_at(said, "outcome");
    if outcome == "missing" {
        return out;
    }
    for pair in pair_list.iter().filter(|pair| text_at(pair, "kind") == "identify") {
        out.insert(text_at(pair, "id").to_string(), json!({ "state": if matches!(spec.identify, Identify::Expression { .. }) { "unknown" } else { "same" } }));
    }
    let compared: Vec<&Value> = pair_list.iter().filter(|pair| is_compared(pair)).collect();
    if outcome == "same" || outcome == "different" {
        let diff_list = said.get("diff").and_then(Value::as_array).cloned().unwrap_or_default();
        for pair in &compared {
            let name = pair_name(pair);
            let judged = match diff_list.iter().find(|one| said_text(one, "rule") == text_at(pair, "id")).or_else(|| diff_list.iter().find(|one| said_text(one, "rule").is_empty() && said_text(one, "column") == name)) {
                Some(found) => {
                    let mut out = object(vec![("state", json!("differ"))]);
                    for (key, value) in found.as_object().cloned().unwrap_or_default() {
                        if key != "column" && key != "rule" {
                            out.insert(key, value);
                        }
                    }
                    Value::Object(out)
                }
                None => json!({ "state": "same" }),
            };
            out.insert(text_at(pair, "id").to_string(), judged);
        }
    } else if outcome == "failed" {
        for pair in &compared {
            out.insert(text_at(pair, "id").to_string(), json!({ "state": "unknown" }));
        }
        let cause = text_at(said, "cause");
        if cause == CAUSE_STEP_REFUSED || cause == "record-not-found" {
            // the column a refusal says: the target, else the source of its rule; a step of a side, that side's column
            let column = said_text(said, "column");
            let side = Some(said_text(said, "side")).filter(|one| !one.is_empty()).unwrap_or_else(|| "source".into());
            let found = compared.iter().find(|pair| pair_name(pair) == column).or_else(|| compared.iter().find(|pair| said_text(pair, &side) == column));
            if let Some(pair) = found {
                let mut judged = object(vec![("state", json!("not-judged")), ("reason", json!(said_text(said, "reason")))]);
                for key in ["cause", "column", "side", "value", "step", "record", "table"] {
                    if let Some(value) = said.get(key) {
                        judged.insert(key.into(), value.clone());
                    }
                }
                out.insert(text_at(pair, "id").to_string(), Value::Object(judged));
            }
        }
    }
    out
}

/// the pairs of the key of a row of the source a line says could not be made, or were empty
fn recorded_source_judge(pair_list: &[Value], line: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    if text_at(line, "outcome") != "failed" {
        return out;
    }
    let identify: Vec<&Value> = pair_list.iter().filter(|pair| text_at(pair, "kind") == "identify").collect();
    let reason = said_text(line, "reason");
    match text_at(line, "cause") {
        CAUSE_KEY_NOT_MADE => {
            let column = said_text(line, "column");
            if let Some(pair) = identify.iter().find(|pair| said_text(pair, "source") == column) {
                let mut judged = object(vec![("state", json!("not-judged")), ("reason", json!(reason)), ("cause", json!(CAUSE_KEY_NOT_MADE))]);
                for key in ["column", "value", "step"] {
                    if let Some(value) = line.get(key) {
                        judged.insert(key.into(), value.clone());
                    }
                }
                out.insert(text_at(pair, "id").to_string(), Value::Object(judged));
            }
        }
        CAUSE_KEY_EMPTY => {
            let empty: Vec<String> = line.get("columnList").and_then(Value::as_array).map(|list| list.iter().map(text_of).collect()).unwrap_or_default();
            for pair in identify {
                if empty.contains(&said_text(pair, "source")) {
                    out.insert(text_at(pair, "id").to_string(), json!({ "state": "not-judged", "reason": reason, "cause": CAUSE_KEY_EMPTY }));
                }
            }
        }
        _ => {}
    }
    out
}

fn value_by_of(primary_id: &str, rid: &str, more: Option<&Value>) -> Value {
    let mut out = Map::new();
    out.insert(primary_id.to_string(), json!(rid));
    if let Some(Value::Object(more)) = more {
        out.extend(more.clone());
    }
    Value::Object(out)
}

/// what a row of the target says of itself, as a line or a candidate keeps it
fn target_said(said: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    for key in ["reason", "cause"] {
        if is_true(said.get(key)) {
            out.insert(key.into(), said[key].clone());
        }
    }
    if is_true(said.get("isFilteredTarget")) {
        out.insert("isFilteredTarget".into(), json!(true));
    }
    out
}

fn diff_name_list(judge_by: &Map<String, Value>, pair_list: &[Value]) -> Vec<String> {
    let mut out: Vec<String> = pair_list.iter().filter(|pair| text_at(pair, "kind") == "compare" && text_at(judge_by.get(text_at(pair, "id")).unwrap_or(&NULL), "state") == "differ").map(pair_name).collect();
    out.sort();
    out
}

fn line_diff_list(said: &Value) -> Vec<String> {
    let mut out: Vec<String> = said.get("diff").and_then(Value::as_array).map(|list| list.iter().map(|one| one.get("column").map(text_of).unwrap_or_else(|| "None".into())).collect()).unwrap_or_default();
    out.sort();
    out
}

/// whether a row judges otherwise now than its line says: another outcome, other columns differing, another
/// cause of not being judged
fn is_otherwise(now: &Map<String, Value>, before: &Value, now_diff: &[String], before_diff: &[String]) -> bool {
    let outcome = now.get("outcome").unwrap_or(&NULL);
    if outcome != before.get("outcome").unwrap_or(&NULL) {
        return true;
    }
    match outcome.as_str() {
        Some("different") => now_diff != before_diff,
        Some("failed") => now.get("cause").unwrap_or(&NULL) != before.get("cause").unwrap_or(&NULL),
        _ => false,
    }
}

// ---------- the answer

/// what a row is now, of a row of the target judged: its outcome and what it says, without its rows
fn now_of(one: &Map<String, Value>) -> Map<String, Value> {
    one.iter().filter(|(key, _)| !["id", "valueBy", "judgeBy", "isFilteredTarget"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect()
}

/// one row of an action whole: read (read: what row_read answered, judged now), or as the line holds it (why:
/// what keeps the rest from being read). column_by: the columns of the source table, of the target table
pub fn row_whole(spec: &ActionSpec, column_by: &[Vec<Value>; 2], line: &Value, read: Option<&RowRead>, why: &str, note: &str) -> Value {
    let by = spec.identify.by();
    let is_indexed = spec.identify.reads_target();
    let pair_list = pair_list_of(spec);
    let rid = said_text(line, "id").to_lowercase();
    let outcome = text_at(line, "outcome").to_string();
    let side = |table: &crate::compile::TableDef, column_list: &Vec<Value>| json!({ "table": table.logical, "tableName": table.label(), "primaryId": table.primary_id, "columnList": column_list });
    let mut out = object(vec![
        ("action", json!({ "id": spec.id, "name": spec.name })),
        ("by", json!(by)),
        ("isIndexed", json!(is_indexed)),
        ("source", side(&spec.source, &column_by[0])),
        ("target", side(&spec.target, &column_by[1])),
        ("pairList", json!(pair_list)),
        ("row", line.clone()),
        ("isRead", json!(read.is_some())),
    ]);
    if outcome == "ambiguous" {
        let count = line.get("targetCount").filter(|one| is_true(Some(one))).cloned().unwrap_or_else(|| json!(line.get("targetIdList").and_then(Value::as_array).map(Vec::len).unwrap_or(0)));
        out.insert("targetCount".into(), count);
    }
    // what the line says of each row of the target: the row, or each row an ambiguous row found
    let mut said_by: HashMap<String, Value> = HashMap::new();
    if outcome == "ambiguous" {
        let listed: Vec<Value> = match line.get("candidateList").filter(|one| !one.is_null()) {
            Some(list) => list.as_array().cloned().unwrap_or_default(),
            None => line.get("targetIdList").and_then(Value::as_array).map(|list| list.iter().map(|id| json!({ "targetId": id })).collect()).unwrap_or_default(),
        };
        for one in listed {
            if is_true(one.get("targetId")) {
                said_by.insert(said_text(&one, "targetId").to_lowercase(), one);
            }
        }
    } else if outcome == "different" || outcome == "same" || (outcome == "failed" && is_true(line.get("targetId"))) {
        let target = said_text(line, "targetId");
        said_by.insert(if target.is_empty() { rid.clone() } else { target.to_lowercase() }, line.clone());
    }
    let id_list = target_id_list_of(spec, line);
    let Some(read) = read else {
        out.insert("readWhy".into(), json!(why));
        let mut source_row = object(vec![("id", json!(rid)), ("valueBy", value_by_of(&spec.source.primary_id, &rid, line.get("keyValue"))), ("judgeBy", Value::Object(recorded_source_judge(&pair_list, line)))]);
        if text_at(line, "cause") == CAUSE_ROW_GONE {
            source_row.insert("isGone".into(), json!(true));
        }
        out.insert("sourceRow".into(), Value::Object(source_row));
        let mut target_list: Vec<Value> = Vec::new();
        for tid in &id_list {
            let Some(said) = said_by.get(tid) else { continue };
            let mut one = object(vec![("id", json!(tid)), ("valueBy", value_by_of(&spec.target.primary_id, tid, None)), ("judgeBy", Value::Object(recorded_judge(spec, &pair_list, said)))]);
            if is_true(said.get("outcome")) {
                one.insert("outcome".into(), said["outcome"].clone());
            }
            one.extend(target_said(said));
            if text_at(said, "outcome") == "missing" {
                one.insert("isGone".into(), json!(true));
            }
            target_list.push(Value::Object(one));
        }
        out.insert("targetList".into(), json!(target_list));
        out.insert("now".into(), Value::Null);
        out.insert("isChanged".into(), json!(false));
        return Value::Object(out);
    };
    if !note.is_empty() {
        out.insert("readNote".into(), json!(note));
    }
    let mut now: Option<Map<String, Value>> = None;
    let mut source_judge = Map::new();
    match &read.source {
        None => now = Some(object(vec![("outcome", json!("failed")), ("reason", json!(REASON_SOURCE_GONE)), ("cause", json!(CAUSE_ROW_GONE))])),
        Some(source_row) => {
            if !filter_eval(&spec.filter, source_row, &spec.filter_type_by).unwrap_or(true) {
                now = Some(object(vec![("outcome", json!("filtered"))]));
            }
            if let Some((failed, judge_by)) = source_key_judge(spec, &pair_list, source_row) {
                source_judge = judge_by;
                now = now.or(Some(failed));
            }
        }
    }
    let mut source_out = object(vec![
        ("id", json!(rid)),
        ("valueBy", read.source.as_ref().map(|row| Value::Object(row.clone())).unwrap_or_else(|| value_by_of(&spec.source.primary_id, &rid, None))),
        ("judgeBy", Value::Object(source_judge)),
    ]);
    if read.source.is_none() {
        source_out.insert("isGone".into(), json!(true));
    }
    out.insert("sourceRow".into(), Value::Object(source_out));
    let mut target_list: Vec<Map<String, Value>> = Vec::new();
    for tid in &id_list {
        let target_row = read.target_by.get(tid);
        let said = said_by.get(tid);
        // by the same id: no row of the target has it (now missing)
        if target_row.is_none() && !is_indexed {
            continue;
        }
        let mut one = match (target_row, &read.source) {
            (None, _) => object(vec![("id", json!(tid)), ("valueBy", value_by_of(&spec.target.primary_id, tid, None)), ("judgeBy", json!({})), ("outcome", json!("missing")), ("isGone", json!(true))]),
            (Some(target_row), None) => object(vec![("id", json!(tid)), ("valueBy", Value::Object(target_row.clone())), ("judgeBy", json!({}))]),
            (Some(target_row), Some(source_row)) => {
                let judge_by = pair_judge(spec, &pair_list, source_row, target_row, &read.record_by);
                let mut one = object(vec![("id", json!(tid)), ("valueBy", Value::Object(target_row.clone()))]);
                one.extend(outcome_of_judge(&pair_list, &judge_by));
                one.insert("judgeBy".into(), Value::Object(judge_by));
                if !filter_eval(&spec.target_filter, target_row, &spec.target_filter_type_by).unwrap_or(true) {
                    one.insert("isFilteredTarget".into(), json!(true));
                }
                one
            }
        };
        if outcome == "ambiguous" {
            if let Some(said) = said.filter(|said| is_true(said.get("outcome"))) {
                one.insert("outcomeBefore".into(), said["outcome"].clone());
                if read.source.is_some() && is_true(one.get("outcome")) {
                    let now_diff = diff_name_list(one.get("judgeBy").and_then(Value::as_object).unwrap_or(&Map::new()), &pair_list);
                    let changed = is_otherwise(&one, said, &now_diff, &line_diff_list(said));
                    one.insert("isChanged".into(), json!(changed));
                }
            }
        }
        target_list.push(one);
    }
    if now.is_none() {
        if !is_indexed {
            now = Some(match target_list.first() {
                None => object(vec![("outcome", json!("missing"))]),
                Some(one) if is_true(one.get("isGone")) => object(vec![("outcome", json!("missing"))]),
                Some(one) if is_true(one.get("isFilteredTarget")) => object(vec![("outcome", json!("filtered-target"))]),
                Some(one) => now_of(one),
            });
        } else if outcome == "ambiguous" {
            now = Some(object(vec![("outcome", json!("ambiguous"))]));
        } else if target_list.len() == 1 && !is_true(target_list[0].get("isGone")) {
            let one = &target_list[0];
            now = Some(if is_true(one.get("isFilteredTarget")) { object(vec![("outcome", json!("filtered-target"))]) } else { now_of(one) });
        }
    }
    let is_changed = match &now {
        None => false,
        Some(now) if outcome == "ambiguous" && now.get("outcome") == Some(&json!("ambiguous")) => target_list.iter().any(|one| is_true(one.get("isChanged"))),
        Some(now) => {
            let now_diff = if now.get("outcome") == Some(&json!("different")) && !target_list.is_empty() {
                diff_name_list(target_list[0].get("judgeBy").and_then(Value::as_object).unwrap_or(&Map::new()), &pair_list)
            } else {
                Vec::new()
            };
            is_otherwise(now, line, &now_diff, &line_diff_list(line))
        }
    };
    out.insert("targetList".into(), json!(target_list));
    out.insert("now".into(), now.map(Value::Object).unwrap_or(Value::Null));
    out.insert("isChanged".into(), json!(is_changed));
    Value::Object(out)
}

// ---------- the columns of each table

/// the columns of a table as the plan describes it (its columns as JSON: { logical, name, type,
/// isValidForRead? }), each { logical, name, type, readWhy? }: why it is not read (what no row answers, with
/// what its database as read says is not valid for read; a column its database as read does not hold). Its
/// primary id first, when the plan does not say it
pub fn column_list_of(column_list: &[Value], primary_id: &str, read_table: Option<&Value>) -> Vec<Value> {
    let read_by: HashMap<String, &Value> = read_table.map(|table| table.get("columnList").and_then(Value::as_array).map(|list| list.iter().map(|one| (said_text(one, "logical"), one)).collect()).unwrap_or_default()).unwrap_or_default();
    let mut out: Vec<Value> = Vec::new();
    for column in column_list {
        let logical = said_text(column, "logical");
        if logical.is_empty() {
            continue;
        }
        let found = read_by.get(&logical);
        let is_valid = column.get("isValidForRead") != Some(&Value::Bool(false)) && found.is_none_or(|one| one.get("isValidForRead") != Some(&Value::Bool(false)));
        let def = ColumnDef { logical: logical.clone(), name: said_text(column, "name"), kind: said_text(column, "type"), choice: String::new(), target_list: Vec::new(), is_valid_for_read: is_valid };
        let why = Some(column_unreadable_reason(Some(&def)).to_string()).filter(|why| !why.is_empty()).unwrap_or_else(|| if read_table.is_some() && found.is_none() { WHY_NOT_IN_READING.into() } else { String::new() });
        let name = Some(said_text(column, "name")).filter(|name| !name.is_empty()).unwrap_or_else(|| logical.clone());
        let mut one = object(vec![("logical", json!(logical)), ("name", json!(name)), ("type", json!(said_text(column, "type")))]);
        if !why.is_empty() {
            one.insert("readWhy".into(), json!(why));
        }
        out.push(Value::Object(one));
    }
    if !primary_id.is_empty() && !out.iter().any(|one| text_at(one, "logical") == primary_id) {
        out.insert(0, json!({ "logical": primary_id, "name": primary_id, "type": "Uniqueidentifier" }));
    }
    out
}

/// the columns read of a side: every column that can be read (its primary id is read with every row), a lookup as
/// a lookup, its primary name where a rule of the action wants it; and whatever the action reads, as its runs
/// read it (a column said not to be read since it was frozen is read as a batch would read it: a database
/// refusing it is said)
pub fn read_list_of(column_list: &[Value], spec_read: &[ReadColumn], primary_id: &str) -> Vec<ReadColumn> {
    let mut out: Vec<ReadColumn> = Vec::new();
    for column in column_list {
        let logical = said_text(column, "logical");
        let wanted = spec_read.iter().find(|one| one.logical == logical);
        if (is_true(column.get("readWhy")) && wanted.is_none()) || logical == primary_id {
            continue;
        }
        let is_lookup = is_lookup_type(text_at(column, "type")) || wanted.is_some_and(|one| one.is_lookup);
        out.push(ReadColumn { logical, is_lookup, is_name_wanted: wanted.is_some_and(|one| one.is_name_wanted) && is_lookup });
    }
    // what the action reads and the table does not say (a plan of tables by name): read as the action reads it
    for one in spec_read {
        if !out.iter().any(|read| read.logical == one.logical) && one.logical != primary_id {
            out.push(one.clone());
        }
    }
    out
}

/// one row of an action whole, read now through the drivers opened (open_side(side), "source" or "target"):
/// every column a table reads, else (a database refusing so wide a read) the columns the action reads, said
/// so; nothing read, the line alone and why. Never an error for what a database does
pub fn row_whole_read(spec: &ActionSpec, table: &TableSet, column_by: &[Vec<Value>; 2], line: &Value, open_side: &dyn Fn(&str) -> Result<Driver, String>, stop: &Stop) -> Value {
    let mut driver_list: Vec<Driver> = Vec::new();
    for side in ["source", "target"] {
        match open_side(side) {
            Ok(driver) => driver_list.push(driver),
            Err(error) => return row_whole(spec, column_by, line, None, &format!("the {side} database cannot be reached now: {error}"), ""),
        }
    }
    row_whole_read_by(spec, table, column_by, line, &driver_list[0], &driver_list[1], stop)
}

/// row_whole_read through the drivers of the two databases, opened already
pub fn row_whole_read_by(spec: &ActionSpec, table: &TableSet, column_by: &[Vec<Value>; 2], line: &Value, source: &Driver, target: &Driver, stop: &Stop) -> Value {
    let full = [read_list_of(&column_by[0], &spec.read_source, &spec.source.primary_id), read_list_of(&column_by[1], &spec.read_target, &spec.target.primary_id)];
    let first = match row_read(spec, table, source, target, line, &full[0], &full[1], stop) {
        Ok(read) => return row_whole(spec, column_by, line, Some(&read), "", ""),
        // a database not reached (asked again already) is not asked once more; one refusing the read, more narrowly
        Err(error) if error.is_transient => return row_whole(spec, column_by, line, None, &format!("the row could not be read now: {}", error.message), ""),
        Err(error) => error.message,
    };
    match row_read(spec, table, source, target, line, &spec.read_source, &spec.read_target, stop) {
        Ok(read) => row_whole(spec, column_by, line, Some(&read), "", &format!("only the columns the action reads could be read now: {first}")),
        Err(error) => row_whole(spec, column_by, line, None, &format!("the row could not be read now: {}", error.message), ""),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::compile::{ColumnRule, TableDef};

    fn rule(id: &str, source: &str, target: Option<&str>, compare: &str, is_judged: bool, label: &str) -> ColumnRule {
        ColumnRule {
            id: id.into(), source: Some(source.into()), target: target.map(str::to_string), source_name: String::new(), target_name: String::new(), compare: compare.into(), is_judged,
            step_list: if is_judged { Vec::new() } else { vec![json!({ "op": "abandon" })] }, target_step_list: Vec::new(), kind: String::new(), match_tree: Value::Null,
            record_read: Vec::new(),
            lookup: None, label: label.into(), reason: String::new(),
        }
    }

    /// the case of backend/tests/test_check_row.py TestRowWholeShape
    fn spec() -> ActionSpec {
        let table = |logical: &str, name: &str, primary: &str| TableDef::of_value(&json!({ "logical": logical, "name": name, "primaryId": primary }));
        ActionSpec {
            order: 1, id: "a1".into(), name: "Leases".into(), kind: "row-compare".into(), hash: String::new(),
            source: table("new_lease", "賃貸契約", "new_leaseid"), target: table("new_contract", "契約", "new_contractid"),
            row_set: None, filter: Value::Null, filter_text: String::new(), filter_type_by: HashMap::new(), target_filter: Value::Null, target_filter_text: String::new(), target_filter_type_by: HashMap::new(),
            identify: Identify::Key(vec![IdentifyPair { source: "new_number".into(), target: "new_contractnumber".into(), step_list: Vec::new(), is_source_lookup: false, is_target_lookup: false }]),
            identify_said: json!({ "by": "key" }),
            column_list: vec![rule("c0", "new_rent", Some("new_rent"), "same", true, "the same value"), rule("c1", "new_memo", None, "ignore", false, "not compared")],
            read_source: vec![ReadColumn { logical: "new_number".into(), is_lookup: false, is_name_wanted: false }, ReadColumn { logical: "new_rent".into(), is_lookup: false, is_name_wanted: false }],
            read_target: Vec::new(),
            left_out_list: vec![json!({ "index": 2, "source": "new_gone", "target": "new_gone", "compare": "same", "why": "the source table has no column new_gone" })],
            batch_size: 1000, note: String::new(),
        }
    }

    #[test]
    fn the_pairs_of_an_action() {
        assert_eq!(json!(pair_list_of(&spec())), json!([
            { "id": "k0", "kind": "identify", "by": "key", "source": "new_number", "target": "new_contractnumber" },
            { "id": "c0", "kind": "compare", "source": "new_rent", "target": "new_rent", "compare": "same", "judge": "equal", "label": "the same value" },
            { "id": "c1", "kind": "compare", "source": "new_memo", "target": null, "compare": "ignore", "judge": "ignore", "label": "not compared" },
            { "id": "l2", "kind": "compare", "source": "new_gone", "target": "new_gone", "compare": "same", "judge": "left-out", "label": "", "reason": "the source table has no column new_gone" },
        ]));
    }

    #[test]
    fn the_columns_of_a_table_and_what_is_read() {
        let column_list = column_list_of(
            &[json!({ "logical": "new_rent", "name": "賃料", "type": "Money" }), json!({ "logical": "to", "type": "PartyList" }), json!({ "logical": "new_owner", "type": "Lookup" }), json!({ "logical": "new_old", "type": "String" })],
            "new_leaseid",
            Some(&json!({ "columnList": [{ "logical": "new_rent" }, { "logical": "to" }, { "logical": "new_owner" }] })),
        );
        let said: Vec<(String, String)> = column_list.iter().map(|one| (said_text(one, "logical"), said_text(one, "readWhy").chars().take(12).collect())).collect();
        assert_eq!(said, [("new_leaseid", ""), ("new_rent", ""), ("to", "a party list"), ("new_owner", ""), ("new_old", "not in its d")].map(|(a, b)| (a.to_string(), b.to_string())));
        let read: Vec<(String, bool)> = read_list_of(&column_list, &[ReadColumn { logical: "new_number".into(), is_lookup: false, is_name_wanted: false }], "new_leaseid").into_iter().map(|one| (one.logical, one.is_lookup)).collect();
        assert_eq!(read, [("new_rent".to_string(), false), ("new_owner".to_string(), true), ("new_number".to_string(), false)]);
    }

    #[test]
    fn a_line_alone() {
        let column_by: [Vec<Value>; 2] = [Vec::new(), Vec::new()];
        let line = json!({ "id": "S1", "outcome": "ambiguous", "key": "c-3", "targetIdList": ["t3", "t4"], "targetCount": 3, "keyValue": { "new_number": "C-3" },
            "candidateList": [{ "targetId": "t3", "outcome": "same" }, { "targetId": "t4", "outcome": "different", "diff": [{ "column": "new_rent", "source": 1, "target": 2 }], "isFilteredTarget": true }] });
        let got = row_whole(&spec(), &column_by, &line, None, "nothing reached", "");
        assert_eq!((&got["isRead"], &got["readWhy"], &got["targetCount"], &got["sourceRow"]["valueBy"]), (&json!(false), &json!("nothing reached"), &json!(3), &json!({ "new_leaseid": "s1", "new_number": "C-3" })));
        assert_eq!(got["targetList"], json!([
            { "id": "t3", "valueBy": { "new_contractid": "t3" }, "judgeBy": { "k0": { "state": "same" }, "c0": { "state": "same" } }, "outcome": "same" },
            { "id": "t4", "valueBy": { "new_contractid": "t4" }, "judgeBy": { "k0": { "state": "same" }, "c0": { "state": "differ", "source": 1, "target": 2 } }, "outcome": "different", "isFilteredTarget": true },
        ]));
        let refused = row_whole(&spec(), &column_by, &json!({ "id": "s5", "outcome": "failed", "cause": "step-refused", "reason": "new_rent: too long", "column": "new_rent", "side": "source", "value": "x", "step": { "index": 0, "op": "check-length" }, "targetId": "t5" }), None, "-", "");
        assert_eq!(refused["targetList"][0]["judgeBy"]["c0"], json!({ "state": "not-judged", "reason": "new_rent: too long", "cause": "step-refused", "column": "new_rent", "side": "source", "value": "x", "step": { "index": 0, "op": "check-length" } }));
        let empty = row_whole(&spec(), &column_by, &json!({ "id": "s4", "outcome": "failed", "cause": "key-empty", "reason": "its key is empty: new_number", "columnList": ["new_number"] }), None, "-", "");
        assert_eq!((&empty["sourceRow"]["judgeBy"], &empty["targetList"]), (&json!({ "k0": { "state": "not-judged", "reason": "its key is empty: new_number", "cause": "key-empty" } }), &json!([])));
    }

    #[test]
    fn rows_read_are_judged_now() {
        let row = |pair: Value| pair.as_object().cloned().unwrap();
        let read = RowRead {
            source: Some(row(json!({ "new_leaseid": "s1", "new_number": "C-1", "new_rent": 80000 }))),
            target_by: HashMap::from([("t1".to_string(), row(json!({ "new_contractid": "t1", "new_contractnumber": " c-1 ", "new_rent": 88000 })))]),
            record_by: HashMap::new(),
        };
        let line = json!({ "id": "s1", "outcome": "same", "targetId": "t1" });
        let got = row_whole(&spec(), &[Vec::new(), Vec::new()], &line, Some(&read), "", "");
        // the key held as a key holds it (trimmed, without case); the rule judged now
        assert_eq!(got["targetList"][0]["judgeBy"], json!({ "k0": { "state": "same" }, "c0": { "state": "differ", "source": 80000, "target": 88000 } }));
        assert_eq!((&got["now"], &got["isChanged"]), (&json!({ "outcome": "different" }), &json!(true)));
        // the source has it no more
        let gone = row_whole(&spec(), &[Vec::new(), Vec::new()], &line, Some(&RowRead { source: None, target_by: HashMap::new(), record_by: HashMap::new() }), "", "");
        assert_eq!((&gone["now"]["cause"], &gone["sourceRow"]["isGone"], &gone["targetList"][0]["isGone"]), (&json!("row-gone"), &json!(true), &json!(true)));
    }
}
