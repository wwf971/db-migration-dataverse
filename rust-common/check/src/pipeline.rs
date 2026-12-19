//! A column compared through steps (doc/chk_impl_pipeline.md): an expression that answers whether the column is the
//! same. Its leaves are comparisons, each the value of one column of the source through its steps, a test, and the
//! value of one column of the target through its own, joined by AND, OR and NOT. The same as
//! backend/dmt/check/check_pipeline.py, key for key: how a rule is written and compiled, the records its steps read,
//! a pair of rows judged, every value on its way.
//!
//! ```text
//! written    { source?, target, compare: pipeline, stepList?, test?, as?, targetStepList? }  one comparison
//!            { source?, target, compare: pipeline, match }   several: a logic expression of { source?, stepList?,
//!                                                            test?, as?, target, targetStepList? }
//! compiled   pipeline_compile: a plain one (two values of one class) as a pipeline always was; any other with
//!            match (its leaves compiled) and recordRead (the records its steps read of each table)
//! judged     pipeline_record_read (a page of pairs), then pipeline_judge (a pair)
//! ```

use serde_json::{Map, Value, json};
use std::collections::{HashMap, HashSet};

use crate::action::{NotJudged, RecordBy, shown_value, steps_apply};
use crate::compile::{ColumnRule, ReadColumn, TableDef, column_unreadable_reason};
use dmt_base::value::{Row, is_empty, list_at, strip, text_at, text_of, truthy};
use dmt_etl::compare::{is_lookup_type, type_class_of, value_contains, value_equal, value_same_as};
use dmt_etl::op::{step_check_comparison, step_list_column_list, step_text, step_type_class_after, step_type_problem};
use dmt_logic as logic;

pub const SIDE_LIST: [&str; 2] = ["source", "target"];
pub const TEST_LIST: [&str; 3] = ["same", "contains", "contained"];
/// how two values are read before they are held together
pub const AS_LIST: [&str; 5] = ["text", "number", "time", "boolean", "id"];
pub const MATCH_WHAT: &str = "the comparisons of a column";
/// the steps after which a value is still the value of its column, so what is known of the column still holds
const KEEP_OP_LIST: [&str; 3] = ["null-if-empty", "check-required", "check-length"];
const TABLE_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];

static NULL: Value = Value::Null;

pub fn step_key(side: &str) -> &'static str {
    if side == "source" { "stepList" } else { "targetStepList" }
}

fn said<'a>(one: &'a Value, key: &str) -> Option<&'a Value> {
    one.get(key).filter(|value| truthy(Some(value)))
}

fn said_text(one: &Value, key: &str) -> String {
    said(one, key).map(text_of).unwrap_or_default()
}

// ---------- as it is written

/// the expression of a rule compared through steps, its leaves naming their columns: the one written, or the one
/// comparison the rule is
pub fn match_of(rule: &Value) -> Value {
    let written = rule.get("match").unwrap_or(&NULL);
    if !logic::is_empty(written) {
        return written.clone();
    }
    Value::Object(["source", "stepList", "test", "as", "target", "targetStepList"].iter().filter_map(|key| said(rule, key).map(|value| (key.to_string(), value.clone()))).collect())
}

/// the columns of its two tables a rule compared through steps names: the columns compared, those a step reads beside
/// its value
pub fn pipeline_column_list(rule: &Value) -> [Vec<String>; 2] {
    let mut out: [Vec<String>; 2] = [Vec::new(), Vec::new()];
    for leaf in logic::leaf_list(&match_of(rule)) {
        for (at, side) in SIDE_LIST.iter().enumerate() {
            if let Some(logical) = said(leaf, side) {
                out[at].push(text_of(logical));
            }
            out[at].extend(step_list_column_list(list_at(leaf, step_key(side))));
        }
    }
    out
}

/// the tables the steps of a side read records of, each once, in the order they are met. column_get(table, logical): a
/// column of a table (None: of the table of the side), as whoever asks knows it
pub fn pipeline_table_list(rule: &Value, side: &str, column_get: &mut dyn FnMut(Option<&str>, &str) -> Option<Value>) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for leaf in logic::leaf_list(&match_of(rule)) {
        let mut column = column_get(None, &said_text(leaf, side));
        for step in list_at(leaf, step_key(side)) {
            let op = text_at(step, "op");
            if op == "lookup" {
                let named = Some(said_text(step, "table")).filter(|one| !one.is_empty()).or_else(|| column.as_ref().and_then(|column| list_at(column, "targetList").first().map(text_of))).unwrap_or_default();
                if named.is_empty() {
                    break;
                }
                if !out.contains(&named) {
                    out.push(named.clone());
                }
                column = column_get(Some(&named), &said_text(step, "column"));
            } else if !KEEP_OP_LIST.contains(&op) {
                column = None;
            }
        }
    }
    out
}

