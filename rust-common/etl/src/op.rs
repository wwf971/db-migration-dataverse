//! The operators of a value (doc/dmt_impl_etl_ops.md): what a step of a pipeline does to a value on
//! its way from a source column to what a target column is expected to hold. Each is a pure function
//! of the value and of the row, and does here exactly what backend/dmt/etl/etl_op.py does, so a check
//! run here computes again what the Migration check computes.
//!
//! ```text
//! step             { op, name?, ...the parameters of its operator }
//! step_list_apply  the value after every step; a step refusing it is a RowError
//! step_check       what is wrong with a step as it is written
//! ```

use fancy_regex::Regex as FancyRegex;
use regex::Regex;
use serde_json::Value;
use std::collections::HashMap;
use std::sync::OnceLock;
use unicode_normalization::UnicodeNormalization;

use super::compare::time_parse;
use dmt_base::value::{Row, float_of, float_value, is_empty, is_space, strip, text_of, truthy};

/// a value a step refuses: the row cannot be judged as it is, and says why
#[derive(Debug, Clone)]
pub struct RowError(pub String);

/// the operators a file of the format may name (doc/chk_impl_input_format.md), each with the
/// parameters it may carry (! one it needs)
pub const STEP_PARAM_BY_OP: [(&str, &[&str]); 24] = [
    ("trim", &[]),
    ("collapse-space", &[]),
    ("lower", &[]),
    ("upper", &[]),
    ("half-width", &["isKana"]),
    ("full-width", &["isAscii"]),
    ("nfkc", &[]),
    ("digits", &[]),
    ("replace", &["pattern!", "with", "isRegex"]),
    ("truncate", &["length!"]),
    ("format", &["template"]),
    ("upn", &["domain", "domainMap"]),
    ("round", &["digits"]),
    ("date-only", &["zone"]),
    ("string", &[]),
    ("number", &[]),
    ("integer", &[]),
    ("null-if-empty", &[]),
    ("default", &["value!"]),
    ("const", &["value!"]),
    ("check-length", &["max!"]),
    ("check-required", &[]),
    ("lookup", &["column!", "table"]),
    ("option-label", &[]),
];

/// the steps only a comparison of a check runs, with the records and the option sets it reads
/// (rust-common/check/src/pipeline.rs)
pub const STEP_OF_COMPARISON: [&str; 2] = ["lookup", "option-label"];

/// the operators a compiled pipeline may hold beside those: written by the tool, never by a file
// map: an option set mapping resolved; abandon: a value let go; text: a step described, never executed
const OP_INTERNAL_LIST: [&str; 3] = ["map", "abandon", "text"];

pub fn op_is_known(op: &str) -> bool {
    STEP_PARAM_BY_OP.iter().any(|(id, _)| *id == op) || OP_INTERNAL_LIST.contains(&op)
}

fn op_of(step: &Value) -> &str {
    step.get("op").and_then(Value::as_str).unwrap_or("")
}

fn name_of(step: &Value) -> String {
    match step.get("name").and_then(Value::as_str) {
        Some(name) if !name.is_empty() => name.to_string(),
        _ => op_of(step).to_string(),
    }
}

fn int_of(value: Option<&Value>) -> i64 {
    match value {
        Some(Value::Number(number)) => number.as_i64().unwrap_or_else(|| number.as_f64().unwrap_or(0.0) as i64),
        Some(Value::String(text)) => text.trim().parse().unwrap_or(0),
        Some(Value::Bool(flag)) => *flag as i64,
        _ => 0,
    }
}

/// the value after every step of a pipeline, in order. row: the columns read of the same row, for
/// the operators that look beside the value (format)
pub fn step_list_apply(value: Value, step_list: &[Value], row: &Row) -> Result<Value, RowError> {
    let mut value = value;
    for step in step_list {
        value = step_apply(value, step, row)?;
    }
    Ok(value)
}

