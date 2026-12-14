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
    dmt_base::difflib::SequenceMatcher::new(a, b).matching_count()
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

// ---------- tables (suggest_table.py)

/// the columns every table has: they say nothing of which table a table corresponds to
const COLUMN_COMMON_SET: [&str; 17] = [
    "createdby", "createdon", "createdonbehalfby", "modifiedby", "modifiedon", "modifiedonbehalfby", "ownerid", "owningbusinessunit", "owningteam", "owninguser",
    "statecode", "statuscode", "versionnumber", "importsequencenumber", "overriddencreatedon", "timezoneruleversionnumber", "utcconversiontimezonecode",
];
const NAME_WEIGHT: f64 = 0.65;
const COLUMN_WEIGHT: f64 = 0.35;
const COUNT_RATIO_MIN: f64 = 0.5;
const COUNT_FACTOR: f64 = 0.85;
pub const PAIR_SCORE_MIN: f64 = 0.6;
const CANDIDATE_MAX: usize = 40;

fn piece_list(text: &str) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return Vec::new();
    }
    let mut out: Vec<String> = Vec::new();
    for index in 0..chars.len().saturating_sub(2).max(1) {
        let piece: String = chars[index..(index + 3).min(chars.len())].iter().collect();
        if !out.contains(&piece) {
            out.push(piece);
        }
    }
    out
}

/// names { logical, name } indexed for a search by likeness: the few sharing pieces of three letters
pub struct NameIndex {
    entry_list: Vec<Value>,
    by_piece: std::collections::HashMap<String, Vec<usize>>,
    by_exact: std::collections::HashMap<String, Vec<usize>>,
}

fn text_list(entry: &Value) -> Vec<String> {
    let core = name_norm(&name_core(&entry.get("logical").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()));
    let name = name_norm(&entry.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default());
    let mut out: Vec<String> = Vec::new();
    for text in [core, name] {
        if !text.is_empty() && !out.contains(&text) {
            out.push(text);
        }
    }
    out
}

impl NameIndex {
    pub fn new(entry_list: &[Value]) -> NameIndex {
        let mut index = NameIndex { entry_list: entry_list.to_vec(), by_piece: Default::default(), by_exact: Default::default() };
        for (place, entry) in entry_list.iter().enumerate() {
            for text in text_list(entry) {
                index.by_exact.entry(text.clone()).or_default().push(place);
                for piece in piece_list(&text) {
                    index.by_piece.entry(piece).or_default().push(place);
                }
            }
        }
        index
    }

    pub fn candidate_list(&self, entry: &Value, limit: usize) -> Vec<Value> {
        let mut count: Vec<(usize, i64)> = Vec::new();
        let mut add = |place: usize, amount: i64| match count.iter_mut().find(|(one, _)| *one == place) {
            Some(found) => found.1 += amount,
            None => count.push((place, amount)),
        };
        for text in text_list(entry) {
            for place in self.by_exact.get(&text).into_iter().flatten() {
                add(*place, 1000);
            }
            for piece in piece_list(&text) {
                for place in self.by_piece.get(&piece).into_iter().flatten() {
                    add(*place, 1);
                }
            }
        }
        count.sort_by(|a, b| (-a.1, a.0).cmp(&(-b.1, b.0)));
        count.into_iter().take(limit).map(|(place, _)| self.entry_list[place].clone()).collect()
    }
}

fn column_own_list(table: &Value) -> Vec<Value> {
    list_at(table, "columnList").iter().filter(|column| column.get("logical") != table.get("primaryId") && !COLUMN_COMMON_SET.contains(&text_at(column, "logical"))).cloned().collect()
}

fn column_key_by(table: &Value) -> Vec<(String, Value)> {
    let mut out: Vec<(String, Value)> = Vec::new();
    for column in column_own_list(table) {
        for key in [name_norm(&name_core(text_at(&column, "logical"))), name_norm(&column.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default())] {
            if !key.is_empty() && !out.iter().any(|(one, _)| *one == key) {
                out.push((key, column.clone()));
            }
        }
    }
    out
}

/// the share of the columns of the smaller table found in the other by name with a type that fits
pub fn column_overlap(source_table: &Value, target_table: &Value) -> Option<f64> {
    let (source_list, target_list) = (column_own_list(source_table), column_own_list(target_table));
    if source_list.is_empty() || target_list.is_empty() {
        return None;
    }
    let (small, large) = if source_list.len() <= target_list.len() { (source_table, target_table) } else { (target_table, source_table) };
    let large_by = column_key_by(large);
    let find = |key: &str| large_by.iter().find(|(one, _)| one == key).map(|(_, column)| column.clone());
    let mut found = 0;
    for column in column_own_list(small) {
        let other = find(&name_norm(&name_core(text_at(&column, "logical")))).or_else(|| find(&name_norm(&column.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default())));
        if let Some(other) = other {
            let (one, two) = (text_at(&column, "type"), text_at(&other, "type"));
            if one.is_empty() || two.is_empty() || type_fits(one, two) {
                found += 1;
            }
        }
    }
    Some(found as f64 / source_list.len().min(target_list.len()) as f64)
}

