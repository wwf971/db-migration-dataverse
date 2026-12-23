//! The check actions (doc/chk_impl_action.md), run: each a function of its spec that reads the two
//! databases and says what became of every source row. They do what the actions of the Migration
//! check do (backend/dmt/check/check_action.py), row for row:
//!
//! ```text
//! row-compare   every row of a source table has its row in a target table, and the two are the same
//! row-count     a source table and a target table hold as many rows
//!
//! source_cut(spec, …)          the batches of the rows read: ranges of ids cut by scanning the ids
//!                              of the table, or, of a set of rows, groups of its ids
//! target_index_build(spec, …)  for rows found by a key or by an expression: the index of the target
//! batch_run(spec, batch, env, sink)   one batch: every row read handed to the sink as it is judged,
//!                              its counts answered
//! count_run(spec, env)         a row count: both tables counted
//! ```
//!
//! What becomes of a row (its outcome): `same`, `different` (what differs: diff), `missing`,
//! `ambiguous`, `failed` (not judged: reason, cause), and, of the rows read and not checked,
//! `filtered` (the conditions of the source leave it out) and `filtered-target` (those of the
//! target leave its row out). Every row read is one outcome, so what a batch wrote is every row it read.
//! A row found through an index (by key, by an expression) that is not the same keeps the values it
//! was looked for with, as the source holds them (keyValue); an ambiguous row has each of the first rows
//! it found judged against it as if it were its row (candidateList), as check_action.py does. A row
//! judged that is not the same keeps, beside what differs, what its other compared columns hold on each
//! side (same: row_same_list); a row wholly the same keeps its ids alone.
//!
//! Start reading at batch_run.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use std::collections::hash_map::DefaultHasher;
use std::collections::{BTreeMap, HashMap};
use std::hash::{Hash, Hasher};

use crate::pipeline::{pipeline_judge, pipeline_record_read, record_key};
use crate::compile::{ActionSpec, ColumnRule, ExprNode, Identify, IdentifyPair, ReadColumn};
use dmt_driver::webapi::{Driver, TableRef, lookup_name_key};
use dmt_driver::{DriverError, Stop};
use dmt_etl::compare::value_equal;
use dmt_etl::filter::filter_eval;
use dmt_etl::op::{RowError, step_apply};
use dmt_base::guid::guid_sort_key;
use dmt_logic as logic;
use dmt_base::value::{Row, is_empty, strip, text_at, text_of};

/// what became of a source row that was checked
pub const OUTCOME_LIST: [&str; 5] = ["same", "different", "missing", "ambiguous", "failed"];
/// the outcomes that make a check not clean
pub const OUTCOME_PROBLEM_LIST: [&str; 4] = ["different", "missing", "ambiguous", "failed"];
pub const OUTCOME_FILTERED: &str = "filtered";
pub const OUTCOME_FILTERED_TARGET: &str = "filtered-target";
const KEY_SEPARATOR: char = '\u{1}';
/// the ids of a table are scanned so many at a time
pub const SCAN_PAGE_SIZE: usize = 5000;
/// rows asked by their ids so many at a time
const ID_GROUP_SIZE: usize = 200;
/// how many of the rows an ambiguous row finds are kept by id and judged against it (targetIdList, candidateList)
const CANDIDATE_MAX: usize = 20;
const REASON_ROW_GONE: &str = "not in the source any more: a row of the set it was given";

static NULL: Value = Value::Null;

/// read: the source rows read (of a set of rows: asked for, the source having them or not);
/// filtered: those the conditions of the source leave out; filteredTarget: those whose row of the
/// target the conditions of the target leave out; checked: the rest
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", default)]
pub struct Count {
    pub read: u64,
    pub filtered: u64,
    pub filtered_target: u64,
    pub checked: u64,
    pub same: u64,
    pub different: u64,
    pub missing: u64,
    pub ambiguous: u64,
    pub failed: u64,
}

impl Count {
    pub fn add(&mut self, more: &Count) {
        self.read += more.read;
        self.filtered += more.filtered;
        self.filtered_target += more.filtered_target;
        self.checked += more.checked;
        self.same += more.same;
        self.different += more.different;
        self.missing += more.missing;
        self.ambiguous += more.ambiguous;
        self.failed += more.failed;
    }

    pub fn problem(&self) -> u64 {
        self.different + self.missing + self.ambiguous + self.failed
    }

    fn outcome_add(&mut self, outcome: &str) {
        match outcome {
            "same" => self.same += 1,
            "different" => self.different += 1,
            "missing" => self.missing += 1,
            "ambiguous" => self.ambiguous += 1,
            "failed" => self.failed += 1,
            OUTCOME_FILTERED => self.filtered += 1,
            OUTCOME_FILTERED_TARGET => self.filtered_target += 1,
            _ => {}
        }
    }
}

/// what a row count found: the rows of each table, and of them those its conditions keep
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", default)]
pub struct CountOfTables {
    pub source_read: u64,
    pub source_count: u64,
    pub target_read: u64,
    pub target_count: u64,
}

