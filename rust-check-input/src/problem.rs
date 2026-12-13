//! What keeps a resource of the input tool from being used (`dmt/check_input/input_problem.py`,
//! doc/chk_impl_input.md#problems): said on its page and where it is chosen for a pack, never refused.
//!
//! ```text
//! problem   { level: error | warning, code, message, ...what it is about }
//! ```

use serde_json::{Map, Value, json};

use dmt_base::value::{text_of, truthy};
use dmt_check::format::{CHECK_ROW_COMPARE, CHOICE_TYPE_SET, KIND_ACTION, KIND_CHOICE_MAP, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, LOGIC_OP_LIST, LOOKUP_TYPE_SET, SIDE_LIST, filter_leaf_list, name_shown, version_plan_of};

use crate::store::text_or;

/// another resource of the workspace by its kind and id (None: not looked for)
pub type Find<'a> = Option<&'a dyn Fn(&str, &str) -> Option<Value>>;

fn problem(level: &str, code: &str, message: String, about: &[(&str, Value)]) -> Value {
    let mut out = Map::new();
    out.insert("level".into(), json!(level));
    out.insert("code".into(), json!(code));
    out.insert("message".into(), json!(message));
    for (key, value) in about {
        if !value.is_null() && value != &json!("") {
            out.insert((*key).into(), value.clone());
        }
    }
    Value::Object(out)
}

fn column_by(action: &Value, side: &str) -> Map<String, Value> {
    action[side]["table"].get("columnList").and_then(Value::as_array).into_iter().flatten().map(|column| (text_of(&column["logical"]), column.clone())).collect()
}

fn match_leaf_list(node: Option<&Value>) -> Vec<Value> {
    let Some(node) = node.filter(|one| truthy(Some(one))) else { return Vec::new() };
    if node.get("op").and_then(Value::as_str).is_some_and(|op| LOGIC_OP_LIST.contains(&op)) {
        return node.get("itemList").and_then(Value::as_array).into_iter().flatten().flat_map(|item| match_leaf_list(Some(item))).collect();
    }
    vec![node.clone()]
}

fn type_in(column: Option<&Value>, set: &[&str]) -> bool {
    column.and_then(|one| one.get("type")).and_then(Value::as_str).is_some_and(|kind| set.contains(&kind))
}

