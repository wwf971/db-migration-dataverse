//! Two versions of a document compared (doc/dmt_core_plan.md#two-versions-compared), whatever the document
//! is, as python's `dmt/util/doc_diff.py` compares them, answer for answer. Two ways, both answered at once:
//!
//! ```text
//! as lines   the texts of the two versions, line by line, as git shows a change: hunks of lines kept,
//!            taken out and put in, with what changed inside a line whose words stayed (text_diff)
//! as items   the items of a list of the document (the actions of a plan) matched one to one, the same
//!            item found by its id, else by what it is about (its key), else by how much of it is alike;
//!            each pair compared key by key (value_diff), the rest of the document compared the same way
//!            (document_compare)
//! ```
//!
//! **A difference of spacing alone is told apart**: said and shown, marked `isSpacing`, and never counted
//! as a change of what the document says. Pure: every answer is plain data, worded by whoever shows it.
//!
//! ```text
//! path     where in the document: a list of segments, a key of a mapping (a text), an item of a list
//!          found by its key ({ item: key }) or by its place ({ index: n })
//! change   { path, kind: added | removed | changed | order, before?, after?, isSpacing?, pieceList? }
//! ```

use std::collections::{HashMap, HashSet};

use serde_json::{Map, Value, json};

use dmt_base::difflib::{SequenceMatcher, Tag, chars_of, text_ratio};
use dmt_base::value::{canonical_json, is_space, round_python};

use crate::plan::table::python_str;

/// a text longer than this is compared as a whole when it changed, its pieces not looked for
const PIECE_TEXT_MAX: usize = 4000;
/// lines of a block taken out and put in are paired for their pieces while the block is no larger
const PAIR_BLOCK_MAX: usize = 400;
/// two lines are one changed line (pieces shown) when at least so much of them is alike
const LINE_ALIKE_MIN: f64 = 0.45;
/// two items are the same item, by how much of what they say is alike, from so much on
const ITEM_ALIKE_MIN: f64 = 0.5;

/// the key the items of a list are found by, by where the list stands (the keys of mappings, an item of
/// a list as `[]`); None: by their place
pub type ListKeyOf<'a> = &'a dyn Fn(&[String]) -> Option<fn(&Value) -> Value>;

/// a value as python's json.dumps(…, sort_keys=True) says it: what two values are held equal by
fn plain(value: &Value) -> String {
    canonical_json(value)
}

pub fn spacing_free(text: &str) -> String {
    text.chars().filter(|one| !is_space(*one)).collect()
}

/// python's `not text.strip()`
fn is_blank(text: &str) -> bool {
    text.chars().all(is_space)
}

/// whether two texts differ only in their spacing (spaces, tabs, line breaks, empty lines)
pub fn is_spacing_only(before: &Value, after: &Value) -> bool {
    match (before, after) {
        (Value::String(one), Value::String(two)) => one != two && spacing_free(one) == spacing_free(two),
        _ => false,
    }
}

/// a key said by nothing: None, '', (), []
fn is_none_key(key: &Value) -> bool {
    match key {
        Value::Null => true,
        Value::String(text) => text.is_empty(),
        Value::Array(list) => list.is_empty(),
        _ => false,
    }
}

// ---------- the pieces of a text

struct Piece {
    text: String,
    kind: &'static str,
    is_spacing: bool,
}

fn piece_add(target: &mut Vec<Piece>, text: &str, kind: &'static str) {
    if text.is_empty() {
        return;
    }
    let is_spacing = kind != "same" && is_blank(text);
    if let Some(last) = target.last_mut().filter(|last| last.kind == kind && last.is_spacing == is_spacing) {
        last.text.push_str(text);
    } else {
        target.push(Piece { text: text.to_string(), kind, is_spacing });
    }
}

fn piece_value(list: &[Piece]) -> Value {
    Value::Array(
        list.iter()
            .map(|one| {
                let mut out = Map::new();
                out.insert("text".into(), json!(one.text));
                out.insert("kind".into(), json!(one.kind));
                if one.is_spacing {
                    out.insert("isSpacing".into(), json!(true));
                }
                Value::Object(out)
            })
            .collect(),
    )
}

