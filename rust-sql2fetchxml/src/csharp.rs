//! A plan written as a C# program that runs as a batch (doc/s2f_impl_tsql2csharp.md#the-program), file for
//! file as python's `dmt/sql2fetchxml/tsql_csharp.py` writes it.
//!
//! ```text
//! {Name}.csproj, Program.cs      a console program: connect, run the steps, write a CSV file
//! Batch.cs                       the plan itself: one method per step, called in order by Run
//! Query/NN-table.fetchxml        the reads, as files the program reads beside itself
//! Runtime/*.cs                   what every such program needs (csharp/ of python's tool)
//! batch.settings, README.md, plan.json, source/*.sql
//! ```
//!
//! Start reading at BatchWriter::write.

use std::collections::HashMap;

use serde_json::{Map, Value, json};

use crate::convert::{Info, ProgramWriter};
use crate::node::{b, l, o, s, t};
use crate::plan::{Plan, ReadSpec, aggregate_method, col_list_of, function_of, py_str, walk};
use crate::runtime::{SDK, SDK_DEFAULT};

pub const RUNTIME_LIST: [(&str, &str); 6] = [
    ("Rows.cs", "A row, and what a step does with rows: join, group, sort"),
    ("Sql.cs", "What T-SQL means: NULL, comparison, the functions"),
    ("Dataverse.cs", "A FetchXML query sent through the SDK, every page, as rows; the connection"),
    ("Query.cs", "The FetchXML files, read beside the program"),
    ("Csv.cs", "The result written as a CSV file"),
    ("Settings.cs", "The settings: command line, environment, batch.settings"),
];
const LINE_MAX: usize = 118;
/// an expression starts after what it is given to (["name"] = ...): it is broken a little before the end of the line
const EXPR_MAX: usize = 104;

fn compare_method(op: &str) -> &'static str {
    match op {
        "=" => "Eq",
        "<>" | "!=" => "Ne",
        "<" => "Lt",
        "<=" => "Le",
        ">" => "Gt",
        ">=" => "Ge",
        "!<" => "Ge",
        "!>" => "Le",
        _ => "Eq",
    }
}

fn binary_method(op: &str) -> &'static str {
    match op {
        "+" => "Add",
        "-" => "Sub",
        "*" => "Mul",
        "/" => "Div",
        "%" => "Mod",
        _ => "Add",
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

pub fn window_kind(kind: &str) -> &'static str {
    match kind {
        "row_number" => "RowNumber",
        "rank" => "Rank",
        "dense_rank" => "DenseRank",
        _ => "",
    }
}

pub struct CsharpWriter;

impl ProgramWriter for CsharpWriter {
    fn file_list(&self, plan: &mut Plan, name: &str, option: &Map<String, Value>, info: &Info) -> Vec<Value> {
        csharp_file_list(plan, name, option, info)
    }

    fn file_batch(&self) -> &'static str {
        "Batch.cs"
    }

    fn file_start(&self) -> &'static str {
        "Program.cs"
    }

    fn file_read(&self, read: &ReadSpec, _plan: &Plan) -> String {
        read.file.clone()
    }
}

fn file(path: &str, lang: &str, what: &str, text: String) -> Value {
    json!({ "path": path, "lang": lang, "what": what, "text": text })
}

pub fn csharp_file_list(plan: &mut Plan, name: &str, option: &Map<String, Value>, info: &Info) -> Vec<Value> {
    let sdk_id = option.get("sdk").and_then(Value::as_str).filter(|one| !one.is_empty()).unwrap_or(SDK_DEFAULT);
    let (_, sdk_label, target_framework, package) = SDK.iter().copied().find(|one| one.0 == sdk_id).unwrap_or(SDK[0]);
    let title = if info.title.is_empty() { name.to_string() } else { info.title.clone() };
    let replace = [
        ("{{Namespace}}", name.to_string()),
        ("{{Name}}", name.to_string()),
        ("{{Title}}", title),
        ("{{TargetFramework}}", target_framework.to_string()),
        ("{{PackageReference}}", format!("    {package}")),
    ];
    let template = |path: &str| -> String {
        let mut text = crate::resource::file_text(&format!("csharp/{path}")).unwrap_or_default();
        for (key, value) in &replace {
            text = text.replace(key, value);
        }
        text
    };
    let batch = BatchWriter::new(plan, name, info).write();
    let mut file_list = vec![
        file("README.md", "markdown", "What the batch does, how it is built, set and scheduled, what to check", String::new()),
        file(&format!("{name}.csproj"), "xml", &format!("The project: {sdk_label}"), template("project.csproj")),
        file("Program.cs", "csharp", "The start of the program: connect, run the steps, write the CSV file", template("Program.cs")),
        file("Batch.cs", "csharp", "The statement as steps, in the order they run: written from the T-SQL", batch),
    ];
    for read in &plan.read_list {
        file_list.push(file(&read.file, "xml", &format!("Read {}: {}", read.index, plan.source[read.root].table), format!("{}\n", read.fetch_xml)));
    }
    for (path, what) in RUNTIME_LIST {
        file_list.push(file(&format!("Runtime/{path}"), "csharp", what, template(path)));
    }
    file_list.push(file("batch.settings", "text", "The settings of the batch, each off until its line is uncommented", settings_text(plan, name)));
    file_list.push(file("plan.json", "json", "The plan as data: the steps, the reads, the columns", format!("{}\n", dmt_base::json_text::json_text(&plan_view(plan), Some(2), false))));
    file_list.push(file("source/original.sql", "sql", "The T-SQL as it was given", info.original.clone()));
    if info.is_batch {
        file_list.push(file("source/statement.sql", "sql", "The one statement the batch builds and runs", format!("{}\n", info.statement.trim_matches('\n'))));
    }
    let readme = readme_text(plan, name, sdk_label, info, &file_list);
    file_list[0]["text"] = json!(readme);
    file_list
}

