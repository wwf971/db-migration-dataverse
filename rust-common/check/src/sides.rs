//! The rows of an action that are not the same, side by side (doc/chk_impl_ui.md#side-by-side): the row
//! of the source at the left, the row or rows of the target it found at the right, and of the columns only
//! those in which something is wrong. What backend/dmt/check/check_sides.py answers, key for key: the Rust
//! version of the app (rust-check) and the Migration check execution tool (rust-check-exec) answer it so.
//!
//! ```text
//! shape_of_spec(spec)              what the view needs of an action: of its spec (the Migration check's,
//!                                  its tables as objects), of its receipt, or of the summary of an action
//!                                  of the execution tool (its tables as names)
//! side_by_side(shape, row_list)    a page of rows, as an execution keeps them, as groups
//! ```
//!
//! What it answers, and what a cell's state means: check_sides.py.

use serde_json::{Map, Value, json};

const PROBLEM_OUTCOME_LIST: [&str; 4] = ["different", "missing", "ambiguous", "failed"];

fn text(value: &Value, key: &str) -> String {
    value.get(key).and_then(Value::as_str).unwrap_or("").to_string()
}

/// a value said, null as not said (python's `x or …`, `.get(...)` of None)
fn said(value: &Value, key: &str) -> Option<Value> {
    value.get(key).filter(|one| !one.is_null()).cloned()
}

/// python's truth of a value (`if row.get(key):`)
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

/// the display name of a column of one side, as the columns compared say it; else its logical name
fn name_of(spec: &Value, side: &str, logical: &str) -> String {
    let name_key = format!("{side}Name");
    for column in spec.get("columnList").and_then(Value::as_array).into_iter().flatten() {
        if column.get(side).and_then(Value::as_str) == Some(logical) && is_true(column.get(&name_key)) {
            return text(column, &name_key);
        }
    }
    logical.to_string()
}

fn side_of(spec: &Value, side: &str) -> Value {
    let said = spec.get(side).cloned().unwrap_or(Value::Null);
    match said.get("table") {
        Some(table @ Value::Object(_)) => json!({ "table": text(table, "logical"), "tableName": text(table, "name") }),
        table => {
            let table = table.and_then(Value::as_str).unwrap_or("").to_string();
            let name = Some(text(&said, "tableName")).filter(|name| !name.is_empty()).unwrap_or_else(|| table.clone());
            json!({ "table": table, "tableName": name })
        }
    }
}

/// what the view needs of an action, from its spec (doc/chk_impl_action.md#the-spec), its receipt or the
/// summary of an action of the execution tool
pub fn shape_of_spec(spec: &Value) -> Value {
    let identify = spec.get("identify").cloned().unwrap_or(Value::Null);
    let by = Some(text(&identify, "by")).filter(|by| !by.is_empty()).unwrap_or_else(|| "guid".into());
    let pair_list: Vec<Value> = match by.as_str() {
        "key" => identify.get("columnList").and_then(Value::as_array).cloned().unwrap_or_default(),
        "expression" => identify.get("expression").map(|tree| dmt_logic::leaf_list(tree).into_iter().cloned().collect()).unwrap_or_default(),
        _ => Vec::new(),
    };
    let mut key_list: Vec<Value> = Vec::new();
    for pair in &pair_list {
        let source = text(pair, "source");
        if by == "expression" && key_list.iter().any(|one| text(one, "source") == source) {
            continue;
        }
        let target = text(pair, "target");
        let source_name = Some(text(pair, "sourceName")).filter(|name| !name.is_empty()).unwrap_or_else(|| name_of(spec, "source", &source));
        let target_name = Some(text(pair, "targetName")).filter(|name| !name.is_empty()).unwrap_or_else(|| name_of(spec, "target", &target));
        key_list.push(json!({ "source": source, "target": target, "sourceName": source_name, "targetName": target_name }));
    }
    let column_list: Vec<Value> = spec
        .get("columnList")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter(|column| column.get("judge").and_then(Value::as_str) != Some("ignore"))
        .map(|column| {
            let source = text(column, "source");
            let target = text(column, "target");
            let source_name = Some(text(column, "sourceName")).filter(|name| !name.is_empty()).unwrap_or_else(|| source.clone());
            let target_name = Some(text(column, "targetName")).filter(|name| !name.is_empty()).unwrap_or_else(|| target.clone());
            json!({ "id": column.get("id").cloned().unwrap_or(Value::Null), "source": source, "target": target, "sourceName": source_name, "targetName": target_name })
        })
        .collect();
    json!({ "by": by, "source": side_of(spec, "source"), "target": side_of(spec, "target"), "keyList": key_list, "columnList": column_list })
}

