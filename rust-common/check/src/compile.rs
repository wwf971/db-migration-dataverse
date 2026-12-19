//! A plan as run compiled into what its actions run (doc/chk_impl_exec_tool.md#compiling): every
//! action into its **spec**, with nothing left to look up: its two tables, the rows checked on each
//! side, how a row finds its row, every column rule a pipeline, what is read of each side.
//!
//! It does for a plan of the input format what the Migration check does when it takes a pack in and
//! resolves the plan it made of it (backend/dmt/check/check_input_import.py, check_rule.py,
//! check_plan.py), so an action means here what it means there:
//!
//! ```text
//! an error      what the plan says wrongly itself: the plan does not run until it has none
//! left out      an action switched off, or one that cannot be judged as it is written (no table, a
//!               column of its key or of a condition that its table lacks): said, the rest runs
//! a rule left out   what a rule needs is not there (a column, an option set, a mapping): the other
//!               rules are compared, the rule is said with why
//! ```
//!
//! Start reading at plan_compile, then action_compile.

use serde::Serialize;
use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_etl::compare::{is_lookup_type, type_class_of, type_compatible};
use dmt_etl::filter::{filter_check, filter_column_list, filter_text};
use dmt_etl::op::{step_check, step_list_column_list, step_list_is_abandoned, step_list_text, step_type_class_after, step_type_problem};
use crate::format::{CHECK_ROW_COMPARE, CHECK_ROW_COUNT, action_name_default};
use dmt_logic as logic;
use crate::pipeline::{PipelineHost, RecordRead, pipeline_column_list, pipeline_compile, record_read_of};
use crate::plan::action_hash;
use dmt_base::value::{list_at, text_at, text_of, truthy};

pub const REASON_TARGET_NONE: &str = "not complete in the input: no column of the target";
pub const REASON_RECORD_OPEN: &str = "not complete in the input: the columns of the records referred to are not all named";
const REASON_NOT_VALID_FOR_READ: &str = "not valid for read: Dataverse never answers it in a row";
const BATCH_SIZE_DEFAULT: i64 = 1000;

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Problem {
    /// error | warning | note
    pub level: String,
    #[serde(rename = "where")]
    pub at: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ColumnDef {
    pub logical: String,
    pub name: String,
    #[serde(rename = "type")]
    pub kind: String,
    pub choice: String,
    pub target_list: Vec<String>,
    pub is_valid_for_read: bool,
}

/// a table as a plan describes it: what is expected to be in a database
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TableDef {
    pub logical: String,
    pub name: String,
    /// as the plan says it; "" when it does not (asked of the database when the table is about to be checked)
    pub entity_set: String,
    pub primary_id: String,
    pub primary_name: String,
    pub column_list: Vec<ColumnDef>,
}

impl TableDef {
    pub fn of_value(table: &Value) -> TableDef {
        let logical = text_at(table, "logical").to_string();
        let column_list = list_at(table, "columnList")
            .iter()
            .map(|column| ColumnDef {
                logical: text_at(column, "logical").to_string(),
                name: text_at(column, "name").to_string(),
                kind: text_at(column, "type").to_string(),
                choice: text_at(column, "choice").to_string(),
                target_list: list_at(column, "targetList").iter().map(text_of).collect(),
                is_valid_for_read: column.get("isValidForRead") != Some(&Value::Bool(false)),
            })
            .collect();
        TableDef {
            name: text_at(table, "name").to_string(),
            entity_set: text_at(table, "entitySet").to_string(),
            primary_id: Some(text_at(table, "primaryId")).filter(|said| !said.is_empty()).map(str::to_string).unwrap_or_else(|| format!("{logical}id")),
            primary_name: text_at(table, "primaryName").to_string(),
            column_list,
            logical,
        }
    }

    pub fn column(&self, logical: &str) -> Option<&ColumnDef> {
        self.column_list.iter().find(|column| column.logical == logical)
    }

    pub fn label(&self) -> &str {
        if self.name.is_empty() { &self.logical } else { &self.name }
    }

    fn type_by(&self) -> HashMap<String, String> {
        self.column_list.iter().map(|column| (column.logical.clone(), column.kind.clone())).collect()
    }
}

/// why a column cannot be read as a value of its row; "" when it can
pub fn column_unreadable_reason(column: Option<&ColumnDef>) -> &'static str {
    match column {
        None => "",
        Some(column) => match column.kind.as_str() {
            "PartyList" => "a party list: its parties are rows of activityparty, never a value of the row",
            "CalendarRules" => "calendar rules: rows of calendarrule, never a value of the row",
            _ if !column.is_valid_for_read => REASON_NOT_VALID_FOR_READ,
            _ => "",
        },
    }
}

/// a column read of a row, as the driver reads it: dmt_driver::ReadColumn
pub use dmt_driver::ReadColumn;


/// a pair of columns a row is found by, as a batch reads it
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct IdentifyPair {
    pub source: String,
    pub target: String,
    pub step_list: Vec<Value>,
    pub is_source_lookup: bool,
    pub is_target_lookup: bool,
}

/// the tree of an expression rows are found by: its leaves are places in the list of its pairs
#[derive(Debug, Clone)]
pub enum ExprNode {
    Nothing,
    Leaf(usize),
    And(Vec<ExprNode>),
    Or(Vec<ExprNode>),
    Not(Box<ExprNode>),
}

#[derive(Debug, Clone)]
pub enum Identify {
    Guid,
    Key(Vec<IdentifyPair>),
    Expression { tree: ExprNode, pair_list: Vec<IdentifyPair> },
}

impl Identify {
    pub fn by(&self) -> &'static str {
        match self {
            Identify::Guid => "guid",
            Identify::Key(_) => "key",
            Identify::Expression { .. } => "expression",
        }
    }

    pub fn pair_list(&self) -> &[IdentifyPair] {
        match self {
            Identify::Guid => &[],
            Identify::Key(pair_list) => pair_list,
            Identify::Expression { pair_list, .. } => pair_list,
        }
    }

    /// whether rows are found through an index of the target, read when the table is about to be checked
    pub fn reads_target(&self) -> bool {
        !matches!(self, Identify::Guid)
    }
}

/// a lookup compared by the records it refers to
#[derive(Debug, Clone)]
pub struct RecordSpec {
    /// the pairs of columns of the two records, joined by and / or / not: a leaf { source, target, kind }
    pub match_tree: Value,
    pub match_text: String,
    pub source_table: TableDef,
    pub target_table: TableDef,
    pub source_read: Vec<ReadColumn>,
    pub target_read: Vec<ReadColumn>,
}

#[derive(Debug, Clone)]
pub struct LookupSpec {
    /// id | name | record
    pub by: String,
    pub is_name_checked: bool,
    pub record: Option<RecordSpec>,
}

/// a column rule as a batch runs it
#[derive(Debug, Clone)]
pub struct ColumnRule {
    pub id: String,
    pub source: Option<String>,
    pub target: Option<String>,
    pub source_name: String,
    pub target_name: String,
    pub compare: String,
    /// false: not compared
    pub is_judged: bool,
    pub step_list: Vec<Value>,
    pub target_step_list: Vec<Value>,
    /// the type the two values are held together by
    pub kind: String,
    pub lookup: Option<LookupSpec>,
    /// compared through steps, by more than a plain pipeline: its comparisons joined (crate::pipeline); null: none
    pub match_tree: Value,
    /// the records its steps read
    pub record_read: Vec<RecordRead>,
    pub label: String,
    pub reason: String,
}

impl ColumnRule {
    /// the column a difference is said of
    pub fn name(&self) -> &str {
        self.target.as_deref().or(self.source.as_deref()).unwrap_or("")
    }

