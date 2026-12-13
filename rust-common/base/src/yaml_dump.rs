//! A value written as YAML exactly as the python backend writes it (`dmt/util/fileio.py` `yaml_dump`:
//! PyYAML's `safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000)`),
//! so a file written by either reads the same and looks the same: block style, a sequence in a mapping
//! not indented, an empty one written `[]` / `{}`, a text plain when PyYAML (YAML 1.1) reads it back as
//! the same text, else single-quoted, else double-quoted with escapes; lines wrapped past 1000 columns.
//!
//! This is the part of PyYAML's emitter (`yaml/emitter.py`) these options reach, written again: its
//! analysis of a text (`analyze_scalar`), the choice of a style, and the writing of each style
//! (`write_plain`, `write_single_quoted`, `write_double_quoted`, `write_indent`). Held to PyYAML by the
//! tests below, whose expected texts PyYAML wrote.
//!
//! `yaml_dump_block` writes a text of several lines as a block (`|`), a line of the text a line of the
//! dump, as `dmt/plan/plan_compare.py` `dump_text` does (its `_BlockDumper`): what two versions of a plan
//! are compared by, line by line (`write_literal`, `determine_block_hints`).

use serde_json::{Map, Value};

const BEST_WIDTH: usize = 1000;
const BEST_INDENT: usize = 2;

/// a value as the python backend writes it into a YAML file
pub fn yaml_dump(value: &Value) -> String {
    dump_with(value, false)
}

/// a value as the python backend writes it to compare it line by line: a text of several lines a block
/// of them (`|`), unless a line of it ends in white space or it holds a control character
pub fn yaml_dump_block(value: &Value) -> String {
    dump_with(value, true)
}

fn dump_with(value: &Value, is_block_text: bool) -> String {
    let mut emitter = Emitter { out: String::new(), column: 0, whitespace: true, indention: true, is_block_text, open_ended: false };
    match value {
        Value::Object(map) if !map.is_empty() => emitter.mapping(map, 0, true),
        Value::Array(list) if !list.is_empty() => emitter.sequence(list, 0, true),
        Value::Object(_) => emitter.write("{}"),
        Value::Array(_) => emitter.write("[]"),
        scalar => {
            let is_plain = emitter.scalar(scalar, BEST_INDENT, false);
            // a plain text at the root ends its document, as PyYAML marks it
            if is_plain {
                emitter.out.push_str("\n...\n");
                return emitter.out;
            }
        }
    }
    // the end of the document on a line of its own (a block already ended its line)
    if !(emitter.column == 0 && emitter.whitespace && emitter.indention) {
        emitter.line_break();
    }
    // a block keeping its last empty lines (|+) leaves the document open: PyYAML ends it so
    if emitter.open_ended {
        emitter.out.push_str("...\n");
    }
    emitter.out
}

struct Emitter {
    out: String,
    column: usize,
    whitespace: bool,
    indention: bool,
    /// texts of several lines written as blocks (yaml_dump_block)
    is_block_text: bool,
    /// a block keeping its last empty lines was the last thing written
    open_ended: bool,
}

fn is_break(one: char) -> bool {
    matches!(one, '\n' | '\u{85}' | '\u{2028}' | '\u{2029}')
}

fn is_blank_or_end(one: Option<char>) -> bool {
    matches!(one, None | Some('\0' | ' ' | '\t' | '\r' | '\n' | '\u{85}' | '\u{2028}' | '\u{2029}'))
}

impl Emitter {
    fn write(&mut self, text: &str) {
        self.column += text.chars().count();
        self.out.push_str(text);
    }

    fn line_break(&mut self) {
        self.line_break_of('\n');
    }

    /// a line ended by the break a text holds (\n, or \u{85}, \u{2028}, \u{2029} written as they are)
    fn line_break_of(&mut self, one: char) {
        self.out.push(one);
        self.whitespace = true;
        self.indention = true;
        self.column = 0;
    }

