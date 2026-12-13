//! A plan written as a JavaScript program that runs as a batch on Node.js and reads Dataverse through its Web
//! API (doc/s2f_impl_tsql2javascript.md#the-program), file for file as python's
//! `dmt/sql2fetchxml/tsql_javascript.py` writes it: the second writer of the same plan as csharp.rs.
//!
//! ```text
//! package.json, main.js         a program of Node.js: connect, run the steps, write a CSV file
//! batch.js                      the plan itself: one function per step, called in order by run
//! query/NN-table.fetchxml       the reads, as files the program reads beside itself
//! runtime/*.js                  what every such program needs (javascript/runtime/ of python's tool)
//! batch.settings, README.md, plan.json, source/*.sql
//! ```

use std::collections::HashMap;

use serde_json::{Map, Value, json};

use crate::convert::{Info, ProgramWriter};
use crate::csharp::{cell, comment_safe, pad_right, window_kind, wrap_list};
use crate::node::{b, l, o, s, t};
use crate::plan::{Plan, ReadSpec, aggregate_method, col_list_of, function_of, py_str, walk};
use crate::runtime::{JS_RUNTIME, JS_RUNTIME_DEFAULT};

pub const RUNTIME_LIST: [(&str, &str); 6] = [
    ("rows.js", "A row, and what a step does with rows: join, group, sort"),
    ("sql.js", "What T-SQL means: NULL, comparison, decimals, the functions"),
    ("dataverse.js", "A FetchXML query sent through the Web API, every page, as rows; the connection"),
    ("query.js", "The FetchXML files, read beside the program"),
    ("csv.js", "The result written as a CSV file"),
    ("settings.js", "The settings: command line, environment, batch.settings"),
];
const LINE_MAX: usize = 118;
const EXPR_MAX: usize = 104;
/// the largest whole number a number of JavaScript holds exactly; a larger one is written as a decimal
const SAFE_MAX: &str = "9007199254740991";

fn compare_method(op: &str) -> &'static str {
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

fn binary_method(op: &str) -> &'static str {
    match op {
        "+" => "add",
        "-" => "sub",
        "*" => "mul",
        "/" => "div",
        "%" => "mod",
        _ => "add",
    }
}

fn kind_word(kind: &str) -> &'static str {
    match kind {
        "read" => "Read",
        "filter" => "Filter",
        "join" => "Join",
        "exists" => "Exists",
        "split" => "Split",
        "window" => "Window",
        "group" => "Group",
        "pivot" => "Pivot",
        "select" => "Select",
        "distinct" => "Distinct",
        "order" => "Order",
        "top" => "Top",
        "prefix" => "Prefix",
        _ => "",
    }
}

/// the function of sql.js of a method of Sql.cs: its first letter small (DateAdd is dateAdd)
pub fn js_name_of(csharp_name: &str) -> String {
    let mut chars = csharp_name.chars();
    let first = chars.next().map(|one| one.to_lowercase().collect::<String>()).unwrap_or_default();
    first + chars.as_str()
}

/// where the FetchXML of a read stands in the folder: query/NN-table.fetchxml
pub fn read_file_of(read: &ReadSpec) -> String {
    format!("query/{}", read.file.rsplit('/').next().unwrap_or(""))
}

/// a name npm takes: small letters, words joined by -
pub fn package_name_of(name: &str) -> String {
    let chars: Vec<char> = name.chars().collect();
    let mut out = String::new();
    for (index, one) in chars.iter().enumerate() {
        if index > 0 && one.is_ascii_uppercase() && (chars[index - 1].is_ascii_lowercase() || chars[index - 1].is_ascii_digit()) {
            out.push('-');
        }
        out.push(*one);
    }
    let out = out.to_lowercase();
    if out.is_empty() { "tsql-batch".into() } else { out }
}

pub struct JavascriptWriter;

impl ProgramWriter for JavascriptWriter {
    fn file_list(&self, plan: &mut Plan, name: &str, option: &Map<String, Value>, info: &Info) -> Vec<Value> {
        javascript_file_list(plan, name, option, info)
    }

    fn file_batch(&self) -> &'static str {
        "batch.js"
    }

    fn file_start(&self) -> &'static str {
        "main.js"
    }

    fn file_read(&self, read: &ReadSpec, _plan: &Plan) -> String {
        read_file_of(read)
    }
}

fn file(path: &str, lang: &str, what: &str, text: String) -> Value {
    json!({ "path": path, "lang": lang, "what": what, "text": text })
}

pub fn javascript_file_list(plan: &mut Plan, name: &str, option: &Map<String, Value>, info: &Info) -> Vec<Value> {
    let runtime_id = option.get("runtime").and_then(Value::as_str).filter(|one| !one.is_empty()).unwrap_or(JS_RUNTIME_DEFAULT);
    let (_, runtime_label, node, api_version) = JS_RUNTIME.iter().copied().find(|one| one.0 == runtime_id).unwrap_or(JS_RUNTIME[0]);
    let title = if info.title.is_empty() { name.to_string() } else { info.title.clone() };
    let replace = [("{{Name}}", name.to_string()), ("{{Title}}", comment_safe(&title))];
    let template = |path: &str| -> String {
        let mut text = crate::resource::file_text(&format!("javascript/{path}")).unwrap_or_default();
        for (key, value) in &replace {
            text = text.replace(key, value);
        }
        text
    };
    let batch = BatchWriter::new(plan, name, info).write();
    let package = json!({
        "name": package_name_of(name), "version": "1.0.0", "description": format!("{title}: a batch made by tsql2javascript"), "private": true, "type": "module",
        "main": "main.js", "scripts": { "start": "node main.js" }, "engines": { "node": node },
    });
    let mut file_list = vec![
        file("README.md", "markdown", "What the batch does, how it is run, set and scheduled, what to check", String::new()),
        file("package.json", "json", &format!("The package: {runtime_label}; it needs no other package"), format!("{}\n", dmt_base::json_text::json_text(&package, Some(2), false))),
        file("main.js", "javascript", "The start of the program: connect, run the steps, write the CSV file", template("main.js")),
        file("batch.js", "javascript", "The statement as steps, in the order they run: written from the T-SQL", batch),
    ];
    for read in &plan.read_list {
        file_list.push(file(&read_file_of(read), "xml", &format!("Read {}: {}", read.index, plan.source[read.root].table), format!("{}\n", read.fetch_xml)));
    }
    for (path, what) in RUNTIME_LIST {
        file_list.push(file(&format!("runtime/{path}"), "javascript", what, template(&format!("runtime/{path}"))));
    }
    file_list.push(file("batch.settings", "text", "The settings of the batch, each off until its line is uncommented", settings_text(plan, name)));
    file_list.push(file("plan.json", "json", "The plan as data: the steps, the reads, the columns", format!("{}\n", dmt_base::json_text::json_text(&plan_view(plan), Some(2), false))));
    file_list.push(file("source/original.sql", "sql", "The T-SQL as it was given", info.original.clone()));
    if info.is_batch {
        file_list.push(file("source/statement.sql", "sql", "The one statement the batch builds and runs", format!("{}\n", info.statement.trim_matches('\n'))));
    }
    let readme = readme_text(plan, name, runtime_label, api_version, info, &file_list);
    file_list[0]["text"] = json!(readme);
    file_list
}

