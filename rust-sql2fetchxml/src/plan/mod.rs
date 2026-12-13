//! The plan of a T-SQL SELECT statement (doc/s2f_impl_tsql2csharp.md#the-plan), as python's
//! `dmt/sql2fetchxml/tsql_plan.py` makes it, step for step: the FetchXML queries that read its rows from
//! Dataverse, and the steps computed on what they answer.
//!
//! ```text
//! reads   each a FetchXML query, folded as far as FetchXML goes; a read may take the keys of the rows an
//!         earlier step answered (only the rows a join needs are read)
//! steps   in the order they run: read, filter, join, exists, split, window, group, pivot, select,
//!         distinct, order, top, output
//!
//! plan_build(...) -> Plan { parameterList, readList, stepList, columnList, nameColumnList }
//! ```
//!
//! The plan is data: what writes a program from it (csharp.rs, javascript.rs) decides nothing about the
//! query. What has no rule is a problem at its place (error: there is no plan), never a guess.
//!
//! What python holds by identity (its tables, its reads, its steps, the scopes of its SELECTs) is kept in
//! lists here and named by its place there. Start reading at Planner::block (block.rs).
//!
//! ```text
//! mod      the types, plan_build, and the nodes of the plan (python's functions at the end of its file)
//! block    one SELECT as steps; the SELECT list, ORDER BY
//! source   the tables of a SELECT: what each is, merged, pivoted, the metadata views written away
//! expr     names and expressions resolved: columns, variables, functions, windows, casts
//! read     the reads: folded joins and tests, keys, the FetchXML of each
//! step     the steps: filters, queries inside conditions, joins, splits, pivots, sub-plans
//! ```

mod block;
mod expr;
mod read;
mod source;
mod step;

use std::collections::{BTreeSet, HashMap, HashSet};

use regex::Regex;
use serde_json::{Map, Value, json};

use crate::node::{b, l, obj, s, so, t};
use crate::translate::{Fail, ProblemList, TableLookup};

pub const LABEL_SUFFIX: &str = "@label";
pub const LINK_ENTITY_MAX: i64 = 10;

pub type SrcId = usize;
pub type ReadId = usize;
pub type StepId = usize;
pub type ScopeId = usize;
type Step<T> = Result<T, Fail>;

/// the views of the database that hold metadata: the API has them as metadata, not as rows
const VIEW_ENTITY: [&str; 2] = ["entityview", "entitylogicalview"];
const VIEW_LABEL: [&str; 3] = ["stringmap", "stringmapbase", "filteredstringmap"];
const VIEW_METADATA_OTHER: [&str; 8] = [
    "attributeview", "attributelogicalview", "localizedlabelview", "optionsetview", "attributepicklistvalueview", "relationshipview", "entityrelationshipview", "entitykeyview",
];
/// columns that end in "name" and are columns of their own, not the label of another column
const NAME_COLUMN_OWN: [&str; 20] = [
    "name", "fullname", "firstname", "lastname", "middlename", "nickname", "surname", "domainname", "logicalname", "schemaname", "uniquename", "displayname", "filename", "username", "companyname",
    "yomifullname", "yomifirstname", "yomilastname", "yomimiddlename", "yominame",
];
/// the window functions that number the rows of a partition in the order OVER names
const WINDOW_NUMBER: [&str; 3] = ["row_number", "rank", "dense_rank"];

fn date_text_regex() -> &'static Regex {
    static FOUND: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    FOUND.get_or_init(|| Regex::new(r"^[\s\x{1c}-\x{1f}]*\d{4}[-/.]?\d{1,2}[-/.]?\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?)?[\s\x{1c}-\x{1f}]*$").expect("a date as a text"))
}

pub fn is_date_text(text: &str) -> bool {
    date_text_regex().is_match(text)
}

// ---------- the functions of T-SQL that have a rule (python's tsql_function.py)

/// name -> (fewest values, most values (-1: any), the method of Sql)
pub fn function_of(name: &str) -> Option<(i64, i64, &'static str)> {
    Some(match name {
        "left" => (2, 2, "Left"),
        "right" => (2, 2, "Right"),
        "len" => (1, 1, "Len"),
        "replace" => (3, 3, "Replace"),
        "upper" => (1, 1, "Upper"),
        "lower" => (1, 1, "Lower"),
        "ltrim" => (1, 1, "LTrim"),
        "rtrim" => (1, 1, "RTrim"),
        "trim" => (1, 1, "Trim"),
        "substring" => (3, 3, "Substring"),
        "charindex" => (2, 3, "CharIndex"),
        "concat" => (2, -1, "Concat"),
        "replicate" => (2, 2, "Replicate"),
        "space" => (1, 1, "Space"),
        "format" => (2, 2, "Format"),
        "reverse" => (1, 1, "Reverse"),
        "isnull" => (2, 2, "Coalesce"),
        "coalesce" => (1, -1, "Coalesce"),
        "nullif" => (2, 2, "NullIf"),
        "abs" => (1, 1, "Abs"),
        "round" => (2, 2, "Round"),
        "floor" => (1, 1, "Floor"),
        "ceiling" => (1, 1, "Ceiling"),
        "getdate" | "sysdatetime" | "current_timestamp" => (0, 0, "GetDate"),
        "getutcdate" | "sysutcdatetime" => (0, 0, "GetUtcDate"),
        "year" => (1, 1, "Year"),
        "month" => (1, 1, "Month"),
        "day" => (1, 1, "Day"),
        "eomonth" => (1, 1, "EoMonth"),
        "datefromparts" => (3, 3, "DateFromParts"),
        "dateadd" => (3, 3, "DateAdd"),
        "datediff" => (3, 3, "DateDiff"),
        "datepart" => (2, 2, "DatePart"),
        _ => return None,
    })
}

