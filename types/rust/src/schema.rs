//! The schema of a type (../../README.md#the-schema): what data of a type must hold, in a small fixed part of JSON
//! Schema and one keyword of its own, `$type` (the value at this place is of another type). As python's
//! `type_schema.py` answers, word for word.
//!
//! ```text
//! schema_keyword_problem(schema)     the first thing a schema says outside the language, in words; '' when it holds
//! schema_check(schema, value, at, part_check)   the problems of a value against a schema, each at its place:
//!                                    [{ at, message }]; part_check(ref, value, at) answers those of a part
//! schema_part_list(schema)           the places a schema gives to another type: [{ at, type }], `*` for every
//!                                    element of a list and every value of a map
//! place_value_list(value, at)        the values of a value at a place: [{ at, value }]
//! ```
//!
//! A place is written as a path from the top of the value: '' the value itself, /address, /lineList/2/product.

use serde_json::{Map, Value, json};

pub const TYPE_NAME_LIST: [&str; 7] = ["object", "array", "string", "number", "integer", "boolean", "null"];
pub const KEYWORD_LIST: [&str; 17] = [
    "type", "properties", "required", "additionalProperties", "items", "minItems", "maxItems", "enum", "const", "pattern", "minLength", "maxLength", "minimum",
    "maximum", "anyOf", "description", "$type",
];
pub const EVERY: &str = "*";

pub fn place_join(at: &str, key: &str) -> String {
    format!("{at}/{key}")
}

fn is_number(value: &Value) -> bool {
    value.is_number()
}

fn is_whole(value: &Value) -> bool {
    match value {
        Value::Number(number) => number.is_i64() || number.is_u64() || number.as_f64().is_some_and(|one| one.fract() == 0.0 && one.is_finite()),
        _ => false,
    }
}

fn name_of(value: &Value) -> &'static str {
    match value {
        Value::Null => "null",
        Value::Bool(_) => "boolean",
        Value::Object(_) => "object",
        Value::Array(_) => "array",
        Value::String(_) => "string",
        Value::Number(_) => {
            if is_whole(value) {
                "integer"
            } else {
                "number"
            }
        }
    }
}

fn is_of_name(value: &Value, name: &str) -> bool {
    match name {
        "number" => is_number(value),
        "integer" => is_number(value) && is_whole(value),
        _ => name_of(value) == name,
    }
}

/// a number as python says it (str): 3, 2.5, 2.0
pub fn number_text(value: &Value) -> String {
    match value {
        Value::Number(number) if number.is_i64() || number.is_u64() => number.to_string(),
        Value::Number(number) => {
            let float = number.as_f64().unwrap_or(0.0);
            if float.fract() == 0.0 && float.is_finite() && float.abs() < 1e16 { format!("{float:.1}") } else { float.to_string() }
        }
        _ => String::new(),
    }
}

/// a value as python's str says it (where a message names a value it holds)
pub fn value_text(value: &Value) -> String {
    match value {
        Value::String(text) => text.clone(),
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Number(_) => number_text(value),
        other => other.to_string(),
    }
}

/// a value as a message says it: short, a text in quotes
fn said(value: &Value) -> String {
    match value {
        Value::String(text) => {
            if text.chars().count() <= 40 {
                format!("\"{text}\"")
            } else {
                format!("\"{}...\"", text.chars().take(37).collect::<String>())
            }
        }
        Value::Null => "null".into(),
        Value::Bool(one) => if *one { "true".into() } else { "false".into() },
        Value::Object(_) => "a map".into(),
        Value::Array(_) => "a list".into(),
        Value::Number(_) => number_text(value),
    }
}

fn number_of(value: &Value) -> Option<f64> {
    match value {
        Value::Number(number) => number.as_f64(),
        Value::Bool(one) => Some(if *one { 1.0 } else { 0.0 }),
        _ => None,
    }
}