/// the plan as data for whoever reads it: without the expressions, which batch.js holds as code
pub fn plan_view(plan: &Plan) -> Value {
    let mut out = crate::csharp::plan_view(plan);
    for (index, read) in plan.read_list.iter().enumerate() {
        out["readList"][index]["file"] = json!(read_file_of(read));
    }
    out
}

type Arg<'w> = Box<dyn Fn(usize) -> String + 'w>;

/// an expression of the plan written in JavaScript: every value as SQL Server holds it, NULL null, a condition
/// true, false or null (unknown), each function a function of Sql
pub struct Js {
    row: String,
    group: String,
}

impl Js {
    pub fn new(row: &str, group: &str) -> Js {
        Js { row: row.to_string(), group: group.to_string() }
    }

    fn call(&self, name: &str, arg_list: &[Arg], indent: usize) -> String {
        let one_line = format!("{name}({})", arg_list.iter().map(|one| one(indent)).collect::<Vec<_>>().join(", "));
        if !one_line.contains('\n') && indent + one_line.chars().count() <= EXPR_MAX {
            return one_line;
        }
        let pad = " ".repeat(indent + 2);
        format!("{name}(\n{pad}{})", arg_list.iter().map(|one| one(indent + 2)).collect::<Vec<_>>().join(&format!(",\n{pad}")))
    }

    fn arg<'w>(&'w self, node: &'w Value) -> Arg<'w> {
        Box::new(move |indent| self.value(node, indent))
    }

    pub fn value(&self, node: &Value, indent: usize) -> String {
        match t(node) {
            "literal" => {
                if s(node, "kind") == "null" {
                    return "null".into();
                }
                if s(node, "kind") == "string" { string_text(&py_str(&node["value"])) } else { number_text(&py_str(&node["value"])) }
            }
            "col" => format!("{}.get({})", self.row, string_text(s(node, "key"))),
            "var" => format!("p.{}", field_name_of(s(node, "name"))),
            "part" => string_text(s(node, "name")),
            "func" => {
                let name = s(node, "name");
                let arg_list = l(node, "argList");
                if name == "#low" || name == "#high" {
                    return self.call(&format!("Dataverse.{}", if name == "#low" { "low" } else { "high" }), &[self.arg(&arg_list[0])], indent);
                }
                let method = js_name_of(function_of(name).map(|one| one.2).unwrap_or(""));
                let args: Vec<Arg> = arg_list.iter().map(|one| self.arg(one)).collect();
                self.call(&format!("Sql.{method}"), &args, indent)
            }
            "binary" => {
                // a + b + c is one call: Sql.add adds from the left, as T-SQL does
                let operand_list: Vec<&Value> = if s(node, "op") == "+" { chain(node) } else { vec![&node["left"], &node["right"]] };
                let args: Vec<Arg> = operand_list.into_iter().map(|one| self.arg(one)).collect();
                self.call(&format!("Sql.{}", binary_method(s(node, "op"))), &args, indent)
            }
            "unary" => {
                let operand = &node["operand"];
                if s(node, "op") == "+" {
                    return self.value(operand, indent);
                }
                if t(operand) == "literal" && s(operand, "kind") == "number" && !py_str(&operand["value"]).starts_with('-') {
                    return number_text(&format!("-{}", py_str(&operand["value"])));
                }
                self.call("Sql.neg", &[self.arg(operand)], indent)
            }
            "cast" => {
                let mut args: Vec<Arg> = vec![Box::new(|_| string_text(s(node, "typeText"))), self.arg(&node["expr"])];
                if let Some(style) = o(node, "style") {
                    let text = py_str(style);
                    args.push(Box::new(move |_| text.clone()));
                }
                self.call("Sql.cast", &args, indent)
            }
            "case" => self.case(node, indent),
            "agg" => self.aggregate(node, indent),
            other => format!("/* no JavaScript for a value of the kind {other} */ null"),
        }
    }

    /// CASE as a chain of ? : read from the top, like its WHENs
    fn case(&self, node: &Value, indent: usize) -> String {
        let test_of = |one: &Value, inner: usize| -> String {
            let test = if o(node, "operand").is_none() { self.cond(&one["when"], inner) } else { self.call("Sql.eq", &[self.arg(&node["operand"]), self.arg(&one["when"])], inner) };
            format!("Sql.isTrue({test})")
        };
        let other_of = |inner: usize| -> String {
            match o(node, "else") {
                Some(other) => self.value(other, inner),
                None => "null".to_string(),
            }
        };
        let when_list = l(node, "whenList");
        let mut part_list: Vec<String> = when_list.iter().map(|one| format!("{} ? {}", test_of(one, indent), self.value(&one["then"], indent))).collect();
        part_list.push(other_of(indent));
        let one_line = format!("({})", part_list.join(" : "));
        if !one_line.contains('\n') && indent + one_line.chars().count() <= EXPR_MAX {
            return one_line;
        }
        let inner = indent + 2;
        let pad = " ".repeat(inner);
        let mut part_list = Vec::new();
        for one in when_list {
            let mut part = format!("{} ? {}", test_of(one, inner), self.value(&one["then"], inner));
            if part.contains('\n') || inner + part.chars().count() > EXPR_MAX {
                part = format!("{}\n{pad}  ? {}", test_of(one, inner), self.value(&one["then"], inner + 2));
            }
            part_list.push(part);
        }
        part_list.push(other_of(inner));
        format!("(\n{pad}{})", part_list.join(&format!("\n{pad}: ")))
    }