pub const DATE_FUNCTION: [&str; 3] = ["dateadd", "datediff", "datepart"];

/// the parts of a date as T-SQL names them, by the one name Sql.cs knows each by
pub fn date_part_of(name: &str) -> Option<&'static str> {
    Some(match name {
        "year" | "yy" | "yyyy" => "year",
        "quarter" | "qq" | "q" => "quarter",
        "month" | "mm" | "m" => "month",
        "dayofyear" | "dy" | "y" => "dayofyear",
        "day" | "dd" | "d" => "day",
        "week" | "wk" | "ww" => "week",
        "weekday" | "dw" | "w" => "weekday",
        "hour" | "hh" => "hour",
        "minute" | "mi" | "n" => "minute",
        "second" | "ss" | "s" => "second",
        "millisecond" | "ms" => "millisecond",
        _ => return None,
    })
}

/// the parts that are a length of time: adding one is undone by taking it away
pub const DATE_PART_FIXED: [&str; 6] = ["week", "day", "hour", "minute", "second", "millisecond"];
/// the functions that answer the same value all through a statement, with no column in them
pub const NOW_FUNCTION: [&str; 5] = ["getdate", "sysdatetime", "current_timestamp", "getutcdate", "sysutcdatetime"];

/// the aggregates, by the method of Sql computing each over the rows of a group
pub fn aggregate_method(name: &str) -> Option<&'static str> {
    Some(match name {
        "count" | "count_big" => "Count",
        "sum" => "Sum",
        "avg" => "Avg",
        "min" => "Min",
        "max" => "Max",
        _ => return None,
    })
}

pub const AGGREGATE_NAME: [&str; 6] = ["count", "count_big", "sum", "avg", "min", "max"];

/// the types CAST and CONVERT have a rule for (Sql.Cast)
pub const TYPE_TEXT: [&str; 7] = ["char", "varchar", "nchar", "nvarchar", "text", "ntext", "sysname"];
pub const TYPE_OTHER: [&str; 16] = [
    "int", "bigint", "smallint", "tinyint", "decimal", "numeric", "float", "real", "money", "smallmoney", "bit", "date", "datetime", "datetime2", "smalldatetime", "uniqueidentifier",
];
/// the styles of CONVERT a date is written by: each writes a date so that its texts sort as its dates do, in so many characters
pub fn date_style_sortable(style: i64) -> Option<i64> {
    match style {
        20 | 120 | 21 | 121 | 23 | 126 | 111 | 102 => Some(10),
        112 => Some(8),
        _ => None,
    }
}

pub fn is_date_style(style: i64) -> bool {
    matches!(style, 0 | 100 | 101 | 103 | 108 | 8 | 114 | 14 | 11 | 12) || date_style_sortable(style).is_some()
}

// ---------- the parts of a plan

/// a table of a SELECT: a table of Dataverse (entity), the rows of another SELECT (sub: a common table
/// expression, a query in FROM, a PIVOT), the parts of a text (split), the rows of a query inside a
/// condition (exists), or a view of the database holding metadata, written away (meta-entity, meta-label)
#[derive(Clone, Debug)]
pub struct Source {
    pub node: Value,
    pub join: Option<Value>,
    pub alias: String,
    pub key: String,
    /// what its ON says, AND taken apart; without the tests an inner join makes of the tables before it
    pub on_list: Vec<Value>,
    pub kind: String,
    /// entity: its logical name
    pub table: String,
    /// what a comment beside it calls it
    pub label: String,
    pub sub_select: Option<Value>,
    /// the key of the common table expression it reads
    pub cte: Option<String>,
    pub pivot: Option<Value>,
    pub is_merged: bool,
    /// the columns a query in FROM read as its table names besides its own: name -> expression
    pub column_by_name: Map<String, Value>,
    /// entity: the name of the table as the statement writes it, in small letters
    pub raw: String,
    pub star_use: Option<Vec<String>>,
    /// sub: the columns whose label the SELECT around it asks for: name -> { attribute, entity, node }
    pub label_need: Vec<(String, Value)>,
    /// sub: the names of its columns, in small letters
    pub column_list: Option<Vec<String>>,
    /// what stands before the name of its columns in a row
    pub prefix: String,
    pub read: Option<ReadId>,
    /// entity folded into a read as a link-entity: what it hangs under
    pub parent: Option<SrcId>,
    pub link_kind: String,
    pub meta: Map<String, Value>,
    /// entity: the columns the steps use, whether each is read with its label
    pub attr: Vec<(String, bool)>,
    pub is_no_lock: bool,
}