    fn indent_write(&mut self, indent: usize) {
        if !self.indention || self.column > indent || (self.column == indent && !self.whitespace) {
            self.line_break();
        }
        if self.column < indent {
            self.whitespace = true;
            let pad = " ".repeat(indent - self.column);
            self.write(&pad);
        }
    }

    fn indicator(&mut self, indicator: &str, need_whitespace: bool, whitespace: bool, indention: bool) {
        let text = if self.whitespace || !need_whitespace { indicator.to_string() } else { format!(" {indicator}") };
        self.whitespace = whitespace;
        self.indention = self.indention && indention;
        self.open_ended = false;
        self.write(&text);
    }

    /// a mapping whose keys stand at `indent`; `is_first_inline`: its first key goes where the line is
    /// (the root, an item of a sequence)
    fn mapping(&mut self, map: &Map<String, Value>, indent: usize, is_first_inline: bool) {
        let _ = is_first_inline;
        for (key, value) in map {
            // where the line is already (the root, after the dash of an item), else on a line of its own
            self.indent_write(indent);
            let key_value = Value::String(key.clone());
            if is_simple_key(key) {
                self.scalar(&key_value, indent + BEST_INDENT, true);
                self.indicator(":", false, false, false);
            } else {
                // a key that cannot stand on its own line (empty, several lines): ? key, then : value
                self.indicator("?", true, false, true);
                self.scalar(&key_value, indent + BEST_INDENT, false);
                self.indent_write(indent);
                self.indicator(":", true, false, true);
            }
            self.value(value, indent, true);
        }
    }

    /// a sequence whose items stand at `indent`
    fn sequence(&mut self, list: &[Value], indent: usize, is_first_inline: bool) {
        let _ = is_first_inline;
        for item in list {
            self.indent_write(indent);
            self.indicator("-", true, false, true);
            self.value(item, indent, false);
        }
    }

    /// what follows a key or a dash; `indent`: that of the collection holding it
    fn value(&mut self, value: &Value, indent: usize, is_mapping_value: bool) {
        match value {
            Value::Object(map) if !map.is_empty() => {
                self.mapping(map, indent + BEST_INDENT, !is_mapping_value);
            }
            Value::Array(list) if !list.is_empty() => {
                // a sequence after `key:` is not indented; in a sequence, or after the `:` of a `? key`, it is
                let inner = if is_mapping_value && !self.indention { indent } else { indent + BEST_INDENT };
                self.sequence(list, inner, !is_mapping_value);
            }
            Value::Object(_) => self.flow_empty("{}"),
            Value::Array(_) => self.flow_empty("[]"),
            scalar => {
                self.scalar(scalar, indent + BEST_INDENT, false);
            }
        }
    }

    fn flow_empty(&mut self, text: &str) {
        let first = &text[..1];
        self.indicator(first, true, true, false);
        self.indicator(&text[1..], false, false, false);
    }

    /// a scalar; `indent`: where a line of it goes on; answers whether it was written plain
    fn scalar(&mut self, value: &Value, indent: usize, is_simple_key: bool) -> bool {
        let text = match value {
            Value::Null => "null".to_string(),
            Value::Bool(flag) => flag.to_string(),
            Value::Number(number) => match number.as_f64().filter(|_| number.is_f64()) {
                Some(float) => float_repr(float),
                None => number.to_string(),
            },
            Value::String(text) if self.is_block_text && is_block_text(text) => {
                // a block asked for: written so where PyYAML allows one, else double-quoted
                if !is_simple_key && analyze(text).allow_block {
                    self.literal(text, indent);
                } else {
                    self.double_quoted(text, indent, !is_simple_key);
                }
                return false;
            }
            Value::String(text) => {
                return match style_of(text, is_simple_key) {
                    Style::Plain => {
                        self.plain(text, indent, !is_simple_key);
                        true
                    }
                    Style::Single => {
                        self.single_quoted(text, indent, !is_simple_key);
                        false
                    }
                    Style::Double => {
                        self.double_quoted(text, indent, !is_simple_key);
                        false
                    }
                };
            }
            _ => unreachable!("a collection is not a scalar"),
        };
        self.plain(&text, indent, !is_simple_key);
        true
    }