// ---------- compiling

/// what a rule is compiled against: its two tables, those their lookups refer to, their option sets, and where the
/// problems go. Tables and columns as JSON: { logical, name, …, columnList: [{ logical, name, type, choice?, targetList? }] }
pub trait PipelineHost {
    fn column_get(&self, side: &str, logical: &str) -> Option<Value>;
    /// another table of a side, as read (the table a lookup refers to)
    fn table_get(&mut self, side: &str, logical: &str) -> Option<Value>;
    fn choice_get(&self, side: &str, name: &str) -> Option<Value>;
    fn problem_add(&mut self, level: &str, message: String);
    /// a dependency not as expected: what needs it is left out
    fn missing_add(&mut self, kind: &str, message: String, detail: Vec<(&str, Value)>);
}

/// how two values of two type classes are read before they are held together: as what both can be read as
pub fn compare_class_of(source_class: &str, target_class: &str) -> String {
    let of = |one: &str| if one == "choice" { "number".to_string() } else { one.to_string() };
    let (a, b) = (of(source_class), of(target_class));
    if a.is_empty() || b.is_empty() || a == b {
        return if a.is_empty() { b } else { a };
    }
    if a == "text" {
        return b;
    }
    if b == "text" {
        return a;
    }
    let is_pair = |x: &str, y: &str| (a == x && b == y) || (a == y && b == x);
    if is_pair("number", "boolean") { "boolean".into() } else { "text".into() }
}

struct Side {
    step_list: Vec<Value>,
    type_class: String,
    column: Option<Value>,
    read_list: Vec<(Value, Value)>,
}

impl Side {
    /// the type class of the value after its steps: several options at once are written as a text
    fn end_class(&self) -> &str {
        if self.column.as_ref().is_some_and(|column| text_at(column, "type") == "MultiSelectPicklist") { "text" } else { &self.type_class }
    }
}

fn unreadable_of(column: Option<&Value>) -> &'static str {
    column.map(|column| column_unreadable_reason(TableDef::of_value(&json!({ "columnList": [column] })).column_list.first())).unwrap_or("")
}

fn name_or(one: &Value, other: &str) -> Value {
    json!(Some(said_text(one, "name")).filter(|name| !name.is_empty()).unwrap_or_else(|| other.to_string()))
}