/// what an action lacks
pub fn action_problem_list(action: &Value, find: Find) -> Vec<Value> {
    let mut out = Vec::new();
    let column = |side: &str| column_by(action, side);
    let column_of = [column("source"), column("target")];
    let by_side = |side: &str| if side == "source" { &column_of[0] } else { &column_of[1] };
    let has_table = |side: &str| truthy(action[side].get("table"));
    for side in SIDE_LIST {
        if !has_table(side) {
            out.push(problem("error", "table-none", format!("the {side} table is not chosen yet"), &[("side", json!(side))]));
        } else if by_side(side).is_empty() {
            out.push(problem("warning", "column-none", format!("the {side} table has no column yet: read them from a database, or write them"), &[("side", json!(side))]));
        }
    }
    for (key, side) in [("filter", "source"), ("targetFilter", "target")] {
        for leaf in filter_leaf_list(action.get(key)) {
            let column = text_or(leaf.get("column"));
            if column.is_empty() {
                out.push(problem("error", "filter-column-none", format!("a condition of the {side} rows names no column"), &[("side", json!(side))]));
            } else if has_table(side) && !by_side(side).is_empty() && !by_side(side).contains_key(&column) {
                out.push(problem("error", "filter-column-missing", format!("a condition of the {side} rows names {column}, which its table does not have"), &[("side", json!(side)), ("column", json!(column))]));
            }
        }
    }
    if action.get("check").and_then(Value::as_str) != Some(CHECK_ROW_COMPARE) {
        return out;
    }
    let identify = &action["identify"];
    let by = identify.get("by").and_then(Value::as_str).unwrap_or("");
    if by == "key" || by == "expression" {
        let is_key = by == "key";
        let pair_list: Vec<Value> = if is_key { identify.get("columnList").and_then(Value::as_array).cloned().unwrap_or_default() } else { match_leaf_list(identify.get("expression")) };
        if pair_list.is_empty() {
            out.push(problem("error", "key-none", (if is_key { "rows found by a key name the columns of the key" } else { "rows found by an expression name at least one pair of columns" }).into(), &[]));
        }
        for one in &pair_list {
            for side in SIDE_LIST {
                let said = text_or(one.get(side));
                if said.is_empty() {
                    out.push(problem("error", "key-column-none", format!("{} names no {side} column", if is_key { "a column of the key" } else { "a pair of the expression" }), &[("side", json!(side))]));
                } else if has_table(side) && !by_side(side).is_empty() && !by_side(side).contains_key(&said) {
                    out.push(problem(
                        "error",
                        "key-column-missing",
                        format!("the {} names {said}, which the {side} table does not have", if is_key { "key" } else { "expression" }),
                        &[("side", json!(side)), ("column", json!(said))],
                    ));
                }
            }
        }
    }
    let rule_list = action.get("columnList").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut seen: Vec<(String, usize)> = Vec::new();
    let mut compared = 0;
    for (index, rule) in rule_list.iter().enumerate() {
        let source = text_or(rule.get("source"));
        let target = text_or(rule.get("target"));
        let label = if !source.is_empty() { source.clone() } else if !target.is_empty() { target.clone() } else { format!("rule {}", index + 1) };
        if !source.is_empty() {
            let count = match seen.iter_mut().find(|(one, _)| *one == source) {
                Some((_, count)) => {
                    *count += 1;
                    *count
                }
                None => {
                    seen.push((source.clone(), 1));
                    1
                }
            };
            if count == 2 {
                out.push(problem("error", "rule-twice", format!("{source} has two rules: a column of the source has one"), &[("column", json!(source)), ("side", json!("source"))]));
            }
            if has_table("source") && !by_side("source").is_empty() && !by_side("source").contains_key(&source) {
                out.push(problem("error", "rule-column-missing", format!("a rule names {source}, which the source table does not have"), &[("side", json!("source")), ("column", json!(source))]));
            }
        }
        let compare = rule.get("compare").and_then(Value::as_str).unwrap_or("");
        if compare == "ignore" {
            continue;
        }
        compared += 1;
        if target.is_empty() {
            out.push(problem("error", "rule-target-none", format!("the rule of {label} names no column of the target"), &[("column", json!(label))]));
        } else if has_table("target") && !by_side("target").is_empty() && !by_side("target").contains_key(&target) {
            out.push(problem("error", "rule-column-missing", format!("a rule names {target}, which the target table does not have"), &[("side", json!("target")), ("column", json!(target))]));
        }
        let source_column = by_side("source").get(&source);
        let target_column = by_side("target").get(&target);
        if compare == "lookup" {
            if source_column.is_some() && target_column.is_some() && !(type_in(source_column, &LOOKUP_TYPE_SET) && type_in(target_column, &LOOKUP_TYPE_SET)) {
                out.push(problem("warning", "rule-lookup-type", format!("{label} is compared as a lookup, and is not a lookup on both sides"), &[("column", json!(label))]));
            }
            let lookup = &rule["lookup"];
            if lookup.get("by").and_then(Value::as_str) == Some("record") {
                let leaf_list = match_leaf_list(lookup.get("match"));
                if leaf_list.is_empty() {
                    out.push(problem("error", "rule-record-none", format!("the lookup {label} is compared by the records it refers to, and names no pair of their columns yet"), &[("column", json!(label))]));
                } else if leaf_list.iter().any(|leaf| !truthy(leaf.get("source")) || !truthy(leaf.get("target"))) {
                    out.push(problem("error", "rule-record-open", format!("a pair of columns of the records {label} refers to is not complete"), &[("column", json!(label))]));
                }
            }
        }
        if compare == "choice" {
            let choice = &rule["choice"];
            let choice_by = choice.get("by").and_then(Value::as_str).unwrap_or("");
            if choice_by != "value" && source_column.is_some() && target_column.is_some() && !(type_in(source_column, &CHOICE_TYPE_SET) && type_in(target_column, &CHOICE_TYPE_SET)) {
                out.push(problem("warning", "rule-choice-type", format!("{label} is compared as an option set, and is not one on both sides"), &[("column", json!(label))]));
            }
            let reference = if choice_by == "map" { choice.get("map").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})) } else { json!({}) };
            if choice_by == "map" && !truthy(reference.get("ref")) && !truthy(reference.get("optionList")) {
                out.push(problem("warning", "rule-map-empty", format!("the option set mapping of {label} has no pair yet"), &[("column", json!(label))]));
            }
            if let (Some(map_id), Some(find)) = (reference.get("ref").filter(|one| truthy(Some(one))), find) {
                let map_id = text_of(map_id);
                if find(KIND_CHOICE_MAP, &map_id).is_none() {
                    let name = text_or(reference.get("name"));
                    out.push(problem(
                        "error",
                        "reference-missing",
                        format!("the option set mapping {} the rule of {label} goes through is not here", if name.is_empty() { map_id.clone() } else { name.clone() }),
                        &[("column", json!(label)), ("kind", json!(KIND_CHOICE_MAP)), ("id", json!(map_id)), ("name", reference.get("name").cloned().unwrap_or(Value::Null))],
                    ));
                }
            }
        }
    }
    if has_table("source") && has_table("target") && compared == 0 {
        out.push(problem("warning", "rule-none", "no column is compared yet: every row found is the same".into(), &[]));
    }
    out
}

