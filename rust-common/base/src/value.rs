//! Values as the Migration check reads them. The actions of a check were written first in Python
//! (backend/dmt/check, backend/dmt/etl), and a check run here must judge a row exactly as a check run
//! there: what is empty, what a value is as a text, what is true. These few functions say it once.

use serde_json::{Map, Value};

pub type Row = Map<String, Value>;

/// nothing, or an empty text: the two are one wherever a value is judged
pub fn is_empty(value: &Value) -> bool {
    match value {
        Value::Null => true,
        Value::String(text) => text.is_empty(),
        _ => false,
    }
}

pub fn is_empty_opt(value: Option<&Value>) -> bool {
    value.is_none_or(is_empty)
}

/// whether a value said in a file means yes: nothing, false, 0, an empty text, list or mapping do not
pub fn truthy(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::Bool(flag)) => *flag,
        Some(Value::Number(number)) => number.as_f64().is_some_and(|one| one != 0.0),
        Some(Value::String(text)) => !text.is_empty(),
        Some(Value::Array(list)) => !list.is_empty(),
        Some(Value::Object(map)) => !map.is_empty(),
    }
}

/// a number that is no yes-or-no
pub fn number_of(value: &Value) -> Option<f64> {
    match value {
        Value::Number(number) => number.as_f64(),
        _ => None,
    }
}

/// A float as a text, in the form the values of a check were first written in: the shortest digits
/// that read back the same, a `.0` on a whole number, an exponent below 1e-4 and from 1e16
pub fn float_text(number: f64) -> String {
    if number.is_nan() {
        return "nan".into();
    }
    if number.is_infinite() {
        return if number > 0.0 { "inf".into() } else { "-inf".into() };
    }
    if number == 0.0 {
        return if number.is_sign_negative() { "-0.0".into() } else { "0.0".into() };
    }
    // the shortest digits and the exponent: 1.2345e17
    let shortest = format!("{:e}", number.abs());
    let (mantissa, exponent) = shortest.split_once('e').unwrap_or((&shortest, "0"));
    let exponent: i32 = exponent.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(|one| one.is_ascii_digit()).collect();
    let sign = if number < 0.0 { "-" } else { "" };
    if (-4..16).contains(&exponent) {
        let text = if exponent < 0 {
            format!("0.{}{}", "0".repeat((-exponent - 1) as usize), digits)
        } else {
            let whole = (exponent + 1) as usize;
            if digits.len() <= whole {
                format!("{}{}.0", digits, "0".repeat(whole - digits.len()))
            } else {
                format!("{}.{}", &digits[..whole], &digits[whole..])
            }
        };
        return format!("{sign}{text}");
    }
    let head = &digits[..1];
    let tail = &digits[1..];
    let mantissa = if tail.is_empty() { head.to_string() } else { format!("{head}.{tail}") };
    format!("{sign}{mantissa}e{}{:02}", if exponent < 0 { "-" } else { "+" }, exponent.abs())
}

/// a value as a text: what a step, a key or a mapping reads of it
pub fn text_of(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Number(number) => {
            if let Some(whole) = number.as_i64() {
                whole.to_string()
            } else if let Some(whole) = number.as_u64() {
                whole.to_string()
            } else {
                float_text(number.as_f64().unwrap_or(0.0))
            }
        }
        Value::String(text) => text.clone(),
        other => other.to_string(),
    }
}

/// a text as python's repr writes it: in single quotes, or double ones when it holds a single quote and no
/// double one; the backslash, the quote and the characters of control escaped
pub fn py_repr_text(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') { '"' } else { '\'' };
    let mut out = String::new();
    out.push(quote);
    for one in text.chars() {
        match one {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            _ if one == quote => {
                out.push('\\');
                out.push(one);
            }
            _ if (one as u32) < 0x20 || one as u32 == 0x7f => out.push_str(&format!("\\x{:02x}", one as u32)),
            _ => out.push(one),
        }
    }
    out.push(quote);
    out
}

/// a value as python's repr writes it: a text quoted, a list [..], a mapping {'key': value}
pub fn py_repr(value: &Value) -> String {
    match value {
        Value::String(text) => py_repr_text(text),
        Value::Array(list) => format!("[{}]", list.iter().map(py_repr).collect::<Vec<_>>().join(", ")),
        Value::Object(map) => format!("{{{}}}", map.iter().map(|(key, one)| format!("{}: {}", py_repr_text(key), py_repr(one))).collect::<Vec<_>>().join(", ")),
        other => text_of(other),
    }
}