/// the plan as data for whoever reads it: without the expressions, which Batch.cs holds as code
pub fn plan_view(plan: &Plan) -> Value {
    let step_list: Vec<Value> = plan
        .step_list
        .iter()
        .map(|step| {
            let mut out = Map::new();
            for key in ["index", "id", "kind", "title", "text", "var", "inputList", "keyInput", "lane", "method", "line", "fileLine", "fileLineEnd"] {
                out.insert(key.into(), step.get(key).cloned().unwrap_or(Value::Null));
            }
            Value::Object(out)
        })
        .collect();
    let read_list: Vec<Value> = plan
        .read_list
        .iter()
        .map(|read| {
            json!({
                "index": read.index, "id": read.id, "file": read.file, "table": plan.source[read.root].table, "alias": read.alias(&plan.source),
                "linkList": read.link_list.iter().map(|one| json!({ "table": plan.source[one.source].table, "alias": plan.source[one.source].key, "kind": one.kind })).collect::<Vec<_>>(),
                "parameterList": read.param_list.iter().map(|one| one["name"].clone()).collect::<Vec<_>>(),
                "key": read.key.as_ref().map(|key| json!({ "attribute": key["attribute"], "from": key["fromVar"] })).unwrap_or(Value::Null),
                "isPagingCookie": read.is_paging_cookie,
            })
        })
        .collect();
    json!({
        "stepList": step_list,
        "readList": read_list,
        "columnList": plan.column_list,
        "parameterList": plan.parameter_list.iter().map(|one| json!({ "name": one["name"], "source": one["source"], "sql": one["sqlText"] })).collect::<Vec<_>>(),
    })
}

/// what writes a value at an indent
type Arg<'w> = Box<dyn Fn(usize) -> String + 'w>;

/// an expression of the plan written in C#: every value an object, NULL null, a condition a bool? (true,
/// false, or null for unknown), each function a method of Sql
pub struct Cs {
    /// what holds the row a column is read from
    row: String,
    /// in a group step: what holds the group an aggregate is computed over
    group: String,
}

impl Cs {
    pub fn new(row: &str, group: &str) -> Cs {
        Cs { row: row.to_string(), group: group.to_string() }
    }

    /// name(a, b, ...): what is too long for a line is broken after the bracket, one value per line, a level deeper
    fn call(&self, name: &str, arg_list: &[Arg], indent: usize) -> String {
        let one_line = format!("{name}({})", arg_list.iter().map(|one| one(indent)).collect::<Vec<_>>().join(", "));
        if !one_line.contains('\n') && indent + one_line.chars().count() <= EXPR_MAX {
            return one_line;
        }
        let pad = " ".repeat(indent + 4);
        format!("{name}(\n{pad}{})", arg_list.iter().map(|one| one(indent + 4)).collect::<Vec<_>>().join(&format!(",\n{pad}")))
    }