fn name_or_id(reference: &Value) -> String {
    let name = text_or(reference.get("name"));
    if name.is_empty() { text_of(&reference["id"]) } else { name }
}

pub fn plan_problem_list(plan: &Value, find: Find) -> Vec<Value> {
    let mut out = Vec::new();
    let action_list = plan.get("actionList").and_then(Value::as_array).cloned().unwrap_or_default();
    if action_list.is_empty() {
        out.push(problem("warning", "action-none", "the plan has no action yet".into(), &[]));
    }
    let Some(find) = find else { return out };
    for reference in &action_list {
        let rid = text_of(&reference["id"]);
        let Some(action) = find(KIND_ACTION, &rid) else {
            out.push(problem(
                "warning",
                "reference-missing",
                format!("the action {} is not here: it is left out", name_or_id(reference)),
                &[("kind", json!(KIND_ACTION)), ("id", json!(rid)), ("name", reference.get("name").cloned().unwrap_or(Value::Null))],
            ));
            continue;
        };
        if let Some(said) = action.get("problem") {
            out.push(problem("error", "action-unread", format!("the action {}: {}", name_or_id(reference), text_of(said)), &[("kind", json!(KIND_ACTION)), ("id", json!(rid))]));
            continue;
        }
        let error_count = action_problem_list(&action, Some(find)).iter().filter(|one| one["level"] == "error").count();
        if error_count > 0 {
            let shown = name_shown(&action);
            out.push(problem(
                "error",
                "action-problem",
                format!("the action {} is not complete: {error_count} thing{} to put right", if shown.is_empty() { rid.clone() } else { shown.clone() }, if error_count > 1 { "s" } else { "" }),
                &[("kind", json!(KIND_ACTION)), ("id", json!(rid)), ("name", json!(shown)), ("count", json!(error_count))],
            ));
        }
    }
    for (side, said) in plan.get("scope").and_then(Value::as_object).into_iter().flatten() {
        for (scope_type, reference) in said.as_object().into_iter().flatten() {
            let rid = text_of(&reference["id"]);
            match find(KIND_SCOPE, &rid) {
                None => out.push(problem(
                    "warning",
                    "reference-missing",
                    format!("the scope {} of the {side} is not here: it narrows nothing", name_or_id(reference)),
                    &[("kind", json!(KIND_SCOPE)), ("id", json!(rid)), ("name", reference.get("name").cloned().unwrap_or(Value::Null)), ("side", json!(side))],
                )),
                Some(scope) if scope.get("type").and_then(Value::as_str) != Some(scope_type.as_str()) => {
                    let shown = name_shown(&scope);
                    out.push(problem(
                        "error",
                        "scope-type",
                        format!(
                            "the scope {} is a set of {}, named where the other is asked",
                            if shown.is_empty() { rid.clone() } else { shown },
                            if scope.get("type").and_then(Value::as_str) == Some("table") { "tables" } else { "option sets" }
                        ),
                        &[("kind", json!(KIND_SCOPE)), ("id", json!(rid)), ("side", json!(side))],
                    ));
                }
                Some(_) => {}
            }
        }
    }
    out
}