/// a batch: the rows whose id lies in [lo, hi) in the order the database keeps ids, or, of a set of
/// rows, a group of its ids
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct Batch {
    pub index: usize,
    pub lo: Option<String>,
    pub hi: Option<String>,
    pub row_count: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub id_list: Option<Vec<String>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct Cut {
    pub row_count: u64,
    pub batch_list: Vec<Batch>,
}

/// the two tables of an action as their rows are asked, and those its lookups compared by their
/// records refer to (by the id of the rule and the side)
#[derive(Debug, Clone)]
pub struct TableSet {
    pub source: TableRef,
    pub target: TableRef,
    pub referred: HashMap<(String, &'static str), TableRef>,
}

pub struct BatchEnv<'a> {
    pub source: &'a Driver,
    pub target: &'a Driver,
    pub table: &'a TableSet,
    pub index: &'a TargetIndex,
    /// the rows a request reads, of each side (throughput.rs rows_per_request)
    pub source_page_size: usize,
    pub target_page_size: usize,
    pub stop: &'a Stop,
    /// the first rows alone (a trial): so many rows of the source read, then the batch ends
    pub row_max: Option<usize>,
}

/// why a batch ended without its result
#[derive(Debug, Clone)]
pub enum BatchError {
    /// the run was asked to stop
    Stopped,
    /// a database, or the way to it, refused
    Driver(DriverError),
    /// what the batch found could not be written, or a row could not be read as the plan says
    Other(String),
}

impl From<DriverError> for BatchError {
    fn from(error: DriverError) -> Self {
        if error.is_stopped { BatchError::Stopped } else { BatchError::Driver(error) }
    }
}

// ---------- which rows of the source are read

/// the batches of the rows of the source read: of every row of the table, ranges of ids cut by
/// scanning its ids (a range every batch_size rows; the first has no lower bound and the last no
/// upper one, so a row made after the scan still falls into one); of a set of rows, groups of its ids
pub fn source_cut(spec: &ActionSpec, source: &Driver, table: &TableRef, stop: &Stop) -> Result<Cut, DriverError> {
    let batch_size = spec.batch_size.max(1);
    if let Some(id_list) = &spec.row_set {
        return Ok(id_list_cut(id_list, batch_size));
    }
    let mut lo_list: Vec<Option<String>> = vec![None];
    let mut count_list: Vec<u64> = vec![0];
    let mut total = 0u64;
    let mut after: Option<String> = None;
    loop {
        stop.check()?;
        let page = source.row_page(table, &[], after.as_deref(), SCAN_PAGE_SIZE, None, None)?;
        for row in &page {
            if count_list.last().copied().unwrap_or(0) >= batch_size as u64 {
                lo_list.push(Some(row_id(row, &table.primary_id)));
                count_list.push(0);
            }
            if let Some(count) = count_list.last_mut() {
                *count += 1;
            }
            total += 1;
        }
        if page.len() < SCAN_PAGE_SIZE {
            break;
        }
        after = page.last().map(|row| text_of(row.get(&table.primary_id).unwrap_or(&NULL)));
    }
    let count = lo_list.len();
    let batch_list = (0..count).map(|index| Batch { index, lo: lo_list[index].clone(), hi: if index + 1 < count { lo_list[index + 1].clone() } else { None }, row_count: count_list[index], id_list: None }).collect();
    Ok(Cut { row_count: total, batch_list })
}

/// the ids given, each once, lowercased, in the order the database keeps them, a group of
/// batch_size ids at a time: nothing is read to cut them
pub fn id_list_cut(id_list: &[String], batch_size: usize) -> Cut {
    let mut ordered: Vec<String> = Vec::new();
    for id in id_list {
        let id = id.to_lowercase();
        if !id.is_empty() && !ordered.contains(&id) {
            ordered.push(id);
        }
    }
    ordered.sort_by_key(|id| guid_sort_key(id));
    let batch_list = ordered.chunks(batch_size.max(1)).enumerate().map(|(index, group)| Batch { index, lo: None, hi: None, row_count: group.len() as u64, id_list: Some(group.to_vec()) }).collect();
    Cut { row_count: ordered.len() as u64, batch_list }
}

fn row_id(row: &Row, primary_id: &str) -> String {
    text_of(row.get(primary_id).unwrap_or(&NULL)).to_lowercase()
}

pub(crate) fn row_get_many(driver: &Driver, table: &TableRef, id_list: &[String], column_list: &[ReadColumn], stop: &Stop) -> Result<HashMap<String, Row>, DriverError> {
    let mut wanted: Vec<String> = Vec::new();
    let mut seen: std::collections::HashSet<&str> = std::collections::HashSet::new();
    for id in id_list {
        if !id.is_empty() && seen.insert(id.as_str()) {
            wanted.push(id.clone());
        }
    }
    let mut out = HashMap::new();
    for group in wanted.chunks(ID_GROUP_SIZE) {
        stop.check()?;
        out.extend(driver.row_get_many(table, group, column_list)?);
    }
    Ok(out)
}

/// The rows of the target a page of the source finds by the same id: read as the range of those ids,
/// a page of `page_size` at a time, and those ids alone kept. A page of the source and the rows of the
/// target it finds then cost one request or two, where asking them by their ids costs one request every
/// 50 ids (the length of a url). The two databases keep ids in one order (SQL Server's), so the rows
/// between the first and the last id of the page are all the rows that can have one of its ids
fn target_between(driver: &Driver, table: &TableRef, id_list: &[String], column_list: &[ReadColumn], page_size: usize, stop: &Stop) -> Result<HashMap<String, Row>, DriverError> {
    let mut out = HashMap::new();
    let (Some(from), Some(to)) = (id_list.iter().min_by_key(|id| guid_sort_key(id)), id_list.iter().max_by_key(|id| guid_sort_key(id))) else { return Ok(out) };
    let wanted: std::collections::HashSet<&str> = id_list.iter().map(String::as_str).collect();
    let page_size = page_size.max(1);
    let mut after: Option<String> = None;
    loop {
        stop.check()?;
        let page = driver.row_page_between(table, column_list, after.as_deref(), from, to, page_size)?;
        let is_last = page.len() < page_size;
        after = page.last().map(|row| row_id(row, &table.primary_id));
        for row in page {
            let id = row_id(&row, &table.primary_id);
            if wanted.contains(id.as_str()) {
                out.insert(id, row);
            }
        }
        if is_last {
            return Ok(out);
        }
    }
}

// ---------- the index of the target (rows found by a key or by an expression)

/// what the target holds, read once when the table is about to be checked
#[derive(Debug, Default)]
pub enum TargetIndex {
    /// rows are found by their ids: nothing is read
    #[default]
    None,
    /// the key of every row: key -> the ids of the rows holding it
    Key { id_list_by_key: HashMap<String, Vec<String>>, stat: IndexStat },
    /// for an expression: the rows holding each value in each column its pairs name (rows as their
    /// place in id_list, in the order they were read), and the ids of every row
    Expression { column_list: Vec<String>, by_value: Vec<HashMap<String, Vec<u32>>>, id_list: Vec<String>, stat: IndexStat },
}

/// rowCount: the rows of the target; emptyCount: those with no value in the columns of the key
/// (of an expression: in any of its columns); duplicateCount: the keys several rows share
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", default)]
pub struct IndexStat {
    pub row_count: u64,
    pub empty_count: u64,
    pub duplicate_count: u64,
}

impl TargetIndex {
    pub fn stat(&self) -> Option<&IndexStat> {
        match self {
            TargetIndex::None => None,
            TargetIndex::Key { stat, .. } | TargetIndex::Expression { stat, .. } => Some(stat),
        }
    }
}

/// the key of a row as one text: each value as a text, trimmed, without case (as the database
/// itself compares texts); None when a part of it is empty
pub fn key_text_of(value_list: &[&Value]) -> Option<String> {
    let mut part_list: Vec<String> = Vec::with_capacity(value_list.len());
    for value in value_list {
        if is_empty(value) {
            return None;
        }
        let part = strip(&text_of(value)).to_lowercase();
        if part.is_empty() {
            return None;
        }
        part_list.push(part);
    }
    Some(part_list.join(&KEY_SEPARATOR.to_string()))
}

pub fn key_shown(key: &str) -> String {
    key.split(KEY_SEPARATOR).collect::<Vec<_>>().join(" · ")
}

pub fn target_index_build(spec: &ActionSpec, target: &Driver, table: &TableRef, stop: &Stop) -> Result<TargetIndex, DriverError> {
    let pair_list = spec.identify.pair_list();
    // each column of the target once, read as a lookup when any pair says it is one
    let mut column_list: Vec<String> = Vec::new();
    let mut read: Vec<ReadColumn> = Vec::new();
    for pair in pair_list {
        match column_list.iter().position(|column| *column == pair.target) {
            Some(position) => read[position].is_lookup = read[position].is_lookup || pair.is_target_lookup,
            None => {
                column_list.push(pair.target.clone());
                read.push(ReadColumn { logical: pair.target.clone(), is_lookup: pair.is_target_lookup, is_name_wanted: false });
            }
        }
    }
    let mut stat = IndexStat::default();
    let mut after: Option<String> = None;
    match &spec.identify {
        Identify::Guid => Ok(TargetIndex::None),
        Identify::Key(pair_list) => {
            let mut id_list_by_key: HashMap<String, Vec<String>> = HashMap::new();
            loop {
                stop.check()?;
                let page = target.row_page(table, &read, after.as_deref(), SCAN_PAGE_SIZE, None, None)?;
                for row in &page {
                    stat.row_count += 1;
                    let value_list: Vec<&Value> = pair_list.iter().map(|pair| row.get(&pair.target).unwrap_or(&NULL)).collect();
                    match key_text_of(&value_list) {
                        None => stat.empty_count += 1,
                        Some(key) => id_list_by_key.entry(key).or_default().push(row_id(row, &table.primary_id)),
                    }
                }
                if page.len() < SCAN_PAGE_SIZE {
                    break;
                }
                after = page.last().map(|row| text_of(row.get(&table.primary_id).unwrap_or(&NULL)));
            }
            stat.duplicate_count = id_list_by_key.values().filter(|id_list| id_list.len() > 1).count() as u64;
            Ok(TargetIndex::Key { id_list_by_key, stat })
        }
        Identify::Expression { .. } => {
            let mut by_value: Vec<HashMap<String, Vec<u32>>> = vec![HashMap::new(); column_list.len()];
            let mut id_list: Vec<String> = Vec::new();
            let mut seen: HashMap<u64, u32> = HashMap::new();
            loop {
                stop.check()?;
                let page = target.row_page(table, &read, after.as_deref(), SCAN_PAGE_SIZE, None, None)?;
                for row in &page {
                    stat.row_count += 1;
                    let place = id_list.len() as u32;
                    id_list.push(row_id(row, &table.primary_id));
                    let text_list: Vec<Option<String>> = column_list.iter().map(|column| key_text_of(&[row.get(column).unwrap_or(&NULL)])).collect();
                    if text_list.iter().all(Option::is_none) {
                        stat.empty_count += 1;
                        continue;
                    }
                    for (position, text) in text_list.iter().enumerate() {
                        if let Some(text) = text {
                            by_value[position].entry(text.clone()).or_default().push(place);
                        }
                    }
                    let mut hasher = DefaultHasher::new();
                    text_list.hash(&mut hasher);
                    *seen.entry(hasher.finish()).or_insert(0) += 1;
                }
                if page.len() < SCAN_PAGE_SIZE {
                    break;
                }
                after = page.last().map(|row| text_of(row.get(&table.primary_id).unwrap_or(&NULL)));
            }
            stat.duplicate_count = seen.values().filter(|count| **count > 1).count() as u64;
            Ok(TargetIndex::Expression { column_list, by_value, id_list, stat })
        }
    }
}

// ---------- a row that cannot be judged

/// a row that cannot be judged, with what says why: written into its outcome (cause, column, …)
#[derive(Debug, Clone)]
pub struct NotJudged {
    pub(crate) message: String,
    pub(crate) detail: Map<String, Value>,
}

/// a value as an outcome keeps it: as it is, a long text cut
pub(crate) fn shown_value(value: &Value) -> Value {
    match value {
        Value::String(text) if text.chars().count() > 300 => Value::String(format!("{}…", text.chars().take(300).collect::<String>())),
        other => other.clone(),
    }
}

/// the value after every step, saying which step refused which value
pub fn steps_apply(value: Value, step_list: &[Value], row: &Row, column: &str, side: &str) -> Result<Value, NotJudged> {
    let mut value = value;
    for (index, step) in step_list.iter().enumerate() {
        let given = value.clone();
        value = match step_apply(value, step, row) {
            Ok(value) => value,
            Err(RowError(message)) => {
                let mut said = Map::new();
                said.insert("index".into(), json!(index));
                said.insert("op".into(), step.get("op").cloned().unwrap_or(Value::Null));
                if let Some(name) = step.get("name").filter(|name| name.as_str().is_some_and(|name| !name.is_empty())) {
                    said.insert("name".into(), name.clone());
                }
                let mut detail = Map::new();
                detail.insert("cause".into(), json!("step-refused"));
                detail.insert("column".into(), json!(column));
                detail.insert("side".into(), json!(side));
                detail.insert("value".into(), shown_value(&given));
                detail.insert("step".into(), Value::Object(said));
                return Err(NotJudged { message, detail });
            }
        };
    }
    Ok(value)
}

// ---------- how a row finds its row

/// what finding the row of the target of a source row answers
enum Found {
    /// the id of its row
    Target(String),
    /// none, several, or it could not be looked for: the outcome of the row
    Outcome(Map<String, Value>),
}

fn outcome_of(outcome: &str, more: Vec<(&str, Value)>) -> Map<String, Value> {
    let mut out = Map::new();
    out.insert("outcome".into(), json!(outcome));
    for (key, value) in more {
        out.insert(key.into(), value);
    }
    out
}

/// the values a source row is asked with, each through its steps; a step refusing one: not judged
fn identify_value_list(pair_list: &[IdentifyPair], row: &Row) -> Result<Vec<Value>, Map<String, Value>> {
    let mut value_list = Vec::with_capacity(pair_list.len());
    for pair in pair_list {
        match steps_apply(row.get(&pair.source).cloned().unwrap_or(Value::Null), &pair.step_list, row, &pair.source, "source") {
            Ok(value) => value_list.push(value),
            Err(error) => {
                let mut out = outcome_of("failed", vec![("reason", json!(format!("its key could not be made: {}", error.message)))]);
                for (key, value) in error.detail {
                    if key != "side" {
                        out.insert(key, value);
                    }
                }
                out.insert("cause".into(), json!("key-not-made"));
                return Err(out);
            }
        }
    }
    Ok(value_list)
}

fn identify_by_key(pair_list: &[IdentifyPair], row: &Row, id_list_by_key: &HashMap<String, Vec<String>>) -> Found {
    let value_list = match identify_value_list(pair_list, row) {
        Ok(value_list) => value_list,
        Err(outcome) => return Found::Outcome(outcome),
    };
    let Some(key) = key_text_of(&value_list.iter().collect::<Vec<_>>()) else {
        let empty: Vec<&str> = pair_list.iter().zip(&value_list).filter(|(_, value)| is_empty(value)).map(|(pair, _)| pair.source.as_str()).collect();
        return Found::Outcome(outcome_of("failed", vec![("reason", json!(format!("its key is empty: {}", empty.join(", ")))), ("cause", json!("key-empty")), ("columnList", json!(empty))]));
    };
    match id_list_by_key.get(&key).map(Vec::as_slice).unwrap_or(&[]) {
        [] => Found::Outcome(outcome_of("missing", vec![("key", json!(key_shown(&key)))])),
        [one] => Found::Target(one.clone()),
        id_list => Found::Outcome(outcome_of("ambiguous", vec![("key", json!(key_shown(&key))), ("targetIdList", json!(id_list.iter().take(CANDIDATE_MAX).collect::<Vec<_>>())), ("targetCount", json!(id_list.len()))])),
    }
}

fn set_union(a: &[u32], b: &[u32]) -> Vec<u32> {
    let mut out = Vec::with_capacity(a.len() + b.len());
    let (mut i, mut j) = (0, 0);
    while i < a.len() && j < b.len() {
        match a[i].cmp(&b[j]) {
            std::cmp::Ordering::Less => {
                out.push(a[i]);
                i += 1;
            }
            std::cmp::Ordering::Greater => {
                out.push(b[j]);
                j += 1;
            }
            std::cmp::Ordering::Equal => {
                out.push(a[i]);
                i += 1;
                j += 1;
            }
        }
    }
    out.extend_from_slice(&a[i..]);
    out.extend_from_slice(&b[j..]);
    out
}

fn set_intersect(a: &[u32], b: &[u32]) -> Vec<u32> {
    let mut out = Vec::new();
    let (mut i, mut j) = (0, 0);
    while i < a.len() && j < b.len() {
        match a[i].cmp(&b[j]) {
            std::cmp::Ordering::Less => i += 1,
            std::cmp::Ordering::Greater => j += 1,
            std::cmp::Ordering::Equal => {
                out.push(a[i]);
                i += 1;
                j += 1;
            }
        }
    }
    out
}

fn set_minus(a: &[u32], b: &[u32]) -> Vec<u32> {
    let mut out = Vec::new();
    let mut j = 0;
    for one in a {
        while j < b.len() && b[j] < *one {
            j += 1;
        }
        if j >= b.len() || b[j] != *one {
            out.push(*one);
        }
    }
    out
}

/// the rows of the target an expression holds of, as places in the list of its ids, in order: a leaf
/// the rows leaf_set gives; and, what every item holds of (the rows of a not among them taken away
/// from those of the others); or, what any item holds of; not, what its item does not hold of;
/// nothing holds of every row
fn set_eval(node: &ExprNode, leaf_set: &dyn Fn(usize) -> Vec<u32>, universe: u32) -> Vec<u32> {
    let all = || (0..universe).collect::<Vec<u32>>();
    match node {
        ExprNode::Nothing => all(),
        ExprNode::Leaf(position) => leaf_set(*position),
        ExprNode::Or(item_list) => item_list.iter().fold(Vec::new(), |out, item| set_union(&out, &set_eval(item, leaf_set, universe))),
        ExprNode::Not(item) => set_minus(&all(), &set_eval(item, leaf_set, universe)),
        ExprNode::And(item_list) => {
            if item_list.is_empty() {
                return all();
            }
            let mut positive: Vec<Vec<u32>> = Vec::new();
            let mut negative: Vec<Vec<u32>> = Vec::new();
            for item in item_list {
                match item {
                    ExprNode::Not(inner) => negative.push(set_eval(inner, leaf_set, universe)),
                    other => positive.push(set_eval(other, leaf_set, universe)),
                }
            }
            positive.sort_by_key(Vec::len);
            let mut out = match positive.split_first() {
                None => all(),
                Some((first, rest)) => rest.iter().fold(first.clone(), |out, one| set_intersect(&out, one)),
            };
            for one in &negative {
                out = set_minus(&out, one);
            }
            out
        }
    }
}

fn identify_by_expression(tree: &ExprNode, pair_list: &[IdentifyPair], row: &Row, index: &TargetIndex) -> Found {
    let TargetIndex::Expression { column_list, by_value, id_list, .. } = index else {
        return Found::Outcome(outcome_of("failed", vec![("reason", json!("the index of the target was not read"))]));
    };
    let value_list = match identify_value_list(pair_list, row) {
        Ok(value_list) => value_list,
        Err(outcome) => return Found::Outcome(outcome),
    };
    let text_list: Vec<Option<String>> = value_list.iter().map(|value| key_text_of(&[value])).collect();
    if text_list.iter().all(Option::is_none) {
        let mut empty: Vec<&str> = Vec::new();
        for pair in pair_list {
            if !empty.contains(&pair.source.as_str()) {
                empty.push(&pair.source);
            }
        }
        return Found::Outcome(outcome_of("failed", vec![("reason", json!(format!("its key is empty: {}", empty.join(", ")))), ("cause", json!("key-empty")), ("columnList", json!(empty))]));
    }
    // a pair holds of the rows holding its source value in its target column, and of none when that value is empty
    let leaf_set = |position: usize| -> Vec<u32> {
        let Some(text) = &text_list[position] else { return Vec::new() };
        let Some(column) = column_list.iter().position(|column| *column == pair_list[position].target) else { return Vec::new() };
        by_value[column].get(text).cloned().unwrap_or_default()
    };
    let found = set_eval(tree, &leaf_set, id_list.len() as u32);
    let key = text_list.iter().map(|text| text.clone().unwrap_or_else(|| "—".into())).collect::<Vec<_>>().join(" · ");
    match found.as_slice() {
        [] => Found::Outcome(outcome_of("missing", vec![("key", json!(key))])),
        [one] => Found::Target(id_list[*one as usize].clone()),
        many => {
            let mut found_list: Vec<&String> = many.iter().map(|place| &id_list[*place as usize]).collect();
            found_list.sort();
            Found::Outcome(outcome_of("ambiguous", vec![("key", json!(key)), ("targetIdList", json!(found_list.iter().take(CANDIDATE_MAX).collect::<Vec<_>>())), ("targetCount", json!(found_list.len()))]))
        }
    }
}

/// the columns of the source a row is looked for with: of a key, its columns; of an expression, the
/// source column of each pair, once, in the order they are met; none when rows are found by their ids
fn key_column_list(identify: &Identify) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for pair in identify.pair_list() {
        if !matches!(identify, Identify::Expression { .. }) || !out.contains(&pair.source) {
            out.push(pair.source.clone());
        }
    }
    out
}

