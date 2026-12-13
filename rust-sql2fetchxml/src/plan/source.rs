//! The tables of a SELECT (python's Planner.scope_build, source_new and Scope): what each table is, a query
//! in FROM merged into the SELECT around it, a PIVOT's columns, the names of the database read as tables of
//! Dataverse, and the metadata views written away.

use std::collections::{BTreeSet, HashMap};

use serde_json::{Map, Value, json};

use super::{
    Guess, Planner, Scope, ScopeId, Source, SrcId, Step, VIEW_ENTITY, VIEW_LABEL, VIEW_METADATA_OTHER, aggregate_method, and_of, col_node, conjunct_list, has_aggregate, trivial_table, walk, walk_mut,
};
use crate::node::{b, l, o, obj, s, so, t};
use crate::translate::TAG_NOT_CRITICAL;

impl<'a> Planner<'a> {
    pub(super) fn scope_add(&mut self, scope: ScopeId, source: SrcId) -> Step<()> {
        let key = self.source[source].key.clone();
        if self.scope[scope].get(&key).is_some() {
            let (alias, node) = (self.source[source].alias.clone(), self.source[source].node.clone());
            return Err(self.stop(&format!("two tables are called {alias}: give one of them another alias"), &node, "sql"));
        }
        self.scope[scope].source_list.push(source);
        self.scope[scope].by_key.push((key, source));
        Ok(())
    }

    pub(super) fn source_push(&mut self, source: Source) -> SrcId {
        self.source.push(source);
        self.source.len() - 1
    }

    /// the table a column is of (python's Scope.source_of)
    pub(super) fn source_of(&mut self, scope: ScopeId, column: &Value) -> Step<SrcId> {
        if let Some(table) = so(column, "table").filter(|one| !one.is_empty()) {
            let key = table.to_lowercase();
            let found = self.scope[scope].get(&key).or_else(|| self.scope[scope].source_list.iter().copied().find(|one| self.source[*one].kind == "entity" && self.source[*one].table == key));
            return match found {
                Some(found) => Ok(found),
                None => Err(self.stop(&format!("no table of this SELECT is called {table}"), column, "sql")),
            };
        }
        let row_list: Vec<SrcId> = self.row_list(scope).into_iter().filter(|one| !self.source[*one].is_merged).collect();
        if row_list.len() == 1 {
            return Ok(row_list[0]);
        }
        let name = s(column, "name").to_lowercase();
        let named_list: Vec<SrcId> = row_list.iter().copied().filter(|one| self.source[*one].column_by_name.contains_key(&name)).collect();
        if named_list.len() == 1 {
            return Ok(named_list[0]);
        }
        let owner_list: Vec<SrcId> = row_list.iter().copied().filter(|one| self.column_set_of(*one).contains(&name)).collect();
        if owner_list.len() == 1 {
            return Ok(owner_list[0]);
        }
        if owner_list.len() > 1 {
            let said = owner_list.iter().map(|one| self.source[*one].alias.clone()).collect::<Vec<_>>().join(", ");
            let text = format!("{} is a column of {said}: say which, as {}.{}", s(column, "name"), self.source[owner_list[0]].alias, s(column, "name"));
            return Err(self.stop(&text, column, "sql"));
        }
        // written with its table elsewhere in the statement: a column of that table
        let seen_list: Vec<SrcId> = row_list.iter().copied().filter(|one| self.source[*one].kind == "entity" && self.column_seen.get(&self.source[*one].raw).is_some_and(|set| set.contains(&name))).collect();
        let raw_count = row_list.iter().filter(|one| self.source[**one].kind == "entity").map(|one| self.source[*one].raw.clone()).collect::<BTreeSet<_>>().len();
        if seen_list.len() == 1 && raw_count > 1 {
            let found = &self.source[seen_list[0]];
            let written = if found.raw == s(&found.node, "name").to_lowercase() { s(&found.node, "name").to_string() } else { found.raw.clone() };
            let text = format!(
                "{} is taken as a column of {}: the statement names it of the table {written} elsewhere, and of no other table here",
                s(column, "name"),
                found.alias
            );
            self.warn(&text, column, "note", &[]);
            return Ok(seen_list[0]);
        }
        let unknown_list: Vec<SrcId> = row_list.iter().copied().filter(|one| self.source[*one].kind == "entity" && self.column_set_known(*one).is_none()).collect();
        if unknown_list.is_empty() {
            return Err(self.stop(&format!("no table of this SELECT has a column {}", s(column, "name")), column, "sql"));
        }
        self.guess_add(unknown_list[0], column);
        Ok(unknown_list[0])
    }