/// the steps of a side as a batch runs them; None when a step needs what is not there
fn side_compile(side: &'static str, logical: &str, column: Option<Value>, step_list: &[Value], host: &mut dyn PipelineHost) -> Option<Side> {
    let mut out: Vec<Value> = Vec::new();
    let mut read_list = Vec::new();
    let mut column = column;
    let mut type_class = type_class_of(column.as_ref().map(|one| text_at(one, "type")).unwrap_or("")).to_string();
    let mut is_ok = true;
    for step in step_list {
        let op = text_at(step, "op");
        if op == "text" {
            let what = ["description", "name", "op"].iter().find_map(|key| said(step, key)).map(text_of).unwrap_or_default();
            host.problem_add("note", format!("described, not checked: {what}"));
            continue;
        }
        if let Some(problem) = step_check_comparison(step) {
            host.problem_add("error", problem);
            is_ok = false;
            continue;
        }
        if op != "lookup" && op != "option-label" {
            if let Some(warning) = step_type_problem(step, &type_class) {
                host.problem_add("warning", warning);
            }
        }
        if op == "lookup" {
            let given = column.take().unwrap_or(Value::Null);
            let target_list: Vec<String> = list_at(&given, "targetList").iter().map(text_of).collect();
            let named = Some(said_text(step, "table")).filter(|one| !one.is_empty()).or_else(|| target_list.first().cloned()).unwrap_or_default();
            let at = Some(text_at(&given, "logical")).filter(|one| !one.is_empty()).unwrap_or(logical).to_string();
            let wanted = said_text(step, "column");
            if !is_lookup_type(text_at(&given, "type")) {
                host.problem_add("error", format!("the step reading {wanted} of a record referred to is for a lookup, and the {side} value it is given ({at}) is none"));
                return None;
            }
            if named.is_empty() {
                host.problem_add("error", format!("the {side} column {at} does not say which table it refers to (no targetList in the reading): name it (table of the step)"));
                return None;
            }
            if !target_list.is_empty() && !target_list.contains(&named) {
                host.problem_add("warning", format!("the {side} column {at} refers to {}, and its records are looked for in {named}", target_list.join(", ")));
            } else if target_list.len() > 1 {
                host.problem_add("note", format!("the {side} column {at} refers to several tables ({}): its records are looked for in {named} alone", target_list.join(", ")));
            }
            let Some(table) = host.table_get(side, &named) else {
                host.missing_add(
                    "table-missing",
                    format!("the table {named} the {side} column {at} refers to is not a table of the plan: copy it into the plan from its database"),
                    vec![("side", json!(side)), ("table", json!(named)), ("isReferred", json!(true))],
                );
                return None;
            };
            let Some(found) = list_at(&table, "columnList").iter().find(|one| text_at(one, "logical") == wanted).cloned() else {
                host.missing_add(
                    "column-missing",
                    format!("the table {named} the {side} column {at} refers to has no column {wanted}"),
                    vec![("side", json!(side)), ("table", json!(named)), ("column", json!(wanted)), ("isReferred", json!(true))],
                );
                return None;
            };
            let unreadable = unreadable_of(Some(&found));
            if !unreadable.is_empty() {
                host.problem_add("error", format!("the column {wanted} of {named} is read of the records the {side} column {at} refers to, and cannot be: {unreadable}"));
                return None;
            }
            type_class = type_class_of(text_at(&found, "type")).to_string();
            let mut made = Map::new();
            made.insert("op".into(), json!("lookup"));
            if let Some(name) = said(step, "name") {
                made.insert("name".into(), name.clone());
            }
            made.insert("column".into(), json!(wanted));
            made.insert("columnName".into(), name_or(&found, &wanted));
            made.insert("table".into(), json!(named));
            made.insert("tableName".into(), name_or(&table, &named));
            out.push(Value::Object(made));
            read_list.push((table, found.clone()));
            column = Some(found);
            continue;
        }
        if op == "option-label" {
            let choice = column.take().map(|one| said_text(&one, "choice")).unwrap_or_default();
            let Some(found) = Some(&choice).filter(|one| !one.is_empty()).and_then(|one| host.choice_get(side, one)) else {
                if choice.is_empty() {
                    host.problem_add("error", format!("a label is of an option, and the {side} value the step is given uses no option set"));
                } else {
                    host.missing_add("choice-missing", format!("the option set {choice} of the {side} value is not defined: its labels are not known"), vec![("side", json!(side)), ("choice", json!(choice))]);
                }
                return None;
            };
            let map: Map<String, Value> = list_at(&found, "optionList").iter().map(|option| (text_of(option.get("value").unwrap_or(&NULL)), option.get("label").cloned().unwrap_or(Value::Null))).collect();
            out.push(json!({ "op": "map", "name": name_or(step, "label"), "map": map, "onMissing": "keep", "isLabel": true }));
            type_class = "text".into();
            continue;
        }
        type_class = step_type_class_after(step, &type_class).to_string();
        if !KEEP_OP_LIST.contains(&op) {
            column = None;
        }
        out.push(step.clone());
    }
    is_ok.then_some(Side { step_list: out, type_class, column, read_list })
}

/// a value of a side in a few words: its column, what it goes on to in the records referred to, its steps
pub fn path_text(logical: &str, step_list: &[Value]) -> String {
    let mut path = logical.to_string();
    let mut part: Vec<String> = Vec::new();
    for step in step_list {
        if text_at(step, "op") == "lookup" {
            path.push_str(&format!(".{}", text_at(step, "column")));
        } else {
            part.push(if truthy(step.get("isLabel")) { "its label".into() } else { step_text(step) });
        }
    }
    let steps = part.join(" → ");
    if path.is_empty() {
        return steps;
    }
    if steps.is_empty() { path } else { format!("{path} ({steps})") }
}

pub fn leaf_text(leaf: &Value) -> String {
    let test = match text_at(leaf, "test") {
        "contains" => "contains",
        "contained" => "is contained in",
        _ => "=",
    };
    format!("{} {test} {}", text_at(leaf, "sourceText"), text_at(leaf, "targetText"))
}

/// what a rule compared through steps adds to itself as a batch runs it
pub struct Compiled {
    pub step_list: Value,
    pub target_step_list: Value,
    /// of one that is more than a plain pipeline: its expression, the records its steps read, what it says
    pub expression: Option<(Value, Vec<Value>, String)>,
}