/// a cell: its state, and what is said of it (nothing null)
fn cell(state: &str, more: Vec<(&str, Option<Value>)>) -> Value {
    let mut out = Map::new();
    out.insert("state".into(), json!(state));
    for (key, value) in more {
        if let Some(value) = value.filter(|one| !one.is_null()) {
            out.insert(key.into(), value);
        }
    }
    Value::Object(out)
}

fn object_mut<'a>(value: &'a mut Value, key: &str) -> &'a mut Map<String, Value> {
    value.get_mut(key).and_then(Value::as_object_mut).expect("an object built here")
}

struct Builder {
    by: String,
    source: Value,
    target: Value,
    key_list: Vec<Value>,
    column_list: Vec<Value>,
    count: Vec<(String, u64)>,
}

impl Builder {
    fn new(shape: &Value) -> Builder {
        let key_list = shape
            .get("keyList")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .enumerate()
            .map(|(index, key)| {
                let mut one = Map::new();
                one.insert("id".into(), json!(format!("k{index}")));
                for (name, value) in key.as_object().into_iter().flatten() {
                    one.insert(name.clone(), value.clone());
                }
                Value::Object(one)
            })
            .collect();
        Builder {
            by: Some(text(shape, "by")).filter(|by| !by.is_empty()).unwrap_or_else(|| "guid".into()),
            source: shape.get("source").cloned().unwrap_or_else(|| json!({})),
            target: shape.get("target").cloned().unwrap_or_else(|| json!({})),
            key_list,
            column_list: shape.get("columnList").and_then(Value::as_array).cloned().unwrap_or_default(),
            count: Vec::new(),
        }
    }

    /// the column compared a name of an outcome is (the target's logical name, else the source's); one the
    /// action does not say (an older outcome) becomes a column of its own
    fn column_id(&mut self, name: &str) -> String {
        let named = |column: &Value| {
            let target = text(column, "target");
            if target.is_empty() { text(column, "source") } else { target }
        };
        if let Some(column) = self.column_list.iter().find(|column| named(column) == name) {
            return text(column, "id");
        }
        if let Some(column) = self.column_list.iter().find(|column| text(column, "source") == name) {
            return text(column, "id");
        }
        let id = format!("x{}", self.column_list.len());
        self.column_list.push(json!({ "id": id, "source": name, "target": name, "sourceName": name, "targetName": name }));
        id
    }

    /// what a row judged kept of the columns it found the same (its `same`), by the column compared: a name
    /// the action does not say is left out (never a column of its own: nothing is wrong in it)
    fn same_by(&self, said: &Value) -> Value {
        let mut out = Map::new();
        for one in said.get("same").and_then(Value::as_array).into_iter().flatten() {
            let (name, rule) = (text(one, "column"), text(one, "rule"));
            let named = |column: &&Value| {
                let target = text(column, "target");
                (if target.is_empty() { text(column, "source") } else { target }) == name
            };
            let cid = if !rule.is_empty() && self.column_list.iter().any(|column| text(column, "id") == rule) { Some(rule) } else { self.column_list.iter().find(named).map(|column| text(column, "id")) };
            if let Some(cid) = cid {
                out.insert(cid, one.clone());
            }
        }
        Value::Object(out)
    }

    /// a cell the same as the other side, with its value when the run kept it (empty: null, said so)
    fn same_cell(kept: Option<&Value>, side: &str) -> Value {
        let Some(kept) = kept else { return cell("same", vec![]) };
        let mut out = Map::new();
        out.insert("state".into(), json!("same"));
        out.insert("value".into(), kept.get(side).cloned().unwrap_or(Value::Null));
        if is_true(kept.get("part")) {
            out.insert("part".into(), kept["part"].clone());
        }
        Value::Object(out)
    }

    fn key_id(&self, source: &str) -> Option<String> {
        self.key_list.iter().find(|key| text(key, "source") == source).map(|key| text(key, "id"))
    }

    /// the keys of a source row: the values it was looked for with
    fn key_cell_by(&self, row: &Value) -> Map<String, Value> {
        let mut out = Map::new();
        if let Some(said) = row.get("keyValue").and_then(Value::as_object) {
            for key in &self.key_list {
                if let Some(value) = said.get(&text(key, "source")) {
                    out.insert(text(key, "id"), cell("value", vec![("value", Some(value.clone()))]));
                }
            }
        }
        out
    }

