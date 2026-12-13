//! A conversion of T-SQL to a program (python's `dmt/sql2fetchxml/tsql2csharp.py` program_convert, option_check,
//! plan_for_reader, and tsql2javascript.py): the batch resolved, the statement read widely, the plan built,
//! and the plan written as the files of a program by the writer of its language (csharp.rs, javascript.rs).
//!
//! ```text
//! program_convert(sql, name, option, lookup, writer) -> { isConverted, isSqlValid, name, option, problemList,
//!                                                        statement, plan, fileList }
//! ```
//!
//! A text is never half converted: with one error there is no plan and no file. An error says its kind: sql
//! (the text is not T-SQL as it can be read), convert (valid T-SQL that has no rule here). Every place is a
//! place of the text as it was given, also of what a variable of the batch holds.

use std::sync::OnceLock;

use regex::Regex;
use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};

use crate::batch::batch_resolve;
use crate::node::{l, s};
use crate::parse::sql_parse_wide;
use crate::plan::{LINK_ENTITY_MAX, Plan, PlanOption, PlanVariable, ReadSpec, plan_build};
use crate::translate::{ProblemList, TableLookup};

pub const NAME_DEFAULT: &str = "TsqlBatch";

fn variable_name_regex() -> &'static Regex {
    static FOUND: OnceLock<Regex> = OnceLock::new();
    FOUND.get_or_init(|| Regex::new(r"^@?[A-Za-z_#][\w#$@]*$").expect("the name of a variable"))
}

/// the name of the program, of what a person calls it: its letters and digits, each word with a capital
pub fn class_name_of(name: &str, fallback: &str) -> String {
    let out: String = name
        .split(|one: char| !one.is_ascii_alphanumeric())
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut chars = part.chars();
            let first = chars.next().map(|one| one.to_uppercase().collect::<String>()).unwrap_or_default();
            first + chars.as_str()
        })
        .collect();
    if out.is_empty() {
        return fallback.to_string();
    }
    if out.starts_with(|one: char| one.is_ascii_alphabetic()) { out } else { format!("Batch{out}") }
}

/// the variables given from outside the text, as names without @: each is a setting of the program
pub fn input_list_check(input_list: &Value) -> Result<Vec<String>> {
    let refused = || invalid("inputList is a list of the names of variables (@name) given from outside the text");
    let Some(list) = input_list.as_array() else { return Err(refused()) };
    let mut out: Vec<String> = Vec::new();
    for one in list {
        let Some(text) = one.as_str() else { return Err(refused()) };
        let stripped = dmt_base::value::strip(text);
        if !variable_name_regex().is_match(stripped) || stripped.starts_with("@@") {
            return Err(refused());
        }
    }
    for one in list {
        let name = dmt_base::value::strip(one.as_str().unwrap_or("")).trim_start_matches('@').to_string();
        if !out.iter().any(|taken| taken.to_lowercase() == name.to_lowercase()) {
            out.push(name);
        }
    }
    Ok(out)
}

/// a whole number of python (not a truth)
fn is_int(value: &Value) -> bool {
    value.as_i64().is_some() || value.as_u64().is_some()
}

