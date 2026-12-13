//! Suggestions (doc/dmt_impl_suggest.md), as python tells them (`dmt/suggest/`): what the tool tells from names
//! and types, proposed and never decided. Here: names compared (`suggest_name.py`) and the columns of two tables
//! matched one to one (`suggest_column.py`).
//!
//! ```text
//! name_core     a logical name without the prefix of its publisher (new_member: member)
//! name_norm     a name as it is compared: one form of width and case, no space or punctuation
//! name_score    how alike two things named { logical, name } are: 0..1, with why
//! column_match  the columns of two tables matched, one to one
//! ```

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use unicode_normalization::UnicodeNormalization;

use dmt_base::value::{list_at, text_at, text_of, truthy};

use dmt_etl::compare::type_compatible;

use crate::schema::is_lookup_type;

/// the columns left out when the columns of two tables are matched, unless a person says otherwise
pub const EXCLUDE_DEFAULT: [&str; 4] = ["createdby", "createdon", "modifiedby", "modifiedon"];
pub const MATCH_SCORE_MIN: f64 = 0.7;
const TYPE_SAME_BONUS: f64 = 0.04;
const TYPE_OTHER_FACTOR: f64 = 0.55;
const SCORE_SAME_LOGICAL: f64 = 1.0;
const SCORE_SAME_CORE: f64 = 0.95;
const SCORE_SAME_DISPLAY: f64 = 0.9;
const SCORE_ALIKE_MAX: f64 = 0.8;

/// the prefix of a custom logical name with its "_" (new_), '' when it has none: two to eight letters and
/// digits starting with a letter, then "_", then something
pub fn name_prefix(logical: &str) -> String {
    let text: Vec<char> = logical.to_lowercase().chars().collect();
    if text.first().is_none_or(|one| !one.is_ascii_lowercase()) {
        return String::new();
    }
    let mut end = 1;
    while end < text.len() && end < 8 && (text[end].is_ascii_lowercase() || text[end].is_ascii_digit()) {
        end += 1;
    }
    // the shortest prefix ending at a "_" followed by something, as the regex finds it
    for stop in 2..=end.min(8) {
        if text.get(stop) == Some(&'_') && stop + 1 < text.len() && text[1..stop].iter().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit()) {
            return text[..=stop].iter().collect();
        }
    }
    String::new()
}

/// a logical name without the prefix of its publisher
pub fn name_core(logical: &str) -> String {
    let text = logical.to_lowercase();
    let prefix = name_prefix(&text);
    text.chars().skip(prefix.chars().count()).collect()
}

fn is_dropped(one: char) -> bool {
    one.is_whitespace() || "_-./・･、,:;()[]{}（）「」『』【】".contains(one)
}

/// a name as it is compared: full and half width one form (NFKC), lower case, no space, no punctuation
pub fn name_norm(text: &str) -> String {
    text.nfkc().collect::<String>().to_lowercase().chars().filter(|one| !is_dropped(*one)).collect()
}

/// the matching blocks of python's difflib.SequenceMatcher (no junk, autojunk off): how many items in all
fn matching_count(a: &[char], b: &[char]) -> usize {
    let mut b2j: HashMap<char, Vec<usize>> = HashMap::new();
    for (index, one) in b.iter().enumerate() {
        b2j.entry(*one).or_default().push(index);
    }
    let longest = |alo: usize, ahi: usize, blo: usize, bhi: usize| -> (usize, usize, usize) {
        let (mut besti, mut bestj, mut bestsize) = (alo, blo, 0usize);
        let mut j2len: HashMap<usize, usize> = HashMap::new();
        for i in alo..ahi {
            let mut next: HashMap<usize, usize> = HashMap::new();
            for &j in b2j.get(&a[i]).map(Vec::as_slice).unwrap_or(&[]) {
                if j < blo {
                    continue;
                }
                if j >= bhi {
                    break;
                }
                let k = if j > 0 { j2len.get(&(j - 1)).copied().unwrap_or(0) } else { 0 } + 1;
                next.insert(j, k);
                if k > bestsize {
                    besti = i + 1 - k;
                    bestj = j + 1 - k;
                    bestsize = k;
                }
            }
            j2len = next;
        }
        while besti > alo && bestj > blo && a[besti - 1] == b[bestj - 1] {
            besti -= 1;
            bestj -= 1;
            bestsize += 1;
        }
        while besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] == b[bestj + bestsize] {
            bestsize += 1;
        }
        (besti, bestj, bestsize)
    };
    let mut queue = vec![(0, a.len(), 0, b.len())];
    let mut total = 0;
    while let Some((alo, ahi, blo, bhi)) = queue.pop() {
        let (i, j, k) = longest(alo, ahi, blo, bhi);
        if k > 0 {
            total += k;
            if alo < i && blo < j {
                queue.push((alo, i, blo, j));
            }
            if i + k < ahi && j + k < bhi {
                queue.push((i + k, ahi, j + k, bhi));
            }
        }
    }
    total
}