pub fn step_apply(value: Value, step: &Value, row: &Row) -> Result<Value, RowError> {
    let text_map = |value: Value, change: &dyn Fn(&str) -> String| -> Value {
        match value {
            Value::String(text) => Value::String(change(&text)),
            other => other,
        }
    };
    Ok(match op_of(step) {
        "trim" => text_map(value, &|text| strip(text).to_string()),
        "collapse-space" => text_map(value, &|text| text.split(is_space).filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" ")),
        "lower" => text_map(value, &|text| text.to_lowercase()),
        "upper" => text_map(value, &|text| text.to_uppercase()),
        "half-width" => text_map(value, &|text| half_width(text, truthy(step.get("isKana")))),
        "full-width" => text_map(value, &|text| full_width(text, truthy(step.get("isAscii")))),
        "nfkc" => text_map(value, &|text| text.nfkc().collect()),
        "digits" => match value {
            Value::Null => Value::Null,
            other => Value::String(text_of(&other).chars().filter(char::is_ascii_digit).collect()),
        },
        "replace" => match value {
            Value::Null => Value::Null,
            other => Value::String(replace(&text_of(&other), step)?),
        },
        "truncate" => match value {
            Value::Null => Value::Null,
            other => {
                let text = text_of(&other);
                let length = int_of(step.get("length"));
                let count = text.chars().count() as i64;
                let keep = if length >= 0 { length.min(count) } else { (count + length).max(0) };
                Value::String(text.chars().take(keep as usize).collect())
            }
        },
        "check-length" => {
            let limit = int_of(step.get("max"));
            if !value.is_null() && limit != 0 {
                let length = text_of(&value).chars().count() as i64;
                if length > limit {
                    return Err(RowError(format!("{}: {length} characters, more than {limit}", name_or(step, "check-length"))));
                }
            }
            value
        }
        "check-required" => {
            if is_empty(&value) {
                return Err(RowError(format!("{}: the value is empty", name_or(step, "check-required"))));
            }
            value
        }
        "format" => Value::String(format_fill(&value, step, row)),
        "default" => {
            if is_empty(&value) { step.get("value").cloned().unwrap_or(Value::Null) } else { value }
        }
        "const" => step.get("value").cloned().unwrap_or(Value::Null),
        "null-if-empty" => {
            if matches!(&value, Value::String(text) if text.is_empty()) { Value::Null } else { value }
        }
        "number" => {
            if is_empty(&value) {
                Value::Null
            } else {
                let number = float_of(&value).and_then(float_value);
                number.ok_or_else(|| RowError(format!("{}: not a number: {}", name_or(step, "number"), text_of(&value))))?
            }
        }
        "integer" => {
            if is_empty(&value) {
                Value::Null
            } else {
                let number = float_of(&value).filter(|one| one.is_finite() && one.abs() < 9.2e18);
                let number = number.ok_or_else(|| RowError(format!("{}: not an integer: {}", name_or(step, "integer"), text_of(&value))))?;
                Value::from(number.trunc() as i64)
            }
        }
        "string" => match value {
            Value::Null => Value::Null,
            other => Value::String(text_of(&other)),
        },
        "round" => {
            if is_empty(&value) {
                Value::Null
            } else {
                let digits = int_of(step.get("digits"));
                let number = float_of(&value).filter(|one| one.is_finite());
                let number = number.ok_or_else(|| RowError(format!("{}: not a number: {}", name_of(step), text_of(&value))))?;
                let rounded = round_half_even(number, digits);
                if digits <= 0 { Value::from(rounded as i64) } else { float_value(rounded).unwrap_or(Value::Null) }
            }
        }
        "date-only" => {
            if is_empty(&value) {
                Value::Null
            } else {
                let moment = time_parse(&value).ok_or_else(|| RowError(format!("{}: not a time: {}", name_of(step), text_of(&value))))?;
                let naive = match moment.offset_sec {
                    Some(_) => {
                        let offset = zone_offset_of(step.get("zone")).map_err(RowError)?;
                        chrono::DateTime::from_timestamp_micros(moment.utc_micros() + offset * 1_000_000).map(|one| one.naive_utc()).unwrap_or(moment.naive)
                    }
                    None => moment.naive,
                };
                Value::String(naive.date().format("%Y-%m-%d").to_string())
            }
        }
        "upn" => match value {
            Value::Null => Value::Null,
            other => Value::String(upn(&text_of(&other), step)?),
        },
        "map" => map_apply(value, step)?,
        "abandon" => Value::Null,
        "text" => value,
        other => return Err(RowError(format!("unknown operator {other}"))),
    })
}