impl Source {
    fn new(node: Value, join: Option<Value>) -> Source {
        let alias = so(&node, "alias").filter(|one| !one.is_empty()).unwrap_or(s(&node, "name")).to_string();
        let key = alias.to_lowercase();
        let on_list = join.as_ref().map(|join| conjunct_list(join.get("on"))).unwrap_or_default();
        let is_merged = b(&node, "isMerged");
        let column_by_name = node.get("columnByName").and_then(Value::as_object).cloned().unwrap_or_default();
        Source {
            alias,
            prefix: format!("{key}."),
            key,
            on_list,
            kind: String::new(),
            table: String::new(),
            label: String::new(),
            sub_select: None,
            cte: None,
            pivot: None,
            is_merged,
            column_by_name,
            raw: String::new(),
            star_use: None,
            label_need: Vec::new(),
            column_list: None,
            read: None,
            parent: None,
            link_kind: String::new(),
            meta: Map::new(),
            attr: Vec::new(),
            is_no_lock: false,
            node,
            join,
        }
    }

    pub fn join_kind(&self) -> &str {
        self.join.as_ref().map(|join| s(join, "kind")).unwrap_or("")
    }
}

/// a join folded into a read as a link-entity
#[derive(Clone, Debug)]
pub struct Link {
    pub source: SrcId,
    pub kind: String,
    pub parent: SrcId,
    /// (its own column, the column of the table it hangs under)
    pub pair: (Value, Value),
    pub cond_list: Vec<Value>,
    pub is_one: bool,
}

/// a join of a table read once for several joins: what it tests of the table
#[derive(Clone, Debug)]
pub struct Member {
    pub source: SrcId,
    pub cond_list: Vec<Value>,
}

/// one FetchXML query: a table, the tables linked to it, what is tested there
#[derive(Clone, Debug)]
pub struct ReadSpec {
    pub index: usize,
    pub id: String,
    pub root: SrcId,
    pub source_list: Vec<SrcId>,
    pub link_list: Vec<Link>,
    /// tests said by the query itself
    pub where_list: Vec<Value>,
    /// tests that only narrow what is read: the step after tests exactly
    pub pre_list: Vec<Value>,
    /// [{ name, expr, sqlText }]: the values of the tests, computed when the program runs
    pub param_list: Vec<Value>,
    /// { attribute, fromVar, fromExpr, fromStep }: read only the rows of these keys
    pub key: Option<Value>,
    pub is_paging_cookie: bool,
    /// a table read once for several joins of it
    pub member_list: Option<Vec<Member>>,
    pub step: Option<StepId>,
    pub fetch_xml: String,
    pub file: String,
}

impl ReadSpec {
    /// what the columns of the first table are called in the rows read: alias.column
    pub fn alias(&self, source: &[Source]) -> String {
        if self.member_list.is_some() { String::new() } else { source[self.root].key.clone() }
    }

    /// what the read is called: by the alias of its table, or by the table when several joins share it
    pub fn name(&self, source: &[Source]) -> String {
        if self.member_list.is_some() { source[self.root].table.clone() } else { source[self.root].key.clone() }
    }
}

/// the tables of one SELECT, and what a name written in it means
#[derive(Clone, Debug, Default)]
pub struct Scope {
    pub select: Value,
    pub source_list: Vec<SrcId>,
    pub by_key: Vec<(String, SrcId)>,
    /// tests the tables written away leave behind
    pub extra_list: Vec<Value>,
}

impl Scope {
    pub fn get(&self, key: &str) -> Option<SrcId> {
        self.by_key.iter().find(|(name, _)| name == key).map(|(_, id)| *id)
    }
}

/// where a column of the rows comes from unchanged: a column of a read
#[derive(Clone, Debug)]
pub struct Lineage {
    pub read: ReadId,
    pub attribute: String,
}

/// what a SELECT planned answers
#[derive(Clone, Debug)]
pub struct BlockResult {
    pub step: StepId,
    pub var: String,
    pub column_list: Vec<Value>,
    pub lineage: HashMap<String, Lineage>,
    pub label_set: HashSet<String>,
}

/// a common table expression
#[derive(Clone, Debug)]
pub struct Cte {
    pub node: Value,
    pub result: Option<BlockResult>,
    pub use_count: usize,
    pub is_planning: bool,
}

/// a query inside a condition (EXISTS, IN (SELECT ...)): a column of the rows it is tested for
#[derive(Clone, Debug)]
pub struct MarkSpec {
    pub mark: Value,
    pub column: String,
    pub kind: String,
    pub node: Value,
    pub scope: ScopeId,
    pub source: SrcId,
    pub select: Value,
    pub pair_list: Vec<(Value, Value)>,
    pub cond_list: Vec<Value>,
    pub value: Option<Value>,
    pub step: Option<StepId>,
}

/// the columns written without their table taken as columns of a table whose columns are not known
#[derive(Clone, Debug)]
struct Guess {
    source: SrcId,
    node_list: Vec<Value>,
    name_list: Vec<String>,
}

/// a variable of the batch as the plan is given it
#[derive(Clone, Debug)]
pub struct PlanVariable {
    pub name: String,
    pub type_text: String,
    pub token_list: Option<Vec<crate::parse::Token>>,
    pub is_opaque: bool,
}