/// how likely a target table is the table a source table corresponds to: { score, reasonList, nameScore, columnScore? }
pub fn table_score(source_table: &Value, target_table: &Value) -> Value {
    let (name, why) = name_score(source_table, target_table);
    let mut reason_list = vec![why.to_string()];
    let overlap = column_overlap(source_table, target_table);
    let mut score = match overlap {
        None => name,
        Some(overlap) => {
            let mut score = NAME_WEIGHT * name + COLUMN_WEIGHT * overlap;
            reason_list.push(format!("{}% of the columns in common", dmt_base::value::round_python(overlap * 100.0, 0) as i64));
            let (source_count, target_count) = (list_at(source_table, "columnList").len(), list_at(target_table, "columnList").len());
            let ratio = source_count.min(target_count) as f64 / source_count.max(target_count) as f64;
            if ratio < COUNT_RATIO_MIN {
                score *= COUNT_FACTOR;
                reason_list.push(format!("{source_count} columns against {target_count}"));
            }
            if name >= 0.9 { score.max(name * 0.9) } else { score }
        }
    };
    if truthy(source_table.get("isIntersect")) != truthy(target_table.get("isIntersect")) {
        score *= 0.5;
        reason_list.push("one is the table of an N:N relationship, the other is not".into());
    }
    let mut out = json!({ "score": round4(score), "reasonList": reason_list, "nameScore": round4(name) });
    if let Some(overlap) = overlap {
        out["columnScore"] = json!(round4(overlap));
    }
    out
}