fn name_or(step: &Value, what: &str) -> String {
    match step.get("name").and_then(Value::as_str) {
        Some(name) if !name.is_empty() => name.to_string(),
        _ => what.to_string(),
    }
}

// ---------- widths

/// full-width letters, digits and signs (U+FF01 to U+FF5E) and the full-width space, to their half-width forms
fn half_of(one: char) -> char {
    match one as u32 {
        0xFF01..=0xFF5E => char::from_u32(one as u32 - 0xFEE0).unwrap_or(one),
        0x3000 => ' ',
        _ => one,
    }
}

fn full_of(one: char) -> char {
    match one as u32 {
        0x21..=0x7E => char::from_u32(one as u32 + 0xFEE0).unwrap_or(one),
        0x20 => '\u{3000}',
        _ => one,
    }
}

/// full-width katakana to half-width, a letter with a sound mark to two characters (ガ: ｶﾞ): the
/// reverse of what Unicode's compatibility form makes of the half-width ones
fn kana_half_by_full() -> &'static HashMap<char, String> {
    static MAP: OnceLock<HashMap<char, String>> = OnceLock::new();
    MAP.get_or_init(|| {
        let mut out: HashMap<char, String> = HashMap::new();
        for code in 0xFF61..0xFFA0u32 {
            let Some(half) = char::from_u32(code) else { continue };
            let full: Vec<char> = half.to_string().nfkc().collect();
            if full.len() == 1 {
                out.entry(full[0]).or_insert_with(|| half.to_string());
            }
            for mark in ['ﾞ', 'ﾟ'] {
                let pair: String = [half, mark].iter().collect();
                let joined: Vec<char> = pair.nfkc().collect();
                if joined.len() == 1 {
                    out.entry(joined[0]).or_insert(pair);
                }
            }
        }
        out
    })
}

/// 全角→半角: letters, digits, signs and the space; katakana too with is_kana
fn half_width(text: &str, is_kana: bool) -> String {
    let out: String = text.chars().map(half_of).collect();
    if !is_kana {
        return out;
    }
    let table = kana_half_by_full();
    let mut kana = String::with_capacity(out.len());
    for one in out.chars() {
        match table.get(&one) {
            Some(half) => kana.push_str(half),
            None => kana.push(one),
        }
    }
    kana
}

/// 半角→全角: half-width katakana, a sound mark joined to its letter; letters, digits, signs and
/// the space too with is_ascii
fn full_width(text: &str, is_ascii: bool) -> String {
    let is_half_kana = |one: char| ('\u{FF61}'..='\u{FF9F}').contains(&one);
    let mut out = String::with_capacity(text.len());
    let mut run = String::new();
    for one in text.chars() {
        if is_half_kana(one) {
            run.push(one);
            continue;
        }
        if !run.is_empty() {
            out.extend(run.nfkc());
            run.clear();
        }
        out.push(one);
    }
    if !run.is_empty() {
        out.extend(run.nfkc());
    }
    if is_ascii { out.chars().map(full_of).collect() } else { out }
}

// ---------- replace

/// a regular expression of a step, compiled once per pattern
fn regex_of(pattern: &str) -> Result<FancyRegex, String> {
    FancyRegex::new(pattern).map_err(|error| format!("replace: the pattern is no regular expression ({error})"))
}

