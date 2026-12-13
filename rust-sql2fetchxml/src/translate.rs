//! A SELECT statement written as the FetchXML query asking for the same rows
//! (doc/s2f_impl_translate.md#what-becomes-what), as python's `dmt/sql2fetchxml/sql_translate.py` writes
//! it, problem for problem. FetchXML says less than SQL does: what it cannot say is a problem of the
//! translation, pointing at the place in the text, never a query that asks for something else.
//!
//! ```text
//! sql_translate(sql, lookup) -> { isOk, isSqlValid, fetchXml, problemList, table, isAggregate }
//!     problem   { level: error | warning | note, kind, text, offset, length, line, column, tagList }
//!     lookup    what is known of the tables (TableLookup): the column counted by COUNT(*), the names
//!               checked. Without one, names are taken as written
//! ```
//!
//! Start reading at FetchBuilder::build. The tables of the statement (Source) and the elements of the
//! query (El) are kept in lists and named by their place there, where python names them by their identity.

use std::collections::{BTreeSet, HashMap, HashSet};

use serde_json::{Value, json};

use crate::node::{b, char_slice, is_digit, l, n, o, s, so, t, words};
use crate::parse::{SqlError, sql_parse};

pub const TOP_MAX: u128 = 5000;

fn compare_operator(op: &str) -> &'static str {
    match op {
        "=" => "eq",
        "<>" | "!=" => "ne",
        "<" => "lt",
        "<=" => "le",
        ">" => "gt",
        ">=" => "ge",
        "!<" => "ge",
        "!>" => "le",
        _ => "eq",
    }
}

fn operator_flip(op: &str) -> String {
    match op {
        "lt" => "gt",
        "gt" => "lt",
        "le" => "ge",
        "ge" => "le",
        other => other,
    }
    .to_string()
}

pub fn operator_not(op: &str) -> Option<&'static str> {
    Some(match op {
        "eq" => "ne",
        "ne" => "eq",
        "lt" => "ge",
        "ge" => "lt",
        "gt" => "le",
        "le" => "gt",
        "like" => "not-like",
        "not-like" => "like",
        "in" => "not-in",
        "not-in" => "in",
        "between" => "not-between",
        "not-between" => "between",
        "null" => "not-null",
        "not-null" => "null",
        "begins-with" => "not-begin-with",
        "not-begin-with" => "begins-with",
        "ends-with" => "not-end-with",
        "not-end-with" => "ends-with",
        "eq-userid" => "ne-userid",
        "ne-userid" => "eq-userid",
        "eq-businessid" => "ne-businessid",
        "ne-businessid" => "eq-businessid",
        "under" => "not-under",
        "not-under" => "under",
        "contain-values" => "not-contain-values",
        "not-contain-values" => "contain-values",
        _ => return None,
    })
}

/// SQL leaves a row out when the column tested is empty, whatever the test; FetchXML's negative operators
/// keep such rows (as "does not equal" of a view does). So each is written with not-null
pub const OPERATOR_NULL_KEPT: [&str; 6] = ["ne", "not-like", "not-in", "not-between", "not-begin-with", "not-end-with"];

/// OPTION (...) of SQL as the options of fetch, by the hint without its spaces
fn option_hint(text: &str) -> Option<&'static str> {
    Some(match text {
        "FORCEORDER" => "ForceOrder",
        "LOOPJOIN" => "LoopJoin",
        "MERGEJOIN" => "MergeJoin",
        "HASHJOIN" => "HashJoin",
        "NO_PERFORMANCE_SPOOL" => "NO_PERFORMANCE_SPOOL",
        "USEHINT('DISABLE_OPTIMIZER_ROWGOAL')" => "DisableRowGoal",
        "USEHINT('ENABLE_QUERY_OPTIMIZER_HOTFIXES')" => "EnableOptimizerHotfixes",
        "USEHINT('ENABLE_HIST_AMENDMENT_FOR_ASC_KEYS')" => "ENABLE_HIST_AMENDMENT_FOR_ASC_KEYS",
        _ => return None,
    })
}

/// a schema before the name of the table that says where its rows are read from (datasource of fetch)
fn datasource_of_schema(schema: &str) -> Option<&'static str> {
    match schema {
        "archive" => Some("retained"),
        "bin" => Some("bin"),
        _ => None,
    }
}

pub fn aggregate_name(name: &str) -> Option<&'static str> {
    Some(match name {
        "count" | "count_big" => "countcolumn",
        "sum" => "sum",
        "avg" => "avg",
        "min" => "min",
        "max" => "max",
        _ => return None,
    })
}

fn date_group_func(name: &str) -> Option<&'static str> {
    match name {
        "year" => Some("year"),
        "month" => Some("month"),
        "day" => Some("day"),
        _ => None,
    }
}

fn date_part(name: &str) -> Option<&'static str> {
    Some(match name {
        "year" | "yy" | "yyyy" => "year",
        "quarter" | "qq" | "q" => "quarter",
        "month" | "mm" | "m" => "month",
        "week" | "wk" | "ww" => "week",
        "day" | "dd" | "d" => "day",
        _ => return None,
    })
}

/// The operators of a FetchXML condition that SQL has no word for, by how many values each takes. In SQL
/// they are written as a function the column is compared with, the name of the operator without its
/// hyphens: createdon = lastxdays(7), ownerid = equserid()
const OPERATOR_VALUE_COUNT: [(i64, &str); 4] = [
    (
        0,
        "yesterday today tomorrow last-seven-days next-seven-days last-week this-week next-week last-month this-month next-month last-year this-year next-year this-fiscal-year this-fiscal-period next-fiscal-year next-fiscal-period last-fiscal-year last-fiscal-period eq-userid ne-userid eq-userteams eq-useroruserteams eq-useroruserhierarchy eq-useroruserhierarchyandteams eq-businessid ne-businessid eq-userlanguage",
    ),
    (
        1,
        "on on-or-before on-or-after last-x-hours next-x-hours last-x-days next-x-days last-x-weeks next-x-weeks last-x-months next-x-months last-x-years next-x-years olderthan-x-minutes olderthan-x-hours olderthan-x-days olderthan-x-weeks olderthan-x-months olderthan-x-years in-fiscal-year in-fiscal-period last-x-fiscal-years last-x-fiscal-periods next-x-fiscal-years next-x-fiscal-periods begins-with not-begin-with ends-with not-end-with under eq-or-under not-under above eq-or-above",
    ),
    (2, "in-fiscal-period-and-year in-or-before-fiscal-period-and-year in-or-after-fiscal-period-and-year"),
    (-1, "contain-values not-contain-values"),
];

/// a function of SQL that is a FetchXML operator: (the operator, how many values it takes; -1 any)
pub fn operator_func(name: &str) -> Option<(&'static str, i64)> {
    for (count, list) in OPERATOR_VALUE_COUNT {
        for one in list.split_whitespace() {
            if one.replace('-', "") == name {
                return Some((one, count));
            }
        }
    }
    None
}

/// the tables of activities share one primary key; any other table is taken to have {table}id
const ACTIVITY_TABLE_LIST: [&str; 17] = [
    "activitypointer", "appointment", "email", "fax", "letter", "phonecall", "task", "socialactivity", "campaignactivity", "campaignresponse", "serviceappointment", "recurringappointmentmaster",
    "opportunityclose", "orderclose", "quoteclose", "incidentresolution", "bulkoperation",
];

/// what is known of a table: its primary key, its columns (None: not known)
#[derive(Clone, Debug, Default)]
pub struct KnownTable {
    pub primary_id: String,
    pub column_set: Option<BTreeSet<String>>,
}

/// what is known of the tables of a database. The one of none knows nothing: names are taken as written
pub trait TableLookup {
    fn label(&self) -> String {
        String::new()
    }

    /// a table, None when it is not known
    fn table(&self, _logical: &str) -> Option<KnownTable> {
        None
    }

    /// whether table() is to be believed: a table it does not answer is then missing
    fn is_known(&self) -> bool {
        false
    }
}

pub struct NoLookup;

impl TableLookup for NoLookup {}

// ---------- problems

/// What a problem may be tagged with, beside its level: not-critical, a warning about a guess the usual
/// case bears out
pub const TAG_NOT_CRITICAL: &str = "not-critical";

/// the tags of a problem as words after its level, for a text written by the backend: ' (not critical)'
pub fn tag_text(tag_list: &[String]) -> String {
    tag_list.iter().map(|tag| format!(" ({})", tag.replace('-', " "))).collect()
}

pub struct ProblemList {
    text: Vec<char>,
    list: Vec<Value>,
    seen: HashSet<(String, String, i64)>,
}

fn level_order(level: &str) -> usize {
    match level {
        "error" => 0,
        "warning" => 1,
        _ => 2,
    }
}