    /// a value given to a method. NULL written out is said to be one value
    fn arg<'w>(&'w self, node: &'w Value) -> Arg<'w> {
        if t(node) == "literal" && s(node, "kind") == "null" {
            return Box::new(|_| "(object)null".to_string());
        }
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
            "col" => format!("{}[{}]", self.row, string_text(s(node, "key"))),
            "var" => format!("p.{}", field_name_of(s(node, "name"))),
            "part" => string_text(s(node, "name")),
            "func" => {
                let name = s(node, "name");
                let arg_list = l(node, "argList");
                if name == "#low" || name == "#high" {
                    return self.call(&format!("Dataverse.{}", if name == "#low" { "Low" } else { "High" }), &[self.arg(&arg_list[0])], indent);
                }
                let method = function_of(name).map(|one| one.2).unwrap_or("");
                let args: Vec<Arg> = arg_list.iter().map(|one| self.arg(one)).collect();
                self.call(&format!("Sql.{method}"), &args, indent)
            }
            "binary" => {
                // a + b + c is one call: Sql.Add adds from the left, as T-SQL does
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
                self.call("Sql.Neg", &[self.arg(operand)], indent)
            }
            "cast" => {
                let mut args: Vec<Arg> = vec![Box::new(|_| string_text(s(node, "typeText"))), self.arg(&node["expr"])];
                if let Some(style) = o(node, "style") {
                    let text = py_str(style);
                    args.push(Box::new(move |_| text.clone()));
                }
                self.call("Sql.Cast", &args, indent)
            }
            "case" => self.case(node, indent),
            "agg" => self.aggregate(node, indent),
            // a condition where a value stands: no statement of T-SQL writes it
            other => format!("/* no C# for a value of the kind {other} */ null"),
        }
    }

    /// CASE as a chain of ? : read from the top, like its WHENs. Each answer is said to be an object
    fn case(&self, node: &Value, indent: usize) -> String {
        let test_of = |one: &Value, inner: usize| -> String {
            let test = if o(node, "operand").is_none() { self.cond(&one["when"], inner) } else { self.call("Sql.Eq", &[self.arg(&node["operand"]), self.arg(&one["when"])], inner) };
            format!("Sql.True({test})")
        };
        let other_of = |inner: usize| -> String {
            match o(node, "else") {
                Some(other) => format!("(object){}", self.value(other, inner)),
                None => "(object)null".to_string(),
            }
        };
        let when_list = l(node, "whenList");
        let mut part_list: Vec<String> = when_list.iter().map(|one| format!("{} ? (object){}", test_of(one, indent), self.value(&one["then"], indent))).collect();
        part_list.push(other_of(indent));
        let one_line = format!("({})", part_list.join(" : "));
        if !one_line.contains('\n') && indent + one_line.chars().count() <= EXPR_MAX {
            return one_line;
        }
        // one WHEN per line; a WHEN too long for its line answers on the line after it
        let inner = indent + 4;
        let pad = " ".repeat(inner);
        let mut part_list = Vec::new();
        for one in when_list {
            let mut part = format!("{} ? (object){}", test_of(one, inner), self.value(&one["then"], inner));
            if part.contains('\n') || inner + part.chars().count() > EXPR_MAX {
                part = format!("{}\n{pad}    ? (object){}", test_of(one, inner), self.value(&one["then"], inner + 4));
            }
            part_list.push(part);
        }
        part_list.push(other_of(inner));
        format!("(\n{pad}{})", part_list.join(&format!("\n{pad}: ")))
    }

    fn aggregate(&self, node: &Value, indent: usize) -> String {
        let rows = format!("{}.Rows", self.group);
        let Some(arg) = o(node, "arg") else { return format!("Sql.Count({rows})") };
        let name = s(node, "name");
        let method = if b(node, "isDistinct") && (name == "count" || name == "count_big") { "CountDistinct".to_string() } else { aggregate_method(name).unwrap_or("").to_string() };
        let rows_text = rows.clone();
        self.call(&format!("Sql.{method}"), &[Box::new(move |_| rows_text.clone()), Box::new(|indent| format!("r => {}", Cs::new("r", "").value(arg, indent)))], indent)
    }

    pub fn cond(&self, node: &Value, indent: usize) -> String {
        let kind = t(node);
        match kind {
            "and" | "or" => {
                let args: Vec<Arg> = l(node, "itemList").iter().map(|one| Box::new(move |indent| self.cond(one, indent)) as Arg).collect();
                return self.call(&format!("Sql.{}", if kind == "and" { "And" } else { "Or" }), &args, indent);
            }
            "not" => return self.call("Sql.Not", &[Box::new(|indent| self.cond(&node["item"], indent))], indent),
            "compare" => return self.call(&format!("Sql.{}", compare_method(s(node, "op"))), &[self.arg(&node["left"]), self.arg(&node["right"])], indent),
            "null" => return self.call(&format!("Sql.{}", if b(node, "isNot") { "IsNotNull" } else { "IsNull" }), &[self.arg(&node["expr"])], indent),
            "mark" => {
                // what EXISTS or IN answered for the row, in the step before: true, false, or unknown
                let text = format!("(bool?){}[{}]", self.row, string_text(s(node, "column")));
                return if b(node, "isNot") { format!("Sql.Not({text})") } else { text };
            }
            _ => {}
        }
        let text = match kind {
            "like" => self.call("Sql.Like", &[self.arg(&node["expr"]), self.arg(&node["pattern"])], indent),
            "between" => self.call("Sql.Between", &[self.arg(&node["expr"]), self.arg(&node["low"]), self.arg(&node["high"])], indent),
            "in" => {
                let mut args: Vec<Arg> = vec![self.arg(&node["expr"])];
                args.extend(l(node, "itemList").iter().map(|one| self.arg(one)));
                self.call("Sql.In", &args, indent)
            }
            other => return format!("/* no C# for a condition of the kind {other} */ null"),
        };
        if b(node, "isNot") { format!("Sql.Not({text})") } else { text }
    }
}

/// the values of a + b + c, from the left
fn chain(node: &Value) -> Vec<&Value> {
    if t(node) == "binary" && s(node, "op") == "+" {
        let mut out = chain(&node["left"]);
        out.push(&node["right"]);
        return out;
    }
    vec![node]
}

