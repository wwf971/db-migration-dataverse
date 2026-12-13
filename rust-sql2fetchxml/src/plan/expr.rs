//! Names and expressions resolved (python's Planner.column, parameter, resolve, func, window, cast, use):
//! each column the value of a row (col), each variable a value of the program (var), each function one that
//! has a rule.

use std::sync::OnceLock;

use regex::Regex;
use serde_json::{Value, json};

use super::{
    AGGREGATE_NAME, DATE_FUNCTION, NAME_COLUMN_OWN, Planner, ScopeId, Step, TYPE_OTHER, TYPE_TEXT, WINDOW_NUMBER, col_list_of, col_node, date_part_of, function_of, is_always_true, is_date_style,
    with_place,
};
use crate::batch::{input_key, undeclared_text};
use crate::node::{b, l, o, obj, s, t, words};
use crate::parse::sql_parse_expr;
use crate::translate::TAG_NOT_CRITICAL;

fn type_regex() -> &'static Regex {
    static FOUND: OnceLock<Regex> = OnceLock::new();
    FOUND.get_or_init(|| Regex::new(r"^[\s\x{1c}-\x{1f}]*([a-z0-9_]+)[\s\x{1c}-\x{1f}]*(?:\(([^)]*)\))?").expect("the type of a variable"))
}

impl<'a> Planner<'a> {
    /// a column written in the statement as the value of a row: { type: col, key, alias, name, isLabel }
    fn column(&mut self, scope: ScopeId, node: &Value) -> Step<Value> {
        let source = self.source_of(scope, node)?;
        let name = s(node, "name").to_lowercase();
        let kind = self.source[source].kind.clone();
        if kind == "meta-label" {
            let target = self.source[source].meta.get("target").and_then(Value::as_str).unwrap_or("").to_string();
            let column = self.source[source].meta.get("column").and_then(Value::as_str).unwrap_or("").to_string();
            let owner = self.scope[scope].get(&target).unwrap_or(source);
            if name == "value" {
                return Ok(col_node(&self.source[owner], &column, true, node));
            }
            if name == "attributevalue" {
                return Ok(col_node(&self.source[owner], &column, false, node));
            }
            let text = format!("{}: of a StringMap written as a label, only Value (the label) and AttributeValue (the value) have a rule", self.snippet(node));
            return Err(self.stop(&text, node, "convert"));
        }
        if kind == "meta-entity" {
            let text = format!("{}: a column of EntityView has a rule only in the join of a StringMap (ObjectTypeCode)", self.snippet(node));
            return Err(self.stop(&text, node, "convert"));
        }
        if matches!(kind.as_str(), "sub" | "split" | "exists") {
            if self.source[source].column_list.as_ref().is_some_and(|list| !list.contains(&name)) {
                let text = format!("{} has no column {}{}", self.source[source].alias, s(node, "name"), if kind == "split" { " (STRING_SPLIT answers the column value)" } else { "" });
                return Err(self.stop(&text, node, "sql"));
            }
            return Ok(col_node(&self.source[source], &name, false, node));
        }
        if let Some(found) = self.source[source].column_by_name.get(&name).cloned() {
            // a column the query in FROM named, of a table it joins: what it is computed from
            return self.resolve(Some(scope), &found, false, false);
        }
        let base = self.name_column_base(source, &name, node);
        Ok(if base.is_empty() { col_node(&self.source[source], &name, false, node) } else { col_node(&self.source[source], &base, true, node) })
    }