/// the options of a conversion checked: of C# (sdk) or of JavaScript (runtime), the rest the same
pub fn option_check(option: Option<&Value>, language: &str) -> Result<Map<String, Value>> {
    let (choice, choice_default, choice_list, what): (&str, &str, Vec<&str>, &str) = if language == "javascript" {
        ("runtime", crate::runtime::JS_RUNTIME_DEFAULT, crate::runtime::JS_RUNTIME.iter().map(|one| one.0).collect(), "a conversion to JavaScript")
    } else {
        ("sdk", crate::runtime::SDK_DEFAULT, crate::runtime::SDK.iter().map(|one| one.0).collect(), "a conversion")
    };
    let mut out = Map::new();
    out.insert(choice.into(), json!(choice_default));
    out.insert("isKeyedRead".into(), json!(true));
    out.insert("isLinkMany".into(), json!(false));
    out.insert("linkEntityMax".into(), json!(LINK_ENTITY_MAX));
    out.insert("nameColumn".into(), json!({}));
    out.insert("inputList".into(), json!([]));
    let default_key: Vec<String> = out.keys().cloned().collect();
    let mut unknown: Vec<String> = Vec::new();
    for (key, value) in option.and_then(Value::as_object).into_iter().flatten() {
        if !default_key.contains(key) {
            unknown.push(key.clone());
        }
        out.insert(key.clone(), value.clone());
    }
    if !unknown.is_empty() {
        unknown.sort();
        return Err(invalid(format!("{what} has no option {}", unknown.join(", "))));
    }
    if !out[choice].as_str().is_some_and(|one| choice_list.contains(&one)) {
        return Err(invalid(format!("the {choice} is one of {}", choice_list.join(", "))));
    }
    for key in ["isKeyedRead", "isLinkMany"] {
        if !out[key].is_boolean() {
            return Err(invalid(format!("{key} is true or false")));
        }
    }
    let max = &out["linkEntityMax"];
    if !is_int(max) || !(0..=15).contains(&max.as_i64().unwrap_or(-1)) {
        return Err(invalid("linkEntityMax is a number from 0 to 15"));
    }
    if !out["nameColumn"].as_object().is_some_and(|map| map.values().all(|one| matches!(one.as_str(), Some("label") | Some("column")))) {
        return Err(invalid("nameColumn says of each table.column whether it is a label or a column"));
    }
    let input_list = input_list_check(&out["inputList"])?;
    out.insert("inputList".into(), json!(input_list));
    Ok(out)
}

/// what the writer of a language is told of a conversion
pub struct Info {
    pub title: String,
    pub original: String,
    pub statement: String,
    pub is_batch: bool,
    pub problem_list: Vec<Value>,
    /// for each character of the statement, where it stands in the text given
    pub origin: Vec<usize>,
}

impl Info {
    /// the line of the text given a place of the statement stands on
    pub fn line_of(&self, pos: usize) -> usize {
        let (start, _) = place_of(&self.origin, pos as i64, 1);
        let chars: Vec<char> = self.original.chars().collect();
        chars[..(start as usize).min(chars.len())].iter().filter(|one| **one == '\n').count() + 1
    }
}

/// a place of the statement as a place of the text given
fn place_of(origin: &[usize], offset: i64, length: i64) -> (i64, i64) {
    if origin.is_empty() {
        return (0, 1);
    }
    let last = origin.len() as i64 - 1;
    let start = origin[offset.clamp(0, last) as usize] as i64;
    let end = origin[(offset + length.max(1) - 1).clamp(0, last) as usize] as i64 + 1;
    (start, (end - start).max(1))
}

/// the writer of a language: the files of a program written from a plan, and where its parts stand
pub trait ProgramWriter {
    fn file_list(&self, plan: &mut Plan, name: &str, option: &Map<String, Value>, info: &Info) -> Vec<Value>;
    /// the file of the steps, the file that starts it
    fn file_batch(&self) -> &'static str;
    fn file_start(&self) -> &'static str;
    /// where the FetchXML of a read stands in the folder
    fn file_read(&self, read: &ReadSpec, plan: &Plan) -> String;
}

fn problem_view(problem: &ProblemList) -> (Vec<Value>, bool) {
    let item_list = problem.item_list();
    let is_sql_valid = !item_list.iter().any(|one| s(one, "level") == "error" && s(one, "kind") == "sql");
    (item_list, is_sql_valid)
}

