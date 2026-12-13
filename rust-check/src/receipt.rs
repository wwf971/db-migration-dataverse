//! What an action of a check execution did, as data (doc/chk_impl_action.md#the-receipt), built from what its
//! batches left as python builds it (`dmt/check/check_action.py` receipt_build, `check_exec.py`
//! outcome_list_of): what it was asked, its batches each with its state and counts, the counts summed, how
//! many rows differ in each column, the first rows of each outcome that is a problem. And the rows of the
//! outcomes, listed.

use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};

use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::fileio::json_read;
use dmt_core::run::journal::jsonl_iter;

use crate::spec::KIND_ROW_COMPARE;

pub const RECEIPT_FORMAT: &str = "dmt.check-receipt/1";
/// what became of a source row
pub const OUTCOME_LIST: [&str; 5] = ["same", "different", "missing", "ambiguous", "failed"];
/// the outcomes that make a check not clean
pub const OUTCOME_PROBLEM_LIST: [&str; 4] = ["different", "missing", "ambiguous", "failed"];
pub const COUNT_KEY_LIST: [&str; 9] = ["read", "filtered", "filteredTarget", "checked", "same", "different", "missing", "ambiguous", "failed"];
/// the order the rows of several outcomes are listed in: what differs first, then what is missing,
/// ambiguous, not judged, the same
const ROW_ORDER: [&str; 5] = ["different", "missing", "ambiguous", "failed", "same"];

pub fn count_empty() -> Value {
    Value::Object(COUNT_KEY_LIST.iter().map(|key| (key.to_string(), json!(0))).collect())
}

/// the numbers of more added to those of total, key by key (a key total lacks comes after its own)
pub fn count_add(total: &mut Value, more: Option<&Value>) {
    let Some(more) = more.and_then(Value::as_object) else { return };
    if !total.is_object() {
        *total = json!({});
    }
    for (key, value) in more {
        if !value.is_number() {
            continue;
        }
        let before = total.get(key).cloned().unwrap_or(json!(0));
        total[key.as_str()] = match (before.as_i64(), value.as_i64()) {
            (Some(one), Some(two)) => json!(one + two),
            _ => json!(before.as_f64().unwrap_or(0.0) + value.as_f64().unwrap_or(0.0)),
        };
    }
}

fn number_at(map: &Value, key: &str) -> i64 {
    map.get(key).and_then(Value::as_i64).unwrap_or(0)
}

/// what the counts of an action mean: clean or not, in a sentence (receipt: { state, count } at least)
pub fn receipt_finish(kind: &str, receipt: &mut Value) {
    let is_done = text_at(receipt, "state") == "done";
    let count = receipt.get("count").cloned().unwrap_or_else(|| json!({}));
    if kind == KIND_ROW_COMPARE {
        let problem: i64 = OUTCOME_PROBLEM_LIST.iter().map(|key| number_at(&count, key)).sum();
        receipt["isClean"] = json!(is_done && problem == 0);
        let part: Vec<String> = OUTCOME_LIST.iter().filter(|key| number_at(&count, key) != 0).map(|key| format!("{} {key}", number_at(&count, key))).collect();
        receipt["summary"] = json!(if is_done { format!("{} rows checked: {}", number_at(&count, "checked"), if part.is_empty() { "none".to_string() } else { part.join(", ") }) } else { String::new() });
    } else {
        let (source, target) = (number_at(&count, "sourceCount"), number_at(&count, "targetCount"));
        receipt["isClean"] = json!(is_done && source == target);
        let tail = if source == target { String::new() } else { format!(": {} {} in the target", (source - target).abs(), if target < source { "fewer" } else { "more" }) };
        receipt["summary"] = json!(if is_done { format!("{source} rows in the source, {target} in the target{tail}") } else { String::new() });
    }
}

pub fn side_said(side: &Value) -> Value {
    let table = side.get("table").cloned().unwrap_or(Value::Null);
    let logical = text_at(&table, "logical");
    json!({ "param": side.get("param"), "database": side.get("database"), "databaseName": side.get("databaseName"), "table": logical,
            "tableName": Some(text_at(&table, "name")).filter(|one| !one.is_empty()).unwrap_or(logical) })
}

fn row_set_count(row_set: &Value) -> usize {
    match row_set.get("count") {
        Some(count) if !count.is_null() => count.as_u64().unwrap_or(0) as usize,
        _ => list_at(row_set, "idList").len(),
    }
}

