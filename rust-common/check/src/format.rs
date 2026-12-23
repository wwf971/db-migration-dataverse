//! The input format `dmt.check-input/1` (doc/chk_impl_input_format.md), as this tool reads it: the
//! resources Migration check input writes (a plan kept in versions, a single plan, a check action,
//! an option set mapping) put in their form, and refused where no list of the format holds what
//! they say. The format is fixed and declared in backend/dmt/check_input/input_format.py; this
//! module reads the same files to the same form, and nothing here writes one.
//!
//! ```text
//! resource_check(data, kind)   a resource in its form, or why it is refused
//! yaml_read(text)              a YAML text as a value (keys as texts)
//! ```
//!
//! A scope is of the format too and is not read here: it narrows what a form offers while a plan
//! is written, and nothing of what runs.

use regex::Regex;
use serde_json::{Map, Value, json};
use std::sync::OnceLock;

use dmt_base::error::{Result, invalid};
use crate::pipeline::{AS_LIST, MATCH_WHAT, TEST_LIST};
use dmt_etl::op::{STEP_OF_COMPARISON, STEP_PARAM_BY_OP};
use dmt_base::value::{py_str, strip, text_of, truthy};

pub const FORMAT_PREFIX: &str = "dmt.check-input/";
pub const FORMAT_NUMBER: i64 = 1;
pub const FORMAT: &str = "dmt.check-input/1";

pub const KIND_VERSIONED_PLAN: &str = "versioned-plan";
pub const KIND_PLAN: &str = "plan";
pub const KIND_ACTION: &str = "action";
pub const KIND_SCOPE: &str = "scope";
pub const KIND_CHOICE_MAP: &str = "choice-map";
pub const KIND_LIST: [&str; 5] = [KIND_VERSIONED_PLAN, KIND_PLAN, KIND_ACTION, KIND_SCOPE, KIND_CHOICE_MAP];

pub const SIDE_LIST: [&str; 2] = ["source", "target"];
pub const CHECK_ROW_COMPARE: &str = "row-compare";
pub const CHECK_ROW_COUNT: &str = "row-count";
pub const CHECK_LIST: [&str; 2] = [CHECK_ROW_COMPARE, CHECK_ROW_COUNT];
pub const IDENTIFY_BY_LIST: [&str; 3] = ["guid", "key", "expression"];
pub const COMPARE_LIST: [&str; 5] = ["same", "pipeline", "lookup", "choice", "ignore"];
pub const LOOKUP_BY_LIST: [&str; 3] = ["id", "name", "record"];
pub const CHOICE_BY_LIST: [&str; 3] = ["value", "label", "map"];
pub const ON_MISSING_LIST: [&str; 3] = ["fail", "null", "keep"];
pub const FILTER_OP_LIST: [&str; 12] = ["eq", "ne", "gt", "ge", "lt", "le", "contains", "starts-with", "ends-with", "in", "is-empty", "is-not-empty"];
pub const LOGIC_OP_LIST: [&str; 3] = ["and", "or", "not"];
/// the types of a column, as Dataverse names its attribute types
pub const COLUMN_TYPE_LIST: [&str; 22] = [
    "Uniqueidentifier", "String", "Memo", "Integer", "BigInt", "Decimal", "Double", "Money", "Boolean", "DateTime", "Picklist", "MultiSelectPicklist",
    "State", "Status", "Lookup", "Customer", "Owner", "EntityName", "Virtual", "PartyList", "CalendarRules", "ManagedProperty",
];
pub const LOOKUP_TYPE_SET: [&str; 3] = ["Lookup", "Customer", "Owner"];
pub const CHOICE_TYPE_SET: [&str; 4] = ["Picklist", "State", "Status", "MultiSelectPicklist"];
pub const SCOPE_TYPE_LIST: [&str; 2] = ["table", "choice"];
const LOGIC_DEPTH_MAX: usize = 12;
const TABLE_FROM_KIND_LIST: [&str; 3] = ["database", "typed", "file"];
const VERSION_ALIAS_MAX: usize = 64;
const TEXT_MAX: usize = 4000;
/// the options of a plan, each a whole number within its bounds
pub const PLAN_OPTION_LIMIT: [(&str, i64, i64); 5] = [("batchSize", 1, 100000), ("pageSize", 1, 5000), ("maxConcurrency", 1, 64), ("sampleMax", 0, 5000), ("retryMax", 1, 10)];

fn regex_of(cell: &'static OnceLock<Regex>, pattern: &str) -> &'static Regex {
    cell.get_or_init(|| Regex::new(pattern).unwrap())
}

fn id_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    regex_of(&CELL, r"^[a-z0-9][a-z0-9-]{0,63}$")
}

fn logical_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    regex_of(&CELL, r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
}

fn type_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    regex_of(&CELL, r"^[A-Za-z][A-Za-z0-9]{0,63}$")
}

fn row_id_regex() -> &'static Regex {
    static CELL: OnceLock<Regex> = OnceLock::new();
    regex_of(&CELL, r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
}

/// The lists of the format as this tool reads it: what tests/format_test.py holds against the lists
/// the format itself declares (backend/dmt/check_input/input_format.py), so a value added to the
/// format that this tool does not read yet fails there
pub fn format_list() -> Value {
    let mut step = Map::new();
    for (op, param_list) in STEP_PARAM_BY_OP.iter() {
        step.insert((*op).into(), json!(param_list));
    }
    let mut option = Map::new();
    for (key, low, high) in PLAN_OPTION_LIMIT.iter() {
        option.insert((*key).into(), json!([low, high]));
    }
    json!({
        "format": FORMAT, "kindList": KIND_LIST, "checkList": CHECK_LIST, "identifyByList": IDENTIFY_BY_LIST, "compareList": COMPARE_LIST,
        "lookupByList": LOOKUP_BY_LIST, "choiceByList": CHOICE_BY_LIST, "onMissingList": ON_MISSING_LIST, "filterOpList": FILTER_OP_LIST,
        "logicOpList": LOGIC_OP_LIST, "logicDepthMax": LOGIC_DEPTH_MAX, "stepParamByOp": step, "planOptionLimit": option,
        "tableFromKindList": TABLE_FROM_KIND_LIST, "versionAliasMax": VERSION_ALIAS_MAX,
    })
}

// ---------- YAML as values: dmt_base::yaml (yaml_read, format_number_of), named here as before

pub use dmt_base::yaml::{format_number_of, yaml_read};

// ---------- small pieces

fn text(value: Option<&Value>, what: &str, most: usize) -> Result<String> {
    let said = match value {
        None | Some(Value::Null) => return Ok(String::new()),
        Some(Value::String(said)) => said.clone(),
        Some(Value::Number(_)) => text_of(value.unwrap_or(&Value::Null)),
        Some(_) => return Err(invalid(format!("{what} is a text"))),
    };
    if said.chars().count() > most {
        return Err(invalid(format!("{what} is at most {most} characters")));
    }
    Ok(said)
}

static EMPTY_MAP: OnceLock<Map<String, Value>> = OnceLock::new();

fn mapping<'a>(value: Option<&'a Value>, what: &str) -> Result<&'a Map<String, Value>> {
    match value {
        None | Some(Value::Null) => Ok(EMPTY_MAP.get_or_init(Map::new)),
        Some(Value::Object(map)) => Ok(map),
        Some(_) => Err(invalid(format!("{what} is a mapping"))),
    }
}