/// how alike two normalized texts are, 0..1
pub fn text_alike(one: &str, two: &str) -> f64 {
    if one.is_empty() || two.is_empty() {
        return 0.0;
    }
    if one == two {
        return 1.0;
    }
    let (a, b): (Vec<char>, Vec<char>) = (one.chars().collect(), two.chars().collect());
    let mut ratio = 2.0 * matching_count(&a, &b) as f64 / (a.len() + b.len()) as f64;
    let (short, long) = if a.len() <= b.len() { (one, two) } else { (two, one) };
    let (short_len, long_len) = (short.chars().count(), long.chars().count());
    if short_len >= 3 && long.contains(short) {
        ratio = ratio.max(0.6 + 0.4 * short_len as f64 / long_len as f64);
    }
    ratio
}

/// How alike two things named { logical, name } are: (score 0..1, why)
pub fn name_score(source: &Value, target: &Value) -> (f64, &'static str) {
    let lower = |value: &Value, key: &str| value.get(key).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().to_lowercase();
    let (source_logical, target_logical) = (lower(source, "logical"), lower(target, "logical"));
    if !source_logical.is_empty() && source_logical == target_logical {
        return (SCORE_SAME_LOGICAL, "the same logical name");
    }
    let (source_core, target_core) = (name_norm(&name_core(&source_logical)), name_norm(&name_core(&target_logical)));
    if !source_core.is_empty() && source_core == target_core {
        return (SCORE_SAME_CORE, "the same logical name but for its prefix");
    }
    let name_of = |value: &Value| name_norm(&value.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default());
    let (source_name, target_name) = (name_of(source), name_of(target));
    if !source_name.is_empty() && source_name == target_name {
        return (SCORE_SAME_DISPLAY, "the same display name");
    }
    let (alike_core, alike_name) = (text_alike(&source_core, &target_core), text_alike(&source_name, &target_name));
    if alike_name >= alike_core { (SCORE_ALIKE_MAX * alike_name, "display names alike") } else { (SCORE_ALIKE_MAX * alike_core, "logical names alike") }
}

/// whether a word a person wrote (a logical name or a display name) names the thing { logical, name }
pub fn name_entry_match(entry: &Value, text: &str) -> bool {
    let wanted = name_norm(text);
    if wanted.is_empty() {
        return false;
    }
    let of = |key: &str| name_norm(&entry.get(key).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default());
    wanted == of("logical") || wanted == of("name")
}

fn type_fits(source: &str, target: &str) -> bool {
    type_compatible(source, target) || type_compatible(target, source)
}

/// python's round(x, 4)
fn round4(number: f64) -> f64 {
    format!("{number:.4}").parse().unwrap_or(number)
}

/// how likely a target column is the column a source column corresponds to: (score, reasonList)
pub fn column_score(source: &Value, target: &Value) -> (f64, Vec<String>) {
    let (mut score, why) = name_score(source, target);
    let mut reason_list = vec![why.to_string()];
    let (source_type, target_type) = (text_at(source, "type"), text_at(target, "type"));
    if !source_type.is_empty() && !target_type.is_empty() {
        if source_type == target_type {
            score = (score + TYPE_SAME_BONUS).min(1.0);
        } else if type_fits(source_type, target_type) {
            reason_list.push(format!("types that fit: {source_type}, {target_type}"));
        } else {
            score *= TYPE_OTHER_FACTOR;
            reason_list.push(format!("types differ: {source_type}, {target_type}"));
        }
    }
    if is_lookup_type(source_type) && is_lookup_type(target_type) {
        let referred = |column: &Value| list_at(column, "targetList").iter().map(|one| name_norm(&name_core(&text_of(one)))).collect::<Vec<_>>();
        let (one, two) = (referred(source), referred(target));
        if one.iter().any(|name| two.contains(name)) {
            score = (score + TYPE_SAME_BONUS).min(1.0);
            reason_list.push("lookups to the same table".into());
        }
    }
    (round4(score), reason_list)
}