/// what changed inside a text whose words mostly stayed: (before: [piece], after: [piece]), a piece
/// { text, kind: same | removed | added, isSpacing? }
pub fn piece_list_of(before: &str, after: &str) -> (Value, Value) {
    let (a, b) = (chars_of(before), chars_of(after));
    if a.len() > PIECE_TEXT_MAX || b.len() > PIECE_TEXT_MAX {
        return (json!([{ "text": before, "kind": "removed" }]), json!([{ "text": after, "kind": "added" }]));
    }
    let (mut out_before, mut out_after) = (Vec::new(), Vec::new());
    for one in SequenceMatcher::new(&a, &b).opcodes() {
        let (part_a, part_b): (String, String) = (a[one.i1..one.i2].iter().collect(), b[one.j1..one.j2].iter().collect());
        if one.tag == Tag::Equal {
            piece_add(&mut out_before, &part_a, "same");
            piece_add(&mut out_after, &part_b, "same");
        } else {
            piece_add(&mut out_before, &part_a, "removed");
            piece_add(&mut out_after, &part_b, "added");
        }
    }
    (piece_value(&out_before), piece_value(&out_after))
}

// ---------- as lines

struct Line {
    kind: &'static str,
    text: String,
    from: Option<usize>,
    to: Option<usize>,
    is_spacing: bool,
    piece_list: Option<Value>,
}

impl Line {
    fn new(kind: &'static str, text: &str, from: Option<usize>, to: Option<usize>, is_spacing: bool, piece_list: Option<Value>) -> Line {
        Line { kind, text: text.to_string(), from, to, is_spacing, piece_list }
    }

    fn value(&self) -> Value {
        let mut out = Map::new();
        out.insert("kind".into(), json!(self.kind));
        out.insert("text".into(), json!(self.text));
        if let Some(number) = self.from {
            out.insert("from".into(), json!(number));
        }
        if let Some(number) = self.to {
            out.insert("to".into(), json!(number));
        }
        if self.is_spacing {
            out.insert("isSpacing".into(), json!(true));
        }
        if let Some(list) = &self.piece_list {
            out.insert("pieceList".into(), list.clone());
        }
        Value::Object(out)
    }
}

/// python's str.splitlines(): the lines of a text, its breaks (\n, \r\n, \r, \v, \f, \x1c-\x1e, \x85,
///  ,  ) taken away, no last empty line after a last break
pub fn split_lines(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut line = String::new();
    let mut chars = text.chars().peekable();
    while let Some(one) = chars.next() {
        match one {
            '\r' => {
                if chars.peek() == Some(&'\n') {
                    chars.next();
                }
                out.push(std::mem::take(&mut line));
            }
            '\n' | '\u{0b}' | '\u{0c}' | '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}' => out.push(std::mem::take(&mut line)),
            _ => line.push(one),
        }
    }
    if !line.is_empty() {
        out.push(line);
    }
    out
}