/// the values a row was looked for with, as the source holds them (before their steps): { column: value }
fn key_value_of(column_list: &[String], row: &Row) -> Value {
    Value::Object(column_list.iter().map(|column| (column.clone(), shown_value(row.get(column).unwrap_or(&NULL)))).collect())
}

/// one of the rows an ambiguous row found, judged against it as if it were its row: { targetId, outcome:
/// same | different | failed | missing (not there when read), diff? reason? (and what a row not judged
/// says), isFilteredTarget? (the conditions of the target leave it out) }. Counted nowhere
fn candidate_judge(spec: &ActionSpec, row: &Row, target_id: &str, target_row: Option<&Row>, record_by: &RecordBy) -> Result<Value, BatchError> {
    let Some(target_row) = target_row else {
        return Ok(json!({ "targetId": target_id, "outcome": "missing" }));
    };
    // its keys in the order check_action.py writes them (the run files of both are the same bytes)
    let mut out = Map::new();
    out.insert("targetId".into(), json!(target_id));
    match row_judge(spec, row, target_row, record_by) {
        Ok(diff) => {
            // what its other columns hold: beside the row it is held against, it is read whole
            let same = row_same_list(spec, row, target_row, &diff);
            out.insert("outcome".into(), json!(if diff.is_empty() { "same" } else { "different" }));
            if !diff.is_empty() {
                out.insert("diff".into(), Value::Array(diff));
            }
            if !same.is_empty() {
                out.insert("same".into(), Value::Array(same));
            }
        }
        Err(error) => {
            let column = error.detail.get("column").map(text_of).unwrap_or_default();
            out.insert("outcome".into(), json!("failed"));
            out.insert("reason".into(), json!(format!("{column}: {}", error.message)));
            out.extend(error.detail);
        }
    }
    if !filter_eval(&spec.target_filter, target_row, &spec.target_filter_type_by).map_err(BatchError::Other)? {
        out.insert("isFilteredTarget".into(), json!(true));
    }
    Ok(Value::Object(out))
}