    fn aggregate(&self, node: &Value, indent: usize) -> String {
        let rows = format!("{}.rows", self.group);
        let Some(arg) = o(node, "arg") else { return format!("Sql.count({rows})") };
        let name = s(node, "name");
        let method = if b(node, "isDistinct") && (name == "count" || name == "count_big") { "countDistinct".to_string() } else { js_name_of(aggregate_method(name).unwrap_or("")) };
        let rows_text = rows.clone();
        self.call(&format!("Sql.{method}"), &[Box::new(move |_| rows_text.clone()), Box::new(|indent| format!("(r) => {}", Js::new("r", "").value(arg, indent)))], indent)
    }

    pub fn cond(&self, node: &Value, indent: usize) -> String {
        let kind = t(node);
        match kind {
            "and" | "or" => {
                let args: Vec<Arg> = l(node, "itemList").iter().map(|one| Box::new(move |indent| self.cond(one, indent)) as Arg).collect();
                return self.call(&format!("Sql.{kind}"), &args, indent);
            }
            "not" => return self.call("Sql.not", &[Box::new(|indent| self.cond(&node["item"], indent))], indent),
            "compare" => return self.call(&format!("Sql.{}", compare_method(s(node, "op"))), &[self.arg(&node["left"]), self.arg(&node["right"])], indent),
            "null" => return self.call(&format!("Sql.{}", if b(node, "isNot") { "isNotNull" } else { "isNull" }), &[self.arg(&node["expr"])], indent),
            "mark" => {
                let text = format!("{}.get({})", self.row, string_text(s(node, "column")));
                return if b(node, "isNot") { format!("Sql.not({text})") } else { text };
            }
            _ => {}
        }
        let text = match kind {
            "like" => self.call("Sql.like", &[self.arg(&node["expr"]), self.arg(&node["pattern"])], indent),
            "between" => self.call("Sql.between", &[self.arg(&node["expr"]), self.arg(&node["low"]), self.arg(&node["high"])], indent),
            "in" => {
                let mut args: Vec<Arg> = vec![self.arg(&node["expr"])];
                args.extend(l(node, "itemList").iter().map(|one| self.arg(one)));
                self.call("Sql.in", &args, indent)
            }
            other => return format!("/* no JavaScript for a condition of the kind {other} */ null"),
        };
        if b(node, "isNot") { format!("Sql.not({text})") } else { text }
    }
}

fn chain(node: &Value) -> Vec<&Value> {
    if t(node) == "binary" && s(node, "op") == "+" {
        let mut out = chain(&node["left"]);
        out.push(&node["right"]);
        return out;
    }
    vec![node]
}

/// batch.js: the columns of the result, the variables of the batch, run calling the steps in order, and one
/// function per step
struct BatchWriter<'p> {
    plan: &'p mut Plan,
    name: String,
    info: &'p Info,
    line_list: Vec<String>,
    is_parameter: bool,
}