/// a set in a few words: 'a set of 7 rows: the different, missing rows of Check execution 1'
pub fn row_set_text(row_set: &Value) -> String {
    if !truthy(Some(row_set)) {
        return String::new();
    }
    let count = row_set_count(row_set);
    let mut text = format!("a set of {count} row{}", if count == 1 { "" } else { "s" });
    let origin = row_set.get("from").cloned().unwrap_or(Value::Null);
    if text_at(&origin, "kind") == "exec" {
        let outcome = list_at(&origin, "outcomeList").iter().map(text_of).collect::<Vec<_>>().join(", ");
        let exec = [text_at(&origin, "execName"), text_at(&origin, "exec")].into_iter().find(|one| !one.is_empty()).unwrap_or("an execution");
        text.push_str(&format!(": the {} rows of {exec}", if outcome.is_empty() { "chosen" } else { &outcome }));
    }
    text
}

/// the state of a batch as the journal says it: { index, state, result?, error? }
pub type BatchState = Value;

/// The receipt of an action from what its batches left. batch_state_list: [{ index, state, result?, error? }]
/// in the order of the batches; outcome_of(index): the outcomes of a batch that is done
pub fn receipt_build(spec: &Value, prepared: Option<&Value>, batch_state_list: &[BatchState], outcome_of: &dyn Fn(i64) -> Vec<Value>, sample_max: usize, state: Option<&str>, error: Option<&Value>) -> Value {
    let kind = text_at(spec, "kind").to_string();
    let mut count = if kind == KIND_ROW_COMPARE { count_empty() } else { json!({}) };
    let mut column_diff: Map<String, Value> = Map::new();
    let mut batch_list: Vec<Value> = Vec::new();
    let (mut time_start, mut time_end): (Option<String>, Option<String>) = (None, None);
    let prepared = prepared.cloned().unwrap_or(Value::Null);
    for batch in list_at(&prepared, "batchList") {
        let index = batch.get("index").and_then(Value::as_i64).unwrap_or(0);
        let found = batch_state_list.iter().find(|one| one.get("index").and_then(Value::as_i64) == Some(index)).cloned().unwrap_or_else(|| json!({ "state": "pending" }));
        let result = found.get("result").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let is_done = text_at(&found, "state") == "done";
        if is_done {
            count_add(&mut count, result.get("count"));
            for (column, number) in result.get("columnDiff").and_then(Value::as_object).into_iter().flatten() {
                let before = column_diff.get(column).and_then(Value::as_i64).unwrap_or(0);
                column_diff.insert(column.clone(), json!(before + number.as_i64().unwrap_or(0)));
            }
            for (slot, key, is_min) in [(&mut time_start, "timeStart", true), (&mut time_end, "timeEnd", false)] {
                let said = text_at(&result, key);
                if !said.is_empty() {
                    let keep = match slot.as_deref() {
                        None | Some("") => true,
                        Some(now) => if is_min { said < now } else { said > now },
                    };
                    if keep {
                        *slot = Some(said.to_string());
                    }
                }
            }
        }
        let mut one = Map::new();
        one.insert("index".into(), json!(index));
        one.insert("lo".into(), batch.get("lo").cloned().unwrap_or(Value::Null));
        one.insert("hi".into(), batch.get("hi").cloned().unwrap_or(Value::Null));
        one.insert("rowCount".into(), batch.get("rowCount").cloned().unwrap_or(Value::Null));
        one.insert("state".into(), found.get("state").cloned().unwrap_or(json!("pending")));
        if batch.get("idList").is_some_and(|list| !list.is_null()) {
            one.insert("isSet".into(), json!(true));
        }
        if is_done {
            one.insert("count".into(), result.get("count").cloned().unwrap_or(Value::Null));
            one.insert("timeStart".into(), result.get("timeStart").cloned().unwrap_or(Value::Null));
            one.insert("timeEnd".into(), result.get("timeEnd").cloned().unwrap_or(Value::Null));
        }
        if let Some(error) = found.get("error").filter(|one| truthy(Some(one))) {
            one.insert("error".into(), error.clone());
        }
        batch_list.push(Value::Object(one));
    }
    let state = match state {
        Some(state) => state.to_string(),
        None => {
            let state_list: Vec<&str> = batch_list.iter().map(|one| text_at(one, "state")).collect();
            if state_list.is_empty() || state_list.iter().all(|one| *one == "pending") {
                "pending".into()
            } else if state_list.iter().all(|one| *one == "done") {
                "done".into()
            } else if state_list.contains(&"failed") {
                "failed".into()
            } else {
                "running".into()
            }
        }
    };
    let mut sample: Map<String, Value> = OUTCOME_PROBLEM_LIST.iter().map(|key| (key.to_string(), json!([]))).collect();
    for batch in &batch_list {
        let is_full = |sample: &Map<String, Value>| sample.values().all(|list| list.as_array().map(Vec::len).unwrap_or(0) >= sample_max);
        if text_at(batch, "state") != "done" || is_full(&sample) {
            continue;
        }
        let index = batch.get("index").and_then(Value::as_i64).unwrap_or(0);
        for one in outcome_of(index) {
            let outcome = text_at(&one, "outcome").to_string();
            if let Some(Value::Array(bucket)) = sample.get_mut(&outcome) {
                if bucket.len() < sample_max {
                    let mut row = one.as_object().cloned().unwrap_or_default();
                    row.insert("batch".into(), json!(index));
                    bucket.push(Value::Object(row));
                }
            }
        }
    }
    let mut diff_list: Vec<(String, i64)> = column_diff.iter().map(|(column, number)| (column.clone(), number.as_i64().unwrap_or(0))).collect();
    diff_list.sort_by_key(|(_, number)| -number);
    let key_index = prepared.get("keyIndex").filter(|one| truthy(Some(one))).cloned();
    let mut receipt = Map::new();
    receipt.insert("format".into(), json!(RECEIPT_FORMAT));
    receipt.insert("kind".into(), json!(kind));
    receipt.insert("action".into(), json!({ "id": spec.get("id"), "name": text_at(spec, "name") }));
    receipt.insert("source".into(), side_said(spec.get("source").unwrap_or(&Value::Null)));
    receipt.insert("target".into(), side_said(spec.get("target").unwrap_or(&Value::Null)));
    receipt.insert("state".into(), json!(state));
    receipt.insert("isClean".into(), json!(false));
    receipt.insert("summary".into(), json!(""));
    receipt.insert("timeStart".into(), json!(time_start));
    receipt.insert("timeEnd".into(), json!(time_end));
    receipt.insert("rowCount".into(), prepared.get("rowCount").cloned().unwrap_or(Value::Null));
    receipt.insert("count".into(), count);
    receipt.insert("columnDiffList".into(), json!(diff_list.iter().map(|(column, number)| json!({ "column": column, "count": number })).collect::<Vec<_>>()));
    receipt.insert("batchList".into(), json!(batch_list));
    receipt.insert("sampleList".into(), Value::Object(sample));
    receipt.insert("sampleMax".into(), json!(sample_max));
    if let Some(error) = error.filter(|one| truthy(Some(one))) {
        receipt.insert("error".into(), error.clone());
    }
    let text_or_empty = |key: &str| json!(text_at(spec, key));
    if kind == KIND_ROW_COMPARE {
        receipt.insert("identify".into(), spec.get("identify").cloned().unwrap_or(Value::Null));
        receipt.insert("filter".into(), spec.get("filter").cloned().unwrap_or(Value::Null));
        receipt.insert("filterText".into(), text_or_empty("filterText"));
        if let Some(row_set) = spec.get("rowSet").filter(|one| truthy(Some(one))) {
            let mut said = Map::new();
            said.insert("count".into(), json!(row_set_count(row_set)));
            if let Some(from) = row_set.get("from").filter(|one| truthy(Some(one))) {
                said.insert("from".into(), from.clone());
            }
            receipt.insert("rowSet".into(), Value::Object(said));
            receipt.insert("rowSetText".into(), json!(row_set_text(row_set)));
        }
        receipt.insert("targetFilter".into(), spec.get("targetFilter").cloned().unwrap_or(Value::Null));
        receipt.insert("targetFilterText".into(), text_or_empty("targetFilterText"));
        let column_list: Vec<Value> = list_at(spec, "columnList")
            .iter()
            .map(|column| Value::Object(["id", "source", "target", "compare", "judge", "label"].iter().filter_map(|key| column.get(*key).filter(|one| !one.is_null()).map(|one| (key.to_string(), one.clone()))).collect()))
            .collect();
        receipt.insert("columnList".into(), json!(column_list));
    } else {
        receipt.insert("filter".into(), spec.get("filter").cloned().unwrap_or(Value::Null));
        receipt.insert("filterText".into(), text_or_empty("filterText"));
        receipt.insert("targetFilter".into(), spec.get("targetFilter").cloned().unwrap_or(Value::Null));
        receipt.insert("targetFilterText".into(), text_or_empty("targetFilterText"));
    }
    if let Some(key_index) = key_index {
        receipt.insert("keyIndex".into(), json!({ "rowCount": key_index.get("rowCount"), "emptyCount": key_index.get("emptyCount"), "duplicateCount": key_index.get("duplicateCount") }));
    }
    let mut receipt = Value::Object(receipt);
    receipt_finish(&kind, &mut receipt);
    receipt
}