    fn key_same_by(&self) -> Map<String, Value> {
        self.key_list.iter().map(|key| (text(key, "id"), cell("same", vec![]))).collect()
    }

    fn diff_cell(&mut self, cell_by_source: &mut Map<String, Value>, cell_by_target: &mut Map<String, Value>, one: &Value, source_state: &str) -> String {
        let rule = text(one, "rule");
        let cid = if !rule.is_empty() && self.column_list.iter().any(|column| text(column, "id") == rule) { rule } else { self.column_id(&text(one, "column")) };
        let mut source = cell(source_state, vec![("value", said(one, "source")), ("part", said(one, "part"))]);
        let mut target = cell("differ", vec![("value", said(one, "target")), ("part", said(one, "part"))]);
        // what a value became after its steps, said whenever it had steps (empty is something it became)
        if let Some(after) = one.get("expected") {
            source["after"] = after.clone();
        }
        if let Some(after) = one.get("actual") {
            target["after"] = after.clone();
        }
        // of a column compared through steps: the kind of the difference, and what the two values were read as
        for key in ["why", "as"] {
            if let Some(one) = one.get(key).filter(|one| one.as_str().is_some_and(|one| !one.is_empty())) {
                source[key] = one.clone();
                target[key] = one.clone();
            }
        }
        cell_by_source.insert(cid.clone(), source);
        cell_by_target.insert(cid.clone(), target);
        cid
    }

    /// the cell a row not judged concerns, marked with why; answers the column compared it is in
    fn not_judged_cell(&mut self, row: &Value, source_key: &mut Map<String, Value>, source_cell: &mut Map<String, Value>, target_cell: &mut Map<String, Value>) -> Option<String> {
        match text(row, "cause").as_str() {
            "key-not-made" => {
                if let Some(kid) = self.key_id(&text(row, "column")) {
                    source_key.insert(kid, cell("refused", vec![("value", said(row, "value")), ("step", said(row, "step"))]));
                }
                None
            }
            "key-empty" => {
                for column in row.get("columnList").and_then(Value::as_array).into_iter().flatten() {
                    if let Some(kid) = self.key_id(column.as_str().unwrap_or("")) {
                        source_key.insert(kid, cell("empty", vec![]));
                    }
                }
                None
            }
            cause @ ("step-refused" | "record-not-found") => {
                let cid = self.column_id(&text(row, "column"));
                let made = if cause == "step-refused" {
                    cell("refused", vec![("value", said(row, "value")), ("step", said(row, "step"))])
                } else {
                    cell("not-found", vec![("value", said(row, "record")), ("table", said(row, "table"))])
                };
                if text(row, "side") == "target" { target_cell } else { source_cell }.insert(cid.clone(), made);
                Some(cid)
            }
            _ => None,
        }
    }

    fn row_of(id: Option<Value>, key_by: Map<String, Value>) -> Value {
        json!({ "id": id.unwrap_or(Value::Null), "keyBy": key_by, "cellBy": {} })
    }