/// what a match is replaced with, in the form the regular expressions here take it: a group named
/// `\1` or `\g<1>` where the step was written becomes `${1}`, a `$` stays a `$`
fn replacement_of(with: &str) -> String {
    let mut out = String::new();
    let char_list: Vec<char> = with.chars().collect();
    let mut index = 0;
    while index < char_list.len() {
        let one = char_list[index];
        if one == '$' {
            out.push_str("$$");
        } else if one == '\\' && index + 1 < char_list.len() {
            let next = char_list[index + 1];
            if next.is_ascii_digit() {
                let mut end = index + 1;
                while end < char_list.len() && char_list[end].is_ascii_digit() && end - index <= 2 {
                    end += 1;
                }
                out.push_str(&format!("${{{}}}", char_list[index + 1..end].iter().collect::<String>()));
                index = end;
                continue;
            }
            if next == 'g' && char_list.get(index + 2) == Some(&'<') {
                if let Some(close) = char_list[index + 3..].iter().position(|one| *one == '>') {
                    out.push_str(&format!("${{{}}}", char_list[index + 3..index + 3 + close].iter().collect::<String>()));
                    index += close + 4;
                    continue;
                }
            }
            out.push(match next {
                'n' => '\n',
                't' => '\t',
                'r' => '\r',
                other => other,
            });
            index += 2;
            continue;
        } else {
            out.push(one);
        }
        index += 1;
    }
    out
}

fn replace(text: &str, step: &Value) -> Result<String, RowError> {
    let pattern = step.get("pattern").filter(|one| !one.is_null()).map(text_of).unwrap_or_default();
    let with = step.get("with").filter(|one| !one.is_null()).map(text_of).unwrap_or_default();
    if truthy(step.get("isRegex")) {
        let regex = regex_of(&pattern).map_err(RowError)?;
        return Ok(regex.replace_all(text, replacement_of(&with).as_str()).into_owned());
    }
    if pattern.is_empty() {
        // an empty text is found between every two characters, and before the first and after the last
        let mut out = with.clone();
        for one in text.chars() {
            out.push(one);
            out.push_str(&with);
        }
        return Ok(out);
    }
    Ok(text.replace(&pattern, &with))
}

// ---------- format, upn, round, zones, maps

fn template_regex() -> &'static Regex {
    static REGEX: OnceLock<Regex> = OnceLock::new();
    REGEX.get_or_init(|| Regex::new(r"\{([A-Za-z0-9_]+)\}").unwrap())
}

/// a text built from a template: {value}, and {column} for any column read from the row
fn format_fill(value: &Value, step: &Value, row: &Row) -> String {
    let template = match step.get("template") {
        Some(said) if truthy(Some(said)) => text_of(said),
        _ => "{value}".to_string(),
    };
    template_regex()
        .replace_all(&template, |found: &regex::Captures| {
            let got = if &found[1] == "value" { Some(value) } else { row.get(&found[1]) };
            match got {
                None | Some(Value::Null) => String::new(),
                Some(one) => text_of(one),
            }
        })
        .into_owned()
}

/// the other columns of the row a pipeline reads: those a format template names
pub fn step_list_column_list(step_list: &[Value]) -> Vec<String> {
    let mut out = Vec::new();
    for step in step_list {
        if op_of(step) == "format" {
            let template = step.get("template").map(text_of).unwrap_or_default();
            for found in template_regex().captures_iter(&template) {
                if &found[1] != "value" {
                    out.push(found[1].to_string());
                }
            }
        }
    }
    out
}