    /// a column `{x}name` of the views of the database is the label of the column x, which the API answers
    /// with x. The column x when name is such a label, else ''
    fn name_column_base(&mut self, source: super::SrcId, name: &str, node: &Value) -> String {
        let count = name.chars().count();
        let base: String = name.chars().take(count.saturating_sub(4)).collect();
        // new_lastname is a last name, new_name a name: columns of their own, whatever stands before the first _
        let word = name.split_once('_').map(|(_, rest)| rest).unwrap_or(name);
        if !name.ends_with("name") || base.is_empty() || base.ends_with('_') || NAME_COLUMN_OWN.contains(&name) || NAME_COLUMN_OWN.contains(&word) {
            return String::new();
        }
        let table = self.source[source].table.clone();
        let chosen = self.option.name_column.get(&format!("{table}.{name}")).and_then(Value::as_str).map(str::to_string);
        let known = self.column_set_known(source);
        let mut is_guess = false;
        let is_label = match chosen.as_deref() {
            Some("label") => true,
            Some("column") => false,
            _ => match &known {
                Some(known) if known.contains(name) || known.contains(&base) => !known.contains(name),
                _ => {
                    // the label of new_xxx is new_xxxname; a name with no prefix is more often a column of its own
                    is_guess = true;
                    base.contains('_')
                }
            },
        };
        if !self.name_column_list.iter().any(|one| s(one, "table") == table && s(one, "column") == name) {
            self.name_column_list.push(json!({ "table": table, "column": name, "base": base, "as": if is_label { "label" } else { "column" }, "isGuess": is_guess }));
            if is_guess && is_label {
                let text = format!(
                    "{table}.{name} is taken as the label of the column {base} (a view of the database names the label of a choice or a lookup this way): the column {base} is read with its label. If {name} is a column of its own, say so in the options"
                );
                self.warn(&text, node, "warning", &[TAG_NOT_CRITICAL]);
            }
        }
        if is_label { base } else { String::new() }
    }

    /// @name in the statement: a variable of the batch (the value it was given, computed when the program
    /// starts), or one a person named as given from outside (a setting of the program). Any other is never
    /// declared: an error, as in SQL Server
    fn parameter(&mut self, node: &Value) -> Step<Value> {
        let key = s(node, "name").to_lowercase();
        let place = json!({ "pos": node["pos"], "end": node["end"] });
        if let Some((_, entry)) = self.parameter_by_key.iter().find(|(found, _)| *found == key) {
            return Ok(obj(vec![("type", json!("var")), ("name", entry["name"].clone()), ("pos", node["pos"].clone()), ("end", node["end"].clone())]));
        }
        let variable = self.variable_by_name.iter().find(|(found, _)| *found == key).map(|(_, one)| one.clone());
        let name = s(node, "name").trim_start_matches('@').to_string();
        let input_set: Vec<String> = self.option.input_list.iter().map(|one| input_key(one)).collect();
        if variable.is_none() && !key.starts_with("@@") && !input_set.contains(&key) {
            let mut known: Vec<String> = self.variable_by_name.iter().map(|(_, one)| one.name.clone()).collect();
            known.extend(self.option.input_list.iter().map(|one| format!("@{}", one.trim_start_matches('@'))));
            return Err(self.stop(&undeclared_text(s(node, "name"), &known, "is named"), node, "sql"));
        }
        let entry = match variable {
            None => {
                let text = format!("{} is given from outside the text (an input of the options): the program takes it from its settings (Parameter.{name}), as a text", s(node, "name"));
                self.warn(&text, node, "note", &[]);
                json!({ "name": name, "expr": null, "sqlText": "", "source": "setting", "typeText": "" })
            }
            Some(variable) if variable.is_opaque => {
                let text = format!(
                    "{} is given a value several times, or from itself, by something computed when the batch runs: what it holds here has no rule. Write its value by hand",
                    s(node, "name")
                );
                return Err(self.stop(&text, node, "convert"));
            }
            Some(variable) if variable.token_list.as_ref().is_none_or(Vec::is_empty) => {
                self.warn(&format!("{} is declared and given no value: it is NULL", s(node, "name")), node, "warning", &[TAG_NOT_CRITICAL]);
                return Ok(obj(vec![("type", json!("literal")), ("kind", json!("null")), ("value", Value::Null), ("pos", node["pos"].clone()), ("end", node["end"].clone())]));
            }
            Some(variable) => {
                let token_list = variable.token_list.clone().unwrap_or_default();
                let sql_text = crate::node::char_slice(&self.text_original, token_list[0].offset, token_list[token_list.len() - 1].end());
                // what is said of the value points at where the variable is named: the value stands elsewhere in the text
                let saved = self.place_override.clone();
                if self.place_override.is_none() {
                    self.place_override = Some(node.clone());
                }
                let resolved = (|| -> Step<Value> {
                    let parsed = sql_parse_expr(&token_list)?;
                    self.resolve(None, &parsed, false, false)
                })();
                self.place_override = saved;
                let expr = resolved?;
                if t(&expr) == "literal" {
                    // a value written out: it stands in the place of the variable, as the type the variable has
                    if s(&expr, "kind") == "string" {
                        if let Some(found) = type_regex().captures(&variable.type_text) {
                            let type_name = found.get(1).map(|one| one.as_str()).unwrap_or("");
                            if TYPE_OTHER.contains(&type_name) {
                                let arg_list: Vec<String> = found.get(2).map(|one| one.as_str()).unwrap_or("").split(',').map(|part| dmt_base::value::strip(part).to_string()).filter(|part| !part.is_empty()).collect();
                                let type_text = format!("{type_name}{}", if arg_list.is_empty() { String::new() } else { format!("({})", arg_list.join(",")) });
                                return Ok(obj(vec![
                                    ("type", json!("cast")),
                                    ("expr", with_place(expr, &place)),
                                    ("typeName", json!(type_name)),
                                    ("typeArgList", json!(arg_list)),
                                    ("typeText", json!(type_text)),
                                    ("style", Value::Null),
                                    ("pos", node["pos"].clone()),
                                    ("end", node["end"].clone()),
                                ]));
                            }
                        }
                    }
                    return Ok(with_place(expr, &place));
                }
                json!({ "name": name, "expr": expr, "sqlText": words(&sql_text), "source": "declare", "typeText": variable.type_text })
            }
        };
        self.parameter_by_key.push((key, entry.clone()));
        self.parameter_list.push(entry);
        Ok(obj(vec![("type", json!("var")), ("name", json!(name)), ("pos", node["pos"].clone()), ("end", node["end"].clone())]))
    }