impl<'p> BatchWriter<'p> {
    fn new(plan: &'p mut Plan, name: &str, info: &'p Info) -> BatchWriter<'p> {
        let is_parameter = !plan.parameter_list.is_empty();
        BatchWriter { plan, name: name.to_string(), info, line_list: Vec::new(), is_parameter }
    }

    fn step_index_of(&self, id: &Value) -> usize {
        self.plan.step_list.iter().position(|one| one["id"] == *id).unwrap_or(0)
    }

    fn read_of(&self, step: &Value) -> &ReadSpec {
        let id = step["detail"].get("read").and_then(Value::as_str).unwrap_or("");
        self.plan.read_list.iter().find(|read| read.id == id).unwrap_or(&self.plan.read_list[0])
    }

    fn write(mut self) -> String {
        for index in 0..self.plan.step_list.len() {
            let step = &self.plan.step_list[index];
            let method = if s(step, "kind") != "output" { format!("step{:02}{}", step["index"].as_u64().unwrap_or(0), kind_word(s(step, "kind"))) } else { String::new() };
            let line = self.info.line_of(step["pos"].as_u64().unwrap_or(0) as usize);
            self.plan.step_list[index]["method"] = json!(method);
            self.plan.step_list[index]["line"] = json!(line);
        }
        let step_index: Vec<usize> = (0..self.plan.step_list.len()).filter(|index| s(&self.plan.step_list[*index], "kind") != "output").collect();
        self.head();
        self.column_list();
        if self.is_parameter {
            self.parameter_class();
        }
        self.run(&step_index);
        for index in step_index {
            self.add("", 0);
            self.plan.step_list[index]["fileLine"] = json!(self.line_list.len() + 1);
            self.step_function(index);
            self.plan.step_list[index]["fileLineEnd"] = json!(self.line_list.len());
        }
        format!("{}\n", self.line_list.join("\n"))
    }

    fn add(&mut self, text: &str, level: usize) {
        let pad = "  ".repeat(level);
        for (index, line) in text.split('\n').enumerate() {
            if line.is_empty() {
                self.line_list.push(String::new());
            } else {
                let full = if index == 0 || !line.starts_with(' ') { format!("{pad}{line}") } else { line.to_string() };
                self.line_list.push(full.trim_end_matches(dmt_base::value::is_space).to_string());
            }
        }
    }

    fn comment(&mut self, text: &str, level: usize) {
        for line in wrap_list(text, LINE_MAX - 2 * level - 3) {
            self.add(&if line.is_empty() { "//".to_string() } else { format!("// {line}") }, level);
        }
    }

    fn head(&mut self) {
        let title = if self.info.title.is_empty() { self.name.clone() } else { self.info.title.clone() };
        self.comment(&format!("{title}: the T-SQL written as reads of Dataverse (FetchXML through the Web API) and steps computed on what they answer."), 0);
        self.comment("Generated by tsql2javascript from source/original.sql. What every such batch needs is in runtime/; this file is what is particular to this one.", 0);
        self.add("//", 0);
        let what_list: Vec<String> = self
            .plan
            .step_list
            .iter()
            .map(|step| format!("{}{}", s(step, "title"), if s(step, "kind") == "read" { format!(" ({})", read_file_of(self.read_of(step))) } else { String::new() }))
            .collect();
        let width = what_list.iter().map(|one| one.chars().count()).max().unwrap_or(0);
        self.add(&format!("//   step  {}  rows called", pad_right("what", width)), 0);
        let row_list: Vec<String> = self
            .plan
            .step_list
            .iter()
            .zip(what_list.iter())
            .map(|(step, what)| {
                let called = if s(step, "kind") != "output" { s(step, "var").to_string() } else { "(main.js: the CSV file)".to_string() };
                format!("//   {:>4}  {}  {called}", step["index"].as_u64().unwrap_or(0), pad_right(what, width))
            })
            .collect();
        for row in row_list {
            self.add(&row, 0);
        }
        self.add("//", 0);
        self.comment(
            "A value is as SQL Server holds it (a decimal a Decimal, a uniqueidentifier a Guid, a date a Date in UTC), NULL is null, and each function of T-SQL is a function of Sql (runtime/sql.js), so that an expression answers what SQL Server answered. A row names its columns \"alias.column\"; the label of a choice or a lookup (what the database views call {column}name) is \"alias.column@label\".",
            0,
        );
        self.add("import { Column, JoinKind, OrderKey, Row, Rows, WindowKind, WindowOrder } from './runtime/rows.js';", 0);
        self.add("import { Dataverse } from './runtime/dataverse.js';", 0);
        self.add("import { query } from './runtime/query.js';", 0);
        self.add("import { Sql } from './runtime/sql.js';", 0);
        self.add("", 0);
    }

    fn column_list(&mut self) {
        self.comment("The columns of the result, in the order of the SELECT list: its name, and what the comment beside it in the T-SQL calls it.", 0);
        self.add("export const columnList = [", 0);
        for column in self.plan.column_list.clone() {
            self.add(&format!("new Column({}, {}),", string_text(s(&column, "name")), string_text(s(&column, "label"))), 1);
        }
        self.add("];", 0);
        self.add("", 0);
    }

    fn parameter_class(&mut self) {
        self.comment("The variables of the T-SQL batch that the statement names, computed once when the batch starts.", 0);
        self.add("export class Parameter {", 0);
        for one in self.plan.parameter_list.clone() {
            let said = if s(&one, "source") == "declare" {
                format!("@{} {} = {}", s(&one, "name"), s(&one, "typeText"), s(&one, "sqlText"))
            } else {
                format!("@{}: given no value in the T-SQL; the setting Parameter.{}", s(&one, "name"), s(&one, "name"))
            };
            self.comment(&said, 1);
            self.add(&format!("{} = null;", field_name_of(s(&one, "name"))), 1);
        }
        self.add("", 0);
        self.add("static read(settings) {", 1);
        self.add("const p = new Parameter();", 2);
        for one in self.plan.parameter_list.clone() {
            let value = if s(&one, "source") == "declare" { Js::new("", "").value(&one["expr"], 8) } else { format!("settings.parameter({})", string_text(s(&one, "name"))) };
            self.add(&format!("p.{} = {value};", field_name_of(s(&one, "name"))), 2);
        }
        self.add("return p;", 2);
        self.add("}", 1);
        self.add("}", 0);
        self.add("", 0);
    }

    fn run(&mut self, step_index: &[usize]) {
        self.comment(
            "The steps, in the order they run: each answers rows, which later steps take. The details of a step are in its function below. service: the Dataverse of runtime/dataverse.js; log(text): where what is done is said.",
            0,
        );
        self.add("export async function run(service, settings, log) {", 0);
        if self.is_parameter {
            self.add("const p = Parameter.read(settings);", 1);
            self.add("", 0);
        }
        for index in step_index {
            let step = self.plan.step_list[*index].clone();
            self.comment(&format!("{}. {}", step["index"], s(&step, "title")), 1);
            let argument = self.argument_list(&step).join(", ");
            let wait = if s(&step, "kind") == "read" { "await " } else { "" };
            self.add(&format!("const {} = {wait}{}({argument});", s(&step, "var"), s(&step, "method")), 1);
            let said = string_text(&format!("Step {}  {}: ", step["index"], s(&step, "title")));
            self.add(&format!("log({said} + {}.length + \" rows\");", s(&step, "var")), 1);
            self.add("", 0);
        }
        let last = step_index.last().map(|index| s(&self.plan.step_list[*index], "var").to_string()).unwrap_or_default();
        self.add(&format!("return {last};"), 1);
        self.add("}", 0);
    }

    fn input_var(&self, step: &Value, at: usize) -> String {
        let id = &l(step, "inputList")[at];
        s(&self.plan.step_list[self.step_index_of(id)], "var").to_string()
    }

    fn is_parameter_used(&self, step: &Value) -> bool {
        let mut what = vec![step["detail"].clone()];
        if s(step, "kind") == "read" {
            what.push(Value::Array(self.read_of(step).param_list.iter().map(|one| one["expr"].clone()).collect()));
        }
        let mut found = false;
        walk(&Value::Array(what), &mut |node| {
            if t(node) == "var" {
                found = true;
            }
        });
        found
    }

    fn argument_list(&self, step: &Value) -> Vec<String> {
        let mut out = Vec::new();
        if s(step, "kind") == "read" {
            out.push("service".to_string());
            if b(step, "keyInput") {
                out.push(s(&self.plan.step_list[self.step_index_of(&step["keyInput"])], "var").to_string());
            }
        }
        for id in l(step, "inputList") {
            out.push(s(&self.plan.step_list[self.step_index_of(id)], "var").to_string());
        }
        if self.is_parameter_used(step) {
            out.push("p".to_string());
        }
        out
    }

    fn step_function(&mut self, index: usize) {
        let step = self.plan.step_list[index].clone();
        let kind = s(&step, "kind").to_string();
        self.comment(&format!("Step {}, {kind}: {}", step["index"], s(&step, "text")), 0);
        if step["line"].as_u64().unwrap_or(0) > 0 {
            self.comment(&format!("(line {} of the T-SQL)", step["line"]), 0);
        }
        let argument = self.argument_list(&step).join(", ");
        self.add(&format!("{}function {}({argument}) {{", if kind == "read" { "async " } else { "" }, s(&step, "method")), 0);
        match kind.as_str() {
            "read" => self.step_read(&step),
            "prefix" => {
                let line = format!("return Rows.prefix({}, {});", self.input_var(&step, 0), string_text(s(&step["detail"], "prefix")));
                self.add(&line, 1);
            }
            "filter" => {
                let source = self.input_var(&step, 0);
                self.add("const output = [];", 1);
                self.add(&format!("for (const r of {source}) {{"), 1);
                self.add(&format!("const test = {};", Js::new("r", "").cond(&step["detail"]["cond"], 8)), 2);
                self.add("if (Sql.isTrue(test)) output.push(r);", 2);
                self.add("}", 1);
                self.add("return output;", 1);
            }
            "join" => self.step_join(&step),
            "select" => {
                let source = self.input_var(&step, 0);
                self.add(&format!("return {source}.map((r) => Row.of({{"), 1);
                let item_list = l(&step["detail"], "itemList").to_vec();
                self.item_list(&item_list, &Js::new("r", ""), 2);
                self.add("}));", 1);
            }
            "group" | "pivot" => self.step_group(&step),
            "exists" => self.step_exists(&step),
            "split" => self.step_split(&step),
            "window" => self.step_window(&step),
            "distinct" => {
                let column = l(&step["detail"], "columnList").iter().map(|one| string_text(one.as_str().unwrap_or(""))).collect::<Vec<_>>().join(", ");
                let line = format!("return Rows.distinct({}, {column});", self.input_var(&step, 0));
                self.add(&line, 1);
            }
            "order" => {
                let key = l(&step["detail"], "keyList")
                    .iter()
                    .map(|one| format!("new OrderKey({}, {})", string_text(s(one, "column")), if b(one, "isDesc") { "true" } else { "false" }))
                    .collect::<Vec<_>>()
                    .join(", ");
                let line = format!("return Rows.orderBy({}, {key});", self.input_var(&step, 0));
                self.add(&line, 1);
            }
            "top" => {
                let line = format!("return Rows.top({}, {});", self.input_var(&step, 0), Js::new("", "").value(&step["detail"]["count"], 8));
                self.add(&line, 1);
            }
            _ => {}
        }
        self.add("}", 0);
    }

    fn step_read(&mut self, step: &Value) {
        let read = self.read_of(step).clone();
        let file = read_file_of(&read).rsplit('/').next().unwrap_or("").to_string();
        let mut parameter = "null";
        if !read.param_list.is_empty() {
            parameter = "parameter";
            self.comment("What the query tests is wider than the T-SQL, by a second at most: it only narrows what is read, and the next step tests exactly.", 1);
            self.add("const parameter = {", 1);
            for one in &read.param_list {
                self.add(&format!("{}: {},", string_text(s(one, "name")), Js::new("", "").value(&one["expr"], 6)), 2);
            }
            self.add("};", 1);
        }
        let cookie = if read.is_paging_cookie { "true" } else { "false" };
        if !read.is_paging_cookie {
            self.comment("A linked table of this query can have several rows for one: its pages are asked for by their number, without the paging cookie.", 1);
        }
        if let Some(member_list) = &read.member_list {
            let text = format!(
                "Read once for the {} joins of {}: the rows any of them tests for. Their columns have no alias yet (\"column\"): each join takes its own rows and names their columns.",
                member_list.len(),
                self.plan.source[read.root].table
            );
            self.comment(&text, 1);
        }
        let alias = read.alias(&self.plan.source);
        if let Some(key) = &read.key {
            let source = s(&self.plan.step_list[self.step_index_of(&step["keyInput"])], "var").to_string();
            self.comment(&format!("Only the rows the join needs: those whose {} is a key of {source}.", s(key, "attribute")), 1);
            self.add(&format!("const keys = Rows.keys({source}, (r) => {});", Js::new("r", "").value(&key["fromExpr"], 8)), 1);
            self.add(&format!("return service.readByKey(query({}), {}, keys, {parameter}, {cookie});", string_text(&file), string_text(&alias)), 1);
        } else {
            self.add(&format!("return service.read(query({}), {}, {parameter}, {cookie});", string_text(&file), string_text(&alias)), 1);
        }
    }

    fn key_pair(key_list: &[Value]) -> (String, String) {
        if key_list.is_empty() {
            return ("null".into(), "null".into());
        }
        (
            format!("(l) => [{}]", key_list.iter().map(|one| Js::new("l", "").value(&one["left"], 8)).collect::<Vec<_>>().join(", ")),
            format!("(r) => [{}]", key_list.iter().map(|one| Js::new("r", "").value(&one["right"], 8)).collect::<Vec<_>>().join(", ")),
        )
    }

    fn step_join(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let (left, mut right) = (self.input_var(step, 0), self.input_var(step, 1));
        let kind = match s(&detail, "kind") {
            "inner" => "Inner",
            "left" => "Left",
            _ => "Cross",
        };
        let (left_key, right_key) = Self::key_pair(l(&detail, "keyList"));
        let on = match o(&detail, "on") {
            Some(on) => format!("(row) => Sql.isTrue({})", Js::new("row", "").cond(on, 8)),
            None => "null".into(),
        };
        if let Some(right_cond) = o(&detail, "rightCond").filter(|_| b(&detail, "rightCond")) {
            self.comment(&format!("Of the rows of {right}, read once for several joins, those of this join."), 1);
            self.add(&format!("const right = Rows.where({right}, (r) => Sql.isTrue({}));", Js::new("r", "").cond(right_cond, 8)), 1);
            right = "right".into();
        }
        if !s(&detail, "rightPrefix").is_empty() {
            self.comment(&format!("The columns of {right} are called \"{}column\" in the joined rows.", s(&detail, "rightPrefix")), 1);
        }
        self.add(&format!("return Rows.join({left}, {right}, {}, JoinKind.{kind},", string_text(s(&detail, "rightPrefix"))), 1);
        self.add(&format!("{left_key},"), 2);
        self.add(&format!("{right_key},"), 2);
        self.add(&format!("{on});"), 2);
    }

    fn step_group(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let source = self.input_var(step, 0);
        self.add("const output = [];", 1);
        if b(&detail, "keyList") {
            let key = l(&detail, "keyList").iter().map(|one| Js::new("r", "").value(one, 8)).collect::<Vec<_>>().join(", ");
            self.add(&format!("for (const g of Rows.group({source}, (r) => [{key}])) {{"), 1);
        } else {
            self.comment("Aggregates with no GROUP BY: every row is one group, which is there even when there is no row.", 1);
            self.add(&format!("for (const g of Rows.groupAll({source})) {{"), 1);
        }
        let writer = Js::new("g.first", "g");
        if let Some(having) = o(&detail, "having") {
            self.comment("HAVING", 2);
            self.add(&format!("const having = {};", writer.cond(having, 8)), 2);
            self.add("if (!Sql.isTrue(having)) continue;", 2);
        }
        self.comment("g.rows: the rows of the group; g.first: one of them, for what is the same in all (what is grouped by).", 2);
        self.add("output.push(Row.of({", 2);
        let item_list = l(&detail, "itemList").to_vec();
        self.item_list(&item_list, &writer, 3);
        self.add("}));", 2);
        self.add("}", 1);
        self.add("return output;", 1);
    }

    fn step_exists(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let (left, right) = (self.input_var(step, 0), self.input_var(step, 1));
        let text = format!(
            "Each row with what the query answers for it, as the column {}: the step after this one tests it. The rows of the query ({right}) are {}{}",
            s(&detail, "column"),
            if b(&detail, "keyList") { "looked up by the values that tie them to the row" } else { "the same for every row" },
            if b(&detail, "on") { format!(", and tested on the row joined with each (their columns called \"{}column\").", s(&detail, "rightPrefix")) } else { ".".to_string() }
        );
        self.comment(&text, 1);
        let (left_key, right_key) = Self::key_pair(l(&detail, "keyList"));
        let on = match o(&detail, "on") {
            Some(on) => format!("(row) => Sql.isTrue({})", Js::new("row", "").cond(on, 8)),
            None => "null".into(),
        };
        self.add(&format!("return Rows.exists({left}, {right}, {}, {},", string_text(s(&detail, "column")), string_text(s(&detail, "rightPrefix"))), 1);
        self.add(&format!("{left_key},"), 2);
        self.add(&format!("{right_key},"), 2);
        match o(&detail, "value") {
            None => self.add(&format!("{on});"), 2),
            Some(value) => {
                self.add(&format!("{on},"), 2);
                self.add(&format!("(l) => {}, (r) => {});", Js::new("l", "").value(value, 8), Js::new("r", "").value(&detail["valueRight"], 8)), 2);
            }
        }
    }

    fn step_split(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let text = format!(
            "Each row once per part of its text; the part is the column {}. A row whose text is NULL has no part: it is {}",
            s(&detail, "column"),
            if b(&detail, "isOuter") { "kept, the column NULL." } else { "left out." }
        );
        self.comment(&text, 1);
        let line = format!("return Rows.split({}, {},", self.input_var(step, 0), string_text(s(&detail, "column")));
        self.add(&line, 1);
        self.add(&format!("(r) => {},", Js::new("r", "").value(&detail["text"], 10)), 2);
        let separator = if col_list_of(&detail["separator"]).is_empty() { Js::new("", "").value(&detail["separator"], 8) } else { "null".to_string() };
        self.add(&format!("{separator}, {});", if b(&detail, "isOuter") { "true" } else { "false" }), 2);
    }

    fn step_window(&mut self, step: &Value) {
        let source = self.input_var(step, 0);
        self.comment("Each adds a column to the rows, which the step after this one names. The rows are not sorted: only numbered.", 1);
        self.add(&format!("let output = {source};"), 1);
        for window in l(&step["detail"], "windowList").to_vec() {
            self.comment(s(&window, "sqlText"), 1);
            let mut partition = "null".to_string();
            if b(&window, "partitionList") {
                partition = format!("(r) => [{}]", l(&window, "partitionList").iter().map(|one| Js::new("r", "").value(one, 8)).collect::<Vec<_>>().join(", "));
            }
            if s(&window, "kind") == "aggregate" {
                self.add(&format!("output = Rows.over(output, {},", string_text(s(&window, "column"))), 1);
                self.add(&format!("{partition},"), 2);
                self.add(&format!("(g) => {});", Js::new("g.first", "g").value(&window["agg"], 10)), 2);
                continue;
            }
            self.add(&format!("output = Rows.number(output, {}, WindowKind.{},", string_text(s(&window, "column")), window_kind(s(&window, "kind"))), 1);
            self.add(&format!("{partition},"), 2);
            let order_list: Vec<String> = l(&window, "orderList")
                .iter()
                .map(|one| format!("new WindowOrder((r) => {}, {})", Js::new("r", "").value(&one["expr"], 10), if b(one, "isDesc") { "true" } else { "false" }))
                .collect();
            self.add(&format!("{});", order_list.join(",\n")), 2);
        }
        self.add("return output;", 1);
    }

    fn item_list(&mut self, item_list: &[Value], writer: &Js, level: usize) {
        for item in item_list {
            let expr = &item["expr"];
            let value = writer.value(expr, 2 * level);
            let is_plain = t(expr) == "col" && !b(expr, "isLabel") && !b(expr, "isWindow");
            if is_plain {
                let label = if s(item, "label").is_empty() { String::new() } else { format!("  // {}", comment_safe(s(item, "label"))) };
                self.add(&format!("{}: {value},{label}", string_text(s(item, "name"))), level);
                continue;
            }
            let sql_line_list: Vec<String> = dmt_base::value::strip(s(item, "sqlText")).split('\n').map(|line| line.trim_end_matches(dmt_base::value::is_space).to_string()).collect();
            let hidden = if !b(item, "isHidden") {
                ""
            } else if b(item, "isLabelPassed") {
                "for the SELECT around this one, the label of: "
            } else {
                "for ORDER BY: "
            };
            let mut first = format!("{}{hidden}{}", if s(item, "label").is_empty() { String::new() } else { format!("{}: ", s(item, "label")) }, dmt_base::value::strip(&sql_line_list[0]));
            if t(expr) == "col" && b(expr, "isLabel") && !b(item, "isLabelPassed") {
                first.push_str(&format!("  (the label of {})", s(expr, "name")));
            }
            self.add(&format!("// {}", comment_safe(&first)), level);
            for line in &sql_line_list[1..] {
                self.add(&format!("//   {}", comment_safe(dmt_base::value::strip(line))), level);
            }
            self.add(&format!("{}: {value},", string_text(s(item, "name"))), level);
        }
    }
}