/// what a versioned plan lacks: what its latest version lacks; its actions are its own
pub fn versioned_plan_problem_list(resource: &Value, find: Find) -> Vec<Value> {
    let plan = version_plan_of(resource, None);
    let action_list = plan.get("actionList").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut said_plan = plan.clone();
    said_plan["actionList"] = Value::Array(action_list.iter().map(|one| json!({ "id": one["id"], "name": text_or(one.get("name")) })).collect());
    // an action is one of its own, anything else what find finds (nothing looked for: taken as there)
    let plan_find = |kind: &str, rid: &str| -> Option<Value> {
        if kind == KIND_ACTION {
            return action_list.iter().find(|one| one["id"] == rid).map(|one| {
                let mut one = one.clone();
                one["kind"] = json!(KIND_ACTION);
                one
            });
        }
        match find {
            Some(find) => find(kind, rid),
            None => Some(json!({ "kind": kind, "id": rid })),
        }
    };
    let said = plan_problem_list(&said_plan, Some(&plan_find));
    if find.is_some() {
        return said;
    }
    said.into_iter().filter(|one| !(one["code"] == "reference-missing" && one["kind"] == KIND_SCOPE) && one["code"] != "scope-type").collect()
}

pub fn scope_problem_list(scope: &Value) -> Vec<Value> {
    if truthy(scope.get("itemList")) { Vec::new() } else { vec![problem("warning", "item-none", "the scope names nothing yet: it narrows nothing".into(), &[])] }
}

pub fn choice_map_problem_list(mapping: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    let pair_list = mapping.get("optionList").and_then(Value::as_array).cloned().unwrap_or_default();
    if pair_list.is_empty() {
        out.push(problem("warning", "pair-none", "the mapping has no pair yet".into(), &[]));
    }
    let mut seen: Vec<Value> = Vec::new();
    for pair in &pair_list {
        let source = pair.get("source").cloned().unwrap_or(Value::Null);
        // python's repr tells 1 from "1" and 1 from 1.0 from True
        if seen.iter().any(|one| crate::pack::repr_same(one, &source)) {
            out.push(problem("error", "pair-twice", format!("the source value {} is mapped twice", text_of(&source)), &[("value", source.clone())]));
        }
        seen.push(source);
    }
    out
}

/// what a resource lacks, whatever its kind. A file the format refused is one error: why it is not read
pub fn problem_list_of(resource: &Value, find: Find) -> Vec<Value> {
    if let Some(said) = resource.get("problem") {
        return vec![problem("error", "unread", text_of(said), &[])];
    }
    match resource.get("kind").and_then(Value::as_str).unwrap_or("") {
        KIND_ACTION => action_problem_list(resource, find),
        KIND_PLAN => plan_problem_list(resource, find),
        KIND_VERSIONED_PLAN => versioned_plan_problem_list(resource, find),
        KIND_SCOPE => scope_problem_list(resource),
        KIND_CHOICE_MAP => choice_map_problem_list(resource),
        _ => Vec::new(),
    }
}

pub fn problem_count_of(problem_list: &[Value]) -> Value {
    json!({
        "error": problem_list.iter().filter(|one| one["level"] == "error").count(),
        "warning": problem_list.iter().filter(|one| one["level"] == "warning").count(),
    })
}
