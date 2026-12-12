//! Row filters (doc/dmt_impl_etl_ops.md#row-filters): which rows of a table something is about, as
//! a logic expression whose leaves are conditions. Evaluated by the tool on the rows it read, so a
//! filter means the same whatever the database is reached through, and the same as in
//! backend/dmt/etl/etl_filter.py.
//!
//! ```text
//! condition   { column, op, value? }      one column held against a value
//!             op: eq ne gt ge lt le contains starts-with ends-with in is-empty is-not-empty
//! group       { op: and | or | not, itemList }     (dmt_logic)
//! ```

use serde_json::Value;
use std::collections::HashMap;

use super::compare::{Ordered, type_class_of, value_equal, value_order};
use dmt_logic::{self as logic, Problem};
use dmt_base::value::{Row, is_empty, text_of, truthy};

/// the conditions of a filter: (id, in words, the type classes it is for (none: any), whether it
/// takes a value, whether that value is a list)
pub const FILTER_OP_LIST: [(&str, &str, &[&str], bool, bool); 12] = [
    ("eq", "is", &[], true, false),
    ("ne", "is not", &[], true, false),
    ("gt", "is more than", &["text", "number", "time"], true, false),
    ("ge", "is at least", &["text", "number", "time"], true, false),
    ("lt", "is less than", &["text", "number", "time"], true, false),
    ("le", "is at most", &["text", "number", "time"], true, false),
    ("contains", "contains", &["text"], true, false),
    ("starts-with", "starts with", &["text"], true, false),
    ("ends-with", "ends with", &["text"], true, false),
    ("in", "is one of", &[], true, true),
    ("is-empty", "is empty", &[], false, false),
    ("is-not-empty", "is not empty", &[], false, false),
];

fn declared_of(op: &str) -> Option<&'static (&'static str, &'static str, &'static [&'static str], bool, bool)> {
    FILTER_OP_LIST.iter().find(|one| one.0 == op)
}

static NULL: Value = Value::Null;

/// whether a row passes a filter. type_by_column: the type of each column (Dataverse's), by which
/// a value is read; a column without one is compared as it is
pub fn filter_eval(node: &Value, row: &Row, type_by_column: &HashMap<String, String>) -> Result<bool, String> {
    logic::eval(node, &mut |leaf| condition_eval(leaf, row, type_by_column))
}

/// whether a row holds one condition
pub fn condition_eval(node: &Value, row: &Row, type_by_column: &HashMap<String, String>) -> bool {
    let column = node.get("column").and_then(Value::as_str).unwrap_or("");
    let kind = type_by_column.get(column).map(String::as_str).unwrap_or("");
    let left = row.get(column).unwrap_or(&NULL);
    let right = node.get("value").unwrap_or(&NULL);
    let is_case_ignored = truthy(node.get("isCaseIgnored"));
    match logic::op_of(node) {
        "eq" => same(left, right, kind, is_case_ignored),
        "ne" => !same(left, right, kind, is_case_ignored),
        "gt" => ordered(left, right, kind, is_case_ignored, |a, b| a > b),
        "ge" => ordered(left, right, kind, is_case_ignored, |a, b| a >= b),
        "lt" => ordered(left, right, kind, is_case_ignored, |a, b| a < b),
        "le" => ordered(left, right, kind, is_case_ignored, |a, b| a <= b),
        "contains" => {
            let (a, b) = text_pair(left, right, is_case_ignored);
            a.contains(&b)
        }
        "starts-with" => {
            let (a, b) = text_pair(left, right, is_case_ignored);
            a.starts_with(&b)
        }
        "ends-with" => {
            let (a, b) = text_pair(left, right, is_case_ignored);
            a.ends_with(&b)
        }
        "in" => match right {
            Value::Array(list) => list.iter().any(|one| same(left, one, kind, is_case_ignored)),
            one => same(left, one, kind, is_case_ignored),
        },
        "is-empty" => is_empty(left),
        "is-not-empty" => !is_empty(left),
        _ => false,
    }
}