fn list<'a>(value: Option<&'a Value>, what: &str) -> Result<&'a [Value]> {
    match value {
        None | Some(Value::Null) => Ok(&[]),
        Some(Value::Array(said)) => Ok(said.as_slice()),
        Some(_) => Err(invalid(format!("{what} is a list"))),
    }
}

fn is_unsaid(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => true,
        Some(Value::String(said)) => said.is_empty(),
        _ => false,
    }
}

/// nothing said of something that is a mapping when it is said: absent, null, {} or an empty text
fn is_nothing(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => true,
        Some(Value::String(said)) => said.is_empty(),
        Some(Value::Object(map)) => map.is_empty(),
        _ => false,
    }
}

fn one_of(value: Option<&Value>, allowed: &[&str], what: &str, default: &str) -> Result<String> {
    let said = if is_unsaid(value) { default.to_string() } else { value.map(text_of).unwrap_or_default() };
    if !allowed.contains(&said.as_str()) || !value.is_none_or(|one| one.is_string() || one.is_null()) {
        let shown = if is_unsaid(value) { said.clone() } else { value.map(py_str).unwrap_or_default() };
        return Err(invalid(format!("{what} is one of {}, not {shown}", allowed.join(", "))));
    }
    Ok(said)
}

/// a value a file may hold as it is: a text, a number, a yes or no, or nothing
fn scalar(value: Option<&Value>, what: &str) -> Result<Value> {
    match value {
        None => Ok(Value::Null),
        Some(Value::Array(_)) | Some(Value::Object(_)) => Err(invalid(format!("{what} is a text, a number, yes or no, or nothing"))),
        Some(one) => Ok(one.clone()),
    }
}

pub fn id_check(value: Option<&Value>, what: &str) -> Result<String> {
    match value {
        Some(Value::String(said)) if id_regex().is_match(said) => Ok(said.clone()),
        _ => Err(invalid(format!("{what} is lowercase letters, digits and \"-\", starting with a letter or a digit"))),
    }
}

fn whole_number(value: &Value) -> Option<i64> {
    match value {
        Value::Number(number) => number.as_i64(),
        _ => None,
    }
}


// ---------- a table, as a resource describes it

fn column_check(column: &Value) -> Result<Value> {
    let column = mapping(Some(column), "a column")?;
    let logical = strip(&text(column.get("logical"), "the logical name of a column", 128)?).to_string();
    if !logical_regex().is_match(&logical) {
        return Err(invalid(format!("the logical name of a column is letters, digits and \"_\", starting with a letter: {}", if logical.is_empty() { "(empty)" } else { &logical })));
    }
    let mut out = Map::new();
    out.insert("logical".into(), json!(logical));
    out.insert("name".into(), json!(text(column.get("name"), &format!("the display name of {logical}"), 400)?));
    if !is_unsaid(column.get("type")) {
        // an attribute type as Dataverse names it; one the tools do not know is kept as it is said
        match column.get("type") {
            Some(Value::String(kind)) if type_regex().is_match(kind) => out.insert("type".into(), json!(kind)),
            other => return Err(invalid(format!("the type of {logical} is an attribute type of Dataverse (one of Uniqueidentifier, String, Memo, Integer, BigInt, Decimal, …), not {}", other.map(py_str).unwrap_or_default()))),
        };
    }
    if truthy(column.get("choice")) {
        out.insert("choice".into(), json!(text(column.get("choice"), &format!("the option set of {logical}"), 200)?));
    }
    let mut target_list = Vec::new();
    for one in list(column.get("targetList"), &format!("the tables {logical} refers to"))? {
        if truthy(Some(one)) {
            target_list.push(json!(text(Some(one), &format!("a table {logical} refers to"), 128)?));
        }
    }
    if !target_list.is_empty() {
        out.insert("targetList".into(), Value::Array(target_list));
    }
    if truthy(column.get("isRequired")) {
        out.insert("isRequired".into(), json!(true));
    }
    if !is_unsaid(column.get("maxLength")) {
        match column.get("maxLength").and_then(whole_number) {
            Some(length) if length >= 0 => out.insert("maxLength".into(), json!(length)),
            _ => return Err(invalid(format!("the longest text of {logical} is a whole number"))),
        };
    }
    // kept only when the database says no row answers it
    if column.get("isValidForRead") == Some(&Value::Bool(false)) {
        out.insert("isValidForRead".into(), json!(false));
    }
    Ok(Value::Object(out))
}

pub fn table_check(table: &Value, what: &str) -> Result<Value> {
    let table = mapping(Some(table), what)?;
    let logical = strip(&text(table.get("logical"), &format!("the logical name of {what}"), 128)?).to_string();
    if !logical_regex().is_match(&logical) {
        return Err(invalid(format!("the logical name of {what} is letters, digits and \"_\", starting with a letter: {}", if logical.is_empty() { "(empty)" } else { &logical })));
    }
    let mut out = Map::new();
    out.insert("logical".into(), json!(logical));
    out.insert("name".into(), json!(text(table.get("name"), &format!("the display name of {logical}"), 400)?));
    for key in ["entitySet", "primaryId", "primaryName"] {
        if truthy(table.get(key)) {
            out.insert(key.into(), json!(text(table.get(key), &format!("{key} of {logical}"), 128)?));
        }
    }
    let mut seen: Vec<String> = Vec::new();
    let mut column_list = Vec::new();
    for one in list(table.get("columnList"), &format!("the columns of {logical}"))? {
        let column = column_check(one)?;
        let name = column["logical"].as_str().unwrap_or("").to_string();
        if seen.contains(&name) {
            return Err(invalid(format!("{logical} names its column {name} twice")));
        }
        seen.push(name);
        column_list.push(column);
    }
    out.insert("columnList".into(), Value::Array(column_list));
    Ok(Value::Object(out))
}

fn option_list_check(option_list: Option<&Value>, what: &str) -> Result<Value> {
    let mut out = Vec::new();
    for one in list(option_list, what)? {
        let one = mapping(Some(one), &format!("an option of {what}"))?;
        out.push(json!({
            "value": scalar(one.get("value"), &format!("the value of an option of {what}"))?,
            "label": text(one.get("label"), &format!("the label of an option of {what}"), 400)?,
        }));
    }
    Ok(Value::Array(out))
}

pub fn choice_check(choice: &Value) -> Result<Value> {
    let choice = mapping(Some(choice), "an option set")?;
    let name = strip(&text(choice.get("name"), "the name of an option set", 200)?).to_string();
    if name.is_empty() {
        return Err(invalid("an option set has a name"));
    }
    let mut out = Map::new();
    out.insert("name".into(), json!(name));
    if truthy(choice.get("displayName")) {
        out.insert("displayName".into(), json!(text(choice.get("displayName"), &format!("the display name of {name}"), 400)?));
    }
    if let Some(said) = choice.get("isGlobal").filter(|one| !one.is_null()) {
        out.insert("isGlobal".into(), json!(truthy(Some(said))));
    }
    out.insert("optionList".into(), option_list_check(choice.get("optionList"), &format!("the options of {name}"))?);
    Ok(Value::Object(out))
}

