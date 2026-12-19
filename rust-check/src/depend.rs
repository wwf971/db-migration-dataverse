//! What a check plan depends on, said by what an action names (`dmt/check/check_depend.py`): the columns an
//! action names on each side and where, what it expects of its two tables as it is written now, and an action
//! pointed at another column or table, or with the rules naming a column taken out.

use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::plan::depend::expect_update_of;
use dmt_etl::filter::filter_column_list;
use dmt_etl::op::step_list_column_list;
use dmt_logic as logic;

use crate::rule::identify_pair_list;
use dmt_check::pipeline::pipeline_column_list;

pub type Names = BTreeMap<String, BTreeMap<String, Vec<String>>>;

fn rule_columns(rule: &Value) -> [Vec<String>; 2] {
    let mut source = Vec::new();
    let mut target = Vec::new();
    if let Some(one) = rule.get("source").filter(|one| truthy(Some(one))) {
        source.push(text_of(one));
    }
    if let Some(one) = rule.get("target").filter(|one| truthy(Some(one))) {
        target.push(text_of(one));
    }
    if !logic::is_empty(rule.get("match").unwrap_or(&Value::Null)) {
        // the columns its comparisons name, each its own
        let [more_source, more_target] = pipeline_column_list(rule);
        source.extend(more_source);
        target.extend(more_target);
        return [source, target];
    }
    source.extend(step_list_column_list(list_at(rule, "stepList")));
    target.extend(step_list_column_list(list_at(rule, "targetStepList")));
    [source, target]
}

/// the columns an action names on each side, and where: { side: { column: { rule | key | filter } } }.
/// rule_list: the rules to count (those a table map means, when the action takes them from one)
pub fn action_name_list(action: &Value, rule_list: Option<&[Value]>) -> Names {
    let mut out: Names = BTreeMap::new();
    out.insert("source".into(), BTreeMap::new());
    out.insert("target".into(), BTreeMap::new());
    let mut add = |side: &str, column: &str, where_said: &str| {
        if column.is_empty() {
            return;
        }
        let list = out.entry(side.into()).or_default().entry(column.into()).or_default();
        if !list.iter().any(|one| one == where_said) {
            list.push(where_said.into());
        }
    };
    let said_rule_list = action.get("column").map(|one| list_at(one, "columnList").to_vec()).unwrap_or_default();
    for rule in rule_list.unwrap_or(&said_rule_list) {
        let [source, target] = rule_columns(rule);
        for name in source {
            add("source", &name, "rule");
        }
        for name in target {
            add("target", &name, "rule");
        }
    }
    // the columns a row is found by: of its key, or the pairs of its expression
    for one in identify_pair_list(action.get("identify").unwrap_or(&Value::Null)) {
        add("source", &one.get("source").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default(), "key");
        add("target", &one.get("target").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default(), "key");
        for name in step_list_column_list(list_at(&one, "stepList")) {
            add("source", &name, "key");
        }
    }
    for (side, key) in [("source", "filter"), ("target", "targetFilter")] {
        for name in filter_column_list(action.get(key).unwrap_or(&Value::Null)) {
            add(side, &name, "filter");
        }
    }
    out
}

/// What an action expects of its two tables, as it is written now: the expectation belongs to the side of the
/// action, not to the table it reads
pub fn expect_update(expect_before: Option<&Value>, action: &Value, table_by_side: &Map<String, Value>, rule_list: Option<&[Value]>, is_accepted: bool) -> Value {
    expect_update_of(expect_before, &action_name_list(action, rule_list), table_by_side, is_accepted)
}

fn template_rename(template: &str, before: &str, after: &str) -> String {
    template.replace(&format!("{{{before}}}"), &format!("{{{after}}}"))
}

fn step_list_rename(step_list: &[Value], before: &str, after: &str) -> Vec<Value> {
    step_list
        .iter()
        .map(|step| {
            let mut step = step.clone();
            if text_at(&step, "op") == "format" && truthy(step.get("template")) {
                step["template"] = json!(template_rename(&text_of(&step["template"]), before, after));
            }
            step
        })
        .collect()
}

