//! The rules of a row-compare action (doc/chk_impl_action.md#column-rules), as the Migration check writes and
//! compiles them (`dmt/check/check_rule.py`): how a source row finds its row in the target (identify), and how
//! each column of the pair is judged the same (a column rule). rule_compile turns one into what a batch runs,
//! every name resolved against the tables as read, every way of comparing a pipeline: the spec rust-common/check
//! runs (spec.rs reads it).
//!
//! ```text
//! identify   { by: guid } | { by: key, columnList: [{ source, target, stepList? }] } | { by: expression, expression }
//! rule       { source?, target?, compare: same | pipeline | lookup | choice | ignore, stepList?, targetStepList?,
//!              test?, as?, match?, lookup?, choice?, reason?, note? }
//! ```
//!
//! The Migration check execution tool compiles the rules of its input format by rust-common/check
//! `compile.rs`; the two say the same of a rule, held to python by their tests each.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::pipeline::{AS_LIST, MATCH_WHAT, PipelineHost, TEST_LIST, pipeline_compile};
use dmt_core::plan::choice::{ON_MISSING_LIST, python_equal};
use dmt_core::plan::table::python_list;
use dmt_core::schema::{SYSTEM_COLUMN_REASON, column_unreadable_reason, is_lookup_type};
use dmt_etl::compare::{type_class_of, type_compatible};
use dmt_etl::op::{step_check, step_check_comparison, step_list_is_abandoned, step_list_text, step_type_class_after, step_type_problem};
use dmt_logic as logic;

pub const COMPARE_LIST: [&str; 5] = ["same", "pipeline", "lookup", "choice", "ignore"];
pub const IDENTIFY_BY_LIST: [&str; 3] = ["guid", "key", "expression"];
pub const LOOKUP_BY_LIST: [&str; 3] = ["id", "name", "record"];
pub const CHOICE_BY_LIST: [&str; 3] = ["value", "label", "map"];
const CHOICE_MAP_FROM_LIST: [&str; 3] = ["mig-plan", "plan", "inline"];
/// the operators that only describe a step: never run, never checked
const OP_DESCRIPTIVE: [&str; 1] = ["text"];
pub const IDENTIFY_EXPRESSION_EMPTY: &str = "rows found by an expression name at least one pair of columns";
const TABLE_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];

fn logic_problem_first(node: &Value, what: &str) -> Option<String> {
    logic::check(node, &mut |_| Vec::new(), what).into_iter().find(|one| one.level == "error").map(|one| one.message)
}

fn step_list_check(step_list: &[Value]) -> Result<()> {
    for step in step_list {
        if let Some(problem) = step_check(step) {
            return Err(invalid(problem));
        }
    }
    Ok(())
}

// ---------- rules as they are written

/// a rule as it may be written: refused otherwise
pub fn rule_check(rule: &Value) -> Result<Value> {
    if !rule.is_object() {
        return Err(invalid("a column rule is { source?, target?, compare, ... }"));
    }
    let compare = Some(text_at(rule, "compare")).filter(|one| !one.is_empty()).unwrap_or("same");
    if !COMPARE_LIST.contains(&compare) {
        return Err(invalid(format!("a column is compared one of these ways: {}", COMPARE_LIST.join(", "))));
    }
    if !truthy(rule.get("source")) && !truthy(rule.get("target")) {
        return Err(invalid("a column rule names a source column, a target column, or both"));
    }
    let mut out = Map::new();
    out.insert("compare".into(), json!(compare));
    for key in ["source", "target", "reason", "note"] {
        if let Some(value) = rule.get(key).filter(|one| truthy(Some(one))) {
            out.insert(key.into(), json!(text_of(value)));
        }
    }
    if compare == "pipeline" {
        out.extend(pipeline_check(rule)?);
    }
    if compare == "lookup" {
        let lookup = rule.get("lookup").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let by_said = lookup.get("by").cloned().unwrap_or(json!("id"));
        if !by_said.as_str().is_some_and(|by| LOOKUP_BY_LIST.contains(&by)) {
            return Err(invalid(format!("a lookup is compared by one of {}", python_list(&LOOKUP_BY_LIST))));
        }
        let by = Some(text_at(&lookup, "by")).filter(|one| !one.is_empty()).unwrap_or("id");
        let mut said = Map::new();
        said.insert("by".into(), json!(by));
        if truthy(lookup.get("isNameChecked")) && by == "id" {
            said.insert("isNameChecked".into(), json!(true));
        }
        if by == "record" {
            said.extend(lookup_record_check(&lookup)?);
        }
        out.insert("lookup".into(), Value::Object(said));
    }
    if compare == "choice" {
        let choice = rule.get("choice").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let by = Some(text_at(&choice, "by")).filter(|one| !one.is_empty()).unwrap_or("value");
        if !CHOICE_BY_LIST.contains(&by) {
            return Err(invalid(format!("an option set column is compared by one of {}", python_list(&CHOICE_BY_LIST))));
        }
        let mut said = Map::new();
        said.insert("by".into(), json!(by));
        if by == "map" {
            said.insert("map".into(), choice_map_ref_check(choice.get("map").unwrap_or(&Value::Null))?);
        }
        out.insert("choice".into(), Value::Object(said));
    }
    Ok(Value::Object(out))
}

/// what one comparison of a column compared through steps says beside its columns: its steps, its test, how its values
/// are read
fn comparison_check(said: &Value) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    for key in ["stepList", "targetStepList"] {
        let step_list = match said.get(key) {
            None | Some(Value::Null) => Vec::new(),
            Some(Value::Array(list)) => list.clone(),
            Some(one) if !truthy(Some(one)) => Vec::new(),
            Some(_) => return Err(invalid(format!("{key} is a list of steps"))),
        };
        if let Some(problem) = step_list.iter().find_map(step_check_comparison) {
            return Err(invalid(problem));
        }
        if !step_list.is_empty() {
            out.insert(key.into(), json!(step_list));
        }
    }
    for (key, allowed, what) in [("test", &TEST_LIST[..], "held together by"), ("as", &AS_LIST[..], "read as")] {
        let Some(one) = said.get(key).filter(|one| truthy(Some(one))) else { continue };
        if !one.as_str().is_some_and(|one| allowed.contains(&one)) {
            return Err(invalid(format!("two values are {what} one of {}", python_list(allowed))));
        }
        if one != "same" {
            out.insert(key.into(), one.clone());
        }
    }
    Ok(out)
}