fn table_candidate_of(target: &Value, found: &Value) -> Value {
    let mut out = json!({ "logical": target["logical"], "name": target.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")), "columnCount": list_at(target, "columnList").len() });
    for (key, value) in found.as_object().into_iter().flatten() {
        out[key.as_str()] = value.clone();
    }
    out
}

fn score_of(one: &Value) -> f64 {
    one.get("score").and_then(Value::as_f64).unwrap_or(0.0)
}

/// the tables of a target a source table most likely corresponds to, the likeliest first
pub fn table_rank(source_table: &Value, target_table_list: &[Value], limit: usize, index: Option<&NameIndex>) -> Vec<Value> {
    let own;
    let index = match index {
        Some(index) => index,
        None => {
            own = NameIndex::new(target_table_list);
            &own
        }
    };
    let mut out: Vec<Value> = index.candidate_list(source_table, CANDIDATE_MAX).iter().map(|target| table_candidate_of(target, &table_score(source_table, target))).filter(|one| score_of(one) > 0.0).collect();
    out.sort_by(|a, b| score_of(b).partial_cmp(&score_of(a)).unwrap_or(std::cmp::Ordering::Equal).then_with(|| text_at(a, "logical").cmp(text_at(b, "logical"))));
    if limit > 0 {
        out.truncate(limit);
    }
    out
}

/// a target table for every source table, one to one
pub fn table_pair(source_table_list: &[Value], target_table_list: &[Value], score_min: f64, candidate_count: usize) -> Vec<Value> {
    let index = NameIndex::new(target_table_list);
    let ranked: Vec<(String, Vec<Value>)> = source_table_list.iter().map(|table| (text_at(table, "logical").to_string(), table_rank(table, target_table_list, candidate_count.max(6), Some(&index)))).collect();
    let mut wanted: Vec<(f64, String, Value)> = Vec::new();
    for (logical, candidate_list) in &ranked {
        for candidate in candidate_list {
            if score_of(candidate) >= score_min {
                wanted.push((score_of(candidate), logical.clone(), candidate.clone()));
            }
        }
    }
    wanted.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal).then_with(|| a.1.cmp(&b.1)).then_with(|| text_at(&a.2, "logical").cmp(text_at(&b.2, "logical"))));
    let mut chosen: Vec<(String, Value)> = Vec::new();
    let mut taken: Vec<String> = Vec::new();
    for (_, logical, candidate) in wanted {
        let target = text_at(&candidate, "logical").to_string();
        if chosen.iter().any(|(one, _)| *one == logical) || taken.contains(&target) {
            continue;
        }
        taken.push(target);
        chosen.push((logical, candidate));
    }
    source_table_list
        .iter()
        .map(|table| {
            let logical = text_at(table, "logical");
            let found = chosen.iter().find(|(one, _)| one == logical).map(|(_, candidate)| candidate.clone());
            let candidate_list: Vec<Value> = ranked.iter().find(|(one, _)| one == logical).map(|(_, list)| list.iter().take(candidate_count).cloned().collect()).unwrap_or_default();
            json!({
                "source": { "logical": logical, "name": table.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")) },
                "target": found.as_ref().map(|found| json!({ "logical": found["logical"], "name": found["name"] })).unwrap_or(Value::Null),
                "score": found.as_ref().map(|found| found["score"].clone()).unwrap_or(json!(0)),
                "reasonList": found.as_ref().map(|found| found["reasonList"].clone()).unwrap_or(json!([])),
                "candidateList": candidate_list,
            })
        })
        .collect()
}

/// the columns of a target table a source column most likely corresponds to, the likeliest first
pub fn column_rank(source_column: &Value, target_table: &Value, limit: usize, taken: &[String]) -> Vec<Value> {
    let mut out: Vec<Value> = Vec::new();
    for target in list_at(target_table, "columnList") {
        let (score, reason_list) = column_score(source_column, target);
        if score <= 0.0 {
            continue;
        }
        let mut one = json!({ "logical": target["logical"], "name": target.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")), "type": target.get("type").cloned().unwrap_or(Value::Null), "score": score, "reasonList": reason_list });
        if taken.iter().any(|one| one == text_at(target, "logical")) {
            one["isTaken"] = json!(true);
        }
        out.push(one);
    }
    out.sort_by(|a, b| score_of(b).partial_cmp(&score_of(a)).unwrap_or(std::cmp::Ordering::Equal).then_with(|| truthy(a.get("isTaken")).cmp(&truthy(b.get("isTaken")))).then_with(|| text_at(a, "logical").cmp(text_at(b, "logical"))));
    if limit > 0 {
        out.truncate(limit);
    }
    out
}

/// the columns left out when the columns of two tables are matched: what is said, else the config of the
/// workspace (check.columnMatchExcludeList), else the default
pub fn column_exclude_list(project: &crate::project::Project, said: Option<&Value>) -> dmt_base::error::Result<Vec<String>> {
    if let Some(said) = said.filter(|one| !one.is_null()) {
        let Some(list) = said.as_array().filter(|list| list.iter().all(Value::is_string)) else {
            return Err(dmt_base::error::invalid("the columns left out are a list of logical or display names"));
        };
        return Ok(list.iter().map(|one| text_of(one).trim().to_string()).filter(|one| !one.is_empty()).collect());
    }
    let mut project = project.clone();
    if let Ok(config) = crate::app_config::AppConfig::open(&mut project).and_then(|config| config.get()) {
        if let Some(Value::Array(list)) = config.get("value").and_then(|value| value.get("check.columnMatchExcludeList")) {
            return Ok(list.iter().map(text_of).collect());
        }
    }
    Ok(EXCLUDE_DEFAULT.iter().map(|one| one.to_string()).collect())
}

/// what each suggestion is, for whoever lists them (suggest/list)
pub fn suggest_list() -> Value {
    json!([
        { "id": "table-match", "label": "Corresponding table", "api": "suggest/table/match",
          "description": "Given a source table, the tables of the target it most likely corresponds to: by their names (logical, without the prefix of the publisher, display), the names and types of their columns, and how many columns each has.",
          "optionList": [{ "key": "scoreMin", "type": "number", "default": PAIR_SCORE_MIN, "label": "Least likeliness of a pair proposed" }] },
        { "id": "column-match", "label": "Matching columns", "api": "suggest/column/match",
          "description": "Given a pair of tables, their columns matched one to one by their names and types; some columns are left out.",
          "optionList": [{ "key": "excludeList", "type": "string-list", "default": EXCLUDE_DEFAULT, "label": "Columns left out", "config": "check.columnMatchExcludeList" },
                         { "key": "scoreMin", "type": "number", "default": MATCH_SCORE_MIN, "label": "Least likeliness of a pair proposed" }] },
        { "id": "column-rank", "label": "Corresponding column", "api": "suggest/column/rank",
          "description": "Given a column of a source table, the columns of a target table it most likely corresponds to.", "optionList": [] },
        { "id": "choice-derive", "label": "Option sets of tables", "api": "scope/derive",
          "description": "The option sets the columns of some tables use: the local ones, the global ones, or both. What an option set scope is derived from a table scope by.",
          "optionList": [{ "key": "kind", "type": "enum", "valueList": ["both", "local", "global"], "default": "both", "label": "Which option sets" }] },
    ])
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