/// two values equal as python's == holds them: 1 == 1.0, True == 1, maps and lists of equal values
pub fn py_eq(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Number(_) | Value::Bool(_), Value::Number(_)) | (Value::Number(_), Value::Bool(_)) => number_of(a) == number_of(b),
        (Value::Array(one), Value::Array(two)) => one.len() == two.len() && one.iter().zip(two).all(|(x, y)| py_eq(x, y)),
        (Value::Object(one), Value::Object(two)) => one.len() == two.len() && one.iter().all(|(key, x)| two.get(key).is_some_and(|y| py_eq(x, y))),
        _ => a == b,
    }
}

fn article(name: &str) -> String {
    if name == "null" {
        return name.into();
    }
    let first = name.chars().next().unwrap_or('x');
    format!("{}{name}", if "aeiou".contains(first) { "an " } else { "a " })
}

fn whole_at_least_zero(value: &Value) -> bool {
    value.as_i64().is_some_and(|one| one >= 0) || value.as_u64().is_some()
}

pub fn regex_of(pattern: &str) -> Option<fancy_regex::Regex> {
    fancy_regex::Regex::new(pattern).ok()
}

pub fn schema_keyword_problem(schema: &Value, at: &str) -> String {
    let where_ = if at.is_empty() { "the schema".to_string() } else { at.to_string() };
    let Some(map) = schema.as_object() else { return format!("{where_} is no map of keywords") };
    for key in map.keys() {
        if !KEYWORD_LIST.contains(&key.as_str()) {
            return format!("{where_} says {key}, which is no keyword of the schema language ({})", KEYWORD_LIST.join(", "));
        }
    }
    if let Some(named) = map.get("$type") {
        if named.as_str().is_none_or(str::is_empty) {
            return format!("{where_}: $type names a type, as id/version");
        }
        let other: Vec<&str> = map.keys().map(String::as_str).filter(|key| *key != "$type" && *key != "description").collect();
        if !other.is_empty() {
            return format!("{where_}: a place given to another type ($type) says nothing else of it ({})", other.join(", "));
        }
        return String::new();
    }
    if let Some(said) = map.get("type").filter(|one| !one.is_null()) {
        let name_list: Vec<&Value> = match said {
            Value::Array(list) => list.iter().collect(),
            one => vec![one],
        };
        if name_list.iter().any(|name| name.as_str().is_none_or(|name| !TYPE_NAME_LIST.contains(&name))) {
            return format!("{where_}: type is one of {}, or a list of them", TYPE_NAME_LIST.join(", "));
        }
    }
    if let Some(properties) = map.get("properties") {
        let Some(properties) = properties.as_object() else { return format!("{where_}: properties is a map of keys") };
        for (key, one) in properties {
            let problem = schema_keyword_problem(one, &format!("{at}/properties/{key}"));
            if !problem.is_empty() {
                return problem;
            }
        }
    }
    if let Some(required) = map.get("required") {
        if !required.as_array().is_some_and(|list| list.iter().all(Value::is_string)) {
            return format!("{where_}: required is a list of keys");
        }
    }
    if let Some(extra) = map.get("additionalProperties").filter(|one| !one.is_null() && !one.is_boolean()) {
        let problem = schema_keyword_problem(extra, &format!("{at}/additionalProperties"));
        if !problem.is_empty() {
            return problem;
        }
    }
    if let Some(items) = map.get("items") {
        let problem = schema_keyword_problem(items, &format!("{at}/items"));
        if !problem.is_empty() {
            return problem;
        }
    }
    if let Some(any_of) = map.get("anyOf") {
        let Some(list) = any_of.as_array().filter(|list| !list.is_empty()) else { return format!("{where_}: anyOf is a list of shapes") };
        for (index, one) in list.iter().enumerate() {
            let problem = schema_keyword_problem(one, &format!("{at}/anyOf/{index}"));
            if !problem.is_empty() {
                return problem;
            }
        }
    }
    if map.get("enum").is_some_and(|one| !one.is_array()) {
        return format!("{where_}: enum is a list of values");
    }
    if let Some(pattern) = map.get("pattern") {
        if pattern.as_str().and_then(regex_of).is_none() {
            return format!("{where_}: pattern is no regular expression");
        }
    }
    for key in ["minItems", "maxItems", "minLength", "maxLength"] {
        if map.get(key).is_some_and(|one| !whole_at_least_zero(one)) {
            return format!("{where_}: {key} is a whole number, 0 or more");
        }
    }
    for key in ["minimum", "maximum"] {
        if map.get(key).is_some_and(|one| !is_number(one)) {
            return format!("{where_}: {key} is a number");
        }
    }
    String::new()
}