/// the plan made
#[derive(Clone, Debug)]
pub struct Plan {
    pub parameter_list: Vec<Value>,
    pub read_list: Vec<ReadSpec>,
    pub source: Vec<Source>,
    pub step_list: Vec<Value>,
    pub column_list: Vec<Value>,
    pub name_column_list: Vec<Value>,
}

/// the options a plan reads
#[derive(Clone, Debug)]
pub struct PlanOption {
    pub is_keyed_read: bool,
    pub is_link_many: bool,
    pub link_entity_max: i64,
    pub name_column: Map<String, Value>,
    pub input_list: Vec<String>,
}

pub struct Planner<'a> {
    pub sql: Vec<char>,
    select: Value,
    pub problem: &'a mut ProblemList,
    comment_list: Vec<(usize, String)>,
    variable_by_name: Vec<(String, PlanVariable)>,
    text_original: Vec<char>,
    option: PlanOption,
    lookup: &'a dyn TableLookup,
    pub source: Vec<Source>,
    pub scope: Vec<Scope>,
    pub step_list: Vec<Value>,
    pub read_list: Vec<ReadSpec>,
    parameter_list: Vec<Value>,
    parameter_by_key: Vec<(String, Value)>,
    cte_by_key: Vec<(String, Cte)>,
    var_taken: HashSet<String>,
    name_column_list: Vec<Value>,
    column_list: Vec<Value>,
    /// while the value a variable was given is read: what is said of it points at where the variable is named
    place_override: Option<Value>,
    /// while the SELECT list of a block is read: the window functions (OVER) it names
    window_list: Option<Vec<Value>>,
    /// the columns the statement names with their table (a.name), by table
    column_seen: HashMap<String, BTreeSet<String>>,
    guess_list: Vec<Guess>,
    mark_list: Vec<MarkSpec>,
    mark_by_node: HashMap<String, usize>,
    /// the reads several joins of a table share (share_by_key): the read made for them, once made
    share_list: Vec<Option<ReadId>>,
}

/// the plan of a statement read widely (sql_parse_wide), None when a part of it has no rule: the problems
/// say which, each at its place in sql
#[allow(clippy::too_many_arguments)]
pub fn plan_build(
    sql: &str,
    select: Value,
    problem: &mut ProblemList,
    comment_list: Vec<(usize, String)>,
    variable_by_name: Vec<(String, PlanVariable)>,
    text_original: &str,
    option: PlanOption,
    lookup: &dyn TableLookup,
) -> Option<Plan> {
    let mut comment_list = comment_list;
    comment_list.sort();
    let mut planner = Planner {
        sql: sql.chars().collect(),
        select,
        problem,
        comment_list,
        variable_by_name,
        text_original: text_original.chars().collect(),
        option,
        lookup,
        source: Vec::new(),
        scope: Vec::new(),
        step_list: Vec::new(),
        read_list: Vec::new(),
        parameter_list: Vec::new(),
        parameter_by_key: Vec::new(),
        cte_by_key: Vec::new(),
        var_taken: HashSet::new(),
        name_column_list: Vec::new(),
        column_list: Vec::new(),
        place_override: None,
        window_list: None,
        column_seen: HashMap::new(),
        guess_list: Vec::new(),
        mark_list: Vec::new(),
        mark_by_node: HashMap::new(),
        share_list: Vec::new(),
    };
    let planned = planner.plan();
    planner.guess_flush();
    match planned {
        Err(Fail::Sql(error)) => {
            planner.problem.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]);
            return None;
        }
        Err(Fail::Stop) => return None,
        Ok(()) => {}
    }
    if planner.problem.is_error() {
        return None;
    }
    planner.result()
}

impl<'a> Planner<'a> {
    // ---------- the plan: the part to read first
    fn plan(&mut self) -> Step<()> {
        let select = self.select.clone();
        for cte in l(&select, "cteList") {
            let key = s(cte, "name").to_lowercase();
            if self.cte_by_key.iter().any(|(name, _)| *name == key) {
                return Err(self.stop(&format!("two common table expressions are called {}", s(cte, "name")), cte, "sql"));
            }
            self.cte_by_key.push((key, Cte { node: cte.clone(), result: None, use_count: 0, is_planning: false }));
        }
        let mut select_list: Vec<Value> = self.cte_by_key.iter().map(|(_, cte)| cte.node["select"].clone()).collect();
        select_list.push(select.clone());
        for one in &select_list {
            self.column_seen_collect(one);
        }
        self.cte_use_count(&select, None);
        for index in 0..self.cte_by_key.len() {
            let inner = self.cte_by_key[index].1.node["select"].clone();
            self.cte_use_count(&inner, Some(index));
        }
        let result = self.block(&select, "result", 0, None)?;
        for index in 0..self.mark_list.len() {
            if self.mark_list[index].step.is_none() {
                let node = self.mark_list[index].node.clone();
                let text = format!(
                    "{}: a query inside a condition has a rule in WHERE, in the ON of a join and in the SELECT list, and none where it stands here",
                    self.snippet(&node)
                );
                return Err(self.stop(&text, &node, "convert"));
            }
        }
        self.column_list = result.column_list.iter().map(|one| json!({ "name": one["name"], "label": one["label"] })).collect();
        let count = self.column_list.len();
        let text = format!("{count} column{}, as a CSV file", if count == 1 { "" } else { "s" });
        self.step("output", "Write the result", &text, "result", &[result.step], 0, &select, json!({}));
        Ok(())
    }