fn side_check(side: Option<&Value>, name: &str) -> Result<Value> {
    let side = mapping(side, &format!("the {name} of an action"))?;
    let mut out = Map::new();
    if truthy(side.get("table")) {
        out.insert("table".into(), table_check(&side["table"], &format!("the {name} table"))?);
    }
    let mut referred_list = Vec::new();
    for one in list(side.get("referredList"), &format!("the tables the {name} refers to"))? {
        referred_list.push(table_check(one, &format!("a table the {name} refers to"))?);
    }
    if !referred_list.is_empty() {
        out.insert("referredList".into(), Value::Array(referred_list));
    }
    let mut choice_list = Vec::new();
    for one in list(side.get("choiceList"), &format!("the option sets of the {name}"))? {
        choice_list.push(choice_check(one)?);
    }
    if !choice_list.is_empty() {
        out.insert("choiceList".into(), Value::Array(choice_list));
    }
    let said = mapping(side.get("from"), &format!("where the {name} table came from"))?;
    if !said.is_empty() {
        let mut from = Map::new();
        from.insert("kind".into(), json!(one_of(said.get("kind"), &TABLE_FROM_KIND_LIST, &format!("where the {name} table came from"), "typed")?));
        for key in ["databaseName", "file", "time"] {
            if truthy(said.get(key)) {
                from.insert(key.into(), json!(text(said.get(key), key, 400)?));
            }
        }
        out.insert("from".into(), Value::Object(from));
    }
    Ok(Value::Object(out))
}

// ---------- a filter, steps, rules

fn step_check(step: &Value, is_comparison: bool) -> Result<Value> {
    let step = mapping(Some(step), "a step")?;
    let op = step.get("op").and_then(Value::as_str).unwrap_or("");
    let Some((_, param_list)) = STEP_PARAM_BY_OP.iter().find(|(id, _)| *id == op) else {
        let known: Vec<&str> = STEP_PARAM_BY_OP.iter().map(|(id, _)| *id).collect();
        return Err(invalid(format!("a step is one of {}, not {}", known.join(", "), step.get("op").map(py_str).unwrap_or_else(|| "None".into()))));
    };
    if STEP_OF_COMPARISON.contains(&op) && !is_comparison {
        return Err(invalid(format!("the step {op} is of a column compared through steps, and of nothing else")));
    }
    let mut out = Map::new();
    out.insert("op".into(), json!(op));
    for said in param_list.iter() {
        let key = said.trim_end_matches('!');
        let Some(value) = step.get(key).filter(|one| !one.is_null()) else { continue };
        let value = match key {
            "domainMap" => {
                let mut by_domain = Map::new();
                for (domain, to) in mapping(Some(value), "the domains of upn")? {
                    by_domain.insert(domain.clone(), json!(text(Some(to), "a domain of upn", 400)?));
                }
                Value::Object(by_domain)
            }
            "isKana" | "isAscii" | "isRegex" => json!(truthy(Some(value))),
            "length" | "max" | "digits" => {
                if whole_number(value).is_none() {
                    return Err(invalid(format!("{key} of the step {op} is a whole number")));
                }
                value.clone()
            }
            _ => scalar(Some(value), &format!("{key} of the step {op}"))?,
        };
        out.insert(key.into(), value);
    }
    Ok(Value::Object(out))
}

fn step_list_check(step_list: Option<&Value>, what: &str) -> Result<Vec<Value>> {
    list(step_list, what)?.iter().map(|step| step_check(step, false)).collect()
}

/// one comparison of a column compared through steps, beside its columns: { stepList?, test?, as?, targetStepList? }
fn comparison_check(said: &Map<String, Value>) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    for key in ["stepList", "targetStepList"] {
        let step_list: Vec<Value> = list(said.get(key), &format!("{key} of a rule"))?.iter().map(|step| step_check(step, true)).collect::<Result<_>>()?;
        if !step_list.is_empty() {
            out.insert(key.into(), Value::Array(step_list));
        }
    }
    let test = one_of(said.get("test"), &TEST_LIST, "the way two values are held together", "same")?;
    if test != "same" {
        out.insert("test".into(), json!(test));
    }
    if !is_unsaid(said.get("as")) {
        out.insert("as".into(), json!(one_of(said.get("as"), &AS_LIST, "what two values are read as", "text")?));
    }
    Ok(out)
}

/// the comparisons of a column, joined by and / or / not: a leaf is { source?, target, stepList?, test?, as?, targetStepList? }
fn comparison_tree_check(node: Option<&Value>, depth: usize) -> Result<Option<Value>> {
    if is_nothing(node) {
        return Ok(None);
    }
    let what = MATCH_WHAT;
    let node = mapping(node, what)?;
    if let Some(op) = group_op_of(node) {
        if depth >= LOGIC_DEPTH_MAX {
            return Err(invalid(format!("{what} are nested no deeper than {LOGIC_DEPTH_MAX} groups")));
        }
        let mut item_list = Vec::new();
        for item in list(node.get("itemList"), "the items of a group")? {
            if let Some(one) = comparison_tree_check(Some(item), depth + 1)? {
                item_list.push(one);
            }
        }
        not_check(op, item_list.len(), what, true)?;
        return Ok(if item_list.is_empty() { None } else { Some(json!({ "op": op, "itemList": item_list })) });
    }
    if !truthy(node.get("target")) {
        return Err(invalid("a comparison names the column of the target it holds its value against"));
    }
    let mut out = Map::new();
    if truthy(node.get("source")) {
        out.insert("source".into(), json!(text(node.get("source"), "the source column of a comparison", 128)?));
    }
    out.insert("target".into(), json!(text(node.get("target"), "the target column of a comparison", 128)?));
    out.extend(comparison_check(node)?);
    Ok(Some(Value::Object(out)))
}

/// a not takes exactly one item: several would read as NOR to one and NAND to another.
/// is_none_wrong: false where a group of nothing is dropped
fn not_check(op: &str, count: usize, what: &str, is_none_wrong: bool) -> Result<()> {
    if op == "not" && (count > 1 || (is_none_wrong && count == 0)) {
        return Err(invalid(format!("NOT in {what} takes exactly one item: put a group inside it to negate several")));
    }
    Ok(())
}

fn group_op_of(node: &Map<String, Value>) -> Option<&str> {
    node.get("op").and_then(Value::as_str).filter(|op| LOGIC_OP_LIST.contains(op))
}

/// conditions joined by and / or / not, or a condition { column, op, value? }. Nothing said (null,
/// {}, a group of no items) is None: every row
pub fn filter_check(node: Option<&Value>, what: &str, depth: usize) -> Result<Option<Value>> {
    if is_nothing(node) {
        return Ok(None);
    }
    let node = mapping(node, what)?;
    if let Some(op) = group_op_of(node) {
        if depth >= LOGIC_DEPTH_MAX {
            return Err(invalid(format!("{what} is nested no deeper than {LOGIC_DEPTH_MAX} groups")));
        }
        let mut item_list = Vec::new();
        for item in list(node.get("itemList"), &format!("the items of a group of {what}"))? {
            if let Some(one) = filter_check(Some(item), what, depth + 1)? {
                item_list.push(one);
            }
        }
        not_check(op, item_list.len(), what, false)?;
        if item_list.is_empty() {
            return Ok(None);
        }
        let mut out = Map::new();
        out.insert("op".into(), json!(op));
        out.insert("itemList".into(), Value::Array(item_list));
        if truthy(node.get("note")) {
            out.insert("note".into(), json!(text(node.get("note"), "a note", TEXT_MAX)?));
        }
        return Ok(Some(Value::Object(out)));
    }
    let op = node.get("op").and_then(Value::as_str).unwrap_or("");
    if !FILTER_OP_LIST.contains(&op) {
        return Err(invalid(format!("a condition of {what} is one of {}, not {}", FILTER_OP_LIST.join(", "), node.get("op").map(py_str).unwrap_or_else(|| "None".into()))));
    }
    let mut out = Map::new();
    out.insert("column".into(), json!(text(node.get("column"), &format!("the column of a condition of {what}"), 128)?));
    out.insert("op".into(), json!(op));
    if op == "in" {
        let mut value_list = Vec::new();
        for one in list(node.get("value"), &format!("the values of a condition ({op})"))? {
            value_list.push(scalar(Some(one), "a value of a condition")?);
        }
        out.insert("value".into(), Value::Array(value_list));
    } else if op != "is-empty" && op != "is-not-empty" {
        out.insert("value".into(), scalar(node.get("value"), "the value of a condition")?);
    }
    if truthy(node.get("note")) {
        out.insert("note".into(), json!(text(node.get("note"), "a note", TEXT_MAX)?));
    }
    Ok(Some(Value::Object(out)))
}

