//! A value written as JSON exactly as the python backend writes it (`json.dumps`), so a file written by
//! either is the same file: the keys in their order, python's separators, python's numbers (repr of a
//! float), its escapes, and every character past ASCII escaped or not as asked.
//!
//! ```text
//! json_text(value, None, true)        json.dump(data, f)                     a state file of one line
//!                                                                             (the registration of a window)
//! json_text(value, Some(1), false)    json.dumps(data, ensure_ascii=False,   a file a person may open
//!                                     indent=1) + "\n" (fileio.json_write_atomic)
//! json_text(value, None, false)       json.dumps(data, ensure_ascii=False)   a line of the messages
//! json_line(value)                    json.dumps(data, ensure_ascii=False,   a line of a journal, of the
//!                                     separators=(',', ':'))                outcomes of a batch
//! ```

use serde_json::Value;

use crate::yaml_dump::float_repr_python;

/// how a value is laid out: one line with python's separators (", ", ": "), one line without spaces
/// (",", ":"), or a line per item, n spaces a level
#[derive(Clone, Copy)]
enum Layout {
    Line,
    Compact,
    Indent(usize),
}

/// `indent`: None, one line (", " and ": " between); Some(n), a line per item, n spaces a level
pub fn json_text(value: &Value, indent: Option<usize>, ensure_ascii: bool) -> String {
    let mut out = String::new();
    write(&mut out, value, indent.map(Layout::Indent).unwrap_or(Layout::Line), 0, ensure_ascii);
    out
}

/// one line without spaces, past ASCII as it is: `json.dumps(data, ensure_ascii=False, separators=(',', ':'))`
pub fn json_line(value: &Value) -> String {
    let mut out = String::new();
    write(&mut out, value, Layout::Compact, 0, false);
    out
}

fn write(out: &mut String, value: &Value, indent: Layout, level: usize, ensure_ascii: bool) {
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(flag) => out.push_str(if *flag { "true" } else { "false" }),
        Value::Number(number) => match number.as_f64().filter(|_| number.is_f64()) {
            Some(float) if float.is_nan() => out.push_str("NaN"),
            Some(float) if float.is_infinite() => out.push_str(if float > 0.0 { "Infinity" } else { "-Infinity" }),
            Some(float) => out.push_str(&float_repr_python(float)),
            None => out.push_str(&number.to_string()),
        },
        Value::String(text) => string_write(out, text, ensure_ascii),
        Value::Array(list) => {
            if list.is_empty() {
                out.push_str("[]");
                return;
            }
            out.push('[');
            for (index, item) in list.iter().enumerate() {
                separator_write(out, index, indent, level + 1);
                write(out, item, indent, level + 1, ensure_ascii);
            }
            close_write(out, indent, level);
            out.push(']');
        }
        Value::Object(map) => {
            if map.is_empty() {
                out.push_str("{}");
                return;
            }
            out.push('{');
            for (index, (key, item)) in map.iter().enumerate() {
                separator_write(out, index, indent, level + 1);
                string_write(out, key, ensure_ascii);
                out.push_str(if matches!(indent, Layout::Compact) { ":" } else { ": " });
                write(out, item, indent, level + 1, ensure_ascii);
            }
            close_write(out, indent, level);
            out.push('}');
        }
    }
}

fn separator_write(out: &mut String, index: usize, indent: Layout, level: usize) {
    match indent {
        Layout::Indent(width) => {
            if index > 0 {
                out.push(',');
            }
            out.push('\n');
            out.push_str(&" ".repeat(width * level));
        }
        Layout::Line => {
            if index > 0 {
                out.push_str(", ");
            }
        }
        Layout::Compact => {
            if index > 0 {
                out.push(',');
            }
        }
    }
}

fn close_write(out: &mut String, indent: Layout, level: usize) {
    if let Layout::Indent(width) = indent {
        out.push('\n');
        out.push_str(&" ".repeat(width * level));
    }
}

fn string_write(out: &mut String, text: &str, ensure_ascii: bool) {
    out.push('"');
    for one in text.chars() {
        match one {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0C}' => out.push_str("\\f"),
            one if (one as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", one as u32)),
            one if ensure_ascii && (one as u32) > 0x7E => {
                let mut unit = [0u16; 2];
                for part in one.encode_utf16(&mut unit) {
                    out.push_str(&format!("\\u{:04x}", part));
                }
            }
            one => out.push(one),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    // what python wrote: json.dumps(value), json.dumps(value, ensure_ascii=False, indent=1)
    #[test]
    fn it_writes_as_python_writes() {
        let value = json!({ "id": "1-2", "pid": 7, "time": 1797107755.8160942, "big": 1e16, "small": 0.00001, "name": "日本 \"x\"\n\u{1}\u{7f}", "list": [], "map": {}, "nested": [1, { "a": null, "b": true }] });
        let expected = format!("{{\"id\": \"1-2\", \"pid\": 7, \"time\": 1797107755.8160942, \"big\": 1e+16, \"small\": 1e-05, \"name\": \"{}{} \\\"x\\\"\\n{}{}\", \"list\": [], \"map\": {{}}, \"nested\": [1, {{\"a\": null, \"b\": true}}]}}", "\\u65e5", "\\u672c", "\\u0001", "\\u007f");
        assert_eq!(json_text(&value, None, true), expected);
        assert_eq!(json_text(&json!({ "a": [1, { "b": "日" }], "c": {} }), Some(1), false), "{\n \"a\": [\n  1,\n  {\n   \"b\": \"日\"\n  }\n ],\n \"c\": {}\n}");
        // a character past the basic plane: its two halves (UTF-16), as python escapes it
        let halves: String = ['"', '\\', 'u', 'd', '8', '3', 'd', '\\', 'u', 'd', 'e', '0', '0', '"'].iter().collect();
        assert_eq!(json_text(&json!("\u{1F600}"), None, true), halves);
        // json.dumps(value, ensure_ascii=False, separators=(',', ':'))
        assert_eq!(json_line(&json!({ "type": "run-end", "stat": { "a": { "waitSec": 0.0 } }, "list": [1, "日"] })), "{\"type\":\"run-end\",\"stat\":{\"a\":{\"waitSec\":0.0}},\"list\":[1,\"日\"]}");
    }
}