impl ProblemList {
    pub fn new(text: &str) -> ProblemList {
        ProblemList { text: text.chars().collect(), list: Vec::new(), seen: HashSet::new() }
    }

    /// kind: of an error, sql or fetchxml (fetchxml when not said); a warning and a note have none
    pub fn add(&mut self, level: &str, text: &str, offset: i64, length: i64, kind: &str, tag_list: &[&str]) {
        if !self.seen.insert((level.to_string(), text.to_string(), offset)) {
            return;
        }
        let size = self.text.len() as i64;
        let offset = offset.clamp(0, size) as usize;
        let line_start = self.text[..offset].iter().rposition(|one| *one == '\n').map(|at| at + 1).unwrap_or(0);
        let line = self.text[..offset].iter().filter(|one| **one == '\n').count() + 1;
        self.list.push(json!({
            "level": level,
            "kind": if level == "error" { if kind.is_empty() { "fetchxml" } else { kind } } else { "" },
            "text": text,
            "offset": offset,
            "length": length.min(size - offset as i64).max(0),
            "line": line,
            "column": offset - line_start + 1,
            "tagList": tag_list,
        }));
    }

    pub fn is_error(&self) -> bool {
        self.list.iter().any(|one| s(one, "level") == "error")
    }

    pub fn item_list(&self) -> Vec<Value> {
        let mut out = self.list.clone();
        out.sort_by_key(|one| (level_order(s(one, "level")), n(one, "offset")));
        out
    }
}

// ---------- the elements of the query

pub type ElId = usize;
pub type SrcId = usize;

#[derive(Clone, Debug)]
pub struct El {
    pub tag: String,
    pub attr: Vec<(String, String)>,
    pub child_list: Vec<ElId>,
    pub text: Option<String>,
}

impl El {
    pub fn attr_get(&self, key: &str) -> Option<&str> {
        self.attr.iter().find(|(name, _)| name == key).map(|(_, value)| value.as_str())
    }
}

/// the elements of a query, by their place: what python holds by identity
#[derive(Default)]
pub struct ElTree {
    pub list: Vec<El>,
}

impl ElTree {
    /// an element; an attribute of no value (None) is left out
    pub fn make(&mut self, tag: &str, attr: Vec<(&str, Option<String>)>, text: Option<String>) -> ElId {
        let attr = attr.into_iter().filter_map(|(key, value)| value.map(|value| (key.to_string(), value))).collect();
        self.list.push(El { tag: tag.to_string(), attr, child_list: Vec::new(), text });
        self.list.len() - 1
    }

    pub fn add(&mut self, parent: ElId, child: ElId) -> ElId {
        self.list[parent].child_list.push(child);
        child
    }
}

fn escape(text: &str, is_attr: bool) -> String {
    let out = text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;");
    if is_attr { out.replace('"', "&quot;").replace('\n', "&#10;").replace('\r', "&#13;").replace('\t', "&#9;") } else { out }
}

pub fn xml_text(tree: &ElTree, id: ElId, indent: usize) -> String {
    let el = &tree.list[id];
    let pad = "  ".repeat(indent);
    let head = format!("{pad}<{}", el.tag) + &el.attr.iter().map(|(key, value)| format!(" {key}=\"{}\"", escape(value, true))).collect::<String>();
    if let Some(text) = &el.text {
        return format!("{head}>{}</{}>", escape(text, false), el.tag);
    }
    if el.child_list.is_empty() {
        return format!("{head} />");
    }
    let mut part_list = vec![format!("{head}>")];
    part_list.extend(el.child_list.iter().map(|child| xml_text(tree, *child, indent + 1)));
    part_list.push(format!("{pad}</{}>", el.tag));
    part_list.join("\n")
}

/// a table of the statement: the entity of the query, or a link-entity under another
#[derive(Clone, Debug)]
pub struct Source {
    pub table: String,
    pub alias: String,
    pub parent: Option<SrcId>,
    /// '' for the entity
    pub link_type: String,
    pub link_attr: Vec<(String, Option<String>)>,
    pub attr_list: Vec<ElId>,
    pub order_list: Vec<ElId>,
    /// what its own filter holds
    pub cond_list: Vec<ElId>,
    pub link_list: Vec<SrcId>,
    pub is_all: bool,
    /// false: a table only tested (IN, EXISTS): none of its columns is answered
    pub is_returned: bool,
}

/// a part of the statement that cannot be translated (its problem is recorded, the other parts are still
/// read), or the statement read wrongly
pub enum Fail {
    Stop,
    Sql(SqlError),
}

impl From<SqlError> for Fail {
    fn from(error: SqlError) -> Fail {
        Fail::Sql(error)
    }
}

type Step<T> = Result<T, Fail>;

/// the names of the tables in sight, in the order they came: python's dict of them
#[derive(Clone, Default)]
pub struct Scope {
    list: Vec<(String, SrcId)>,
}

impl Scope {
    fn get(&self, key: &str) -> Option<SrcId> {
        self.list.iter().find(|(name, _)| name == key).map(|(_, id)| *id)
    }

    fn contains(&self, key: &str) -> bool {
        self.get(key).is_some()
    }

    fn insert(&mut self, key: String, id: SrcId) {
        match self.list.iter_mut().find(|(name, _)| *name == key) {
            Some(found) => found.1 = id,
            None => self.list.push((key, id)),
        }
    }

    fn remove(&mut self, key: &str) {
        self.list.retain(|(name, _)| name != key);
    }

    fn values(&self) -> Vec<SrcId> {
        self.list.iter().map(|(_, id)| *id).collect()
    }
}

/// an attribute of the SELECT list, to find what ORDER BY names
struct Output {
    item: usize,
    source: SrcId,
    el: ElId,
    key: String,
}

struct Group {
    key: String,
    source: SrcId,
    name: String,
    grouping: String,
    expr: Value,
    el: Option<ElId>,
}

/// the key a group is found by: ('column', the table, the column, the date grouping)
fn group_key(source: SrcId, name: &str, grouping: &str) -> String {
    format!("column|{source}|{name}|{grouping}")
}

struct OrderEntry {
    source: SrcId,
    attr: Vec<(&'static str, Option<String>)>,
    node: Value,
}

pub struct FetchBuilder<'a> {
    text: Vec<char>,
    select: Value,
    lookup: &'a dyn TableLookup,
    pub problem: ProblemList,
    pub root: Option<SrcId>,
    pub source: Vec<Source>,
    source_list: Vec<SrcId>,
    source_by_name: Scope,
    pub is_aggregate: bool,
    is_no_lock: bool,
    root_cond_list: Vec<ElId>,
    cond_source: HashMap<ElId, SrcId>,
    /// the other table of a condition comparing the columns of two
    cond_source_other: HashMap<ElId, SrcId>,
    datasource: Option<String>,
    output_list: Vec<Output>,
    alias_taken: HashSet<String>,
    pub tree: ElTree,
    /// the FetchXML of a read of a program (tsql2csharp's ReadBuilder): a value computed when the program
    /// runs stands as {name}
    pub is_read: bool,
}

fn pos_of(node: &Value) -> i64 {
    node.get("pos").and_then(Value::as_i64).unwrap_or(0)
}

fn end_of(node: &Value) -> i64 {
    node.get("end").and_then(Value::as_i64).unwrap_or(pos_of(node) + 1)
}

/// a number as written compared to a bound, of any size
fn number_more_than(text: &str, bound: u128) -> bool {
    let digits = text.trim_start_matches('0');
    if digits.is_empty() {
        return false;
    }
    digits.len() > 38 || digits.parse::<u128>().map(|one| one > bound).unwrap_or(true)
}

pub fn sql_translate(sql: &str, lookup: &dyn TableLookup) -> Value {
    let mut builder = FetchBuilder::new(sql, Value::Null, lookup);
    let mut fetch = None;
    match sql_parse(sql) {
        Err(error) => builder.problem.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]),
        Ok(select) => {
            builder.select = select;
            match builder.build() {
                Ok(found) => fetch = Some(found),
                Err(Fail::Sql(error)) => builder.problem.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]),
                Err(Fail::Stop) => {}
            }
        }
    }
    let is_ok = fetch.is_some() && !builder.problem.is_error();
    let item_list = builder.problem.item_list();
    let table = builder.root.map(|root| builder.source[root].table.clone()).unwrap_or_default();
    json!({
        "isOk": is_ok,
        "isSqlValid": !item_list.iter().any(|one| s(one, "kind") == "sql"),
        "fetchXml": if is_ok { xml_text(&builder.tree, fetch.unwrap_or(0), 0) } else { String::new() },
        "problemList": item_list,
        "table": table,
        "isAggregate": builder.is_aggregate,
    })
}