/// the pairs of columns of the records two lookups refer to, joined by and / or / not
fn match_check(node: Option<&Value>, depth: usize) -> Result<Option<Value>> {
    if is_nothing(node) {
        return Ok(None);
    }
    let what = "the columns of the records referred to";
    let node = mapping(node, what)?;
    if let Some(op) = group_op_of(node) {
        if depth >= LOGIC_DEPTH_MAX {
            return Err(invalid(format!("{what} are nested no deeper than {LOGIC_DEPTH_MAX} groups")));
        }
        let mut item_list = Vec::new();
        for item in list(node.get("itemList"), "the items of a group")? {
            if let Some(one) = match_check(Some(item), depth + 1)? {
                item_list.push(one);
            }
        }
        not_check(op, item_list.len(), what, true)?;
        return Ok(Some(json!({ "op": op, "itemList": item_list })));
    }
    Ok(Some(json!({
        "source": text(node.get("source"), "a column of the source record", 128)?,
        "target": text(node.get("target"), "a column of the target record", 128)?,
    })))
}

fn option_pair_list_check(pair_list: Option<&Value>) -> Result<Value> {
    let mut out = Vec::new();
    for one in list(pair_list, "the pairs of an option set mapping")? {
        let one = mapping(Some(one), "a pair of an option set mapping")?;
        out.push(json!({
            "source": scalar(one.get("source"), "the source value of a pair")?,
            "target": scalar(one.get("target"), "the target value of a pair")?,
        }));
    }
    Ok(Value::Array(out))
}

/// the option set mapping a rule goes through: one kept as a resource ({ ref, name }), or its own
fn choice_map_ref_check(reference: Option<&Value>) -> Result<Value> {
    let reference = mapping(reference, "the option set mapping of a rule")?;
    if truthy(reference.get("ref")) {
        return Ok(json!({
            "ref": id_check(reference.get("ref"), "the id of an option set mapping")?,
            "name": text(reference.get("name"), "the name of an option set mapping", 400)?,
        }));
    }
    Ok(json!({
        "optionList": option_pair_list_check(reference.get("optionList"))?,
        "onMissing": one_of(reference.get("onMissing"), &ON_MISSING_LIST, "onMissing", "fail")?,
    }))
}

pub fn rule_check(rule: &Value) -> Result<Value> {
    let rule = mapping(Some(rule), "a column rule")?;
    let compare = one_of(rule.get("compare"), &COMPARE_LIST, "the way a column is compared", "same")?;
    let mut out = Map::new();
    for key in ["source", "target"] {
        if truthy(rule.get(key)) {
            out.insert(key.into(), json!(text(rule.get(key), &format!("the {key} column of a rule"), 128)?));
        }
    }
    if out.is_empty() {
        return Err(invalid("a column rule names a source column, a target column, or both"));
    }
    out.insert("compare".into(), json!(compare));
    if compare == "pipeline" {
        match comparison_tree_check(rule.get("match"), 0)? {
            Some(tree) => {
                out.insert("match".into(), tree);
            }
            None => out.extend(comparison_check(rule)?),
        }
    }
    if compare == "lookup" {
        let lookup = mapping(rule.get("lookup"), "the lookup of a rule")?;
        let by = one_of(lookup.get("by"), &LOOKUP_BY_LIST, "the way a lookup is compared", "id")?;
        let mut said = Map::new();
        said.insert("by".into(), json!(by));
        if by == "id" && truthy(lookup.get("isNameChecked")) {
            said.insert("isNameChecked".into(), json!(true));
        }
        if by == "record" {
            let table = mapping(lookup.get("table"), "the tables of the records a lookup refers to")?;
            let mut named = Map::new();
            for side in SIDE_LIST {
                if truthy(table.get(side)) {
                    named.insert(side.into(), json!(text(table.get(side), &format!("the table of the {side} record"), 128)?));
                }
            }
            if !named.is_empty() {
                said.insert("table".into(), Value::Object(named));
            }
            said.insert("match".into(), match_check(lookup.get("match"), 0)?.unwrap_or_else(|| json!({ "op": "and", "itemList": [] })));
        }
        out.insert("lookup".into(), Value::Object(said));
    }
    if compare == "choice" {
        let choice = mapping(rule.get("choice"), "the option set of a rule")?;
        let by = one_of(choice.get("by"), &CHOICE_BY_LIST, "the way an option set is compared", "value")?;
        let mut said = Map::new();
        said.insert("by".into(), json!(by));
        if by == "map" {
            said.insert("map".into(), choice_map_ref_check(choice.get("map"))?);
        }
        out.insert("choice".into(), Value::Object(said));
    }
    if compare == "ignore" && truthy(rule.get("reason")) {
        out.insert("reason".into(), json!(text(rule.get("reason"), "why a column is not compared", TEXT_MAX)?));
    }
    if truthy(rule.get("note")) {
        out.insert("note".into(), json!(text(rule.get("note"), "the note of a rule", TEXT_MAX)?));
    }
    Ok(Value::Object(out))
}

/// a pair of columns a row is found by: { source, target, stepList? }
fn identify_pair_check(one: &Value, what: &str, owner: &str) -> Result<Value> {
    let one = mapping(Some(one), what)?;
    let step_list = step_list_check(one.get("stepList"), &format!("the steps of {what}"))?;
    let mut out = Map::new();
    out.insert("source".into(), json!(text(one.get("source"), &format!("the source column of {owner}"), 128)?));
    out.insert("target".into(), json!(text(one.get("target"), &format!("the target column of {owner}"), 128)?));
    if !step_list.is_empty() {
        out.insert("stepList".into(), Value::Array(step_list));
    }
    Ok(Value::Object(out))
}

fn identify_expression_check(node: Option<&Value>, depth: usize) -> Result<Option<Value>> {
    if is_nothing(node) {
        return Ok(None);
    }
    let what = "the expression a row is found by";
    let said = mapping(node, what)?;
    if let Some(op) = group_op_of(said) {
        if depth >= LOGIC_DEPTH_MAX {
            return Err(invalid(format!("{what} is nested no deeper than {LOGIC_DEPTH_MAX} groups")));
        }
        let mut item_list = Vec::new();
        for item in list(said.get("itemList"), "the items of a group")? {
            if let Some(one) = identify_expression_check(Some(item), depth + 1)? {
                item_list.push(one);
            }
        }
        not_check(op, item_list.len(), what, true)?;
        return Ok(Some(json!({ "op": op, "itemList": item_list })));
    }
    Ok(Some(identify_pair_check(node.unwrap_or(&Value::Null), "a pair of the expression", "a pair of the expression")?))
}