    pub fn summary(&self) -> Value {
        json!({ "id": self.id, "source": self.source, "target": self.target, "sourceName": self.source_name, "targetName": self.target_name,
                "compare": self.compare, "judge": if self.is_judged { "equal" } else { "ignore" }, "label": self.label })
    }
}

/// an action compiled: what a batch runs
#[derive(Debug, Clone)]
pub struct ActionSpec {
    /// its place among the actions that run, from 1
    pub order: usize,
    pub id: String,
    pub name: String,
    /// row-compare | row-count
    pub kind: String,
    /// the hash of the action as the plan says it
    pub hash: String,
    pub source: TableDef,
    pub target: TableDef,
    /// the rows read: a set given by their ids; None: every row of the table
    pub row_set: Option<Vec<String>>,
    pub filter: Value,
    pub filter_text: String,
    pub filter_type_by: HashMap<String, String>,
    pub target_filter: Value,
    pub target_filter_text: String,
    pub target_filter_type_by: HashMap<String, String>,
    pub identify: Identify,
    pub identify_said: Value,
    pub column_list: Vec<ColumnRule>,
    pub read_source: Vec<ReadColumn>,
    pub read_target: Vec<ReadColumn>,
    /// the rules left out, what they need not found: [{ index, source, target, compare, why }]
    pub left_out_list: Vec<Value>,
    pub batch_size: usize,
    pub note: String,
}

impl ActionSpec {
    /// how a row finds its row, as the plan says it, each pair of columns with the display names of its two
    /// columns (sourceName, targetName) where the tables say them: what a person reads of it (the rows side
    /// by side name the columns of the key so)
    fn identify_named(&self) -> Value {
        let named = |pair: &Value| -> Value {
            let mut out = pair.as_object().cloned().unwrap_or_default();
            for (side, table) in [("source", &self.source), ("target", &self.target)] {
                if let Some(name) = pair.get(side).and_then(Value::as_str).and_then(|logical| table.column(logical)).map(|column| column.name.clone()).filter(|name| !name.is_empty()) {
                    out.insert(format!("{side}Name"), json!(name));
                }
            }
            Value::Object(out)
        };
        let mut out = self.identify_said.clone();
        if let Some(list) = out.get_mut("columnList").and_then(Value::as_array_mut) {
            for pair in list.iter_mut() {
                *pair = named(pair);
            }
        }
        if let Some(tree) = out.get("expression").cloned() {
            out["expression"] = dmt_logic::map(&tree, &mut |leaf: &Value| named(leaf));
        }
        out
    }

    pub fn is_count(&self) -> bool {
        self.kind == CHECK_ROW_COUNT
    }

    /// the action in short, for whoever reads a result: what it checks and how
    pub fn summary(&self) -> Value {
        json!({
            "order": self.order, "id": self.id, "name": self.name, "kind": self.kind, "hash": self.hash,
            "source": { "table": self.source.logical, "tableName": self.source.label() },
            "target": { "table": self.target.logical, "tableName": self.target.label() },
            "identify": self.identify_named(),
            "rowSetCount": self.row_set.as_ref().map(Vec::len),
            "filter": self.filter, "filterText": self.filter_text,
            "targetFilter": self.target_filter, "targetFilterText": self.target_filter_text,
            "columnList": self.column_list.iter().map(ColumnRule::summary).collect::<Vec<_>>(),
            "leftOutList": self.left_out_list,
            "batchSize": self.batch_size,
            "note": self.note,
        })
    }
}

/// an action that does not run, and why
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LeftOut {
    pub id: String,
    pub name: String,
    pub kind: String,
    pub why: String,
    pub is_disabled: bool,
}

#[derive(Debug, Clone, Default)]
pub struct Compiled {
    pub action_list: Vec<ActionSpec>,
    pub left_out_list: Vec<LeftOut>,
    pub problem_list: Vec<Problem>,
}

impl Compiled {
    pub fn error_count(&self) -> usize {
        self.problem_list.iter().filter(|one| one.level == "error").count()
    }

    pub fn warning_count(&self) -> usize {
        self.problem_list.iter().filter(|one| one.level == "warning").count()
    }
}

// ---------- the tables and option sets of each side

/// The tables the actions of a plan describe, one per side and logical name: the descriptions of
/// every action naming a table merged (the first wins a column, later ones add what it lacks), and
/// the option sets their columns use. An action is compiled against these, as the Migration check
/// compiles it against the tables of the plan it made
#[derive(Debug, Clone, Default)]
pub struct SideRegistry {
    table_list: Vec<Value>,
    choice_by: HashMap<String, Value>,
}

impl SideRegistry {
    fn table_position(&self, logical: &str) -> Option<usize> {
        self.table_list.iter().position(|table| text_at(table, "logical") == logical)
    }

    /// a table as the plan describes it, whole
    pub fn table_said(&self, logical: &str) -> Option<&Value> {
        self.table_position(logical).map(|position| &self.table_list[position])
    }

    pub fn table(&self, logical: &str) -> Option<TableDef> {
        self.table_position(logical).map(|position| TableDef::of_value(&self.table_list[position]))
    }

    /// a description of a table added; answers whether it differs from the one held
    fn table_add(&mut self, table: &Value) -> bool {
        let logical = text_at(table, "logical");
        let Some(position) = self.table_position(logical) else {
            self.table_list.push(table.clone());
            return false;
        };
        let mut is_different = false;
        let first = &mut self.table_list[position];
        for key in ["logical", "name", "entitySet", "primaryId", "primaryName"] {
            let later = table.get(key).filter(|said| truthy(Some(said)));
            let Some(later) = later else { continue };
            if !truthy(first.get(key)) {
                first[key] = later.clone();
            } else if first.get(key) != Some(later) {
                is_different = true;
            }
        }
        let name_list: Vec<String> = list_at(first, "columnList").iter().map(|column| text_at(column, "logical").to_string()).collect();
        let later_name_list: Vec<&str> = list_at(table, "columnList").iter().map(|column| text_at(column, "logical")).collect();
        if name_list.len() != later_name_list.len() || name_list.iter().any(|name| !later_name_list.contains(&name.as_str())) {
            is_different = true;
        }
        let mut added: Vec<Value> = Vec::new();
        for column in list_at(table, "columnList") {
            match list_at(first, "columnList").iter().find(|said| text_at(said, "logical") == text_at(column, "logical")) {
                None => added.push(column.clone()),
                Some(said) => {
                    if ["type", "choice", "targetList"].iter().any(|key| said.get(*key) != column.get(*key)) {
                        is_different = true;
                    }
                }
            }
        }
        if let Some(column_list) = first.get_mut("columnList").and_then(Value::as_array_mut) {
            column_list.extend(added);
        }
        is_different
    }