/// a block of lines taken out (a) and put in (b) as git shows it, the lines paired where they can be: a
/// line put in again with other spacing (isSpacing), a line whose words mostly stayed (its pieces); an
/// empty line put in or taken out is of spacing too
fn block_lines(a: &[String], b: &[String], i0: usize, j0: usize, out: &mut Vec<Line>) {
    if a.len() + b.len() > PAIR_BLOCK_MAX {
        for (k, line) in a.iter().enumerate() {
            out.push(Line::new("removed", line, Some(i0 + k + 1), None, is_blank(line), None));
        }
        for (k, line) in b.iter().enumerate() {
            out.push(Line::new("added", line, None, Some(j0 + k + 1), is_blank(line), None));
        }
        return;
    }
    let (free_a, free_b): (Vec<String>, Vec<String>) = (a.iter().map(|one| spacing_free(one)).collect(), b.iter().map(|one| spacing_free(one)).collect());
    for code in SequenceMatcher::new(&free_a, &free_b).opcodes() {
        if code.tag == Tag::Equal {
            for k in 0..code.i2 - code.i1 {
                let (before, after) = (&a[code.i1 + k], &b[code.j1 + k]);
                let (piece_before, piece_after) = piece_list_of(before, after);
                out.push(Line::new("removed", before, Some(i0 + code.i1 + k + 1), None, true, Some(piece_before)));
                out.push(Line::new("added", after, None, Some(j0 + code.j1 + k + 1), true, Some(piece_after)));
            }
            continue;
        }
        let mut piece_by: HashMap<(bool, usize), Value> = HashMap::new();
        // the lines with words paired by their place among those with words: an empty line is spacing alone
        let worded_removed: Vec<usize> = (code.i1..code.i2).filter(|index| !is_blank(&a[*index])).collect();
        let worded_added: Vec<usize> = (code.j1..code.j2).filter(|index| !is_blank(&b[*index])).collect();
        for (index_a, index_b) in worded_removed.iter().zip(worded_added.iter()) {
            let (before, after) = (&a[*index_a], &b[*index_b]);
            if text_ratio(before, after) >= LINE_ALIKE_MIN {
                let (piece_before, piece_after) = piece_list_of(before, after);
                piece_by.insert((false, *index_a), piece_before);
                piece_by.insert((true, *index_b), piece_after);
            }
        }
        for index in code.i1..code.i2 {
            out.push(Line::new("removed", &a[index], Some(i0 + index + 1), None, is_blank(&a[index]), piece_by.remove(&(false, index))));
        }
        for index in code.j1..code.j2 {
            out.push(Line::new("added", &b[index], None, Some(j0 + index + 1), is_blank(&b[index]), piece_by.remove(&(true, index))));
        }
    }
}

/// the number of the first line of a side a hunk starting at low holds (git: the line before it when it
/// holds none)
fn start_of(line_list: &[Line], low: usize, is_from: bool) -> usize {
    let side = |one: &Line| if is_from { one.from } else { one.to };
    line_list[low..].iter().find_map(side).or_else(|| line_list[..low].iter().rev().find_map(side)).unwrap_or(0)
}

/// Two texts compared line by line, as git shows a change:
///
/// ```text
/// { isSame, isSpacingOnly, count: { added, removed, spacing }, lineCount: { before, after },
///   hunkList: [{ fromStart, fromCount, toStart, toCount, lineList: [line] }] }
/// ```
///
/// a line { kind: same | removed | added, text, from?, to?, isSpacing?, pieceList? }. Hunks hold the lines
/// changed with `context` lines around them; context None: one hunk of every line
pub fn text_diff(before: &str, after: &str, context: Option<usize>) -> Value {
    let (a, b) = (split_lines(before), split_lines(after));
    let mut line_list: Vec<Line> = Vec::new();
    for code in SequenceMatcher::new(&a, &b).opcodes() {
        if code.tag == Tag::Equal {
            for k in 0..code.i2 - code.i1 {
                line_list.push(Line::new("same", &a[code.i1 + k], Some(code.i1 + k + 1), Some(code.j1 + k + 1), false, None));
            }
        } else {
            block_lines(&a[code.i1..code.i2], &b[code.j1..code.j2], code.i1, code.j1, &mut line_list);
        }
    }
    let changed: Vec<usize> = line_list.iter().enumerate().filter(|(_, one)| one.kind != "same").map(|(index, _)| index).collect();
    let added = line_list.iter().filter(|one| one.kind == "added" && !one.is_spacing).count();
    let removed = line_list.iter().filter(|one| one.kind == "removed" && !one.is_spacing).count();
    let spacing = line_list.iter().filter(|one| one.kind != "same" && one.is_spacing).count();
    let mut hunk_list: Vec<Value> = Vec::new();
    if !changed.is_empty() {
        let span_list: Vec<(usize, usize)> = match context {
            None => vec![(0, line_list.len() - 1)],
            Some(context) => {
                let mut span_list: Vec<(usize, usize)> = Vec::new();
                for &index in &changed {
                    let (low, high) = (index.saturating_sub(context), (index + context).min(line_list.len() - 1));
                    match span_list.last_mut() {
                        Some(last) if low <= last.1 + 1 => last.1 = last.1.max(high),
                        _ => span_list.push((low, high)),
                    }
                }
                span_list
            }
        };
        for (low, high) in span_list {
            let lines = &line_list[low..=high];
            hunk_list.push(json!({
                "fromStart": start_of(&line_list, low, true), "fromCount": lines.iter().filter(|one| one.from.is_some()).count(),
                "toStart": start_of(&line_list, low, false), "toCount": lines.iter().filter(|one| one.to.is_some()).count(),
                "lineList": lines.iter().map(Line::value).collect::<Vec<_>>(),
            }));
        }
    }
    json!({
        "isSame": before == after, "isSpacingOnly": !changed.is_empty() && added == 0 && removed == 0,
        "count": { "added": added, "removed": removed, "spacing": spacing },
        "lineCount": { "before": a.len(), "after": b.len() }, "hunkList": hunk_list,
    })
}