fn identify_check(identify: Option<&Value>) -> Result<Value> {
    let identify = mapping(identify, "how a row is found")?;
    let by = one_of(identify.get("by"), &IDENTIFY_BY_LIST, "how a row is found", "guid")?;
    if by == "guid" {
        return Ok(json!({ "by": "guid" }));
    }
    if by == "expression" {
        let expression = identify_expression_check(identify.get("expression"), 0)?.unwrap_or_else(|| json!({ "op": "and", "itemList": [] }));
        return Ok(json!({ "by": "expression", "expression": expression }));
    }
    let mut column_list = Vec::new();
    for one in list(identify.get("columnList"), "the columns of the key")? {
        column_list.push(identify_pair_check(one, "a column of the key", "the key")?);
    }
    Ok(json!({ "by": "key", "columnList": column_list }))
}

/// the rows a row comparison reads, given by their ids: { idList }; None: every row of the table
fn row_set_check(row_set: Option<&Value>) -> Result<Option<Value>> {
    if is_nothing(row_set) {
        return Ok(None);
    }
    let row_set = mapping(row_set, "a set of rows")?;
    let mut id_list: Vec<String> = Vec::new();
    for one in list(row_set.get("idList"), "the ids of a set of rows")? {
        let said = if truthy(Some(one)) { text_of(one) } else { String::new() };
        let id = strip(&said).trim_matches(|one| one == '{' || one == '}').to_lowercase();
        if !row_id_regex().is_match(&id) {
            return Err(invalid(format!("a set of rows names the ids of rows: {} is none", py_str(one))));
        }
        if !id_list.contains(&id) {
            id_list.push(id);
        }
    }
    Ok(if id_list.is_empty() { None } else { Some(json!({ "idList": id_list })) })
}

// ---------- the kinds

fn batch_size_limit() -> (i64, i64) {
    PLAN_OPTION_LIMIT.iter().find(|one| one.0 == "batchSize").map(|one| (one.1, one.2)).unwrap_or((1, 100000))
}

fn action_body_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let check = one_of(data.get("check"), &CHECK_LIST, "what an action checks", CHECK_ROW_COMPARE)?;
    let mut out = Map::new();
    out.insert("check".into(), json!(check));
    for side in SIDE_LIST {
        out.insert(side.into(), side_check(data.get(side), side)?);
    }
    for key in ["filter", "targetFilter"] {
        if let Some(node) = filter_check(data.get(key), "the conditions of the rows checked", 0)? {
            out.insert(key.into(), node);
        }
    }
    if check == CHECK_ROW_COMPARE {
        if let Some(row_set) = row_set_check(data.get("rowSet"))? {
            out.insert("rowSet".into(), row_set);
        }
        out.insert("identify".into(), identify_check(data.get("identify"))?);
        let mut rule_list = Vec::new();
        for rule in list(data.get("columnList"), "the column rules of an action")? {
            rule_list.push(rule_check(rule)?);
        }
        out.insert("columnList".into(), Value::Array(rule_list));
        if !is_unsaid(data.get("batchSize")) {
            let (low, high) = batch_size_limit();
            match data.get("batchSize").and_then(whole_number) {
                Some(size) if (low..=high).contains(&size) => out.insert("batchSize".into(), json!(size)),
                _ => return Err(invalid(format!("the batch size of an action is a whole number from {low} to {high}"))),
            };
        }
    } else if !is_nothing(data.get("rowSet")) {
        return Err(invalid("a set of rows is of a row comparison: a row count counts its two tables whole"));
    }
    if truthy(data.get("isDisabled")) {
        out.insert("isDisabled".into(), json!(true));
    }
    Ok(out)
}

/// another resource named: by its id, with the name it had when it was named ({ id, name })
fn ref_check(reference: Option<&Value>, what: &str) -> Result<Option<Value>> {
    if !truthy(reference) {
        return Ok(None);
    }
    let reference = mapping(reference, what)?;
    if !truthy(reference.get("id")) {
        return Ok(None);
    }
    Ok(Some(json!({
        "id": id_check(reference.get("id"), &format!("the id of {what}"))?,
        "name": text(reference.get("name"), &format!("the name of {what}"), 400)?,
    })))
}

/// what every plan says beside its actions: the names of its two sides, its options, its scopes
fn plan_part_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    for side in SIDE_LIST {
        let said = mapping(data.get(side), &format!("the {side} of a plan"))?;
        let mut one = Map::new();
        one.insert("name".into(), json!(text(said.get("name"), &format!("the name of the {side} database"), 400)?));
        if truthy(said.get("note")) {
            one.insert("note".into(), json!(text(said.get("note"), "a note", TEXT_MAX)?));
        }
        out.insert(side.into(), Value::Object(one));
    }
    let mut option = Map::new();
    for (key, value) in mapping(data.get("option"), "the options of a plan")? {
        let Some((_, low, high)) = PLAN_OPTION_LIMIT.iter().find(|one| one.0 == key) else {
            let known: Vec<&str> = PLAN_OPTION_LIMIT.iter().map(|one| one.0).collect();
            return Err(invalid(format!("a plan has no option {key}: {}", known.join(", "))));
        };
        if is_unsaid(Some(value)) {
            continue;
        }
        match whole_number(value) {
            Some(number) if (*low..=*high).contains(&number) => option.insert(key.clone(), json!(number)),
            _ => return Err(invalid(format!("{key} is a whole number from {low} to {high}"))),
        };
    }
    if !option.is_empty() {
        out.insert("option".into(), Value::Object(option));
    }
    let mut scope = Map::new();
    for (side, said) in mapping(data.get("scope"), "the scopes of a plan")? {
        if !SIDE_LIST.contains(&side.as_str()) {
            return Err(invalid(format!("the scopes of a plan are of its source and of its target, not of {side}")));
        }
        let said = mapping(Some(said), &format!("the scopes of the {side}"))?;
        let mut named = Map::new();
        for kind in ["table", "choice"] {
            if let Some(reference) = ref_check(said.get(kind), &format!("the {kind} scope of the {side}"))? {
                named.insert(kind.into(), reference);
            }
        }
        if !named.is_empty() {
            scope.insert(side.clone(), Value::Object(named));
        }
    }
    if !scope.is_empty() {
        out.insert("scope".into(), Value::Object(scope));
    }
    Ok(out)
}

/// the keys of a plan in the order the format writes them: its scopes after its actions
fn plan_scope_last(mut out: Map<String, Value>) -> Map<String, Value> {
    if let Some(scope) = out.shift_remove("scope") {
        out.insert("scope".into(), scope);
    }
    out
}

fn plan_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let mut out = plan_part_check(data)?;
    let mut seen: Vec<String> = Vec::new();
    let mut action_list = Vec::new();
    for one in list(data.get("actionList"), "the actions of a plan")? {
        let Some(reference) = ref_check(Some(one), "an action of a plan")? else {
            return Err(invalid("an action of a plan is named by its id: { id, name }"));
        };
        let id = reference["id"].as_str().unwrap_or("").to_string();
        if seen.contains(&id) {
            let name = reference["name"].as_str().filter(|name| !name.is_empty()).unwrap_or(&id).to_string();
            return Err(invalid(format!("a plan names the action {name} twice")));
        }
        seen.push(id);
        action_list.push(reference);
    }
    out.insert("actionList".into(), Value::Array(action_list));
    Ok(plan_scope_last(out))
}

/// an action a versioned plan holds in a version: { id, name, description?, note?, ...an action }
pub fn inline_action_check(data: &Value) -> Result<Value> {
    let data = mapping(Some(data), "an action of a plan")?;
    let mut out = Map::new();
    out.insert("id".into(), json!(id_check(data.get("id"), "the id of an action of a plan")?));
    out.insert("name".into(), json!(strip(&text(data.get("name"), "the name of an action", 400)?)));
    for key in ["description", "note"] {
        if truthy(data.get(key)) {
            out.insert(key.into(), json!(text(data.get(key), &format!("the {key} of an action"), TEXT_MAX)?));
        }
    }
    out.extend(action_body_check(data)?);
    Ok(Value::Object(out))
}