    fn group_of(&mut self, row: &Value) -> Option<Value> {
        let outcome = text(row, "outcome");
        if !PROBLEM_OUTCOME_LIST.contains(&outcome.as_str()) {
            return None;
        }
        let mut source = Builder::row_of(row.get("id").cloned(), self.key_cell_by(row));
        let mut group = json!({ "id": row.get("id").cloned().unwrap_or(Value::Null), "outcome": outcome });
        let mut target_list: Vec<Value> = Vec::new();
        let mut marked: Vec<String> = Vec::new();
        match outcome.as_str() {
            "different" => {
                let mut target = Builder::row_of(said(row, "targetId").filter(|id| is_true(Some(id))).or_else(|| row.get("id").cloned()), self.key_same_by());
                let (mut source_cell, mut target_cell) = (Map::new(), Map::new());
                for one in row.get("diff").and_then(Value::as_array).into_iter().flatten() {
                    marked.push(self.diff_cell(&mut source_cell, &mut target_cell, one, "differ"));
                }
                *object_mut(&mut source, "cellBy") = source_cell;
                *object_mut(&mut target, "cellBy") = target_cell;
                target["sameBy"] = self.same_by(row);
                target_list.push(target);
            }
            "ambiguous" => {
                let id_list = row.get("targetIdList").and_then(Value::as_array).cloned().unwrap_or_default();
                let count = said(row, "targetCount").filter(|count| is_true(Some(count))).unwrap_or_else(|| json!(id_list.len()));
                group["targetCount"] = count;
                let candidate_list: Vec<Value> = match row.get("candidateList").and_then(Value::as_array) {
                    Some(list) => list.clone(),
                    None => id_list.iter().map(|id| json!({ "targetId": id })).collect(),
                };
                let mut source_cell = Map::new();
                for one in &candidate_list {
                    let mut target = Builder::row_of(said(one, "targetId"), self.key_same_by());
                    for key in ["outcome", "reason", "cause"] {
                        if is_true(one.get(key)) {
                            target[key] = one[key].clone();
                        }
                    }
                    if is_true(one.get("isFilteredTarget")) {
                        target["isFilteredTarget"] = json!(true);
                    }
                    let mut target_cell = Map::new();
                    for diff in one.get("diff").and_then(Value::as_array).into_iter().flatten() {
                        marked.push(self.diff_cell(&mut source_cell, &mut target_cell, diff, "value"));
                    }
                    if text(one, "outcome") == "failed" {
                        if let Some(found) = self.not_judged_cell(one, &mut Map::new(), &mut Map::new(), &mut target_cell) {
                            marked.push(found);
                        }
                    }
                    *object_mut(&mut target, "cellBy") = target_cell;
                    target["sameBy"] = self.same_by(one);
                    target_list.push(target);
                }
                *object_mut(&mut source, "cellBy") = source_cell;
            }
            "failed" => {
                for key in ["reason", "cause"] {
                    if is_true(row.get(key)) {
                        group[key] = row[key].clone();
                    }
                }
                if text(row, "cause") == "row-gone" {
                    source["isGone"] = json!(true);
                }
                let has_target = is_true(row.get("targetId"));
                let mut source_key = source["keyBy"].as_object().cloned().unwrap_or_default();
                let (mut source_cell, mut target_cell) = (Map::new(), Map::new());
                if let Some(found) = self.not_judged_cell(row, &mut source_key, &mut source_cell, &mut target_cell) {
                    marked.push(found);
                }
                *object_mut(&mut source, "keyBy") = source_key;
                *object_mut(&mut source, "cellBy") = source_cell;
                if has_target {
                    let mut target = Builder::row_of(said(row, "targetId"), self.key_same_by());
                    *object_mut(&mut target, "cellBy") = target_cell;
                    target_list.push(target);
                }
            }
            _ => {}
        }
        let mut seen: Vec<String> = Vec::new();
        for cid in marked {
            if seen.contains(&cid) {
                continue;
            }
            match self.count.iter_mut().find(|(id, _)| *id == cid) {
                Some((_, count)) => *count += 1,
                None => self.count.push((cid.clone(), 1)),
            }
            seen.push(cid);
        }
        if source.get("isGone").is_none() {
            // python's key order: id, keyBy, cellBy (isGone after them)
        }
        group["source"] = source;
        group["targetList"] = Value::Array(target_list);
        Some(group)
    }

    fn count_of(&self, cid: &str) -> u64 {
        self.count.iter().find(|(id, _)| id == cid).map(|(_, count)| *count).unwrap_or(0)
    }