/// a problem: { at, message }, and what a part check adds (code, type)
pub type PartCheck<'a> = dyn Fn(&str, &Value, &str) -> Vec<Value> + 'a;

fn problem(at: &str, message: String) -> Value {
    json!({ "at": at, "message": message })
}

pub fn schema_check(schema: &Value, value: &Value, at: &str, part_check: Option<&PartCheck>) -> Vec<Value> {
    let empty = Map::new();
    let map = schema.as_object().unwrap_or(&empty);
    let mut out: Vec<Value> = Vec::new();
    if let Some(named) = map.get("$type") {
        return part_check.map(|check| check(named.as_str().unwrap_or(""), value, at)).unwrap_or_default();
    }
    if let Some(said_type) = map.get("type").filter(|one| !one.is_null()) {
        let name_list: Vec<&str> = match said_type {
            Value::Array(list) => list.iter().filter_map(Value::as_str).collect(),
            one => one.as_str().into_iter().collect(),
        };
        if !name_list.iter().any(|name| is_of_name(value, name)) {
            let wanted: Vec<String> = name_list.iter().map(|name| if *name == "null" { "null".to_string() } else { article(name) }).collect();
            out.push(problem(at, format!("{} is {}: it is {}", said(value), article(name_of(value)), wanted.join(" or "))));
            return out;
        }
    }
    if let Some(constant) = map.get("const") {
        if !py_eq(value, constant) {
            out.push(problem(at, format!("{} is not {}", said(value), said(constant))));
        }
    }
    if let Some(list) = map.get("enum").and_then(Value::as_array) {
        if !list.iter().any(|one| py_eq(value, one)) {
            out.push(problem(at, format!("{} is none of {}", said(value), list.iter().map(said).collect::<Vec<_>>().join(", "))));
        }
    }
    if let Value::String(text) = value {
        if let Some(pattern) = map.get("pattern").and_then(Value::as_str) {
            if !regex_of(pattern).is_some_and(|regex| regex.is_match(text).unwrap_or(false)) {
                out.push(problem(at, format!("{} is not written as {pattern}", said(value))));
            }
        }
        let length = text.chars().count();
        if let Some(least) = map.get("minLength") {
            if (length as f64) < number_of(least).unwrap_or(0.0) {
                out.push(problem(at, format!("{} has {length} characters: it has at least {}", said(value), number_text(least))));
            }
        }
        if let Some(most) = map.get("maxLength") {
            if (length as f64) > number_of(most).unwrap_or(f64::MAX) {
                out.push(problem(at, format!("{} has {length} characters: it has at most {}", said(value), number_text(most))));
            }
        }
    }
    if is_number(value) {
        let number = number_of(value).unwrap_or(0.0);
        if let Some(least) = map.get("minimum") {
            if number < number_of(least).unwrap_or(f64::MIN) {
                out.push(problem(at, format!("{} is under {}", said(value), number_text(least))));
            }
        }
        if let Some(most) = map.get("maximum") {
            if number > number_of(most).unwrap_or(f64::MAX) {
                out.push(problem(at, format!("{} is over {}", said(value), number_text(most))));
            }
        }
    }
    if let Value::Object(object) = value {
        let named = map.get("properties").and_then(Value::as_object).cloned().unwrap_or_default();
        for key in map.get("required").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str) {
            if !object.contains_key(key) {
                out.push(problem(at, format!("{key} is missing")));
            }
        }
        let extra = map.get("additionalProperties");
        for (key, one) in object {
            if let Some(schema_of) = named.get(key) {
                out.extend(schema_check(schema_of, one, &place_join(at, key), part_check));
            } else if extra == Some(&Value::Bool(false)) {
                out.push(problem(&place_join(at, key), format!("{key} is no key of it")));
            } else if let Some(extra) = extra.filter(|one| one.is_object()) {
                out.extend(schema_check(extra, one, &place_join(at, key), part_check));
            }
        }
    }
    if let Value::Array(list) = value {
        if let Some(least) = map.get("minItems") {
            if (list.len() as f64) < number_of(least).unwrap_or(0.0) {
                out.push(problem(at, format!("it holds {}: it holds at least {}", list.len(), number_text(least))));
            }
        }
        if let Some(most) = map.get("maxItems") {
            if (list.len() as f64) > number_of(most).unwrap_or(f64::MAX) {
                out.push(problem(at, format!("it holds {}: it holds at most {}", list.len(), number_text(most))));
            }
        }
        if let Some(items) = map.get("items") {
            for (index, one) in list.iter().enumerate() {
                out.extend(schema_check(items, one, &place_join(at, &index.to_string()), part_check));
            }
        }
    }
    if let Some(any_of) = map.get("anyOf").and_then(Value::as_array) {
        let answer_list: Vec<Vec<Value>> = any_of.iter().map(|one| schema_check(one, value, at, part_check)).collect();
        if answer_list.iter().all(|one| !one.is_empty()) {
            // none of the shapes holds: the one nearest to holding says why (the first of the fewest)
            if let Some(nearest) = answer_list.iter().min_by_key(|one| one.len()) {
                out.extend(nearest.iter().cloned());
            }
        }
    }
    out
}