pub fn settings_text(plan: &Plan, name: &str) -> String {
    let mut line_list: Vec<String> = [
        format!("# The settings of {name}. A line that starts with # is off. Each can also be given on the command line (--Output path)"),
        "# or as an environment variable (BATCH_OUTPUT), which wins over this file: runtime/settings.js.".into(),
        String::new(),
        "# How Dataverse is reached. It holds a secret: give it as the environment variable BATCH_CONNECTION of the account the".into(),
        "# batch runs as, not here. An application user of the environment (an app registration with a client secret):".into(),
        "# Connection = AuthType=ClientSecret;Url=https://yourorg.crm.dynamics.com;ClientId=...;ClientSecret=...;TenantId=...".into(),
        "# or a token got elsewhere (az account get-access-token --resource https://yourorg.crm.dynamics.com):".into(),
        "# Connection = AuthType=Token;Url=https://yourorg.crm.dynamics.com;Token=...".into(),
        String::new(),
        "# The version of the Web API.".into(),
        "# ApiVersion = 9.2".into(),
        String::new(),
        "# Where the result is written. {date} is the day of the run (yyyyMMdd).".into(),
        format!("# Output = {name}-{{date}}.csv"),
        String::new(),
        "# The first line of the file: name (the names of the columns), label (what the comments of the T-SQL call them), none.".into(),
        "# OutputHeader = name".into(),
        String::new(),
        "# utf-8 (with the mark Excel reads it by) or utf-16le; another (shift_jis) needs the package iconv-lite beside the batch.".into(),
        "# OutputEncoding = utf-8".into(),
        String::new(),
        "# The clock GETDATE() of the T-SQL read: that of the SQL Server. Here it is the clock of this machine, unless a zone is named (IANA).".into(),
        "# GetDateTimeZone = Asia/Tokyo".into(),
    ]
    .into_iter()
    .collect();
    for one in &plan.parameter_list {
        if s(one, "source") == "setting" {
            line_list.extend([String::new(), format!("# @{} of the T-SQL, which is given no value there.", s(one, "name")), format!("Parameter.{} = ", s(one, "name"))]);
        }
    }
    format!("{}\n", line_list.join("\n"))
}

