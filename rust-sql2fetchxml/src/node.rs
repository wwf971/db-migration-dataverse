//! What every part of the tool reads its trees with: a node of a statement is a JSON object, as python's
//! dicts are (the answers carry them: the statement of a conversion, its plan), so its keys and their order
//! are python's. These read a key of a node as python reads `node['key']`, and say a text as python's
//! `repr` says it in a message.

use serde_json::{Map, Value};

/// a node made of its keys in order
pub fn obj(pair_list: Vec<(&str, Value)>) -> Value {
    let mut out = Map::new();
    for (key, value) in pair_list {
        out.insert(key.to_string(), value);
    }
    Value::Object(out)
}

/// the text of a key ('' when it is none or no text)
pub fn s<'a>(node: &'a Value, key: &str) -> &'a str {
    node.get(key).and_then(Value::as_str).unwrap_or("")
}

/// a key holding a text, None when it is none
pub fn so<'a>(node: &'a Value, key: &str) -> Option<&'a str> {
    node.get(key).and_then(Value::as_str)
}

/// whether a key is python-true
pub fn b(node: &Value, key: &str) -> bool {
    dmt_base::value::truthy(node.get(key))
}

/// a key holding a whole number (an offset in the text)
pub fn n(node: &Value, key: &str) -> usize {
    node.get(key).and_then(Value::as_u64).unwrap_or(0) as usize
}

/// a key holding a list (empty when it is none)
pub fn l<'a>(node: &'a Value, key: &str) -> &'a [Value] {
    node.get(key).and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[])
}

/// a key holding a node, None when it is none or null
pub fn o<'a>(node: &'a Value, key: &str) -> Option<&'a Value> {
    node.get(key).filter(|one| !one.is_null())
}

/// whether a key holds a node: python's `if node['key']`
pub fn has(node: &Value, key: &str) -> bool {
    b(node, key)
}

/// the type of a node
pub fn t(node: &Value) -> &str {
    s(node, "type")
}

/// whether a character is one python's str.isprintable() refuses
fn is_unprintable(one: char) -> bool {
    one.is_control()
        || (one.is_whitespace() && one != ' ')
        || matches!(one, '\u{ad}' | '\u{600}'..='\u{605}' | '\u{61c}' | '\u{6dd}' | '\u{70f}' | '\u{180e}' | '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{2064}' | '\u{2066}'..='\u{206f}' | '\u{feff}' | '\u{fff9}'..='\u{fffb}')
        || ('\u{e000}'..='\u{f8ff}').contains(&one)
}

/// a text as python's repr() says it: 'abc', "it's", '\n'
pub fn py_repr(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') { '"' } else { '\'' };
    let mut out = String::new();
    out.push(quote);
    for one in text.chars() {
        match one {
            '\\' => out.push_str("\\\\"),
            '\t' => out.push_str("\\t"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            _ if one == quote => {
                out.push('\\');
                out.push(one);
            }
            _ if is_unprintable(one) => {
                let code = one as u32;
                if code < 0x100 {
                    out.push_str(&format!("\\x{code:02x}"));
                } else if code < 0x10000 {
                    out.push_str(&format!("\\u{code:04x}"));
                } else {
                    out.push_str(&format!("\\U{code:08x}"));
                }
            }
            _ => out.push(one),
        }
    }
    out.push(quote);
    out
}

/// python's str.isdigit() of a number as written: digits alone, at least one
pub fn is_digit(text: &str) -> bool {
    !text.is_empty() && text.chars().all(|one| one.is_ascii_digit())
}

/// the characters of a text from one offset to another (python's text[pos:end])
pub fn char_slice(text: &[char], pos: usize, end: usize) -> String {
    let end = end.min(text.len());
    if pos >= end { String::new() } else { text[pos..end].iter().collect() }
}

/// python's ' '.join(text.split()): the words of a text, one space between them
pub fn words(text: &str) -> String {
    text.split(dmt_base::value::is_space).filter(|one| !one.is_empty()).collect::<Vec<_>>().join(" ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_text_is_said_as_python_says_it() {
        assert_eq!(py_repr("abc"), "'abc'");
        assert_eq!(py_repr("it's"), "\"it's\"");
        assert_eq!(py_repr("'\""), "'\\'\"'");
        assert_eq!(py_repr("a\\b"), "'a\\\\b'");
        assert_eq!(py_repr("\n"), "'\\n'");
        assert_eq!(py_repr("\u{7}"), "'\\x07'");
        assert_eq!(py_repr("日本"), "'日本'");
        assert_eq!(py_repr("\u{a0}"), "'\\xa0'");
        assert_eq!(words("  a \n b\t"), "a b");
    }
}