/// what a rule compared through steps says, as it may be written: one comparison, or with match several joined
fn pipeline_check(rule: &Value) -> Result<Map<String, Value>> {
    let tree = rule.get("match").cloned().unwrap_or(Value::Null);
    if logic::is_empty(&tree) {
        return comparison_check(rule);
    }
    if let Some(problem) = logic_problem_first(&tree, MATCH_WHAT) {
        return Err(invalid(problem));
    }
    let mut failed: Option<dmt_base::error::Error> = None;
    let made = logic::map(&tree, &mut |leaf| {
        if !truthy(leaf.get("target")) {
            failed.get_or_insert_with(|| invalid("a comparison names the column of the target it holds its value against"));
            return leaf.clone();
        }
        let mut out = Map::new();
        for key in ["source", "target"] {
            if let Some(one) = leaf.get(key).filter(|one| truthy(Some(one))) {
                out.insert(key.into(), json!(text_of(one)));
            }
        }
        match comparison_check(leaf) {
            Ok(more) => out.extend(more),
            Err(error) => {
                failed.get_or_insert(error);
            }
        }
        Value::Object(out)
    });
    match failed {
        Some(error) => Err(error),
        None => Ok(Map::from_iter([("match".to_string(), made)])),
    }
}

/// what a lookup compared by the records it refers to says: the tables (for a lookup of several) and the
/// expression of pairs of their columns
pub fn lookup_record_check(lookup: &Value) -> Result<Map<String, Value>> {
    let mut out = Map::new();
    let table = lookup.get("table").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    if !table.is_object() {
        return Err(invalid("the tables of the records a lookup refers to are { source?, target? }"));
    }
    if truthy(table.get("source")) || truthy(table.get("target")) {
        let said: Map<String, Value> = ["source", "target"].iter().filter(|side| truthy(table.get(**side))).map(|side| (side.to_string(), json!(text_of(&table[*side])))).collect();
        out.insert("table".into(), Value::Object(said));
    }
    let match_said = lookup.get("match").cloned().unwrap_or(Value::Null);
    if let Some(problem) = logic_problem_first(&match_said, "the columns of the records referred to") {
        return Err(invalid(problem));
    }
    let made = if logic::is_empty(&match_said) {
        json!({ "op": "and", "itemList": [] })
    } else {
        logic::map(&match_said, &mut |leaf| json!({ "source": leaf.get("source").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), "target": leaf.get("target").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default() }))
    };
    out.insert("match".into(), made);
    Ok(out)
}

pub fn choice_map_ref_check(reference: &Value) -> Result<Value> {
    let from = text_at(reference, "from");
    if !reference.is_object() || !CHOICE_MAP_FROM_LIST.contains(&from) {
        return Err(invalid("an option set map is named {'from': 'mig-plan | plan | inline'}: one of a migration plan given to the plan (param, key), one of the plan (key), or its own (optionList)"));
    }
    if from == "mig-plan" {
        if !truthy(reference.get("param")) || !truthy(reference.get("key")) {
            return Err(invalid("an option set mapping of a migration plan names the parameter of the migration plan and the key of the mapping"));
        }
        return Ok(json!({ "from": "mig-plan", "param": text_of(&reference["param"]), "key": text_of(&reference["key"]) }));
    }
    if from == "plan" {
        if !truthy(reference.get("key")) {
            return Err(invalid("an option set map of the plan names its key"));
        }
        return Ok(json!({ "from": "plan", "key": text_of(&reference["key"]) }));
    }
    let on_missing = reference.get("onMissing").cloned().unwrap_or(json!("fail"));
    if !on_missing.as_str().is_some_and(|one| ON_MISSING_LIST.contains(&one)) {
        return Err(invalid(format!("onMissing is one of {}", python_list(&ON_MISSING_LIST))));
    }
    let option_list: Vec<Value> = list_at(reference, "optionList").iter().map(|pair| json!({ "source": pair.get("source"), "target": pair.get("target") })).collect();
    Ok(json!({ "from": "inline", "optionList": option_list, "onMissing": Some(text_at(reference, "onMissing")).filter(|one| !one.is_empty()).unwrap_or("fail") }))
}

/// a pair of columns a row is found by (a column of a key, a leaf of an expression): { source, target, stepList? }
fn identify_pair_check(one: &Value, what: &str) -> Result<Value> {
    if !one.is_object() || !truthy(one.get("source")) || !truthy(one.get("target")) {
        return Err(invalid(format!("{what} names a source column and a target column")));
    }
    step_list_check(list_at(one, "stepList"))?;
    let mut out = Map::new();
    out.insert("source".into(), json!(text_of(&one["source"])));
    out.insert("target".into(), json!(text_of(&one["target"])));
    if truthy(one.get("stepList")) {
        out.insert("stepList".into(), one["stepList"].clone());
    }
    Ok(Value::Object(out))
}

/// how a row of the source finds its row of the target, as it may be written: refused otherwise
pub fn identify_check(identify: &Value) -> Result<Value> {
    let by = Some(text_at(identify, "by")).filter(|one| !one.is_empty()).unwrap_or("guid");
    if !IDENTIFY_BY_LIST.contains(&by) {
        return Err(invalid(format!("the row of the target is found by one of {}", python_list(&IDENTIFY_BY_LIST))));
    }
    if by == "guid" {
        return Ok(json!({ "by": "guid" }));
    }
    if by == "expression" {
        let expression = identify.get("expression").cloned().unwrap_or(Value::Null);
        if let Some(problem) = logic_problem_first(&expression, "the expression a row is found by") {
            return Err(invalid(problem));
        }
        if logic::leaf_list(&expression).is_empty() {
            return Err(invalid(IDENTIFY_EXPRESSION_EMPTY));
        }
        let mut failed: Option<dmt_base::error::Error> = None;
        let made = logic::map(&expression, &mut |leaf| match identify_pair_check(leaf, "a pair of columns of the expression") {
            Ok(one) => one,
            Err(error) => {
                failed.get_or_insert(error);
                leaf.clone()
            }
        });
        if let Some(error) = failed {
            return Err(error);
        }
        return Ok(json!({ "by": "expression", "expression": made }));
    }
    let column_list = list_at(identify, "columnList").iter().map(|one| identify_pair_check(one, "a column of the key")).collect::<Result<Vec<_>>>()?;
    if column_list.is_empty() {
        return Err(invalid("rows found by a key name the columns of the key"));
    }
    Ok(json!({ "by": "key", "columnList": column_list }))
}

/// the pairs of columns a way of finding a row names: the columns of its key, the leaves of its expression
pub fn identify_pair_list(identify: &Value) -> Vec<Value> {
    match text_at(identify, "by") {
        "key" => list_at(identify, "columnList").to_vec(),
        "expression" => logic::leaf_list(identify.get("expression").unwrap_or(&Value::Null)).into_iter().cloned().collect(),
        _ => Vec::new(),
    }
}

// ---------- rules taken from a table map

