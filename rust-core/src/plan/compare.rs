//! Two versions of a plan compared (doc/dmt_core_plan.md#two-versions-compared), whatever kind of plan it
//! is, as python's `dmt/plan/plan_compare.py`: the comparison itself is `doc_diff`; what is said here is
//! what a plan is made of: which of its lists hold items found by a key (its tables by their ids, the
//! columns of a table by their logical names, the rules of an action by their columns), what an item of
//! the list of what reads its tables (its actions, its table maps) is about (its two tables), and how it
//! is called.
//!
//! ```text
//! plan_compare(store, kind, user_key, id, before, after, context)   two versions of a plan, by id,
//!                                                                  number (v2), alias; `unsaved`: the
//!                                                                  plan as read now
//! ```
//!
//! The answer: { before: version, after: version, itemKey, text, part, itemList, count }, each version
//! { number, versionId?, alias?, time?, note?, isLocked?, isUnsaved? }.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, text_of, truthy};
use dmt_base::yaml_dump::yaml_dump_block;

use crate::doc_diff::{ItemSide, ItemsOf, document_compare};
use crate::plan::choice::python_equal;
use crate::plan::document::{PlanDocument, PlanKind};
use crate::plan::table::python_str;
use crate::resource::Store;

/// a version named so is the plan as it is read now, its changes not saved included
pub const UNSAVED: &str = "unsaved";

fn get_or_null(one: &Value, key: &str) -> Value {
    one.get(key).cloned().unwrap_or(Value::Null)
}

fn id_key(one: &Value) -> Value {
    if one.is_object() { get_or_null(one, "id") } else { Value::Null }
}

fn number_key(one: &Value) -> Value {
    if one.is_object() { get_or_null(one, "number") } else { Value::Null }
}

fn logical_key(one: &Value) -> Value {
    if one.is_object() { get_or_null(one, "logical") } else { Value::Null }
}

/// a rule of a column found by its column: the source, or for a constant the target
fn rule_key(rule: &Value) -> Value {
    if !rule.is_object() {
        return Value::Null;
    }
    if let Some(source) = rule.get("source").filter(|one| truthy(Some(one))) {
        return source.clone();
    }
    match rule.get("target").filter(|one| truthy(Some(one))) {
        Some(target) => json!(format!("→ {}", python_str(Some(target)))),
        None => Value::Null,
    }
}

fn pair_key(pair: &Value) -> Value {
    if pair.is_object() { json!([get_or_null(pair, "source"), get_or_null(pair, "target")]) } else { Value::Null }
}

fn choice_key(one: &Value) -> Value {
    if one.is_object() && truthy(one.get("param")) {
        json!([get_or_null(one, "param"), get_or_null(one, "name")])
    } else if one.is_object() {
        get_or_null(one, "name")
    } else {
        Value::Null
    }
}

fn map_key(one: &Value) -> Value {
    if one.is_object() { get_or_null(one, "key") } else { Value::Null }
}

/// the options of an option set by their values; the pairs of a mapping by the value of the source
fn option_key(one: &Value) -> Value {
    match one.as_object() {
        Some(map) if map.contains_key("value") => map["value"].clone(),
        Some(_) => get_or_null(one, "source"),
        None => Value::Null,
    }
}

/// the key the items of a list of a plan are found by, by where the list stands; None: by their place.
/// Said once for every kind of plan and for the format of the input tool, which name these lists alike
pub fn plan_list_key_of(path: &[String]) -> Option<fn(&Value) -> Value> {
    let last = path.last()?.as_str();
    let before = if path.len() > 1 { Some(path[path.len() - 2].as_str()) } else { None };
    if matches!(last, "paramList" | "tableList" | "tableMapList" | "manualList") || (last == "actionList" && path.len() > 1) {
        return Some(id_key);
    }
    match last {
        "versionList" => Some(number_key),
        "columnList" => {
            if matches!(before, Some("definition" | "table")) || (path.len() > 2 && path[path.len() - 3] == "referredList") {
                Some(logical_key)
            } else if before == Some("identify") {
                Some(pair_key)
            } else {
                // the rules of an action (its own list, or under column of a check action), of a table map
                Some(rule_key)
            }
        }
        "referredList" => Some(logical_key),
        "choiceList" => Some(choice_key),
        "choiceMapList" => Some(map_key),
        "optionList" => Some(option_key),
        "groupList" => Some(id_key),
        _ => None,
    }
}

/// a version as the lines it is compared by: its YAML, keys in the order the document writes them, a text
/// of several lines a block of them
pub fn dump_text(document: &Value) -> String {
    yaml_dump_block(document)
}

/// Two documents of a plan compared (doc_diff::document_compare), what an item is about and how it is
/// called asked of the document it stands in (key_of(document, item), label_of(document, item))
pub fn document_versions_compare(before: &Value, after: &Value, item_key: &str, key_of: fn(&Value, &Value) -> Value, label_of: fn(&Value, &Value) -> String, context: Option<usize>) -> Value {
    let items_of = |document: &Value| -> (Vec<Value>, Vec<Value>, Vec<Value>, Vec<String>) {
        let item: Vec<Value> = list_at(document, item_key).to_vec();
        let id = item.iter().map(id_key).collect();
        let key = item.iter().map(|one| key_of(document, one)).collect();
        let label = item.iter().map(|one| label_of(document, one)).collect();
        (item, id, key, label)
    };
    let (item_a, id_a, key_a, label_a) = items_of(before);
    let (item_b, id_b, key_b, label_b) = items_of(after);
    let items_before = ItemsOf { side: ItemSide { item: &item_a, id: id_a, key: key_a }, label: label_a };
    let items_after = ItemsOf { side: ItemSide { item: &item_b, id: id_b, key: key_b }, label: label_b };
    document_compare(before, after, item_key, &items_before, &items_after, dump_text, Some(&plan_list_key_of), context)
}