// ---------- as values

/// a path as list_key_of is asked it: the keys of mappings, an item of a list as `[]`
fn path_text(path: &[Value]) -> Vec<String> {
    path.iter().map(|one| match one {
        Value::String(text) => text.clone(),
        Value::Object(_) => "[]".to_string(),
        other => python_str(Some(other)),
    }).collect()
}

fn path_with(path: &[Value], segment: Value) -> Vec<Value> {
    let mut out = path.to_vec();
    out.push(segment);
    out
}

fn change(path: &[Value], kind: &str, before: Option<&Value>, after: Option<&Value>) -> Value {
    let mut out = Map::new();
    out.insert("path".into(), Value::Array(path.to_vec()));
    out.insert("kind".into(), json!(kind));
    if let Some(value) = before {
        out.insert("before".into(), value.clone());
    }
    if let Some(value) = after {
        out.insert("after".into(), value.clone());
    }
    Value::Object(out)
}

/// What changed from one value to another, key by key: [change]. A mapping is compared key by key (skip:
/// keys of the first level left out); a list whose items list_key_of(path) gives a key for is compared item
/// by item (added, removed, changed, its order: one change `order`); another list of mappings, by the
/// place of what stayed alike; a list of plain values, as one value. Two texts differing in spacing alone
/// are a change isSpacing; a text changed says its pieces
pub fn value_diff(before: &Value, after: &Value, list_key_of: Option<ListKeyOf>, path: &[Value], skip: &[&str]) -> Vec<Value> {
    let mut out = Vec::new();
    if let (Value::Object(map_a), Value::Object(map_b)) = (before, after) {
        let key_list = map_a.keys().filter(|key| !skip.contains(&key.as_str())).chain(map_b.keys().filter(|key| !map_a.contains_key(*key) && !skip.contains(&key.as_str())));
        for key in key_list {
            let place = path_with(path, json!(key));
            match (map_a.get(key), map_b.get(key)) {
                (Some(one), None) => out.push(change(&place, "removed", Some(one), None)),
                (None, Some(two)) => out.push(change(&place, "added", None, Some(two))),
                (Some(one), Some(two)) => out.extend(value_diff(one, two, list_key_of, &place, &[])),
                (None, None) => {}
            }
        }
        return out;
    }
    if let (Value::Array(list_a), Value::Array(list_b)) = (before, after) {
        if let Some(key_of) = list_key_of.and_then(|list_key_of| list_key_of(&path_text(path))) {
            return keyed_list_diff(list_a, list_b, key_of, list_key_of, path);
        }
        if list_a.iter().chain(list_b.iter()).any(|one| one.is_object() || one.is_array()) {
            return placed_list_diff(list_a, list_b, list_key_of, path);
        }
    }
    if plain(before) == plain(after) {
        return out;
    }
    let mut one = change(path, "changed", Some(before), Some(after));
    if is_spacing_only(before, after) {
        one["isSpacing"] = json!(true);
    }
    if let (Value::String(text_a), Value::String(text_b)) = (before, after) {
        let (piece_before, piece_after) = piece_list_of(text_a, text_b);
        one["pieceList"] = json!({ "before": piece_before, "after": piece_after });
    }
    out.push(one);
    out
}