/// The rules a table map of a migration plan means (its view by the logical names of its tables): what the
/// migration writes into a column is what the check expects to find there. Answers the rules and what was
/// left out, in words
pub fn rule_list_of_table_map(table_map: &Value, source_table: &Value, target_table: &Value, table_map_by_target: &Map<String, Value>, schema_param: &str) -> (Vec<Value>, Vec<String>) {
    let target_by: Map<String, Value> = list_at(target_table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
    let mut rule_list = Vec::new();
    let mut note_list = Vec::new();
    for entry in list_at(table_map, "columnList") {
        let process = Some(text_at(entry, "process")).filter(|one| !one.is_empty()).unwrap_or("undecided");
        let source = entry.get("source").filter(|one| truthy(Some(one))).cloned();
        let target = entry.get("target").filter(|one| truthy(Some(one))).cloned();
        if process == "skip" || process == "undecided" {
            if let Some(source) = &source {
                let reason = entry.get("reason").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(if process == "skip" { "not migrated" } else { "undecided in the migration plan" }));
                rule_list.push(json!({ "source": source, "compare": "ignore", "reason": reason }));
            }
            continue;
        }
        let is_primary = |side: &Option<Value>, table: &Value| side.as_ref().is_some_and(|one| text_of(one) == text_at(table, "primaryId") && table.get("primaryId").is_some_and(|id| !id.is_null()));
        if is_primary(&source, source_table) || is_primary(&target, target_table) {
            continue;
        }
        let source_value = entry.get("source").cloned().unwrap_or(Value::Null);
        let target_value = entry.get("target").cloned().unwrap_or(Value::Null);
        if process == "const" {
            rule_list.push(json!({ "target": target_value, "compare": "pipeline", "stepList": [{ "op": "const", "value": entry.get("value") }] }));
            continue;
        }
        if process == "choice" {
            let reference = if truthy(entry.get("choiceMap")) {
                Some(json!({ "from": "mig-plan", "param": schema_param, "key": entry["choiceMap"] }))
            } else if entry.get("choiceMapInline").is_some_and(|one| !one.is_null()) {
                let inline = &entry["choiceMapInline"];
                let on_missing = [entry.get("onMissing"), inline.get("onMissing")].into_iter().flatten().find(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail"));
                Some(json!({ "from": "inline", "optionList": list_at(inline, "optionList"), "onMissing": on_missing }))
            } else {
                None
            };
            let choice = match reference {
                Some(reference) => json!({ "by": "map", "map": reference }),
                None => json!({ "by": "value" }),
            };
            rule_list.push(json!({ "source": source_value, "target": target_value, "compare": "choice", "choice": choice }));
            continue;
        }
        let step_list: Vec<Value> = list_at(entry, "stepList").iter().filter(|step| !OP_DESCRIPTIVE.contains(&text_at(step, "op"))).cloned().collect();
        let described = list_at(entry, "stepList").iter().filter(|step| OP_DESCRIPTIVE.contains(&text_at(step, "op"))).count();
        if described > 0 {
            let name = source.as_ref().or(target.as_ref()).map(text_of).unwrap_or_else(|| "None".into());
            note_list.push(format!("{name}: {described} steps only described in the migration plan are not checked"));
        }
        let tcol = target_by.get(&target.as_ref().map(text_of).unwrap_or_default());
        if !step_list.is_empty() {
            rule_list.push(json!({ "source": source_value, "target": target_value, "compare": "pipeline", "stepList": step_list }));
        } else if let Some(tcol) = tcol.filter(|tcol| is_lookup_type(text_at(tcol, "type"))) {
            let referred = list_at(tcol, "targetList").iter().map(text_of).find(|logical| table_map_by_target.contains_key(logical));
            let is_by_key = referred.as_ref().is_some_and(|referred| Some(text_at(&table_map_by_target[referred], "match")).filter(|one| !one.is_empty()).unwrap_or("guid") == "key");
            let mut rule = Map::new();
            rule.insert("source".into(), source_value.clone());
            rule.insert("target".into(), target_value.clone());
            rule.insert("compare".into(), json!("lookup"));
            rule.insert("lookup".into(), json!({ "by": if is_by_key { "name" } else { "id" } }));
            if is_by_key {
                rule.insert("note".into(), json!(format!("{} is found by key in the migration: its ids differ, the names are compared", referred.unwrap_or_default())));
            }
            rule_list.push(Value::Object(rule));
        } else {
            rule_list.push(json!({ "source": source_value, "target": target_value, "compare": "same" }));
        }
    }
    (rule_list, note_list)
}

pub fn identify_of_table_map(table_map: &Value) -> Result<Value> {
    match Some(text_at(table_map, "match")).filter(|one| !one.is_empty()).unwrap_or("guid") {
        "guid" => Ok(json!({ "by": "guid" })),
        "key" => Ok(json!({ "by": "key", "columnList": list_at(table_map, "matchColumnList").iter().map(|one| {
            let mut pair = Map::new();
            pair.insert("source".into(), one.get("source").cloned().unwrap_or(Value::Null));
            pair.insert("target".into(), one.get("target").cloned().unwrap_or(Value::Null));
            if truthy(one.get("stepList")) {
                pair.insert("stepList".into(), one["stepList"].clone());
            }
            Value::Object(pair)
        }).collect::<Vec<_>>() })),
        _ => Err(invalid("the rows of an N:N relationship (an intersect table) are not checked yet")),
    }
}

/// the columns left out when the columns of two tables are matched, unless a person says otherwise: who made
/// and changed a row, and when (dmt/suggest EXCLUDE_DEFAULT)
pub const EXCLUDE_DEFAULT: [&str; 4] = ["createdby", "createdon", "modifiedby", "modifiedon"];

/// the columns the platform writes itself, beyond those a person leaves out, with why
pub fn column_platform_reason(logical: &str) -> Option<&'static str> {
    if EXCLUDE_DEFAULT.contains(&logical) {
        return None;
    }
    SYSTEM_COLUMN_REASON.iter().find(|(one, _)| *one == logical).map(|(_, reason)| *reason)
}

// ---------- compiling

/// what a resolver gives the rules it compiles: where the problems go, the maps and tables they may name
pub trait RuleHost {
    /// a problem of the plan: { level, where (the column), message }
    fn problem_add(&mut self, level: &str, column: &str, message: &str);
    /// a dependency not as expected: an abnormality, and what needs it is left out. detail: side, column,
    /// use, param, choice, choiceMap, table, isIgnored, isReferred
    fn missing_add(&mut self, kind: &str, at: &str, message: &str, detail: Map<String, Value>);
    /// an option set map by how a rule names it: (the map, "") or (None, why not)
    fn choice_map_get(&mut self, reference: &Value) -> (Option<Value>, String);
    /// another table of a side, as read (the table a lookup refers to)
    fn table_get(&mut self, side: &str, logical: &str) -> Option<Value>;
    /// what a missing dependency leaves out from now on: the action, or a rule
    fn effect_set(&mut self, _effect: &str) {}
    /// how many abnormalities were met so far
    fn abnormal_count(&self) -> usize {
        0
    }
    /// the last abnormality met since so many were, when one was
    fn abnormal_last_since(&self, _before: usize) -> Option<Value> {
        None
    }
}