/// DOMAIN\user -> user@domain, the form of a user name online; domainMap names the domain of each
/// on-premises domain, domain the one for all
fn upn(text: &str, step: &Value) -> Result<String, RowError> {
    let is_lower = step.get("isLower").is_none_or(|one| truthy(Some(one)));
    let Some((domain, user)) = text.split_once('\\') else {
        return Ok(if is_lower { text.to_lowercase() } else { text.to_string() });
    };
    let by_domain = step.get("domainMap");
    let named = |key: &str| by_domain.and_then(|map| map.get(key)).filter(|one| truthy(Some(one))).map(text_of);
    let mapped = named(domain).or_else(|| named(&domain.to_uppercase())).or_else(|| step.get("domain").filter(|one| truthy(Some(one))).map(text_of));
    let Some(mapped) = mapped else {
        return Err(RowError(format!("{}: no domain for {domain}", name_or(step, "upn"))));
    };
    let out = format!("{user}@{mapped}");
    Ok(if is_lower { out.to_lowercase() } else { out })
}

/// a number rounded to so many digits after the point, a half to the even digit, as the exact value
/// of the number says which side of the half it is on
pub fn round_half_even(number: f64, digits: i64) -> f64 {
    if digits >= 0 {
        return format!("{:.*}", digits.min(30) as usize, number).parse().unwrap_or(number);
    }
    let scale = 10f64.powi((-digits).min(300) as i32);
    let scaled: f64 = format!("{:.0}", number / scale).parse().unwrap_or(0.0);
    scaled * scale
}

/// the offset a zone is written as, in seconds: +09, +09:00, -0530, UTC, nothing
pub fn zone_offset_of(zone: Option<&Value>) -> Result<i64, String> {
    static REGEX: OnceLock<Regex> = OnceLock::new();
    let regex = REGEX.get_or_init(|| Regex::new(r"(?i)^\s*(?:utc|gmt|z)?\s*(?:([+-])([0-9]{1,2})(?::?([0-9]{2}))?)?\s*$").unwrap());
    let text = match zone {
        None | Some(Value::Null) => String::new(),
        Some(one) if !truthy(Some(one)) => String::new(),
        Some(one) => text_of(one),
    };
    let Some(found) = regex.captures(&text) else {
        return Err(format!("not a zone: {text} (write +09, -05:30 or UTC)"));
    };
    let Some(sign) = found.get(1) else { return Ok(0) };
    let hour: i64 = found[2].parse().unwrap_or(0);
    let minute: i64 = found.get(3).map(|one| one.as_str().parse().unwrap_or(0)).unwrap_or(0);
    let seconds = (hour * 60 + minute) * 60;
    Ok(if sign.as_str() == "+" { seconds } else { -seconds })
}

/// a value written as another by a table (an option set mapping, the labels of an option set):
/// `map` { the value as a text: what it is written as }; a value the table lacks does what
/// onMissing says: the row cannot be judged (fail), nothing (null), the value as it is (keep)
fn map_apply(value: Value, step: &Value) -> Result<Value, RowError> {
    if value.is_null() {
        return Ok(Value::Null);
    }
    let key = text_of(&value);
    if let Some(found) = step.get("map").and_then(|table| table.get(&key)) {
        return Ok(found.clone());
    }
    match step.get("onMissing").and_then(Value::as_str).unwrap_or("fail") {
        "null" => Ok(Value::Null),
        "keep" => Ok(value),
        _ => Err(RowError(format!("{}: no value maps {}", name_or(step, "choice"), text_of(&value)))),
    }
}

// ---------- a step as it is written

/// what is wrong with a step as it is written; None when nothing
pub fn step_check(step: &Value) -> Option<String> {
    let op = op_of(step);
    if STEP_OF_COMPARISON.contains(&op) {
        return Some(format!("{op} is a step of a comparison of a check (a column compared through steps), and of nothing else"));
    }
    step_check_comparison(step)
}