// ---------- a PlanDocument (a migration check plan, a migration plan)

/// the logical name of the table of the plan a side of a user reads (the version it names, else the latest)
fn table_logical(document: &Value, side: Option<&Value>) -> String {
    let Some(side) = side.filter(|one| one.is_object()) else { return String::new() };
    let Some(table) = list_at(document, "tableList").iter().find(|one| python_equal(&get_or_null(one, "id"), &get_or_null(side, "table"))) else {
        return side.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    };
    let version_list = list_at(table, "versionList");
    let wanted = get_or_null(side, "version");
    let version = version_list.iter().find(|one| python_equal(&get_or_null(one, "number"), &wanted)).or(version_list.last());
    version.and_then(|one| one.get("definition")).filter(|one| truthy(Some(one))).and_then(|one| one.get("logical")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// what a user of the tables of a plan is about: its two tables (what it does with them may change)
pub fn user_key(document: &Value, user: &Value) -> Value {
    json!([table_logical(document, user.get("source")), table_logical(document, user.get("target"))])
}

pub fn user_label(document: &Value, user: &Value) -> String {
    if let Some(name) = user.get("name").filter(|one| truthy(Some(one))) {
        return text_of(name);
    }
    let (source, target) = (table_logical(document, user.get("source")), table_logical(document, user.get("target")));
    if !source.is_empty() || !target.is_empty() {
        let or_dots = |text: &str| if text.is_empty() { "…".to_string() } else { text.to_string() };
        format!("{} → {}", or_dots(&source), or_dots(&target))
    } else {
        user.get("id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
    }
}

/// a version as a comparison says which it is
fn version_said(version: &Value, plan: &PlanDocument, store: &Store) -> Value {
    if truthy(version.get("isUnsaved")) {
        let info = plan.version_info(store);
        return json!({ "isUnsaved": true, "number": info.get("number").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0)) });
    }
    let mut out = Map::new();
    for key in ["versionId", "number", "time", "note", "alias", "isLocked"] {
        if let Some(value) = version.get(key) {
            out.insert(key.into(), value.clone());
        }
    }
    Value::Object(out)
}

/// Two versions of a plan compared: before and after named by id, v{number}, alias, or `unsaved` (the
/// plan as read now). after not said: the version read (its changes not saved, when it has some); before
/// not said: the version before after. user_key: where what reads its tables is kept in its document
pub fn plan_compare(store: &Store, kind: &'static PlanKind, item_key: &str, pid: &str, before: &str, after: &str, context: Option<usize>) -> Result<Value> {
    let plan = PlanDocument::open(store, kind, pid, "")?;
    let version_list = plan.version_list(store);
    let head = version_list.iter().find(|one| truthy(one.get("isHead"))).or(version_list.last()).cloned();
    let unsaved = json!({ "isUnsaved": true });
    let resolve = |said: &str, default: Option<Value>| -> Result<Option<Value>> {
        let text = said.trim();
        if text == UNSAVED {
            return Ok(Some(unsaved.clone()));
        }
        if text.is_empty() {
            return Ok(default);
        }
        let version_id = plan.version_id_of(store, text)?;
        Ok(version_list.iter().find(|one| one.get("versionId").and_then(Value::as_str) == Some(version_id.as_str())).cloned())
    };
    let after_version = resolve(after, if plan.is_dirty { Some(unsaved.clone()) } else { head.clone() })?.ok_or_else(|| invalid("the plan has no version to compare"))?;
    let default_before = if truthy(after_version.get("isUnsaved")) {
        head.clone()
    } else {
        let number = after_version.get("number").and_then(Value::as_i64).unwrap_or(0);
        Some(version_list.iter().find(|one| one.get("number").and_then(Value::as_i64) == Some(number - 1)).cloned().unwrap_or_else(|| after_version.clone()))
    };
    let before_version = resolve(before, default_before)?.ok_or_else(|| invalid("the plan has no version to compare"))?;
    let document_of = |version: &Value| -> Result<Value> {
        if truthy(version.get("isUnsaved")) {
            return Ok((kind.document_of)(&plan.data));
        }
        let read = PlanDocument::open(store, kind, pid, version.get("versionId").and_then(Value::as_str).unwrap_or(""))?;
        Ok((kind.document_of)(&read.data))
    };
    let answer = document_versions_compare(&document_of(&before_version)?, &document_of(&after_version)?, item_key, user_key, user_label, context);
    let mut out = Map::new();
    out.insert("before".into(), version_said(&before_version, &plan, store));
    out.insert("after".into(), version_said(&after_version, &plan, store));
    out.insert("itemKey".into(), json!(item_key));
    for (key, value) in answer.as_object().into_iter().flatten() {
        out.insert(key.clone(), value.clone());
    }
    Ok(Value::Object(out))
}