/// Batch.cs: the columns of the result, the variables of the batch, Run calling the steps in order, and one
/// method per step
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

    // ---------- the file: the part to read first
    fn write(mut self) -> String {
        for index in 0..self.plan.step_list.len() {
            let step = &self.plan.step_list[index];
            let method = if s(step, "kind") != "output" { format!("Step{:02}{}", step["index"].as_u64().unwrap_or(0), kind_word(s(step, "kind"))) } else { String::new() };
            let line = self.info.line_of(step["pos"].as_u64().unwrap_or(0) as usize);
            self.plan.step_list[index]["method"] = json!(method);
            self.plan.step_list[index]["line"] = json!(line);
        }
        let step_index: Vec<usize> = (0..self.plan.step_list.len()).filter(|index| s(&self.plan.step_list[*index], "kind") != "output").collect();
        self.head();
        self.add(&format!("namespace {}", self.name), 0);
        self.add("{", 0);
        self.add("public static class Batch", 1);
        self.add("{", 1);
        self.column_list();
        if self.is_parameter {
            self.parameter_class();
        }
        self.run(&step_index);
        for index in step_index {
            self.add("", 0);
            self.plan.step_list[index]["fileLine"] = json!(self.line_list.len() + 1);
            self.step_method(index);
            // the last line of the method: its closing brace
            self.plan.step_list[index]["fileLineEnd"] = json!(self.line_list.len());
        }
        self.add("}", 1);
        self.add("}", 0);
        format!("{}\n", self.line_list.join("\n"))
    }

    /// a line, or several (a text holding line breaks keeps its own indents after the first)
    fn add(&mut self, text: &str, level: usize) {
        let pad = "    ".repeat(level);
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
        for line in wrap_list(text, LINE_MAX - 4 * level - 3) {
            self.add(&if line.is_empty() { "//".to_string() } else { format!("// {line}") }, level);
        }
    }

    fn head(&mut self) {
        let title = if self.info.title.is_empty() { self.name.clone() } else { self.info.title.clone() };
        self.comment(&format!("{title}: the T-SQL written as reads of Dataverse (FetchXML) and steps computed on what they answer."), 0);
        self.comment("Generated by tsql2csharp from source/original.sql. What every such batch needs is in Runtime/; this file is what is particular to this one.", 0);
        self.add("//", 0);
        let what_list: Vec<String> = self
            .plan
            .step_list
            .iter()
            .map(|step| format!("{}{}", s(step, "title"), if s(step, "kind") == "read" { format!(" ({})", self.read_of(step).file) } else { String::new() }))
            .collect();
        let width = what_list.iter().map(|one| one.chars().count()).max().unwrap_or(0);
        self.add(&format!("//   step  {}  rows called", pad_right("what", width)), 0);
        let row_list: Vec<String> = self
            .plan
            .step_list
            .iter()
            .zip(what_list.iter())
            .map(|(step, what)| {
                let called = if s(step, "kind") != "output" { s(step, "var").to_string() } else { "(Program.cs: the CSV file)".to_string() };
                format!("//   {:>4}  {}  {called}", step["index"].as_u64().unwrap_or(0), pad_right(what, width))
            })
            .collect();
        for row in row_list {
            self.add(&row, 0);
        }
        self.add("//", 0);
        self.comment(
            "A value is an object, NULL is null, and each function of T-SQL is a method of Sql (Runtime/Sql.cs), so that an expression answers what SQL Server answered. A row names its columns \"alias.column\"; the label of a choice or a lookup (what the database views call {column}name) is \"alias.column@label\".",
            0,
        );
        self.add("using System;", 0);
        self.add("using System.Collections.Generic;", 0);
        self.add("using Microsoft.Xrm.Sdk;", 0);
        self.add("", 0);
    }

    fn column_list(&mut self) {
        self.comment("The columns of the result, in the order of the SELECT list: its name, and what the comment beside it in the T-SQL calls it.", 2);
        self.add("public static readonly Column[] ColumnList =", 2);
        self.add("{", 2);
        for column in self.plan.column_list.clone() {
            self.add(&format!("new Column({}, {}),", string_text(s(&column, "name")), string_text(s(&column, "label"))), 3);
        }
        self.add("};", 2);
        self.add("", 0);
    }

    fn parameter_class(&mut self) {
        self.comment("The variables of the T-SQL batch that the statement names, computed once when the batch starts.", 2);
        self.add("public sealed class Parameter", 2);
        self.add("{", 2);
        for one in self.plan.parameter_list.clone() {
            let said = if s(&one, "source") == "declare" {
                format!("@{} {} = {}", s(&one, "name"), s(&one, "typeText"), s(&one, "sqlText"))
            } else {
                format!("@{}: given no value in the T-SQL; the setting Parameter.{}", s(&one, "name"), s(&one, "name"))
            };
            self.comment(&said, 3);
            self.add(&format!("public object {};", field_name_of(s(&one, "name"))), 3);
        }
        self.add("", 0);
        self.add("public static Parameter Read(Settings settings)", 3);
        self.add("{", 3);
        self.add("var p = new Parameter();", 4);
        for one in self.plan.parameter_list.clone() {
            let value = if s(&one, "source") == "declare" { Cs::new("", "").value(&one["expr"], 16) } else { format!("settings.Parameter({})", string_text(s(&one, "name"))) };
            self.add(&format!("p.{} = {value};", field_name_of(s(&one, "name"))), 4);
        }
        self.add("return p;", 4);
        self.add("}", 3);
        self.add("}", 2);
        self.add("", 0);
    }

    fn run(&mut self, step_index: &[usize]) {
        self.comment("The steps, in the order they run: each answers rows, which later steps take. The details of a step are in its method below.", 2);
        self.add("public static List<Row> Run(IOrganizationService service, Settings settings, Action<string> log)", 2);
        self.add("{", 2);
        if self.is_parameter {
            self.add("var p = Parameter.Read(settings);", 3);
            self.add("", 0);
        }
        for index in step_index {
            let step = self.plan.step_list[*index].clone();
            self.comment(&format!("{}. {}", step["index"], s(&step, "title")), 3);
            let argument = self.argument_list(&step, false).join(", ");
            self.add(&format!("var {} = {}({argument});", s(&step, "var"), s(&step, "method")), 3);
            let said = string_text(&format!("Step {}  {}: ", step["index"], s(&step, "title")));
            self.add(&format!("log({said} + {}.Count + \" rows\");", s(&step, "var")), 3);
            self.add("", 0);
        }
        let last = step_index.last().map(|index| s(&self.plan.step_list[*index], "var").to_string()).unwrap_or_default();
        self.add(&format!("return {last};"), 3);
        self.add("}", 2);
    }

    // ---------- a step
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

    /// what a step is given: the service (a read), the rows of the steps before it, the variables of the batch
    fn argument_list(&self, step: &Value, is_declared: bool) -> Vec<String> {
        let mut out = Vec::new();
        let typed = if is_declared { "List<Row> " } else { "" };
        if s(step, "kind") == "read" {
            out.push(if is_declared { "IOrganizationService service".to_string() } else { "service".to_string() });
            if !step["keyInput"].is_null() && b(step, "keyInput") {
                out.push(format!("{typed}{}", s(&self.plan.step_list[self.step_index_of(&step["keyInput"])], "var")));
            }
        }
        for id in l(step, "inputList") {
            out.push(format!("{typed}{}", s(&self.plan.step_list[self.step_index_of(id)], "var")));
        }
        if self.is_parameter_used(step) {
            out.push(if is_declared { "Parameter p".to_string() } else { "p".to_string() });
        }
        out
    }

    fn step_method(&mut self, index: usize) {
        let step = self.plan.step_list[index].clone();
        let kind = s(&step, "kind").to_string();
        self.comment(&format!("Step {}, {kind}: {}", step["index"], s(&step, "text")), 2);
        if step["line"].as_u64().unwrap_or(0) > 0 {
            self.comment(&format!("(line {} of the T-SQL)", step["line"]), 2);
        }
        let argument = self.argument_list(&step, true).join(", ");
        self.add(&format!("private static List<Row> {}({argument})", s(&step, "method")), 2);
        self.add("{", 2);
        match kind.as_str() {
            "read" => self.step_read(&step),
            "prefix" => {
                let line = format!("return Rows.Prefix({}, {});", self.input_var(&step, 0), string_text(s(&step["detail"], "prefix")));
                self.add(&line, 3);
            }
            "filter" => self.step_filter(&step),
            "join" => self.step_join(&step),
            "select" => self.step_select(&step),
            "group" | "pivot" => self.step_group(&step),
            "exists" => self.step_exists(&step),
            "split" => self.step_split(&step),
            "window" => self.step_window(&step),
            "distinct" => {
                let column = l(&step["detail"], "columnList").iter().map(|one| string_text(one.as_str().unwrap_or(""))).collect::<Vec<_>>().join(", ");
                let line = format!("return Rows.Distinct({}, {column});", self.input_var(&step, 0));
                self.add(&line, 3);
            }
            "order" => {
                let key = l(&step["detail"], "keyList")
                    .iter()
                    .map(|one| format!("new OrderKey({}, {})", string_text(s(one, "column")), if b(one, "isDesc") { "true" } else { "false" }))
                    .collect::<Vec<_>>()
                    .join(", ");
                let line = format!("return Rows.OrderBy({}, {key});", self.input_var(&step, 0));
                self.add(&line, 3);
            }
            "top" => {
                let line = format!("return Rows.Top({}, {});", self.input_var(&step, 0), Cs::new("", "").value(&step["detail"]["count"], 16));
                self.add(&line, 3);
            }
            _ => {}
        }
        self.add("}", 2);
    }

    fn step_read(&mut self, step: &Value) {
        let read = self.read_of(step).clone();
        let file = read.file.rsplit('/').next().unwrap_or("").to_string();
        let mut parameter = "null";
        if !read.param_list.is_empty() {
            parameter = "parameter";
            self.comment("What the query tests is wider than the T-SQL, by a second at most: it only narrows what is read, and the next step tests exactly.", 3);
            self.add("var parameter = new Dictionary<string, object>", 3);
            self.add("{", 3);
            for one in &read.param_list {
                self.add(&format!("[{}] = {},", string_text(s(one, "name")), Cs::new("", "").value(&one["expr"], 16)), 4);
            }
            self.add("};", 3);
        }
        let cookie = if read.is_paging_cookie { "true" } else { "false" };
        if !read.is_paging_cookie {
            self.comment("A linked table of this query can have several rows for one: its pages are asked for by their number, without the paging cookie.", 3);
        }
        if let Some(member_list) = &read.member_list {
            let text = format!(
                "Read once for the {} joins of {}: the rows any of them tests for. Their columns have no alias yet (\"column\"): each join takes its own rows and names their columns.",
                member_list.len(),
                self.plan.source[read.root].table
            );
            self.comment(&text, 3);
        }
        let alias = read.alias(&self.plan.source);
        if let Some(key) = &read.key {
            let source = s(&self.plan.step_list[self.step_index_of(&step["keyInput"])], "var").to_string();
            self.comment(&format!("Only the rows the join needs: those whose {} is a key of {source}.", s(key, "attribute")), 3);
            self.add(&format!("var keys = Rows.Keys({source}, r => {});", Cs::new("r", "").value(&key["fromExpr"], 16)), 3);
            self.add(&format!("return Dataverse.ReadByKey(service, Query.Text({}), {}, keys, {parameter}, {cookie});", string_text(&file), string_text(&alias)), 3);
        } else {
            self.add(&format!("return Dataverse.Read(service, Query.Text({}), {}, {parameter}, {cookie});", string_text(&file), string_text(&alias)), 3);
        }
    }

    fn step_filter(&mut self, step: &Value) {
        let source = self.input_var(step, 0);
        self.add("var output = new List<Row>();", 3);
        self.add(&format!("foreach (var r in {source})"), 3);
        self.add("{", 3);
        self.add(&format!("var test = {};", Cs::new("r", "").cond(&step["detail"]["cond"], 16)), 4);
        self.add("if (Sql.True(test)) output.Add(r);", 4);
        self.add("}", 3);
        self.add("return output;", 3);
    }

    fn key_pair(detail: &Value) -> (String, String) {
        if b(detail, "keyList") {
            let left = l(detail, "keyList").iter().map(|one| Cs::new("l", "").value(&one["left"], 16)).collect::<Vec<_>>().join(", ");
            let right = l(detail, "keyList").iter().map(|one| Cs::new("r", "").value(&one["right"], 16)).collect::<Vec<_>>().join(", ");
            (format!("l => new object[] {{ {left} }}"), format!("r => new object[] {{ {right} }}"))
        } else {
            ("null".into(), "null".into())
        }
    }

    fn step_join(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let (left, mut right) = (self.input_var(step, 0), self.input_var(step, 1));
        let kind = match s(&detail, "kind") {
            "inner" => "Inner",
            "left" => "Left",
            _ => "Cross",
        };
        let (left_key, right_key) = Self::key_pair(&detail);
        let on = match o(&detail, "on") {
            Some(on) => format!("row => Sql.True({})", Cs::new("row", "").cond(on, 16)),
            None => "null".into(),
        };
        if let Some(right_cond) = o(&detail, "rightCond").filter(|_| b(&detail, "rightCond")) {
            self.comment(&format!("Of the rows of {right}, read once for several joins, those of this join."), 3);
            self.add(&format!("var right = Rows.Where({right}, r => Sql.True({}));", Cs::new("r", "").cond(right_cond, 16)), 3);
            right = "right".into();
        }
        if !s(&detail, "rightPrefix").is_empty() {
            self.comment(&format!("The columns of {right} are called \"{}column\" in the joined rows.", s(&detail, "rightPrefix")), 3);
        }
        self.add(&format!("return Rows.Join({left}, {right}, {}, JoinKind.{kind},", string_text(s(&detail, "rightPrefix"))), 3);
        self.add(&format!("{left_key},"), 4);
        self.add(&format!("{right_key},"), 4);
        self.add(&format!("{on});"), 4);
    }

    fn step_select(&mut self, step: &Value) {
        let source = self.input_var(step, 0);
        self.add(&format!("var output = new List<Row>({source}.Count);"), 3);
        self.add(&format!("foreach (var r in {source})"), 3);
        self.add("{", 3);
        self.add("output.Add(new Row", 4);
        self.add("{", 4);
        let item_list = l(&step["detail"], "itemList").to_vec();
        self.item_list(&item_list, &Cs::new("r", ""), 5);
        self.add("});", 4);
        self.add("}", 3);
        self.add("return output;", 3);
    }

    fn step_group(&mut self, step: &Value) {
        let detail = step["detail"].clone();
        let source = self.input_var(step, 0);
        self.add("var output = new List<Row>();", 3);
        if b(&detail, "keyList") {
            let key = l(&detail, "keyList").iter().map(|one| Cs::new("r", "").value(one, 16)).collect::<Vec<_>>().join(", ");
            self.add(&format!("foreach (var g in Rows.Group({source}, r => new object[] {{ {key} }}))"), 3);
        } else {
            self.comment("Aggregates with no GROUP BY: every row is one group, which is there even when there is no row.", 3);
            self.add(&format!("foreach (var g in Rows.GroupAll({source}))"), 3);
        }
        self.add("{", 3);
        let writer = Cs::new("g.First", "g");
        if let Some(having) = o(&detail, "having") {
            self.comment("HAVING", 4);
            self.add(&format!("var having = {};", writer.cond(having, 16)), 4);
            self.add("if (!Sql.True(having)) continue;", 4);
        }
        self.comment("g.Rows: the rows of the group; g.First: one of them, for what is the same in all (what is grouped by).", 4);
        self.add("output.Add(new Row", 4);
        self.add("{", 4);
        let item_list = l(&detail, "itemList").to_vec();
        self.item_list(&item_list, &writer, 5);
        self.add("});", 4);
        self.add("}", 3);
        self.add("return output;", 3);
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
        self.comment(&text, 3);
        let (left_key, right_key) = Self::key_pair(&detail);
        let on = match o(&detail, "on") {
            Some(on) => format!("row => Sql.True({})", Cs::new("row", "").cond(on, 16)),
            None => "null".into(),
        };
        self.add(&format!("return Rows.Exists({left}, {right}, {}, {},", string_text(s(&detail, "column")), string_text(s(&detail, "rightPrefix"))), 3);
        self.add(&format!("{left_key},"), 4);
        self.add(&format!("{right_key},"), 4);
        match o(&detail, "value") {
            None => self.add(&format!("{on});"), 4),
            Some(value) => {
                self.add(&format!("{on},"), 4);
                self.add(&format!("l => {}, r => {});", Cs::new("l", "").value(value, 16), Cs::new("r", "").value(&detail["valueRight"], 16)), 4);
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
        self.comment(&text, 3);
        let line = format!("return Rows.Split({}, {},", self.input_var(step, 0), string_text(s(&detail, "column")));
        self.add(&line, 3);
        self.add(&format!("r => {},", Cs::new("r", "").value(&detail["text"], 20)), 4);
        let separator = if col_list_of(&detail["separator"]).is_empty() { Cs::new("", "").value(&detail["separator"], 16) } else { "null".to_string() };
        self.add(&format!("{separator}, {});", if b(&detail, "isOuter") { "true" } else { "false" }), 4);
    }

    fn step_window(&mut self, step: &Value) {
        let source = self.input_var(step, 0);
        self.comment("Each adds a column to the rows, which the step after this one names. The rows are not sorted: only numbered.", 3);
        self.add(&format!("var output = {source};"), 3);
        for window in l(&step["detail"], "windowList").to_vec() {
            self.comment(s(&window, "sqlText"), 3);
            let mut partition = "null".to_string();
            if b(&window, "partitionList") {
                partition = format!("r => new object[] {{ {} }}", l(&window, "partitionList").iter().map(|one| Cs::new("r", "").value(one, 16)).collect::<Vec<_>>().join(", "));
            }
            if s(&window, "kind") == "aggregate" {
                self.add(&format!("output = Rows.Over(output, {},", string_text(s(&window, "column"))), 3);
                self.add(&format!("{partition},"), 4);
                self.add(&format!("g => {});", Cs::new("g.First", "g").value(&window["agg"], 20)), 4);
                continue;
            }
            self.add(&format!("output = Rows.Number(output, {}, WindowKind.{},", string_text(s(&window, "column")), window_kind(s(&window, "kind"))), 3);
            self.add(&format!("{partition},"), 4);
            let order_list: Vec<String> = l(&window, "orderList")
                .iter()
                .map(|one| format!("new WindowOrder(r => {}, {})", Cs::new("r", "").value(&one["expr"], 20), if b(one, "isDesc") { "true" } else { "false" }))
                .collect();
            self.add(&format!("{});", order_list.join(",\n")), 4);
        }
        self.add("return output;", 3);
    }

    /// the columns of a row: each with what the T-SQL calls it and, when it is computed, the T-SQL it is computed from
    fn item_list(&mut self, item_list: &[Value], writer: &Cs, level: usize) {
        for item in item_list {
            let expr = &item["expr"];
            let value = writer.value(expr, 4 * level);
            let is_plain = t(expr) == "col" && !b(expr, "isLabel") && !b(expr, "isWindow");
            if is_plain {
                let label = if s(item, "label").is_empty() { String::new() } else { format!("  // {}", comment_safe(s(item, "label"))) };
                self.add(&format!("[{}] = {value},{label}", string_text(s(item, "name"))), level);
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
            self.add(&format!("[{}] = {value},", string_text(s(item, "name"))), level);
        }
    }
}

// ---------- the other files

pub fn settings_text(plan: &Plan, name: &str) -> String {
    let mut line_list: Vec<String> = [
        format!("# The settings of {name}. A line that starts with # is off. Each can also be given on the command line (--Output path)"),
        "# or as an environment variable (BATCH_OUTPUT), which wins over this file: Runtime/Settings.cs.".into(),
        String::new(),
        "# How Dataverse is reached: a connection string of the SDK. It holds a secret: give it as the environment variable".into(),
        "# BATCH_CONNECTION of the account the batch runs as, not here.".into(),
        "# Connection = AuthType=ClientSecret;Url=https://yourorg.crm.dynamics.com;ClientId=...;ClientSecret=...".into(),
        String::new(),
        "# Where the result is written. {date} is the day of the run (yyyyMMdd).".into(),
        format!("# Output = {name}-{{date}}.csv"),
        String::new(),
        "# The first line of the file: name (the names of the columns), label (what the comments of the T-SQL call them), none.".into(),
        "# OutputHeader = name".into(),
        String::new(),
        "# utf-8 (with the mark Excel reads it by), or a code page such as shift_jis.".into(),
        "# OutputEncoding = utf-8".into(),
        String::new(),
        "# The clock GETDATE() of the T-SQL read: that of the SQL Server. Here it is the clock of this machine, unless a zone is named.".into(),
        "# GetDateTimeZone = Tokyo Standard Time".into(),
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

fn readme_text(plan: &Plan, name: &str, sdk_label: &str, info: &Info, file_list: &[Value]) -> String {
    let title = if info.title.is_empty() { name } else { &info.title };
    let mut out: Vec<String> = vec![
        format!("# {title}"),
        String::new(),
        format!(
            "A batch: a console program that reads Dataverse with FetchXML, computes the rest itself, and writes the result as a CSV file. It was written by **tsql2csharp** from a T-SQL {} that ran on the SQL Server of the database (`source/original.sql`). The database itself cannot be reached where Dataverse is online, so what the statement said in one piece is said here as reads and steps.",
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
                what.push_str(&format!(" (`{}`)", read.file));
            }
        }
        let called = if s(step, "kind") != "output" { format!("`{}`", s(step, "var")) } else { String::new() };
        out.push(format!("| {} | {} | {what} | {called} |", step["index"], cell(s(step, "title"))));
    }
    out.extend([
        String::new(),
        "Each step is a method of `Batch.cs`, called in this order by `Batch.Run`. A read sends one FetchXML query and takes every page of its answer.".into(),
        String::new(),
        "## Build and run".into(),
        String::new(),
        format!("{sdk_label}."),
        String::new(),
        "```".into(),
        "dotnet build -c Release".into(),
        format!("{name} --Connection \"...\" --Output result.csv"),
        "```".into(),
        String::new(),
        "The program ends with 0 when the file was written, with 1 when anything failed (the reason is on the error output). ".into(),
        "To run it every night with the Windows Task Scheduler:".into(),
        String::new(),
        "```".into(),
        format!("schtasks /Create /TN \"{name}\" /SC DAILY /ST 02:00 /TR \"C:\\batch\\{name}\\{name}.exe\" /RU <account>"),
        "```".into(),
        String::new(),
        "## Settings".into(),
        String::new(),
        "Given on the command line (`--Name value`), as an environment variable (`BATCH_NAME`), or in `batch.settings` beside the program; the first that has one wins.".into(),
        String::new(),
        "| setting | |".into(),
        "| --- | --- |".into(),
        "| `Connection` | The connection string of the SDK. It holds a secret: give it as the environment variable `BATCH_CONNECTION` of the account the batch runs as |".into(),
        format!("| `Output` | Where the CSV file is written; `{{date}}` is the day of the run. By default `{name}-{{date}}.csv` |"),
        "| `OutputHeader` | `name` (the names of the columns), `label` (what the comments of the T-SQL call them), `none` |".into(),
        "| `OutputEncoding` | `utf-8` (with its mark, which Excel reads), or a code page such as `shift_jis` |".into(),
        "| `GetDateTimeZone` | The clock `GETDATE()` read: that of the SQL Server. By default the clock of the machine the batch runs on |".into(),
    ]);
    for one in &plan.parameter_list {
        if s(one, "source") == "setting" {
            out.push(format!("| `Parameter.{}` | `@{}` of the T-SQL, which is given no value there |", s(one, "name"), s(one, "name")));
        }
    }
    out.extend(what_to_check(info));
    out.extend([String::new(), "## Files".into(), String::new(), "| file | |".into(), "| --- | --- |".into()]);
    for one in file_list {
        out.push(format!("| `{}` | {} |", s(one, "path"), cell(s(one, "what"))));
    }
    format!("{}\n", out.join("\n"))
}

/// the part of the README saying what to check: what the conversion decided, and what can differ from SQL Server
fn what_to_check(info: &Info) -> Vec<String> {
    let said_list: Vec<&Value> = info.problem_list.iter().filter(|one| matches!(s(one, "level"), "warning" | "note")).collect();
    let mut out: Vec<String> = vec![
        String::new(),
        "## What to check".into(),
        String::new(),
        "The program has not run against the data yet. Run it beside the original on the same data and compare the rows before it replaces the original. What the conversion decided, each with its line in `source/original.sql`:".into(),
        String::new(),
    ];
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
        "- **Labels** (what the database views call `{column}name`, and what `StringMap` holds) are read in the language of the account the batch runs as.".into(),
        "- **Dates** are compared and written in UTC, as the database stores them, so `DATEADD(hour, 9, ...)` of the T-SQL still means what it meant. `GETDATE()` is the clock of the machine the batch runs on (`GetDateTimeZone`).".into(),
        "- **Text** is compared without regard to case and to spaces at the end, as the usual collation of Dataverse does (`Sql.TextCompare`).".into(),
        "- **Security**: the batch sees the rows its account may read. The SQL Server login saw every row.".into(),
    ]);
    out
}

// ---------- small things

/// a text left-aligned in so many characters (python's f'{text:<{width}}')
pub fn pad_right(text: &str, width: usize) -> String {
    let count = text.chars().count();
    if count >= width { text.to_string() } else { format!("{text}{}", " ".repeat(width - count)) }
}

pub fn cell(text: &str) -> String {
    crate::node::words(&text.replace('|', "\\|"))
}

/// a text inside a // comment: on one line
pub fn comment_safe(text: &str) -> String {
    crate::node::words(&text.replace('\r', " ").replace('\n', " "))
}

/// a text as lines of a comment, broken between words
pub fn wrap_list(text: &str, width: usize) -> Vec<String> {
    let mut out = Vec::new();
    for paragraph in text.split('\n') {
        let mut line = String::new();
        for word in paragraph.split(' ') {
            if !line.is_empty() && line.chars().count() + 1 + word.chars().count() > width {
                out.push(std::mem::take(&mut line));
                line = word.to_string();
            } else if line.is_empty() {
                line = word.to_string();
            } else {
                line = format!("{line} {word}");
            }
        }
        out.push(line);
    }
    out
}

/// a variable of the batch as a field of the program: @sinceDays is SinceDays
pub fn field_name_of(name: &str) -> String {
    let mut out: String = name.chars().filter(|one| one.is_ascii_alphanumeric() || *one == '_').collect();
    if out.is_empty() || !(out.starts_with(|one: char| one.is_ascii_alphabetic()) || out.starts_with('_')) {
        out = format!("V{out}");
    }
    let mut chars = out.chars();
    let first = chars.next().map(|one| one.to_uppercase().collect::<String>()).unwrap_or_default();
    first + chars.as_str()
}

/// a text as C# writes it
pub fn string_text(value: &str) -> String {
    let out = value.replace('\\', "\\\\").replace('"', "\\\"").replace('\r', "\\r").replace('\n', "\\n").replace('\t', "\\t").replace('\0', "\\0");
    format!("\"{}\"", out.replace('\u{2028}', "\\u2028").replace('\u{2029}', "\\u2029").replace('\u{85}', "\\u0085"))
}

/// whether a whole number written in digits is at most a bound
fn digits_at_most(digits: &str, bound: &str) -> bool {
    let trimmed = digits.trim_start_matches('0');
    let trimmed = if trimmed.is_empty() { "0" } else { trimmed };
    trimmed.len() < bound.len() || (trimmed.len() == bound.len() && trimmed <= bound)
}

/// a number of T-SQL as C# writes it: a whole number an int (a long when it is too large), a number with a
/// fraction a decimal, one with an exponent a double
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
        let suffix = if digits_at_most(number, "2147483647") {
            ""
        } else if digits_at_most(number, "9223372036854775807") {
            "L"
        } else {
            "m"
        };
        return format!("{sign}{number}{suffix}");
    }
    if body.to_lowercase().contains('e') {
        return format!("{sign}{}", if body.starts_with('.') { format!("0{body}") } else { body.to_string() });
    }
    let mut body = body.to_string();
    if body.ends_with('.') {
        body.push('0');
    }
    format!("{sign}{}m", if body.starts_with('.') { format!("0{body}") } else { body })
}