impl<'a> FetchBuilder<'a> {
    pub fn new(text: &str, select: Value, lookup: &'a dyn TableLookup) -> FetchBuilder<'a> {
        FetchBuilder {
            text: text.chars().collect(),
            select,
            lookup,
            problem: ProblemList::new(text),
            root: None,
            source: Vec::new(),
            source_list: Vec::new(),
            source_by_name: Scope::default(),
            is_aggregate: false,
            is_no_lock: false,
            root_cond_list: Vec::new(),
            cond_source: HashMap::new(),
            cond_source_other: HashMap::new(),
            datasource: None,
            output_list: Vec::new(),
            alias_taken: HashSet::new(),
            tree: ElTree::default(),
            is_read: false,
        }
    }

    fn root(&self) -> SrcId {
        self.root.unwrap_or(0)
    }

    fn is_root(&self, id: SrcId) -> bool {
        self.source[id].parent.is_none()
    }

    /// inner joined all the way up: a condition on it may stand in its own filter
    fn is_inner_path(&self, id: SrcId) -> bool {
        let mut at = id;
        while let Some(parent) = self.source[at].parent {
            if self.source[at].link_type != "inner" {
                return false;
            }
            at = parent;
        }
        true
    }

    // ---------- the translation: the part to read first
    pub fn build(&mut self) -> Step<ElId> {
        let select = self.select.clone();
        let root = self.source_add(&select["table"], None, "", None)?;
        self.root = Some(root);
        for join in l(&select, "joinList") {
            let step = self.join_add(join);
            self.part(step);
        }
        self.is_aggregate = !l(&select, "groupList").is_empty()
            || l(&select, "itemList").iter().any(|item| t(&item["expr"]) == "func" && aggregate_name(s(&item["expr"], "name")).is_some() && !b(&item["expr"], "isOver"));
        let step = self.select_list();
        self.part(step);
        let step = self.where_();
        self.part(step);
        if let Some(having) = o(&select, "having") {
            self.problem.add(
                "error",
                "HAVING cannot be written in FetchXML: it has no filter on what was aggregated. Read the groups and keep those wanted afterwards",
                pos_of(having),
                n(having, "end") as i64 - pos_of(having),
                "",
                &[],
            );
        }
        let step = self.order_by();
        self.part(step);
        let attr = self.fetch_attr()?;
        let fetch = self.tree.make("fetch", attr, None);
        let entity = self.source_el(root);
        self.tree.add(fetch, entity);
        Ok(fetch)
    }

    /// one part of the statement translated; a part that cannot be says why and the others go on, so
    /// every problem of a statement is listed at once
    fn part(&mut self, step: Step<()>) {
        if let Err(Fail::Sql(error)) = step {
            self.problem.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]);
        }
    }

    /// an error at a node. kind: fetchxml, valid SQL that FetchXML cannot say (most are); sql, the
    /// statement itself is wrong
    fn stop(&mut self, text: &str, node: &Value, kind: &str) -> Fail {
        self.problem.add("error", text, pos_of(node), end_of(node) - pos_of(node), kind, &[]);
        Fail::Stop
    }

    fn warn(&mut self, text: &str, node: &Value, level: &str) {
        self.problem.add(level, text, pos_of(node), end_of(node) - pos_of(node), "", &[]);
    }

    pub fn snippet(&self, node: &Value) -> String {
        let text = words(&char_slice(&self.text, n(node, "pos"), n(node, "end")));
        if text.chars().count() <= 60 { text } else { text.chars().take(57).collect::<String>() + "..." }
    }

    fn known(&self, table: &str) -> Option<KnownTable> {
        self.lookup.table(table)
    }

    // ---------- the tables
    fn source_add(&mut self, table: &Value, parent: Option<SrcId>, link_type: &str, scope: Option<&mut Scope>) -> Step<SrcId> {
        let logical = s(table, "name").to_lowercase();
        let alias = so(table, "alias").filter(|one| !one.is_empty()).unwrap_or(s(table, "name")).to_string();
        let taken = match &scope {
            None => self.source_by_name.contains(&alias.to_lowercase()),
            Some(scope) => scope.contains(&alias.to_lowercase()),
        };
        if taken {
            return Err(self.stop(&format!("two tables are called {alias}: give one of them another alias"), table, "sql"));
        }
        self.source.push(Source {
            table: logical.clone(),
            alias: alias.clone(),
            parent,
            link_type: link_type.to_string(),
            link_attr: Vec::new(),
            attr_list: Vec::new(),
            order_list: Vec::new(),
            cond_list: Vec::new(),
            link_list: Vec::new(),
            is_all: false,
            is_returned: true,
        });
        let id = self.source.len() - 1;
        match scope {
            None => self.source_by_name.insert(alias.to_lowercase(), id),
            Some(scope) => scope.insert(alias.to_lowercase(), id),
        }
        self.alias_taken.insert(alias.to_lowercase());
        self.source_list.push(id);
        let part_list = l(table, "partList");
        let schema = if part_list.len() > 1 { part_list[part_list.len() - 2].as_str().unwrap_or("").to_lowercase() } else { String::new() };
        if let Some(found) = datasource_of_schema(&schema) {
            self.datasource = Some(found.to_string());
        } else if schema == "metadata" {
            return Err(self.stop(&format!("metadata.{} is not a table of rows: FetchXML reads data, the metadata is read another way", s(table, "name")), table, ""));
        }
        let hint_list: Vec<String> = l(table, "hintList").iter().map(|one| one.as_str().unwrap_or("").to_string()).collect();
        if hint_list.iter().any(|hint| hint == "NOLOCK" || hint == "READUNCOMMITTED") {
            self.is_no_lock = true;
        }
        for hint in &hint_list {
            if hint != "NOLOCK" && hint != "READUNCOMMITTED" {
                self.warn(&format!("the table hint {hint} has no word in FetchXML and is left out"), table, "note");
            }
        }
        if self.lookup.is_known() && self.known(&logical).is_none() {
            let label = self.lookup.label();
            self.warn(&format!("{} has no table {logical}, by the names read from it", if label.is_empty() { "the database".to_string() } else { label }), table, "warning");
        }
        if let Some(parent) = parent {
            self.source[parent].link_list.push(id);
        }
        Ok(id)
    }

    /// JOIN b ON b.y = a.x: a link-entity of b under a, from its column y to a's column x. What else ON
    /// says of b is the filter of the link-entity
    fn join_add(&mut self, join: &Value) -> Step<()> {
        let kind = s(join, "kind");
        if kind == "right" {
            return Err(self.stop("RIGHT JOIN cannot be written in FetchXML: start FROM the table kept whole and LEFT JOIN the other", join, ""));
        }
        if kind == "full" {
            return Err(self.stop("FULL JOIN cannot be written in FetchXML: a link-entity keeps every row of one side only", join, ""));
        }
        if kind == "cross" {
            return Err(self.stop("CROSS JOIN cannot be written in FetchXML: a link-entity joins on two equal columns", join, ""));
        }
        let link_type = if kind == "inner" { "inner" } else { "outer" };
        let scope_before = self.source_by_name.clone();
        let source = self.source_add(&join["table"], None, link_type, None)?;
        let conjunct_list = conjunct_list(&join["on"], false);
        let mut link: Option<(usize, Value, Value, SrcId)> = None;
        for (index, (cond, is_not)) in conjunct_list.iter().enumerate() {
            if *is_not {
                continue;
            }
            let Some(((one, one_source), (two, two_source))) = self.column_pair(cond)? else { continue };
            if one_source == source && two_source != source && scope_before.contains(&self.source[two_source].alias.to_lowercase()) {
                link = Some((index, one, two, two_source));
            } else if two_source == source && one_source != source && scope_before.contains(&self.source[one_source].alias.to_lowercase()) {
                link = Some((index, two, one, one_source));
            }
            if link.is_some() {
                break;
            }
        }
        let Some((index, column_own, column_parent, parent)) = link else {
            self.source_forget(source);
            let alias = self.source[source].alias.clone();
            return Err(self.stop(&format!("the join of {alias} needs two equal columns in ON ({alias}.column = other.column): FetchXML joins on nothing else"), join, ""));
        };
        self.source[source].parent = Some(parent);
        self.source[parent].link_list.push(source);
        let table = self.source[source].table.clone();
        let alias = self.source[source].alias.clone();
        self.source[source].link_attr = vec![
            ("name".into(), Some(table)),
            ("from".into(), Some(s(&column_own, "name").to_lowercase())),
            ("to".into(), Some(s(&column_parent, "name").to_lowercase())),
            ("link-type".into(), Some(link_type.into())),
            ("alias".into(), Some(alias.clone())),
        ];
        for (other, (cond, is_not)) in conjunct_list.iter().enumerate() {
            if other == index {
                continue;
            }
            let el = self.cond_el(cond, *is_not, None, None)?;
            let used = self.source_set_of(el);
            if used.iter().all(|one| *one == source) {
                self.source[source].cond_list.push(el);
            } else if link_type == "inner" {
                // an inner join keeps the rows its ON accepts: what ON says of another table is said as WHERE says it
                self.cond_place(el);
            } else {
                let text = format!(
                    "ON of a LEFT JOIN may only test the joined table ({alias}): FetchXML cannot test another table there. Move {} to WHERE if that is meant",
                    self.snippet(cond)
                );
                return Err(self.stop(&text, cond, ""));
            }
        }
        Ok(())
    }

    fn source_forget(&mut self, source: SrcId) {
        let key = self.source[source].alias.to_lowercase();
        self.source_by_name.remove(&key);
        self.source_list.retain(|one| *one != source);
    }

    /// a.x = b.y as ((x, a), (y, b)), else None
    #[allow(clippy::type_complexity)]
    fn column_pair(&mut self, cond: &Value) -> Step<Option<((Value, SrcId), (Value, SrcId))>> {
        if t(cond) != "compare" || s(cond, "op") != "=" || t(&cond["left"]) != "column" || t(&cond["right"]) != "column" {
            return Ok(None);
        }
        let one = self.column_source(&cond["left"], None, None)?;
        let two = self.column_source(&cond["right"], None, None)?;
        Ok(Some(((cond["left"].clone(), one), (cond["right"].clone(), two))))
    }

    /// the table a column is of. scope, source_inner: the names and the table of a subquery, looked at first
    fn column_source(&mut self, column: &Value, scope: Option<&Scope>, source_inner: Option<SrcId>) -> Step<SrcId> {
        if let Some(table) = so(column, "table").filter(|one| !one.is_empty()) {
            let key = table.to_lowercase();
            let mut visible_list: Vec<SrcId> = scope.map(Scope::values).unwrap_or_default();
            visible_list.extend(self.source_by_name.values());
            // by its alias; else by its own name, while it has an alias
            let found = scope.and_then(|scope| scope.get(&key)).or_else(|| self.source_by_name.get(&key)).or_else(|| visible_list.iter().copied().find(|one| self.source[*one].table == key));
            let Some(found) = found else {
                return Err(self.stop(&format!("no table of the statement is called {table}"), column, "sql"));
            };
            self.column_check(found, column);
            return Ok(found);
        }
        if let Some(inner) = source_inner {
            return Ok(inner);
        }
        let candidate_list = self.source_by_name.values();
        if candidate_list.len() == 1 {
            self.column_check(candidate_list[0], column);
            return Ok(candidate_list[0]);
        }
        let name = s(column, "name").to_lowercase();
        let known_list: Vec<(SrcId, Option<BTreeSet<String>>)> = candidate_list.iter().map(|one| (*one, self.known(&self.source[*one].table).and_then(|known| known.column_set))).collect();
        if known_list.iter().all(|(_, column_set)| column_set.is_some()) {
            let owner_list: Vec<SrcId> = known_list.iter().filter(|(_, column_set)| column_set.as_ref().is_some_and(|set| set.contains(&name))).map(|(one, _)| *one).collect();
            if owner_list.len() == 1 {
                return Ok(owner_list[0]);
            }
            if owner_list.len() > 1 {
                let said = owner_list.iter().map(|one| self.source[*one].alias.clone()).collect::<Vec<_>>().join(", ");
                let text = format!("{} is a column of {said}: say which, as {}.{}", s(column, "name"), self.source[owner_list[0]].alias, s(column, "name"));
                return Err(self.stop(&text, column, "sql"));
            }
            self.warn(&format!("no table of the statement has a column {name}, by what was read of them"), column, "warning");
            return Ok(self.root());
        }
        let text = format!("{} is taken as a column of {}, the first table: write it as table.{} when it is of a joined one", s(column, "name"), self.source[self.root()].alias, s(column, "name"));
        self.warn(&text, column, "warning");
        Ok(self.root())
    }

    fn column_check(&mut self, source: SrcId, column: &Value) {
        let column_set = self.known(&self.source[source].table).and_then(|known| known.column_set);
        if let Some(column_set) = column_set {
            if !column_set.contains(&s(column, "name").to_lowercase()) {
                let text = format!("the table {} has no column {}, by what was read of it", self.source[source].table, s(column, "name").to_lowercase());
                self.warn(&text, column, "warning");
            }
        }
    }

    // ---------- the SELECT list
    fn select_list(&mut self) -> Step<()> {
        if self.is_aggregate {
            return self.select_list_aggregate();
        }
        for index in 0..l(&self.select, "itemList").len() {
            let step = self.select_item(index);
            self.part(step);
        }
        for id in self.source_list.clone() {
            // every column is asked for: a column named again adds nothing, unless it is renamed
            if self.source[id].is_all {
                let kept: Vec<ElId> = self.source[id].attr_list.iter().copied().filter(|el| self.tree.list[*el].tag == "all-attributes" || self.tree.list[*el].attr_get("alias").is_some()).collect();
                self.source[id].attr_list = kept;
            }
        }
        Ok(())
    }

    fn select_item(&mut self, index: usize) -> Step<()> {
        let item = self.select["itemList"][index].clone();
        let expr = &item["expr"];
        if t(expr) == "star" {
            let target_list: Vec<Option<SrcId>> = match so(expr, "table").filter(|one| !one.is_empty()) {
                Some(table) => vec![self.source_by_name.get(&table.to_lowercase())],
                None => self.source_list.iter().copied().filter(|one| self.source[*one].is_returned).map(Some).collect(),
            };
            if target_list.len() == 1 && target_list[0].is_none() {
                return Err(self.stop(&format!("no table of the statement is called {}", s(expr, "table")), expr, "sql"));
            }
            for source in target_list.into_iter().flatten() {
                if !self.source[source].is_all {
                    self.source[source].is_all = true;
                    let el = self.tree.make("all-attributes", vec![], None);
                    self.source[source].attr_list.insert(0, el);
                }
            }
            return Ok(());
        }
        if t(expr) != "column" {
            let text = format!("{} is computed: FetchXML answers columns as they are stored. Select the columns and compute afterwards", self.snippet(expr));
            return Err(self.stop(&text, expr, ""));
        }
        let source = self.column_source(expr, None, None)?;
        let name = s(expr, "name").to_lowercase();
        let alias = so(&item, "alias").filter(|one| !one.is_empty() && one.to_lowercase() != name).map(str::to_string);
        let found = self.source[source].attr_list.iter().copied().find(|el| self.tree.list[*el].attr_get("name") == Some(name.as_str()) && self.tree.list[*el].attr_get("alias") == alias.as_deref());
        let el = match found {
            Some(el) => el,
            None => {
                let el = self.tree.make("attribute", vec![("name", Some(name.clone())), ("alias", alias.clone())], None);
                self.source[source].attr_list.push(el);
                el
            }
        };
        self.output_list.push(Output { item: index, source, el, key: format!("column|{source}|{name}") });
        Ok(())
    }

    // ---------- aggregates
    /// the aggregate a function of SQL is in FetchXML, None for anything else
    fn aggregate_of(&mut self, expr: &Value) -> Step<Option<&'static str>> {
        if t(expr) != "func" {
            return Ok(None);
        }
        let Some(aggregate) = aggregate_name(s(expr, "name")) else { return Ok(None) };
        if b(expr, "isOver") {
            let text = format!("{} is a window function: FetchXML has none", self.snippet(expr));
            return Err(self.stop(&text, expr, ""));
        }
        let arg_list = l(expr, "argList");
        let is_row_count = b(expr, "isStar") || (arg_list.len() == 1 && t(&arg_list[0]) == "literal" && s(&arg_list[0], "kind") != "null");
        if matches!(s(expr, "name"), "count" | "count_big") && is_row_count && !b(expr, "isDistinct") {
            return Ok(Some("count"));
        }
        Ok(Some(aggregate))
    }

    /// what a GROUP BY entry groups by: (the table, the column, the date grouping), and its column
    fn group_key_of(&mut self, expr: &Value) -> Step<(SrcId, String, String, Value)> {
        if t(expr) == "column" {
            let source = self.column_source(expr, None, None)?;
            return Ok((source, s(expr, "name").to_lowercase(), String::new(), expr.clone()));
        }
        if t(expr) == "func" && !b(expr, "isOver") {
            let arg_list = l(expr, "argList");
            let mut grouping: Option<String> = None;
            let mut column = Value::Null;
            if let Some(found) = date_group_func(s(expr, "name")).filter(|_| arg_list.len() == 1) {
                grouping = Some(found.to_string());
                column = arg_list[0].clone();
            } else if s(expr, "name") == "datepart" && arg_list.len() == 2 && t(&arg_list[0]) == "column" && !b(&arg_list[0], "table") {
                grouping = date_part(&s(&arg_list[0], "name").to_lowercase()).map(str::to_string);
                column = arg_list[1].clone();
                if grouping.is_none() {
                    let text = format!("FetchXML groups dates by year, quarter, month, week or day, not by {}", s(&arg_list[0], "name"));
                    return Err(self.stop(&text, expr, ""));
                }
            }
            if let Some(grouping) = grouping {
                if t(&column) == "column" {
                    let source = self.column_source(&column, None, None)?;
                    return Ok((source, s(&column, "name").to_lowercase(), grouping, column));
                }
            }
        }
        let text = format!("{} is computed: FetchXML groups by a column, or by the year, quarter, month, week or day of a date", self.snippet(expr));
        Err(self.stop(&text, expr, ""))
    }

    fn alias_new(&mut self, wanted: &str) -> String {
        let (mut alias, mut count) = (wanted.to_string(), 1);
        while self.alias_taken.contains(&alias.to_lowercase()) {
            count += 1;
            alias = format!("{wanted}_{count}");
        }
        self.alias_taken.insert(alias.to_lowercase());
        alias
    }

    /// with an aggregate or GROUP BY, every attribute is an aggregate or what the rows are grouped by, each
    /// under an alias
    fn select_list_aggregate(&mut self) -> Step<()> {
        let mut group_list: Vec<Group> = Vec::new();
        for expr in l(&self.select, "groupList").to_vec() {
            match self.group_key_of(&expr) {
                Ok((source, name, grouping, _column)) => group_list.push(Group { key: group_key(source, &name, &grouping), source, name, grouping, expr, el: None }),
                Err(Fail::Stop) => {}
                Err(error) => return Err(error),
            }
        }
        for index in 0..l(&self.select, "itemList").len() {
            let step = self.select_item_aggregate(index, &mut group_list);
            self.part(step);
        }
        for index in 0..group_list.len() {
            if group_list[index].el.is_none() {
                // grouped by and not selected: FetchXML answers it all the same
                let el = self.group_attr(&mut group_list[index], None);
                let alias = self.tree.list[el].attr_get("alias").unwrap_or("").to_string();
                let expr = group_list[index].expr.clone();
                let text = format!("{} is grouped by, so FetchXML answers it as a column too (as {alias})", self.snippet(&expr));
                self.warn(&text, &expr, "note");
            }
        }
        Ok(())
    }

    fn group_attr(&mut self, group: &mut Group, alias: Option<&str>) -> ElId {
        let alias = match alias {
            Some(alias) => alias.to_string(),
            None => {
                let wanted = format!("{}{}", group.name, if group.grouping.is_empty() { String::new() } else { format!("_{}", group.grouping) });
                self.alias_new(&wanted)
            }
        };
        let el = self.tree.make(
            "attribute",
            vec![
                ("name", Some(group.name.clone())),
                ("groupby", Some("true".into())),
                ("dategrouping", Some(group.grouping.clone()).filter(|one| !one.is_empty())),
                ("alias", Some(alias.clone())),
            ],
            None,
        );
        self.alias_taken.insert(alias.to_lowercase());
        group.el = Some(el);
        self.source[group.source].attr_list.push(el);
        el
    }

    fn select_item_aggregate(&mut self, index: usize, group_list: &mut [Group]) -> Step<()> {
        let item = self.select["itemList"][index].clone();
        let expr = item["expr"].clone();
        if t(&expr) == "star" {
            return Err(self.stop("* cannot stand beside an aggregate or GROUP BY: name the columns grouped by", &expr, "sql"));
        }
        if let Some(aggregate) = self.aggregate_of(&expr)? {
            let (source, name, wanted) = if aggregate == "count" {
                let source = self.root();
                let name = self.primary_id_of(source, &expr);
                (source, name, "count".to_string())
            } else {
                let arg_list = l(&expr, "argList");
                if arg_list.len() != 1 || t(&arg_list[0]) != "column" {
                    let text = format!("{} aggregates something computed: FetchXML aggregates one column", self.snippet(&expr));
                    return Err(self.stop(&text, &expr, ""));
                }
                let source = self.column_source(&arg_list[0], None, None)?;
                let name = s(&arg_list[0], "name").to_lowercase();
                let func = if s(&expr, "name") != "count_big" { s(&expr, "name") } else { "count" };
                (source, name.clone(), format!("{name}_{func}"))
            };
            if b(&expr, "isDistinct") && aggregate != "countcolumn" {
                let text = format!("{}: FetchXML counts distinct values (COUNT(DISTINCT column)) and aggregates nothing else distinctly", self.snippet(&expr));
                return Err(self.stop(&text, &expr, ""));
            }
            let alias = match so(&item, "alias").filter(|one| !one.is_empty()) {
                Some(alias) => alias.to_string(),
                None => self.alias_new(&wanted),
            };
            self.alias_taken.insert(alias.to_lowercase());
            let el = self.tree.make(
                "attribute",
                vec![
                    ("name", Some(name.clone())),
                    ("aggregate", Some(aggregate.into())),
                    ("distinct", if b(&expr, "isDistinct") { Some("true".into()) } else { None }),
                    ("alias", Some(alias)),
                ],
                None,
            );
            self.source[source].attr_list.push(el);
            self.output_list.push(Output { item: index, source, el, key: format!("aggregate|{aggregate}|{source}|{name}|{}", b(&expr, "isDistinct")) });
            return Ok(());
        }
        let (source, name, grouping, _column) = self.group_key_of(&expr)?;
        let key = group_key(source, &name, &grouping);
        let Some(at) = group_list.iter().position(|one| one.key == key) else {
            let text = format!("{} is neither aggregated nor in GROUP BY", self.snippet(&expr));
            return Err(self.stop(&text, &expr, "sql"));
        };
        let el = match group_list[at].el {
            Some(el) => el,
            None => {
                let alias = so(&item, "alias").filter(|one| !one.is_empty()).map(str::to_string);
                self.group_attr(&mut group_list[at], alias.as_deref())
            }
        };
        self.output_list.push(Output { item: index, source, el, key });
        Ok(())
    }

    /// the column COUNT(*) counts: the primary key of the table, which every row has
    fn primary_id_of(&mut self, source: SrcId, node: &Value) -> String {
        let table = self.source[source].table.clone();
        if let Some(known) = self.known(&table).filter(|known| !known.primary_id.is_empty()) {
            return known.primary_id;
        }
        if ACTIVITY_TABLE_LIST.contains(&table.as_str()) {
            return "activityid".into();
        }
        let text = format!(
            "COUNT(*) is written as the count of {table}id, taken to be the primary key of {table}: choose a database whose table names were read to have it looked up"
        );
        self.warn(&text, node, "note");
        format!("{table}id")
    }

    // ---------- WHERE
    fn where_(&mut self) -> Step<()> {
        let Some(cond) = o(&self.select, "where").cloned() else { return Ok(()) };
        for (cond, is_not) in conjunct_list(&cond, false) {
            let step = self.where_conjunct(&cond, is_not);
            self.part(step);
        }
        Ok(())
    }

    fn where_conjunct(&mut self, cond: &Value, is_not: bool) -> Step<()> {
        if t(cond) == "exists" || (t(cond) == "in" && b(cond, "select")) {
            return self.subquery_link(cond, is_not != b(cond, "isNot"));
        }
        let el = self.cond_el(cond, is_not, None, None)?;
        self.cond_place(el);
        Ok(())
    }

    /// where a condition of WHERE stands: in the filter of the one table it tests when that table is inner
    /// joined all the way up, else in the filter of the entity, naming the table it tests (entityname),
    /// which is tested after the join as WHERE is
    fn cond_place(&mut self, el: ElId) {
        let used = self.source_set_of(el);
        if used.len() == 1 {
            let only = *used.iter().next().unwrap_or(&0);
            if !self.is_root(only) && self.is_inner_path(only) {
                self.source[only].cond_list.push(el);
                return;
            }
        }
        self.entity_name_set(el);
        self.root_cond_list.push(el);
    }

    fn source_set_of(&self, el: ElId) -> BTreeSet<SrcId> {
        let found = &self.tree.list[el];
        if found.tag == "condition" {
            let mut out = BTreeSet::new();
            if let Some(source) = self.cond_source.get(&el) {
                out.insert(*source);
            }
            if let Some(other) = self.cond_source_other.get(&el) {
                out.insert(*other);
            }
            return out;
        }
        found.child_list.iter().flat_map(|child| self.source_set_of(*child)).collect()
    }

    fn entity_name_set(&mut self, el: ElId) {
        if self.tree.list[el].tag == "condition" {
            let source = self.cond_source.get(&el).copied().unwrap_or(0);
            if !self.is_root(source) {
                let alias = self.source[source].alias.clone();
                let attr = &mut self.tree.list[el].attr;
                let value = attr.iter().find(|(key, _)| key == "entityname").map(|(_, value)| value.clone()).unwrap_or(alias);
                attr.retain(|(key, _)| key != "entityname");
                attr.insert(0, ("entityname".into(), value));
            }
            return;
        }
        for child in self.tree.list[el].child_list.clone() {
            self.entity_name_set(child);
        }
    }

    /// a condition of SQL as a filter or a condition. is_not: its opposite is wanted (NOT is pushed down to
    /// the conditions, each said by its opposite operator)
    fn cond_el(&mut self, cond: &Value, is_not: bool, scope: Option<&Scope>, source_inner: Option<SrcId>) -> Step<ElId> {
        let kind = t(cond);
        if kind == "not" {
            return self.cond_el(&cond["item"], !is_not, scope, source_inner);
        }
        if kind == "and" || kind == "or" {
            let filter_type = if !is_not { kind } else if kind == "and" { "or" } else { "and" };
            let el = self.tree.make("filter", vec![("type", Some(filter_type.into()))], None);
            for item in l(cond, "itemList") {
                let child = self.cond_el(item, is_not, scope, source_inner)?;
                let child_el = &self.tree.list[child];
                if child_el.tag == "filter" && child_el.attr_get("type") == Some(filter_type) {
                    let grand = child_el.child_list.clone();
                    self.tree.list[el].child_list.extend(grand);
                } else {
                    self.tree.add(el, child);
                }
            }
            return Ok(el);
        }
        if kind == "exists" || (kind == "in" && b(cond, "select")) {
            let text = format!("{}: a query inside a condition is translated only where every condition must hold (joined by AND at the top of WHERE)", self.snippet(cond));
            return Err(self.stop(&text, cond, ""));
        }
        if kind == "compare" {
            return self.cond_compare(cond, is_not, scope, source_inner);
        }
        let column = &cond["expr"];
        if t(column) != "column" {
            let text = format!("{} is computed: a FetchXML condition tests a column as it is stored", self.snippet(column));
            return Err(self.stop(&text, column, ""));
        }
        let source = self.column_source(column, scope, source_inner)?;
        let flip = b(cond, "isNot") != is_not;
        if kind == "null" {
            return Ok(self.condition(source, column, if flip { "not-null" } else { "null" }, None, None, None));
        }
        if kind == "like" {
            if let Some(escape) = o(cond, "escape") {
                return Err(self.stop("LIKE ... ESCAPE cannot be written in FetchXML", escape, ""));
            }
            let pattern = &cond["pattern"];
            if t(pattern) != "literal" || s(pattern, "kind") != "string" {
                return Err(self.stop("LIKE is followed by a pattern written as a text", pattern, ""));
            }
            return Ok(self.condition(source, column, if flip { "not-like" } else { "like" }, Some(s(pattern, "value").to_string()), None, None));
        }
        if kind == "between" {
            let low = self.value_of(&cond["low"])?;
            let high = self.value_of(&cond["high"])?;
            return Ok(self.condition(source, column, if flip { "not-between" } else { "between" }, None, Some(vec![low, high]), None));
        }
        if kind == "in" {
            let mut value_list = Vec::new();
            for item in l(cond, "itemList") {
                value_list.push(self.value_of(item)?);
            }
            return Ok(self.condition(source, column, if flip { "not-in" } else { "in" }, None, Some(value_list), None));
        }
        let text = format!("{} cannot be written in FetchXML", self.snippet(cond));
        Err(self.stop(&text, cond, ""))
    }

    fn cond_compare(&mut self, cond: &Value, is_not: bool, scope: Option<&Scope>, source_inner: Option<SrcId>) -> Step<ElId> {
        let mut operator = compare_operator(s(cond, "op")).to_string();
        let (mut left, mut right) = (cond["left"].clone(), cond["right"].clone());
        if t(&left) != "column" && t(&right) == "column" {
            std::mem::swap(&mut left, &mut right);
            operator = operator_flip(&operator);
        }
        if t(&left) != "column" {
            let text = format!("{} is computed: a FetchXML condition compares a column, as it is stored, with a value", self.snippet(&left));
            return Err(self.stop(&text, &left, ""));
        }
        let mut source = self.column_source(&left, scope, source_inner)?;
        if t(&right) == "func" {
            if let Some((name, count)) = operator_func(s(&right, "name")) {
                // a FetchXML operator written as a function: createdon = lastxdays(7)
                let mut name = name.to_string();
                if operator != "eq" && operator != "ne" {
                    let text = format!("{}() is the FetchXML operator {name}: a column is compared with it by = only", s(&right, "name"));
                    return Err(self.stop(&text, cond, ""));
                }
                if (operator == "ne") != is_not {
                    match operator_not(&name) {
                        Some(opposite) => name = opposite.to_string(),
                        None => {
                            let text = format!("the FetchXML operator {name} has no opposite: {} cannot be said", self.snippet(cond));
                            return Err(self.stop(&text, cond, ""));
                        }
                    }
                }
                let arg_list = l(&right, "argList").to_vec();
                if count >= 0 && arg_list.len() as i64 != count {
                    let text = format!("{}() takes {count} value{}: it is the FetchXML operator {name}", s(&right, "name"), if count == 1 { "" } else { "s" });
                    return Err(self.stop(&text, &right, "sql"));
                }
                let mut value_list = Vec::new();
                for arg in &arg_list {
                    value_list.push(self.value_of(arg)?);
                }
                if count == 1 {
                    let value = value_list.into_iter().next();
                    return Ok(self.condition(source, &left, &name, value, None, None));
                }
                return Ok(self.condition(source, &left, &name, None, if count != 0 { Some(value_list) } else { None }, None));
            }
        }
        if is_not {
            operator = operator_not(&operator).unwrap_or("eq").to_string();
        }
        if t(&right) == "column" && !b(&right, "table") && s(&right, "name").to_uppercase() == "CURRENT_USER" {
            if operator != "eq" && operator != "ne" {
                return Err(self.stop("CURRENT_USER is compared by = or <>: it is the FetchXML operator eq-userid", cond, ""));
            }
            return Ok(self.condition(source, &left, if operator == "eq" { "eq-userid" } else { "ne-userid" }, None, None, None));
        }
        if t(&right) == "column" {
            let mut other = self.column_source(&right, scope, source_inner)?;
            self.warn("a column compared with a column is written with valueof, which Dataverse online understands; an on-premises server may refuse it", cond, "note");
            if other == source {
                return Ok(self.condition(source, &left, &operator, None, None, Some(s(&right, "name").to_lowercase())));
            }
            if self.is_root(other) {
                // the entity has no alias to name: its column is the one tested, the other the value
                std::mem::swap(&mut source, &mut other);
                std::mem::swap(&mut left, &mut right);
                operator = operator_flip(&operator);
            }
            let value_of = format!("{}.{}", self.source[other].alias, s(&right, "name").to_lowercase());
            let el = self.condition(source, &left, &operator, None, None, Some(value_of));
            self.cond_source_other.insert(el, other);
            return Ok(el);
        }
        if t(&right) == "literal" && s(&right, "kind") == "null" {
            let text = format!("{} is never true in SQL: write IS NULL or IS NOT NULL", self.snippet(cond));
            return Err(self.stop(&text, cond, "sql"));
        }
        let value = self.value_of(&right)?;
        Ok(self.condition(source, &left, &operator, Some(value), None, None))
    }

 fn value_of(&mut self, node: &Value) -> Step<String> {
        if self.is_read && t(node) == "placeholder" {
            return Ok(format!("{{{}}}", s(node, "name")));
        }
        if t(node) == "literal" && s(node, "kind") != "null" {
            return Ok(match &node["value"] {
                Value::String(text) => text.clone(),
                other => dmt_base::value::text_of(other),
            });
        }
        if t(node) == "param" {
            let text = format!("the parameter {} is written as it is: put its value in its place before the query is sent", s(node, "name"));
            self.warn(&text, node, "warning");
            return Ok(s(node, "name").to_string());
        }
        if t(node) == "func" && ["getdate", "getutcdate", "sysdatetime", "sysutcdatetime", "current_timestamp", "dateadd", "datediff"].contains(&s(node, "name")) {
            let text = format!(
                "{} is computed: FetchXML has operators for dates in its place, written as functions: createdon = today(), createdon = lastxdays(7), createdon = olderthanxmonths(3)",
                self.snippet(node)
            );
            return Err(self.stop(&text, node, ""));
        }
        let text = format!("{} is computed: a FetchXML condition compares a column with a value written out", self.snippet(node));
        Err(self.stop(&text, node, ""))
    }

    fn condition(&mut self, source: SrcId, column: &Value, operator: &str, value: Option<String>, value_list: Option<Vec<String>>, value_of: Option<String>) -> ElId {
        let attribute = s(column, "name").to_lowercase();
        let is_value_of = value_of.is_some();
        let el = self.tree.make("condition", vec![("attribute", Some(attribute.clone())), ("operator", Some(operator.into())), ("value", value), ("valueof", value_of)], None);
        for one in value_list.unwrap_or_default() {
            let child = self.tree.make("value", vec![], Some(one));
            self.tree.add(el, child);
        }
        self.cond_source.insert(el, source);
        if OPERATOR_NULL_KEPT.contains(&operator) && !is_value_of {
            let filled = self.tree.make("condition", vec![("attribute", Some(attribute)), ("operator", Some("not-null".into()))], None);
            self.cond_source.insert(filled, source);
            let both = self.tree.make("filter", vec![("type", Some("and".into()))], None);
            self.tree.list[both].child_list = vec![el, filled];
            return both;
        }
        el
    }

    // ---------- a query inside WHERE: IN (SELECT ...), EXISTS (SELECT ...)
    /// the rows having (or not having) a row of another table: a link-entity that tests without answering
    /// columns. Not having one is an outer join whose row is missing
    fn subquery_link(&mut self, cond: &Value, is_not: bool) -> Step<()> {
        let sub = cond["select"].clone();
        for (key, word) in [("joinList", "JOIN"), ("groupList", "GROUP BY"), ("having", "HAVING"), ("top", "TOP"), ("offset", "OFFSET")] {
            if b(&sub, key) {
                return Err(self.stop(&format!("a query inside a condition reads one table with WHERE: its {word} cannot be written in FetchXML"), &sub, ""));
            }
        }
        let mut scope = Scope::default();
        let source = self.source_add(&sub["table"], None, "in", Some(&mut scope))?;
        self.source[source].is_returned = false;
        let mut conjunct = o(&sub, "where").map(|cond| conjunct_list(cond, false)).unwrap_or_default();
        let (parent, column_parent, column_own, mut link_type) = if t(cond) == "in" {
            if t(&cond["expr"]) != "column" {
                let text = format!("{} is computed: IN (SELECT ...) tests a column", self.snippet(&cond["expr"]));
                return Err(self.stop(&text, &cond["expr"], ""));
            }
            let item_list = l(&sub, "itemList");
            let item = if item_list.len() == 1 { Some(item_list[0]["expr"].clone()) } else { None };
            let Some(item) = item.filter(|item| t(item) == "column") else {
                return Err(self.stop("the query of IN selects one column: the one compared", &sub, ""));
            };
            let parent = self.column_source(&cond["expr"], None, None)?;
            self.column_source(&item, Some(&scope), Some(source))?;
            (parent, cond["expr"].clone(), item, "in".to_string())
        } else {
            let mut link: Option<(usize, Value, Value, SrcId)> = None;
            for (index, (inner, inner_not)) in conjunct.iter().enumerate() {
                if *inner_not || t(inner) != "compare" || s(inner, "op") != "=" || t(&inner["left"]) != "column" || t(&inner["right"]) != "column" {
                    continue;
                }
                let left_source = self.column_source(&inner["left"], Some(&scope), Some(source))?;
                let right_source = self.column_source(&inner["right"], Some(&scope), Some(source))?;
                if left_source == source && right_source != source {
                    link = Some((index, inner["left"].clone(), inner["right"].clone(), right_source));
                } else if right_source == source && left_source != source {
                    link = Some((index, inner["right"].clone(), inner["left"].clone(), left_source));
                }
                if link.is_some() {
                    break;
                }
            }
            let Some((index, column_own, column_parent, parent)) = link else {
                let text = format!("EXISTS needs, in the WHERE of its query, a column of {} equal to a column of a table outside it: that is what FetchXML joins on", self.source[source].alias);
                return Err(self.stop(&text, cond, ""));
            };
            conjunct.remove(index);
            (parent, column_parent, column_own, "exists".to_string())
        };
        if is_not {
            // its alias is named by the condition of the entity: it must be the only one of that name
            link_type = "outer".into();
            let alias = self.source[source].alias.to_lowercase();
            if self.source_by_name.contains(&alias) || self.source_list.iter().filter(|one| self.source[**one].alias.to_lowercase() == alias).count() > 1 {
                let wanted = self.source[source].alias.clone();
                self.source[source].alias = self.alias_new(&wanted);
            }
        }
        self.source[source].link_type = link_type.clone();
        self.source[source].parent = Some(parent);
        self.source[parent].link_list.push(source);
        let table = self.source[source].table.clone();
        let alias = self.source[source].alias.clone();
        self.source[source].link_attr = vec![
            ("name".into(), Some(table)),
            ("from".into(), Some(s(&column_own, "name").to_lowercase())),
            ("to".into(), Some(s(&column_parent, "name").to_lowercase())),
            ("link-type".into(), Some(link_type.clone())),
            ("alias".into(), if is_not { Some(alias) } else { None }),
        ];
        for (inner, inner_not) in &conjunct {
            let el = self.cond_el(inner, *inner_not, Some(&scope), Some(source))?;
            if !self.source_set_of(el).iter().all(|one| *one == source) {
                let text = format!("{} tests a table outside the query it stands in: only the two equal columns may", self.snippet(inner));
                return Err(self.stop(&text, inner, ""));
            }
            self.source[source].cond_list.push(el);
        }
        if is_not {
            let missing = self.condition(source, &column_own, "null", None, None, None);
            self.entity_name_set(missing);
            self.root_cond_list.push(missing);
            if t(cond) == "in" {
                self.warn(
                    "NOT IN (SELECT ...) is written as the rows with no such row in the other table: unlike SQL, a NULL among the values of the query does not empty the answer",
                    cond,
                    "note",
                );
            }
        } else {
            let text = format!(
                "{} is written as a link-entity of link-type {link_type}, which Dataverse online understands; an on-premises server may refuse it",
                if link_type == "in" { "IN (SELECT ...)" } else { "EXISTS" }
            );
            self.warn(&text, cond, "note");
        }
        Ok(())
    }

    // ---------- ORDER BY
    fn order_by(&mut self) -> Step<()> {
        let mut entry_list: Vec<OrderEntry> = Vec::new();
        for order in l(&self.select, "orderList").to_vec() {
            match self.order_entry(&order) {
                Ok(entry) => entry_list.push(entry),
                Err(Fail::Stop) => {}
                Err(error) => return Err(error),
            }
        }
        // the orders of the entity come first in FetchXML: an order of a joined table standing before one of
        // the entity must be written on the entity, naming its table
        let last_root = entry_list.iter().enumerate().filter(|(_, entry)| self.is_root(entry.source)).map(|(index, _)| index as i64).max().unwrap_or(-1);
        for (index, entry) in entry_list.into_iter().enumerate() {
            let source = entry.source;
            if !self.is_root(source) && (index as i64) < last_root && !self.is_aggregate {
                let mut attr = vec![("entityname", Some(self.source[source].alias.clone()))];
                attr.extend(entry.attr);
                let el = self.tree.make("order", attr, None);
                let root = self.root();
                self.source[root].order_list.push(el);
                self.warn(
                    "an order by a joined table standing before one by the first table is written with entityname, which Dataverse online understands; an on-premises server may refuse it",
                    &entry.node,
                    "note",
                );
            } else {
                let el = self.tree.make("order", entry.attr, None);
                self.source[source].order_list.push(el);
            }
        }
        Ok(())
    }

    fn order_entry(&mut self, order: &Value) -> Step<OrderEntry> {
        let expr = order["expr"].clone();
        let descending = if b(order, "isDesc") { Some("true".to_string()) } else { None };
        let mut output: Option<usize> = None;
        if t(&expr) == "literal" && s(&expr, "kind") == "number" {
            // ORDER BY 2: the second of the SELECT list
            let index: usize = if is_digit(s(&expr, "value")) { s(&expr, "value").parse().unwrap_or(0) } else { 0 };
            let item_count = l(&self.select, "itemList").len();
            let wanted = if index > 0 && index <= item_count { Some(index - 1) } else { None };
            output = wanted.and_then(|wanted| self.output_list.iter().position(|one| one.item == wanted));
            if output.is_none() {
                let text = format!("ORDER BY {} names no column of the SELECT list that FetchXML answers", s(&expr, "value"));
                return Err(self.stop(&text, &expr, "sql"));
            }
        } else if t(&expr) == "column" && !b(&expr, "table") {
            let name = s(&expr, "name").to_lowercase();
            output = self.output_list.iter().position(|one| so(&self.select["itemList"][one.item], "alias").is_some_and(|alias| !alias.is_empty() && alias.to_lowercase() == name));
        }
        if output.is_none() && self.is_aggregate {
            let aggregate = self.aggregate_of(&expr)?;
            let arg_list = l(&expr, "argList").to_vec();
            if aggregate == Some("count") {
                output = self.output_list.iter().position(|one| one.key.starts_with("aggregate|count|"));
            } else if let Some(aggregate) = aggregate.filter(|_| arg_list.len() == 1 && t(&arg_list[0]) == "column") {
                let source = self.column_source(&arg_list[0], None, None)?;
                let key = format!("aggregate|{aggregate}|{source}|{}|{}", s(&arg_list[0], "name").to_lowercase(), b(&expr, "isDistinct"));
                output = self.output_list.iter().position(|one| one.key == key);
            } else {
                let (source_of, name, grouping, _) = self.group_key_of(&expr)?;
                let key = group_key(source_of, &name, &grouping);
                output = self.output_list.iter().position(|one| one.key == key);
                if output.is_none() {
                    // grouped by, not selected: its attribute was added with an alias of its own
                    for source in self.source_list.clone() {
                        for el in self.source[source].attr_list.clone() {
                            let found = &self.tree.list[el];
                            if found.attr_get("groupby").is_some_and(|one| !one.is_empty())
                                && group_key(source, found.attr_get("name").unwrap_or(""), found.attr_get("dategrouping").unwrap_or("")) == key
                            {
                                let alias = found.attr_get("alias").unwrap_or("").to_string();
                                return Ok(OrderEntry { source, attr: vec![("alias", Some(alias)), ("descending", descending)], node: expr });
                            }
                        }
                    }
                }
            }
            if output.is_none() {
                let text = format!("{}: with aggregates, FetchXML orders by what the SELECT list answers. Add it there", self.snippet(&expr));
                return Err(self.stop(&text, &expr, ""));
            }
        }
        if let Some(at) = output {
            let (source, el) = (self.output_list[at].source, self.output_list[at].el);
            let found = &self.tree.list[el];
            if self.is_aggregate {
                return Ok(OrderEntry { source, attr: vec![("alias", found.attr_get("alias").map(str::to_string)), ("descending", descending)], node: expr });
            }
            return Ok(OrderEntry { source, attr: vec![("attribute", found.attr_get("name").map(str::to_string)), ("descending", descending)], node: expr });
        }
        if t(&expr) != "column" {
            let text = format!("{} is computed: FetchXML orders by a column as it is stored", self.snippet(&expr));
            return Err(self.stop(&text, &expr, ""));
        }
        let source = self.column_source(&expr, None, None)?;
        Ok(OrderEntry { source, attr: vec![("attribute", Some(s(&expr, "name").to_lowercase())), ("descending", descending)], node: expr })
    }

    // ---------- the fetch element and the elements of the tables
    fn fetch_attr(&mut self) -> Step<Vec<(&'static str, Option<String>)>> {
        let select = self.select.clone();
        let mut attr: Vec<(&'static str, Option<String>)> = Vec::new();
        if let Some(top) = o(&select, "top").filter(|_| b(&select, "top")) {
            let said = self.number_of(top, "TOP")?;
            if is_digit(&said) && number_more_than(&said, TOP_MAX) {
                self.warn(&format!("top is at most {TOP_MAX} in FetchXML: for more rows leave TOP out and read page after page"), top, "warning");
            }
            attr.push(("top", Some(said)));
        }
        if let Some(offset_node) = o(&select, "offset") {
            match o(&select, "fetch") {
                None => self.problem.add("error", "OFFSET without FETCH NEXT cannot be written in FetchXML: it reads pages of a given size", pos_of(offset_node), 6, "", &[]),
                Some(fetch) => {
                    let offset = self.number_of(offset_node, "OFFSET")?;
                    let count = self.number_of(fetch, "FETCH NEXT")?;
                    let (offset_number, count_number) = (offset.parse::<u128>().ok(), count.parse::<u128>().ok());
                    match (is_digit(&offset) && is_digit(&count), offset_number, count_number) {
                        (true, Some(offset_number), Some(count_number)) if count_number > 0 && offset_number % count_number == 0 => {
                            attr.push(("count", Some(count.clone())));
                            attr.push(("page", Some((offset_number / count_number + 1).to_string())));
                            if count_number > TOP_MAX {
                                self.warn(&format!("a page is at most {TOP_MAX} rows in FetchXML"), fetch, "warning");
                            }
                        }
                        _ => self.problem.add(
                            "error",
                            "FetchXML reads whole pages: OFFSET must be a multiple of the rows fetched (OFFSET 50 ROWS FETCH NEXT 25 ROWS ONLY is page 3 of 25)",
                            pos_of(offset_node),
                            n(fetch, "end") as i64 - pos_of(offset_node),
                            "",
                            &[],
                        ),
                    }
                    if let Some(top) = o(&select, "top") {
                        self.problem.add("error", "TOP and OFFSET ... FETCH cannot stand together", pos_of(top), 3, "sql", &[]);
                    }
                }
            }
        }
        if b(&select, "isDistinct") {
            attr.push(("distinct", Some("true".into())));
        }
        if self.is_aggregate {
            attr.push(("aggregate", Some("true".into())));
        }
        if self.is_no_lock {
            attr.push(("no-lock", Some("true".into())));
        }
        if let Some(datasource) = self.datasource.clone() {
            attr.push(("datasource", Some(datasource)));
        }
        let mut hint_list: Vec<&str> = Vec::new();
        for option in l(&select, "optionList") {
            match option_hint(&s(option, "text").replace(' ', "").to_uppercase()) {
                Some(hint) => hint_list.push(hint),
                None => self.warn(&format!("OPTION ({}) has no word in FetchXML and is left out", s(option, "text")), option, "note"),
            }
        }
        if !hint_list.is_empty() {
            attr.push(("options", Some(hint_list.join(","))));
        }
        Ok(attr)
    }

    fn number_of(&mut self, node: &Value, what: &str) -> Step<String> {
        if t(node) == "param" {
            let text = format!("the parameter {} is written as it is: put its value in its place before the query is sent", s(node, "name"));
            self.warn(&text, node, "warning");
            return Ok(s(node, "name").to_string());
        }
        if t(node) == "literal" && s(node, "kind") == "number" && is_digit(s(node, "value")) {
            return Ok(s(node, "value").to_string());
        }
        Err(self.stop(&format!("{what} is followed by a whole number"), node, "sql"))
    }

    fn source_el(&mut self, source: SrcId) -> ElId {
        let el = if self.is_root(source) {
            let table = self.source[source].table.clone();
            self.tree.make("entity", vec![("name", Some(table))], None)
        } else {
            let attr: Vec<(String, Option<String>)> = self.source[source].link_attr.clone();
            let attr: Vec<(&str, Option<String>)> = attr.iter().map(|(key, value)| (key.as_str(), value.clone())).collect();
            self.tree.make("link-entity", attr, None)
        };
        let child_list: Vec<ElId> = self.source[source].attr_list.iter().chain(self.source[source].order_list.iter()).copied().collect();
        self.tree.list[el].child_list.extend(child_list);
        let cond_list = if self.is_root(source) { self.root_cond_list.clone() } else { self.source[source].cond_list.clone() };
        if cond_list.len() == 1 && self.tree.list[cond_list[0]].tag == "filter" {
            self.tree.add(el, cond_list[0]);
        } else if !cond_list.is_empty() {
            let both = self.tree.make("filter", vec![("type", Some("and".into()))], None);
            self.tree.add(el, both);
            for one in cond_list {
                let found = &self.tree.list[one];
                let part: Vec<ElId> = if found.tag == "filter" && found.attr_get("type") == Some("and") { found.child_list.clone() } else { vec![one] };
                self.tree.list[both].child_list.extend(part);
            }
        }
        for link in self.source[source].link_list.clone() {
            let child = self.source_el(link);
            self.tree.add(el, child);
        }
        el
    }
}

/// the conditions that must all hold: AND taken apart, NOT (a OR b) too
pub fn conjunct_list(cond: &Value, is_not: bool) -> Vec<(Value, bool)> {
    let mut out = Vec::new();
    conjunct_into(cond, is_not, &mut out);
    out
}

fn conjunct_into(cond: &Value, is_not: bool, out: &mut Vec<(Value, bool)>) {
    if t(cond) == "not" {
        conjunct_into(&cond["item"], !is_not, out);
    } else if (t(cond) == "and" && !is_not) || (t(cond) == "or" && is_not) {
        for item in l(cond, "itemList") {
            conjunct_into(item, is_not, out);
        }
    } else {
        out.push((cond.clone(), is_not));
    }
}
