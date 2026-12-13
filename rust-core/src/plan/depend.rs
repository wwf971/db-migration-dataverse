//! What a plan depends on, declared by name, whatever kind of plan it is (doc/dmt_core_plan.md#dependencies),
//! as python says it (`dmt/plan/plan_depend.py`): what a user of two tables expects of them, held against
//! what it finds; what is not found as expected an abnormality, never an error.
//!
//! ```text
//! an expectation   { side: { table: { logical, name? }, column: { logical: { name, type, choice?, targetList? } } } }
//! an abnormality   { kind, effect: run | action | rule | none, message, param?, side?, table?, tableId?, … }
//! ```

use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

use dmt_base::value::{list_at, text_at, text_of, truthy};

pub const SIDE_LIST: [&str; 2] = ["source", "target"];
const COLUMN_EXPECT_KEY_LIST: [&str; 3] = ["type", "choice", "targetList"];
pub const EFFECT_LIST: [&str; 4] = ["run", "action", "rule", "none"];
pub const ABNORMAL_KIND_LIST: [&str; 14] = [
    "binding-none", "binding-missing", "through-missing", "table-missing", "version-missing", "table-map-missing", "column-missing", "table-changed", "column-changed", "choice-missing", "choice-map-missing",
    "scope-missing", "table-not-read", "table-differs",
];

/// what is expected of a table: its logical name and its display name
pub fn table_expect_of(table: Option<&Value>, logical: &str) -> Value {
    let mut out = Map::new();
    let said = table.map(|one| text_at(one, "logical")).filter(|one| !one.is_empty()).unwrap_or(logical);
    out.insert("logical".into(), json!(said));
    if let Some(table) = table.filter(|one| truthy(Some(one))) {
        out.insert("name".into(), json!(text_at(table, "name")));
    }
    Value::Object(out)
}

/// what a column is expected to be: its display name, its type, its option set, the tables a lookup
/// refers to; {} when it was never found
pub fn column_expect_of(column: Option<&Value>) -> Value {
    let Some(column) = column.filter(|one| truthy(Some(one))) else { return json!({}) };
    let mut out = Map::new();
    out.insert("name".into(), json!(text_at(column, "name")));
    out.insert("type".into(), json!(text_at(column, "type")));
    if let Some(choice) = column.get("choice").filter(|one| truthy(Some(one))) {
        out.insert("choice".into(), choice.clone());
    }
    if let Some(target) = column.get("targetList").filter(|one| truthy(Some(one))) {
        out.insert("targetList".into(), target.clone());
    }
    Value::Object(out)
}

fn text_or_empty(value: Option<&Value>) -> Value {
    match value {
        Some(one) if truthy(Some(one)) => one.clone(),
        _ => json!(""),
    }
}

fn sorted_list(value: Option<&Value>) -> Vec<Value> {
    let mut list: Vec<Value> = value.and_then(Value::as_array).cloned().unwrap_or_default();
    list.sort_by_key(text_of);
    list
}

/// how a column found differs from what was expected of it: [{ key, expected, found }]; an expectation that
/// says nothing of a key (never found) differs in nothing
pub fn column_change_list(expected: &Value, found: &Value) -> Vec<Value> {
    if expected.get("type").is_none() {
        return Vec::new();
    }
    let mut out = Vec::new();
    for key in COLUMN_EXPECT_KEY_LIST {
        let (before, after) = if key == "targetList" {
            (json!(sorted_list(expected.get(key))), json!(sorted_list(found.get(key))))
        } else {
            (text_or_empty(expected.get(key)), text_or_empty(found.get(key)))
        };
        if before != after {
            let or_none = |value: Value| if truthy(Some(&value)) { value } else { Value::Null };
            out.push(json!({ "key": key, "expected": or_none(before), "found": or_none(after) }));
        }
    }
    out
}