/// the pipeline of a program, whatever its language: the batch resolved, the statement read, the plan built,
/// and the plan written by the writer. option: checked by the caller, of its language
pub fn program_convert(sql: &str, name: &str, option: Map<String, Value>, lookup: &dyn TableLookup, writer: Option<&dyn ProgramWriter>) -> (Value, Option<Plan>) {
    let class_name = class_name_of(name, NAME_DEFAULT);
    let mut problem = ProblemList::new(sql);
    let mut out = Map::new();
    out.insert("isConverted".into(), json!(false));
    out.insert("isSqlValid".into(), json!(true));
    out.insert("name".into(), json!(class_name));
    out.insert("option".into(), Value::Object(option.clone()));
    out.insert("problemList".into(), json!([]));
    out.insert("statement".into(), json!({ "sql": "", "isBatch": false }));
    out.insert("plan".into(), Value::Null);
    out.insert("fileList".into(), json!([]));
    let input_list: Vec<String> = l(&Value::Object(option.clone()), "inputList").iter().map(|one| one.as_str().unwrap_or("").to_string()).collect();
    let batch = match batch_resolve(sql, &input_list) {
        Ok(batch) => batch,
        Err(error) => {
            problem.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]);
            let (item_list, is_sql_valid) = problem_view(&problem);
            out.insert("problemList".into(), json!(item_list));
            out.insert("isSqlValid".into(), json!(is_sql_valid));
            return (Value::Object(out), None);
        }
    };
    let (statement, origin) = (batch.sql.clone(), batch.origin.clone());
    for (text, offset, length) in &batch.note_list {
        problem.add("note", text, *offset as i64, *length as i64, "", &[]);
    }
    out.insert("statement".into(), json!({ "sql": format!("{}\n", statement.trim_matches('\n')), "isBatch": batch.is_batch }));
    let mut inner = ProblemList::new(&statement);
    let plan_option = PlanOption {
        is_keyed_read: option.get("isKeyedRead").and_then(Value::as_bool).unwrap_or(true),
        is_link_many: option.get("isLinkMany").and_then(Value::as_bool).unwrap_or(false),
        link_entity_max: option.get("linkEntityMax").and_then(Value::as_i64).unwrap_or(LINK_ENTITY_MAX),
        name_column: option.get("nameColumn").and_then(Value::as_object).cloned().unwrap_or_default(),
        input_list,
    };
    let variable_list: Vec<(String, PlanVariable)> = batch
        .variable_by_name
        .iter()
        .map(|(key, one)| (key.clone(), PlanVariable { name: one.name.clone(), type_text: one.type_text.clone(), token_list: one.token_list.clone(), is_opaque: one.is_opaque }))
        .collect();
    let mut comment_list = Vec::new();
    let plan = match sql_parse_wide(&statement, Some(&mut comment_list)) {
        Ok(select) => plan_build(&statement, select, &mut inner, comment_list, variable_list, sql, plan_option, lookup),
        Err(error) => {
            inner.add("error", &error.text, error.offset as i64, error.length as i64, error.kind.word(), &[]);
            None
        }
    };
    for one in inner.item_list() {
        let (offset, length) = place_of(&origin, one["offset"].as_i64().unwrap_or(0), one["length"].as_i64().unwrap_or(0));
        let kind = if s(&one, "kind") == "fetchxml" { "convert" } else { s(&one, "kind") };
        let tag_list: Vec<String> = l(&one, "tagList").iter().map(|tag| tag.as_str().unwrap_or("").to_string()).collect();
        let tag_ref: Vec<&str> = tag_list.iter().map(String::as_str).collect();
        problem.add(s(&one, "level"), s(&one, "text"), offset, length, kind, &tag_ref);
    }
    let (item_list, is_sql_valid) = problem_view(&problem);
    out.insert("problemList".into(), json!(item_list));
    out.insert("isSqlValid".into(), json!(is_sql_valid));
    let Some(mut plan) = plan.filter(|_| !problem.is_error()) else { return (Value::Object(out), None) };
    let Some(writer) = writer else { return (Value::Object(out), Some(plan)) };
    let info = Info {
        title: Some(name.trim()).filter(|one| !one.is_empty()).unwrap_or(&class_name).to_string(),
        original: sql.to_string(),
        statement: statement.clone(),
        is_batch: batch.is_batch,
        problem_list: item_list,
        origin: origin.clone(),
    };
    let file_list = writer.file_list(&mut plan, &class_name, &option, &info);
    out.insert("isConverted".into(), json!(true));
    out.insert("fileList".into(), Value::Array(file_list));
    out.insert("plan".into(), plan_for_reader(&plan, &origin, writer));
    (Value::Object(out), Some(plan))
}