/// an action with every place it names a column of one side naming another
pub fn action_column_rename(action: &Value, side: &str, before: &str, after: &str) -> Value {
    let mut out = action.clone();
    let step_key = if side == "source" { "stepList" } else { "targetStepList" };
    if out.get("column").is_some_and(|column| text_at(column, "from") != "table-map") {
        if let Some(Value::Array(rule_list)) = out.get_mut("column").and_then(|column| column.get_mut("columnList")) {
            for rule in rule_list.iter_mut() {
                if rule.get(side).and_then(Value::as_str) == Some(before) {
                    rule[side] = json!(after);
                }
                if truthy(rule.get(step_key)) {
                    let renamed = step_list_rename(list_at(rule, step_key), before, after);
                    rule[step_key] = json!(renamed);
                }
                // the comparisons of its expression
                if let Some(tree) = rule.get("match").filter(|one| !logic::is_empty(one)).cloned() {
                    rule["match"] = logic::map(&tree, &mut |leaf| {
                        let mut leaf = leaf.clone();
                        if leaf.get(side).and_then(Value::as_str) == Some(before) {
                            leaf[side] = json!(after);
                        }
                        if truthy(leaf.get(step_key)) {
                            leaf[step_key] = json!(step_list_rename(list_at(&leaf, step_key), before, after));
                        }
                        leaf
                    });
                }
            }
        }
    }
    if out.get("identify").is_some_and(|identify| text_at(identify, "from") != "table-map") {
        let rename_pair = |one: &Value| {
            let mut one = one.clone();
            if one.get(side).and_then(Value::as_str) == Some(before) {
                one[side] = json!(after);
            }
            if side == "source" && truthy(one.get("stepList")) {
                let renamed = step_list_rename(list_at(&one, "stepList"), before, after);
                one["stepList"] = json!(renamed);
            }
            one
        };
        let identify = out["identify"].clone();
        match text_at(&identify, "by") {
            "key" => out["identify"]["columnList"] = json!(list_at(&identify, "columnList").iter().map(rename_pair).collect::<Vec<_>>()),
            "expression" => out["identify"]["expression"] = logic::map(identify.get("expression").unwrap_or(&Value::Null), &mut |leaf| rename_pair(leaf)),
            _ => {}
        }
    }
    let key = if side == "source" { "filter" } else { "targetFilter" };
    if let Some(node) = out.get(key).filter(|node| !logic::is_empty(node)).cloned() {
        out[key] = logic::map(&node, &mut |leaf| {
            let mut leaf = leaf.clone();
            if leaf.get("column").and_then(Value::as_str) == Some(before) {
                leaf["column"] = json!(after);
            }
            leaf
        });
    }
    if let Some(Value::Object(column)) = out.get_mut("expect").and_then(|expect| expect.get_mut(side)).and_then(|side| side.get_mut("column")) {
        column.remove(before);
    }
    out
}

/// an action reading another table (or another version of it) on one side
pub fn action_table_rename(action: &Value, side: &str, table_id: &str, version: i64) -> Value {
    let mut out = action.clone();
    out[side] = json!({ "table": table_id, "version": version });
    out
}

/// the rules of an action naming a column of one side taken out; a key or a condition naming it is not
pub fn action_column_drop(action: &Value, side: &str, column: &str) -> Value {
    let mut out = action.clone();
    if out.get("column").is_some_and(|said| text_at(said, "from") != "table-map") {
        let index = if side == "source" { 0 } else { 1 };
        let kept: Vec<Value> = out["column"].get("columnList").and_then(Value::as_array).cloned().unwrap_or_default().into_iter().filter(|rule| !rule_columns(rule)[index].iter().any(|one| one == column)).collect();
        out["column"]["columnList"] = json!(kept);
    }
    out
}
