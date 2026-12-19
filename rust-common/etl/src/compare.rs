//! Values compared (doc/dmt_impl_etl_ops.md#comparing-values): whether two values are the same, as
//! their type means it, and where a value stands among the others of its type. The same rules as
//! backend/dmt/etl/etl_compare.py, so a row is judged here as the Migration check judges it.

use chrono::{NaiveDate, NaiveDateTime};
use regex::Regex;
use serde_json::Value;
use std::sync::OnceLock;

use dmt_base::value::{float_of, is_empty, strip, text_of};

pub const LOOKUP_TYPE_LIST: [&str; 3] = ["Lookup", "Customer", "Owner"];
pub const CHOICE_TYPE_LIST: [&str; 4] = ["Picklist", "State", "Status", "MultiSelectPicklist"];

pub fn is_lookup_type(kind: &str) -> bool {
    LOOKUP_TYPE_LIST.contains(&kind)
}

/// the type class of a column type of Dataverse; "" for one the operators say nothing of
pub fn type_class_of(kind: &str) -> &'static str {
    match kind {
        "String" | "Memo" | "EntityName" => "text",
        "Integer" | "BigInt" | "Decimal" | "Double" | "Money" => "number",
        "DateTime" => "time",
        "Boolean" => "boolean",
        "Picklist" | "State" | "Status" | "MultiSelectPicklist" => "choice",
        "Uniqueidentifier" | "Lookup" | "Customer" | "Owner" => "id",
        _ => "",
    }
}

/// types that may carry each other's values, beyond the same type; a type that is not known fits
pub fn type_compatible(source: &str, target: &str) -> bool {
    if source.is_empty() || target.is_empty() || source == target {
        return true;
    }
    matches!(
        (source, target),
        ("String", "Memo") | ("Memo", "String") | ("Integer", "BigInt") | ("Integer", "Decimal") | ("Integer", "Double") | ("Decimal", "Double") | ("Double", "Decimal")
            | ("Picklist", "State") | ("Picklist", "Status") | ("Lookup", "Owner") | ("Lookup", "Customer") | ("Owner", "Lookup") | ("Customer", "Lookup")
    )
}

/// a moment as a database answers it: its date and clock as written, to the microsecond, and the
/// offset of its zone when it names one
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Moment {
    pub naive: NaiveDateTime,
    pub offset_sec: Option<i64>,
}

impl Moment {
    /// microseconds since the epoch of what is written, the zone left alone
    pub fn naive_micros(&self) -> i64 {
        self.naive.and_utc().timestamp_micros()
    }

    /// the same moment in UTC, as microseconds (a time naming no zone is taken as it is written)
    pub fn utc_micros(&self) -> i64 {
        self.naive_micros() - self.offset_sec.unwrap_or(0) * 1_000_000
    }
}

fn time_regex() -> &'static Regex {
    static REGEX: OnceLock<Regex> = OnceLock::new();
    REGEX.get_or_init(|| Regex::new(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?(?:\.([0-9]+))?)?\s*(?:([+-])([0-9]{2}):?([0-9]{2}))?$").unwrap())
}

/// a time as a database answers it (2026-01-01T15:30:00Z, with or without a fraction or an offset);
/// None when it is none
pub fn time_parse(value: &Value) -> Option<Moment> {
    let text = match value {
        Value::String(text) => text.clone(),
        Value::Null => return None,
        other => text_of(other),
    };
    let text = strip(&text).replace(['Z', 'z'], "+00:00");
    if text.is_empty() {
        return None;
    }
    let found = time_regex().captures(&text)?;
    let number = |index: usize| -> Option<u32> { found.get(index).map(|one| one.as_str().parse::<u32>().unwrap_or(0)) };
    let date = NaiveDate::from_ymd_opt(found[1].parse().ok()?, number(2)?, number(3)?)?;
    let micro = match found.get(7) {
        Some(fraction) => {
            let padded = format!("{}000000", fraction.as_str());
            padded[..6].parse::<u32>().unwrap_or(0)
        }
        None => 0,
    };
    let naive = date.and_hms_micro_opt(number(4).unwrap_or(0), number(5).unwrap_or(0), number(6).unwrap_or(0), micro)?;
    let offset_sec = match found.get(8) {
        Some(sign) => {
            let (hour, minute) = (number(9)? as i64, number(10)? as i64);
            if hour >= 24 || minute >= 60 {
                return None;
            }
            let seconds = hour * 3600 + minute * 60;
            Some(if sign.as_str() == "-" { -seconds } else { seconds })
        }
        None => None,
    };
    Some(Moment { naive, offset_sec })
}

/// a JSON number, a yes-or-no excluded
fn plain_number(value: &Value) -> Option<f64> {
    match value {
        Value::Number(number) => number.as_f64(),
        _ => None,
    }
}

/// two values held together with no type to read them by: a yes is 1, a number is a number
fn loosely_equal(left: &Value, right: &Value) -> bool {
    match (left, right) {
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Bool(flag), Value::Number(_)) | (Value::Number(_), Value::Bool(flag)) => {
            let number = plain_number(if left.is_number() { left } else { right }).unwrap_or(f64::NAN);
            number == if *flag { 1.0 } else { 0.0 }
        }
        (Value::Number(_), Value::Number(_)) => plain_number(left) == plain_number(right),
        _ => left == right,
    }
}