    fn plain(&mut self, text: &str, indent: usize, split: bool) {
        if text.is_empty() {
            return;
        }
        if !self.whitespace {
            self.write(" ");
        }
        self.whitespace = false;
        self.indention = false;
        let chars: Vec<char> = text.chars().collect();
        let (mut spaces, mut start) = (false, 0);
        for end in 0..=chars.len() {
            let one = chars.get(end).copied();
            if spaces {
                if one != Some(' ') {
                    if start + 1 == end && self.column > BEST_WIDTH && split {
                        self.indent_write(indent);
                        self.whitespace = false;
                        self.indention = false;
                    } else {
                        let part: String = chars[start..end].iter().collect();
                        self.write(&part);
                    }
                    start = end;
                }
            } else if one.is_none() || one.is_some_and(|one| one == ' ' || is_break(one)) {
                let part: String = chars[start..end].iter().collect();
                self.write(&part);
                start = end;
            }
            if let Some(one) = one {
                spaces = one == ' ';
            }
        }
    }

    /// a text as a block (`|`), each of its lines on a line indented to `indent`: PyYAML's write_literal
    fn literal(&mut self, text: &str, indent: usize) {
        let chars: Vec<char> = text.chars().collect();
        let mut hints = String::new();
        if let Some(&first) = chars.first() {
            if first == ' ' || is_break(first) {
                hints.push_str(&BEST_INDENT.to_string());
            }
            let last = chars[chars.len() - 1];
            if !is_break(last) {
                hints.push('-');
            } else if chars.len() == 1 || is_break(chars[chars.len() - 2]) {
                hints.push('+');
            }
        }
        self.indicator(&format!("|{hints}"), true, false, false);
        if hints.ends_with('+') {
            self.open_ended = true;
        }
        self.line_break();
        let mut breaks = true;
        let (mut start, mut end) = (0usize, 0usize);
        while end <= chars.len() {
            let one = chars.get(end).copied();
            if breaks {
                if one.is_none_or(|one| !is_break(one)) {
                    for &each in &chars[start..end] {
                        self.line_break_of(each);
                    }
                    if one.is_some() {
                        self.indent_write(indent);
                    }
                    start = end;
                }
            } else if one.is_none_or(is_break) {
                let data: String = chars[start..end].iter().collect();
                self.write(&data);
                if one.is_none() {
                    self.line_break();
                }
                start = end;
            }
            if let Some(one) = one {
                breaks = is_break(one);
            }
            end += 1;
        }
    }

    fn single_quoted(&mut self, text: &str, indent: usize, split: bool) {
        self.indicator("'", true, false, false);
        let chars: Vec<char> = text.chars().collect();
        let (mut spaces, mut breaks, mut start) = (false, false, 0);
        let mut end = 0;
        while end <= chars.len() {
            let one = chars.get(end).copied();
            if spaces {
                if one != Some(' ') {
                    if start + 1 == end && self.column > BEST_WIDTH && split && start != 0 && end != chars.len() {
                        self.indent_write(indent);
                    } else {
                        let part: String = chars[start..end].iter().collect();
                        self.write(&part);
                    }
                    start = end;
                }
            } else if breaks {
                if one.is_none_or(|one| !is_break(one)) {
                    if chars[start] == '\n' {
                        self.line_break();
                    }
                    for brk in &chars[start..end] {
                        if *brk == '\n' {
                            self.line_break();
                        } else {
                            self.out.push(*brk);
                            self.whitespace = true;
                            self.indention = true;
                            self.column = 0;
                        }
                    }
                    self.indent_write(indent);
                    start = end;
                }
            } else if one.is_none_or(|one| one == ' ' || one == '\'' || is_break(one)) && start < end {
                let part: String = chars[start..end].iter().collect();
                self.write(&part);
                start = end;
            }
            if one == Some('\'') {
                self.write("''");
                start = end + 1;
            }
            if let Some(one) = one {
                spaces = one == ' ';
                breaks = is_break(one);
            }
            end += 1;
        }
        self.indicator("'", false, false, false);
    }