fn readme_text(plan: &Plan, name: &str, runtime_label: &str, api_version: &str, info: &Info, file_list: &[Value]) -> String {
    let title = if info.title.is_empty() { name } else { &info.title };
    let mut out: Vec<String> = vec![
        format!("# {title}"),
        String::new(),
        format!(
            "A batch: a program of Node.js that reads Dataverse with FetchXML through its Web API, computes the rest itself, and writes the result as a CSV file. It was written by **tsql2javascript** from a T-SQL {} that ran on the SQL Server of the database (`source/original.sql`). The database itself cannot be reached where Dataverse is online, so what the statement said in one piece is said here as reads and steps.",
            if info.is_batch { "batch" } else { "statement" }
        ),
        String::new(),
        "## The steps".into(),
        String::new(),
        "| | step | what | rows called |".into(),
        "| --- | --- | --- | --- |".into(),
    ];
    let read_by_id: HashMap<&str, &ReadSpec> = plan.read_list.iter().map(|read| (read.id.as_str(), read)).collect();
    for step in &plan.step_list {
        let mut what = cell(s(step, "text"));
        if s(step, "kind") == "read" {
            if let Some(read) = read_by_id.get(step["detail"].get("read").and_then(Value::as_str).unwrap_or("")) {
                what.push_str(&format!(" (`{}`)", read_file_of(read)));
            }
        }
        let called = if s(step, "kind") != "output" { format!("`{}`", s(step, "var")) } else { String::new() };
        out.push(format!("| {} | {} | {what} | {called} |", step["index"], cell(s(step, "title"))));
    }
    out.extend([
        String::new(),
        "Each step is a function of `batch.js`, called in this order by `run`. A read sends one FetchXML query (`GET {table set}?fetchXml=...`) and takes every page of its answer.".into(),
        String::new(),
        "## Run".into(),
        String::new(),
        format!("{runtime_label}. It needs no package of npm: nothing to install."),
        String::new(),
        "```".into(),
        "node main.js --Connection \"...\" --Output result.csv".into(),
        "```".into(),
        String::new(),
        "The program ends with 0 when the file was written, with 1 when anything failed (the reason is on the error output). ".into(),
        "To run it every night with the Windows Task Scheduler, or with cron:".into(),
        String::new(),
        "```".into(),
        format!("schtasks /Create /TN \"{name}\" /SC DAILY /ST 02:00 /TR \"node C:\\batch\\{name}\\main.js\" /RU <account>"),
        format!("0 2 * * *  cd /opt/batch/{name} && node main.js"),
        "```".into(),
        String::new(),
        "## Settings".into(),
        String::new(),
        "Given on the command line (`--Name value`), as an environment variable (`BATCH_NAME`), or in `batch.settings` beside the program; the first that has one wins.".into(),
        String::new(),
        "| setting | |".into(),
        "| --- | --- |".into(),
        "| `Connection` | `AuthType=ClientSecret;Url=...;ClientId=...;ClientSecret=...[;TenantId=...]` (an application user of the environment), or `AuthType=Token;Url=...;Token=...`. It holds a secret: give it as the environment variable `BATCH_CONNECTION` of the account the batch runs as |".into(),
        format!("| `ApiVersion` | The version of the Web API: `{api_version}` by default |"),
        format!("| `Output` | Where the CSV file is written; `{{date}}` is the day of the run. By default `{name}-{{date}}.csv` |"),
        "| `OutputHeader` | `name` (the names of the columns), `label` (what the comments of the T-SQL call them), `none` |".into(),
        "| `OutputEncoding` | `utf-8` (with its mark, which Excel reads) or `utf-16le`; another, such as `shift_jis`, with the package `iconv-lite` installed beside the batch |".into(),
        "| `GetDateTimeZone` | The clock `GETDATE()` read: that of the SQL Server, as an IANA name (`Asia/Tokyo`). By default the clock of the machine the batch runs on |".into(),
    ]);
    for one in &plan.parameter_list {
        if s(one, "source") == "setting" {
            out.push(format!("| `Parameter.{}` | `@{}` of the T-SQL, which is given no value there |", s(one, "name"), s(one, "name")));
        }
    }
    let said_list: Vec<&Value> = info.problem_list.iter().filter(|one| matches!(s(one, "level"), "warning" | "note")).collect();
    out.extend([
        String::new(),
        "## What to check".into(),
        String::new(),
        "The program has not run against the data yet. Run it beside the original on the same data and compare the rows before it replaces the original. What the conversion decided, each with its line in `source/original.sql`:".into(),
        String::new(),
    ]);
    for one in &said_list {
        let tag_list: Vec<String> = l(one, "tagList").iter().map(|tag| tag.as_str().unwrap_or("").to_string()).collect();
        out.push(format!("- **{}**{}, line {}: {}", s(one, "level"), crate::translate::tag_text(&tag_list), one["line"], s(one, "text")));
    }
    if said_list.is_empty() {
        out.push("- Nothing was decided that needs a look.".into());
    }
    out.extend([
        String::new(),
        "What can differ from SQL Server whatever the statement:".into(),
        String::new(),
        "- **Labels** (what the database views call `{column}name`, and what `StringMap` holds) are the formatted values of the Web API, in the language of the account the batch runs as.".into(),
        "- **Dates** are compared and written in UTC, as the database stores them, so `DATEADD(hour, 9, ...)` of the T-SQL still means what it meant. `GETDATE()` is the clock of the machine the batch runs on (`GetDateTimeZone`).".into(),
        "- **Numbers** are kept apart by the type of their column, read from the metadata of each table when the batch starts: a whole number stays whole (7 / 2 is 3), a decimal or money is exact. A float column holding a whole value is taken as a whole number.".into(),
        "- **Text** is compared without regard to case and to spaces at the end, as the usual collation of Dataverse does (`Sql.textCompare`).".into(),
        "- **Security**: the batch sees the rows its application user may read. The SQL Server login saw every row.".into(),
        String::new(),
        "## Files".into(),
        String::new(),
        "| file | |".into(),
        "| --- | --- |".into(),
    ]);
    for one in file_list {
        out.push(format!("| `{}` | {} |", s(one, "path"), cell(s(one, "what"))));
    }
    format!("{}\n", out.join("\n"))
}