/// a rule compared through steps compiled; None when what it needs is not there, or it says something wrongly (said)
pub fn pipeline_compile(rule: &Value, host: &mut dyn PipelineHost) -> Option<Compiled> {
    let written = match_of(rule);
    let mut record_read: Vec<Value> = Vec::new();
    let mut is_ok = true;
    let mut is_one_class = false;
    let made = logic::map(&written, &mut |leaf| match leaf_compile(leaf, host, &mut record_read) {
        Some((leaf, same_class)) => {
            is_one_class = same_class;
            leaf
        }
        None => {
            is_ok = false;
            leaf.clone()
        }
    });
    if !is_ok {
        return None;
    }
    if logic::is_group(&made) {
        let label = logic::text(&made, &leaf_text);
        return Some(Compiled { step_list: json!([]), target_step_list: json!([]), expression: Some((made, record_read, label)) });
    }
    let (step_list, target_step_list) = (made["stepList"].clone(), made["targetStepList"].clone());
    let is_new_step = ["stepList", "targetStepList"].iter().any(|key| list_at(&written, key).iter().any(|step| matches!(text_at(step, "op"), "lookup" | "option-label")));
    let is_plain = logic::is_empty(rule.get("match").unwrap_or(&NULL)) && text_at(&made, "test") == "same" && said(&written, "as").is_none() && !is_new_step && is_one_class;
    let expression = (!is_plain).then(|| {
        let label = leaf_text(&made);
        (made, record_read, label)
    });
    Some(Compiled { step_list, target_step_list, expression })
}

/// a comparison compiled, and whether its two values are of one class (or of one nothing is known)
fn leaf_compile(leaf: &Value, host: &mut dyn PipelineHost, record_read: &mut Vec<Value>) -> Option<(Value, bool)> {
    let mut side_list: Vec<(Side, Value)> = Vec::new();
    for side in SIDE_LIST {
        let logical = said_text(leaf, side);
        let column = Some(&logical).filter(|one| !one.is_empty()).and_then(|one| host.column_get(side, one));
        if !logical.is_empty() && column.is_none() {
            host.missing_add("column-missing", format!("the {side} table has no column {logical}"), vec![("side", json!(side)), ("column", json!(logical))]);
            return None;
        }
        let unreadable = unreadable_of(column.as_ref());
        if !unreadable.is_empty() {
            host.problem_add("error", format!("the {side} column {logical} is compared and cannot be read: {unreadable}"));
            return None;
        }
        let step_list = list_at(leaf, step_key(side));
        if logical.is_empty() && !step_list.iter().any(|step| text_at(step, "op") == "const") {
            host.problem_add("error", "a pipeline with no source column starts with a constant".into());
            return None;
        }
        let name = match &column {
            Some(column) => name_or(column, &logical),
            None => Value::Null,
        };
        let found = side_compile(side, &logical, column, step_list, host)?;
        for (table, read) in &found.read_list {
            let key = text_at(table, "logical");
            let at = match record_read.iter().position(|one| text_at(one, "side") == side && text_at(one, "key") == key) {
                Some(at) => at,
                None => {
                    let said: Map<String, Value> = TABLE_KEY_LIST.iter().map(|name| (name.to_string(), table.get(*name).cloned().unwrap_or(Value::Null))).collect();
                    record_read.push(json!({ "side": side, "key": key, "table": said, "columnList": [] }));
                    record_read.len() - 1
                }
            };
            let logical = text_at(read, "logical");
            if let Some(Value::Array(list)) = record_read[at].get_mut("columnList") {
                if !list.iter().any(|one| text_at(one, "logical") == logical) {
                    list.push(json!({ "logical": logical, "isLookup": is_lookup_type(text_at(read, "type")) }));
                }
            }
        }
        side_list.push((found, name));
    }
    let (target, target_name) = side_list.pop()?;
    let (source, source_name) = side_list.pop()?;
    let test = Some(said_text(leaf, "test")).filter(|one| !one.is_empty()).unwrap_or_else(|| "same".into());
    let as_said = said_text(leaf, "as");
    let (source_class, target_class) = (source.end_class(), target.end_class());
    let as_class = if test != "same" {
        "text".to_string()
    } else if !as_said.is_empty() {
        as_said.clone()
    } else {
        compare_class_of(source_class, target_class)
    };
    if test == "same" && as_said.is_empty() && !source_class.is_empty() && !target_class.is_empty() && as_class == "text" && source_class != target_class {
        host.problem_add("warning", format!("a {source_class} against a {target_class}: the values may never be the same"));
    }
    let is_one_class = source.type_class.is_empty() || target.type_class.is_empty() || source.type_class == target.type_class;
    let (source_text, target_text) = (path_text(&said_text(leaf, "source"), &source.step_list), path_text(&said_text(leaf, "target"), &target.step_list));
    Some((
        json!({ "source": leaf.get("source"), "sourceName": source_name, "stepList": source.step_list, "test": test, "as": as_class,
                "target": leaf.get("target"), "targetName": target_name, "targetStepList": target.step_list, "sourceText": source_text, "targetText": target_text }),
        is_one_class,
    ))
}