    // ---------- expressions and conditions, with their names resolved
    /// an expression or a condition of the statement as the plan keeps it. is_group: of a SELECT with GROUP
    /// BY, where aggregates may stand
    pub(super) fn resolve(&mut self, scope: Option<ScopeId>, node: &Value, is_group: bool, is_in_aggregate: bool) -> Step<Value> {
        let kind = t(node);
        let place = json!({ "pos": node["pos"], "end": node["end"] });
        let pos_end = |out: Vec<(&str, Value)>| {
            let mut pair_list = out;
            pair_list.push(("pos", node["pos"].clone()));
            pair_list.push(("end", node["end"].clone()));
            obj(pair_list)
        };
        match kind {
            "literal" => return Ok(pos_end(vec![("type", json!("literal")), ("kind", node["kind"].clone()), ("value", node["value"].clone())])),
            "param" => return self.parameter(node),
            "column" => {
                if !b(node, "table") && s(node, "name").to_lowercase() == "current_timestamp" {
                    return Ok(pos_end(vec![("type", json!("func")), ("name", json!("current_timestamp")), ("argList", json!([]))]));
                }
                let Some(scope) = scope else {
                    let text = format!("{}: the value of a variable names no column", self.snippet(node));
                    return Err(self.stop(&text, node, "sql"));
                };
                let found = self.column(scope, node)?;
                return Ok(with_place(found, &place));
            }
            "star" => return Err(self.stop("* stands only in ( SELECT t.* FROM t ) and in COUNT(*): name the columns, since the program writes fixed columns", node, "convert")),
            "func" => return self.func(scope, node, is_group, is_in_aggregate),
            "binary" => {
                let left = self.resolve(scope, &node["left"], is_group, is_in_aggregate)?;
                let right = self.resolve(scope, &node["right"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("binary")), ("op", node["op"].clone()), ("left", left), ("right", right)]));
            }
            "unary" => {
                let operand = self.resolve(scope, &node["operand"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("unary")), ("op", node["op"].clone()), ("operand", operand)]));
            }
            "case" => {
                let operand = match o(node, "operand") {
                    Some(one) => self.resolve(scope, one, is_group, is_in_aggregate)?,
                    None => Value::Null,
                };
                let mut when_list = Vec::new();
                for one in l(node, "whenList") {
                    let when = self.resolve(scope, &one["when"], is_group, is_in_aggregate)?;
                    let then = self.resolve(scope, &one["then"], is_group, is_in_aggregate)?;
                    when_list.push(json!({ "when": when, "then": then }));
                }
                let other = match o(node, "else") {
                    Some(one) => self.resolve(scope, one, is_group, is_in_aggregate)?,
                    None => Value::Null,
                };
                return Ok(pos_end(vec![("type", json!("case")), ("operand", operand), ("whenList", Value::Array(when_list)), ("else", other)]));
            }
            "cast" => {
                let expr = self.resolve(scope, &node["expr"], is_group, is_in_aggregate)?;
                return self.cast(node, expr, &place);
            }
            "and" | "or" => {
                // 1 = 1, written so that a test can be added after it, tests nothing
                let all = l(node, "itemList");
                let mut item_list: Vec<&Value> = all.iter().filter(|one| !(kind == "and" && is_always_true(one))).collect();
                if item_list.is_empty() {
                    item_list = all.iter().take(1).collect();
                }
                if item_list.len() == 1 {
                    return self.resolve(scope, item_list[0], is_group, is_in_aggregate);
                }
                let mut out = Vec::new();
                for one in item_list {
                    out.push(self.resolve(scope, one, is_group, is_in_aggregate)?);
                }
                return Ok(pos_end(vec![("type", json!(kind)), ("itemList", Value::Array(out))]));
            }
            "not" => {
                let item = self.resolve(scope, &node["item"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("not")), ("item", item)]));
            }
            "compare" => {
                if !crate::parse::COMPARE_OP.contains(&s(node, "op")) {
                    return Err(self.stop(&format!("{} has no rule", s(node, "op")), node, "convert"));
                }
                let left = self.resolve(scope, &node["left"], is_group, is_in_aggregate)?;
                let right = self.resolve(scope, &node["right"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("compare")), ("op", node["op"].clone()), ("left", left), ("right", right)]));
            }
            "null" => {
                let expr = self.resolve(scope, &node["expr"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("null")), ("expr", expr), ("isNot", node["isNot"].clone())]));
            }
            "like" => {
                if let Some(escape) = o(node, "escape") {
                    return Err(self.stop("LIKE ... ESCAPE has no rule yet", escape, "convert"));
                }
                let expr = self.resolve(scope, &node["expr"], is_group, is_in_aggregate)?;
                let pattern = self.resolve(scope, &node["pattern"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("like")), ("expr", expr), ("pattern", pattern), ("isNot", node["isNot"].clone())]));
            }
            "between" => {
                let expr = self.resolve(scope, &node["expr"], is_group, is_in_aggregate)?;
                let low = self.resolve(scope, &node["low"], is_group, is_in_aggregate)?;
                let high = self.resolve(scope, &node["high"], is_group, is_in_aggregate)?;
                return Ok(pos_end(vec![("type", json!("between")), ("expr", expr), ("low", low), ("high", high), ("isNot", node["isNot"].clone())]));
            }
            _ => {}
        }
        if kind == "in" && !b(node, "select") {
            let expr = self.resolve(scope, &node["expr"], is_group, is_in_aggregate)?;
            let mut item_list = Vec::new();
            for one in l(node, "itemList") {
                item_list.push(self.resolve(scope, one, is_group, is_in_aggregate)?);
            }
            return Ok(pos_end(vec![("type", json!("in")), ("expr", expr), ("itemList", Value::Array(item_list)), ("isNot", node["isNot"].clone())]));
        }
        if (kind == "in" || kind == "exists") && scope.is_some() {
            return self.subquery_test(scope.unwrap_or(0), node, &place);
        }
        if matches!(kind, "in" | "exists" | "subquery") {
            let text = format!(
                "{}: a query that answers a value (inside an expression, or in the value of a variable) has no rule yet. Write it as a join (of a common table expression, or of a query in FROM)",
                self.snippet(node)
            );
            return Err(self.stop(&text, node, "convert"));
        }
        let text = format!("{} has no rule", self.snippet(node));
        Err(self.stop(&text, node, "convert"))
    }

    fn func(&mut self, scope: Option<ScopeId>, node: &Value, is_group: bool, is_in_aggregate: bool) -> Step<Value> {
        let name = s(node, "name").to_string();
        let place = json!({ "pos": node["pos"], "end": node["end"] });
        if b(node, "isOver") {
            return self.window(scope, node, is_group, &place);
        }
        if WINDOW_NUMBER.contains(&name.as_str()) {
            return Err(self.stop(&format!("{} numbers rows in an order: OVER ( ORDER BY ... ) is missing", name.to_uppercase()), node, "sql"));
        }
        let arg_all = l(node, "argList").to_vec();
        if AGGREGATE_NAME.contains(&name.as_str()) {
            if is_in_aggregate {
                let text = format!("{}: an aggregate inside an aggregate is not T-SQL", self.snippet(node));
                return Err(self.stop(&text, node, "sql"));
            }
            if !is_group {
                let text = format!("{}: an aggregate stands in the SELECT list, HAVING or ORDER BY of a SELECT", self.snippet(node));
                return Err(self.stop(&text, node, "sql"));
            }
            let is_star = b(node, "isStar") || (arg_all.len() == 1 && t(&arg_all[0]) == "literal" && s(&arg_all[0], "kind") != "null");
            if !is_star && arg_all.len() != 1 {
                return Err(self.stop(&format!("{} takes one value", name.to_uppercase()), node, "sql"));
            }
            if is_star && name != "count" && name != "count_big" {
                return Err(self.stop(&format!("{}(*) is not T-SQL", name.to_uppercase()), node, "sql"));
            }
            let arg = if is_star { Value::Null } else { self.resolve(scope, &arg_all[0], is_group, true)? };
            return Ok(obj(vec![("type", json!("agg")), ("name", json!(name)), ("arg", arg), ("isDistinct", node["isDistinct"].clone()), ("pos", node["pos"].clone()), ("end", node["end"].clone())]));
        }
        let Some((fewest, most, _)) = function_of(&name) else {
            let text = format!("the function {} has no rule yet (Runtime/Sql.cs of the program has no method for it): write it by hand, or with functions that have one", name.to_uppercase());
            return Err(self.stop(&text, node, "convert"));
        };
        let count = arg_all.len() as i64;
        if count < fewest || (most >= 0 && count > most) {
            let said = if fewest == most {
                fewest.to_string()
            } else if most < 0 {
                format!("{fewest} or more")
            } else {
                format!("{fewest} to {most}")
            };
            let text = format!("{} takes {said} value{}", name.to_uppercase(), if fewest == most && most == 1 { "" } else { "s" });
            return Err(self.stop(&text, node, "sql"));
        }
        let mut arg_list = arg_all;
        let mut out_list = Vec::new();
        if DATE_FUNCTION.contains(&name.as_str()) {
            let part = arg_list.remove(0);
            let part_name = if t(&part) == "column" && !b(&part, "table") { date_part_of(&s(&part, "name").to_lowercase()) } else { None };
            let Some(part_name) = part_name else {
                let text = format!("{} is not a part of a date {} knows (year, month, day, hour ...)", self.snippet(&part), name.to_uppercase());
                return Err(self.stop(&text, &part, "sql"));
            };
            out_list.push(json!({ "type": "part", "name": part_name, "pos": part["pos"], "end": part["end"] }));
        }
        for one in &arg_list {
            out_list.push(self.resolve(scope, one, is_group, is_in_aggregate)?);
        }
        let _ = place;
        Ok(obj(vec![("type", json!("func")), ("name", json!(name)), ("argList", Value::Array(out_list)), ("pos", node["pos"].clone()), ("end", node["end"].clone())]))
    }

    /// a window function: a column of the rows, computed by a step of its own before the SELECT list
    fn window(&mut self, scope: Option<ScopeId>, node: &Value, is_group: bool, place: &Value) -> Step<Value> {
        let name = s(node, "name").to_string();
        let over = node["over"].clone();
        let Some(scope) = scope.filter(|_| self.window_list.is_some()) else {
            let text = format!("{}: a window function (OVER) stands in the SELECT list or in ORDER BY", self.snippet(node));
            return Err(self.stop(&text, node, "sql"));
        };
        if is_group {
            let text = format!(
                "{}: a window function in a SELECT with GROUP BY or aggregates has no rule yet. Group in a query in FROM, and number its rows in the SELECT around it",
                self.snippet(node)
            );
            return Err(self.stop(&text, node, "convert"));
        }
        if !s(&over, "frame").is_empty() {
            let first = s(&over, "frame").split_whitespace().next().unwrap_or("").to_uppercase();
            let text = format!("{}: a frame of rows in OVER ({first} ...) has no rule yet", self.snippet(node));
            return Err(self.stop(&text, node, "convert"));
        }
        let mut agg = Value::Null;
        if WINDOW_NUMBER.contains(&name.as_str()) {
            if !l(node, "argList").is_empty() || b(node, "isStar") {
                return Err(self.stop(&format!("{}() takes no value", name.to_uppercase()), node, "sql"));
            }
            if l(&over, "orderList").is_empty() {
                return Err(self.stop(&format!("{} numbers rows in an order: ORDER BY is missing in its OVER", name.to_uppercase()), node, "sql"));
            }
        } else if AGGREGATE_NAME.contains(&name.as_str()) {
            if !l(&over, "orderList").is_empty() {
                let text = format!(
                    "{}: an aggregate OVER ( ... ORDER BY ... ) is a running value, which has no rule yet (OVER ( PARTITION BY ... ) alone has)",
                    self.snippet(node)
                );
                return Err(self.stop(&text, node, "convert"));
            }
            let mut plain = node.clone();
            plain["isOver"] = json!(false);
            plain["over"] = Value::Null;
            agg = self.func(Some(scope), &plain, true, false)?;
        } else {
            let text = format!("the window function {} has no rule yet (ROW_NUMBER, RANK, DENSE_RANK and the aggregates have)", name.to_uppercase());
            return Err(self.stop(&text, node, "convert"));
        }
        let mut partition_list = Vec::new();
        for one in l(&over, "partitionList") {
            partition_list.push(self.resolve(Some(scope), one, false, false)?);
        }
        let mut order_list = Vec::new();
        for one in l(&over, "orderList") {
            let expr = self.resolve(Some(scope), &one["expr"], false, false)?;
            order_list.push(json!({ "expr": expr, "isDesc": one["isDesc"] }));
        }
        if name == "row_number" {
            let text = format!(
                "{}: rows that are equal in its ORDER BY are numbered in the order they were read. SQL Server promises no order among them either: when the numbers must be the same at every run, add a column that tells such rows apart",
                self.snippet(node)
            );
            self.warn(&text, node, "note", &[]);
        }
        let window_list = self.window_list.as_ref().map(Vec::len).unwrap_or(0);
        let column = format!("#window{}", window_list + 1);
        let sql_text = words(&self.sql_slice(crate::node::n(node, "pos"), crate::node::n(node, "end")));
        let entry = obj(vec![
            ("column", json!(column)),
            ("kind", json!(if agg.is_null() { name.clone() } else { "aggregate".to_string() })),
            ("agg", agg),
            ("partitionList", Value::Array(partition_list)),
            ("orderList", Value::Array(order_list)),
            ("sqlText", json!(sql_text)),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]);
        if let Some(list) = self.window_list.as_mut() {
            list.push(entry);
        }
        Ok(obj(vec![
            ("type", json!("col")),
            ("key", json!(column)),
            ("alias", json!("#window")),
            ("name", json!(column)),
            ("isLabel", json!(false)),
            ("isWindow", json!(true)),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]))
    }

    fn cast(&mut self, node: &Value, expr: Value, place: &Value) -> Step<Value> {
        let name = s(node, "typeName").to_string();
        if !TYPE_TEXT.contains(&name.as_str()) && !TYPE_OTHER.contains(&name.as_str()) {
            return Err(self.stop(&format!("CAST / CONVERT to {name} has no rule yet"), node, "convert"));
        }
        let mut style = Value::Null;
        if let Some(found) = o(node, "style") {
            if t(found) != "literal" || s(found, "kind") != "number" || !crate::node::is_digit(&super::py_str(&found["value"])) {
                return Err(self.stop("the style of CONVERT is a number written out", found, "sql"));
            }
            let number: i64 = super::py_str(&found["value"]).parse().unwrap_or(-1);
            if TYPE_TEXT.contains(&name.as_str()) && !is_date_style(number) {
                let text = format!("the style {number} of CONVERT has no rule yet (Runtime/Sql.cs writes dates by 120, 111, 112, 23, 126, 101, 103, 108 and their short forms)");
                return Err(self.stop(&text, found, "convert"));
            }
            style = json!(number);
        }
        let arg_list: Vec<String> = l(node, "typeArgList").iter().map(|one| one.as_str().unwrap_or("").to_string()).collect();
        let type_text = format!("{name}{}", if arg_list.is_empty() { String::new() } else { format!("({})", arg_list.join(",")) });
        Ok(obj(vec![
            ("type", json!("cast")),
            ("expr", expr),
            ("typeName", json!(name)),
            ("typeArgList", json!(arg_list)),
            ("typeText", json!(type_text)),
            ("style", style),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]))
    }

    /// the columns a step computes with are read: each becomes an attribute of the FetchXML of its table
    pub(super) fn use_(&mut self, scope: ScopeId, expr: &Value) {
        for col in col_list_of(expr) {
            let Some(source) = self.scope[scope].get(s(&col, "alias")) else { continue };
            if self.source[source].kind != "entity" {
                continue;
            }
            let name = s(&col, "name").to_string();
            let is_label = b(&col, "isLabel");
            match self.source[source].attr.iter_mut().find(|(found, _)| *found == name) {
                Some(found) => found.1 = found.1 || is_label,
                None => self.source[source].attr.push((name, is_label)),
            }
        }
    }
}