/// the same, of a comparison of a check, which runs the steps reading records and labels too
pub fn step_check_comparison(step: &Value) -> Option<String> {
    let op = op_of(step);
    if !op_is_known(op) {
        return Some(format!("unknown operator {op}"));
    }
    if op == "upn" && !truthy(step.get("domainMap")) && !truthy(step.get("domain")) {
        return Some("upn names no domain (domainMap or domain)".into());
    }
    if let Some((_, param_list)) = STEP_PARAM_BY_OP.iter().find(|(id, _)| *id == op) {
        for said in param_list.iter().filter(|one| one.ends_with('!')) {
            let key = said.trim_end_matches('!');
            // a value may be anything, nothing too, as long as it is said; another parameter is not left empty
            let is_given = if key == "value" { step.get(key).is_some() } else { !is_empty_or_missing(step.get(key)) };
            if !is_given {
                return Some(format!("{op} names no {key}"));
            }
        }
    }
    if op == "replace" && truthy(step.get("isRegex")) {
        let pattern = step.get("pattern").filter(|one| !one.is_null()).map(text_of).unwrap_or_default();
        if let Err(problem) = regex_of(&pattern) {
            return Some(problem);
        }
    }
    if op == "date-only" {
        if let Err(problem) = zone_offset_of(step.get("zone")) {
            return Some(format!("date-only: {problem}"));
        }
    }
    None
}

fn is_empty_or_missing(value: Option<&Value>) -> bool {
    value.is_none_or(is_empty)
}

/// an operator used on a value of a type class it is not for (a warning); None when it fits
pub fn step_type_problem(step: &Value, type_class: &str) -> Option<String> {
    let type_list: &[&str] = match op_of(step) {
        "trim" | "collapse-space" | "lower" | "upper" | "half-width" | "full-width" | "nfkc" | "digits" | "replace" | "truncate" | "upn" | "check-length" => &["text"],
        "round" => &["number"],
        "date-only" => &["time"],
        _ => &[],
    };
    if type_list.is_empty() || type_class.is_empty() || type_list.contains(&type_class) {
        return None;
    }
    Some(format!("{} is for {} values, and the column holds a {type_class}", op_of(step), type_list.join(" or ")))
}

/// the type class of a value once a step is through: what the next step works on
pub fn step_type_class_after<'a>(step: &Value, type_class: &'a str) -> &'a str {
    match op_of(step) {
        "string" | "format" | "upn" | "digits" | "date-only" | "option-label" => "text",
        "number" | "integer" | "round" => "number",
        "map" | "const" | "default" | "lookup" => "",
        _ => type_class,
    }
}

/// the pipeline carries nothing over: the column is not compared (廃棄)
pub fn step_list_is_abandoned(step_list: &[Value]) -> bool {
    step_list.iter().any(|step| op_of(step) == "abandon")
}

const OP_LABEL: [(&str, &str); 26] = [
    ("trim", "Trim spaces"),
    ("collapse-space", "Collapse spaces"),
    ("lower", "Lower case"),
    ("upper", "Upper case"),
    ("half-width", "Full-width to half-width"),
    ("full-width", "Half-width to full-width"),
    ("nfkc", "Unify compatible characters"),
    ("digits", "Digits only"),
    ("replace", "Replace"),
    ("truncate", "Cut to a length"),
    ("format", "Format"),
    ("upn", "DOMAIN\\user as user@domain"),
    ("round", "Round"),
    ("date-only", "Date only"),
    ("string", "As text"),
    ("number", "As a number"),
    ("integer", "As a whole number"),
    ("null-if-empty", "Empty as nothing"),
    ("default", "A value when empty"),
    ("const", "Always a value"),
    ("check-length", "Refuse a longer text"),
    ("check-required", "Refuse an empty value"),
    ("lookup", "A column of its record"),
    ("option-label", "The label of the option"),
    ("map", "Map values"),
    ("abandon", "Abandon"),
];

/// what a yes-or-no parameter is called when it is said
const FLAG_LABEL: [(&str, &str); 3] = [("isKana", "Katakana too"), ("isAscii", "Letters and digits too"), ("isRegex", "Regular expression")];