/// the plan as the app draws it: the steps in the order they run with where each comes from in the text and
/// where it stands in the file of the steps, the reads with their FetchXML, the columns
pub fn plan_for_reader(plan: &Plan, origin: &[usize], writer: &dyn ProgramWriter) -> Value {
    let step_list: Vec<Value> = plan
        .step_list
        .iter()
        .map(|step| {
            let (pos, end) = (step["pos"].as_i64().unwrap_or(0), step["end"].as_i64().unwrap_or(0));
            let (offset, length) = place_of(origin, pos, (end - pos).max(1));
            let kind = s(step, "kind");
            let read = if kind == "read" { plan.read_list.iter().find(|read| step["detail"].get("read").and_then(Value::as_str) == Some(read.id.as_str())) } else { None };
            json!({
                "id": step["id"], "index": step["index"], "kind": kind, "title": step["title"], "text": step["text"], "var": if kind != "output" { step["var"].clone() } else { json!("") },
                "inputList": step["inputList"], "keyInput": step["keyInput"], "lane": step["lane"], "offset": offset, "length": length,
                "line": step.get("line").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(0)),
                "file": if kind == "output" { writer.file_start() } else { writer.file_batch() },
                "fileLine": step.get("fileLine").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(0)),
                "fileLineEnd": step.get("fileLineEnd").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(0)),
                "method": step.get("method").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!("")),
                "read": read.map(|read| json!(read.id)).unwrap_or(Value::Null),
            })
        })
        .collect();
    let read_list: Vec<Value> = plan
        .read_list
        .iter()
        .map(|read| {
            let root = &plan.source[read.root];
            json!({
                "id": read.id, "index": read.index, "file": writer.file_read(read, plan), "table": root.table, "alias": read.alias(&plan.source), "label": root.label, "fetchXml": read.fetch_xml,
                "linkList": read.link_list.iter().map(|one| json!({ "table": plan.source[one.source].table, "alias": plan.source[one.source].key, "kind": one.kind })).collect::<Vec<_>>(),
                "parameterList": read.param_list.iter().map(|one| one["name"].clone()).collect::<Vec<_>>(),
                "key": read.key.as_ref().map(|key| json!({ "attribute": key["attribute"], "fromVar": key["fromVar"] })).unwrap_or(Value::Null),
                "isPagingCookie": read.is_paging_cookie, "step": read.step.map(|step| plan.step_list[step]["id"].clone()).unwrap_or(Value::Null),
                "joinList": read.member_list.iter().flatten().map(|member| json!(plan.source[member.source].alias)).collect::<Vec<_>>(),
            })
        })
        .collect();
    json!({
        "stepList": step_list,
        "readList": read_list,
        "columnList": plan.column_list,
        "parameterList": plan.parameter_list.iter().map(|one| json!({ "name": one["name"], "source": one["source"], "sql": one["sqlText"], "typeText": one["typeText"] })).collect::<Vec<_>>(),
        "nameColumnList": plan.name_column_list,
    })
}

/// the plan as data, every part of it (what the tests hold to python's): the steps whole, the reads with what
/// they fold, the parameters, the columns
pub fn plan_debug(plan: &Plan) -> Value {
    let key_of = |source: usize| plan.source[source].key.clone();
    json!({
        "stepList": plan.step_list,
        "readList": plan.read_list.iter().map(|read| json!({
            "id": read.id, "index": read.index, "root": key_of(read.root), "sourceList": read.source_list.iter().map(|one| key_of(*one)).collect::<Vec<_>>(),
            "linkList": read.link_list.iter().map(|one| json!({ "source": key_of(one.source), "kind": one.kind, "parent": key_of(one.parent), "pair": [one.pair.0, one.pair.1], "condList": one.cond_list, "isOne": one.is_one })).collect::<Vec<_>>(),
            "whereList": read.where_list, "preList": read.pre_list, "paramList": read.param_list, "key": read.key, "isPagingCookie": read.is_paging_cookie,
            "memberList": read.member_list.as_ref().map(|list| list.iter().map(|member| json!({ "source": key_of(member.source), "condList": member.cond_list })).collect::<Vec<_>>()),
            "step": read.step.map(|step| plan.step_list[step]["id"].clone()), "fetchXml": read.fetch_xml, "file": read.file,
        })).collect::<Vec<_>>(),
        "parameterList": plan.parameter_list,
        "columnList": plan.column_list,
        "nameColumnList": plan.name_column_list,
    })
}

/// the files of a program that hold C#: written with the mark of utf-8, which the compilers of .NET Framework need
pub fn file_bytes(file: &Value) -> Vec<u8> {
    let text = s(file, "text").replace("\r\n", "\n");
    let path = s(file, "path");
    if path.ends_with(".cs") || path.ends_with(".csproj") {
        let mut out = vec![0xEF, 0xBB, 0xBF];
        out.extend(text.into_bytes());
        out
    } else {
        text.into_bytes()
    }
}