// ---------- judging a pair of rows

pub type RecordBy = HashMap<(String, &'static str), HashMap<String, Row>>;

fn shown(value: &Value) -> String {
    if is_empty(value) { "—".into() } else { text_of(value) }
}

/// two lookups held together by the records they refer to: none on both sides is the same, one
/// side alone is a difference, a record that is not where its lookup says cannot be judged
fn record_judge(column: &ColumnRule, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Result<Option<Value>, NotJudged> {
    let (Some(source), Some(target), Some(record)) = (&column.source, &column.target, column.lookup.as_ref().and_then(|lookup| lookup.record.as_ref())) else {
        return Ok(None);
    };
    let name = column.name();
    let (source_id, target_id) = (source_row.get(source).unwrap_or(&NULL), target_row.get(target).unwrap_or(&NULL));
    if is_empty(source_id) && is_empty(target_id) {
        return Ok(None);
    }
    if is_empty(source_id) || is_empty(target_id) {
        return Ok(Some(json!({ "column": name, "part": "record", "source": source_id, "target": target_id })));
    }
    let mut found: Vec<&Row> = Vec::new();
    for (side, id, table) in [("source", source_id, &record.source_table), ("target", target_id, &record.target_table)] {
        match record_by.get(&(column.id.clone(), side)).and_then(|by| by.get(&text_of(id).to_lowercase())) {
            Some(row) => found.push(row),
            None => {
                let mut detail = Map::new();
                detail.insert("cause".into(), json!("record-not-found"));
                detail.insert("column".into(), json!(name));
                detail.insert("side".into(), json!(side));
                detail.insert("record".into(), id.clone());
                detail.insert("table".into(), json!(table.logical));
                return Err(NotJudged { message: format!("the record {} the {side} refers to is not in {}", text_of(id), table.logical), detail });
            }
        }
    }
    let leaf_same = |leaf: &Value| value_equal(found[0].get(text_at(leaf, "source")).unwrap_or(&NULL), found[1].get(text_at(leaf, "target")).unwrap_or(&NULL), text_at(leaf, "kind"));
    if logic::eval(&record.match_tree, &mut |leaf| leaf_same(leaf)).unwrap_or(false) {
        return Ok(None);
    }
    // what differs: every pair of columns that is not the same, in the words of each side
    let leaf_list = logic::leaf_list(&record.match_tree);
    let differ: Vec<&&Value> = leaf_list.iter().filter(|leaf| !leaf_same(leaf)).collect();
    let said: Vec<&Value> = if differ.is_empty() { leaf_list.clone() } else { differ.into_iter().copied().collect() };
    let words = |side: usize, key: &str| said.iter().map(|leaf| format!("{}: {}", text_at(leaf, key), shown(found[side].get(text_at(leaf, key)).unwrap_or(&NULL)))).collect::<Vec<_>>().join(", ");
    Ok(Some(json!({ "column": name, "part": "record", "source": source_id, "target": target_id, "expected": words(0, "source"), "actual": words(1, "target") })))
}

/// one column of a pair of rows: None when it is the same (or not compared), else what differs:
/// { column, source, expected?, target, actual?, part?, why?, as?, testList? } (the last three of a column compared by an
/// expression: crate::pipeline)
pub(crate) fn column_judge(column: &ColumnRule, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Result<Option<Value>, NotJudged> {
    if !column.is_judged {
        return Ok(None);
    }
    if !column.match_tree.is_null() {
        return pipeline_judge(column, source_row, target_row, record_by);
    }
    let name = column.name();
    let lookup = column.lookup.as_ref();
    let name_of = |row: &Row, logical: &Option<String>| row.get(&lookup_name_key(logical.as_deref().unwrap_or(""))).cloned().unwrap_or(Value::Null);
    if lookup.is_some_and(|lookup| lookup.by == "record") {
        return record_judge(column, source_row, target_row, record_by);
    }
    if lookup.is_some_and(|lookup| lookup.by == "name") {
        let (expected, actual) = (name_of(source_row, &column.source), name_of(target_row, &column.target));
        return Ok(if value_equal(&expected, &actual, "") { None } else { Some(json!({ "column": name, "part": "name", "source": expected, "target": actual })) });
    }
    let raw = column.source.as_ref().and_then(|source| source_row.get(source)).cloned().unwrap_or(Value::Null);
    let expected = steps_apply(raw.clone(), &column.step_list, source_row, column.source.as_deref().unwrap_or(name), "source")?;
    let target = column.target.as_deref().unwrap_or("");
    let actual_raw = target_row.get(target).cloned().unwrap_or(Value::Null);
    let actual = if column.target_step_list.is_empty() { actual_raw.clone() } else { steps_apply(actual_raw.clone(), &column.target_step_list, target_row, target, "target")? };
    if !value_equal(&expected, &actual, &column.kind) {
        let mut out = Map::new();
        out.insert("column".into(), json!(name));
        out.insert("source".into(), raw);
        out.insert("target".into(), actual_raw);
        if !column.step_list.is_empty() {
            out.insert("expected".into(), expected);
        }
        if !column.target_step_list.is_empty() {
            out.insert("actual".into(), actual);
        }
        return Ok(Some(Value::Object(out)));
    }
    if lookup.is_some_and(|lookup| lookup.is_name_checked) {
        let (expected, actual) = (name_of(source_row, &column.source), name_of(target_row, &column.target));
        if !value_equal(&expected, &actual, "") {
            return Ok(Some(json!({ "column": name, "part": "name", "source": expected, "target": actual })));
        }
    }
    Ok(None)
}

/// every column of a pair of rows that differs
fn row_judge(spec: &ActionSpec, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Result<Vec<Value>, NotJudged> {
    let mut out = Vec::new();
    for column in &spec.column_list {
        if let Some(mut found) = column_judge(column, source_row, target_row, record_by)? {
            // two rules of one column of the target: which of them it is
            if spec.column_list.iter().filter(|one| one.name() == column.name()).count() > 1 {
                found["rule"] = json!(column.id);
            }
            out.push(found);
        }
    }
    Ok(out)
}

/// What the compared columns of a pair of rows hold where they do not differ, as the rows hold it:
/// `[{ column, source, target, part?, rule? }]` (part: name, of a lookup held by the name of its record;
/// rule, as in a difference: which of two rules of one column). Kept beside the differences of a row that
/// is not the same, so whoever reads it sees its values (check_action.py `row_same_list`, the same bytes)
fn row_same_list(spec: &ActionSpec, source_row: &Row, target_row: &Row, diff: &[Value]) -> Vec<Value> {
    let mut out = Vec::new();
    for column in spec.column_list.iter().filter(|column| column.is_judged) {
        let name = column.name();
        let is_twice = spec.column_list.iter().filter(|one| one.name() == name).count() > 1;
        if diff.iter().any(|one| text_at(one, "column") == name && (!is_twice || text_at(one, "rule") == column.id)) {
            continue;
        }
        let is_by_name = column.match_tree.is_null() && column.lookup.as_ref().is_some_and(|lookup| lookup.by == "name");
        let held = |row: &Row, logical: &Option<String>| match logical.as_deref().filter(|logical| !logical.is_empty()) {
            Some(logical) => shown_value(row.get(&if is_by_name { lookup_name_key(logical) } else { logical.to_string() }).unwrap_or(&NULL)),
            None => Value::Null,
        };
        let mut said = Map::new();
        said.insert("column".into(), json!(name));
        said.insert("source".into(), held(source_row, &column.source));
        said.insert("target".into(), held(target_row, &column.target));
        if is_by_name {
            said.insert("part".into(), json!("name"));
        }
        if is_twice {
            said.insert("rule".into(), json!(column.id));
        }
        out.push(Value::Object(said));
    }
    out
}

/// the records the lookups of a page refer to, for the columns compared by them: read in groups,
/// each side in the table its lookup refers to, only the columns the expression holds together
pub(crate) fn record_by_read(spec: &ActionSpec, env: &BatchEnv, pair_list: &[(&Row, &Row)]) -> Result<RecordBy, DriverError> {
    let mut out: RecordBy = HashMap::new();
    for column in spec.column_list.iter().filter(|column| column.is_judged) {
        if !column.record_read.is_empty() {
            pipeline_record_read(column, pair_list, &mut out, &mut |side, table, id_list, read| {
                let Some(table) = env.table.referred.get(&(record_key(&column.id, table), side)) else { return Ok(HashMap::new()) };
                row_get_many(if side == "source" { env.source } else { env.target }, table, id_list, read, env.stop)
            })?;
            continue;
        }
        let Some(record) = column.lookup.as_ref().and_then(|lookup| lookup.record.as_ref()) else { continue };
        for (side, driver, logical, read) in [("source", env.source, &column.source, &record.source_read), ("target", env.target, &column.target, &record.target_read)] {
            let logical = logical.as_deref().unwrap_or("");
            let id_list: Vec<String> = pair_list
                .iter()
                .map(|pair| if side == "source" { pair.0 } else { pair.1 })
                .filter_map(|row| row.get(logical).filter(|id| !is_empty(id)).map(|id| text_of(id).to_lowercase()))
                .collect();
            let Some(table) = env.table.referred.get(&(column.id.clone(), side)) else { continue };
            out.insert((column.id.clone(), side), row_get_many(driver, table, &id_list, read, env.stop)?);
        }
    }
    Ok(out)
}

// ---------- a batch

/// what a batch found: its counts, and how many rows differ in each column
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", default)]
pub struct BatchResult {
    pub count: Count,
    pub column_diff: BTreeMap<String, u64>,
}

/// One batch of a row comparison: the rows of its range (or of its group of ids) read a page at a
/// time, those the conditions of the source keep looked for in the target (by id, by key or by an
/// expression) and held against the conditions of the target, the records lookups refer to read,
/// each pair judged column by column. Every row read is handed to the sink once, as its outcome:
/// { id, outcome, targetId?, key?, diff?, reason?, cause?, … }
pub fn batch_run(spec: &ActionSpec, batch: &Batch, env: &BatchEnv, sink: &mut dyn FnMut(&Map<String, Value>) -> Result<(), String>) -> Result<BatchResult, BatchError> {
    let mut result = BatchResult::default();
    let is_by_index = spec.identify.reads_target();
    let key_column = key_column_list(&spec.identify);
    let source_key = &env.table.source.primary_id;
    let page_size = env.source_page_size.max(1);
    let mut emit = |result: &mut BatchResult, id: &str, mut outcome: Map<String, Value>| -> Result<(), BatchError> {
        let mut row = Map::new();
        row.insert("id".into(), json!(id));
        row.append(&mut outcome);
        result.count.outcome_add(row.get("outcome").and_then(Value::as_str).unwrap_or(""));
        sink(&row).map_err(BatchError::Other)
    };
    let mut after: Option<String> = None;
    let mut group_start = 0usize;
    let mut row_read = 0usize;
    loop {
        if env.stop.is_asked() {
            return Err(BatchError::Stopped);
        }
        // the rows of the source this page reads, and the ids of a set the source has no more
        let (row_list, gone_list, is_last): (Vec<Row>, Vec<String>, bool) = match &batch.id_list {
            Some(id_list) => {
                let id_list = &id_list[..env.row_max.map(|most| most.min(id_list.len())).unwrap_or(id_list.len())];
                let wanted = &id_list[group_start.min(id_list.len())..(group_start + page_size).min(id_list.len())];
                group_start += page_size;
                let mut found = row_get_many(env.source, &env.table.source, wanted, &spec.read_source, env.stop)?;
                let mut row_list = Vec::new();
                let mut gone_list = Vec::new();
                for id in wanted {
                    match found.remove(id) {
                        Some(row) => row_list.push(row),
                        None => gone_list.push(id.clone()),
                    }
                }
                (row_list, gone_list, group_start >= id_list.len())
            }
            None => {
                let size = match env.row_max {
                    Some(most) => page_size.min(most.saturating_sub(row_read)).max(1),
                    None => page_size,
                };
                let row_list = env.source.row_page(&env.table.source, &spec.read_source, after.as_deref(), size, batch.lo.as_deref(), batch.hi.as_deref())?;
                after = row_list.last().map(|row| text_of(row.get(source_key).unwrap_or(&NULL)));
                row_read += row_list.len();
                let is_last = row_list.len() < size || env.row_max.is_some_and(|most| row_read >= most);
                (row_list, Vec::new(), is_last)
            }
        };
        result.count.read += (row_list.len() + gone_list.len()) as u64;
        // what becomes of each row of the page, and when it was decided: 0 as it was read (left out by the
        // conditions of the source, or its row not found through the index), 1 as the target was read
        // (missing, left out by the conditions of the target), 2 as the pair was judged. The rows are
        // handed on in that order, those of a set the source has no more first: the order the Migration
        // check writes them in (check_action.py RowCompare.batch_run), so the first rows of an outcome are
        // the same rows in both
        let mut slot: Vec<Option<Map<String, Value>>> = vec![None; row_list.len()];
        let mut phase: Vec<u8> = vec![0; row_list.len()];
        let mut pending: Vec<(usize, String)> = Vec::new();
        // the ambiguous rows of the page, each with the first rows it found (read with the rows found)
        let mut ambiguous: Vec<(usize, Vec<String>)> = Vec::new();
        for (position, row) in row_list.iter().enumerate() {
            if !filter_eval(&spec.filter, row, &spec.filter_type_by).map_err(BatchError::Other)? {
                slot[position] = Some(outcome_of(OUTCOME_FILTERED, vec![]));
                continue;
            }
            let found = match &spec.identify {
                Identify::Guid => Found::Target(row_id(row, source_key)),
                Identify::Key(pair_list) => match env.index {
                    TargetIndex::Key { id_list_by_key, .. } => identify_by_key(pair_list, row, id_list_by_key),
                    _ => Found::Outcome(outcome_of("failed", vec![("reason", json!("the index of the target was not read"))])),
                },
                Identify::Expression { tree, pair_list } => identify_by_expression(tree, pair_list, row, env.index),
            };
            match found {
                Found::Target(target_id) => pending.push((position, target_id)),
                Found::Outcome(mut outcome) => {
                    if is_by_index {
                        if outcome.get("outcome").and_then(Value::as_str) == Some("ambiguous") {
                            let id_list = outcome.get("targetIdList").and_then(Value::as_array).map(|list| list.iter().map(text_of).collect()).unwrap_or_default();
                            ambiguous.push((position, id_list));
                        }
                        outcome.insert("keyValue".into(), key_value_of(&key_column, row));
                    }
                    slot[position] = Some(outcome);
                }
            }
        }
        let mut target_id_list: Vec<String> = pending.iter().map(|(_, target_id)| target_id.clone()).collect();
        target_id_list.extend(ambiguous.iter().flat_map(|(_, id_list)| id_list.iter().cloned()));
        // found by the same id: read as the range of those ids (a set of rows: by its ids, which are not one range)
        let target_by = if matches!(spec.identify, Identify::Guid) && batch.id_list.is_none() {
            target_between(env.target, &env.table.target, &target_id_list, &spec.read_target, env.target_page_size, env.stop)?
        } else {
            row_get_many(env.target, &env.table.target, &target_id_list, &spec.read_target, env.stop)?
        };
        // the conditions of the target: a row found that they leave out is not checked (a row not
        // found at all is still missing: nothing of it is there to leave out)
        let mut judged: Vec<(usize, &String, &Row)> = Vec::new();
        for (position, target_id) in &pending {
            phase[*position] = 1;
            match target_by.get(target_id) {
                None => slot[*position] = Some(outcome_of("missing", if is_by_index { vec![("targetId", json!(target_id)), ("keyValue", key_value_of(&key_column, &row_list[*position]))] } else { vec![] })),
                Some(target_row) => {
                    if !filter_eval(&spec.target_filter, target_row, &spec.target_filter_type_by).map_err(BatchError::Other)? {
                        slot[*position] = Some(outcome_of(OUTCOME_FILTERED_TARGET, vec![("targetId", json!(target_id))]));
                    } else {
                        phase[*position] = 2;
                        judged.push((*position, target_id, target_row));
                    }
                }
            }
        }
        let mut pair_list: Vec<(&Row, &Row)> = judged.iter().map(|(position, _, target_row)| (&row_list[*position], *target_row)).collect();
        for (position, id_list) in &ambiguous {
            pair_list.extend(id_list.iter().filter_map(|target_id| target_by.get(target_id)).map(|target_row| (&row_list[*position], target_row)));
        }
        let record_by = record_by_read(spec, env, &pair_list)?;
        for (position, id_list) in &ambiguous {
            let candidate_list = id_list.iter().map(|target_id| candidate_judge(spec, &row_list[*position], target_id, target_by.get(target_id), &record_by)).collect::<Result<Vec<_>, _>>()?;
            if let Some(outcome) = slot[*position].as_mut() {
                outcome.insert("candidateList".into(), Value::Array(candidate_list));
            }
        }
        for (position, target_id, target_row) in &judged {
            let key_said: Vec<(&str, Value)> = if is_by_index { vec![("keyValue", key_value_of(&key_column, &row_list[*position]))] } else { vec![] };
            slot[*position] = Some(match row_judge(spec, &row_list[*position], target_row, &record_by) {
                Err(error) => {
                    let column = error.detail.get("column").map(text_of).unwrap_or_default();
                    let mut outcome = outcome_of("failed", vec![("targetId", json!(target_id)), ("reason", json!(format!("{column}: {}", error.message)))]);
                    outcome.extend(error.detail);
                    outcome.extend(key_said.into_iter().map(|(key, value)| (key.to_string(), value)));
                    outcome
                }
                Ok(diff) if !diff.is_empty() => {
                    for one in &diff {
                        *result.column_diff.entry(text_at(one, "column").to_string()).or_insert(0) += 1;
                    }
                    let same = row_same_list(spec, &row_list[*position], target_row, &diff);
                    let mut more = vec![("targetId", json!(target_id)), ("diff", Value::Array(diff))];
                    if !same.is_empty() {
                        more.push(("same", Value::Array(same)));
                    }
                    more.extend(key_said);
                    outcome_of("different", more)
                }
                Ok(_) => outcome_of("same", if is_by_index { vec![("targetId", json!(target_id))] } else { vec![] }),
            });
        }
        // a row of a set the source has no more: asked for, and not judged
        for id in &gone_list {
            emit(&mut result, id, outcome_of("failed", vec![("reason", json!(REASON_ROW_GONE)), ("cause", json!("row-gone"))]))?;
        }
        for when in 0..3u8 {
            for position in 0..slot.len() {
                if phase[position] == when {
                    let outcome = slot[position].take().unwrap_or_else(|| outcome_of("failed", vec![("reason", json!("not judged"))]));
                    emit(&mut result, &row_id(&row_list[position], source_key), outcome)?;
                }
            }
        }
        if is_last {
            break;
        }
    }
    result.count.checked = result.count.read - result.count.filtered - result.count.filtered_target;
    Ok(result)
}

/// a row count: every row of each table read (its id, and the columns of its conditions), and of
/// them those its conditions keep counted
pub fn count_run(spec: &ActionSpec, source: &Driver, target: &Driver, table: &TableSet, stop: &Stop, progress: &dyn Fn(&CountOfTables)) -> Result<CountOfTables, BatchError> {
    let mut out = CountOfTables::default();
    for side in ["source", "target"] {
        let (driver, table_ref, node, read, type_by) =
            if side == "source" { (source, &table.source, &spec.filter, &spec.read_source, &spec.filter_type_by) } else { (target, &table.target, &spec.target_filter, &spec.read_target, &spec.target_filter_type_by) };
        let is_all = logic::is_empty(node);
        let mut after: Option<String> = None;
        loop {
            if stop.is_asked() {
                return Err(BatchError::Stopped);
            }
            let page = driver.row_page(table_ref, read, after.as_deref(), SCAN_PAGE_SIZE, None, None)?;
            let mut kept = 0u64;
            for row in &page {
                if is_all || filter_eval(node, row, type_by).map_err(BatchError::Other)? {
                    kept += 1;
                }
            }
            if side == "source" {
                out.source_read += page.len() as u64;
                out.source_count += kept;
            } else {
                out.target_read += page.len() as u64;
                out.target_count += kept;
            }
            progress(&out);
            if page.len() < SCAN_PAGE_SIZE {
                break;
            }
            after = page.last().map(|row| text_of(row.get(&table_ref.primary_id).unwrap_or(&NULL)));
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn leaf(list: &[u32]) -> Vec<u32> {
        list.to_vec()
    }

    #[test]
    fn an_expression_holds_of_sets_of_rows() {
        // the rows 0..6; pair 0 holds of 1, 2, 3; pair 1 of 2, 3, 4; pair 2 (an empty value) of none
        let leaf_set = |position: usize| match position {
            0 => leaf(&[1, 2, 3]),
            1 => leaf(&[2, 3, 4]),
            _ => Vec::new(),
        };
        let and = ExprNode::And(vec![ExprNode::Leaf(0), ExprNode::Leaf(1)]);
        assert_eq!(set_eval(&and, &leaf_set, 6), vec![2, 3]);
        let or = ExprNode::Or(vec![ExprNode::Leaf(0), ExprNode::Leaf(1), ExprNode::Leaf(2)]);
        assert_eq!(set_eval(&or, &leaf_set, 6), vec![1, 2, 3, 4]);
        let and_not = ExprNode::And(vec![ExprNode::Leaf(0), ExprNode::Not(Box::new(ExprNode::Leaf(1)))]);
        assert_eq!(set_eval(&and_not, &leaf_set, 6), vec![1]);
        let not = ExprNode::Not(Box::new(ExprNode::Leaf(0)));
        assert_eq!(set_eval(&not, &leaf_set, 6), vec![0, 4, 5]);
        let only_not = ExprNode::And(vec![ExprNode::Not(Box::new(ExprNode::Leaf(0)))]);
        assert_eq!(set_eval(&only_not, &leaf_set, 6), vec![0, 4, 5]);
        assert_eq!(set_eval(&ExprNode::And(vec![ExprNode::Leaf(0), ExprNode::Leaf(2)]), &leaf_set, 6), Vec::<u32>::new());
    }

    #[test]
    fn a_key_is_compared_as_a_text_without_case() {
        assert_eq!(key_text_of(&[&json!(" Ab "), &json!(12)]), Some("ab\u{1}12".to_string()));
        assert_eq!(key_text_of(&[&json!("a"), &json!(null)]), None);
        assert_eq!(key_text_of(&[&json!("  ")]), None);
        assert_eq!(key_shown("a\u{1}b"), "a · b");
    }

    #[test]
    fn a_set_of_rows_is_cut_in_the_order_of_the_database() {
        let id_list: Vec<String> = ["FFFFFFFF-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0001-000000000001"].iter().map(|id| id.to_string()).collect();
        let cut = id_list_cut(&id_list, 2);
        assert_eq!(cut.row_count, 3);
        assert_eq!(cut.batch_list.len(), 2);
        assert_eq!(cut.batch_list[0].id_list.as_ref().unwrap()[0], "ffffffff-0000-0000-0000-000000000001");
        assert_eq!(cut.batch_list[1].row_count, 1);
    }
}