/// how an item of a list is named in a path by its key: the parts of a key of several said, joined by →
fn item_label(key: &Value) -> Value {
    match key {
        Value::Array(list) => json!(list.iter().filter(|one| !one.is_null() && one.as_str() != Some("")).map(|one| python_str(Some(one))).collect::<Vec<_>>().join(" → ")),
        other => other.clone(),
    }
}

/// the items of two lists found by their keys: each added, removed or compared; their order once
fn keyed_list_diff(before: &[Value], after: &[Value], key_of: fn(&Value) -> Value, list_key_of: Option<ListKeyOf>, path: &[Value]) -> Vec<Value> {
    let keyed = |items: &[Value]| -> Vec<(String, Value)> {
        let mut seen: HashMap<String, usize> = HashMap::new();
        items
            .iter()
            .map(|one| {
                let key = plain(&key_of(one));
                let turn = seen.entry(key.clone()).or_insert(0);
                *turn += 1;
                // two items of one key are told apart by their turn
                (if *turn == 1 { key } else { format!("{key}#{turn}") }, one.clone())
            })
            .collect()
    };
    let (a, b) = (keyed(before), keyed(after));
    let a_by: HashMap<&str, &Value> = a.iter().map(|(key, one)| (key.as_str(), one)).collect();
    let b_by: HashMap<&str, &Value> = b.iter().map(|(key, one)| (key.as_str(), one)).collect();
    let mut out = Vec::new();
    for (key, one) in &a {
        if !b_by.contains_key(key.as_str()) {
            out.push(change(&path_with(path, json!({ "item": item_label(&key_of(one)) })), "removed", Some(one), None));
        }
    }
    for (key, one) in &b {
        let place = path_with(path, json!({ "item": item_label(&key_of(one)) }));
        match a_by.get(key.as_str()) {
            None => out.push(change(&place, "added", None, Some(one))),
            Some(before_one) => out.extend(value_diff(before_one, one, list_key_of, &place, &[])),
        }
    }
    let kept_before: Vec<&str> = a.iter().map(|(key, _)| key.as_str()).filter(|key| b_by.contains_key(key)).collect();
    let kept_after: Vec<&str> = b.iter().map(|(key, _)| key.as_str()).filter(|key| a_by.contains_key(key)).collect();
    if kept_before != kept_after {
        let label_list = |kept: &[&str], by: &HashMap<&str, &Value>| -> Value { Value::Array(kept.iter().map(|key| item_label(&key_of(by[key]))).collect()) };
        out.push(change(path, "order", Some(&label_list(&kept_before, &a_by)), Some(&label_list(&kept_after, &b_by))));
    }
    out
}

/// two lists of mappings without keys: what stayed alike aligned, a pair at one place compared
fn placed_list_diff(before: &[Value], after: &[Value], list_key_of: Option<ListKeyOf>, path: &[Value]) -> Vec<Value> {
    let (plain_a, plain_b): (Vec<String>, Vec<String>) = (before.iter().map(plain).collect(), after.iter().map(plain).collect());
    let mut out = Vec::new();
    for code in SequenceMatcher::new(&plain_a, &plain_b).opcodes() {
        if code.tag == Tag::Equal {
            continue;
        }
        let paired = if code.tag == Tag::Replace { (code.i2 - code.i1).min(code.j2 - code.j1) } else { 0 };
        for k in 0..paired {
            out.extend(value_diff(&before[code.i1 + k], &after[code.j1 + k], list_key_of, &path_with(path, json!({ "index": code.j1 + k })), &[]));
        }
        for k in code.i1 + paired..code.i2 {
            out.push(change(&path_with(path, json!({ "index": k })), "removed", Some(&before[k]), None));
        }
        for k in code.j1 + paired..code.j2 {
            out.push(change(&path_with(path, json!({ "index": k })), "added", None, Some(&after[k])));
        }
    }
    out
}

// ---------- the items of a list, matched