    fn result(mut self) -> Option<Plan> {
        for index in 0..self.read_list.len() {
            self.read_finish(index);
        }
        if self.problem.is_error() {
            return None;
        }
        Some(Plan {
            parameter_list: self.parameter_list,
            read_list: self.read_list,
            source: self.source,
            step_list: self.step_list,
            column_list: self.column_list,
            name_column_list: self.name_column_list,
        })
    }

    fn cte_get(&self, key: &str) -> Option<usize> {
        self.cte_by_key.iter().position(|(name, _)| name == key)
    }

    // ---------- what is said
    /// an error at a node. kind: convert, valid T-SQL the conversion has no rule for; sql, the statement itself is wrong
    pub fn stop(&mut self, text: &str, node: &Value, kind: &str) -> Fail {
        let node = self.place_override.clone().unwrap_or_else(|| node.clone());
        let (pos, end) = place_of_node(&node);
        self.problem.add("error", text, pos, (end - pos).max(1), kind, &[]);
        Fail::Stop
    }

    pub fn warn(&mut self, text: &str, node: &Value, level: &str, tag_list: &[&str]) {
        let node = self.place_override.clone().unwrap_or_else(|| node.clone());
        let (pos, end) = place_of_node(&node);
        self.problem.add(level, text, pos, (end - pos).max(1), "", tag_list);
    }

    pub fn snippet(&self, node: &Value) -> String {
        let text = crate::node::words(&crate::node::char_slice(&self.sql, crate::node::n(node, "pos"), crate::node::n(node, "end")));
        if text.chars().count() <= 80 { text } else { text.chars().take(77).collect::<String>() + "..." }
    }

    fn sql_slice(&self, pos: usize, end: usize) -> String {
        crate::node::char_slice(&self.sql, pos, end)
    }
}

/// (pos, end) of a node as python's node.get('pos', 0), node.get('end', pos + 1)
pub fn place_of_node(node: &Value) -> (i64, i64) {
    let pos = node.get("pos").and_then(Value::as_i64).unwrap_or(0);
    let end = node.get("end").and_then(Value::as_i64).unwrap_or(pos + 1);
    (pos, end)
}

pub fn place(node: &Value) -> Value {
    json!({ "pos": node.get("pos").cloned().unwrap_or(json!(0)), "end": node.get("end").cloned().unwrap_or(json!(0)) })
}

/// a node with pos and end put after its keys (python's {**node, **place}: kept where they stood)
pub fn with_place(mut node: Value, place: &Value) -> Value {
    node["pos"] = place.get("pos").cloned().unwrap_or(json!(0));
    node["end"] = place.get("end").cloned().unwrap_or(json!(0));
    node
}

// ---------- the nodes of the plan

/// the words of C#, and the names the methods of a program use themselves: the rows of a step are never
/// called by one of them
pub const CSHARP_WORD: &str = "abstract as base bool break byte case catch char checked class const continue decimal default delegate do double else enum event explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock long namespace new null object operator out override params private protected public readonly ref return sbyte sealed short sizeof stackalloc static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using virtual void volatile while service settings log row rows key keys group left right merged r l g p test having parameter output";
/// the same of JavaScript: its words, and what batch.js imports and declares
pub const JS_WORD: &str = "arguments await debugger delete eval export extends function import instanceof let super typeof var with yield query run columnList";

pub fn is_word_taken(name: &str) -> bool {
    CSHARP_WORD.split(' ').any(|one| one == name) || JS_WORD.split(' ').any(|one| one == name)
}

/// a name the program can use, of a name of the statement: its letters and digits, the first in small
pub fn identifier_of(text: &str) -> String {
    let mut out: String = text.chars().filter(|one| one.is_ascii_alphanumeric() || *one == '_').collect();
    if out.is_empty() || !(out.starts_with(|one: char| one.is_ascii_alphabetic()) || out.starts_with('_')) {
        out = format!("rows{out}");
    }
    let mut chars = out.chars();
    let first = chars.next().map(|one| one.to_lowercase().collect::<String>()).unwrap_or_default();
    first + chars.as_str()
}

pub fn col_node(source: &Source, name: &str, is_label: bool, place: &Value) -> Value {
    obj(vec![
        ("type", json!("col")),
        ("key", json!(format!("{}{name}{}", source.prefix, if is_label { LABEL_SUFFIX } else { "" }))),
        ("alias", json!(source.key)),
        ("name", json!(name)),
        ("isLabel", json!(is_label)),
        ("pos", place.get("pos").cloned().unwrap_or(json!(0))),
        ("end", place.get("end").cloned().unwrap_or(json!(0))),
    ])
}

pub fn func_node(name: &str, arg_list: Vec<Value>) -> Value {
    let found = arg_list.iter().find(|one| one.get("pos").is_some()).map(|one| (one["pos"].clone(), one["end"].clone())).unwrap_or((json!(0), json!(0)));
    obj(vec![("type", json!("func")), ("name", json!(name)), ("argList", Value::Array(arg_list)), ("pos", found.0), ("end", found.1)])
}