pub fn schema_part_list(schema: &Value, at: &str) -> Vec<Value> {
    let Some(map) = schema.as_object() else { return Vec::new() };
    if let Some(named) = map.get("$type") {
        return vec![json!({ "at": at, "type": named })];
    }
    let mut out: Vec<Value> = Vec::new();
    for (key, one) in map.get("properties").and_then(Value::as_object).into_iter().flatten() {
        out.extend(schema_part_list(one, &place_join(at, key)));
    }
    if let Some(extra) = map.get("additionalProperties").filter(|one| one.is_object()) {
        out.extend(schema_part_list(extra, &place_join(at, EVERY)));
    }
    if let Some(items) = map.get("items") {
        out.extend(schema_part_list(items, &place_join(at, EVERY)));
    }
    for one in map.get("anyOf").and_then(Value::as_array).into_iter().flatten() {
        for part in schema_part_list(one, at) {
            if !out.contains(&part) {
                out.push(part);
            }
        }
    }
    out
}

/// the values of a value at a place, `*` taken as every element or value there: [{ at, value }], the places said as
/// they are in this value. A place the value does not have gives none
pub fn place_value_list(value: &Value, at: &str) -> Vec<Value> {
    let mut found: Vec<(String, Value)> = vec![(String::new(), value.clone())];
    for step in at.split('/').filter(|one| !one.is_empty()) {
        let mut after: Vec<(String, Value)> = Vec::new();
        for (place, here) in &found {
            if step == EVERY {
                match here {
                    Value::Array(list) => after.extend(list.iter().enumerate().map(|(index, each)| (place_join(place, &index.to_string()), each.clone()))),
                    Value::Object(map) => after.extend(map.iter().map(|(key, each)| (place_join(place, key), each.clone()))),
                    _ => {}
                }
            } else if let Some(each) = here.as_object().and_then(|map| map.get(step)) {
                after.push((place_join(place, step), each.clone()));
            } else if let (Value::Array(list), true) = (here, !step.is_empty() && step.chars().all(|one| one.is_ascii_digit())) {
                if let Some(each) = step.parse::<usize>().ok().and_then(|index| list.get(index)) {
                    after.push((place_join(place, step), each.clone()));
                }
            }
        }
        found = after;
    }
    found.into_iter().map(|(place, each)| json!({ "at": place, "value": each })).collect()
}