    // ---------- the tables of a SELECT
    pub(super) fn scope_build(&mut self, select: &Value) -> Step<ScopeId> {
        self.scope.push(Scope { select: select.clone(), ..Default::default() });
        let scope = self.scope.len() - 1;
        let first = self.source_new(&select["table"], None)?;
        self.scope_add(scope, first)?;
        for join in l(select, "joinList") {
            let kind = s(join, "kind");
            if kind == "right" || kind == "full" {
                return Err(self.stop(&format!("{} JOIN has no rule yet: start FROM the table kept whole and LEFT JOIN the other", kind.to_uppercase()), join, "convert"));
            }
            let source = self.source_new(&join["table"], Some(join.clone()))?;
            self.scope_add(scope, source)?;
        }
        let first = self.scope[scope].source_list[0];
        if !matches!(self.source[first].kind.as_str(), "entity" | "sub") {
            let text = format!(
                "{} holds metadata, not rows: a SELECT that reads FROM it has no rule (the metadata API has what it holds)",
                s(&self.source[first].node, "name")
            );
            return Err(self.stop(&text, &select["table"], "convert"));
        }
        for source in self.scope[scope].source_list.clone() {
            if self.source[source].kind == "meta-entity" {
                self.meta_entity_read(source)?;
            }
        }
        for source in self.scope[scope].source_list.clone() {
            if self.source[source].kind == "meta-label" {
                self.meta_label_read(scope, source)?;
            }
        }
        Ok(scope)
    }

    pub(super) fn source_new(&mut self, node: &Value, join: Option<Value>) -> Step<SrcId> {
        let mut source = Source::new(node.clone(), join);
        source.label = self.label_after(crate::node::n(node, "end"));
        let mut name = s(node, "name").to_lowercase();
        let is_no_lock = |table: &Value| l(table, "hintList").iter().any(|hint| matches!(hint.as_str(), Some("NOLOCK") | Some("READUNCOMMITTED")));
        source.is_no_lock = is_no_lock(node);
        let mut node = node.clone();
        if let Some(func) = o(&node, "func").cloned() {
            if s(&func, "name") != "string_split" {
                return Err(self.stop(&format!("APPLY of the function {} has no rule yet (of STRING_SPLIT it has)", s(&func, "name").to_uppercase()), &func, "convert"));
            }
            let count = l(&func, "argList").len();
            if count != 2 {
                return Err(self.stop(
                    "STRING_SPLIT takes a text and what its parts are separated by: with a third value (the place of each part) it has no rule yet",
                    &func,
                    if count == 3 { "convert" } else { "sql" },
                ));
            }
            source.kind = "split".into();
            source.column_list = Some(vec!["value".into()]);
            return Ok(self.source_push(source));
        }
        if let Some(pivot) = o(&node, "pivot").filter(|_| b(&node, "pivot")).cloned() {
            source.kind = "sub".into();
            source.column_list = Some(self.pivot_column_list(&pivot)?);
            source.pivot = Some(pivot);
            return Ok(self.source_push(source));
        }
        if let Some(select) = o(&node, "select").cloned() {
            match trivial_table(&select) {
                Some(table) => {
                    // ( SELECT t.* FROM t ): the table itself, under the name of the query
                    source.is_no_lock = is_no_lock(&table);
                    name = s(&table, "name").to_lowercase();
                    let mut changed = table;
                    changed["alias"] = json!(source.alias);
                    node = changed;
                }
                None => {
                    source.kind = "sub".into();
                    source.column_list = column_name_list(&select);
                    source.sub_select = Some(select);
                    return Ok(self.source_push(source));
                }
            }
        }
        if l(&node, "partList").len() == 1 {
            if let Some(index) = self.cte_get(&name) {
                let cte_node = self.cte_by_key[index].1.node.clone();
                source.kind = "sub".into();
                source.cte = Some(name.clone());
                source.sub_select = Some(cte_node["select"].clone());
                let declared: Vec<String> = l(&cte_node, "columnList").iter().map(|one| one.as_str().unwrap_or("").to_lowercase()).collect();
                source.column_list = if declared.is_empty() { column_name_list(&cte_node["select"]) } else { Some(declared) };
                return Ok(self.source_push(source));
            }
        }
        if VIEW_ENTITY.contains(&name.as_str()) {
            source.kind = "meta-entity".into();
        } else if VIEW_LABEL.contains(&name.as_str()) {
            source.kind = "meta-label".into();
        } else if VIEW_METADATA_OTHER.contains(&name.as_str()) {
            let text = format!(
                "{} is a view of the database holding metadata: the API has no such table, and reading it has no rule yet (EntityView and StringMap have). Read what it holds with the metadata API, by hand",
                s(&node, "name")
            );
            return Err(self.stop(&text, &node, "convert"));
        } else {
            source.kind = "entity".into();
            source.table = self.entity_name(&node);
            source.raw = name;
        }
        Ok(self.source_push(source))
    }