/// a variable of the batch as a field of the program: @SinceDays is sinceDays
pub fn field_name_of(name: &str) -> String {
    let mut out: String = name.chars().filter(|one| one.is_ascii_alphanumeric() || *one == '_').collect();
    if out.is_empty() || !(out.starts_with(|one: char| one.is_ascii_alphabetic()) || out.starts_with('_')) {
        out = format!("v{out}");
    }
    let mut chars = out.chars();
    let first = chars.next().map(|one| one.to_lowercase().collect::<String>()).unwrap_or_default();
    first + chars.as_str()
}

/// a text as JavaScript writes it
pub fn string_text(value: &str) -> String {
    let out = value.replace('\\', "\\\\").replace('"', "\\\"").replace('\r', "\\r").replace('\n', "\\n").replace('\t', "\\t").replace('\0', "\\u0000");
    format!("\"{}\"", out.replace('\u{2028}', "\\u2028").replace('\u{2029}', "\\u2029"))
}

/// a number of T-SQL as JavaScript writes it: a whole number a number (a decimal when it is too large to be
/// held exactly), a number with a point a decimal (Sql.decimal), one with an exponent a float
pub fn number_text(value: &str) -> String {
    let text = dmt_base::value::strip(value);
    let sign = if text.starts_with('-') { "-" } else { "" };
    let body = text.trim_start_matches(['+', '-']);
    if body.to_lowercase().starts_with("0x") {
        return format!("{sign}{body}");
    }
    if !body.is_empty() && body.chars().all(|one| one.is_ascii_digit()) {
        let trimmed = body.trim_start_matches('0');
        let number = if trimmed.is_empty() { "0" } else { trimmed };
        let is_safe = number.len() < SAFE_MAX.len() || (number.len() == SAFE_MAX.len() && number <= SAFE_MAX);
        return if is_safe { format!("{sign}{number}") } else { format!("Sql.decimal(\"{sign}{number}\")") };
    }
    if body.to_lowercase().contains('e') {
        return format!("{sign}{}", if body.starts_with('.') { format!("0{body}") } else { body.to_string() });
    }
    let mut body = body.to_string();
    if body.ends_with('.') {
        body.push('0');
    }
    format!("Sql.decimal(\"{sign}{}\")", if body.starts_with('.') { format!("0{body}") } else { body })
}
