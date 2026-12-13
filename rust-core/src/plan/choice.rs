//! The option set mappings of a plan (doc/dmt_core_plan.md#option-set-mappings), as python's
//! `dmt/plan/plan_choice.py`: an option set of one database parameter written as one of another, value to
//! value.
//!
//! ```text
//! { key, name, source: { param, choice }, target: { param, choice },
//!   optionList: [{ source: value, target: value | null }], onMissing: fail | null | keep }
//! ```

use serde_json::{Map, Value, json};

use dmt_base::value::{list_at, text_at, text_of};

use crate::ids::slug_from;

pub const ON_MISSING_LIST: [&str; 3] = ["fail", "null", "keep"];

fn label_of(option: &Value) -> String {
    match option.get("label") {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(text)) => text.trim().to_lowercase(),
        Some(other) => text_of(other).trim().to_lowercase(),
    }
}

/// options of the source paired with those of the target: the same value, else the same label
pub fn option_pair(source_choice: &Value, target_choice: &Value) -> Vec<Value> {
    let target_list = list_at(target_choice, "optionList");
    let target_value: Vec<&Value> = target_list.iter().map(|option| option.get("value").unwrap_or(&Value::Null)).collect();
    // by label, the last of a label winning, as a dict keeps it
    let mut target_by_label: Map<String, Value> = Map::new();
    for option in target_list {
        target_by_label.insert(label_of(option), option.get("value").cloned().unwrap_or(Value::Null));
    }
    list_at(source_choice, "optionList")
        .iter()
        .map(|option| {
            let value = option.get("value").cloned().unwrap_or(Value::Null);
            if target_value.iter().any(|one| python_equal(one, &value)) {
                json!({ "source": value, "target": value })
            } else {
                json!({ "source": value, "target": target_by_label.get(&label_of(option)).cloned().unwrap_or(Value::Null) })
            }
        })
        .collect()
}

/// two values equal as python's == holds them (1 == 1.0, True == 1)
pub fn python_equal(one: &Value, two: &Value) -> bool {
    match (one, two) {
        (Value::Number(a), Value::Number(b)) => a.as_f64() == b.as_f64(),
        (Value::Bool(a), Value::Number(b)) | (Value::Number(b), Value::Bool(a)) => b.as_f64() == Some(if *a { 1.0 } else { 0.0 }),
        _ => one == two,
    }
}

/// a mapping of two option sets proposed: its pairs by value, then by label
pub fn choice_map_build(name: &str, source_choice: &Value, target_choice: &Value, source_param: &str, target_param: &str) -> Value {
    let side = |choice: &Value, param: &str| {
        let mut out = Map::new();
        out.insert("choice".into(), json!(text_at(choice, "name")));
        if !param.is_empty() {
            out.insert("param".into(), json!(param));
        }
        Value::Object(out)
    };
    json!({ "name": name, "source": side(source_choice, source_param), "target": side(target_choice, target_param), "optionList": option_pair(source_choice, target_choice), "onMissing": "fail" })
}

/// the key of a mapping made for an option set: its name as a slug
pub fn map_id_of(name: &str) -> String {
    slug_from(&name.replace('_', "-"), "map")
}

/// what a mapping says that the option sets it names do not have: [{ level, message }]
pub fn option_problem_list(one: &Value, source: Option<&Value>, target: Option<&Value>) -> Vec<Value> {
    let mut out = Vec::new();
    let target_value: Vec<Value> = target.map(|target| list_at(target, "optionList").iter().map(|option| option.get("value").cloned().unwrap_or(Value::Null)).collect()).unwrap_or_default();
    let mut mapped: Vec<Value> = Vec::new();
    for pair in list_at(one, "optionList") {
        let source_value = pair.get("source").cloned().unwrap_or(Value::Null);
        mapped.push(source_value.clone());
        let target_said = pair.get("target").cloned().unwrap_or(Value::Null);
        if target.is_some() && !target_said.is_null() && !target_value.iter().any(|one| python_equal(one, &target_said)) {
            out.push(json!({ "level": "error", "message": format!("{} maps to {}, which the target option set lacks", text_of(&source_value), text_of(&target_said)) }));
        }
    }
    if let Some(source) = source {
        let lacking: Vec<Value> = list_at(source, "optionList").iter().map(|option| option.get("value").cloned().unwrap_or(Value::Null)).filter(|value| !mapped.iter().any(|one| python_equal(one, value))).collect();
        let on_missing = Some(text_at(one, "onMissing")).filter(|one| !one.is_empty()).unwrap_or("fail");
        if !lacking.is_empty() && on_missing == "fail" {
            out.push(json!({ "level": "warning", "message": format!("values of the source not mapped (a record holding one fails): {}", lacking.iter().take(8).map(text_of).collect::<Vec<_>>().join(", ")) }));
        }
    }
    out
}