    /// a query in FROM that answers every column of its first table and only joins and tests is read as
    /// that table under the name of the query, its joins and tests said beside those of the statement
    pub(super) fn select_merge(&mut self, select: &Value) -> Step<Value> {
        let mut table_list = vec![&select["table"]];
        table_list.extend(l(select, "joinList").iter().map(|join| &join["table"]));
        let mut taken: BTreeSet<String> = table_list.iter().map(|one| so(one, "alias").filter(|alias| !alias.is_empty()).unwrap_or(s(one, "name")).to_lowercase()).collect();
        let mut where_list: Vec<Value> = Vec::new();
        let mut join_list: Vec<Value> = Vec::new();
        let mut table = select["table"].clone();
        let mut is_table_same = true;
        if let Some(found) = self.merged_of(&select["table"], &mut taken, &["inner", "left"]) {
            table = found.0;
            is_table_same = false;
            join_list.extend(found.1);
            where_list.extend(found.2);
        }
        for join in l(select, "joinList") {
            let found = if s(join, "kind") == "inner" { self.merged_of(&join["table"], &mut taken, &["inner"]) } else { None };
            match found {
                Some(found) => {
                    let mut changed = join.clone();
                    changed["table"] = found.0;
                    join_list.push(changed);
                    join_list.extend(found.1);
                    where_list.extend(found.2);
                }
                None => join_list.push(join.clone()),
            }
        }
        if is_table_same && join_list.len() == l(select, "joinList").len() && where_list.is_empty() {
            return Ok(select.clone());
        }
        if let Some(cond) = o(select, "where") {
            where_list.push(cond.clone());
        }
        let where_ = if where_list.is_empty() { Value::Null } else { and_of(&where_list, &json!({ "pos": where_list[0]["pos"], "end": where_list[where_list.len() - 1]["end"] })) };
        let mut out = select.clone();
        out["table"] = table;
        out["joinList"] = Value::Array(join_list);
        out["where"] = where_;
        Ok(out)
    }