/// the records a rule compiled reads of a table a side refers to
#[derive(Debug, Clone)]
pub struct RecordRead {
    pub side: &'static str,
    /// the table, by its logical name
    pub key: String,
    pub table: TableDef,
    pub column_list: Vec<ReadColumn>,
}

pub fn record_read_of(list: &[Value]) -> Vec<RecordRead> {
    list.iter()
        .map(|one| RecordRead {
            side: if text_at(one, "side") == "source" { "source" } else { "target" },
            key: text_at(one, "key").to_string(),
            table: TableDef::of_value(one.get("table").unwrap_or(&NULL)),
            column_list: list_at(one, "columnList").iter().map(|read| ReadColumn { logical: text_at(read, "logical").to_string(), is_lookup: truthy(read.get("isLookup")), is_name_wanted: false }).collect(),
        })
        .collect()
}

// ---------- the records its steps read

fn record_id_of(value: &Value) -> String {
    strip(&text_of(value)).trim_matches(|one| one == '{' || one == '}').to_lowercase()
}

/// the records of a table the steps of a rule read, among those read for a page, and among the tables a batch asks
pub fn record_key(column_id: &str, table: &str) -> String {
    format!("{column_id}/{table}")
}

/// what stops a value on its way through its steps
enum Stop {
    NotJudged(NotJudged),
    /// a record a step reads that is not read yet: its table, its id
    Wanted(String, String),
}

/// a value through the steps of a side. record_get(step, value): what the record a lookup refers to holds
fn walk(value: Value, step_list: &[Value], row: &Row, column: &str, side: &str, record_get: &dyn Fn(&Value, &Value) -> Result<Value, Stop>, trace: &mut Vec<Value>) -> Result<Value, Stop> {
    let mut value = value;
    trace.push(value.clone());
    for (index, step) in step_list.iter().enumerate() {
        value = if text_at(step, "op") == "lookup" {
            if is_empty(&value) { Value::Null } else { record_get(step, &value)? }
        } else {
            steps_apply(value, std::slice::from_ref(step), row, column, side).map_err(|mut error| {
                if let Some(said) = error.detail.get_mut("step").and_then(Value::as_object_mut) {
                    said.insert("index".into(), json!(index));
                }
                Stop::NotJudged(error)
            })?
        };
        trace.push(value.clone());
    }
    Ok(value)
}