/// What a user of two tables expects of them, as it is written now (python's expect_update_of). names: the
/// columns it names on each side; table_by_side: the definition each side reads now
pub fn expect_update_of(expect_before: Option<&Value>, names: &BTreeMap<String, BTreeMap<String, Vec<String>>>, table_by_side: &Map<String, Value>, is_accepted: bool) -> Value {
    let mut out = Map::new();
    for side in SIDE_LIST {
        let table = table_by_side.get(side).filter(|one| !one.is_null());
        let before = expect_before.and_then(|one| one.get(side)).cloned().unwrap_or_else(|| json!({}));
        let has_table_before = before.get("table").is_some_and(|table| truthy(table.get("logical")));
        let table_expect = if has_table_before && !(is_accepted && table.is_some()) { before["table"].clone() } else { table_expect_of(table, "") };
        let column_before = before.get("column").cloned().unwrap_or_else(|| json!({}));
        let column_by: Map<String, Value> = table.map(|one| list_at(one, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect()).unwrap_or_default();
        let mut column = Map::new();
        for name in names.get(side).map(|by| by.keys().cloned().collect::<Vec<_>>()).unwrap_or_default() {
            let found = column_by.get(&name);
            let said_before = column_before.get(&name).filter(|one| truthy(Some(one)));
            let value = match found {
                Some(found) if is_accepted || said_before.is_none() => column_expect_of(Some(found)),
                _ => said_before.cloned().unwrap_or_else(|| json!({})),
            };
            column.insert(name, value);
        }
        out.insert(side.into(), json!({ "table": table_expect, "column": column }));
    }
    Value::Object(out)
}

/// an abnormality: { kind, effect, message, …what it is about, those of no value left out }
pub fn abnormal(kind: &str, effect: &str, message: &str, detail: Vec<(&str, Value)>) -> Value {
    let mut out = Map::new();
    out.insert("kind".into(), json!(kind));
    out.insert("effect".into(), json!(effect));
    out.insert("message".into(), json!(message));
    for (key, value) in detail {
        if !value.is_null() {
            out.insert(key.into(), value);
        }
    }
    Value::Object(out)
}

/// one thing found not as expected, whoever meets it: its kind and what it names
pub fn abnormal_id_of(one: &Value) -> String {
    ["kind", "param", "tableId", "table", "version", "column", "choice", "choiceMap", "tableMap"]
        .iter()
        .map(|key| match one.get(*key) {
            Some(value) if truthy(Some(value)) => text_of(value),
            _ => String::new(),
        })
        .collect::<Vec<_>>()
        .join(":")
}

fn effect_rank(effect: &str) -> usize {
    EFFECT_LIST.iter().position(|one| *one == effect).unwrap_or(EFFECT_LIST.len())
}

/// the abnormalities met, each thing once with every one who meets it ({who}List), the gravest effect first
pub fn abnormality_group_list(abnormal_list: &[Value], who: &str) -> Vec<Value> {
    let list_key = format!("{who}List");
    let name_key = format!("{who}Name");
    let mut by_id: Map<String, Value> = Map::new();
    for one in abnormal_list {
        let key = abnormal_id_of(one);
        let effect = text_at(one, "effect").to_string();
        if !by_id.contains_key(&key) {
            let mut group: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(name, _)| ![who, name_key.as_str(), "where", "effect", "side"].contains(&name.as_str())).map(|(name, value)| (name.clone(), value.clone())).collect();
            group.insert("id".into(), json!(key));
            group.insert("effect".into(), json!(effect));
            group.insert(list_key.clone(), json!([]));
            group.insert("sideList".into(), json!([]));
            by_id.insert(key.clone(), Value::Object(group));
        }
        let group = by_id.get_mut(&key).expect("the group made above");
        if effect_rank(&effect) < effect_rank(text_at(group, "effect")) {
            group["effect"] = json!(effect);
        }
        let side = one.get("side").filter(|value| truthy(Some(value))).cloned();
        if let Some(side) = &side {
            if let Some(Value::Array(side_list)) = group.get_mut("sideList") {
                if !side_list.contains(side) {
                    side_list.push(side.clone());
                }
            }
        }
        if let Some(by) = one.get(who).filter(|value| truthy(Some(value))) {
            if let Some(Value::Array(member_list)) = group.get_mut(&list_key) {
                if !member_list.iter().any(|each| each.get("id") == Some(by) && each.get("side") == side.as_ref()) {
                    let mut member = Map::new();
                    member.insert("id".into(), by.clone());
                    member.insert("name".into(), one.get(&name_key).filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| by.clone()));
                    member.insert("effect".into(), json!(effect));
                    if let Some(side) = &side {
                        member.insert("side".into(), side.clone());
                    }
                    if let Some(at) = one.get("where").filter(|value| truthy(Some(value))) {
                        member.insert("where".into(), at.clone());
                    }
                    member_list.push(Value::Object(member));
                }
            }
        }
    }
    let mut out: Vec<Value> = by_id.into_iter().map(|(_, group)| group).collect();
    out.sort_by_key(|group| {
        let kind = text_at(group, "kind");
        let text = |key: &str| group.get(key).filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default();
        (effect_rank(text_at(group, "effect")), ABNORMAL_KIND_LIST.iter().position(|one| *one == kind).unwrap_or(99), text("param"), text("table"), text("column"))
    });
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_column_differs_in_its_type_choice_and_targets_alone() {
        let expected = json!({ "name": "A", "type": "Lookup", "targetList": ["b", "a"] });
        assert_eq!(column_change_list(&expected, &json!({ "name": "Other", "type": "Lookup", "targetList": ["a", "b"] })), Vec::<Value>::new());
        assert_eq!(column_change_list(&expected, &json!({ "type": "String" })), vec![json!({ "key": "type", "expected": "Lookup", "found": "String" }), json!({ "key": "targetList", "expected": ["a", "b"], "found": null })]);
        assert_eq!(column_change_list(&json!({}), &json!({ "type": "String" })), Vec::<Value>::new());
    }

    #[test]
    fn abnormalities_are_gathered_gravest_first() {
        let list = vec![
            abnormal("column-missing", "rule", "m1", vec![("param", json!("source")), ("column", json!("x")), ("action", json!("a1")), ("actionName", json!("A")), ("side", json!("source")), ("where", json!("w"))]),
            abnormal("column-missing", "action", "m1", vec![("param", json!("source")), ("column", json!("x")), ("action", json!("a2")), ("side", json!("source"))]),
            abnormal("binding-none", "run", "m2", vec![("param", json!("target"))]),
        ];
        let group = abnormality_group_list(&list, "action");
        assert_eq!(group.len(), 2);
        assert_eq!(group[0]["kind"], json!("binding-none"));
        assert_eq!(group[1]["effect"], json!("action"));
        assert_eq!(group[1]["actionList"].as_array().unwrap().len(), 2);
        assert_eq!(group[1]["id"], json!("column-missing:source::::x:::"));
    }
}