/// a plan as a version of a versioned plan holds it
pub fn version_plan_check(data: Option<&Value>) -> Result<Value> {
    let data = mapping(data, "the plan of a version")?;
    let mut out = Map::new();
    out.insert("name".into(), json!(strip(&text(data.get("name"), "the name of a plan", 400)?)));
    for key in ["description", "note"] {
        if truthy(data.get(key)) {
            out.insert(key.into(), json!(text(data.get(key), &format!("the {key} of a plan"), TEXT_MAX)?));
        }
    }
    out.extend(plan_part_check(data)?);
    let mut seen: Vec<String> = Vec::new();
    let mut action_list = Vec::new();
    for one in list(data.get("actionList"), "the actions of a plan")? {
        let action = inline_action_check(one)?;
        let id = action["id"].as_str().unwrap_or("").to_string();
        if seen.contains(&id) {
            return Err(invalid(format!("a plan holds two actions of the id {id}")));
        }
        seen.push(id);
        action_list.push(action);
    }
    out.insert("actionList".into(), Value::Array(action_list));
    Ok(Value::Object(plan_scope_last(out)))
}

pub fn version_alias_check(value: Option<&Value>, what: &str) -> Result<String> {
    let alias = strip(&text(value, what, 400)?).to_string();
    if alias.chars().count() > VERSION_ALIAS_MAX {
        return Err(invalid(format!("{what} is at most {VERSION_ALIAS_MAX} characters")));
    }
    if alias == "head" {
        return Err(invalid("\"head\" names the latest version: it is no alias"));
    }
    Ok(alias)
}

/// a plan with its history: versionList, the first first, linear; every version but the last kept
/// as it is; an alias names one version alone
fn versioned_plan_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let said = list(data.get("versionList"), "the versions of a plan")?;
    if said.is_empty() {
        return Err(invalid("a versioned plan holds one version at least"));
    }
    let mut version_list = Vec::new();
    let mut alias_seen: Vec<(String, usize)> = Vec::new();
    for (index, one) in said.iter().enumerate() {
        let number = index + 1;
        let one = mapping(Some(one), &format!("version {number} of a plan"))?;
        let mut version = Map::new();
        if truthy(one.get("time")) {
            version.insert("time".into(), json!(text(one.get("time"), &format!("when version {number} was written"), 64)?));
        }
        let alias = version_alias_check(one.get("alias"), &format!("the alias of version {number}"))?;
        if !alias.is_empty() {
            if let Some((_, before)) = alias_seen.iter().find(|(seen, _)| *seen == alias) {
                return Err(invalid(format!("the alias \"{alias}\" names version {before} and version {number}: an alias names one version")));
            }
            alias_seen.push((alias.clone(), number));
            version.insert("alias".into(), json!(alias));
        }
        if truthy(one.get("note")) {
            version.insert("note".into(), json!(text(one.get("note"), &format!("the note of version {number}"), TEXT_MAX)?));
        }
        // the history is linear: only the last version is ever changed, the others are kept as they are
        if number < said.len() || truthy(one.get("isLocked")) {
            version.insert("isLocked".into(), json!(true));
        }
        version.insert("plan".into(), version_plan_check(one.get("plan"))?);
        version_list.push(Value::Object(version));
    }
    let mut out = Map::new();
    out.insert("versionList".into(), Value::Array(version_list));
    Ok(out)
}

fn choice_map_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    for side in SIDE_LIST {
        let said = mapping(data.get(side), &format!("the {side} option set of a mapping"))?;
        let mut one = Map::new();
        one.insert("choice".into(), json!(strip(&text(said.get("choice"), &format!("the name of the {side} option set"), 200)?)));
        for key in ["displayName", "table", "column"] {
            if truthy(said.get(key)) {
                one.insert(key.into(), json!(text(said.get(key), &format!("{key} of the {side} option set"), 400)?));
            }
        }
        let option_list = option_list_check(said.get("optionList"), &format!("the options of the {side} option set"))?;
        if option_list.as_array().is_some_and(|said| !said.is_empty()) {
            one.insert("optionList".into(), option_list);
        }
        out.insert(side.into(), Value::Object(one));
    }
    out.insert("optionList".into(), option_pair_list_check(data.get("optionList"))?);
    out.insert("onMissing".into(), json!(one_of(data.get("onMissing"), &ON_MISSING_LIST, "onMissing", "fail")?));
    Ok(out)
}

/// the keys every resource has: what two copies of one resource are not compared by, but its name and words
pub const ENVELOPE_KEY_LIST: [&str; 8] = ["format", "kind", "id", "name", "description", "note", "timeCreated", "timeUpdated"];

/// a group of a scope: { id, name, description? }; an item: { logical?, name?, groupList? }
fn scope_check(data: &Map<String, Value>) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    out.insert("type".into(), json!(one_of(data.get("type"), &SCOPE_TYPE_LIST, "what a scope is a set of", "table")?));
    let mut group_list = Vec::new();
    let mut seen: Vec<String> = Vec::new();
    for one in list(data.get("groupList"), "the groups of a scope")? {
        let one = mapping(Some(one), "a group of a scope")?;
        let gid = id_check(one.get("id"), "the id of a group")?;
        let name = strip(&text(one.get("name"), "the name of a group", 200)?).to_string();
        if seen.contains(&gid) {
            return Err(invalid(format!("a scope names its group {gid} twice")));
        }
        if name.is_empty() || name.to_lowercase() == "all" || name.contains([':', '{', '}', ',']) {
            return Err(invalid("the name of a group is its own in its scope, is never \"all\", and holds none of : { } ,"));
        }
        seen.push(gid.clone());
        let mut group = Map::new();
        group.insert("id".into(), json!(gid));
        group.insert("name".into(), json!(name));
        if truthy(one.get("description")) {
            group.insert("description".into(), json!(text(one.get("description"), "a description", TEXT_MAX)?));
        }
        group_list.push(Value::Object(group));
    }
    let mut item_list = Vec::new();
    for one in list(data.get("itemList"), "the items of a scope")? {
        let one = mapping(Some(one), "an item of a scope")?;
        let mut item = Map::new();
        for key in ["logical", "name"] {
            if truthy(one.get(key)) {
                item.insert(key.into(), json!(strip(&text(one.get(key), &format!("the {key} of an item of a scope"), 400)?)));
            }
        }
        if item.is_empty() {
            return Err(invalid("an item of a scope names a logical name, a display name, or both"));
        }
        let member: Vec<Value> = list(one.get("groupList"), "the groups of an item")?.iter().filter(|gid| gid.as_str().is_some_and(|gid| seen.iter().any(|one| one == gid))).cloned().collect();
        if !member.is_empty() {
            item.insert("groupList".into(), Value::Array(member));
        }
        item_list.push(Value::Object(item));
    }
    out.insert("itemList".into(), Value::Array(item_list));
    out.insert("groupList".into(), Value::Array(group_list));
    Ok(out)
}

/// a kind of the format, else refused in its words
pub fn kind_check(kind: Option<&Value>) -> Result<String> {
    match kind.and_then(Value::as_str) {
        Some(said) if KIND_LIST.contains(&said) => Ok(said.to_string()),
        _ => Err(invalid(format!("a resource of the input tool is one of {}, not {}", KIND_LIST.join(", "), kind.map(py_str).unwrap_or_else(|| "None".into())))),
    }
}