pub fn part_node(name: &str) -> Value {
    json!({ "type": "part", "name": name, "pos": 0, "end": 0 })
}

pub fn number_node(value: i64) -> Value {
    json!({ "type": "literal", "kind": "number", "value": value.to_string(), "pos": 0, "end": 0 })
}

pub fn and_of(cond_list: &[Value], place: &Value) -> Value {
    if cond_list.len() == 1 {
        return cond_list[0].clone();
    }
    obj(vec![
        ("type", json!("and")),
        ("itemList", Value::Array(cond_list.to_vec())),
        ("pos", place.get("pos").cloned().unwrap_or(json!(0))),
        ("end", place.get("end").cloned().unwrap_or(json!(0))),
    ])
}

/// the conditions that must all hold: AND taken apart
pub fn conjunct_list(cond: Option<&Value>) -> Vec<Value> {
    let Some(cond) = cond.filter(|one| !one.is_null()) else { return Vec::new() };
    if t(cond) == "and" {
        return l(cond, "itemList").iter().flat_map(|item| conjunct_list(Some(item))).collect();
    }
    if is_always_true(cond) { Vec::new() } else { vec![cond.clone()] }
}

/// python's str() of a value written out
fn value_text(value: &Value) -> String {
    match value {
        Value::String(text) => text.clone(),
        other => crate::plan::py_str(other),
    }
}

pub fn py_str(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(flag) => if *flag { "True".into() } else { "False".into() },
        Value::String(text) => text.clone(),
        other => dmt_base::value::text_of(other),
    }
}

/// 1 = 1: a value written out, equal to itself
pub fn is_always_true(cond: &Value) -> bool {
    if t(cond) != "compare" || s(cond, "op") != "=" {
        return false;
    }
    let (left, right) = (&cond["left"], &cond["right"]);
    t(left) == "literal" && t(right) == "literal" && s(left, "kind") == s(right, "kind") && s(right, "kind") != "null" && value_text(&left["value"]) == value_text(&right["value"])
}

/// every node of an expression or a condition, in python's order (a node, then its keys in order; not
/// what an item says it came from: source)
pub fn walk<'v>(node: &'v Value, visit: &mut dyn FnMut(&'v Value)) {
    match node {
        Value::Object(map) => {
            if map.contains_key("type") {
                visit(node);
            }
            for (key, value) in map {
                if key != "source" {
                    walk(value, visit);
                }
            }
        }
        Value::Array(list) => {
            for one in list {
                walk(one, visit);
            }
        }
        _ => {}
    }
}

/// every node, changed in place (python changes the nodes walk finds)
pub fn walk_mut(node: &mut Value, visit: &mut dyn FnMut(&mut Value)) {
    match node {
        Value::Object(map) => {
            let is_node = map.contains_key("type");
            if is_node {
                visit(node);
            }
            if let Value::Object(map) = node {
                for (key, value) in map.iter_mut() {
                    if key != "source" {
                        walk_mut(value, visit);
                    }
                }
            }
        }
        Value::Array(list) => {
            for one in list {
                walk_mut(one, visit);
            }
        }
        _ => {}
    }
}

pub fn col_list_of(expr: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    walk(expr, &mut |node| {
        if t(node) == "col" {
            out.push(node.clone());
        }
    });
    out
}

/// the tables an expression names (not what a step adds to the rows: #window, #exists)
pub fn refs_of(expr: &Value) -> BTreeSet<String> {
    col_list_of(expr).iter().map(|col| s(col, "alias").to_string()).filter(|alias| !alias.starts_with('#')).collect()
}

/// the queries inside conditions (EXISTS, IN) an expression of the plan holds
pub fn mark_list_of(expr: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    walk(expr, &mut |node| {
        if t(node) == "mark" {
            out.push(node.clone());
        }
    });
    out
}

/// whether a part of the statement holds a node of a kind (select: a query inside it)
pub fn has_node(node: &Value, kind: &str) -> bool {
    let mut found = false;
    walk(node, &mut |one| {
        if t(one) == kind {
            found = true;
        }
    });
    found
}

/// the columns a part of the statement (not yet resolved) names: not the part of a date DATEADD names
/// (hour), nor CURRENT_TIMESTAMP, which are read as names too
pub fn column_node_list(node: &Value) -> Vec<Value> {
    let mut found = Vec::new();
    column_node_walk(node, false, &mut found);
    found
}

fn column_node_walk(node: &Value, is_part: bool, found: &mut Vec<Value>) {
    match node {
        Value::Object(map) => {
            let mut part_first = false;
            if map.contains_key("type") {
                if t(node) == "func" && DATE_FUNCTION.contains(&s(node, "name")) && !l(node, "argList").is_empty() {
                    part_first = true;
                }
                if t(node) == "column" && !is_part && !(!b(node, "table") && s(node, "name").to_lowercase() == "current_timestamp") {
                    found.push(node.clone());
                }
            }
            for (key, value) in map {
                if key == "source" {
                    continue;
                }
                if key == "argList" && part_first {
                    if let Value::Array(list) = value {
                        for (index, one) in list.iter().enumerate() {
                            column_node_walk(one, index == 0, found);
                        }
                        continue;
                    }
                }
                column_node_walk(value, false, found);
            }
        }
        Value::Array(list) => {
            for one in list {
                column_node_walk(one, false, found);
            }
        }
        _ => {}
    }
}