    fn double_quoted(&mut self, text: &str, indent: usize, split: bool) {
        self.indicator("\"", true, false, false);
        let chars: Vec<char> = text.chars().collect();
        let (mut start, mut end) = (0usize, 0usize);
        while end <= chars.len() {
            let one = chars.get(end).copied();
            let is_escaped = match one {
                None => true,
                Some(one) => matches!(one, '"' | '\\' | '\u{85}' | '\u{2028}' | '\u{2029}' | '\u{FEFF}') || !(('\u{20}'..='\u{7E}').contains(&one) || ('\u{A0}'..='\u{D7FF}').contains(&one) || ('\u{E000}'..='\u{FFFD}').contains(&one)),
            };
            if is_escaped {
                if start < end {
                    let part: String = chars[start..end].iter().collect();
                    self.write(&part);
                    start = end;
                }
                if let Some(one) = one {
                    let escaped = match one {
                        '\0' => "\\0".to_string(),
                        '\u{07}' => "\\a".to_string(),
                        '\u{08}' => "\\b".to_string(),
                        '\t' => "\\t".to_string(),
                        '\n' => "\\n".to_string(),
                        '\u{0B}' => "\\v".to_string(),
                        '\u{0C}' => "\\f".to_string(),
                        '\r' => "\\r".to_string(),
                        '\u{1B}' => "\\e".to_string(),
                        '"' => "\\\"".to_string(),
                        '\\' => "\\\\".to_string(),
                        '\u{85}' => "\\N".to_string(),
                        '\u{A0}' => "\\_".to_string(),
                        '\u{2028}' => "\\L".to_string(),
                        '\u{2029}' => "\\P".to_string(),
                        other if (other as u32) <= 0xFF => format!("\\x{:02X}", other as u32),
                        other if (other as u32) <= 0xFFFF => format!("\\u{:04X}", other as u32),
                        other => format!("\\U{:08X}", other as u32),
                    };
                    self.write(&escaped);
                    start = end + 1;
                }
            }
            if 0 < end && end + 1 < chars.len() && (one == Some(' ') || start >= end) && self.column + end.saturating_sub(start) > BEST_WIDTH && split {
                let mut part: String = chars[start.min(end)..end].iter().collect();
                part.push('\\');
                if start < end {
                    start = end;
                }
                self.write(&part);
                self.indent_write(indent);
                self.whitespace = false;
                self.indention = false;
                if chars.get(start) == Some(&' ') {
                    self.write("\\");
                }
            }
            end += 1;
        }
        self.indicator("\"", false, false, false);
    }
}

/// a key PyYAML writes as `key:` (otherwise `? key`): short, not empty, on one line
fn is_simple_key(key: &str) -> bool {
    let analysis = analyze(key);
    key.chars().count() < 128 && !analysis.is_empty && !analysis.is_multiline
}

enum Style {
    Plain,
    Single,
    Double,
}

fn style_of(text: &str, is_simple_key: bool) -> Style {
    let analysis = analyze(text);
    // plain only when PyYAML reads it back as this very text, not as a truth, a number, nothing, a date
    if is_text_when_plain(text) && !(is_simple_key && (analysis.is_empty || analysis.is_multiline)) && analysis.allow_block_plain {
        return Style::Plain;
    }
    if analysis.allow_single_quoted && !(is_simple_key && analysis.is_multiline) {
        return Style::Single;
    }
    Style::Double
}

struct Analysis {
    is_empty: bool,
    is_multiline: bool,
    allow_block_plain: bool,
    allow_single_quoted: bool,
    allow_block: bool,
}