/// a value as python's str() writes it (in an f-string): a text as it is, anything else as its repr
pub fn py_str(value: &Value) -> String {
    match value {
        Value::String(text) => text.clone(),
        other => py_repr(other),
    }
}

/// a value read as a number: a number, a yes-or-no, or a text that says one
pub fn float_of(value: &Value) -> Option<f64> {
    match value {
        Value::Bool(flag) => Some(if *flag { 1.0 } else { 0.0 }),
        Value::Number(number) => number.as_f64(),
        Value::String(text) => {
            let text = strip(text);
            if text.is_empty() {
                return None;
            }
            text.replace('_', "").parse::<f64>().ok()
        }
        _ => None,
    }
}

/// white space as the texts of a check are trimmed of it: what Unicode calls white space, and the
/// four separators of ASCII (file, group, record, unit)
pub fn is_space(one: char) -> bool {
    one.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&one)
}

pub fn strip(text: &str) -> &str {
    text.trim_matches(is_space)
}

/// python's round(number, digits): the decimal nearest the number itself, a tie to the even digit
pub fn round_python(number: f64, digits: usize) -> f64 {
    format!("{number:.digits$}").parse().unwrap_or(number)
}

/// a number of JSON from a float; None for what JSON cannot say (not a number, an infinity)
pub fn float_value(number: f64) -> Option<Value> {
    serde_json::Number::from_f64(number).map(Value::Number)
}

/// a key of a mapping, as a text
pub fn text_at<'a>(map: &'a Value, key: &str) -> &'a str {
    map.get(key).and_then(Value::as_str).unwrap_or("")
}

/// a key of a mapping, as a list (none: empty)
pub fn list_at<'a>(map: &'a Value, key: &str) -> &'a [Value] {
    map.get(key).and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[])
}

/// A value written the same every time, whatever order its keys were read in: keys sorted, no
/// space. What a hash is taken of (the plan as run, an action)
pub fn canonical_json(value: &Value) -> String {
    let mut out = String::new();
    canonical_write(value, &mut out);
    out
}

fn canonical_write(value: &Value, out: &mut String) {
    match value {
        Value::Object(map) => {
            let mut key_list: Vec<&String> = map.keys().collect();
            key_list.sort();
            out.push('{');
            for (index, key) in key_list.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                out.push_str(&Value::String((*key).clone()).to_string());
                out.push(':');
                canonical_write(&map[*key], out);
            }
            out.push('}');
        }
        Value::Array(list) => {
            out.push('[');
            for (index, one) in list.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                canonical_write(one, out);
            }
            out.push(']');
        }
        other => out.push_str(&other.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    // what python's round(x, 3) gave: a tie of the number itself to the even digit
    #[test]
    fn a_number_is_rounded_as_python_rounds_it() {
        assert_eq!(round_python(0.5625, 3), 0.562);
        assert_eq!(round_python(0.0625, 3), 0.062);
        assert_eq!(round_python(0.1875, 3), 0.188);
        assert_eq!(round_python(2.0 / 3.0, 3), 0.667);
        assert_eq!(round_python(1.0, 3), 1.0);
    }

    #[test]
    fn a_float_reads_as_it_was_first_written() {
        assert_eq!(float_text(1.0), "1.0");
        assert_eq!(float_text(0.1), "0.1");
        assert_eq!(float_text(1234.56), "1234.56");
        assert_eq!(float_text(-2.5), "-2.5");
        assert_eq!(float_text(1e16), "1e+16");
        assert_eq!(float_text(1e-5), "1e-05");
        assert_eq!(float_text(0.0001), "0.0001");
        assert_eq!(float_text(123456789012345680.0), "1.2345678901234568e+17");
        assert_eq!(float_text(100.0), "100.0");
    }

    #[test]
    fn a_value_as_a_text() {
        assert_eq!(text_of(&json!(1)), "1");
        assert_eq!(text_of(&json!(1.0)), "1.0");
        assert_eq!(text_of(&json!(true)), "True");
        assert_eq!(text_of(&json!("a")), "a");
    }

    #[test]
    fn canonical_json_sorts_its_keys() {
        assert_eq!(canonical_json(&json!({"b": 1, "a": [{"d": null, "c": "x"}]})), r#"{"a":[{"c":"x","d":null}],"b":1}"#);
    }
}