    /// the table, the joins and the tests a query in FROM is read as (select_merge), None when it says more
    fn merged_of(&mut self, node: &Value, taken: &mut BTreeSet<String>, kind_list: &[&str]) -> Option<(Value, Vec<Value>, Vec<Value>)> {
        let inner = o(node, "select")?.clone();
        if b(node, "pivot") || trivial_table(&inner).is_some() {
            return None;
        }
        if b(&inner, "groupList") || b(&inner, "having") || b(&inner, "orderList") || b(&inner, "top") || b(&inner, "isDistinct") || o(&inner, "offset").is_some() {
            return None;
        }
        let base = inner["table"].clone();
        if o(&base, "select").is_some() || b(&base, "pivot") || (l(&base, "partList").len() == 1 && self.cte_get(&s(&base, "name").to_lowercase()).is_some()) {
            return None;
        }
        let base_key = so(&base, "alias").filter(|one| !one.is_empty()).unwrap_or(s(&base, "name")).to_lowercase();
        let star_list: Vec<&Value> = l(&inner, "itemList").iter().filter(|item| t(&item["expr"]) == "star").map(|item| &item["expr"]).collect();
        if star_list.len() != 1 || so(star_list[0], "table").unwrap_or("").to_lowercase() != base_key {
            return None;
        }
        // what it names besides: each a value of a row, called by a name
        let named_list: Vec<Value> = l(&inner, "itemList").iter().filter(|item| t(&item["expr"]) != "star").cloned().collect();
        let name_list: Vec<String> = named_list
            .iter()
            .map(|item| so(item, "alias").filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| if t(&item["expr"]) == "column" { s(&item["expr"], "name").to_string() } else { String::new() }).to_lowercase())
            .collect();
        let name_set: BTreeSet<&String> = name_list.iter().collect();
        let expr_list = Value::Array(named_list.iter().map(|item| item["expr"].clone()).collect());
        if name_list.iter().any(String::is_empty) || name_set.len() != name_list.len() || has_aggregate(&expr_list) {
            return None;
        }
        if l(&inner, "joinList").iter().any(|join| !kind_list.contains(&s(join, "kind"))) {
            return None;
        }
        let mut cond_list: Vec<Value> = l(&inner, "joinList").iter().map(|join| join["on"].clone()).filter(|one| !one.is_null()).collect();
        if let Some(cond) = o(&inner, "where") {
            cond_list.push(cond.clone());
        }
        // a column written without its table would be looked for among the tables of the statement, a query
        // inside a condition has tables of its own: either is left as the query it is
        let mut is_plain = false;
        walk(&json!([cond_list, expr_list]), &mut |one| {
            if matches!(t(one), "select" | "star") || (t(one) == "column" && !b(one, "table")) || (t(one) == "func" && b(one, "isOver")) {
                is_plain = true;
            }
        });
        if is_plain {
            return None;
        }
        let alias = s(node, "alias").to_string();
        let mut name_by_key: HashMap<String, String> = HashMap::new();
        name_by_key.insert(base_key, alias.clone());
        let mut join_list = Vec::new();
        for join in l(&inner, "joinList") {
            let join_table = &join["table"];
            let key = so(join_table, "alias").filter(|one| !one.is_empty()).unwrap_or(s(join_table, "name")).to_lowercase();
            let mut name = so(join_table, "alias").filter(|one| !one.is_empty()).map(str::to_string);
            let mut count = 1;
            while taken.contains(&name.clone().unwrap_or_else(|| s(join_table, "name").to_string()).to_lowercase()) {
                name = Some(format!("{alias}_{key}{}", if count > 1 { count.to_string() } else { String::new() }));
                count += 1;
            }
            let said = name.clone().unwrap_or_else(|| s(join_table, "name").to_string());
            taken.insert(said.to_lowercase());
            name_by_key.insert(key, said);
            let mut changed = join.clone();
            changed["table"]["alias"] = name.map(Value::from).unwrap_or(Value::Null);
            changed["table"]["isMerged"] = json!(true);
            join_list.push(changed);
        }
        let renamed = |cond: &Value| -> Value {
            let mut out = cond.clone();
            walk_mut(&mut out, &mut |one| {
                if t(one) == "column" {
                    let table = so(one, "table").unwrap_or("").to_string();
                    let found = name_by_key.get(&table.to_lowercase()).cloned();
                    one["table"] = match found {
                        Some(found) => json!(found),
                        None => one["table"].clone(),
                    };
                }
            });
            out
        };
        let join_list: Vec<Value> = join_list
            .into_iter()
            .map(|mut join| {
                if !join["on"].is_null() {
                    join["on"] = renamed(&join["on"]);
                }
                join
            })
            .collect();
        let said = [if join_list.is_empty() { "" } else { "its joins" }, if o(&inner, "where").is_some() { "its tests" } else { "" }].iter().filter(|one| !one.is_empty()).copied().collect::<Vec<_>>().join(" and ");
        let mut column_by_name = Map::new();
        for (name, item) in name_list.iter().zip(named_list.iter()) {
            column_by_name.insert(name.clone(), renamed(&item["expr"]));
        }
        let named = if name_list.is_empty() {
            String::new()
        } else {
            format!(
                "; {} {} read from the tables it joins",
                name_list.iter().map(|name| format!("{alias}.{name}")).collect::<Vec<_>>().join(", "),
                if name_list.len() == 1 { "is" } else { "are" }
            )
        };
        let text = format!(
            "the query in FROM called {alias} answers every column of {} and only filters its rows: it is read as the table {}, called {alias}, {} said beside those of the statement{named}",
            s(&base, "name"),
            s(&base, "name"),
            if said.is_empty() { "what it names" } else { &said }
        );
        self.warn(&text, node, "note", &[]);
        let mut table = base.clone();
        table["alias"] = json!(alias);
        table["columnByName"] = Value::Object(column_by_name);
        table["pos"] = node["pos"].clone();
        table["end"] = node["end"].clone();
        let where_list = conjunct_list(o(&inner, "where")).iter().map(renamed).collect();
        Some((table, join_list, where_list))
    }

    /// the columns a PIVOT answers: every column of its table it does not name (it groups by them), then one
    /// per value of its list
    pub(super) fn pivot_column_list(&mut self, pivot: &Value) -> Step<Vec<String>> {
        let table = pivot["table"].clone();
        let column_list: Option<Vec<String>> = if b(&table, "pivot") {
            Some(self.pivot_column_list(&table["pivot"])?)
        } else if let Some(select) = o(&table, "select") {
            column_name_list(select)
        } else if l(&table, "partList").len() == 1 && self.cte_get(&s(&table, "name").to_lowercase()).is_some() {
            let index = self.cte_get(&s(&table, "name").to_lowercase()).unwrap_or(0);
            let cte = self.cte_by_key[index].1.node.clone();
            let declared: Vec<String> = l(&cte, "columnList").iter().map(|one| one.as_str().unwrap_or("").to_lowercase()).collect();
            if declared.is_empty() { column_name_list(&cte["select"]) } else { Some(declared) }
        } else {
            None
        };
        let Some(column_list) = column_list else {
            return Err(self.stop(
                "PIVOT groups by every column of its table that it does not name: of a table, or of a query answering *, they are not known here. Write the PIVOT over a query in FROM that names its columns: ( SELECT a, b, c FROM t ) x PIVOT ( ... ) p",
                &table,
                "convert",
            ));
        };
        let agg = &pivot["agg"];
        if aggregate_method(s(agg, "name")).is_none() {
            let mut name_list: Vec<String> = super::AGGREGATE_NAME.iter().map(|one| one.to_uppercase()).collect();
            name_list.sort();
            return Err(self.stop(&format!("PIVOT takes an aggregate ({}), not {}", name_list.join(", "), s(agg, "name").to_uppercase()), agg, "sql"));
        }
        let (value_name, for_name) = (s(&pivot["valueColumn"], "name").to_lowercase(), s(&pivot["forColumn"], "name").to_lowercase());
        for (name, node) in [(&value_name, &pivot["valueColumn"]), (&for_name, &pivot["forColumn"])] {
            if !column_list.contains(name) {
                return Err(self.stop(&format!("the table of the PIVOT has no column {}", s(node, "name")), node, "sql"));
            }
        }
        let key_list: Vec<String> = column_list.iter().filter(|name| **name != value_name && **name != for_name).cloned().collect();
        let value_name_list: Vec<String> = l(pivot, "valueList").iter().map(|one| s(one, "name").to_lowercase()).collect();
        for value in l(pivot, "valueList") {
            let lower = s(value, "name").to_lowercase();
            if key_list.contains(&lower) || value_name_list.iter().filter(|one| **one == lower).count() > 1 {
                return Err(self.stop(&format!("the PIVOT answers two columns called {}", s(value, "name")), value, "sql"));
            }
        }
        Ok(key_list.into_iter().chain(value_name_list).collect())
    }

    /// the table of Dataverse a name of the database means: FilteredAccount and AccountBase are account
    pub(super) fn entity_name(&mut self, node: &Value) -> String {
        let name = s(node, "name").to_lowercase();
        let part_list: Vec<String> = l(node, "partList").iter().map(|one| one.as_str().unwrap_or("").to_string()).collect();
        let schema = if part_list.len() > 1 { part_list[part_list.len() - 2].to_lowercase() } else { String::new() };
        if !schema.is_empty() && schema != "dbo" {
            self.warn(&format!("{}: the schema {schema} is left out, the table is read as {name}", part_list.join(".")), node, "note", &[]);
        }
        if part_list.len() > 2 {
            self.warn(&format!("{} names a database: the program reads the one environment it is connected to", part_list.join(".")), node, "warning", &[]);
        }
        if self.lookup.is_known() && self.lookup.table(&name).is_some() {
            return name;
        }
        let count = name.chars().count();
        if name.starts_with("filtered") && count > "filtered".len() {
            let rest: String = name.chars().skip(8).collect();
            let text = format!(
                "{} is a filtered view of the database: the table {rest} is read, and the API applies the security of the account the program runs as",
                s(node, "name")
            );
            self.warn(&text, node, "note", &[]);
            return rest;
        }
        for suffix in ["extensionbase", "base"] {
            if name.ends_with(suffix) && count > suffix.len() + 2 {
                let rest: String = name.chars().take(count - suffix.len()).collect();
                let text = format!(
                    "{} is taken as a base table of the database: the table {rest} is read. If {name} is a table of its own, give it an alias and say so in the options",
                    s(node, "name")
                );
                self.warn(&text, node, "warning", &[TAG_NOT_CRITICAL]);
                return rest;
            }
        }
        name
    }

    /// the columns a table is known to have, None when they are not known
    pub(super) fn column_set_known(&self, source: SrcId) -> Option<BTreeSet<String>> {
        let one = &self.source[source];
        if one.kind == "sub" || one.kind == "split" {
            return one.column_list.as_ref().map(|list| list.iter().cloned().collect());
        }
        self.lookup.table(&one.table).and_then(|known| known.column_set)
    }

    pub(super) fn column_set_of(&self, source: SrcId) -> BTreeSet<String> {
        self.column_set_known(source).unwrap_or_default()
    }

    // ---------- the metadata views of the database, written away
    /// JOIN EntityView ev ON ev.Name = 'account': ev stands for the table account. Nothing is read
    fn meta_entity_read(&mut self, source: SrcId) -> Step<()> {
        let mut entity = String::new();
        let (key, alias, node) = (self.source[source].key.clone(), self.source[source].alias.clone(), self.source[source].node.clone());
        let on = self.source[source].join.as_ref().map(|join| join["on"].clone());
        for cond in conjunct_list(on.as_ref()) {
            let side_list: Vec<Value> = if t(&cond) == "compare" && s(&cond, "op") == "=" { vec![cond["left"].clone(), cond["right"].clone()] } else { Vec::new() };
            let column = side_list.iter().find(|one| t(one) == "column" && so(one, "table").unwrap_or("").to_lowercase() == key && matches!(s(one, "name").to_lowercase().as_str(), "name" | "logicalname"));
            let value = side_list.iter().find(|one| t(one) == "literal" && s(one, "kind") == "string");
            match (column, value) {
                (Some(_), Some(value)) => entity = s(value, "value").to_lowercase(),
                _ => {
                    let text = format!("{}: a join of EntityView has a rule only when it names a table ({alias}.Name = 'table')", self.snippet(&cond));
                    return Err(self.stop(&text, &cond, "convert"));
                }
            }
        }
        if entity.is_empty() {
            return Err(self.stop(&format!("the join of EntityView {alias} names no table ({alias}.Name = 'table'): it has no rule"), &node, "convert"));
        }
        self.source[source].meta = json!({ "entity": entity }).as_object().cloned().unwrap_or_default();
        self.warn(&format!("EntityView {alias} is left out: it only names the table {entity}, which the API knows without it"), &node, "note", &[]);
        Ok(())
    }

    /// JOIN StringMap sm ON t.col = sm.AttributeValue AND sm.AttributeName = 'col' AND ...ObjectTypeCode: sm.Value
    /// is the label of t.col, which the API answers with the row. Nothing is read
    fn meta_label_read(&mut self, scope: ScopeId, source: SrcId) -> Step<()> {
        let (mut target, mut attribute, mut entity, mut is_language): (Option<Value>, Option<String>, Option<String>, bool) = (None, None, None, false);
        let (key, alias, node) = (self.source[source].key.clone(), self.source[source].alias.clone(), self.source[source].node.clone());
        let on = self.source[source].join.as_ref().map(|join| join["on"].clone());
        for cond in conjunct_list(on.as_ref()) {
            let pair: Vec<Value> = if t(&cond) == "compare" && s(&cond, "op") == "=" { vec![cond["left"].clone(), cond["right"].clone()] } else { Vec::new() };
            let own_index = pair.iter().position(|one| t(one) == "column" && so(one, "table").unwrap_or("").to_lowercase() == key);
            let other = pair.iter().enumerate().find(|(index, _)| Some(*index) != own_index).map(|(_, one)| one.clone()).unwrap_or(Value::Null);
            let name = own_index.map(|index| s(&pair[index], "name").to_lowercase()).unwrap_or_default();
            let other_table = so(&other, "table").filter(|one| !one.is_empty()).map(str::to_lowercase);
            let other_source = other_table.as_ref().and_then(|table| self.scope[scope].get(table));
            if name == "attributevalue" && t(&other) == "column" {
                target = Some(other);
            } else if name == "attributename" && t(&other) == "literal" && s(&other, "kind") == "string" {
                attribute = Some(s(&other, "value").to_lowercase());
            } else if name == "objecttypecode" && t(&other) == "column" && other_source.is_some_and(|found| self.source[found].kind == "meta-entity") && s(&other, "name").to_lowercase() == "objecttypecode" {
                entity = other_source.and_then(|found| self.source[found].meta.get("entity")).map(|one| one.as_str().unwrap_or("").to_string());
            } else if name == "objecttypecode" && t(&other) == "literal" && s(&other, "kind") == "number" {
                entity = Some(String::new());
            } else if name == "langid" && matches!(t(&other), "literal" | "param") {
                is_language = true;
            } else {
                let text = format!(
                    "{}: a join of StringMap has a rule only as the label of a column (column = {alias}.AttributeValue, {alias}.AttributeName = 'column', ObjectTypeCode of its table)",
                    self.snippet(&cond)
                );
                return Err(self.stop(&text, &cond, "convert"));
            }
        }
        let (Some(target), Some(attribute)) = (target, attribute) else {
            let text = format!(
                "the join of StringMap {alias} does not say which column it labels (column = {alias}.AttributeValue and {alias}.AttributeName = 'column'): it has no rule"
            );
            return Err(self.stop(&text, &node, "convert"));
        };
        let entity = entity.unwrap_or_default();
        let owner = self.source_of(scope, &target)?;
        let target_name = s(&target, "name").to_lowercase();
        let is_inner = self.source[source].join_kind() == "inner";
        if self.source[owner].kind == "sub" && self.source[owner].pivot.is_none() && !self.source[owner].column_by_name.contains_key(&target_name) {
            // a column of another SELECT: that SELECT answers its label with it, when it passes on a column of a table (label_pass)
            let owner_alias = self.source[owner].alias.clone();
            if self.source[owner].column_list.as_ref().is_some_and(|list| !list.contains(&target_name)) {
                return Err(self.stop(&format!("{owner_alias} has no column {}", s(&target, "name")), &target, "sql"));
            }
            let want = json!({ "attribute": attribute, "entity": entity, "node": target });
            match self.source[owner].label_need.iter_mut().find(|(name, _)| *name == target_name) {
                Some(found) => found.1 = want,
                None => self.source[owner].label_need.push((target_name.clone(), want)),
            }
            self.source[source].meta = json!({ "target": self.source[owner].key, "column": target_name }).as_object().cloned().unwrap_or_default();
            if is_inner {
                let col = col_node(&self.source[owner], &target_name, false, &target);
                self.scope[scope].extra_list.push(obj(vec![("type", json!("null")), ("expr", col), ("isNot", json!(true)), ("pos", target["pos"].clone()), ("end", target["end"].clone())]));
            }
            let text = format!("StringMap {alias} is left out: {alias}.Value is the label of {owner_alias}.{target_name}, which {owner_alias} answers with the column it passes on");
            self.warn(&text, &node, "note", &[]);
            return Ok(());
        }
        let (owner_kind, owner_table, owner_alias) = (self.source[owner].kind.clone(), self.source[owner].table.clone(), self.source[owner].alias.clone());
        if owner_kind != "entity" {
            let text = format!("StringMap {alias} labels {}, which is not a column of a table read from Dataverse: the label of a computed value has no rule", self.snippet(&target));
            return Err(self.stop(&text, &target, "convert"));
        }
        if target_name != attribute {
            let text = format!("StringMap {alias} joins the values of {} with the labels of the column {attribute}: the labels of another column have no rule", self.snippet(&target));
            return Err(self.stop(&text, &target, "convert"));
        }
        if !entity.is_empty() && entity != owner_table {
            let text = format!(
                "StringMap {alias} takes its labels from the table {entity}, and {} is a column of {owner_table}: the labels of another table have no rule",
                self.snippet(&target)
            );
            return Err(self.stop(&text, &target, "convert"));
        }
        self.source[source].meta = json!({ "target": self.source[owner].key, "column": attribute }).as_object().cloned().unwrap_or_default();
        if is_inner {
            // an inner join keeps the rows that have a label: those whose column is not empty
            let col = col_node(&self.source[owner], &attribute, false, &target);
            self.scope[scope].extra_list.push(obj(vec![("type", json!("null")), ("expr", col), ("isNot", json!(true)), ("pos", target["pos"].clone()), ("end", target["end"].clone())]));
        }
        let more = if is_language {
            ""
        } else {
            ". The original joined the labels of every language (it tests no LangId): where two languages are installed its rows doubled; the program reads one label, in the language of the account it runs as"
        };
        self.warn(&format!("StringMap {alias} is left out: {alias}.Value is the label of {owner_alias}.{attribute}, which the API answers with the row{more}"), &node, "note", &[]);
        Ok(())
    }

    pub(super) fn guess_add(&mut self, source: SrcId, column: &Value) {
        let index = match self.guess_list.iter().position(|one| one.source == source) {
            Some(index) => index,
            None => {
                self.guess_list.push(Guess { source, node_list: Vec::new(), name_list: Vec::new() });
                self.guess_list.len() - 1
            }
        };
        let name = s(column, "name").to_lowercase();
        if !self.guess_list[index].node_list.iter().any(|one| s(one, "name").to_lowercase() == name) {
            let node = self.place_override.clone().unwrap_or_else(|| column.clone());
            self.guess_list[index].node_list.push(node);
            self.guess_list[index].name_list.push(s(column, "name").to_string());
        }
    }

    /// the columns written without their table, taken as columns of the first table whose columns are not
    /// known: said once per table
    pub(super) fn guess_flush(&mut self) {
        for entry in std::mem::take(&mut self.guess_list) {
            let alias = self.source[entry.source].alias.clone();
            let (name_list, node) = (&entry.name_list, &entry.node_list[0]);
            let text = if name_list.len() == 1 {
                format!("{} is taken as a column of {alias}: write it as table.{} when it is of another table", name_list[0], name_list[0])
            } else {
                format!(
                    "{} columns written without their table are taken as columns of {alias} ({}{}): write one as table.column when it is of another table",
                    name_list.len(),
                    name_list.iter().take(6).cloned().collect::<Vec<_>>().join(", "),
                    if name_list.len() > 6 { " ..." } else { "" }
                )
            };
            let (pos, end) = super::place_of_node(node);
            self.problem.add("warning", &text, pos, (end - pos).max(1), "", &[]);
        }
    }
}

/// the names of the columns a SELECT answers, None when it answers every column of a table
pub fn column_name_list(select: &Value) -> Option<Vec<String>> {
    let mut out = Vec::new();
    for item in l(select, "itemList") {
        let expr = &item["expr"];
        if t(expr) == "star" {
            return None;
        }
        let name = so(item, "alias").filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| if t(expr) == "column" { s(expr, "name").to_string() } else { String::new() });
        if !name.is_empty() {
            out.push(name.to_lowercase());
        }
    }
    Some(out)
}