/// what a value says, as a set of `where=what` (a list's items under one place, whatever their order;
/// texts without their spacing): what two items are held alike by. The id of the first level left out
fn leaf_set(value: &Value, path: &str, is_top: bool, out: &mut HashSet<String>) {
    match value {
        Value::Object(map) => {
            for (key, one) in map {
                if is_top && key == "id" {
                    continue;
                }
                leaf_set(one, &format!("{path}.{key}"), false, out);
            }
        }
        Value::Array(list) => {
            for one in list {
                leaf_set(one, &format!("{path}[]"), false, out);
            }
        }
        Value::String(text) => {
            out.insert(format!("{path}={}", spacing_free(text)));
        }
        other => {
            out.insert(format!("{path}={}", plain(other)));
        }
    }
}

/// how much of what two items say is alike, 0 to 1: the share of what either says that both say
pub fn alike_of(before: &Value, after: &Value) -> f64 {
    let (mut a, mut b) = (HashSet::new(), HashSet::new());
    leaf_set(before, "", true, &mut a);
    leaf_set(after, "", true, &mut b);
    if a.is_empty() && b.is_empty() {
        return 1.0;
    }
    a.intersection(&b).count() as f64 / a.union(&b).count() as f64
}

/// whether two keys are of something near: either none; lists sharing a part said; else equal
fn key_near(a: &Value, b: &Value) -> bool {
    if is_none_key(a) || is_none_key(b) {
        return true;
    }
    if let (Value::Array(list_a), Value::Array(list_b)) = (a, b) {
        return list_a.iter().zip(list_b.iter()).any(|(x, y)| !x.is_null() && x.as_str() != Some("") && x == y);
    }
    plain(a) == plain(b)
}

/// the items of one side of a comparison: each item, its id, its key (what it is about)
pub struct ItemSide<'a> {
    pub item: &'a [Value],
    pub id: Vec<Value>,
    pub key: Vec<Value>,
}

/// a pair of items matched, or an item alone
pub struct ItemPair {
    pub before: Option<usize>,
    pub after: Option<usize>,
    pub how: Option<&'static str>,
    pub score: Option<f64>,
}