/// what a person calls a kind, as python's KIND_LABEL (capitalized; kind_label is it in lowercase)
pub fn kind_label_of(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN => "Migration check plan",
        KIND_PLAN => "Migration check plan (single)",
        KIND_ACTION => "Check action",
        KIND_SCOPE => "Scope",
        KIND_CHOICE_MAP => "Option set mapping",
        _ => "",
    }
}

/// what a person calls many of a kind (KIND_LABEL_MANY)
pub fn kind_label_many(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN => "Migration check plans",
        KIND_PLAN => "Migration check plans (single)",
        KIND_ACTION => "Check actions",
        KIND_SCOPE => "Scopes",
        KIND_CHOICE_MAP => "Option set mappings",
        _ => "",
    }
}

/// the conditions of a filter, its groups opened
pub fn filter_leaf_list(node: Option<&Value>) -> Vec<Value> {
    let Some(node) = node.filter(|one| truthy(Some(one))) else { return Vec::new() };
    if node.get("op").and_then(Value::as_str).is_some_and(|op| LOGIC_OP_LIST.contains(&op)) {
        return node.get("itemList").and_then(Value::as_array).into_iter().flatten().flat_map(|item| filter_leaf_list(Some(item))).collect();
    }
    vec![node.clone()]
}

/// the plan a version of a versioned plan holds (number: 1, 2, …; None: the latest)
pub fn version_plan_of(resource: &Value, number: Option<usize>) -> Value {
    let Some(version_list) = resource.get("versionList").and_then(Value::as_array).filter(|list| !list.is_empty()) else { return json!({}) };
    let version = match number {
        None => version_list.last(),
        Some(number) => version_list.get(number.saturating_sub(1)),
    };
    version.and_then(|one| one.get("plan")).filter(|plan| truthy(Some(plan))).cloned().unwrap_or_else(|| json!({}))
}

/// the name a resource is shown by: its own, else what its kind makes of what it holds
pub fn name_shown(resource: &Value) -> String {
    if let Some(name) = resource.get("name").filter(|one| truthy(Some(one))) {
        return text_of(name);
    }
    if resource.get("kind").and_then(Value::as_str) == Some(KIND_ACTION) {
        return action_name_default(resource);
    }
    String::new()
}

/// another resource named: (kind, id, the name it had, where it names it)
pub type Reference = (String, String, String, String);

fn name_text(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

fn scope_reference_list(holder: &Value, prefix: &str, out: &mut Vec<Reference>) {
    for (side, said) in holder.get("scope").and_then(Value::as_object).into_iter().flatten() {
        for (scope_type, reference) in said.as_object().into_iter().flatten() {
            out.push((KIND_SCOPE.into(), text_of(&reference["id"]), name_text(reference.get("name")), format!("{prefix}{side} {scope_type} scope")));
        }
    }
}

fn rule_map_reference_list(action: &Value, where_of: &dyn Fn(&Value) -> String, out: &mut Vec<Reference>) {
    for rule in action.get("columnList").and_then(Value::as_array).into_iter().flatten() {
        let map = &rule["choice"]["map"];
        if let Some(reference) = map.get("ref").filter(|one| truthy(Some(one))) {
            out.push((KIND_CHOICE_MAP.into(), text_of(reference), name_text(map.get("name")), where_of(rule)));
        }
    }
}

fn rule_column_of(rule: &Value) -> String {
    let source = name_text(rule.get("source"));
    if source.is_empty() { name_text(rule.get("target")) } else { source }
}

/// what the plan of a version names: its scopes, the option set mappings its actions go through
fn plan_body_reference_list(plan: &Value, prefix: &str) -> Vec<Reference> {
    let mut out = Vec::new();
    scope_reference_list(plan, prefix, &mut out);
    for action in plan.get("actionList").and_then(Value::as_array).into_iter().flatten() {
        let shown = action_name_default(action);
        let action_word = if shown.is_empty() { text_of(&action["id"]) } else { shown };
        rule_map_reference_list(action, &|rule| format!("{prefix}the rule of {} ({action_word})", rule_column_of(rule)), &mut out);
    }
    out
}

/// what a resource names of other resources. A versioned plan names what any of its versions names, each
/// once, as the latest version naming it says it
pub fn reference_list(resource: &Value) -> Vec<Reference> {
    let mut out = Vec::new();
    match resource.get("kind").and_then(Value::as_str).unwrap_or("") {
        KIND_VERSIONED_PLAN => {
            let version_list = resource.get("versionList").and_then(Value::as_array).cloned().unwrap_or_default();
            let mut seen: Vec<(String, String)> = Vec::new();
            for number in (1..=version_list.len()).rev() {
                let prefix = if number == version_list.len() { String::new() } else { format!("version {number}: ") };
                let plan = version_list[number - 1].get("plan").cloned().unwrap_or_else(|| json!({}));
                for one in plan_body_reference_list(&plan, &prefix) {
                    let key = (one.0.clone(), one.1.clone());
                    if !seen.contains(&key) {
                        seen.push(key);
                        out.push(one);
                    }
                }
            }
        }
        KIND_PLAN => {
            for one in resource.get("actionList").and_then(Value::as_array).into_iter().flatten() {
                out.push((KIND_ACTION.into(), text_of(&one["id"]), name_text(one.get("name")), "action".into()));
            }
            scope_reference_list(resource, "", &mut out);
        }
        KIND_ACTION => rule_map_reference_list(resource, &|rule| format!("the rule of {}", rule_column_of(rule)), &mut out),
        _ => {}
    }
    out
}

pub fn kind_label(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN => "migration check plan",
        KIND_PLAN => "migration check plan (single)",
        KIND_ACTION => "check action",
        KIND_SCOPE => "scope",
        KIND_CHOICE_MAP => "option set mapping",
        _ => "resource",
    }
}