/// the same value, as the type of the column (kind) means it: nothing and an empty text are one,
/// two times are compared as moments, two numbers as numbers, two ids without case
pub fn value_equal(expected: &Value, actual: &Value, kind: &str) -> bool {
    if is_empty(expected) {
        return is_empty(actual);
    }
    if kind == "DateTime" && expected.is_string() && actual.is_string() {
        return match (time_parse(expected), time_parse(actual)) {
            (Some(a), Some(b)) => {
                if a.offset_sec.is_none() || b.offset_sec.is_none() {
                    a.naive_micros() == b.naive_micros()
                } else {
                    a.utc_micros() == b.utc_micros()
                }
            }
            _ => expected == actual,
        };
    }
    if expected.is_boolean() || actual.is_boolean() {
        return loosely_equal(expected, actual);
    }
    if let (Some(a), Some(b)) = (plain_number(expected), plain_number(actual)) {
        return (a - b).abs() < 1e-9;
    }
    if let (Value::String(a), Value::String(b)) = (expected, actual) {
        return if kind == "Uniqueidentifier" || is_lookup_type(kind) { a.to_lowercase() == b.to_lowercase() } else { a == b };
    }
    loosely_equal(expected, actual)
}

/// a value as something ordered among the others of its type class
#[derive(Debug, Clone, PartialEq, PartialOrd)]
pub enum Ordered {
    Number(f64),
    Time(i64),
    Flag(bool),
    Text(String),
}

/// a value as something ordered among the others of its type class: a number, a moment (UTC), a
/// text. None for nothing, or for a value that is not of the class
pub fn value_order(value: &Value, type_class: &str) -> Option<Ordered> {
    if is_empty(value) {
        return None;
    }
    match type_class {
        "number" | "choice" => float_of(value).map(Ordered::Number),
        "time" => time_parse(value).map(|moment| Ordered::Time(moment.utc_micros())),
        "boolean" => Some(Ordered::Flag(match value {
            Value::Bool(flag) => *flag,
            other => matches!(strip(&text_of(other)).to_lowercase().as_str(), "true" | "1" | "yes"),
        })),
        "id" => Some(Ordered::Text(text_of(value).to_lowercase())),
        _ => Some(Ordered::Text(text_of(value))),
    }
}

// ---------- values of different types