/// the records the steps of a rule read for a page of pairs of rows, put into out: those the lookups of the rows refer
/// to, then those the lookups of these refer to, each table in groups. A value a step refuses on the way reads nothing
/// (the row says so when it is judged). read(side, table, ids, columns)
pub fn pipeline_record_read<E>(
    column: &ColumnRule,
    pair_list: &[(&Row, &Row)],
    out: &mut RecordBy,
    read: &mut dyn FnMut(&'static str, &str, &[String], &[ReadColumn]) -> Result<HashMap<String, Row>, E>,
) -> Result<(), E> {
    for one in &column.record_read {
        out.insert((record_key(&column.id, &one.key), one.side), HashMap::new());
    }
    let mut asked: HashSet<(&'static str, String, String)> = HashSet::new();
    let leaf_list = logic::leaf_list(&column.match_tree);
    loop {
        let mut wanted: Vec<((&'static str, String), Vec<String>)> = Vec::new();
        for leaf in &leaf_list {
            for (at, side) in SIDE_LIST.into_iter().enumerate() {
                let step_list = list_at(leaf, step_key(side));
                if !step_list.iter().any(|step| text_at(step, "op") == "lookup") {
                    continue;
                }
                for pair in pair_list {
                    let row = if at == 0 { pair.0 } else { pair.1 };
                    let record_get = |step: &Value, value: &Value| -> Result<Value, Stop> {
                        let (table, id) = (text_at(step, "table"), record_id_of(value));
                        match out.get(&(record_key(&column.id, table), side)).and_then(|by| by.get(&id)) {
                            Some(found) => Ok(found.get(text_at(step, "column")).cloned().unwrap_or(Value::Null)),
                            None => Err(Stop::Wanted(table.to_string(), id)),
                        }
                    };
                    let given = row.get(text_at(leaf, side)).cloned().unwrap_or(Value::Null);
                    if let Err(Stop::Wanted(table, id)) = walk(given, step_list, row, "", side, &record_get, &mut Vec::new()) {
                        // asked already: it is not there, which the row says when it is judged
                        if asked.insert((side, table.clone(), id.clone())) {
                            match wanted.iter_mut().find(|(key, _)| key.0 == side && key.1 == table) {
                                Some((_, list)) => list.push(id),
                                None => wanted.push(((side, table), vec![id])),
                            }
                        }
                    }
                }
            }
        }
        if wanted.is_empty() {
            return Ok(());
        }
        for ((side, table), id_list) in wanted {
            let Some(one) = column.record_read.iter().find(|one| one.side == side && one.key == table) else { continue };
            let found = read(side, &table, &id_list, &one.column_list)?;
            out.entry((record_key(&column.id, &table), side)).or_default().extend(found);
        }
    }
}

// ---------- judging

/// one comparison of a pair of rows
struct LeafJudged {
    /// None: it could not be judged
    is_same: Option<bool>,
    source: Value,
    target: Value,
    expected: Value,
    actual: Value,
    why: String,
    error: Option<NotJudged>,
    trace: [Vec<Value>; 2],
}

/// the kind of a difference: value | source-empty | target-empty | source-unread | target-unread | not-contains | not-contained
fn why_of(test: &str, expected: &Value, actual: &Value, unread: &str) -> String {
    if !unread.is_empty() {
        format!("{unread}-unread")
    } else if is_empty(expected) {
        "source-empty".into()
    } else if is_empty(actual) {
        "target-empty".into()
    } else if test == "same" || test.is_empty() {
        "value".into()
    } else {
        format!("not-{test}")
    }
}

fn leaf_judge(column: &ColumnRule, leaf: &Value, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> LeafJudged {
    let name = column.name();
    let mut trace: [Vec<Value>; 2] = [Vec::new(), Vec::new()];
    let mut raw = [Value::Null, Value::Null];
    let mut came = [Value::Null, Value::Null];
    for (at, (side, row)) in [("source", source_row), ("target", target_row)].into_iter().enumerate() {
        let record_get = |step: &Value, value: &Value| -> Result<Value, Stop> {
            let table = text_at(step, "table");
            match record_by.get(&(record_key(&column.id, table), side)).and_then(|by| by.get(&record_id_of(value))) {
                Some(found) => Ok(found.get(text_at(step, "column")).cloned().unwrap_or(Value::Null)),
                None => {
                    let mut detail = Map::new();
                    detail.insert("cause".into(), json!("record-not-found"));
                    detail.insert("column".into(), json!(name));
                    detail.insert("side".into(), json!(side));
                    detail.insert("record".into(), value.clone());
                    detail.insert("table".into(), json!(table));
                    Err(Stop::NotJudged(NotJudged { message: format!("the record {} the {side} refers to is not in {table}", text_of(value)), detail }))
                }
            }
        };
        raw[at] = row.get(text_at(leaf, side)).cloned().unwrap_or(Value::Null);
        let said_column = if at == 0 { column.source.as_deref() } else { column.target.as_deref() }.unwrap_or(name);
        match walk(raw[at].clone(), list_at(leaf, step_key(side)), row, said_column, side, &record_get, &mut trace[at]) {
            Ok(value) => came[at] = value,
            Err(stop) => {
                let error = match stop {
                    Stop::NotJudged(error) => error,
                    Stop::Wanted(..) => NotJudged { message: String::new(), detail: Map::new() },
                };
                return LeafJudged { is_same: None, source: Value::Null, target: Value::Null, expected: Value::Null, actual: Value::Null, why: String::new(), error: Some(error), trace };
            }
        }
    }
    let [source, target] = raw;
    let [expected, actual] = came;
    let test = text_at(leaf, "test");
    let (is_same, unread) = match test {
        "contains" => (value_contains(&expected, &actual), ""),
        "contained" => (value_contains(&actual, &expected), ""),
        _ => value_same_as(&expected, &actual, text_at(leaf, "as")),
    };
    let why = if is_same { String::new() } else { why_of(test, &expected, &actual, unread) };
    LeafJudged { is_same: Some(is_same), source, target, expected, actual, why, error: None, trace }
}

/// what an expression says of its leaves when some could not be judged (None): what is decided without them, else None
fn decide(node: &Value, result: &mut dyn Iterator<Item = Option<bool>>) -> Option<bool> {
    if !logic::is_group(node) {
        return result.next().flatten();
    }
    let said: Vec<Option<bool>> = list_at(node, "itemList").iter().filter(|item| !logic::is_empty(item)).map(|item| decide(item, result)).collect();
    if logic::op_of(node) == "not" {
        return said.first().copied().flatten().map(|one| !one);
    }
    let decisive = logic::op_of(node) == "or";
    if said.contains(&Some(decisive)) {
        return Some(decisive);
    }
    if said.contains(&None) { None } else { Some(!decisive) }
}

fn verdict_of(column: &ColumnRule, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> (Option<bool>, Vec<LeafJudged>) {
    let judged: Vec<LeafJudged> = logic::leaf_list(&column.match_tree).into_iter().map(|leaf| leaf_judge(column, leaf, source_row, target_row, record_by)).collect();
    let result = decide(&column.match_tree, &mut judged.iter().map(|one| one.is_same));
    (result, judged)
}

fn shown(value: &Value) -> String {
    if is_empty(value) { "—".into() } else { text_of(value) }
}

/// a pair of rows held together by the expression of a rule: None when the column is the same, else what differs, as any
/// way of comparing says it; of several comparisons, part expression and each of them in testList
pub fn pipeline_judge(column: &ColumnRule, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Result<Option<Value>, NotJudged> {
    let (result, judged) = verdict_of(column, source_row, target_row, record_by);
    match result {
        Some(true) => return Ok(None),
        None => return Err(judged.into_iter().find_map(|one| one.error).unwrap_or(NotJudged { message: "not judged".into(), detail: Map::new() })),
        Some(false) => {}
    }
    let leaf_list = logic::leaf_list(&column.match_tree);
    let mut out = Map::new();
    out.insert("column".into(), json!(column.name()));
    if !logic::is_group(&column.match_tree) {
        let (leaf, one) = (leaf_list[0], &judged[0]);
        out.insert("source".into(), one.source.clone());
        out.insert("target".into(), one.target.clone());
        if !list_at(leaf, "stepList").is_empty() {
            out.insert("expected".into(), one.expected.clone());
        }
        if !list_at(leaf, "targetStepList").is_empty() {
            out.insert("actual".into(), one.actual.clone());
        }
        out.insert("why".into(), json!(one.why));
        out.insert("as".into(), leaf["as"].clone());
        return Ok(Some(Value::Object(out)));
    }
    let of = |row: &Row, logical: &Option<String>| logical.as_ref().and_then(|one| row.get(one)).cloned().unwrap_or(Value::Null);
    out.insert("part".into(), json!("expression"));
    out.insert("source".into(), of(source_row, &column.source));
    out.insert("target".into(), of(target_row, &column.target));
    let pair_list: Vec<(&Value, &LeafJudged)> = leaf_list.iter().copied().zip(judged.iter()).filter(|(_, one)| one.is_same.is_some()).collect();
    let differ: Vec<(&Value, &LeafJudged)> = pair_list.iter().copied().filter(|(_, one)| one.is_same == Some(false)).collect();
    let said = if differ.is_empty() { pair_list } else { differ };
    let words = |key: &str, value_of: &dyn Fn(&LeafJudged) -> &Value| {
        said.iter().map(|(leaf, one)| format!("{}: {}", Some(text_at(leaf, key)).filter(|text| !text.is_empty()).unwrap_or("constant"), shown(value_of(one)))).collect::<Vec<_>>().join(", ")
    };
    out.insert("expected".into(), json!(words("sourceText", &|one| &one.expected)));
    out.insert("actual".into(), json!(words("targetText", &|one| &one.actual)));
    let test_list: Vec<Value> = leaf_list
        .iter()
        .zip(judged.iter())
        .map(|(leaf, one)| {
            let mut said = Map::new();
            for key in ["sourceText", "test", "targetText"] {
                said.insert(key.into(), leaf[key].clone());
            }
            said.insert("isSame".into(), json!(one.is_same));
            match &one.error {
                Some(error) => {
                    said.insert("reason".into(), json!(error.message));
                }
                None => {
                    for (key, value) in [("source", &one.source), ("expected", &one.expected), ("target", &one.target), ("actual", &one.actual)] {
                        said.insert(key.into(), value.clone());
                    }
                }
            }
            if !one.why.is_empty() {
                said.insert("why".into(), json!(one.why));
            }
            said.insert("as".into(), leaf["as"].clone());
            Value::Object(said)
        })
        .collect();
    out.insert("testList".into(), json!(test_list));
    Ok(Some(Value::Object(out)))
}

// ---------- one pair of rows drawn

fn name_said(name: &str) -> Value {
    if name.is_empty() { Value::Null } else { json!(name) }
}

/// the expression of a rule compared through steps as it is drawn: its own, or the one comparison a plain one is
pub fn match_drawn(column: &ColumnRule) -> Value {
    if !column.match_tree.is_null() {
        return column.match_tree.clone();
    }
    json!({ "source": column.source, "sourceName": name_said(&column.source_name), "stepList": column.step_list, "test": "same", "as": "",
            "target": column.target, "targetName": name_said(&column.target_name), "targetStepList": column.target_step_list })
}

/// every value on its way through the comparisons of a rule, for one pair of rows: { isSame, leafList: [{ isSame,
/// source: [value, after each step...], target: [...], why?, reason?, side? }] }
pub fn trace_of(column: &ColumnRule, source_row: &Row, target_row: &Row, record_by: &RecordBy) -> Value {
    let cut = |list: &[Value]| list.iter().map(shown_value).collect::<Vec<_>>();
    let leaf_said = |one: &LeafJudged| {
        let mut said = Map::new();
        said.insert("isSame".into(), json!(one.is_same));
        said.insert("source".into(), json!(cut(&one.trace[0])));
        said.insert("target".into(), json!(cut(&one.trace[1])));
        if !one.why.is_empty() {
            said.insert("why".into(), json!(one.why));
        }
        if let Some(error) = &one.error {
            said.insert("reason".into(), json!(error.message));
            if let Some(side) = error.detail.get("side") {
                said.insert("side".into(), side.clone());
            }
        }
        Value::Object(said)
    };
    if !column.match_tree.is_null() {
        let (result, judged) = verdict_of(column, source_row, target_row, record_by);
        return json!({ "isSame": result, "leafList": judged.iter().map(leaf_said).collect::<Vec<_>>() });
    }
    let name = column.name();
    let no_record = |_: &Value, _: &Value| -> Result<Value, Stop> { Ok(Value::Null) };
    let of = |row: &Row, logical: &Option<String>| logical.as_ref().and_then(|one| row.get(one)).cloned().unwrap_or(Value::Null);
    let mut one = LeafJudged {
        is_same: None, source: Value::Null, target: Value::Null, expected: Value::Null, actual: Value::Null, why: String::new(), error: None,
        trace: [Vec::new(), Vec::new()],
    };
    let expected = walk(of(source_row, &column.source), &column.step_list, source_row, column.source.as_deref().unwrap_or(name), "source", &no_record, &mut one.trace[0]);
    let actual = match &expected {
        Ok(_) => walk(of(target_row, &column.target), &column.target_step_list, target_row, name, "target", &no_record, &mut one.trace[1]),
        Err(_) => {
            one.trace[1].push(of(target_row, &column.target));
            Ok(Value::Null)
        }
    };
    match (expected, actual) {
        (Ok(expected), Ok(actual)) => {
            let is_same = value_equal(&expected, &actual, &column.kind);
            one.is_same = Some(is_same);
            if !is_same {
                one.why = why_of("same", &expected, &actual, "");
            }
        }
        (Err(Stop::NotJudged(error)), _) | (_, Err(Stop::NotJudged(error))) => one.error = Some(error),
        _ => {}
    }
    json!({ "isSame": one.is_same, "leafList": [leaf_said(&one)] })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_types_are_read_as_what_both_can_be() {
        for (a, b, said) in [("text", "number", "number"), ("id", "text", "id"), ("choice", "text", "number"), ("number", "boolean", "boolean"), ("time", "number", "text"), ("", "time", "time"), ("", "", "")] {
            assert_eq!((compare_class_of(a, b), compare_class_of(b, a)), (said.to_string(), said.to_string()), "{a} {b}");
        }
    }

    #[test]
    fn what_is_decided_without_a_leaf_not_judged_is_said() {
        let leaf = json!({ "target": "x" });
        let of = |op: &str, result: Vec<Option<bool>>| decide(&json!({ "op": op, "itemList": result.iter().map(|_| leaf.clone()).collect::<Vec<_>>() }), &mut result.clone().into_iter());
        assert_eq!(of("or", vec![None, Some(true)]), Some(true));
        assert_eq!(of("or", vec![None, Some(false)]), None);
        assert_eq!(of("and", vec![None, Some(false)]), Some(false));
        assert_eq!(of("and", vec![None, Some(true)]), None);
        assert_eq!(of("not", vec![None]), None);
    }
}