/// whether an expression of the statement (not yet resolved) holds an aggregate of its own SELECT
pub fn has_aggregate(node: &Value) -> bool {
    match node {
        Value::Array(list) => list.iter().any(has_aggregate),
        Value::Object(map) => {
            if t(node) == "func" && AGGREGATE_NAME.contains(&s(node, "name")) && !b(node, "isOver") {
                return true;
            }
            if matches!(t(node), "subquery" | "exists") || map.contains_key("select") {
                return false;
            }
            map.iter().filter(|(key, _)| *key != "pos" && *key != "end").any(|(_, value)| has_aggregate(value))
        }
        _ => false,
    }
}

fn is_fold_column(node: &Value) -> bool {
    t(node) == "col" && !b(node, "isLabel")
}

fn is_fold_value(node: &Value) -> bool {
    t(node) == "literal" && s(node, "kind") != "null" && !(s(node, "kind") == "string" && is_date_text(s(node, "value")))
}

/// the one table a condition tests in a way FetchXML says itself (columns as they are stored against values
/// written out, joined by AND, OR, NOT), else None
pub fn fold_source(cond: &Value) -> Option<String> {
    let kind = t(cond);
    match kind {
        "and" | "or" => {
            let key_set: BTreeSet<Option<String>> = l(cond, "itemList").iter().map(fold_source).collect();
            if key_set.len() == 1 { key_set.into_iter().next().flatten() } else { None }
        }
        "not" => fold_source(&cond["item"]),
        "compare" => {
            let (left, right) = (&cond["left"], &cond["right"]);
            if is_fold_column(left) && is_fold_value(right) {
                return Some(s(left, "alias").to_string());
            }
            if is_fold_column(right) && is_fold_value(left) {
                return Some(s(right, "alias").to_string());
            }
            None
        }
        "null" => is_fold_column(&cond["expr"]).then(|| s(&cond["expr"], "alias").to_string()),
        "like" => (is_fold_column(&cond["expr"]) && t(&cond["pattern"]) == "literal" && s(&cond["pattern"], "kind") == "string").then(|| s(&cond["expr"], "alias").to_string()),
        "between" => (is_fold_column(&cond["expr"]) && is_fold_value(&cond["low"]) && is_fold_value(&cond["high"])).then(|| s(&cond["expr"], "alias").to_string()),
        "in" => (is_fold_column(&cond["expr"]) && !l(cond, "itemList").is_empty() && l(cond, "itemList").iter().all(is_fold_value)).then(|| s(&cond["expr"], "alias").to_string()),
        _ => None,
    }
}

/// (a value of other tables, the column of the table) when a condition of ON says the two are equal
pub fn key_pair_of(cond: &Value, source: &Source) -> Option<(Value, Value)> {
    if t(cond) != "compare" || s(cond, "op") != "=" {
        return None;
    }
    for (other, own) in [(&cond["left"], &cond["right"]), (&cond["right"], &cond["left"])] {
        let other_ref = refs_of(other);
        if t(own) == "col" && !b(own, "isLabel") && s(own, "alias") == source.key && !other_ref.is_empty() && !other_ref.contains(&source.key) {
            return Some((other.clone(), own.clone()));
        }
    }
    None
}

/// an expression of the plan as a text that is the same wherever it stands in the statement
pub fn plain_text(node: &Value) -> String {
    fn strip(one: &Value) -> Value {
        match one {
            Value::Array(list) => Value::Array(list.iter().map(strip).collect()),
            Value::Object(map) => Value::Object(map.iter().filter(|(key, _)| *key != "pos" && *key != "end").map(|(key, value)| (key.clone(), strip(value))).collect()),
            other => other.clone(),
        }
    }
    py_json_sorted(&strip(node))
}

/// json.dumps(value, sort_keys=True, ensure_ascii=False): python's text of a value, its keys sorted
pub fn py_json_sorted(value: &Value) -> String {
    fn sorted(one: &Value) -> Value {
        match one {
            Value::Array(list) => Value::Array(list.iter().map(sorted).collect()),
            Value::Object(map) => {
                let mut key_list: Vec<&String> = map.keys().collect();
                key_list.sort();
                Value::Object(key_list.into_iter().map(|key| (key.clone(), sorted(&map[key]))).collect())
            }
            other => other.clone(),
        }
    }
    dmt_base::json_text::json_text(&sorted(value), None, false)
}

/// a condition of the plan as the translation reads it: each column by the alias of its table
pub fn narrow_of(cond: &Value, alias_by_key: &HashMap<String, String>) -> Value {
    match cond {
        Value::Array(list) => Value::Array(list.iter().map(|one| narrow_of(one, alias_by_key)).collect()),
        Value::Object(map) => {
            if t(cond) == "col" {
                let alias = s(cond, "alias");
                return obj(vec![
                    ("type", json!("column")),
                    ("table", json!(alias_by_key.get(alias).cloned().unwrap_or_else(|| alias.to_string()))),
                    ("name", cond["name"].clone()),
                    ("pos", cond["pos"].clone()),
                    ("end", cond["end"].clone()),
                ]);
            }
            let mut out: Map<String, Value> = map.iter().map(|(key, value)| (key.clone(), narrow_of(value, alias_by_key))).collect();
            if out.get("type").and_then(Value::as_str) == Some("like") {
                out.insert("escape".into(), Value::Null);
            }
            Value::Object(out)
        }
        other => other.clone(),
    }
}