    /// the columns of a table the database itself says no row answers, marked so
    pub fn unreadable_mark(&mut self, logical: &str, column_list: &[String]) {
        let Some(position) = self.table_position(logical) else { return };
        if let Some(said) = self.table_list[position].get_mut("columnList").and_then(Value::as_array_mut) {
            for column in said.iter_mut() {
                if column_list.iter().any(|name| name == text_at(column, "logical")) {
                    column["isValidForRead"] = json!(false);
                }
            }
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct Registry {
    pub source: SideRegistry,
    pub target: SideRegistry,
}

impl Registry {
    pub fn side(&self, side: &str) -> &SideRegistry {
        if side == "source" { &self.source } else { &self.target }
    }

    pub fn side_mut(&mut self, side: &str) -> &mut SideRegistry {
        if side == "source" { &mut self.source } else { &mut self.target }
    }
}

fn action_label(action: &Value) -> String {
    let name = text_at(action, "name");
    if !name.is_empty() {
        return name.to_string();
    }
    let default = action_name_default(action);
    if default.is_empty() { text_at(action, "id").to_string() } else { default }
}

/// the option set a side of a mapping names, as a plan keeps one: its options as the mapping says
/// them, else the values its pairs name (a value its own label)
fn choice_of_mapping_side(mapping: &Value, side: &str, name: &str) -> Value {
    let said = &mapping[side];
    let mut option_list: Vec<Value> = list_at(said, "optionList").iter().map(|one| json!({ "value": one["value"], "label": text_at(one, "label") })).collect();
    if option_list.is_empty() {
        let mut seen: Vec<Value> = Vec::new();
        for pair in list_at(mapping, "optionList") {
            let value = &pair[side];
            if !value.is_null() && !seen.contains(value) {
                seen.push(value.clone());
            }
        }
        option_list = seen.into_iter().map(|value| json!({ "label": text_of(&value), "value": value })).collect();
    }
    json!({ "name": name, "optionList": option_list })
}

pub fn registry_build(plan_run: &Value, problem_list: &mut Vec<Problem>) -> Registry {
    let mut registry = Registry::default();
    let mut said_by: HashMap<(String, String), String> = HashMap::new();
    for action in list_at(plan_run, "actionList") {
        for side in ["source", "target"] {
            let said = &action[side];
            let mut table_list: Vec<&Value> = Vec::new();
            if truthy(said.get("table")) {
                table_list.push(&said["table"]);
            }
            table_list.extend(list_at(said, "referredList"));
            for table in table_list {
                let key = (side.to_string(), text_at(table, "logical").to_string());
                let is_first = !said_by.contains_key(&key);
                let is_different = registry.side_mut(side).table_add(table);
                if is_first {
                    said_by.insert(key, action_label(action));
                } else if is_different {
                    let message = format!(
                        "{} ({side}) is described differently by {} and {}: read as one table holding the columns of both (a column both name, as the first says it)",
                        key.1, said_by[&key], action_label(action)
                    );
                    if !problem_list.iter().any(|one| one.message == message) {
                        problem_list.push(Problem { level: "note".into(), at: "tables".into(), message });
                    }
                }
            }
            for choice in list_at(said, "choiceList") {
                registry.side_mut(side).choice_by.entry(text_at(choice, "name").to_string()).or_insert_with(|| choice.clone());
            }
        }
    }
    // a mapping naming an option set no action carries gives it, with the options it says of it
    for mapping in list_at(plan_run, "choiceMapList") {
        for side in ["source", "target"] {
            let name = text_at(&mapping[side], "choice");
            if !name.is_empty() && !registry.side(side).choice_by.contains_key(name) {
                let choice = choice_of_mapping_side(mapping, side, name);
                registry.side_mut(side).choice_by.insert(name.to_string(), choice);
            }
        }
    }
    registry
}

// ---------- compiling a plan

/// every action of a plan as run compiled: those that run, those left out and why, what was said
pub fn plan_compile(plan_run: &Value) -> Compiled {
    let mut out = Compiled::default();
    let registry = registry_build(plan_run, &mut out.problem_list);
    plan_compile_with(plan_run, &registry, &mut out);
    out
}

fn plan_compile_with(plan_run: &Value, registry: &Registry, out: &mut Compiled) {
    for action in list_at(plan_run, "actionList") {
        let mut problem_list = Vec::new();
        match action_compile(plan_run, action, registry, &mut problem_list) {
            Ok(mut spec) => {
                spec.order = out.action_list.len() + 1;
                out.action_list.push(spec);
            }
            Err(left_out) => out.left_out_list.push(left_out),
        }
        out.problem_list.extend(problem_list);
    }
    if out.action_list.is_empty() && out.error_count() == 0 {
        out.problem_list.push(Problem { level: "error".into(), at: "plan".into(), message: "the plan has no action that runs".into() });
    }
}

struct Context<'a> {
    at: String,
    problem_list: &'a mut Vec<Problem>,
    /// what an action needs that is not there, since the action began: (effect: action | rule, why)
    missing_list: Vec<(&'static str, String)>,
    effect: &'static str,
    error_count: usize,
}

impl Context<'_> {
    fn problem(&mut self, level: &str, column: &str, message: impl Into<String>) {
        let at = if column.is_empty() { self.at.clone() } else { format!("{} · {column}", self.at) };
        if level == "error" {
            self.error_count += 1;
        }
        self.problem_list.push(Problem { level: level.into(), at, message: message.into() });
    }

    /// something the action needs is not there: an abnormality, and what needs it is left out
    fn missing(&mut self, column: &str, message: impl Into<String>) {
        let message = message.into();
        self.missing_list.push((self.effect, message.clone()));
        self.problem("warning", column, message);
    }

    fn action_left_out_why(&self) -> Option<&str> {
        self.missing_list.iter().find(|(effect, _)| *effect == "action").map(|(_, why)| why.as_str())
    }
}

/// An action compiled into its spec. Err: it does not run, and why (switched off, or what it needs
/// is not there). An error of the plan is said in problem_list and the action answered left out too
pub fn action_compile(plan_run: &Value, action: &Value, registry: &Registry, problem_list: &mut Vec<Problem>) -> Result<ActionSpec, LeftOut> {
    let id = text_at(action, "id").to_string();
    let kind = Some(text_at(action, "check")).filter(|said| !said.is_empty()).unwrap_or(CHECK_ROW_COMPARE).to_string();
    let name = action_label(action);
    let left_out = |why: &str, is_disabled: bool| LeftOut { id: id.clone(), name: name.clone(), kind: kind.clone(), why: why.to_string(), is_disabled };
    if truthy(action.get("isDisabled")) {
        return Err(left_out("switched off in the plan", true));
    }
    let mut ctx = Context { at: format!("action {name}"), problem_list, missing_list: Vec::new(), effect: "action", error_count: 0 };
    let mut table_of: Vec<TableDef> = Vec::new();
    for side in ["source", "target"] {
        let logical = text_at(&action[side]["table"], "logical");
        match registry.side(side).table(logical).filter(|_| !logical.is_empty()) {
            Some(table) => table_of.push(table),
            None => {
                let why = format!("its {side} table is not chosen");
                ctx.problem("warning", "", format!("left out: {why}"));
                return Err(left_out(&why, false));
            }
        }
    }
    let (source_table, target_table) = (table_of[0].clone(), table_of[1].clone());
    let (source_type, target_type) = (source_table.type_by(), target_table.type_by());
    let option = &plan_run["option"];
    let mut spec = ActionSpec {
        order: 0,
        id: id.clone(),
        name: name.clone(),
        kind: kind.clone(),
        hash: action_hash(plan_run, action),
        source: source_table.clone(),
        target: target_table.clone(),
        row_set: None,
        filter: Value::Null,
        filter_text: String::new(),
        filter_type_by: HashMap::new(),
        target_filter: Value::Null,
        target_filter_text: String::new(),
        target_filter_type_by: HashMap::new(),
        identify: Identify::Guid,
        identify_said: action.get("identify").cloned().unwrap_or_else(|| json!({ "by": "guid" })),
        column_list: Vec::new(),
        read_source: Vec::new(),
        read_target: Vec::new(),
        left_out_list: Vec::new(),
        batch_size: action.get("batchSize").and_then(Value::as_i64).or_else(|| option.get("batchSize").and_then(Value::as_i64)).unwrap_or(BATCH_SIZE_DEFAULT).max(1) as usize,
        note: [text_at(action, "description"), text_at(action, "note")].iter().filter(|part| !part.is_empty()).cloned().collect::<Vec<_>>().join("\n"),
    };
    // which rows are checked: a filter of the source rows, and one of the rows of the target. A
    // condition on a column that is gone cannot be judged: the action is left out
    for (key, side, type_by) in [("filter", "source", &source_type), ("targetFilter", "target", &target_type)] {
        let node = action.get(key).cloned().unwrap_or(Value::Null);
        if logic::is_empty(&node) {
            continue;
        }
        let column_list = filter_column_list(&node);
        let missing: Vec<&String> = column_list.iter().filter(|logical| !type_by.contains_key(*logical)).collect();
        for logical in &missing {
            ctx.missing(&format!("{side} filter"), format!("the {side} table has no column {logical} (a condition of its rows checked)"));
        }
        for one in filter_check(&node, if missing.is_empty() { Some(type_by) } else { None }) {
            ctx.problem(one.level, "filter", one.message);
        }
        let text = filter_text(&node);
        let kept: HashMap<String, String> = column_list.iter().map(|logical| (logical.clone(), type_by.get(logical).cloned().unwrap_or_default())).collect();
        if key == "filter" {
            (spec.filter, spec.filter_text, spec.filter_type_by) = (node, text, kept);
        } else {
            (spec.target_filter, spec.target_filter_text, spec.target_filter_type_by) = (node, text, kept);
        }
    }
    if let Some(id_list) = action.get("rowSet").map(|row_set| list_at(row_set, "idList")).filter(|said| !said.is_empty()) {
        if kind != CHECK_ROW_COMPARE {
            ctx.problem("error", "rows", "a set of rows is of a row comparison: a row count counts its two tables whole");
        } else {
            spec.row_set = Some(id_list.iter().map(|one| text_of(one).to_lowercase()).collect());
        }
    }
    if kind == CHECK_ROW_COUNT {
        spec.read_source = filter_column_list(&spec.filter).iter().filter(|logical| source_type.contains_key(*logical)).map(|logical| read_of(&source_table, logical, false)).collect();
        spec.read_target = filter_column_list(&spec.target_filter).iter().filter(|logical| target_type.contains_key(*logical)).map(|logical| read_of(&target_table, logical, false)).collect();
        unreadable_check(&spec, &mut ctx);
        return finish(spec, &ctx, left_out);
    }
    if kind != CHECK_ROW_COMPARE {
        ctx.problem("error", "", format!("an action is one of {CHECK_ROW_COMPARE}, {CHECK_ROW_COUNT}, not {kind}"));
        return Err(left_out("what it checks is not known", false));
    }
    // how a row of the source finds its row of the target
    ctx.effect = "action";
    let identify = identify_compile(&spec.identify_said, &source_table, &target_table, &mut ctx);
    // how each column of the pair is judged the same
    ctx.effect = "rule";
    for (index, rule) in list_at(action, "columnList").iter().enumerate() {
        let missing_before = ctx.missing_list.len();
        let rule = rule_translate(rule, plan_run, &mut ctx);
        match rule_compile(&rule, index, &source_table, &target_table, registry, plan_run, &mut ctx) {
            Some(compiled) => spec.column_list.push(compiled),
            None => {
                if ctx.missing_list.len() > missing_before {
                    // what it needs is not there: the rule is left out, not compared, and said with why
                    let why = ctx.missing_list.last().map(|(_, why)| why.clone()).unwrap_or_default();
                    spec.left_out_list.push(json!({ "index": index, "source": rule.get("source"), "target": rule.get("target"),
                                                    "compare": Some(text_at(&rule, "compare")).filter(|said| !said.is_empty()).unwrap_or("same"), "why": why }));
                }
            }
        }
    }
    ctx.effect = "action";
    if !spec.column_list.iter().any(|column| column.is_judged) && ctx.error_count == 0 && ctx.action_left_out_why().is_none() {
        ctx.problem("warning", "", "no column is compared: a row is only looked for in the target");
    }
    if let Some(identify) = identify {
        spec.identify = identify;
        (spec.read_source, spec.read_target) = read_list_of(&spec, &source_table, &target_table);
        unreadable_check(&spec, &mut ctx);
        return finish(spec, &ctx, left_out);
    }
    if ctx.error_count > 0 {
        return Err(left_out("the plan says it wrongly", false));
    }
    let why = ctx.action_left_out_why().unwrap_or("how its rows are found is not complete").to_string();
    Err(left_out(&why, false))
}

fn finish(spec: ActionSpec, ctx: &Context, left_out: impl Fn(&str, bool) -> LeftOut) -> Result<ActionSpec, LeftOut> {
    if ctx.error_count > 0 {
        return Err(left_out("the plan says it wrongly", false));
    }
    match ctx.action_left_out_why() {
        Some(why) => Err(left_out(why, false)),
        None => Ok(spec),
    }
}

/// a column no row answers, still read (by the key, a filter, a step looking at another column; a
/// column compared is left out as it is compiled): an error, or every batch of the action fails
fn unreadable_check(spec: &ActionSpec, ctx: &mut Context) {
    for (side, table, read_list) in [("source", &spec.source, &spec.read_source), ("target", &spec.target, &spec.read_target)] {
        for one in read_list {
            let unreadable = column_unreadable_reason(table.column(&one.logical));
            if !unreadable.is_empty() {
                ctx.problem("error", &one.logical, format!("the {side} column {} is read (by the key, a filter or a step) and cannot be: {unreadable}", one.logical));
            }
        }
    }
}

fn read_of(table: &TableDef, logical: &str, is_name_wanted: bool) -> ReadColumn {
    let is_lookup = table.column(logical).is_some_and(|column| is_lookup_type(&column.kind));
    ReadColumn { logical: logical.to_string(), is_lookup, is_name_wanted: is_name_wanted && is_lookup }
}

/// the columns read of each side: those a rule compares (a lookup with its name where a rule wants
/// it), those a pipeline looks at beside its value, those of the key, those of the filter
fn read_list_of(spec: &ActionSpec, source_table: &TableDef, target_table: &TableDef) -> (Vec<ReadColumn>, Vec<ReadColumn>) {
    let mut wanted: [Vec<(String, bool)>; 2] = [Vec::new(), Vec::new()];
    let mut add = |side: usize, logical: &str, is_name: bool| {
        if logical.is_empty() {
            return;
        }
        match wanted[side].iter_mut().find(|(name, _)| name == logical) {
            Some(found) => found.1 = found.1 || is_name,
            None => wanted[side].push((logical.to_string(), is_name)),
        }
    };
    for column in spec.column_list.iter().filter(|column| column.is_judged) {
        let is_name = column.lookup.as_ref().is_some_and(|lookup| lookup.by == "name" || lookup.is_name_checked);
        add(0, column.source.as_deref().unwrap_or(""), is_name);
        add(1, column.target.as_deref().unwrap_or(""), is_name);
        let named = if column.match_tree.is_null() {
            [step_list_column_list(&column.step_list), step_list_column_list(&column.target_step_list)]
        } else {
            pipeline_column_list(&json!({ "match": column.match_tree }))
        };
        for (side, list) in named.iter().enumerate() {
            for logical in list {
                add(side, logical, false);
            }
        }
    }
    for pair in spec.identify.pair_list() {
        add(0, &pair.source, false);
        add(1, &pair.target, false);
        for logical in step_list_column_list(&pair.step_list) {
            add(0, &logical, false);
        }
    }
    for logical in filter_column_list(&spec.filter) {
        add(0, &logical, false);
    }
    for logical in filter_column_list(&spec.target_filter) {
        add(1, &logical, false);
    }
    let read = |table: &TableDef, list: &[(String, bool)]| -> Vec<ReadColumn> {
        list.iter().filter(|(logical, _)| table.column(logical).is_some() && *logical != table.primary_id).map(|(logical, is_name)| read_of(table, logical, *is_name)).collect()
    };
    (read(source_table, &wanted[0]), read(target_table, &wanted[1]))
}

// ---------- how a row finds its row

fn step_list_compile(step_list: &[Value], column_type: &str, column: &str, ctx: &mut Context) -> Vec<Value> {
    let mut out = Vec::new();
    let mut type_class = type_class_of(column_type);
    for step in step_list {
        if let Some(problem) = step_check(step) {
            ctx.problem("error", column, problem);
        }
        if let Some(warning) = step_type_problem(step, type_class) {
            ctx.problem("warning", column, warning);
        }
        type_class = step_type_class_after(step, type_class);
        out.push(step.clone());
    }
    out
}

fn identify_pair_compile(one: &Value, source_table: &TableDef, target_table: &TableDef, ctx: &mut Context) -> Option<IdentifyPair> {
    let (source, target) = (text_at(one, "source"), text_at(one, "target"));
    if source.is_empty() || target.is_empty() {
        ctx.problem("error", "key", "a pair of columns a row is found by names a source column and a target column");
        return None;
    }
    let (source_column, target_column) = (source_table.column(source), target_table.column(target));
    if source_column.is_none() {
        ctx.missing("key", format!("the source table has no column {source}"));
    }
    if target_column.is_none() {
        ctx.missing("key", format!("the target table has no column {target}"));
    }
    let (source_column, target_column) = (source_column?, target_column?);
    Some(IdentifyPair {
        source: source.to_string(),
        target: target.to_string(),
        step_list: step_list_compile(list_at(one, "stepList"), &source_column.kind, "key", ctx),
        is_source_lookup: is_lookup_type(&source_column.kind),
        is_target_lookup: is_lookup_type(&target_column.kind),
    })
}

fn expression_compile(node: &Value, pair_list: &mut Vec<IdentifyPair>, is_ok: &mut bool, source_table: &TableDef, target_table: &TableDef, ctx: &mut Context) -> ExprNode {
    if logic::is_empty(node) {
        return ExprNode::Nothing;
    }
    if !logic::is_group(node) {
        return match identify_pair_compile(node, source_table, target_table, ctx) {
            Some(pair) => {
                pair_list.push(pair);
                ExprNode::Leaf(pair_list.len() - 1)
            }
            None => {
                *is_ok = false;
                ExprNode::Nothing
            }
        };
    }
    let mut item_list: Vec<ExprNode> = list_at(node, "itemList").iter().map(|item| expression_compile(item, pair_list, is_ok, source_table, target_table, ctx)).collect();
    match logic::op_of(node) {
        "and" => ExprNode::And(item_list),
        "or" => ExprNode::Or(item_list),
        _ => ExprNode::Not(Box::new(item_list.pop().unwrap_or(ExprNode::Nothing))),
    }
}

/// how a row finds its row, as a batch runs it; None when it cannot (said: a column not there
/// leaves the action out, a form written wrongly is an error)
fn identify_compile(identify: &Value, source_table: &TableDef, target_table: &TableDef, ctx: &mut Context) -> Option<Identify> {
    match Some(text_at(identify, "by")).filter(|said| !said.is_empty()).unwrap_or("guid") {
        "guid" => Some(Identify::Guid),
        "expression" => {
            let expression = identify.get("expression").cloned().unwrap_or(Value::Null);
            let form_list = logic::check(&expression, &mut |_| Vec::new(), "the expression a row is found by");
            let is_wrong = form_list.iter().any(|one| one.level == "error");
            for one in form_list {
                ctx.problem(one.level, "key", one.message);
            }
            if is_wrong {
                return None;
            }
            if logic::leaf_list(&expression).is_empty() {
                ctx.problem("error", "key", "rows found by an expression name at least one pair of columns");
                return None;
            }
            let mut pair_list = Vec::new();
            let mut is_ok = true;
            let tree = expression_compile(&expression, &mut pair_list, &mut is_ok, source_table, target_table, ctx);
            if is_ok { Some(Identify::Expression { tree, pair_list }) } else { None }
        }
        "key" => {
            let said = list_at(identify, "columnList");
            if said.is_empty() {
                ctx.problem("error", "key", "rows found by a key name the columns of the key");
                return None;
            }
            let pair_list: Vec<Option<IdentifyPair>> = said.iter().map(|one| identify_pair_compile(one, source_table, target_table, ctx)).collect();
            if pair_list.iter().all(Option::is_some) { Some(Identify::Key(pair_list.into_iter().flatten().collect())) } else { None }
        }
        other => {
            ctx.problem("error", "key", format!("the row of the target is found by one of guid, key, expression, not {other}"));
            None
        }
    }
}

// ---------- column rules

/// whether the pairs of columns of the records a lookup refers to are none, or not all named
fn match_is_open(node: &Value) -> bool {
    let leaf_list = logic::leaf_list(node);
    leaf_list.is_empty() || leaf_list.iter().any(|leaf| text_at(leaf, "source").is_empty() || text_at(leaf, "target").is_empty())
}

/// A rule of the format as it is compiled. What it lacks before it can be compared is kept as not
/// compared, with why, and said: the plan is never refused for it (as the Migration check takes it in)
fn rule_translate(rule: &Value, plan_run: &Value, ctx: &mut Context) -> Value {
    let column = Some(text_at(rule, "source")).filter(|said| !said.is_empty()).unwrap_or(text_at(rule, "target")).to_string();
    let compare = Some(text_at(rule, "compare")).filter(|said| !said.is_empty()).unwrap_or("same");
    let ignored = |reason: String, said: &str, ctx: &mut Context| -> Value {
        ctx.problem("warning", &column, format!("the rule {said}"));
        let mut out = Map::new();
        for key in ["source", "target", "note"] {
            if truthy(rule.get(key)) {
                out.insert(key.into(), rule[key].clone());
            }
        }
        out.insert("compare".into(), json!("ignore"));
        out.insert("reason".into(), json!(reason));
        Value::Object(out)
    };
    if compare != "ignore" && text_at(rule, "target").is_empty() {
        return ignored(REASON_TARGET_NONE.into(), "names no column of the target: kept as not compared", ctx);
    }
    if compare == "lookup" && text_at(&rule["lookup"], "by") == "record" && match_is_open(&rule["lookup"]["match"]) {
        return ignored(REASON_RECORD_OPEN.into(), "compares the records its lookup refers to without naming their columns: kept as not compared", ctx);
    }
    if compare == "choice" && text_at(&rule["choice"], "by") == "map" {
        let said = &rule["choice"]["map"];
        let map_id = text_at(said, "ref");
        if !map_id.is_empty() && !list_at(plan_run, "choiceMapList").iter().any(|mapping| text_at(mapping, "id") == map_id) {
            let name = Some(text_at(said, "name")).filter(|name| !name.is_empty()).unwrap_or(map_id).to_string();
            return ignored(
                format!("not compared: the option set mapping {name} it went through was not in the plan file"),
                &format!("goes through the option set mapping {name}, which the plan file does not hold: kept as not compared"),
                ctx,
            );
        }
    }
    rule.clone()
}

fn label_map(choice: &Value) -> Value {
    let mut out = Map::new();
    for option in list_at(choice, "optionList") {
        out.insert(text_of(&option["value"]), json!(text_at(option, "label")));
    }
    Value::Object(out)
}

/// the option set mapping a rule goes through: (its name, its pairs, onMissing, the option set each side names)
fn choice_map_of(reference: &Value, plan_run: &Value) -> Option<(String, Vec<Value>, String, [String; 2])> {
    let map_id = text_at(reference, "ref");
    if !map_id.is_empty() {
        let mapping = list_at(plan_run, "choiceMapList").iter().find(|mapping| text_at(mapping, "id") == map_id)?;
        let name = Some(text_at(mapping, "name")).filter(|name| !name.is_empty()).unwrap_or(map_id).to_string();
        return Some((
            name,
            list_at(mapping, "optionList").to_vec(),
            Some(text_at(mapping, "onMissing")).filter(|said| !said.is_empty()).unwrap_or("fail").to_string(),
            [text_at(&mapping["source"], "choice").to_string(), text_at(&mapping["target"], "choice").to_string()],
        ));
    }
    if reference.is_object() {
        return Some((
            "its own map".into(),
            list_at(reference, "optionList").to_vec(),
            Some(text_at(reference, "onMissing")).filter(|said| !said.is_empty()).unwrap_or("fail").to_string(),
            [String::new(), String::new()],
        ));
    }
    None
}

/// what a rule compared through steps is compiled against: the tables and the option sets the plan describes
struct RulePipeline<'a, 'b> {
    source_table: &'a TableDef,
    target_table: &'a TableDef,
    registry: &'a Registry,
    column: &'a str,
    ctx: &'a mut Context<'b>,
}

impl PipelineHost for RulePipeline<'_, '_> {
    fn column_get(&self, side: &str, logical: &str) -> Option<Value> {
        let table = if side == "source" { self.source_table } else { self.target_table };
        table.column(logical).and_then(|column| serde_json::to_value(column).ok())
    }

    fn table_get(&mut self, side: &str, logical: &str) -> Option<Value> {
        self.registry.side(side).table_said(logical).cloned()
    }

    fn choice_get(&self, side: &str, name: &str) -> Option<Value> {
        self.registry.side(side).choice_by.get(name).cloned()
    }

    fn problem_add(&mut self, level: &str, message: String) {
        self.ctx.problem(level, self.column, message);
    }

    fn missing_add(&mut self, kind: &str, message: String, detail: Vec<(&str, Value)>) {
        // a plan file is not the place to copy a table into: what it lacks is said
        let message = if kind == "table-missing" {
            let said = |key: &str| detail.iter().find(|(one, _)| *one == key).map(|(_, value)| text_of(value)).unwrap_or_default();
            format!("the table {} a {} lookup refers to is not described in the plan (referredList of the action)", said("table"), said("side"))
        } else {
            message
        };
        self.ctx.missing(self.column, message);
    }
}

/// a rule as a batch runs it; None when it cannot be compiled (the problem is said)
fn rule_compile(rule: &Value, index: usize, source_table: &TableDef, target_table: &TableDef, registry: &Registry, plan_run: &Value, ctx: &mut Context) -> Option<ColumnRule> {
    let compare = Some(text_at(rule, "compare")).filter(|said| !said.is_empty()).unwrap_or("same").to_string();
    let source = Some(text_at(rule, "source")).filter(|said| !said.is_empty()).map(str::to_string);
    let target = Some(text_at(rule, "target")).filter(|said| !said.is_empty()).map(str::to_string);
    let column = source.clone().or_else(|| target.clone()).unwrap_or_default();
    let source_column = source.as_deref().and_then(|logical| source_table.column(logical));
    let target_column = target.as_deref().and_then(|logical| target_table.column(logical));
    let name_of = |found: Option<&ColumnDef>, said: &Option<String>| found.map(|one| one.name.clone()).filter(|name| !name.is_empty()).or_else(|| said.clone()).unwrap_or_default();
    let reason = text_at(rule, "reason").to_string();
    let mut out = ColumnRule {
        id: format!("c{index}"),
        source_name: name_of(source_column, &source),
        target_name: name_of(target_column, &target),
        source: source.clone(),
        target: target.clone(),
        compare: compare.clone(),
        is_judged: true,
        step_list: Vec::new(),
        target_step_list: Vec::new(),
        kind: target_column.map(|one| one.kind.clone()).unwrap_or_default(),
        lookup: None,
        match_tree: Value::Null,
        record_read: Vec::new(),
        label: String::new(),
        reason: reason.clone(),
    };
    let ignored = |mut out: ColumnRule, label: String| -> Option<ColumnRule> {
        out.is_judged = false;
        out.step_list = vec![json!({ "op": "abandon" })];
        out.label = label;
        Some(out)
    };
    if compare == "ignore" {
        return ignored(out, if reason.is_empty() { "not compared".into() } else { format!("not compared: {reason}") });
    }
    if let (Some(logical), None) = (&source, source_column) {
        ctx.missing(&column, format!("the source table has no column {logical}"));
        return None;
    }
    let Some(target_logical) = &target else {
        ctx.problem("error", &column, format!("compared ({compare}), the column names its target column"));
        return None;
    };
    let Some(target_column) = target_column else {
        ctx.missing(&column, format!("the target table has no column {target_logical}"));
        return None;
    };
    // a column a row never answers cannot be compared (a $select naming it is refused whole): the rule
    // is compiled as not compared and said, the rest of the action still is
    for (side, found) in [("source", source_column), ("target", Some(target_column))] {
        let unreadable = column_unreadable_reason(found);
        if !unreadable.is_empty() {
            ctx.problem("warning", &column, format!("the {side} column {} cannot be read ({unreadable}): not compared", found.map(|one| one.logical.as_str()).unwrap_or("")));
            out.reason = unreadable.to_string();
            return ignored(out, format!("not compared: {unreadable}"));
        }
    }
    if compare == "same" {
        let Some(source_column) = source_column else {
            ctx.problem("error", &column, "the same value of which column? The rule names no source column");
            return None;
        };
        if !type_compatible(&source_column.kind, &target_column.kind) {
            ctx.problem("warning", &column, format!("{} against {}: the values may never be the same", source_column.kind, target_column.kind));
        }
        out.label = "the same value".into();
        return Some(out);
    }
    if compare == "pipeline" {
        if step_list_is_abandoned(list_at(rule, "stepList")) {
            out.step_list = step_list_compile(list_at(rule, "stepList"), source_column.map(|one| one.kind.as_str()).unwrap_or(""), &column, ctx);
            out.is_judged = false;
            out.label = "not compared".into();
            return Some(out);
        }
        let compiled = pipeline_compile(rule, &mut RulePipeline { source_table, target_table, registry, column: &column, ctx })?;
        out.step_list = compiled.step_list.as_array().cloned().unwrap_or_default();
        out.target_step_list = compiled.target_step_list.as_array().cloned().unwrap_or_default();
        if let Some((match_tree, record_read, label)) = compiled.expression {
            out.match_tree = match_tree;
            out.record_read = record_read_of(&record_read);
            out.label = label;
            return Some(out);
        }
        let mut label = step_list_text(&out.step_list);
        if label.is_empty() {
            label = "the same value".into();
        }
        if !out.target_step_list.is_empty() {
            label = format!("{label} = {} of the target", step_list_text(&out.target_step_list));
        }
        out.label = label;
        return Some(out);
    }
    let Some(source_column) = source_column else {
        ctx.problem("error", &column, format!("compared ({compare}), the column names its source column"));
        return None;
    };
    let (is_source_lookup, is_target_lookup) = (is_lookup_type(&source_column.kind), is_lookup_type(&target_column.kind));
    if compare == "lookup" {
        let said = &rule["lookup"];
        let by = Some(text_at(said, "by")).filter(|by| !by.is_empty()).unwrap_or("id").to_string();
        let mut is_name_checked = truthy(said.get("isNameChecked"));
        if !(is_source_lookup && is_target_lookup) {
            let is_name = by == "name" || is_name_checked;
            ctx.problem(if is_name { "error" } else { "warning" }, &column, format!("not a lookup on both sides: {}", if is_name { "a name is only known of a lookup" } else { "compared as a value" }));
            if is_name {
                return None;
            }
        }
        out.kind = "Lookup".into();
        if by == "record" {
            let record = lookup_record_compile(said, source_column, target_column, &column, registry, ctx)?;
            out.label = format!("the same values in the records referred to: {}", record.match_text);
            out.lookup = Some(LookupSpec { by, is_name_checked: false, record: Some(record) });
            return Some(out);
        }
        if by == "name" {
            is_name_checked = false;
        }
        out.label = if by == "name" { "the same name" } else if is_name_checked { "the same record (id and name)" } else { "the same record (id)" }.to_string();
        out.lookup = Some(LookupSpec { by, is_name_checked, record: None });
        return Some(out);
    }
    // an option set column
    let said = &rule["choice"];
    let by = Some(text_at(said, "by")).filter(|by| !by.is_empty()).unwrap_or("value");
    if by == "value" {
        out.label = "the same option value".into();
        return Some(out);
    }
    let source_choice = registry.source.choice_by.get(&source_column.choice).filter(|_| !source_column.choice.is_empty());
    let target_choice = registry.target.choice_by.get(&target_column.choice).filter(|_| !target_column.choice.is_empty());
    if by == "label" {
        for (side, found_column, found) in [("source", source_column, source_choice), ("target", target_column, target_choice)] {
            if found.is_none() {
                if found_column.choice.is_empty() {
                    ctx.problem("error", &column, format!("the {side} column {} uses no option set: it has no labels", found_column.logical));
                } else {
                    ctx.missing(&column, format!("the option set {} of the {side} column is not defined: its labels are not known", found_column.choice));
                }
            }
        }
        let (source_choice, target_choice) = (source_choice?, target_choice?);
        out.kind = String::new();
        out.label = "the same label".into();
        out.step_list = vec![json!({ "op": "map", "name": "label", "map": label_map(source_choice), "onMissing": "keep" })];
        out.target_step_list = vec![json!({ "op": "map", "name": "label", "map": label_map(target_choice), "onMissing": "keep" })];
        return Some(out);
    }
    let Some((name, pair_list, on_missing, named)) = choice_map_of(&said["map"], plan_run) else {
        ctx.problem("error", &column, "an option set column compared through a map names the map");
        return None;
    };
    for (side, found_column, named) in [("source", source_column, &named[0]), ("target", target_column, &named[1])] {
        if !named.is_empty() && !found_column.choice.is_empty() && *named != found_column.choice {
            ctx.problem("warning", &column, format!("the map {name} is of the option set {named}, the {side} column uses {}", found_column.choice));
        }
    }
    if let Some(target_choice) = target_choice {
        let value_list: Vec<&Value> = list_at(target_choice, "optionList").iter().map(|option| &option["value"]).collect();
        let lacking: Vec<String> = pair_list.iter().map(|pair| &pair["target"]).filter(|value| !value.is_null() && !value_list.contains(value)).map(text_of).collect();
        if !lacking.is_empty() {
            ctx.problem("warning", &column, format!("the map writes values the option set of the target lacks: {}", lacking.iter().take(6).cloned().collect::<Vec<_>>().join(", ")));
        }
    }
    let mut table = Map::new();
    for pair in &pair_list {
        table.insert(text_of(&pair["source"]), pair["target"].clone());
    }
    out.label = format!("through the option set map {name}");
    out.step_list = vec![json!({ "op": "map", "name": name, "map": table, "onMissing": on_missing })];
    Some(out)
}

/// a lookup compared by the records it refers to: the table of each side (the one its lookup refers
/// to, or the one said of a lookup of several), the expression with every leaf a column of each,
/// what is read of each record
fn lookup_record_compile(said: &Value, source_column: &ColumnDef, target_column: &ColumnDef, column: &str, registry: &Registry, ctx: &mut Context) -> Option<RecordSpec> {
    let mut table_of: Vec<TableDef> = Vec::new();
    for (side, found_column) in [("source", source_column), ("target", target_column)] {
        let named = Some(text_at(&said["table"], side)).filter(|name| !name.is_empty()).map(str::to_string).or_else(|| found_column.target_list.first().cloned()).unwrap_or_default();
        if named.is_empty() {
            ctx.problem("error", column, format!("the {side} column does not say which table it refers to (no targetList): name it (lookup.table.{side})"));
            return None;
        }
        if !found_column.target_list.is_empty() && !found_column.target_list.contains(&named) {
            ctx.problem("warning", column, format!("the {side} column refers to {}, and its records are looked for in {named}", found_column.target_list.join(", ")));
        } else if found_column.target_list.len() > 1 {
            ctx.problem("note", column, format!("the {side} column refers to several tables ({}): its records are looked for in {named} alone", found_column.target_list.join(", ")));
        }
        match registry.side(side).table(&named) {
            Some(table) => table_of.push(table),
            None => {
                ctx.missing(column, format!("the table {named} the {side} column refers to is not described in the plan (referredList of the action)"));
                return None;
            }
        }
    }
    let match_said = &said["match"];
    if logic::is_empty(match_said) {
        ctx.problem("error", column, "a lookup compared by the records it refers to says which of their columns hold the same values");
        return None;
    }
    let mut is_ok = true;
    let match_tree = logic::map(match_said, &mut |leaf| {
        let (source, target) = (text_at(leaf, "source"), text_at(leaf, "target"));
        if source.is_empty() || target.is_empty() {
            ctx.problem("error", column, "a pair of columns of the records referred to names a column of each");
            is_ok = false;
            return leaf.clone();
        }
        let found = [table_of[0].column(source), table_of[1].column(target)];
        for (index, side) in ["source", "target"].iter().enumerate() {
            let logical = if index == 0 { source } else { target };
            match found[index] {
                None => {
                    ctx.missing(column, format!("the {side} record's table {} has no column {logical}", table_of[index].logical));
                    is_ok = false;
                }
                Some(one) => {
                    let unreadable = column_unreadable_reason(Some(one));
                    if !unreadable.is_empty() {
                        // read of every record referred to, as a key is: the records cannot be held together without it
                        ctx.problem("error", column, format!("the column {logical} of the {side} record's table {} is read to hold the records together and cannot be: {unreadable}", table_of[index].logical));
                        is_ok = false;
                    }
                }
            }
        }
        if let (Some(a), Some(b)) = (found[0], found[1]) {
            if !type_compatible(&a.kind, &b.kind) {
                ctx.problem("warning", column, format!("{source} ({}) against {target} ({}): the values may never be the same", a.kind, b.kind));
            }
        }
        json!({ "source": source, "target": target, "kind": found[1].map(|one| one.kind.as_str()).unwrap_or("") })
    });
    if !is_ok {
        return None;
    }
    let read_of_side = |key: &str, table: &TableDef| -> Vec<ReadColumn> {
        let mut out: Vec<ReadColumn> = Vec::new();
        for leaf in logic::leaf_list(&match_tree) {
            let logical = text_at(leaf, key);
            if !out.iter().any(|one| one.logical == logical) {
                out.push(read_of(table, logical, false));
            }
        }
        out
    };
    let match_text = logic::text(&match_tree, &|leaf| {
        let (source, target) = (text_at(leaf, "source"), text_at(leaf, "target"));
        if source == target { source.to_string() } else { format!("{source} = {target}") }
    });
    Some(RecordSpec {
        source_read: read_of_side("source", &table_of[0]),
        target_read: read_of_side("target", &table_of[1]),
        source_table: table_of[0].clone(),
        target_table: table_of[1].clone(),
        match_tree,
        match_text,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::format::resource_check;

    fn table(logical: &str, column_list: Value) -> Value {
        json!({ "logical": logical, "name": logical, "entitySet": format!("{logical}s"), "primaryId": format!("{logical}id"), "columnList": column_list })
    }

    fn plan_of(action_list: Value) -> Value {
        let resource = resource_check(
            &json!({ "kind": "versioned-plan", "id": "p1", "name": "P", "versionList": [{ "plan": { "name": "P", "source": { "name": "L" }, "target": { "name": "C" }, "option": { "batchSize": 50 }, "actionList": action_list } }] }),
            "",
        )
        .unwrap();
        let body = &resource["versionList"][0]["plan"];
        json!({ "format": "dmt.check-exec-plan/1", "plan": { "kind": "versioned-plan", "id": "p1", "name": "P" }, "version": null,
                "source": body["source"], "target": body["target"], "option": body["option"], "actionList": body["actionList"], "choiceMapList": [] })
    }

    fn member_columns() -> Value {
        json!([
            { "logical": "new_memberid", "type": "Uniqueidentifier" }, { "logical": "new_name", "type": "String" }, { "logical": "new_code", "type": "String" },
            { "logical": "new_areaid", "type": "Lookup", "targetList": ["new_area"] }, { "logical": "new_kind", "type": "Picklist", "choice": "new_kind" },
            { "logical": "to", "type": "PartyList" }, { "logical": "statecode", "type": "State" },
        ])
    }

    fn member_action(more: Value) -> Value {
        let mut action = json!({
            "id": "a1", "name": "Members",
            "source": { "table": table("new_member", member_columns()), "choiceList": [{ "name": "new_kind", "optionList": [{ "value": 1, "label": "A" }] }] },
            "target": { "table": table("new_member", member_columns()), "choiceList": [{ "name": "new_kind", "optionList": [{ "value": 10, "label": "A" }] }] },
        });
        for (key, value) in more.as_object().unwrap() {
            action[key] = value.clone();
        }
        action
    }

    #[test]
    fn an_action_is_compiled_into_what_a_batch_runs() {
        let plan = plan_of(json!([member_action(json!({
            "filter": { "column": "statecode", "op": "eq", "value": 0 },
            "columnList": [
                { "source": "new_name", "target": "new_name", "compare": "pipeline", "stepList": [{ "op": "trim" }, { "op": "format", "template": "{new_code}:{value}" }] },
                { "source": "new_areaid", "target": "new_areaid", "compare": "lookup", "lookup": { "by": "name" } },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "label" } },
                { "source": "new_kind", "target": "new_kind", "compare": "choice", "choice": { "by": "map", "map": { "optionList": [{ "source": 1, "target": 10 }], "onMissing": "null" } } },
                { "source": "to", "target": "to" },
                { "source": "new_code", "compare": "ignore", "reason": "kept apart" },
                { "source": "gone", "target": "new_name" },
            ],
        }))]));
        let compiled = plan_compile(&plan);
        assert_eq!(compiled.error_count(), 0, "{:?}", compiled.problem_list);
        let spec = &compiled.action_list[0];
        assert_eq!(spec.batch_size, 50);
        assert_eq!(spec.column_list.len(), 6);
        assert_eq!(spec.left_out_list.len(), 1);
        assert_eq!(spec.left_out_list[0]["why"], "the source table has no column gone");
        // a party list is never read: compiled as not compared, said
        assert!(!spec.column_list[4].is_judged);
        assert!(compiled.problem_list.iter().any(|one| one.message.contains("cannot be read")));
        assert_eq!(spec.column_list[2].step_list[0]["map"], json!({ "1": "A" }));
        assert_eq!(spec.column_list[3].step_list[0]["onMissing"], "null");
        let read: Vec<&str> = spec.read_source.iter().map(|one| one.logical.as_str()).collect();
        assert_eq!(read, vec!["new_name", "new_code", "new_areaid", "new_kind", "statecode"]);
        assert!(spec.read_source[2].is_lookup && spec.read_source[2].is_name_wanted);
        assert!(!spec.read_source[0].is_lookup);
    }

    #[test]
    fn what_cannot_be_judged_is_left_out_and_what_is_wrong_is_an_error() {
        // a column of the key not there: the action is left out, the other runs
        let plan = plan_of(json!([
            member_action(json!({ "identify": { "by": "key", "columnList": [{ "source": "gone", "target": "new_code" }] } })),
            member_action(json!({ "id": "a2", "name": "Second", "columnList": [{ "source": "new_name", "target": "new_name" }] })),
            member_action(json!({ "id": "a3", "name": "Off", "isDisabled": true })),
            { "id": "a4", "name": "No table", "source": {}, "target": {} },
        ]));
        let compiled = plan_compile(&plan);
        assert_eq!(compiled.error_count(), 0);
        assert_eq!(compiled.action_list.len(), 1);
        assert_eq!(compiled.action_list[0].id, "a2");
        assert_eq!(compiled.action_list[0].order, 1);
        assert_eq!(compiled.left_out_list.len(), 3);
        assert_eq!(compiled.left_out_list[0].why, "the source table has no column gone");
        assert!(compiled.left_out_list[1].is_disabled);
        // a key of no column, a step lacking its parameter, a key on a party list: errors of the plan
        for more in [
            json!({ "identify": { "by": "key", "columnList": [] } }),
            json!({ "identify": { "by": "expression", "expression": { "op": "and", "itemList": [] } } }),
            json!({ "identify": { "by": "key", "columnList": [{ "source": "to", "target": "to" }] } }),
            json!({ "filter": { "column": "statecode", "op": "eq" } }),
            json!({ "columnList": [{ "target": "new_name", "compare": "pipeline", "stepList": [{ "op": "trim" }] }] }),
        ] {
            let compiled = plan_compile(&plan_of(json!([member_action(more.clone())])));
            assert!(compiled.error_count() > 0, "{more}");
        }
    }

    #[test]
    fn rows_found_by_an_expression_keep_its_tree() {
        let plan = plan_of(json!([member_action(json!({
            "identify": { "by": "expression", "expression": { "op": "and", "itemList": [
                { "source": "new_code", "target": "new_code" }, { "op": "not", "itemList": [{ "source": "new_name", "target": "new_name", "stepList": [{ "op": "trim" }] }] } ] } },
        }))]));
        let compiled = plan_compile(&plan);
        assert_eq!(compiled.error_count(), 0, "{:?}", compiled.problem_list);
        let Identify::Expression { tree, pair_list } = &compiled.action_list[0].identify else { panic!("no expression") };
        assert_eq!(pair_list.len(), 2);
        assert!(matches!(tree, ExprNode::And(items) if matches!(items[1], ExprNode::Not(_))));
    }

    #[test]
    fn a_lookup_by_record_reads_the_tables_referred_to() {
        let area = table("new_area", json!([{ "logical": "new_areaid", "type": "Uniqueidentifier" }, { "logical": "new_code", "type": "String" }]));
        let mut action = member_action(json!({
            "columnList": [{ "source": "new_areaid", "target": "new_areaid", "compare": "lookup", "lookup": { "by": "record", "match": { "source": "new_code", "target": "new_code" } } }],
        }));
        action["source"]["referredList"] = json!([area]);
        let compiled = plan_compile(&plan_of(json!([action.clone()])));
        // the target does not describe the table referred to: the rule is left out
        assert_eq!(compiled.action_list[0].column_list.len(), 0);
        assert_eq!(compiled.action_list[0].left_out_list.len(), 1);
        action["target"]["referredList"] = json!([area]);
        let compiled = plan_compile(&plan_of(json!([action])));
        let record = compiled.action_list[0].column_list[0].lookup.as_ref().unwrap().record.as_ref().unwrap();
        assert_eq!(record.match_text, "new_code");
        assert_eq!(record.source_read[0].logical, "new_code");
    }
}