/// The columns of two tables matched, one to one: { pairList: [{ source, target, score, reasonList }],
/// excludeList, unmatchedSourceList, unmatchedTargetList }
pub fn column_match(source_table: &Value, target_table: &Value, exclude_list: Option<&[String]>, score_min: f64) -> Value {
    let exclude_list: Vec<String> = exclude_list.map(<[String]>::to_vec).unwrap_or_else(|| EXCLUDE_DEFAULT.iter().map(|one| one.to_string()).collect());
    let is_excluded = |column: &Value| exclude_list.iter().any(|word| name_entry_match(column, word));
    let source_list: Vec<&Value> = list_at(source_table, "columnList").iter().filter(|column| text_at(column, "logical") != text_at(source_table, "primaryId") || source_table.get("primaryId").is_none_or(Value::is_null)).collect();
    let target_list: Vec<&Value> = list_at(target_table, "columnList").iter().filter(|column| text_at(column, "logical") != text_at(target_table, "primaryId") || target_table.get("primaryId").is_none_or(Value::is_null)).collect();
    let excluded: Vec<String> = source_list.iter().filter(|column| is_excluded(column)).map(|column| text_at(column, "logical").to_string()).collect();
    let excluded_target: Vec<String> = target_list.iter().filter(|column| is_excluded(column)).map(|column| text_at(column, "logical").to_string()).collect();
    let target_by: Map<String, Value> = target_list.iter().map(|column| (text_at(column, "logical").to_string(), (*column).clone())).collect();
    let mut scored: Vec<(f64, String, String, Vec<String>)> = Vec::new();
    let mut rest_source: Vec<&Value> = Vec::new();
    for column in &source_list {
        let logical = text_at(column, "logical");
        if excluded.iter().any(|one| one == logical) {
            continue;
        }
        let same = target_by.get(logical).filter(|same| !excluded_target.iter().any(|one| one == text_at(same, "logical")));
        match same.map(|same| (same, column_score(column, same))) {
            Some((same, (score, reason_list))) if score >= score_min => scored.push((score, logical.to_string(), text_at(same, "logical").to_string(), reason_list)),
            _ => rest_source.push(column),
        }
    }
    let mut taken_target: Vec<String> = scored.iter().map(|(_, _, target, _)| target.clone()).collect();
    let rest_target: Vec<&Value> = target_list.iter().filter(|column| !taken_target.iter().any(|one| one == text_at(column, "logical")) && !excluded_target.iter().any(|one| one == text_at(column, "logical"))).copied().collect();
    let mut candidate: Vec<(f64, String, String, Vec<String>)> = Vec::new();
    for column in &rest_source {
        for target in &rest_target {
            let (score, reason_list) = column_score(column, target);
            if score >= score_min {
                candidate.push((score, text_at(column, "logical").to_string(), text_at(target, "logical").to_string(), reason_list));
            }
        }
    }
    candidate.sort_by(|one, two| two.0.partial_cmp(&one.0).unwrap_or(std::cmp::Ordering::Equal).then_with(|| one.1.cmp(&two.1)).then_with(|| one.2.cmp(&two.2)));
    let mut taken_source: Vec<String> = Vec::new();
    for (score, source, target, reason_list) in candidate {
        if taken_source.contains(&source) || taken_target.contains(&target) {
            continue;
        }
        taken_source.push(source.clone());
        taken_target.push(target.clone());
        scored.push((score, source, target, reason_list));
    }
    let pair_by: Map<String, Value> = scored.into_iter().map(|(score, source, target, reason_list)| (source.clone(), json!({ "source": source, "target": target, "score": score, "reasonList": reason_list }))).collect();
    let pair_list: Vec<Value> = source_list.iter().filter_map(|column| pair_by.get(text_at(column, "logical")).cloned()).collect();
    let unmatched_source: Vec<String> = source_list.iter().map(|column| text_at(column, "logical").to_string()).filter(|logical| !pair_by.contains_key(logical) && !excluded.contains(logical)).collect();
    let unmatched_target: Vec<String> = target_list.iter().map(|column| text_at(column, "logical").to_string()).filter(|logical| !taken_target.contains(logical) && !excluded_target.contains(logical)).collect();
    json!({ "pairList": pair_list, "excludeList": excluded, "unmatchedSourceList": unmatched_source, "unmatchedTargetList": unmatched_target })
}

#[cfg(test)]
mod tests {
    use super::*;

    // python: SequenceMatcher(None, a, b, autojunk=False).ratio(), and name_score of dmt/suggest
    #[test]
    fn names_are_held_together_as_python_holds_them() {
        assert_eq!(name_prefix("new_member"), "new_");
        assert_eq!(name_prefix("cr1a2_x"), "cr1a2_");
        assert_eq!(name_prefix("new_"), "");
        assert_eq!(name_prefix("abcdefghi_x"), "");
        assert_eq!(name_core("New_Member"), "member");
        assert_eq!(name_norm("Ａｂ c_d（e）"), "abcde");
        let ratio = |a: &str, b: &str| 2.0 * matching_count(&a.chars().collect::<Vec<_>>(), &b.chars().collect::<Vec<_>>()) as f64 / (a.chars().count() + b.chars().count()) as f64;
        assert!((ratio("abcd", "bcde") - 0.75).abs() < 1e-12);
        assert!((ratio("phonearea", "phone1") - 0.6666666666666666).abs() < 1e-12);
        assert!((text_alike("phone", "phonearea") - (0.6 + 0.4 * 5.0 / 9.0)).abs() < 1e-12);
        assert_eq!(name_score(&json!({ "logical": "new_town" }), &json!({ "logical": "cr_town" })).1, "the same logical name but for its prefix");
        assert_eq!(round4(0.123449999), 0.1234);
    }
}