fn text_pair(left: &Value, right: &Value, is_case_ignored: bool) -> (String, String) {
    let said = |value: &Value| if value.is_null() { String::new() } else { text_of(value) };
    let (a, b) = (said(left), said(right));
    if is_case_ignored { (a.to_lowercase(), b.to_lowercase()) } else { (a, b) }
}

fn same(left: &Value, right: &Value, kind: &str, is_case_ignored: bool) -> bool {
    if is_case_ignored {
        if let (Value::String(a), Value::String(b)) = (left, right) {
            return a.to_lowercase() == b.to_lowercase();
        }
    }
    let type_class = type_class_of(kind);
    if matches!(type_class, "number" | "choice" | "boolean" | "time") && !is_empty(left) && !is_empty(right) {
        if let (Some(a), Some(b)) = (value_order(left, type_class), value_order(right, type_class)) {
            return a == b;
        }
    }
    value_equal(right, left, kind)
}

fn ordered(left: &Value, right: &Value, kind: &str, is_case_ignored: bool, compare: fn(&Ordered, &Ordered) -> bool) -> bool {
    let type_class = match type_class_of(kind) {
        "" => {
            if left.is_number() { "number" } else { "text" }
        }
        known => known,
    };
    let (Some(a), Some(b)) = (value_order(left, type_class), value_order(right, type_class)) else {
        return false;
    };
    match (a, b) {
        (Ordered::Text(a), Ordered::Text(b)) if is_case_ignored => compare(&Ordered::Text(a.to_lowercase()), &Ordered::Text(b.to_lowercase())),
        (a, b) => std::mem::discriminant(&a) == std::mem::discriminant(&b) && compare(&a, &b),
    }
}

/// the columns a filter reads, each once, in the order they are met
pub fn filter_column_list(node: &Value) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for leaf in logic::leaf_list(node) {
        if let Some(column) = leaf.get("column").and_then(Value::as_str) {
            if !column.is_empty() && !out.iter().any(|one| one == column) {
                out.push(column.to_string());
            }
        }
    }
    out
}

/// what is wrong with a filter as it is written. type_by_column: the columns of its table with
/// their types; without it, the columns are not looked for
pub fn filter_check(node: &Value, type_by_column: Option<&HashMap<String, String>>) -> Vec<Problem> {
    logic::check(node, &mut |leaf| condition_check(leaf, type_by_column), "a filter")
}

fn condition_check(node: &Value, type_by_column: Option<&HashMap<String, String>>) -> Vec<Problem> {
    let mut out = Vec::new();
    let op = logic::op_of(node);
    let Some((_, label, type_list, is_valued, is_list)) = declared_of(op) else {
        let known: Vec<&str> = FILTER_OP_LIST.iter().map(|one| one.0).collect();
        out.push(Problem { level: "error", message: format!("a condition is one of {}, not {op}", known.join(", ")) });
        return out;
    };
    let column = node.get("column").and_then(Value::as_str).unwrap_or("");
    if column.is_empty() {
        out.push(Problem { level: "error", message: format!("a condition ({op}) names its column") });
        return out;
    }
    if let Some(by) = type_by_column {
        if !by.contains_key(column) {
            out.push(Problem { level: "error", message: format!("the table has no column {column}") });
            return out;
        }
    }
    let type_class = type_class_of(type_by_column.and_then(|by| by.get(column)).map(String::as_str).unwrap_or(""));
    if !type_list.is_empty() && !type_class.is_empty() && !type_list.contains(&type_class) {
        out.push(Problem { level: "warning", message: format!("{column} {label}: the condition is for {} values, and the column holds a {type_class}", type_list.join(" or ")) });
    }
    if *is_valued {
        let value = node.get("value").unwrap_or(&NULL);
        if *is_list {
            if !value.as_array().is_some_and(|list| !list.is_empty()) {
                out.push(Problem { level: "error", message: format!("{column} {label}: the condition takes a list of values") });
            }
        } else if is_empty(value) {
            out.push(Problem { level: "error", message: format!("{column} {label}: the condition takes a value (an empty one is asked with is-empty)") });
        } else if matches!(type_class, "number" | "time") && value_order(value, type_class).is_none() {
            out.push(Problem { level: "error", message: format!("{column} {label} {}: not a {}", text_of(value), if type_class == "number" { "number" } else { "time" }) });
        }
    }
    out
}