/// a step in a few words: its name, else the label of its operator, and its parameters
pub fn step_text(step: &Value) -> String {
    let op = op_of(step);
    let mut part: Vec<String> = Vec::new();
    let param_list: &[&str] = if op == "map" { &["map", "onMissing"] } else { STEP_PARAM_BY_OP.iter().find(|(id, _)| *id == op).map(|(_, list)| *list).unwrap_or(&[]) };
    for said in param_list.iter() {
        let key = said.trim_end_matches('!');
        match step.get(key) {
            None | Some(Value::Null) | Some(Value::Bool(false)) => {}
            Some(Value::String(text)) if text.is_empty() => {}
            Some(Value::Bool(true)) => part.push(FLAG_LABEL.iter().find(|(id, _)| *id == key).map(|(_, label)| label.to_string()).unwrap_or_else(|| key.to_string())),
            Some(Value::Object(map)) => part.push(format!("{} values", map.len())),
            Some(other) => part.push(text_of(other)),
        }
    }
    let head = match step.get("name").and_then(Value::as_str) {
        Some(name) if !name.is_empty() => name.to_string(),
        _ => OP_LABEL.iter().find(|(id, _)| *id == op).map(|(_, label)| label.to_string()).unwrap_or_else(|| op.to_string()),
    };
    if part.is_empty() { head } else { format!("{head} ({})", part.join(", ")) }
}