/// The items of two lists matched one to one, as a person would pair them: the same id (how: id), the
/// same key (how: key; several of one key: the most alike first), alike enough, the most alike first (how:
/// alike, from ITEM_ALIKE_MIN on, of keys near). In the order of the second list, an item of the first
/// alone standing after the pair of the item before it there
pub fn items_match(before: &ItemSide, after: &ItemSide) -> Vec<ItemPair> {
    let mut pair_by_before: HashMap<usize, (usize, &'static str, f64)> = HashMap::new();
    let mut taken_after: HashSet<usize> = HashSet::new();
    let mut after_by_id: HashMap<String, usize> = HashMap::new();
    for (index, said) in after.id.iter().enumerate() {
        if !said.is_null() && said.as_str() != Some("") {
            after_by_id.entry(plain(said)).or_insert(index);
        }
    }
    for (index, said) in before.id.iter().enumerate() {
        if said.is_null() || said.as_str() == Some("") {
            continue;
        }
        if let Some(&found) = after_by_id.get(&plain(said)).filter(|found| !taken_after.contains(*found)) {
            pair_by_before.insert(index, (found, "id", 1.0));
            taken_after.insert(found);
        }
    }
    let ratio = |i: usize, j: usize| alike_of(&before.item[i], &after.item[j]);
    // sorted as python sorts (score, i, j) from the largest
    let ranked = |mut scored: Vec<(f64, usize, usize)>| {
        scored.sort_by(|x, y| y.0.partial_cmp(&x.0).unwrap_or(std::cmp::Ordering::Equal).then(y.1.cmp(&x.1)).then(y.2.cmp(&x.2)));
        scored
    };
    // by key: among those of one key, the most alike paired first
    let left: Vec<usize> = (0..before.item.len()).filter(|index| !pair_by_before.contains_key(index)).collect();
    let right: Vec<usize> = (0..after.item.len()).filter(|index| !taken_after.contains(index)).collect();
    let mut key_order: Vec<String> = Vec::new();
    let mut by_key: HashMap<String, (Vec<usize>, Vec<usize>)> = HashMap::new();
    for &index in &left {
        let key = &before.key[index];
        if !is_none_key(key) {
            let said = plain(key);
            if !by_key.contains_key(&said) {
                key_order.push(said.clone());
            }
            by_key.entry(said).or_default().0.push(index);
        }
    }
    for &index in &right {
        let key = &after.key[index];
        if !is_none_key(key) {
            if let Some(entry) = by_key.get_mut(&plain(key)) {
                entry.1.push(index);
            }
        }
    }
    for said in &key_order {
        let (i_list, j_list) = &by_key[said];
        let scored = ranked(i_list.iter().flat_map(|&i| j_list.iter().map(move |&j| (i, j))).map(|(i, j)| (ratio(i, j), i, j)).collect());
        for (score, i, j) in scored {
            if pair_by_before.contains_key(&i) || taken_after.contains(&j) {
                continue;
            }
            pair_by_before.insert(i, (j, "key", round_python(score, 3)));
            taken_after.insert(j);
        }
    }
    // alike: what is left, the most alike pairs first, of keys near enough
    let left: Vec<usize> = (0..before.item.len()).filter(|index| !pair_by_before.contains_key(index)).collect();
    let right: Vec<usize> = (0..after.item.len()).filter(|index| !taken_after.contains(index)).collect();
    if !left.is_empty() && !right.is_empty() && left.len() * right.len() <= 2500 {
        let scored = ranked(left.iter().flat_map(|&i| right.iter().map(move |&j| (i, j))).filter(|(i, j)| key_near(&before.key[*i], &after.key[*j])).map(|(i, j)| (ratio(i, j), i, j)).collect());
        for (score, i, j) in scored {
            if score < ITEM_ALIKE_MIN {
                break;
            }
            if pair_by_before.contains_key(&i) || taken_after.contains(&j) {
                continue;
            }
            pair_by_before.insert(i, (j, "alike", round_python(score, 3)));
            taken_after.insert(j);
        }
    }
    // in the order of the second list; one of the first alone after the pair of the one before it there
    let before_of_after: HashMap<usize, (usize, &'static str, f64)> = pair_by_before.iter().map(|(&i, &(j, how, score))| (j, (i, how, score))).collect();
    let mut alone_after: HashMap<Option<usize>, Vec<usize>> = HashMap::new();
    for index in 0..before.item.len() {
        if pair_by_before.contains_key(&index) {
            continue;
        }
        let anchor = (0..index).rev().find_map(|k| pair_by_before.get(&k).map(|pair| pair.0));
        alone_after.entry(anchor).or_default().push(index);
    }
    let mut out = Vec::new();
    let alone = |list: Option<&Vec<usize>>, out: &mut Vec<ItemPair>| {
        for &index in list.into_iter().flatten() {
            out.push(ItemPair { before: Some(index), after: None, how: None, score: None });
        }
    };
    alone(alone_after.get(&None), &mut out);
    for j in 0..after.item.len() {
        match before_of_after.get(&j) {
            Some(&(i, how, score)) => out.push(ItemPair { before: Some(i), after: Some(j), how: Some(how), score: Some(score) }),
            None => out.push(ItemPair { before: None, after: Some(j), how: None, score: None }),
        }
        alone(alone_after.get(&Some(j)), &mut out);
    }
    out
}

/// the pairs standing in another order than before: those outside the longest run kept in order
fn moved_set(pair_list: &[ItemPair]) -> HashSet<usize> {
    let mut matched: Vec<(usize, usize)> = pair_list.iter().filter_map(|one| Some((one.before?, one.after?))).collect();
    matched.sort_by_key(|pair| pair.1);
    let seq: Vec<usize> = matched.iter().map(|pair| pair.0).collect();
    // the longest increasing subsequence of the places before, in the order after
    let (mut tail, mut tail_at): (Vec<usize>, Vec<usize>) = (Vec::new(), Vec::new());
    let mut parent: Vec<Option<usize>> = vec![None; seq.len()];
    for (k, &value) in seq.iter().enumerate() {
        let at = tail.partition_point(|one| *one < value);
        if at == tail.len() {
            tail.push(value);
            tail_at.push(k);
        } else {
            tail[at] = value;
            tail_at[at] = k;
        }
        parent[k] = if at > 0 { Some(tail_at[at - 1]) } else { None };
    }
    let mut kept = HashSet::new();
    let mut k = tail_at.last().copied();
    while let Some(at) = k {
        kept.insert(seq[at]);
        k = parent[at];
    }
    seq.into_iter().filter(|one| !kept.contains(one)).collect()
}

/// what document_compare is told of the items of each version
pub struct ItemsOf<'a> {
    pub side: ItemSide<'a>,
    pub label: Vec<String>,
}

/// Two versions of a document compared both ways:
///
/// ```text
/// text       text_diff of the two as dump writes them
/// part       what changed of the document but its items (value_diff, item_key left out)
/// itemList   the items of item_key matched (items_match), each { status: same | spacing | changed |
///            added | removed, how?, score?, isMoved?, before?: { index, id, label }, after?: {…},
///            changeList } (the id of an item never compared)
/// count      { same, spacing, changed, added, removed, moved, partChanged, partSpacing }
/// ```
pub fn document_compare(before: &Value, after: &Value, item_key: &str, items_before: &ItemsOf, items_after: &ItemsOf, dump: fn(&Value) -> String, list_key_of: Option<ListKeyOf>, context: Option<usize>) -> Value {
    let pair_list = items_match(&items_before.side, &items_after.side);
    let moved = moved_set(&pair_list);
    let item_list_key = |path: &[String]| -> Option<fn(&Value) -> Value> {
        let mut full = vec![item_key.to_string(), "[]".to_string()];
        full.extend(path.iter().cloned());
        list_key_of.and_then(|list_key_of| list_key_of(&full))
    };
    let mut item_list = Vec::new();
    let mut count: [usize; 6] = [0; 6];
    let status_list = ["same", "spacing", "changed", "added", "removed"];
    for pair in &pair_list {
        let mut one = Map::new();
        let said = |items: &ItemsOf, index: usize| json!({ "index": index, "id": items.side.id[index], "label": items.label[index] });
        if let Some(i) = pair.before {
            one.insert("before".into(), said(items_before, i));
        }
        if let Some(j) = pair.after {
            one.insert("after".into(), said(items_after, j));
        }
        let status = match (pair.before, pair.after) {
            (None, _) => {
                one.insert("status".into(), json!("added"));
                one.insert("changeList".into(), json!([]));
                "added"
            }
            (_, None) => {
                one.insert("status".into(), json!("removed"));
                one.insert("changeList".into(), json!([]));
                "removed"
            }
            (Some(i), Some(j)) => {
                let list_key: Option<ListKeyOf> = if list_key_of.is_some() { Some(&item_list_key) } else { None };
                let change_list = value_diff(&items_before.side.item[i], &items_after.side.item[j], list_key, &[], &["id"]);
                let status = if change_list.is_empty() {
                    "same"
                } else if change_list.iter().all(|one| one.get("isSpacing").is_some_and(|flag| dmt_base::value::truthy(Some(flag)))) {
                    "spacing"
                } else {
                    "changed"
                };
                one.insert("changeList".into(), Value::Array(change_list));
                one.insert("status".into(), json!(status));
                one.insert("how".into(), json!(pair.how));
                if let Some(score) = pair.score {
                    one.insert("score".into(), json!(score));
                }
                if moved.contains(&i) {
                    one.insert("isMoved".into(), json!(true));
                    count[5] += 1;
                }
                status
            }
        };
        count[status_list.iter().position(|one| *one == status).unwrap_or(0)] += 1;
        item_list.push(Value::Object(one));
    }
    let without = |document: &Value| -> Value { Value::Object(document.as_object().into_iter().flatten().filter(|(key, _)| *key != item_key).map(|(key, value)| (key.clone(), value.clone())).collect()) };
    let part = value_diff(&without(before), &without(after), list_key_of, &[], &[]);
    let part_spacing = part.iter().filter(|one| one.get("isSpacing").is_some_and(|flag| dmt_base::value::truthy(Some(flag)))).count();
    json!({
        "text": text_diff(&dump(before), &dump(after), context),
        "part": part,
        "itemList": item_list,
        "count": { "same": count[0], "spacing": count[1], "changed": count[2], "added": count[3], "removed": count[4], "moved": count[5],
                   "partChanged": part.len() - part_spacing, "partSpacing": part_spacing },
    })
}