    fn build(mut self, row_list: &[Value]) -> Value {
        let mut group_list: Vec<Value> = row_list.iter().filter_map(|row| self.group_of(row)).collect();
        let mut shown: Vec<(usize, Value)> = self.column_list.iter().cloned().enumerate().filter(|(_, column)| self.count_of(&text(column, "id")) > 0).collect();
        shown.sort_by_key(|(order, column)| (std::cmp::Reverse(self.count_of(&text(column, "id"))), *order));
        // what is known the same: a column shown that a row found (judged whole) does not differ in, on both
        // sides; of an ambiguous row, on each row it found that was judged, and at the left a column none of
        // them differs in
        // with what each holds there, when the run kept it (sameBy, taken off once it is said)
        let shown_id: Vec<String> = shown.iter().map(|(_, column)| text(column, "id")).collect();
        for group in &mut group_list {
            match text(group, "outcome").as_str() {
                "different" => {
                    for cid in &shown_id {
                        let is_said = group["source"]["cellBy"].get(cid).is_some();
                        if !is_said {
                            let kept = group["targetList"][0]["sameBy"].get(cid).cloned();
                            group["source"]["cellBy"][cid] = Builder::same_cell(kept.as_ref(), "source");
                            group["targetList"][0]["cellBy"][cid] = Builder::same_cell(kept.as_ref(), "target");
                        }
                    }
                }
                "ambiguous" => {
                    let is_judged = |target: &Value| matches!(target.get("outcome").and_then(Value::as_str), Some("same" | "different"));
                    let any_judged = group["targetList"].as_array().is_some_and(|list| list.iter().any(is_judged));
                    for cid in &shown_id {
                        if any_judged && group["source"]["cellBy"].get(cid).is_none() {
                            let kept = group["targetList"].as_array().into_iter().flatten().filter(|target| is_judged(target)).find_map(|target| target["sameBy"].get(cid)).cloned();
                            group["source"]["cellBy"][cid] = Builder::same_cell(kept.as_ref(), "source");
                        }
                        for target in group["targetList"].as_array_mut().into_iter().flatten() {
                            if is_judged(target) && target["cellBy"].get(cid).is_none() {
                                let kept = target["sameBy"].get(cid).cloned();
                                target["cellBy"][cid] = Builder::same_cell(kept.as_ref(), "target");
                            }
                        }
                    }
                }
                _ => {}
            }
            for target in group["targetList"].as_array_mut().into_iter().flatten() {
                if let Some(target) = target.as_object_mut() {
                    target.remove("sameBy");
                }
            }
        }
        let column_list: Vec<Value> = shown
            .into_iter()
            .map(|(_, mut column)| {
                let count = self.count_of(&text(&column, "id"));
                column["count"] = json!(count);
                column
            })
            .collect();
        json!({ "by": self.by, "source": self.source, "target": self.target, "keyList": self.key_list, "columnList": column_list, "groupList": group_list })
    }
}