pub fn step_list_text(step_list: &[Value]) -> String {
    step_list.iter().map(step_text).collect::<Vec<_>>().join(" → ")
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn run(value: Value, step: Value) -> Value {
        step_apply(value, &step, &Row::new()).unwrap()
    }

    #[test]
    fn texts() {
        assert_eq!(run(json!("  a b  "), json!({"op": "trim"})), json!("a b"));
        assert_eq!(run(json!("\u{3000}a \t b\n"), json!({"op": "collapse-space"})), json!("a b"));
        assert_eq!(run(json!("Ａｂ１　２"), json!({"op": "half-width"})), json!("Ab1 2"));
        assert_eq!(run(json!("ガパア"), json!({"op": "half-width", "isKana": true})), json!("ｶﾞﾊﾟｱ"));
        assert_eq!(run(json!("ｶﾞﾊﾟｱ a"), json!({"op": "full-width"})), json!("ガパア a"));
        assert_eq!(run(json!("ｱ a1"), json!({"op": "full-width", "isAscii": true})), json!("ア\u{3000}ａ１"));
        assert_eq!(run(json!("090-1234-5678"), json!({"op": "digits"})), json!("09012345678"));
        assert_eq!(run(json!(12), json!({"op": "digits"})), json!("12"));
        assert_eq!(run(json!("abcdef"), json!({"op": "truncate", "length": 3})), json!("abc"));
        assert_eq!(run(json!(null), json!({"op": "truncate", "length": 3})), json!(null));
        assert_eq!(run(json!(5), json!({"op": "trim"})), json!(5));
    }

    #[test]
    fn replace_as_text_and_as_pattern() {
        assert_eq!(run(json!("a-b-c"), json!({"op": "replace", "pattern": "-", "with": "+"})), json!("a+b+c"));
        assert_eq!(run(json!("a1b22"), json!({"op": "replace", "pattern": "[0-9]+", "with": "#", "isRegex": true})), json!("a#b#"));
        assert_eq!(run(json!("john@old.example"), json!({"op": "replace", "pattern": "(.*)@old\\.example", "with": "\\1@new.example", "isRegex": true})), json!("john@new.example"));
        assert_eq!(run(json!("cost"), json!({"op": "replace", "pattern": "cost", "with": "$1", "isRegex": true})), json!("$1"));
    }

    #[test]
    fn numbers() {
        assert_eq!(run(json!("12"), json!({"op": "number"})), json!(12.0));
        assert_eq!(run(json!("12.9"), json!({"op": "integer"})), json!(12));
        assert_eq!(run(json!(""), json!({"op": "number"})), json!(null));
        assert_eq!(run(json!(2.5), json!({"op": "round"})), json!(2));
        assert_eq!(run(json!(3.5), json!({"op": "round"})), json!(4));
        assert_eq!(run(json!(0.125), json!({"op": "round", "digits": 2})), json!(0.12));
        assert_eq!(run(json!(2.675), json!({"op": "round", "digits": 2})), json!(2.67));
        assert_eq!(run(json!(1250), json!({"op": "round", "digits": -2})), json!(1200));
        assert_eq!(run(json!(1.0), json!({"op": "string"})), json!("1.0"));
        assert!(step_apply(json!("x"), &json!({"op": "number"}), &Row::new()).is_err());
    }

    #[test]
    fn dates_and_names() {
        assert_eq!(run(json!("2026-01-01T15:30:00Z"), json!({"op": "date-only", "zone": "+09"})), json!("2026-01-02"));
        assert_eq!(run(json!("2026-01-01T15:30:00Z"), json!({"op": "date-only"})), json!("2026-01-01"));
        assert_eq!(run(json!("2026-01-01T23:30:00"), json!({"op": "date-only", "zone": "+09"})), json!("2026-01-01"));
        assert_eq!(run(json!("CORP\\Taro"), json!({"op": "upn", "domain": "example.com"})), json!("taro@example.com"));
        assert_eq!(run(json!("corp\\taro"), json!({"op": "upn", "domainMap": {"CORP": "a.example"}})), json!("taro@a.example"));
        assert!(step_apply(json!("X\\taro"), &json!({"op": "upn", "domainMap": {"CORP": "a.example"}}), &Row::new()).is_err());
    }

    #[test]
    fn the_rest() {
        let mut row = Row::new();
        row.insert("new_code".into(), json!("A1"));
        assert_eq!(step_apply(json!("x"), &json!({"op": "format", "template": "{new_code}-{value}-{gone}"}), &row).unwrap(), json!("A1-x-"));
        assert_eq!(run(json!(""), json!({"op": "default", "value": 3})), json!(3));
        assert_eq!(run(json!("a"), json!({"op": "const", "value": null})), json!(null));
        assert_eq!(run(json!(""), json!({"op": "null-if-empty"})), json!(null));
        assert_eq!(run(json!(1), json!({"op": "map", "map": {"1": 10}})), json!(10));
        assert_eq!(run(json!(2), json!({"op": "map", "map": {"1": 10}, "onMissing": "keep"})), json!(2));
        assert_eq!(run(json!(2), json!({"op": "map", "map": {"1": 10}, "onMissing": "null"})), json!(null));
        assert!(step_apply(json!(2), &json!({"op": "map", "map": {"1": 10}}), &Row::new()).is_err());
        assert!(step_apply(json!("abcd"), &json!({"op": "check-length", "max": 3}), &Row::new()).is_err());
        assert!(step_apply(json!(""), &json!({"op": "check-required"}), &Row::new()).is_err());
    }

    #[test]
    fn a_step_written_wrongly_is_said() {
        assert!(step_check(&json!({"op": "nope"})).is_some());
        assert!(step_check(&json!({"op": "replace"})).is_some());
        assert!(step_check(&json!({"op": "replace", "pattern": "(", "isRegex": true})).is_some());
        assert!(step_check(&json!({"op": "upn"})).is_some());
        assert!(step_check(&json!({"op": "const", "value": null})).is_none());
        assert!(step_check(&json!({"op": "const"})).is_some());
        assert!(step_check(&json!({"op": "date-only", "zone": "Tokyo"})).is_some());
        assert_eq!(step_list_text(&[json!({"op": "trim"}), json!({"op": "truncate", "length": 5})]), "Trim spaces → Cut to a length (5)");
    }
}

// ---------- the declaration

/// the operators and the conditions as declared once (backend/dmt/etl/etl_op.yaml, which the renderer reads
/// too): { opList, groupList, filterOpList, typeClassList }
pub fn op_declare() -> &'static Value {
    static DECLARE: OnceLock<Value> = OnceLock::new();
    DECLARE.get_or_init(|| dmt_base::yaml::yaml_read(include_str!("../../../backend/dmt/etl/etl_op.yaml")).unwrap_or(Value::Null))
}