/// a text dump_text's _BlockDumper asks to be a block: of several lines, none ending in white space, no
/// control character but the line break
fn is_block_text(text: &str) -> bool {
    text.contains('\n') && !text.split('\n').any(|line| line.ends_with(char::is_whitespace)) && !text.chars().any(|one| (one as u32) < 32 && one != '\n')
}

/// PyYAML's analyze_scalar, as far as the style of a block is concerned
fn analyze(text: &str) -> Analysis {
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return Analysis { is_empty: true, is_multiline: false, allow_block_plain: true, allow_single_quoted: true, allow_block: false };
    }
    let mut block_indicators = text.starts_with("---") || text.starts_with("...");
    let (mut line_breaks, mut special_characters) = (false, false);
    let (mut leading_space, mut leading_break, mut trailing_space, mut trailing_break) = (false, false, false, false);
    let (mut break_space, mut space_break) = (false, false);
    let (mut previous_space, mut previous_break) = (false, false);
    let mut preceded_by_whitespace = true;
    let mut followed_by_whitespace = chars.len() == 1 || is_blank_or_end(chars.get(1).copied());
    for (index, &one) in chars.iter().enumerate() {
        if index == 0 {
            if "#,[]{}&*!|>'\"%@`".contains(one) {
                block_indicators = true;
            }
            if (one == '?' || one == ':') && followed_by_whitespace {
                block_indicators = true;
            }
            if one == '-' && followed_by_whitespace {
                block_indicators = true;
            }
        } else {
            if one == ':' && followed_by_whitespace {
                block_indicators = true;
            }
            if one == '#' && preceded_by_whitespace {
                block_indicators = true;
            }
        }
        if is_break(one) {
            line_breaks = true;
        }
        if !(one == '\n' || ('\u{20}'..='\u{7E}').contains(&one)) {
            let is_unicode = (one == '\u{85}' || ('\u{A0}'..='\u{D7FF}').contains(&one) || ('\u{E000}'..='\u{FFFD}').contains(&one) || ('\u{10000}'..'\u{10FFFF}').contains(&one)) && one != '\u{FEFF}';
            if !is_unicode {
                special_characters = true;
            }
        }
        if one == ' ' {
            if index == 0 {
                leading_space = true;
            }
            if index == chars.len() - 1 {
                trailing_space = true;
            }
            if previous_break {
                break_space = true;
            }
            previous_space = true;
            previous_break = false;
        } else if is_break(one) {
            if index == 0 {
                leading_break = true;
            }
            if index == chars.len() - 1 {
                trailing_break = true;
            }
            if previous_space {
                space_break = true;
            }
            previous_space = false;
            previous_break = true;
        } else {
            previous_space = false;
            previous_break = false;
        }
        preceded_by_whitespace = is_blank_or_end(Some(one));
        followed_by_whitespace = index + 2 >= chars.len() || is_blank_or_end(chars.get(index + 2).copied());
    }
    let mut allow_block_plain = true;
    let mut allow_single_quoted = true;
    let mut allow_block = true;
    if leading_space || leading_break || trailing_space || trailing_break {
        allow_block_plain = false;
    }
    if trailing_space {
        allow_block = false;
    }
    if break_space {
        allow_block_plain = false;
        allow_single_quoted = false;
    }
    if space_break || special_characters {
        allow_block_plain = false;
        allow_single_quoted = false;
        allow_block = false;
    }
    if line_breaks || block_indicators {
        allow_block_plain = false;
    }
    Analysis { is_empty: false, is_multiline: line_breaks, allow_block_plain, allow_single_quoted, allow_block }
}