/// a filter in words: new_state is 0 and not (new_name contains "x")
pub fn filter_text(node: &Value) -> String {
    logic::text(node, &condition_text)
}

fn condition_text(node: &Value) -> String {
    let op = logic::op_of(node);
    let column = node.get("column").and_then(Value::as_str).unwrap_or("");
    let (label, is_valued) = declared_of(op).map(|one| (one.1, one.3)).unwrap_or((op, true));
    if !is_valued {
        return format!("{column} {label}");
    }
    let shown = match node.get("value") {
        Some(Value::Array(list)) => list.iter().map(value_text).collect::<Vec<_>>().join(", "),
        Some(one) => value_text(one),
        None => value_text(&NULL),
    };
    format!("{column} {label} {shown}")
}

fn value_text(value: &Value) -> String {
    match value {
        Value::String(text) => format!("\"{text}\""),
        Value::Bool(flag) => if *flag { "yes" } else { "no" }.to_string(),
        other => text_of(other),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn row() -> Row {
        json!({"statecode": 0, "new_name": "Alpha one", "modifiedon": "2026-11-02T03:00:00Z", "new_rent": 1200.5, "new_flag": true, "new_none": null})
            .as_object().unwrap().clone()
    }

    fn types() -> HashMap<String, String> {
        [("statecode", "State"), ("new_name", "String"), ("modifiedon", "DateTime"), ("new_rent", "Money"), ("new_flag", "Boolean"), ("new_none", "String")]
            .iter().map(|(a, b)| (a.to_string(), b.to_string())).collect()
    }

    fn passes(node: Value) -> bool {
        filter_eval(&node, &row(), &types()).unwrap()
    }

    #[test]
    fn conditions() {
        assert!(passes(json!({"column": "statecode", "op": "eq", "value": 0})));
        assert!(passes(json!({"column": "statecode", "op": "eq", "value": "0"})));
        assert!(!passes(json!({"column": "statecode", "op": "ne", "value": 0})));
        assert!(passes(json!({"column": "modifiedon", "op": "gt", "value": "2026-11-01"})));
        assert!(passes(json!({"column": "modifiedon", "op": "le", "value": "2026-11-02T12:00:00+09:00"})));
        assert!(passes(json!({"column": "new_rent", "op": "ge", "value": 1200})));
        assert!(passes(json!({"column": "new_name", "op": "contains", "value": "pha"})));
        assert!(!passes(json!({"column": "new_name", "op": "contains", "value": "PHA"})));
        assert!(passes(json!({"column": "new_name", "op": "starts-with", "value": "Alpha"})));
        assert!(passes(json!({"column": "new_name", "op": "ends-with", "value": "one"})));
        assert!(passes(json!({"column": "statecode", "op": "in", "value": [1, 0]})));
        assert!(passes(json!({"column": "new_none", "op": "is-empty"})));
        assert!(passes(json!({"column": "new_name", "op": "is-not-empty"})));
        assert!(passes(json!({"column": "new_flag", "op": "eq", "value": "yes"})));
        // nothing is never more or less than a value
        assert!(!passes(json!({"column": "new_none", "op": "lt", "value": "z"})));
    }

    #[test]
    fn groups_and_words() {
        let node = json!({"op": "and", "itemList": [{"column": "statecode", "op": "eq", "value": 0}, {"op": "not", "itemList": [{"column": "new_name", "op": "contains", "value": "x"}]}]});
        assert!(passes(node.clone()));
        assert_eq!(filter_text(&node), "statecode is 0 and not (new_name contains \"x\")");
        assert_eq!(filter_column_list(&node), vec!["statecode", "new_name"]);
        assert!(filter_check(&node, Some(&types())).is_empty());
        assert_eq!(filter_check(&json!({"column": "gone", "op": "eq", "value": 1}), Some(&types())).len(), 1);
        assert_eq!(filter_check(&json!({"column": "new_rent", "op": "gt", "value": "abc"}), Some(&types())).len(), 1);
    }
}