pub fn prepare_file(folder: &Path, action_id: &str) -> PathBuf {
    folder.join("prepare").join(format!("{action_id}.json"))
}

pub fn key_file(folder: &Path, action_id: &str) -> PathBuf {
    folder.join("key").join(format!("{action_id}.json"))
}

pub fn outcome_file(folder: &Path, action_id: &str, index: i64) -> PathBuf {
    folder.join("outcome").join(action_id).join(format!("{index}.jsonl"))
}

/// The outcomes of the rows of an action, from a run folder: of one outcome or of several (none: every
/// outcome), of one batch. The rows asked for (outcomeList, total of them, offset) and how many rows of
/// each outcome the action, or the batch, holds (countByOutcome)
pub fn outcome_list_of(folder: &Path, action_id: &str, wanted: &[String], batch: Option<i64>, limit: usize, offset: usize) -> Value {
    let wanted: Vec<&str> = wanted.iter().map(String::as_str).filter(|one| !one.is_empty()).collect();
    let prepared = json_read(&prepare_file(folder, action_id)).ok().flatten().unwrap_or(Value::Null);
    let mut bucket: Map<String, Value> = Map::new();
    let mut count_by: Map<String, Value> = Map::new();
    let mut total = 0usize;
    for one in list_at(&prepared, "batchList") {
        let index = one.get("index").and_then(Value::as_i64).unwrap_or(0);
        if batch.is_some_and(|batch| batch != index) {
            continue;
        }
        for row in jsonl_iter(&outcome_file(folder, action_id, index)) {
            let said = text_at(&row, "outcome").to_string();
            let before = count_by.get(&said).and_then(Value::as_u64).unwrap_or(0);
            count_by.insert(said.clone(), json!(before + 1));
            if !wanted.is_empty() && !wanted.contains(&said.as_str()) {
                continue;
            }
            total += 1;
            let kept = bucket.entry(said).or_insert_with(|| json!([]));
            if let Value::Array(kept) = kept {
                if kept.len() < offset + limit {
                    let mut row = row.as_object().cloned().unwrap_or_default();
                    row.insert("batch".into(), json!(index));
                    kept.push(Value::Object(row));
                }
            }
        }
    }
    let mut order: Vec<String> = ROW_ORDER.iter().map(|one| one.to_string()).collect();
    let mut rest: Vec<String> = bucket.keys().filter(|key| !ROW_ORDER.contains(&key.as_str())).cloned().collect();
    rest.sort();
    order.extend(rest);
    let all: Vec<Value> = order.iter().flat_map(|key| bucket.get(key).and_then(Value::as_array).cloned().unwrap_or_default()).collect();
    let out: Vec<Value> = all.into_iter().skip(offset).take(limit).collect();
    json!({ "outcomeList": out, "total": total, "offset": offset, "countByOutcome": count_by })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_receipt_says_what_the_batches_left() {
        let spec = json!({ "id": "a1", "kind": "row-compare", "name": "A", "source": { "param": "source", "table": { "logical": "new_a", "name": "A" } },
                           "target": { "param": "target", "table": { "logical": "new_b" } }, "identify": { "by": "guid" }, "filter": null,
                           "columnList": [{ "id": "c0", "source": "new_x", "target": null, "compare": "same", "judge": "equal", "label": "the same value" }] });
        let prepared = json!({ "rowCount": 3, "batchList": [{ "index": 0, "count": 2, "lo": null, "hi": "x", "rowCount": 2 }, { "index": 1, "count": 2, "lo": "x", "hi": null, "rowCount": 1 }] });
        let state_list = vec![json!({ "index": 0, "state": "done", "result": { "count": { "read": 2, "checked": 2, "same": 1, "missing": 1 }, "columnDiff": {}, "timeStart": "t1", "timeEnd": "t2" } }), json!({ "index": 1, "state": "pending" })];
        let outcome_of = |_: i64| vec![json!({ "id": "r1", "outcome": "same" }), json!({ "id": "r2", "outcome": "missing" })];
        let receipt = receipt_build(&spec, Some(&prepared), &state_list, &outcome_of, 100, None, None);
        assert_eq!(receipt["state"], json!("running"));
        assert_eq!(receipt["count"]["missing"], json!(1));
        assert_eq!(receipt["sampleList"]["missing"], json!([{ "id": "r2", "outcome": "missing", "batch": 0 }]));
        assert_eq!(receipt["columnList"], json!([{ "id": "c0", "source": "new_x", "compare": "same", "judge": "equal", "label": "the same value" }]));
        assert_eq!(receipt["source"]["tableName"], json!("A"));
        assert_eq!(receipt["target"]["tableName"], json!("new_b"));
        let mut done = json!({ "state": "done", "count": { "checked": 3, "same": 2, "missing": 1 } });
        receipt_finish("row-compare", &mut done);
        assert_eq!(done["summary"], json!("3 rows checked: 2 same, 1 missing"));
        let mut counted = json!({ "state": "done", "count": { "sourceCount": 5, "targetCount": 3 } });
        receipt_finish("row-count", &mut counted);
        assert_eq!(counted["summary"], json!("5 rows in the source, 3 in the target: 2 fewer in the target"));
        assert_eq!(row_set_text(&json!({ "idList": ["a"], "from": { "kind": "exec", "outcomeList": ["missing"], "execName": "E" } })), "a set of 1 row: the missing rows of E");
    }
}