/// an expression on the rows of another SELECT before they are joined: its columns by their own names
pub fn prefix_strip(expr: &Value, source_key: &str) -> Value {
    let mut out = expr.clone();
    walk_mut(&mut out, &mut |node| {
        if t(node) == "col" && s(node, "alias") == source_key {
            let key = format!("{}{}", s(node, "name"), if b(node, "isLabel") { LABEL_SUFFIX } else { "" });
            node["key"] = json!(key);
        }
    });
    out
}

/// ( SELECT t.* FROM t ): the table t, when the query says nothing more
pub fn trivial_table(select: &Value) -> Option<Value> {
    if b(select, "joinList") || b(select, "where") || b(select, "groupList") || b(select, "having") || b(select, "orderList") || b(select, "top") || b(select, "isDistinct") || crate::node::o(select, "offset").is_some() {
        return None;
    }
    let item_list = l(select, "itemList");
    let table = &select["table"];
    if item_list.len() != 1 || t(&item_list[0]["expr"]) != "star" || crate::node::o(table, "select").is_some() || b(table, "pivot") {
        return None;
    }
    let star = &item_list[0]["expr"];
    if let Some(star_table) = so(star, "table").filter(|one| !one.is_empty()) {
        let lower = star_table.to_lowercase();
        if lower != s(table, "name").to_lowercase() && lower != so(table, "alias").unwrap_or("").to_lowercase() {
            return None;
        }
    }
    Some(table.clone())
}

/// no column in it: the same value for every row
pub fn is_constant(expr: &Value) -> bool {
    col_list_of(expr).is_empty()
}

/// how a cast writes the day of a date: 'date' for CAST(x AS date), the style of CONVERT when it writes the
/// day so that its texts sort as its days do; None for any other cast
pub fn date_style_of(cast: &Value) -> Option<Value> {
    if s(cast, "typeName") == "date" {
        return Some(json!("date"));
    }
    let style = cast.get("style").and_then(Value::as_i64)?;
    let width = date_style_sortable(style)?;
    let arg_list: Vec<&str> = l(cast, "typeArgList").iter().filter_map(Value::as_str).collect();
    if TYPE_TEXT.contains(&s(cast, "typeName")) && arg_list == [width.to_string().as_str()] { Some(json!(style)) } else { None }
}

/// CONVERT(varchar(10), DATEADD(hour, 9, column), 120), CAST(column AS date): the day of a column, after a
/// length of time is added: { column, part, count, style }
pub fn date_wrap_of(expr: &Value) -> Option<Value> {
    if t(expr) != "cast" {
        return None;
    }
    let style = date_style_of(expr)?;
    let inner = &expr["expr"];
    if t(inner) == "col" && !b(inner, "isLabel") {
        return Some(json!({ "column": inner, "part": "", "count": null, "style": style }));
    }
    let arg_list = l(inner, "argList");
    if t(inner) == "func" && s(inner, "name") == "dateadd" && DATE_PART_FIXED.contains(&s(&arg_list[0], "name")) && is_constant(&arg_list[1]) && t(&arg_list[2]) == "col" && !b(&arg_list[2], "isLabel") {
        return Some(json!({ "column": arg_list[2], "part": arg_list[0]["name"], "count": arg_list[1], "style": style }));
    }
    None
}

/// DATEADD(hour, 9, column): a column after a length of time is added: { column, part, count }
pub fn date_shift_of(expr: &Value) -> Option<Value> {
    let arg_list = l(expr, "argList");
    if t(expr) == "func" && s(expr, "name") == "dateadd" && DATE_PART_FIXED.contains(&s(&arg_list[0], "name")) && is_constant(&arg_list[1]) && t(&arg_list[2]) == "col" && !b(&arg_list[2], "isLabel") {
        return Some(json!({ "column": arg_list[2], "part": arg_list[0]["name"], "count": arg_list[1] }));
    }
    None
}

/// the day the other side of the comparison is, as an expression: the same cast of a date with no column in it
pub fn date_day_of(expr: &Value, wrap: Option<&Value>) -> Option<Value> {
    let wrap = wrap?;
    if t(expr) != "cast" || date_style_of(expr).as_ref() != wrap.get("style") || !is_constant(&expr["expr"]) {
        return None;
    }
    Some(obj(vec![
        ("type", json!("cast")),
        ("expr", expr["expr"].clone()),
        ("typeName", json!("date")),
        ("typeArgList", json!([])),
        ("typeText", json!("date")),
        ("style", Value::Null),
        ("pos", expr["pos"].clone()),
        ("end", expr["end"].clone()),
    ]))
}

/// the key a node is known by while the plan is made: what python holds by identity (a query inside a condition)
fn node_key(node: &Value) -> String {
    format!("{}|{}|{}", t(node), crate::node::n(node, "pos"), crate::node::n(node, "end"))
}