/// what a rule is compiled against: the two tables as read and their option sets
pub struct RuleContext<'a> {
    pub source_table: &'a Value,
    pub target_table: &'a Value,
    source_column_by: Map<String, Value>,
    target_column_by: Map<String, Value>,
    pub source_choice_by: &'a Map<String, Value>,
    pub target_choice_by: &'a Map<String, Value>,
    pub host: &'a mut dyn RuleHost,
}

fn detail(pair_list: Vec<(&str, Value)>) -> Map<String, Value> {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

/// what a rule compared through steps is compiled against (dmt_check::pipeline): the tables and the option sets of the
/// rule, its problems said at its column
struct RulePipeline<'a, 'b> {
    context: &'a mut RuleContext<'b>,
    at: &'a str,
}

impl PipelineHost for RulePipeline<'_, '_> {
    fn column_get(&self, side: &str, logical: &str) -> Option<Value> {
        if side == "source" { &self.context.source_column_by } else { &self.context.target_column_by }.get(logical).cloned()
    }

    fn table_get(&mut self, side: &str, logical: &str) -> Option<Value> {
        self.context.host.table_get(side, logical)
    }

    fn choice_get(&self, side: &str, name: &str) -> Option<Value> {
        if side == "source" { self.context.source_choice_by } else { self.context.target_choice_by }.get(name).cloned()
    }

    fn problem_add(&mut self, level: &str, message: String) {
        self.context.host.problem_add(level, self.at, &message);
    }

    fn missing_add(&mut self, kind: &str, message: String, said: Vec<(&str, Value)>) {
        self.context.host.missing_add(kind, self.at, &message, detail(said));
    }
}

impl<'a> RuleContext<'a> {
    pub fn new(source_table: &'a Value, target_table: &'a Value, source_choice_by: &'a Map<String, Value>, target_choice_by: &'a Map<String, Value>, host: &'a mut dyn RuleHost) -> RuleContext<'a> {
        let column_by = |table: &Value| list_at(table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
        RuleContext { source_table, target_table, source_column_by: column_by(source_table), target_column_by: column_by(target_table), source_choice_by, target_choice_by, host }
    }

    pub fn host_effect_set(&mut self, effect: &str) {
        self.host.effect_set(effect);
    }

    pub fn host_abnormal_count(&self) -> usize {
        self.host.abnormal_count()
    }

    pub fn host_abnormal_since(&self, before: usize) -> Option<Value> {
        self.host.abnormal_last_since(before)
    }

    fn step_list_compile(&mut self, step_list: &[Value], column_type: &str, at: &str) -> Vec<Value> {
        let mut out = Vec::new();
        let mut type_class = type_class_of(column_type).to_string();
        for step in step_list {
            if OP_DESCRIPTIVE.contains(&text_at(step, "op")) {
                let said = [step.get("description"), step.get("name"), step.get("op")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "None".into());
                self.host.problem_add("note", at, &format!("described, not checked: {said}"));
                continue;
            }
            if let Some(problem) = step_check(step) {
                self.host.problem_add("error", at, &problem);
            }
            if let Some(warning) = step_type_problem(step, &type_class) {
                self.host.problem_add("warning", at, &warning);
            }
            type_class = step_type_class_after(step, &type_class).to_string();
            out.push(step.clone());
        }
        out
    }

    /// a rule as a batch runs it: { id, source, target, sourceName, targetName, sourceType, targetType, compare,
    /// judge, stepList, targetStepList, kind, isSourceLookup, isTargetLookup, reason?, note?, lookup?, choice?,
    /// label }. None when it cannot be compiled (the problem is said)
    pub fn rule_compile(&mut self, rule: &Value, index: usize) -> Option<Value> {
        let compare = Some(text_at(rule, "compare")).filter(|one| !one.is_empty()).unwrap_or("same").to_string();
        let source = rule.get("source").filter(|one| truthy(Some(one))).map(text_of);
        let target = rule.get("target").filter(|one| truthy(Some(one))).map(text_of);
        let at = source.clone().or_else(|| target.clone()).unwrap_or_else(|| "None".into());
        let scol = source.as_ref().and_then(|one| self.source_column_by.get(one)).cloned();
        let tcol = target.as_ref().and_then(|one| self.target_column_by.get(one)).cloned();
        let type_of = |column: &Option<Value>| column.as_ref().map(|one| text_at(one, "type").to_string()).unwrap_or_default();
        let name_or = |column: &Option<Value>, logical: &Option<String>| column.as_ref().and_then(|one| one.get("name")).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(logical));
        let mut out = Map::new();
        out.insert("id".into(), json!(format!("c{index}")));
        out.insert("source".into(), rule.get("source").cloned().unwrap_or(Value::Null));
        out.insert("target".into(), rule.get("target").cloned().unwrap_or(Value::Null));
        out.insert("sourceName".into(), name_or(&scol, &source));
        out.insert("targetName".into(), name_or(&tcol, &target));
        out.insert("sourceType".into(), scol.as_ref().map(|one| one.get("type").cloned().unwrap_or(Value::Null)).unwrap_or(Value::Null));
        out.insert("targetType".into(), tcol.as_ref().map(|one| one.get("type").cloned().unwrap_or(Value::Null)).unwrap_or(Value::Null));
        out.insert("compare".into(), json!(compare));
        out.insert("judge".into(), json!("equal"));
        out.insert("stepList".into(), json!([]));
        out.insert("targetStepList".into(), json!([]));
        out.insert("kind".into(), tcol.as_ref().and_then(|one| one.get("type")).filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")));
        out.insert("isSourceLookup".into(), json!(is_lookup_type(&type_of(&scol))));
        out.insert("isTargetLookup".into(), json!(is_lookup_type(&type_of(&tcol))));
        for key in ["reason", "note"] {
            if let Some(value) = rule.get(key).filter(|one| truthy(Some(one))) {
                out.insert(key.into(), value.clone());
            }
        }
        if let Some(source) = &source {
            if scol.is_none() {
                self.host.missing_add("column-missing", &at, &format!("the source table has no column {source}"), detail(vec![("side", json!("source")), ("column", json!(source)), ("isIgnored", json!(compare == "ignore"))]));
                if compare != "ignore" {
                    return None;
                }
            }
        }
        let with = |mut out: Map<String, Value>, pair_list: Vec<(&str, Value)>| {
            for (key, value) in pair_list {
                out.insert(key.into(), value);
            }
            Some(Value::Object(out))
        };
        if compare == "ignore" {
            let label = format!("not compared{}", rule.get("reason").filter(|one| truthy(Some(one))).map(|reason| format!(": {}", text_of(reason))).unwrap_or_default());
            return with(out, vec![("judge", json!("ignore")), ("stepList", json!([{ "op": "abandon" }])), ("label", json!(label))]);
        }
        let Some(target) = target.clone() else {
            self.host.problem_add("error", &at, &format!("compared ({compare}), the column names its target column"));
            return None;
        };
        let Some(tcol) = tcol else {
            self.host.missing_add("column-missing", &at, &format!("the target table has no column {target}"), detail(vec![("side", json!("target")), ("column", json!(target))]));
            return None;
        };
        // a column a row never answers cannot be compared: compiled as not compared and said
        for (side, column) in [("source", scol.as_ref()), ("target", Some(&tcol))] {
            let unreadable = column_unreadable_reason(column);
            if !unreadable.is_empty() {
                let logical = column.map(|one| text_at(one, "logical").to_string()).unwrap_or_default();
                self.host.problem_add("warning", &at, &format!("the {side} column {logical} cannot be read ({unreadable}): not compared"));
                return with(out, vec![("judge", json!("ignore")), ("stepList", json!([{ "op": "abandon" }])), ("reason", json!(unreadable)), ("label", json!(format!("not compared: {unreadable}")))]);
            }
        }
        let tcol_type = text_at(&tcol, "type").to_string();
        if compare == "same" {
            let Some(scol) = &scol else {
                self.host.problem_add("error", &at, "the same value of which column? The rule names no source column");
                return None;
            };
            if !type_compatible(text_at(scol, "type"), &tcol_type) {
                self.host.problem_add("warning", &at, &format!("{} against {}: the values may never be the same", python_str(scol.get("type")), python_str(tcol.get("type"))));
            }
            return with(out, vec![("label", json!("the same value"))]);
        }
        if compare == "pipeline" {
            if step_list_is_abandoned(list_at(rule, "stepList")) {
                let step_list = self.step_list_compile(list_at(rule, "stepList"), &type_of(&scol), &at);
                return with(out, vec![("judge", json!("ignore")), ("stepList", json!(step_list)), ("label", json!("not compared"))]);
            }
            let compiled = pipeline_compile(rule, &mut RulePipeline { context: self, at: &at })?;
            out.insert("stepList".into(), compiled.step_list.clone());
            out.insert("targetStepList".into(), compiled.target_step_list.clone());
            if let Some((tree, record_read, label)) = compiled.expression {
                return with(out, vec![("match", tree), ("recordRead", json!(record_read)), ("label", json!(label))]);
            }
            let (step_list, target_step_list) = (compiled.step_list.as_array().cloned().unwrap_or_default(), compiled.target_step_list.as_array().cloned().unwrap_or_default());
            let mut label = Some(step_list_text(&step_list)).filter(|one| !one.is_empty()).unwrap_or_else(|| "the same value".into());
            if !target_step_list.is_empty() {
                label.push_str(&format!(" = {} of the target", step_list_text(&target_step_list)));
            }
            return with(out, vec![("label", json!(label))]);
        }
        let Some(scol) = scol else {
            self.host.problem_add("error", &at, &format!("compared ({compare}), the column names its source column"));
            return None;
        };
        if compare == "lookup" {
            let lookup_said = rule.get("lookup").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let by = Some(text_at(&lookup_said, "by")).filter(|one| !one.is_empty()).unwrap_or("id").to_string();
            let mut is_name_checked = truthy(lookup_said.get("isNameChecked"));
            if !(truthy(out.get("isSourceLookup")) && truthy(out.get("isTargetLookup"))) {
                let is_named = by == "name" || is_name_checked;
                self.host.problem_add(if is_named { "error" } else { "warning" }, &at, &format!("not a lookup on both sides: {}", if is_named { "a name is only known of a lookup" } else { "compared as a value" }));
                if is_named {
                    return None;
                }
            }
            if by == "record" {
                return self.lookup_record_compile(&lookup_said, out, &scol, &tcol, &at);
            }
            if by == "name" {
                is_name_checked = false;
            }
            let label = if by == "name" { "the same name" } else if is_name_checked { "the same record (id and name)" } else { "the same record (id)" };
            return with(out, vec![("kind", json!("Lookup")), ("lookup", json!({ "by": by, "isNameChecked": is_name_checked })), ("label", json!(label))]);
        }
        // an option set column
        let choice = rule.get("choice").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let by = Some(text_at(&choice, "by")).filter(|one| !one.is_empty()).unwrap_or("value");
        if by == "value" {
            return with(out, vec![("choice", json!({ "by": "value" })), ("label", json!("the same option value"))]);
        }
        let source_choice = self.source_choice_by.get(text_at(&scol, "choice")).cloned();
        let target_choice = self.target_choice_by.get(text_at(&tcol, "choice")).cloned();
        if by == "label" {
            for (side, column, found) in [("source", &scol, &source_choice), ("target", &tcol, &target_choice)] {
                if found.is_none() {
                    if truthy(column.get("choice")) {
                        let name = text_of(&column["choice"]);
                        self.host.missing_add("choice-missing", &at, &format!("the option set {name} of the {side} column is not defined: its labels are not known"), detail(vec![("side", json!(side)), ("choice", column["choice"].clone())]));
                    } else {
                        self.host.problem_add("error", &at, &format!("the {side} column {} uses no option set: it has no labels", python_str(column.get("logical"))));
                    }
                }
            }
            let (Some(source_choice), Some(target_choice)) = (source_choice, target_choice) else { return None };
            return with(
                out,
                vec![
                    ("kind", json!("")),
                    ("choice", json!({ "by": "label" })),
                    ("label", json!("the same label")),
                    ("stepList", json!([{ "op": "map", "name": "label", "map": label_map(&source_choice), "onMissing": "keep" }])),
                    ("targetStepList", json!([{ "op": "map", "name": "label", "map": label_map(&target_choice), "onMissing": "keep" }])),
                ],
            );
        }
        let map_ref = choice.get("map").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let (found, problem) = self.host.choice_map_get(&map_ref);
        let Some(found) = found else {
            if text_at(&map_ref, "from") == "mig-plan" && truthy(map_ref.get("key")) {
                self.host.missing_add("choice-map-missing", &at, &problem, detail(vec![("param", map_ref.get("param").cloned().unwrap_or(Value::Null)), ("choiceMap", map_ref["key"].clone())]));
            } else {
                self.host.problem_add("error", &at, if problem.is_empty() { "an option set column compared through a map names the map" } else { &problem });
            }
            return None;
        };
        for (side, column, named) in [("source", &scol, found.get("source").and_then(|one| one.get("choice"))), ("target", &tcol, found.get("target").and_then(|one| one.get("choice")))] {
            if let Some(named) = named.filter(|one| truthy(Some(one))) {
                if truthy(column.get("choice")) && *named != column["choice"] {
                    self.host.problem_add("warning", &at, &format!("the map {} is of the option set {}, the {side} column uses {}", text_at(&found, "name"), text_of(named), text_of(&column["choice"])));
                }
            }
        }
        if let Some(target_choice) = &target_choice {
            let value_list: Vec<Value> = list_at(target_choice, "optionList").iter().map(|option| option.get("value").cloned().unwrap_or(Value::Null)).collect();
            let lacking: Vec<String> = list_at(&found, "optionList")
                .iter()
                .filter_map(|pair| pair.get("target").filter(|one| !one.is_null()))
                .filter(|value| !value_list.iter().any(|one| python_equal(one, value)))
                .map(text_of)
                .collect();
            if !lacking.is_empty() {
                self.host.problem_add("warning", &at, &format!("the map writes values the option set of the target lacks: {}", lacking.iter().take(6).cloned().collect::<Vec<_>>().join(", ")));
            }
        }
        let mut table = Map::new();
        for pair in list_at(&found, "optionList") {
            table.insert(python_str(pair.get("source")), pair.get("target").cloned().unwrap_or(Value::Null));
        }
        let name = Some(text_at(&found, "name")).filter(|one| !one.is_empty()).unwrap_or("option set map").to_string();
        let on_missing = found.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail"));
        with(
            out,
            vec![
                ("choice", json!({ "by": "map", "name": name })),
                ("label", json!(format!("through the option set map {name}"))),
                ("stepList", json!([{ "op": "map", "name": name, "map": table, "onMissing": on_missing }])),
            ],
        )
    }

    /// a lookup compared by the records it refers to: the table of each side, the expression with every leaf a
    /// column of each, what is read of each record
    fn lookup_record_compile(&mut self, said: &Value, out: Map<String, Value>, scol: &Value, tcol: &Value, at: &str) -> Option<Value> {
        let mut table_by: Map<String, Value> = Map::new();
        for (side, column) in [("source", scol), ("target", tcol)] {
            let target_list: Vec<String> = list_at(column, "targetList").iter().map(text_of).collect();
            let named = said.get("table").and_then(|table| table.get(side)).filter(|one| truthy(Some(one))).map(text_of).or_else(|| target_list.first().cloned()).unwrap_or_default();
            if named.is_empty() {
                self.host.problem_add("error", at, &format!("the {side} column does not say which table it refers to (no targetList in the reading): name it (lookup.table.{side})"));
                return None;
            }
            if !target_list.is_empty() && !target_list.contains(&named) {
                self.host.problem_add("warning", at, &format!("the {side} column refers to {}, and its records are looked for in {named}", target_list.join(", ")));
            } else if target_list.len() > 1 {
                self.host.problem_add("note", at, &format!("the {side} column refers to several tables ({}): its records are looked for in {named} alone", target_list.join(", ")));
            }
            let Some(table) = self.host.table_get(side, &named) else {
                self.host.missing_add(
                    "table-missing",
                    at,
                    &format!("the table {named} the {side} column refers to is not a table of the plan: copy it into the plan from its database"),
                    detail(vec![("side", json!(side)), ("table", json!(named)), ("isReferred", json!(true))]),
                );
                return None;
            };
            table_by.insert(side.into(), table);
        }
        let column_by: Map<String, Value> = table_by.iter().map(|(side, table)| (side.clone(), Value::Object(list_at(table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect()))).collect();
        let match_said = said.get("match").cloned().unwrap_or(Value::Null);
        if logic::is_empty(&match_said) {
            self.host.problem_add("error", at, "a lookup compared by the records it refers to says which of their columns hold the same values");
            return None;
        }
        // each leaf in turn: its columns missing, those that cannot be read, then its types (said as python says them)
        if !self.said_in_order(at, &match_said, &column_by, &table_by) {
            return None;
        }
        let made = logic::map(&match_said, &mut |leaf| {
            let kind = column_by["target"].get(text_at(leaf, "target")).and_then(|one| one.get("type")).filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(""));
            json!({ "source": leaf.get("source"), "target": leaf.get("target"), "kind": kind })
        });
        let mut read_of = Map::new();
        for side in ["source", "target"] {
            let mut seen: Vec<String> = Vec::new();
            for leaf in logic::leaf_list(&made) {
                let logical = text_of(&leaf[side]);
                if !seen.contains(&logical) {
                    seen.push(logical);
                }
            }
            read_of.insert(side.into(), json!(seen.into_iter().map(|logical| json!({ "logical": logical })).collect::<Vec<_>>()));
        }
        let text = logic::text(&made, &|leaf| if leaf["source"] == leaf["target"] { text_of(&leaf["source"]) } else { format!("{} = {}", text_of(&leaf["source"]), text_of(&leaf["target"])) });
        let table_of = |table: &Value| Value::Object(TABLE_KEY_LIST.iter().map(|key| (key.to_string(), table.get(*key).cloned().unwrap_or(Value::Null))).collect());
        let mut out = out;
        out.insert("kind".into(), json!("Lookup"));
        out.insert("label".into(), json!(format!("the same values in the records referred to: {text}")));
        out.insert(
            "lookup".into(),
            json!({ "by": "record", "isNameChecked": false, "match": made, "matchText": text, "sourceTable": table_of(&table_by["source"]), "targetTable": table_of(&table_by["target"]),
                    "sourceRead": read_of["source"], "targetRead": read_of["target"] }),
        );
        Some(Value::Object(out))
    }

    /// the problems of the leaves of the expression of a lookup by record, said in the order python says
    /// them (each leaf in turn: its missing columns, its unreadable ones, then its types); false when one keeps
    /// the rule from being compiled
    fn said_in_order(&mut self, at: &str, match_said: &Value, column_by: &Map<String, Value>, table_by: &Map<String, Value>) -> bool {
        let mut is_ok = true;
        for leaf in logic::leaf_list(match_said) {
            if !truthy(leaf.get("source")) || !truthy(leaf.get("target")) {
                self.host.problem_add("error", at, "a pair of columns of the records referred to names a column of each");
                is_ok = false;
                continue;
            }
            let found: Vec<Option<Value>> = ["source", "target"].iter().map(|side| column_by[*side].get(text_at(leaf, side)).cloned()).collect();
            for (position, side) in ["source", "target"].iter().enumerate() {
                let table = text_at(&table_by[*side], "logical").to_string();
                match &found[position] {
                    None => {
                        self.host.missing_add(
                            "column-missing",
                            at,
                            &format!("the {side} record's table {table} has no column {}", text_of(&leaf[*side])),
                            detail(vec![("side", json!(side)), ("table", json!(table)), ("column", leaf[*side].clone()), ("isReferred", json!(true))]),
                        );
                        is_ok = false;
                    }
                    Some(column) if !column_unreadable_reason(Some(column)).is_empty() => {
                        self.host.problem_add(
                            "error",
                            at,
                            &format!("the column {} of the {side} record's table {table} is read to hold the records together and cannot be: {}", text_of(&leaf[*side]), column_unreadable_reason(Some(column))),
                        );
                        is_ok = false;
                    }
                    Some(_) => {}
                }
            }
            if let (Some(source), Some(target)) = (&found[0], &found[1]) {
                if !type_compatible(text_at(source, "type"), text_at(target, "type")) {
                    self.host.problem_add(
                        "warning",
                        at,
                        &format!("{} ({}) against {} ({}): the values may never be the same", text_of(&leaf["source"]), python_str(source.get("type")), text_of(&leaf["target"]), python_str(target.get("type"))),
                    );
                }
            }
        }
        is_ok
    }

    /// a pair of columns a row is found by, as a batch reads it; None when a column is not there
    fn identify_pair_compile(&mut self, one: &Value) -> Option<Value> {
        let scol = self.source_column_by.get(text_at(one, "source")).cloned();
        let tcol = self.target_column_by.get(text_at(one, "target")).cloned();
        if scol.is_none() {
            self.host.missing_add("column-missing", "key", &format!("the source table has no column {}", python_str(one.get("source"))), detail(vec![("side", json!("source")), ("column", one.get("source").cloned().unwrap_or(Value::Null)), ("use", json!("key"))]));
        }
        if tcol.is_none() {
            self.host.missing_add("column-missing", "key", &format!("the target table has no column {}", python_str(one.get("target"))), detail(vec![("side", json!("target")), ("column", one.get("target").cloned().unwrap_or(Value::Null)), ("use", json!("key"))]));
        }
        let (Some(scol), Some(tcol)) = (scol, tcol) else { return None };
        let step_list = self.step_list_compile(list_at(one, "stepList"), text_at(&scol, "type"), "key");
        Some(json!({ "source": one["source"], "target": one["target"], "stepList": step_list, "isSourceLookup": is_lookup_type(text_at(&scol, "type")), "isTargetLookup": is_lookup_type(text_at(&tcol, "type")) }))
    }

    /// how a row finds its row, as a batch runs it: { by: guid } | { by: key, columnList } | { by: expression,
    /// expression, columnList }. None when a column is missing
    pub fn identify_compile(&mut self, identify: &Value) -> Option<Value> {
        let by = Some(text_at(identify, "by")).filter(|one| !one.is_empty()).unwrap_or("guid");
        if by == "guid" {
            return Some(json!({ "by": "guid" }));
        }
        let mut is_ok = true;
        if by == "expression" {
            let expression = identify.get("expression").cloned().unwrap_or(Value::Null);
            let form_list = logic::check(&expression, &mut |_| Vec::new(), "the expression a row is found by");
            for one in &form_list {
                self.host.problem_add(one.level, "key", &one.message);
            }
            if form_list.iter().any(|one| one.level == "error") {
                return None;
            }
            let leaf_list: Vec<Value> = logic::leaf_list(&expression).into_iter().cloned().collect();
            let mut compiled: Vec<Value> = Vec::new();
            for leaf in &leaf_list {
                match self.identify_pair_compile(leaf) {
                    Some(one) => compiled.push(one),
                    None => {
                        is_ok = false;
                        compiled.push(leaf.clone());
                    }
                }
            }
            let mut next = compiled.into_iter();
            let made = logic::map(&expression, &mut |_| next.next().unwrap_or(Value::Null));
            let column_list: Vec<Value> = logic::leaf_list(&made).into_iter().cloned().collect();
            if column_list.is_empty() {
                self.host.problem_add("error", "key", IDENTIFY_EXPRESSION_EMPTY);
                return None;
            }
            return if is_ok { Some(json!({ "by": "expression", "expression": made, "columnList": column_list })) } else { None };
        }
        let mut column_list = Vec::new();
        for one in list_at(identify, "columnList") {
            match self.identify_pair_compile(one) {
                Some(found) => column_list.push(found),
                None => {
                    is_ok = false;
                    column_list.push(one.clone());
                }
            }
        }
        if column_list.is_empty() {
            self.host.problem_add("error", "key", "rows found by a key name the columns of the key");
            return None;
        }
        if is_ok { Some(json!({ "by": "key", "columnList": column_list })) } else { None }
    }
}

/// a value as python's str() says it: a text as it is, None for nothing
pub fn python_str(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => "None".into(),
        Some(one) => text_of(one),
    }
}

fn label_map(choice: &Value) -> Value {
    Value::Object(list_at(choice, "optionList").iter().map(|option| (python_str(option.get("value")), option.get("label").cloned().unwrap_or(Value::Null))).collect())
}

/// how many columns are compared each way
pub fn compare_count_of(column_list: &[Value]) -> Value {
    let mut out: Map<String, Value> = COMPARE_LIST.iter().map(|one| (one.to_string(), json!(0))).collect();
    for column in column_list {
        let key = if text_at(column, "judge") == "ignore" { "ignore".to_string() } else { Some(text_at(column, "compare")).filter(|one| !one.is_empty()).unwrap_or("same").to_string() };
        let before = out.get(&key).and_then(Value::as_i64).unwrap_or(0);
        out.insert(key, json!(before + 1));
    }
    Value::Object(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Host {
        said: Vec<String>,
    }

    impl RuleHost for Host {
        fn problem_add(&mut self, level: &str, column: &str, message: &str) {
            self.said.push(format!("{level} {column}: {message}"));
        }
        fn missing_add(&mut self, kind: &str, at: &str, message: &str, _detail: Map<String, Value>) {
            self.said.push(format!("{kind} {at}: {message}"));
        }
        fn choice_map_get(&mut self, _reference: &Value) -> (Option<Value>, String) {
            (Some(json!({ "name": "m", "optionList": [{ "source": 1, "target": 10 }], "onMissing": "fail" })), String::new())
        }
        fn table_get(&mut self, _side: &str, _logical: &str) -> Option<Value> {
            None
        }
    }

    #[test]
    fn a_rule_is_compiled_as_python_compiles_it() {
        let source = json!({ "logical": "a", "columnList": [{ "logical": "x", "name": "X", "type": "String" }, { "logical": "p", "type": "Picklist", "choice": "c" }, { "logical": "l", "type": "Lookup" }] });
        let target = json!({ "logical": "b", "columnList": [{ "logical": "x", "type": "Memo" }, { "logical": "p", "type": "Picklist" }, { "logical": "l", "type": "Lookup" }] });
        let empty = Map::new();
        let mut host = Host { said: Vec::new() };
        let mut ctx = RuleContext::new(&source, &target, &empty, &empty, &mut host);
        let same = ctx.rule_compile(&json!({ "source": "x", "target": "x", "note": "n" }), 0).unwrap();
        assert_eq!(
            dmt_base::json_text::json_line(&same),
            r#"{"id":"c0","source":"x","target":"x","sourceName":"X","targetName":"x","sourceType":"String","targetType":"Memo","compare":"same","judge":"equal","stepList":[],"targetStepList":[],"kind":"Memo","isSourceLookup":false,"isTargetLookup":false,"note":"n","label":"the same value"}"#
        );
        let mapped = ctx.rule_compile(&json!({ "source": "p", "target": "p", "compare": "choice", "choice": { "by": "map", "map": { "from": "plan", "key": "k" } } }), 1).unwrap();
        assert_eq!(mapped["stepList"], json!([{ "op": "map", "name": "m", "map": { "1": 10 }, "onMissing": "fail" }]));
        let record = ctx.rule_compile(&json!({ "source": "l", "target": "l", "compare": "lookup", "lookup": { "by": "record", "match": { "source": "k", "target": "k" } } }), 2);
        assert!(record.is_none());
        assert!(ctx.rule_compile(&json!({ "source": "gone", "target": "x" }), 3).is_none());
        let ignored = ctx.rule_compile(&json!({ "source": "gone", "compare": "ignore", "reason": "r" }), 4).unwrap();
        assert_eq!(ignored["label"], json!("not compared: r"));
        let said = host.said.join("\n");
        assert!(said.contains("error l: the source column does not say which table it refers to"));
        assert!(said.contains("column-missing gone: the source table has no column gone"));
        assert_eq!(compare_count_of(&[same, ignored]), json!({ "same": 1, "pipeline": 0, "lookup": 0, "choice": 0, "ignore": 1 }));
        assert!(rule_check(&json!({ "compare": "nothing", "source": "x" })).is_err());
        assert_eq!(identify_check(&json!({ "by": "key", "columnList": [{ "source": "a", "target": "b", "stepList": [] }] })).unwrap(), json!({ "by": "key", "columnList": [{ "source": "a", "target": "b" }] }));
    }
}

// ---------- rules proposed from the names

pub const REASON_EXCLUDED: &str = "left out when the columns were matched";

/// The rules of a pair of tables proposed from their columns (doc/chk_impl_action.md#rules-proposed): the
/// columns matched by their names and types (rust-core suggest column_match), each pair compared the way its
/// types call for. Not compared, with why: a column left out, one the platform writes itself, one no column
/// of the target was matched to
pub fn rule_list_propose(source_table: &Value, target_table: &Value, exclude_list: Option<&[String]>) -> Vec<Value> {
    let found = dmt_core::suggest::column_match(source_table, target_table, exclude_list, dmt_core::suggest::MATCH_SCORE_MIN);
    let pair_by: Map<String, Value> = list_at(&found, "pairList").iter().map(|pair| (text_at(pair, "source").to_string(), pair.clone())).collect();
    let excluded: Vec<String> = list_at(&found, "excludeList").iter().map(text_of).collect();
    let target_by: Map<String, Value> = list_at(target_table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
    let mut out = Vec::new();
    for column in list_at(source_table, "columnList") {
        let logical = text_at(column, "logical").to_string();
        if source_table.get("primaryId").is_some_and(|id| !id.is_null()) && logical == text_at(source_table, "primaryId") {
            continue;
        }
        let pair = pair_by.get(&logical);
        let target = pair.and_then(|pair| target_by.get(text_at(pair, "target")));
        let same_target = |rule: &mut Map<String, Value>| {
            if target_by.contains_key(&logical) {
                rule.insert("target".into(), json!(logical));
            }
        };
        let ignore = |reason: &str, with_same: bool| {
            let mut rule = Map::new();
            rule.insert("source".into(), json!(logical));
            if with_same {
                same_target(&mut rule);
            }
            rule.insert("compare".into(), json!("ignore"));
            rule.insert("reason".into(), json!(reason));
            Value::Object(rule)
        };
        if excluded.contains(&logical) {
            out.push(ignore(REASON_EXCLUDED, true));
        } else if let Some(reason) = column_platform_reason(&logical) {
            out.push(ignore(reason, true));
        } else if !column_unreadable_reason(Some(column)).is_empty() || !column_unreadable_reason(target.or_else(|| target_by.get(&logical))).is_empty() {
            // a column a row never answers, on either side: never read, so never compared
            let other = target.or_else(|| target_by.get(&logical));
            let reason = Some(column_unreadable_reason(Some(column))).filter(|one| !one.is_empty()).unwrap_or_else(|| column_unreadable_reason(other));
            let mut rule = Map::new();
            rule.insert("source".into(), json!(logical));
            if let Some(other) = other {
                rule.insert("target".into(), other["logical"].clone());
            }
            rule.insert("compare".into(), json!("ignore"));
            rule.insert("reason".into(), json!(reason));
            out.push(Value::Object(rule));
        } else if target.is_none() {
            // a column of the same name whose type cannot carry its values is said so: a person chooses how
            match target_by.get(&logical).filter(|same| !type_compatible(text_at(column, "type"), text_at(same, "type"))) {
                Some(same) => out.push(json!({ "source": logical, "target": logical, "compare": "ignore", "reason": format!("{} against {}: choose how they are compared", python_str(column.get("type")), python_str(same.get("type"))) })),
                None => out.push(json!({ "source": logical, "compare": "ignore", "reason": "no column of the target was matched to it" })),
            }
        } else if let (Some(target), Some(pair)) = (target, pair) {
            let target_logical = text_at(target, "logical").to_string();
            let note = (target_logical != logical).then(|| format!("matched to {target_logical}: {}", list_at(pair, "reasonList").iter().map(text_of).collect::<Vec<_>>().join(", ")));
            let with_note = |mut rule: Map<String, Value>| {
                if let Some(note) = &note {
                    rule.insert("note".into(), json!(note));
                }
                Value::Object(rule)
            };
            let base = |compare: &str| {
                let mut rule = Map::new();
                rule.insert("source".into(), json!(logical));
                rule.insert("target".into(), json!(target_logical));
                rule.insert("compare".into(), json!(compare));
                rule
            };
            if !type_compatible(text_at(column, "type"), text_at(target, "type")) {
                let mut rule = base("ignore");
                rule.insert("reason".into(), json!(format!("{} against {}: choose how they are compared", python_str(column.get("type")), python_str(target.get("type")))));
                out.push(Value::Object(rule));
            } else if is_lookup_type(text_at(target, "type")) {
                let mut rule = base("lookup");
                rule.insert("lookup".into(), json!({ "by": "id" }));
                out.push(with_note(rule));
            } else if dmt_core::schema::is_choice_type(text_at(column, "type")) && truthy(column.get("choice")) && truthy(target.get("choice")) {
                let mut rule = base("choice");
                rule.insert("choice".into(), json!({ "by": "value" }));
                out.push(with_note(rule));
            } else {
                out.push(with_note(base("same")));
            }
        }
    }
    out
}