/// whether PyYAML's resolver (YAML 1.1) reads a plain text back as a text: not a truth (yes, off …), a
/// number (1_000, 0x1f, 1:20, .5, .inf), nothing (null, ~, the empty text), a date, << or =. Only the
/// rules of its first character are tried, as PyYAML does
fn is_text_when_plain(text: &str) -> bool {
    let Some(first) = text.chars().next() else { return false };
    let is = |pattern: &str| regex_match(pattern, text);
    let bool_rule = r"^(?:yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF)$";
    let float_rule = r"^(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$";
    let int_rule = r"^(?:[-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+|[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+)$";
    let null_rule = r"^(?:~|null|Null|NULL)$";
    let time_rule = r"^(?:[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]|[0-9][0-9][0-9][0-9]-[0-9][0-9]?-[0-9][0-9]?(?:[Tt]|[ \t]+)[0-9][0-9]?:[0-9][0-9]:[0-9][0-9](?:\.[0-9]*)?(?:[ \t]*(?:Z|[-+][0-9][0-9]?(?::[0-9][0-9])?))?)$";
    let is_other = match first {
        'y' | 'Y' | 'n' | 'N' | 't' | 'T' | 'f' | 'F' | 'o' | 'O' => is(bool_rule) || (matches!(first, 'n' | 'N') && is(null_rule)),
        '-' | '+' => is(float_rule) || is(int_rule),
        '0'..='9' => is(float_rule) || is(int_rule) || is(time_rule),
        '.' => is(float_rule),
        '~' => is(null_rule),
        '<' => text == "<<",
        '=' => text == "=",
        _ => false,
    };
    !is_other
}

fn regex_match(pattern: &str, text: &str) -> bool {
    use std::collections::HashMap;
    use std::sync::{Mutex, OnceLock};
    static CACHE: OnceLock<Mutex<HashMap<String, regex::Regex>>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    let mut cache = cache.lock().unwrap_or_else(|poison| poison.into_inner());
    let regex = cache.entry(pattern.to_string()).or_insert_with(|| regex::Regex::new(pattern).expect("a rule of PyYAML's resolver"));
    regex.is_match(text)
}

/// a number of floating point as PyYAML writes it: python's repr, with ".0" before an exponent that has
/// no point: 1.0, 1.0e+20, 1.0e-05, .inf, -.inf, .nan
pub fn float_repr(number: f64) -> String {
    if number.is_nan() {
        return ".nan".into();
    }
    if number.is_infinite() {
        return if number > 0.0 { ".inf".into() } else { "-.inf".into() };
    }
    let text = float_repr_python(number);
    if !text.contains('.') && text.contains('e') { text.replacen('e', ".0e", 1) } else { text }
}