/// A resource in its form: the keys every kind has, then those of its kind, with nothing a version
/// of the format does not say. Refused: no mapping, another format, a later number, a kind or a
/// value no list of the format holds. kind: the kind it must be ("" : any)
pub fn resource_check(data: &Value, kind: &str) -> Result<Value> {
    let Some(data) = data.as_object() else {
        return Err(invalid("a resource is a mapping: { format, kind, id, name, ... }"));
    };
    let said_format = data.get("format").filter(|one| truthy(Some(one)));
    let number = match said_format {
        None => Some(FORMAT_NUMBER),
        Some(said) => format_number_of(Some(said), FORMAT_PREFIX),
    };
    let Some(number) = number else {
        return Err(invalid(format!("a resource of the input tool says its format ({FORMAT}), not {}", said_format.map(py_str).unwrap_or_default())));
    };
    if number > FORMAT_NUMBER {
        return Err(invalid(format!(
            "written in the format {}, which this version of the tool does not read yet (it reads up to {FORMAT}): update the tool",
            said_format.map(py_str).unwrap_or_default()
        )));
    }
    let said_kind = match data.get("kind").filter(|one| truthy(Some(one))) {
        Some(said) if !said.is_string() => return Err(invalid(format!("a resource of the input tool is one of {}, not {}", KIND_LIST.join(", "), py_str(said)))),
        Some(said) => text_of(said),
        None => kind.to_string(),
    };
    if !KIND_LIST.contains(&said_kind.as_str()) {
        return Err(invalid(format!("a resource of the input tool is one of {}, not {}", KIND_LIST.join(", "), said_kind)));
    }
    if !kind.is_empty() && said_kind != kind {
        return Err(invalid(format!("a {} is expected here, not a {}", kind_label(kind), kind_label(&said_kind))));
    }
    let mut out = Map::new();
    out.insert("format".into(), json!(FORMAT));
    out.insert("kind".into(), json!(said_kind));
    out.insert("id".into(), json!(id_check(data.get("id"), "the id of a resource")?));
    out.insert("name".into(), json!(strip(&text(data.get("name"), "the name of a resource", 400)?)));
    for key in ["description", "note"] {
        if truthy(data.get(key)) {
            out.insert(key.into(), json!(text(data.get(key), &format!("the {key} of a resource"), TEXT_MAX)?));
        }
    }
    for key in ["timeCreated", "timeUpdated"] {
        if truthy(data.get(key)) {
            out.insert(key.into(), json!(text(data.get(key), key, 64)?));
        }
    }
    let body = match said_kind.as_str() {
        KIND_ACTION => action_body_check(data)?,
        KIND_PLAN => plan_check(data)?,
        KIND_CHOICE_MAP => choice_map_check(data)?,
        KIND_VERSIONED_PLAN => versioned_plan_check(data)?,
        // a scope narrows what a form offers while a plan is written: nothing of it runs, and the input
        // tool reads it whole
        _ => scope_check(data)?,
    };
    out.extend(body);
    if said_kind == KIND_VERSIONED_PLAN {
        // what the plan is called and said to be now is what its latest version says
        let latest = out["versionList"].as_array().and_then(|said| said.last()).map(|version| version["plan"].clone()).unwrap_or(Value::Null);
        if let Some(name) = latest.get("name").and_then(Value::as_str).filter(|name| !name.is_empty()) {
            out.insert("name".into(), json!(name));
        }
        for key in ["description", "note"] {
            match latest.get(key).filter(|one| truthy(Some(one))) {
                Some(said) => out.insert(key.into(), said.clone()),
                None => out.shift_remove(key),
            };
        }
        // the keys every resource has in their order, then its history
        let mut ordered = Map::new();
        for key in ENVELOPE_KEY_LIST.iter().chain(["versionList"].iter()) {
            if let Some(value) = out.get(*key) {
                ordered.insert((*key).into(), value.clone());
            }
        }
        out = ordered;
    }
    Ok(Value::Object(out))
}

/// the keys of a resource as it was written that this version of the format does not say: left out
/// when it is read, and said (a file of a later tool, or a slip of the hand)
pub fn resource_unknown_key_list(data: &Value) -> Vec<String> {
    let Some(map) = data.as_object() else { return Vec::new() };
    let key_list: &[&str] = match map.get("kind").and_then(Value::as_str).unwrap_or("") {
        // outputFolder: of a plan file alone, read by the Migration check execution tool (plan.rs PlanFile)
        KIND_VERSIONED_PLAN => &["versionList", "outputFolder", "actionOutputFolder"],
        KIND_PLAN => &["source", "target", "option", "actionList", "scope"],
        KIND_ACTION => &["check", "source", "target", "rowSet", "filter", "targetFilter", "identify", "columnList", "batchSize", "isDisabled"],
        KIND_SCOPE => &["type", "itemList", "groupList"],
        KIND_CHOICE_MAP => &["source", "target", "optionList", "onMissing"],
        _ => return Vec::new(),
    };
    let mut out: Vec<String> = map.iter().filter(|(key, value)| !ENVELOPE_KEY_LIST.contains(&key.as_str()) && !key_list.contains(&key.as_str()) && truthy(Some(value))).map(|(key, _)| key.clone()).collect();
    out.sort();
    out
}

/// the name an action shows while it has none: its two tables
pub fn action_name_default(action: &Value) -> String {
    let side_name = |side: &str| -> String {
        let table = &action[side]["table"];
        let name = table.get("name").and_then(Value::as_str).filter(|name| !name.is_empty());
        name.or_else(|| table.get("logical").and_then(Value::as_str)).unwrap_or("").to_string()
    };
    let (source, target) = (side_name("source"), side_name("target"));
    if source.is_empty() && target.is_empty() { String::new() } else { format!("{source} → {target}") }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn action() -> Value {
        json!({
            "format": "dmt.check-input/1", "kind": "action", "id": "a1", "name": " Members ",
            "source": { "table": { "logical": "new_member", "name": "会員", "columnList": [{ "logical": "new_name", "type": "String" }] } },
            "target": { "table": { "logical": "new_member", "columnList": [{ "logical": "new_name" }] } },
            "columnList": [{ "source": "new_name", "target": "new_name" }],
            "somethingNew": 1,
        })
    }

    #[test]
    fn a_resource_is_put_in_its_form() {
        let out = resource_check(&action(), "").unwrap();
        assert_eq!(out["name"], "Members");
        assert_eq!(out["check"], "row-compare");
        assert_eq!(out["identify"], json!({ "by": "guid" }));
        assert_eq!(out["columnList"][0]["compare"], "same");
        assert!(out.get("somethingNew").is_none());
        assert_eq!(resource_unknown_key_list(&action()), vec!["somethingNew"]);
        // in its form already, it stays as it is
        assert_eq!(resource_check(&out, "action").unwrap(), out);
    }

    #[test]
    fn what_no_list_holds_is_refused() {
        let mut one = action();
        one["columnList"][0]["compare"] = json!("roughly");
        assert!(resource_check(&one, "").is_err());
        let mut one = action();
        one["format"] = json!("dmt.check-input/2");
        assert!(resource_check(&one, "").unwrap_err().message.contains("update the tool"));
        let mut one = action();
        one["format"] = json!("something/1");
        assert!(resource_check(&one, "").is_err());
        let mut one = action();
        one["filter"] = json!({ "op": "not", "itemList": [{ "column": "a", "op": "eq", "value": 1 }, { "column": "b", "op": "eq", "value": 1 }] });
        assert!(resource_check(&one, "").is_err());
        assert!(resource_check(&action(), "plan").is_err());
        let mut one = action();
        one["check"] = json!("row-count");
        one["rowSet"] = json!({ "idList": ["3F2A0000-0000-0000-0000-000000000001"] });
        assert!(resource_check(&one, "").is_err());
    }

    #[test]
    fn a_versioned_plan_keeps_every_version_but_the_last() {
        let plan = json!({
            "kind": "versioned-plan", "id": "p1", "name": "old name",
            "versionList": [
                { "alias": "first", "plan": { "name": "A", "source": { "name": "Legacy" }, "target": { "name": "Cloud" }, "actionList": [] } },
                { "plan": { "name": "B", "description": "now", "option": { "batchSize": 100 },
                    "actionList": [{ "id": "x1", "name": "", "check": "row-count", "source": {}, "target": {} }] } },
            ],
        });
        let out = resource_check(&plan, "").unwrap();
        assert_eq!(out["name"], "B");
        assert_eq!(out["description"], "now");
        assert_eq!(out["versionList"][0]["isLocked"], true);
        assert!(out["versionList"][1].get("isLocked").is_none());
        assert_eq!(out["versionList"][1]["plan"]["actionList"][0]["check"], "row-count");
        let mut twice = plan.clone();
        twice["versionList"][1]["alias"] = json!("first");
        assert!(resource_check(&twice, "").is_err());
    }

    #[test]
    fn yaml_is_read_with_its_keys_as_texts() {
        let value = yaml_read("op: upn\ndomainMap:\n  CORP: example.com\n  1: one\n").unwrap();
        assert_eq!(value["domainMap"]["1"], "one");
    }
}