fn number_regex() -> &'static Regex {
    static REGEX: OnceLock<Regex> = OnceLock::new();
    REGEX.get_or_init(|| Regex::new(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$").unwrap())
}

/// a value as a text another is held against: a whole number without a fraction, a yes-or-no as true or false
pub fn value_text(value: &Value) -> String {
    match value {
        Value::Bool(flag) => if *flag { "true" } else { "false" }.into(),
        Value::Number(number) if number.is_f64() => match number.as_f64() {
            Some(float) if float.fract() == 0.0 && float.abs() < 1e15 => format!("{}", float as i64),
            _ => text_of(value),
        },
        other => text_of(other),
    }
}

/// a value read as a number: a number, or a text writing one
fn number_read(value: &Value) -> Option<f64> {
    match value {
        Value::Bool(flag) => Some(if *flag { 1.0 } else { 0.0 }),
        Value::Number(number) => number.as_f64(),
        other => {
            let text = text_of(other);
            let text = strip(&text);
            if number_regex().is_match(text) { text.parse().ok() } else { None }
        }
    }
}

fn boolean_read(value: &Value) -> Option<bool> {
    match strip(&value_text(value)).to_lowercase().as_str() {
        "true" | "1" | "yes" => Some(true),
        "false" | "0" | "no" => Some(false),
        _ => None,
    }
}

/// (the same value, the side that could not be read): the two read as a type class first (text, number, time, boolean,
/// id), so a text holding 10.0 is the number 10. "": as value_equal holds two values no type is known of. Nothing and
/// an empty text are one. A value that is none of the class is never the same as one that is (the source said first)
pub fn value_same_as(expected: &Value, actual: &Value, as_class: &str) -> (bool, &'static str) {
    if is_empty(expected) || is_empty(actual) {
        return (is_empty(expected) && is_empty(actual), "");
    }
    let judged = |source: bool, target: bool, is_same: bool| {
        if source && target {
            (is_same, "")
        } else if value_text(expected) == value_text(actual) {
            (true, "")
        } else {
            (false, if source { "target" } else { "source" })
        }
    };
    let id = |value: &Value| strip(&text_of(value)).trim_matches(|one| one == '{' || one == '}').to_lowercase();
    match as_class {
        "" => (value_equal(expected, actual, ""), ""),
        "number" => {
            let (a, b) = (number_read(expected), number_read(actual));
            judged(a.is_some(), b.is_some(), (a.unwrap_or(0.0) - b.unwrap_or(0.0)).abs() < 1e-9)
        }
        "time" => {
            let is_time = |value: &Value| value.is_string() && time_parse(value).is_some();
            judged(is_time(expected), is_time(actual), value_equal(expected, actual, "DateTime"))
        }
        "boolean" => {
            let (a, b) = (boolean_read(expected), boolean_read(actual));
            judged(a.is_some(), b.is_some(), a == b)
        }
        "id" => (id(expected) == id(actual), ""),
        _ => (value_text(expected) == value_text(actual), ""),
    }
}

/// whether a value, as a text, holds another; nothing holds nothing, and only that
pub fn value_contains(value: &Value, part: &Value) -> bool {
    if is_empty(value) || is_empty(part) {
        return is_empty(value) && is_empty(part);
    }
    value_text(value).contains(&value_text(part))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn empty_is_empty() {
        assert!(value_equal(&json!(null), &json!(""), ""));
        assert!(value_equal(&json!(""), &json!(null), "String"));
        assert!(!value_equal(&json!("a"), &json!(null), "String"));
        assert!(!value_equal(&json!(null), &json!(0), "Integer"));
    }

    #[test]
    fn times_are_moments() {
        assert!(value_equal(&json!("2026-01-01T15:30:00Z"), &json!("2026-01-02T00:30:00+09:00"), "DateTime"));
        assert!(value_equal(&json!("2026-01-01T15:30:00Z"), &json!("2026-01-01T15:30:00.000Z"), "DateTime"));
        assert!(!value_equal(&json!("2026-01-01T15:30:00Z"), &json!("2026-01-01T15:30:01Z"), "DateTime"));
        // one of them names no zone: held together as they are written
        assert!(value_equal(&json!("2026-01-01T15:30:00"), &json!("2026-01-01T15:30:00+09:00"), "DateTime"));
        // no time at all: as texts
        assert!(value_equal(&json!("soon"), &json!("soon"), "DateTime"));
    }

    #[test]
    fn numbers_and_ids() {
        assert!(value_equal(&json!(1), &json!(1.0), "Integer"));
        assert!(value_equal(&json!(0.1 + 0.2), &json!(0.3), "Decimal"));
        assert!(value_equal(&json!("ABC-1"), &json!("abc-1"), "Lookup"));
        assert!(!value_equal(&json!("ABC"), &json!("abc"), "String"));
        assert!(value_equal(&json!(true), &json!(true), "Boolean"));
        assert!(value_equal(&json!(true), &json!(1), ""));
        assert!(!value_equal(&json!(1), &json!("1"), ""));
    }

    #[test]
    fn a_value_among_the_others_of_its_class() {
        assert_eq!(value_order(&json!("12"), "number"), Some(Ordered::Number(12.0)));
        assert_eq!(value_order(&json!("x"), "number"), None);
        assert!(value_order(&json!("2026-01-01T00:00:00Z"), "time") < value_order(&json!("2026-01-01T00:00:00-01:00"), "time"));
        assert_eq!(value_order(&json!("Yes"), "boolean"), Some(Ordered::Flag(true)));
    }

    // the same table as backend/tests/test_check_pipeline.py
    #[test]
    fn values_of_two_types_are_read_as_one() {
        use serde_json::json;
        for (a, b, as_class, is_same) in [
            (json!("10"), json!(10), "number", true), (json!(" 10.0 "), json!(10), "number", true), (json!("1e3"), json!(1000.0), "number", true), (json!("010"), json!(10), "number", true),
            (json!("11"), json!(10), "number", false), (json!(true), json!(1), "number", true), (json!("2026-01-01"), json!("2026-01-01T00:00:00Z"), "time", true),
            (json!("2026-01-01T09:00:00+09:00"), json!("2026-01-01T00:00:00Z"), "time", true), (json!("2026-01-02"), json!("2026-01-01T00:00:00Z"), "time", false),
            (json!("Yes"), json!(true), "boolean", true), (json!("0"), json!(false), "boolean", true), (json!("no"), json!(true), "boolean", false), (json!("{AB01}"), json!("ab01"), "id", true),
            (json!(10.0), json!("10"), "text", true), (json!(10.5), json!("10.5"), "text", true), (json!(true), json!("true"), "text", true), (json!("A"), json!("a"), "text", false),
            (json!(""), Value::Null, "number", true), (Value::Null, json!(0), "number", false), (json!("a"), json!("a"), "", true), (json!("1"), json!(1), "", false), (json!("n/a"), json!("n/a"), "number", true),
        ] {
            assert_eq!(value_same_as(&a, &b, as_class), (is_same, ""), "{a} {b} {as_class}");
        }
        assert_eq!(value_same_as(&json!("1,000"), &json!(1000), "number"), (false, "source"));
        assert_eq!(value_same_as(&json!("1_000"), &json!(1000), "number"), (false, "source"));
        assert_eq!(value_same_as(&json!(1), &json!("one"), "number"), (false, "target"));
        assert!(value_contains(&json!("A-101"), &json!(101)) && value_contains(&json!(""), &Value::Null));
        assert!(!value_contains(&json!("A-101"), &json!("")) && !value_contains(&Value::Null, &json!("A")));
    }
}