/// a finite number of floating point as python's repr writes it: the shortest digits that read back
/// as the number, positional from 1e-4 to 1e16 (1.0, 0.0001, 1000000000000000.0), else with an
/// exponent of at least two digits (1e+16, 1e-05, 1.5e+20)
pub fn float_repr_python(number: f64) -> String {
    if number == 0.0 {
        return if number.is_sign_negative() { "-0.0".into() } else { "0.0".into() };
    }
    // the shortest digits that read back as the number, and the power of ten of the first one
    let exp_text = format!("{:e}", number.abs());
    let (mantissa, exponent) = exp_text.split_once('e').unwrap_or((&exp_text, "0"));
    let exponent: i32 = exponent.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(char::is_ascii_digit).collect();
    let sign = if number < 0.0 { "-" } else { "" };
    let text = if (-4..16).contains(&exponent) {
        if exponent >= 0 {
            let point = exponent as usize + 1;
            if digits.len() <= point {
                format!("{}{}.0", digits, "0".repeat(point - digits.len()))
            } else {
                format!("{}.{}", &digits[..point], &digits[point..])
            }
        } else {
            format!("0.{}{}", "0".repeat((-exponent - 1) as usize), digits)
        }
    } else {
        let mantissa = if digits.len() > 1 { format!("{}.{}", &digits[..1], &digits[1..]) } else { digits.clone() };
        format!("{mantissa}e{}{:02}", if exponent < 0 { "-" } else { "+" }, exponent.abs())
    };
    format!("{sign}{text}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    // each case: a value, and what PyYAML wrote of it (yaml.safe_dump(…, allow_unicode=True,
    // sort_keys=False, default_flow_style=False, width=1000))
    // each line: a value, a tab, what dmt/plan/plan_compare.py dump_text wrote of it (JSON both)
    const BLOCK_CASE_LIST: &str = r#"{"a": "line one\nline two", "b": ["x\ny\n", "z"]}	"a: |-\n  line one\n  line two\nb:\n- |\n  x\n  y\n- z\n"
{"k": "a\n\nb\n\n"}	"k: |+\n  a\n\n  b\n\n...\n"
{"k": " lead\nx"}	"k: |2-\n   lead\n  x\n"
{"k": "\nstart"}	"k: |2-\n\n  start\n"
{"k": "tail \nx"}	"k: \"tail \\nx\"\n"
{"k": "a\tb\nc"}	"k: \"a\\tb\\nc\"\n"
{"k": "x\u2028y\nz"}	"k: |-\n  x\u2028  y\n  z\n"
{"list": [{"t": "q\nr"}], "after": 1}	"list:\n- t: |-\n    q\n    r\nafter: 1\n"
{"k": "a\nb", "last": "c\n\n"}	"k: |-\n  a\n  b\nlast: |+\n  c\n\n...\n"
{"x\ny": "v"}	"? |-\n  x\n  y\n: v\n"
{"k": "one\n"}	"k: |\n  one\n"
{"k": "\n"}	"k: |2+\n\n...\n"
{"n": {"deep": "a\nb\n"}}	"n:\n  deep: |\n    a\n    b\n"
{"k": "a\u007fb\nc"}	"k: \"a\\x7Fb\\nc\"\n"
{"k": "a \u2028b\nc"}	"k: \"a \\Lb\\nc\"\n"
{"k": "a\n  indented\nb"}	"k: |-\n  a\n    indented\n  b\n""#;

    #[test]
    fn texts_of_lines_are_blocks_as_dump_text_writes_them() {
        for line in BLOCK_CASE_LIST.lines() {
            let (value, expected) = line.split_once('\t').expect("a case");
            let value: Value = serde_json::from_str(value).expect("a value");
            let expected: String = serde_json::from_str(expected).expect("a text");
            assert_eq!(yaml_dump_block(&value), expected, "{value}");
        }
    }

    #[test]
    fn it_writes_as_pyyaml_writes() {
        let case_list: Vec<(Value, &str)> = vec![
            (json!({"a": 1, "b": "text", "c": true, "d": null, "e": 1.5, "f": [], "g": {}}), "a: 1\nb: text\nc: true\nd: null\ne: 1.5\nf: []\ng: {}\n"),
            (json!({"network": {"trustWindowsCertificates": true}, "reactDoc": {"pathCandidateList": ["../react-doc", "~/x"]}}), "network:\n  trustWindowsCertificates: true\nreactDoc:\n  pathCandidateList:\n  - ../react-doc\n  - ~/x\n"),
            (json!({"list": [{"a": 1, "b": [1, 2]}, [1, [2, 3]], "x"]}), "list:\n- a: 1\n  b:\n  - 1\n  - 2\n- - 1\n  - - 2\n    - 3\n- x\n"),
            (json!({"nested": {"deep": {"deeper": ["a", {"k": "v"}]}}, "after": 2}), "nested:\n  deep:\n    deeper:\n    - a\n    - k: v\nafter: 2\n"),
            (json!({"multi": "line one\nline two", "key with space": 1, "日本": "語"}), "multi: 'line one\n\n  line two'\nkey with space: 1\n日本: 語\n"),
            (json!({"f": [0.1, 1.0, 1e20, 1e-5, 123456789.123, -2.5, 1e16, 1e15]}), "f:\n- 0.1\n- 1.0\n- 1.0e+20\n- 1.0e-05\n- 123456789.123\n- -2.5\n- 1.0e+16\n- 1000000000000000.0\n"),
            (json!([1, "a", {"x": null}]), "- 1\n- a\n- x: null\n"),
            (json!({"empty": "", "space": " ", "x": [null, true, false]}), "empty: ''\nspace: ' '\nx:\n- null\n- true\n- false\n"),
            (json!({"k": "a b\tc"}), "k: \"a b\\tc\"\n"),
            (json!({"k": "x\u{85}y\u{2028}z\u{07}"}), "k: \"x\\Ny\\Lz\\a\"\n"),
            (json!({"a b: c": 1, "": 2, "x\ny": 3}), "'a b: c': 1\n? ''\n: 2\n? 'x\n\n  y'\n: 3\n"),
            (json!({"k": " a\nb"}), "k: ' a\n\n  b'\n"),
            (json!({"k": "a \nb"}), "k: \"a \\nb\"\n"),
            (json!({"j": [{}], "k": [[]]}), "j:\n- {}\nk:\n- []\n"),
            (json!({"k": 100000000000000000000u128 as f64, "n": -0.0}), "k: 1.0e+20\nn: -0.0\n"),
            (json!({}), "{}\n"),
            (json!({"._": 1, ".5_": 2}), "._: 1\n'.5_': 2\n"),
        ];
        for (value, expected) in case_list {
            assert_eq!(yaml_dump(&value), expected, "{value}");
        }
    }

    #[test]
    fn a_text_is_quoted_when_pyyaml_would_read_it_as_something_else() {
        let text_list = ["yes", "no", "on", "off", "true", "null", "~", "", "123", "1.5", "0x1f", "1_000", "2026-12-13", "1:20", ".5", "=", "<<", "1e3", "1.0e+3", "-", "- a", "a: b", "a #b", "a#b", "#x", ":x", "x:", "?", "? x", "@x", "`x", "%x", "!x", "&x", "*x", "|x", ">x", "'x", "\"x", "[x", "{x", "x,y", "x[y]", "---", "...x", " lead", "trail ", "tab\there", "日本語", "a\nb", "a\n\nb", "\nlead", "trail\n", "it's", "a  b", "C:\\path\\to", "http://x:1/a", "-1", "+1", "0", "00", "0o7", "NaN", ".nan", "Yes", "Y", "n", "~x", "null x"];
        let expected = "s:\n- 'yes'\n- 'no'\n- 'on'\n- 'off'\n- 'true'\n- 'null'\n- '~'\n- ''\n- '123'\n- '1.5'\n- '0x1f'\n- '1_000'\n- '2026-12-13'\n- '1:20'\n- '.5'\n- '='\n- '<<'\n- 1e3\n- '1.0e+3'\n- '-'\n- '- a'\n- 'a: b'\n- 'a #b'\n- a#b\n- '#x'\n- :x\n- 'x:'\n- '?'\n- '? x'\n- '@x'\n- '`x'\n- '%x'\n- '!x'\n- '&x'\n- '*x'\n- '|x'\n- '>x'\n- '''x'\n- '\"x'\n- '[x'\n- '{x'\n- x,y\n- x[y]\n- '---'\n- '...x'\n- ' lead'\n- 'trail '\n- \"tab\\there\"\n- 日本語\n- 'a\n\n  b'\n- 'a\n\n\n  b'\n- '\n\n  lead'\n- 'trail\n\n  '\n- it's\n- a  b\n- C:\\path\\to\n- http://x:1/a\n- '-1'\n- '+1'\n- '0'\n- '00'\n- 0o7\n- NaN\n- '.nan'\n- 'Yes'\n- Y\n- n\n- ~x\n- null x\n";
        assert_eq!(yaml_dump(&json!({ "s": text_list.to_vec() })), expected);
    }

    #[test]
    fn a_long_line_is_wrapped_past_1000_columns() {
        let text = "word ".repeat(230);
        let out = yaml_dump(&json!({ "long": text }));
        let line_list: Vec<&str> = out.split('\n').collect();
        assert_eq!(line_list.iter().map(|line| line.chars().count()).collect::<Vec<_>>(), vec![1001, 158, 0]);
        assert!(line_list[1].starts_with("  word"));
    }
}