/// a page of the rows of an action, side by side: a group a row that is not the same
pub fn side_by_side(shape: &Value, row_list: &[Value]) -> Value {
    Builder::new(shape).build(row_list)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shape() -> Value {
        shape_of_spec(&json!({
            "source": { "table": "new_lease", "tableName": "賃貸契約" }, "target": { "table": "new_contract", "tableName": "契約" },
            "identify": { "by": "key", "columnList": [{ "source": "new_number", "target": "new_contractnumber" }] },
            "columnList": [
                { "id": "c0", "source": "new_number", "target": "new_contractnumber", "sourceName": "契約番号", "targetName": "契約番号", "judge": "equal" },
                { "id": "c1", "source": "new_rent", "target": "new_rent", "sourceName": "賃料", "targetName": "賃料", "judge": "equal" },
                { "id": "c2", "source": "new_memo", "target": "new_memo", "judge": "ignore" },
                { "id": "c3", "source": "new_name", "target": "new_name", "judge": "equal" },
            ],
        }))
    }

    #[test]
    fn the_shape_names_the_key_and_the_columns_compared() {
        let shape = shape();
        assert_eq!(shape["by"], "key");
        assert_eq!(shape["keyList"], json!([{ "source": "new_number", "target": "new_contractnumber", "sourceName": "契約番号", "targetName": "契約番号" }]));
        let id_list: Vec<&str> = shape["columnList"].as_array().unwrap().iter().map(|one| one["id"].as_str().unwrap()).collect();
        assert_eq!(id_list, ["c0", "c1", "c3"]);
        assert_eq!(shape["columnList"][2]["sourceName"], "new_name");
    }

    #[test]
    fn rows_are_groups_with_only_the_columns_something_is_wrong_in() {
        let row_list = vec![
            json!({ "id": "s1", "outcome": "different", "targetId": "t1", "keyValue": { "new_number": "C-1" }, "diff": [{ "column": "new_rent", "source": 80000, "target": 88000, "expected": 80000 }] }),
            json!({ "id": "s2", "outcome": "missing", "key": "c-2", "keyValue": { "new_number": "C-2" } }),
            json!({ "id": "s3", "outcome": "ambiguous", "key": "c-3", "targetIdList": ["t3", "t4"], "targetCount": 3, "keyValue": { "new_number": "C-3" },
                    "candidateList": [{ "targetId": "t3", "outcome": "same" }, { "targetId": "t4", "outcome": "different", "diff": [{ "column": "new_rent", "source": 1, "target": 2 }], "isFilteredTarget": true }] }),
            json!({ "id": "s4", "outcome": "failed", "cause": "key-empty", "reason": "its key is empty: new_number", "columnList": ["new_number"], "keyValue": { "new_number": null } }),
            json!({ "id": "s5", "outcome": "failed", "cause": "step-refused", "reason": "new_name: too long", "column": "new_name", "side": "source", "value": "x", "step": { "index": 0, "op": "check-length" }, "targetId": "t5" }),
            json!({ "id": "s6", "outcome": "same" }),
        ];
        let out = side_by_side(&shape(), &row_list);
        assert_eq!(out["columnList"], json!([
            { "id": "c1", "source": "new_rent", "target": "new_rent", "sourceName": "賃料", "targetName": "賃料", "count": 2 },
            { "id": "c3", "source": "new_name", "target": "new_name", "sourceName": "new_name", "targetName": "new_name", "count": 1 },
        ]));
        let group = out["groupList"].as_array().unwrap();
        assert_eq!(group.len(), 5);
        assert_eq!(group[0]["source"]["keyBy"]["k0"], json!({ "state": "value", "value": "C-1" }));
        assert_eq!(group[0]["source"]["cellBy"]["c1"], json!({ "state": "differ", "value": 80000, "after": 80000 }));
        assert_eq!(group[0]["targetList"][0]["cellBy"], json!({ "c1": { "state": "differ", "value": 88000 }, "c3": { "state": "same" } }));
        assert_eq!(group[1]["targetList"], json!([]));
        assert_eq!((group[2]["targetCount"].clone(), group[2]["source"]["cellBy"]["c1"].clone()), (json!(3), json!({ "state": "value", "value": 1 })));
        assert_eq!(group[2]["targetList"][0]["cellBy"], json!({ "c1": { "state": "same" }, "c3": { "state": "same" } }));
        assert_eq!(group[2]["source"]["cellBy"]["c3"], json!({ "state": "same" }));
        assert_eq!(group[2]["targetList"][1]["isFilteredTarget"], json!(true));
        assert_eq!(group[3]["source"]["keyBy"]["k0"], json!({ "state": "empty" }));
        assert_eq!(group[4]["source"]["cellBy"]["c3"], json!({ "state": "refused", "value": "x", "step": { "index": 0, "op": "check-length" } }));
        assert_eq!(group[4]["targetList"][0]["id"], "t5");
    }

    #[test]
    fn a_column_the_same_says_its_value_when_the_run_kept_it() {
        let row_list = vec![
            json!({ "id": "s1", "outcome": "different", "targetId": "t1", "diff": [{ "column": "new_rent", "source": 80000, "target": 88000 }],
                    "same": [{ "column": "new_contractnumber", "source": "C-1", "target": "c-1" }, { "column": "new_name", "source": "本町", "target": null }, { "column": "no_such", "source": 1, "target": 1 }] }),
            json!({ "id": "s2", "outcome": "different", "targetId": "t2", "diff": [{ "column": "new_name", "source": "a", "target": "b", "part": "name" }] }),
            json!({ "id": "s3", "outcome": "ambiguous", "targetIdList": ["t3", "t4"],
                    "candidateList": [{ "targetId": "t3", "outcome": "same", "same": [{ "column": "new_rent", "source": 5, "target": 5 }, { "column": "new_name", "source": "x", "target": "X", "part": "name" }] },
                                      { "targetId": "t4", "outcome": "different", "diff": [{ "column": "new_rent", "source": 5, "target": 6 }] }] }),
        ];
        let out = side_by_side(&shape(), &row_list);
        let group = out["groupList"].as_array().unwrap();
        // kept by the run: its value on each side (null: empty there); a name the action does not say is no column
        assert_eq!(group[0]["source"]["cellBy"]["c3"], json!({ "state": "same", "value": "本町" }));
        assert_eq!(group[0]["targetList"][0]["cellBy"]["c3"], json!({ "state": "same", "value": null }));
        assert_eq!(out["columnList"].as_array().unwrap().len(), 2);
        assert!(group[0]["targetList"][0].get("sameBy").is_none());
        // a run made before kept none: the same, and no more
        assert_eq!(group[1]["source"]["cellBy"]["c1"], json!({ "state": "same" }));
        // of an ambiguous row: each row it found says its own, the source what the first of them kept
        assert_eq!(group[2]["targetList"][0]["cellBy"], json!({ "c1": { "state": "same", "value": 5 }, "c3": { "state": "same", "value": "X", "part": "name" } }));
        assert_eq!(group[2]["targetList"][1]["cellBy"]["c3"], json!({ "state": "same" }));
        assert_eq!(group[2]["source"]["cellBy"]["c3"], json!({ "state": "same", "value": "x", "part": "name" }));
    }
}
