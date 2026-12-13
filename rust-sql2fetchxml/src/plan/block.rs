//! One SELECT as steps (python's Planner.block, block_end), the SELECT list and ORDER BY, the columns a
//! query in FROM answering * stands for, the label a SELECT around asks of one, and the names of things.

use std::collections::{BTreeSet, HashMap, HashSet};

use serde_json::{Value, json};

use super::{
    BlockResult, LABEL_SUFFIX, Lineage, Planner, ReadId, ScopeId, SrcId, Step, StepId, col_node, conjunct_list, fold_source, has_aggregate, identifier_of, is_word_taken,
    key_pair_of, mark_list_of, refs_of, walk,
};
use crate::node::{b, l, o, obj, s, so, t, words};
use crate::translate::{Fail, TAG_NOT_CRITICAL};

/// what the SELECT around a query in FROM wants of it beyond what it names: the columns its * stands for
/// (None: a * has no rule here), the columns whose label is asked for too
#[derive(Clone, Debug, Default)]
pub struct Ask {
    pub column_list: Option<Vec<String>>,
    pub label_by_name: Vec<(String, Value)>,
}

impl<'a> Planner<'a> {
    /// one SELECT as steps, the last of which answers its rows (python's docstring says the order)
    pub(super) fn block(&mut self, select: &Value, hint: &str, lane: i64, ask: Option<&Ask>) -> Step<BlockResult> {
        let select = self.select_merge(select)?;
        let scope = self.scope_build(&select)?;
        self.star_use_set(scope, &select, ask);
        let first = self.scope[scope].source_list[0];
        if self.source[first].kind == "sub" && self.row_list(scope).len() == 1 {
            // the only table of the SELECT: its columns keep their own names
            self.source[first].prefix = String::new();
        }
        let mut where_list = Vec::new();
        for cond in conjunct_list(select.get("where")) {
            where_list.push(self.resolve(Some(scope), &cond, false, false)?);
        }
        where_list.extend(self.scope[scope].extra_list.clone());
        where_list.extend(self.on_where_list(scope)?);
        let mut main: Option<ReadId> = None;
        let (mut current, first_result) = if self.source[first].kind == "entity" {
            let read = self.read_new(first);
            main = Some(read);
            self.link_fold(scope, read)?;
            let mut kept = Vec::new();
            for cond in where_list {
                if !self.where_fold(scope, read, &cond) {
                    kept.push(cond);
                }
            }
            where_list = kept;
            (self.read_step(read, lane), None)
        } else {
            let first_result = self.sub_plan(first, lane)?;
            let mut current = first_result.step;
            if self.row_list(scope).len() > 1 {
                let alias = self.source[first].alias.clone();
                let key = self.source[first].key.clone();
                let var = self.var_new(&key);
                let node = self.source[first].node.clone();
                let prefix = self.source[first].prefix.clone();
                current = self.step("prefix", &format!("Name the columns of {alias}"), &format!("{alias}.column, to tell them from the columns joined"), &var, &[current], lane, &node, json!({ "prefix": prefix }));
            }
            (current, Some(first_result))
        };
        let mut there: BTreeSet<String> = match main {
            Some(read) => self.read_list[read].source_list.iter().map(|one| self.source[*one].key.clone()).collect(),
            None => [self.source[first].key.clone()].into_iter().collect(),
        };
        // the tests of WHERE that name only what is read so far come before the joins: fewer rows are joined
        let early_list: Vec<Value> = where_list.iter().filter(|cond| refs_of(cond).is_subset(&there)).cloned().collect();
        let mut late_list: Vec<Value> = where_list.iter().filter(|cond| !refs_of(cond).is_subset(&there)).cloned().collect();
        if !early_list.is_empty() {
            current = self.filter_step(scope, &early_list, current, lane, &select, "Keep the rows of WHERE")?;
        }
        let share_by_key = self.share_by_key(scope)?;
        for source in self.scope[scope].source_list[1..].to_vec() {
            let (kind, key) = (self.source[source].kind.clone(), self.source[source].key.clone());
            if (kind == "entity" || kind == "sub") && !there.contains(&key) {
                // a test of WHERE on a table inner joined and read on its own is said by its read
                let is_inner_entity = kind == "entity" && self.source[source].join_kind() == "inner";
                let own_index: Vec<usize> = late_list.iter().enumerate().filter(|(_, cond)| is_inner_entity && fold_source(cond).as_deref() == Some(key.as_str())).map(|(index, _)| index).collect();
                let own_list: Vec<Value> = own_index.iter().map(|index| late_list[*index].clone()).collect();
                late_list = late_list.into_iter().enumerate().filter(|(index, _)| !own_index.contains(index)).map(|(_, cond)| cond).collect();
                // what it cannot say exactly of that table alone, it may narrow (the filter after the join tests exactly)
                let only: BTreeSet<String> = [key.clone()].into_iter().collect();
                let narrow_list: Vec<Value> = late_list.iter().filter(|cond| is_inner_entity && refs_of(cond) == only).cloned().collect();
                // narrowed for itself, a table is read for itself
                let share = if narrow_list.is_empty() { share_by_key.get(&key).copied() } else { None };
                current = self.join_step(scope, source, current, &there, lane, &own_list, &narrow_list, share)?;
                there.insert(key);
            } else if kind == "split" && !there.contains(&key) {
                current = self.split_step(scope, source, current, &there, lane)?;
                there.insert(key);
            }
        }
        if !late_list.is_empty() {
            current = self.filter_step(scope, &late_list, current, lane, &select, "Keep the rows of WHERE")?;
        }
        self.block_end(scope, &select, hint, current, lane, first, first_result.as_ref(), ask)
    }

    /// the tests an inner join makes, in its ON, of the tables before it and not of its own: a test of WHERE
    fn on_where_list(&mut self, scope: ScopeId) -> Step<Vec<Value>> {
        let mut out = Vec::new();
        for source in self.scope[scope].source_list[1..].to_vec() {
            let kind = self.source[source].kind.clone();
            if (kind != "entity" && kind != "sub") || self.source[source].join_kind() != "inner" {
                continue;
            }
            let mut kept = Vec::new();
            for cond in self.source[source].on_list.clone() {
                let resolved = match self.resolve(Some(scope), &cond, false, false) {
                    Ok(resolved) => resolved,
                    Err(Fail::Stop) => {
                        // what is wrong is said once, however often it is read: the join itself is planned later
                        kept.push(cond);
                        continue;
                    }
                    Err(error) => return Err(error),
                };
                let reference = refs_of(&resolved);
                if !reference.is_empty() && !reference.contains(&self.source[source].key) && key_pair_of(&resolved, &self.source[source]).is_none() {
                    out.push(resolved);
                } else {
                    kept.push(cond);
                }
            }
            self.source[source].on_list = kept;
        }
        Ok(out)
    }

    /// the column of a read a column of the rows comes from unchanged: of the first table only
    fn lineage_of(&self, first: SrcId, first_result: Option<&BlockResult>, expr: &Value) -> Option<Lineage> {
        if t(expr) != "col" || b(expr, "isLabel") || s(expr, "alias") != self.source[first].key {
            return None;
        }
        if self.source[first].kind == "entity" {
            return self.source[first].read.map(|read| Lineage { read, attribute: s(expr, "name").to_string() });
        }
        first_result.and_then(|result| result.lineage.get(s(expr, "name")).cloned())
    }

    /// GROUP BY and the SELECT list, DISTINCT, ORDER BY, TOP
    #[allow(clippy::too_many_arguments)]
    fn block_end(&mut self, scope: ScopeId, select: &Value, hint: &str, mut current: StepId, lane: i64, first: SrcId, first_result: Option<&BlockResult>, ask: Option<&Ask>) -> Step<BlockResult> {
        let is_aggregate = b(select, "groupList") || b(select, "having") || l(select, "itemList").iter().any(|item| has_aggregate(&item["expr"]));
        let saved = self.window_list.replace(Vec::new());
        let listed = (|| -> Step<(Vec<Value>, Vec<Value>)> {
            let written = self.star_written(scope, select, ask)?;
            let mut item_list = self.item_list(scope, &written, is_aggregate)?;
            let order_list = self.order_list(scope, select, &mut item_list, is_aggregate)?;
            Ok((item_list, order_list))
        })();
        let window_list = std::mem::replace(&mut self.window_list, saved).unwrap_or_default();
        let (mut item_list, order_list) = listed?;
        self.label_pass(scope, &mut item_list, is_aggregate, ask)?;
        for item in &item_list {
            self.use_(scope, &item["expr"]);
        }
        let expr_list = Value::Array(item_list.iter().map(|item| item["expr"].clone()).collect());
        if is_aggregate {
            let found = mark_list_of(&expr_list);
            if let Some(first_mark) = found.first() {
                return Err(self.stop("a query inside a condition of a SELECT with GROUP BY or aggregates has no rule yet", first_mark, "convert"));
            }
        }
        current = self.mark_plan(&expr_list, current, lane)?;
        if !window_list.is_empty() {
            current = self.window_step(scope, &window_list, current, lane);
        }
        let mut lineage: HashMap<String, Lineage> = HashMap::new();
        if is_aggregate {
            let mut key_list = Vec::new();
            for expr in l(select, "groupList") {
                key_list.push(self.resolve(Some(scope), expr, false, false)?);
            }
            let having = match o(select, "having") {
                Some(having) => Some(self.resolve(Some(scope), &having["cond"], true, false)?),
                None => None,
            };
            for expr in key_list.iter().chain(having.iter()) {
                self.use_(scope, expr);
            }
            let key_set: HashSet<String> = key_list.iter().filter(|one| t(one) == "col").map(|one| s(one, "key").to_string()).collect();
            for item in &item_list {
                if t(&item["expr"]) == "col" && key_set.contains(s(&item["expr"], "key")) {
                    if let Some(found) = self.lineage_of(first, first_result, &item["expr"]) {
                        lineage.insert(s(item, "name").to_lowercase(), found);
                    }
                }
            }
            let text = if key_list.is_empty() { "one row of all rows".to_string() } else { format!("one row per {}", l(select, "groupList").iter().map(|expr| self.snippet(expr)).collect::<Vec<_>>().join(", ")) };
            let title = if hint != "result" { format!("Group into {hint}") } else { "Group".to_string() };
            let var = self.var_new(hint);
            current = self.step("group", &title, &text, &var, &[current], lane, select, json!({ "keyList": key_list, "having": having, "itemList": item_list }));
        } else {
            // a read narrowed by keys loses whole partitions only when the key is what every window is
            // partitioned by: the numbers of the rows left are then what they were
            let whole_set: Option<HashSet<String>> = if window_list.is_empty() {
                None
            } else {
                let set_list: Vec<HashSet<String>> = window_list.iter().map(|window| l(window, "partitionList").iter().filter(|one| t(one) == "col").map(|one| s(one, "key").to_string()).collect()).collect();
                let mut whole = set_list[0].clone();
                for one in &set_list[1..] {
                    whole = whole.intersection(one).cloned().collect();
                }
                Some(whole)
            };
            for item in &item_list {
                if t(&item["expr"]) == "col" && whole_set.as_ref().is_none_or(|whole| whole.contains(s(&item["expr"], "key"))) {
                    if let Some(found) = self.lineage_of(first, first_result, &item["expr"]) {
                        lineage.insert(s(item, "name").to_lowercase(), found);
                    }
                }
            }
            let count = item_list.iter().filter(|one| !b(one, "isHidden")).count();
            let title = if hint != "result" { format!("Compute the columns of {hint}") } else { "Compute the columns".to_string() };
            let var = self.var_new(hint);
            current = self.step("select", &title, &format!("{count} column{}", if count == 1 { "" } else { "s" }), &var, &[current], lane, select, json!({ "itemList": item_list }));
        }
        if b(select, "isDistinct") {
            let var = self.var_new(&format!("{hint}Distinct"));
            let column_list: Vec<Value> = item_list.iter().filter(|one| !b(one, "isHidden")).map(|one| one["name"].clone()).collect();
            current = self.step("distinct", "Keep distinct rows", "DISTINCT", &var, &[current], lane, select, json!({ "columnList": column_list }));
        }
        if !order_list.is_empty() {
            let var = self.var_new(&format!("{hint}Sorted"));
            let text = format!("ORDER BY {}", order_list.iter().map(|one| s(one, "sqlText").to_string()).collect::<Vec<_>>().join(", "));
            let key_list: Vec<Value> = order_list.iter().map(|one| json!({ "column": one["column"], "isDesc": one["isDesc"] })).collect();
            current = self.step("order", "Sort", &text, &var, &[current], lane, select, json!({ "keyList": key_list }));
        }
        if let Some(offset) = o(select, "offset") {
            return Err(self.stop("OFFSET ... FETCH has no rule yet: write TOP, or page the rows by hand", offset, "convert"));
        }
        if let Some(top) = o(select, "top").filter(|_| b(select, "top")) {
            let count = self.resolve(Some(scope), top, false, false)?;
            let snippet = self.snippet(top);
            let text = format!("TOP {}", snippet.chars().skip(3).collect::<String>().trim());
            let var = self.var_new(&format!("{hint}Top"));
            current = self.step("top", "Keep the first rows", text.trim(), &var, &[current], lane, select, json!({ "count": count }));
            // the first rows of all rows are not the first rows of some: no read of it may be narrowed by keys
            lineage = HashMap::new();
        }
        let column_list: Vec<Value> = item_list.iter().filter(|one| !b(one, "isHidden")).map(|one| json!({ "name": one["name"], "label": one["label"] })).collect();
        let label_set: HashSet<String> = ask.map(|ask| ask.label_by_name.iter().map(|(name, _)| name.clone()).collect()).unwrap_or_default();
        let var = s(&self.step_list[current], "var").to_string();
        Ok(BlockResult { step: current, var, column_list, lineage, label_set })
    }

    // ---------- a query in FROM answering *, the label of a column of another SELECT
    /// of each query in FROM that answers * ( SELECT c.*, ... ): the columns this SELECT names of it, which
    /// are what its * stands for. When this SELECT answers the * of that query in turn, what is asked of
    /// this one is asked of it too
    fn star_use_set(&mut self, scope: ScopeId, select: &Value, ask: Option<&Ask>) {
        for source in self.scope[scope].source_list.clone() {
            let one = &self.source[source];
            if one.kind != "sub" || one.column_list.is_some() || one.cte.is_some() || one.pivot.is_some() {
                continue;
            }
            let is_only = self.row_list(scope).iter().filter(|each| !self.source[**each].is_merged).count() == 1;
            let part_list = json!([
                l(select, "itemList").iter().map(|item| item["expr"].clone()).collect::<Vec<_>>(),
                l(select, "joinList").iter().map(|join| join["on"].clone()).collect::<Vec<_>>(),
                l(select, "joinList").iter().map(|join| join["table"].get("func").cloned().unwrap_or(Value::Null)).collect::<Vec<_>>(),
                select["where"],
                select["groupList"],
                select["having"],
                l(select, "orderList").iter().map(|order| order["expr"].clone()).collect::<Vec<_>>(),
            ]);
            let key = one.key.clone();
            let alias = one.alias.clone();
            let found: Vec<Value> = super::column_node_list(&part_list).into_iter().filter(|node| so(node, "table").unwrap_or("").to_lowercase() == key || (is_only && !b(node, "table"))).collect();
            let mut name_list: Vec<String> = found.iter().map(|node| s(node, "name").to_lowercase()).collect();
            let is_passed = l(select, "itemList").iter().any(|item| t(&item["expr"]) == "star" && so(&item["expr"], "table").filter(|one| !one.is_empty()).unwrap_or(&alias).to_lowercase() == key);
            if is_passed {
                if let Some(column_list) = ask.and_then(|ask| ask.column_list.as_ref()) {
                    name_list.extend(column_list.iter().cloned());
                }
            }
            let mut seen = HashSet::new();
            name_list.retain(|name| seen.insert(name.clone()));
            self.source[source].star_use = Some(name_list);
        }
    }

    /// the SELECT with its * written out: t.* is the columns of t the SELECT around this one names of it
    /// and this one does not name itself
    fn star_written(&mut self, scope: ScopeId, select: &Value, ask: Option<&Ask>) -> Step<Value> {
        let star_list: Vec<Value> = l(select, "itemList").iter().filter(|item| t(&item["expr"]) == "star").map(|item| item["expr"].clone()).collect();
        if star_list.is_empty() {
            return Ok(select.clone());
        }
        let Some(ask_list) = ask.and_then(|ask| ask.column_list.clone()) else {
            return Err(self.stop(
                "* stands only in a query in FROM (its columns are those the SELECT around it names) and in COUNT(*): name the columns, since the program writes fixed columns",
                &star_list[0],
                "convert",
            ));
        };
        if star_list.len() > 1 {
            return Err(self.stop(
                "a SELECT answering the * of several tables has no rule: which table a column is of is not known here. Name the columns of all but one",
                &star_list[1],
                "convert",
            ));
        }
        let star = star_list[0].clone();
        let source = if let Some(table) = so(&star, "table").filter(|one| !one.is_empty()) {
            let lower = table.to_lowercase();
            let found = self.scope[scope].get(&lower).or_else(|| self.scope[scope].source_list.iter().copied().find(|one| self.source[*one].kind == "entity" && self.source[*one].table == lower));
            match found {
                Some(found) => found,
                None => return Err(self.stop(&format!("no table of this SELECT is called {table}"), &star, "sql")),
            }
        } else {
            let row_list: Vec<SrcId> = self.row_list(scope).into_iter().filter(|one| !self.source[*one].is_merged).collect();
            if row_list.len() != 1 {
                return Err(self.stop("* of several tables has no rule: which table a column is of is not known here. Say which, as t.*", &star, "convert"));
            }
            row_list[0]
        };
        let named: HashSet<String> = l(select, "itemList")
            .iter()
            .filter(|item| t(&item["expr"]) != "star")
            .map(|item| so(item, "alias").filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| if t(&item["expr"]) == "column" { s(&item["expr"], "name").to_string() } else { String::new() }).to_lowercase())
            .collect();
        let known = if self.source[source].kind != "entity" { self.column_set_known(source) } else { None };
        let name_list: Vec<String> = ask_list.into_iter().filter(|name| !named.contains(name) && known.as_ref().is_none_or(|known| known.contains(name))).collect();
        let alias = self.source[source].alias.clone();
        let mut out = Vec::new();
        for item in l(select, "itemList") {
            if t(&item["expr"]) != "star" {
                out.push(item.clone());
                continue;
            }
            for name in &name_list {
                out.push(obj(vec![
                    ("expr", obj(vec![("type", json!("column")), ("table", json!(alias)), ("name", json!(name)), ("pos", star["pos"].clone()), ("end", star["end"].clone())])),
                    ("alias", Value::Null),
                    ("pos", item["pos"].clone()),
                    ("end", item["end"].clone()),
                ]));
            }
        }
        if out.is_empty() {
            let text = format!("{}: the SELECT around this query names no column of it", self.snippet(&star));
            return Err(self.stop(&text, &star, "sql"));
        }
        let mut written = select.clone();
        written["itemList"] = Value::Array(out);
        Ok(written)
    }

    /// the label of a column this SELECT answers, asked for by the SELECT around it (a StringMap joined there
    /// to a column of this one): answered with the rows, as the column name@label
    fn label_pass(&mut self, scope: ScopeId, item_list: &mut Vec<Value>, is_aggregate: bool, ask: Option<&Ask>) -> Step<()> {
        let want_list = ask.map(|ask| ask.label_by_name.clone()).unwrap_or_default();
        for (name, want) in want_list {
            let item = item_list.iter().find(|one| s(one, "name").to_lowercase() == name && !b(one, "isHidden")).cloned();
            let expr = item.as_ref().map(|item| item["expr"].clone());
            let source = expr.as_ref().filter(|expr| t(expr) == "col" && !b(expr, "isLabel")).and_then(|expr| self.scope[scope].get(s(expr, "alias")));
            let node = want["node"].clone();
            let Some(source) = source.filter(|source| !is_aggregate && self.source[*source].kind == "entity") else {
                let text = format!(
                    "a StringMap labels {}, which is not a column of a table read from Dataverse where it comes from: the label of a computed value has no rule",
                    self.snippet(&node)
                );
                return Err(self.stop(&text, &node, "convert"));
            };
            let (expr, item) = (expr.unwrap_or(Value::Null), item.unwrap_or(Value::Null));
            let table = self.source[source].table.clone();
            if s(&expr, "name") != s(&want, "attribute") {
                let text = format!(
                    "a StringMap joins the values of {} (the column {} of {table}) with the labels of the column {}: the labels of another column have no rule",
                    self.snippet(&node),
                    s(&expr, "name"),
                    s(&want, "attribute")
                );
                return Err(self.stop(&text, &node, "convert"));
            }
            if !s(&want, "entity").is_empty() && s(&want, "entity") != table {
                let text = format!(
                    "a StringMap takes its labels from the table {}, and {} is a column of {table}: the labels of another table have no rule",
                    s(&want, "entity"),
                    self.snippet(&node)
                );
                return Err(self.stop(&text, &node, "convert"));
            }
            item_list.push(obj(vec![
                ("name", json!(format!("{}{LABEL_SUFFIX}", s(&item, "name")))),
                ("label", json!("")),
                ("expr", col_node(&self.source[source], s(&expr, "name"), true, &expr)),
                ("sqlText", item["sqlText"].clone()),
                ("isHidden", json!(true)),
                ("isLabelPassed", json!(true)),
                ("pos", item["pos"].clone()),
                ("end", item["end"].clone()),
                ("source", json!({ "alias": null })),
            ]));
        }
        Ok(())
    }

    /// column_seen, of one SELECT and the queries in its FROM
    pub(super) fn column_seen_collect(&mut self, select: &Value) {
        let mut table_by_alias: HashMap<String, String> = HashMap::new();
        let mut table_list = vec![select["table"].clone()];
        table_list.extend(l(select, "joinList").iter().map(|join| join["table"].clone()));
        for table in table_list {
            let key = so(&table, "alias").filter(|one| !one.is_empty()).unwrap_or(s(&table, "name")).to_lowercase();
            let mut table = table;
            while b(&table, "pivot") {
                table = table["pivot"]["table"].clone();
            }
            if let Some(inner) = o(&table, "select").cloned() {
                self.column_seen_collect(&inner);
                // ( SELECT t.* FROM t ... ) x: the columns of x are those of t
                let inner_table = &inner["table"];
                let inner_name = s(inner_table, "name").to_lowercase();
                let inner_alias = so(inner_table, "alias").unwrap_or("").to_lowercase();
                let is_star = l(&inner, "itemList").iter().any(|item| {
                    t(&item["expr"]) == "star" && {
                        let named = so(&item["expr"], "table").filter(|one| !one.is_empty()).unwrap_or(s(inner_table, "name")).to_lowercase();
                        named == inner_name || named == inner_alias
                    }
                });
                if is_star && o(inner_table, "select").is_none() && !b(inner_table, "pivot") {
                    table_by_alias.insert(key, inner_name);
                }
            } else if !b(&table, "func") && !(l(&table, "partList").len() == 1 && self.cte_get(&s(&table, "name").to_lowercase()).is_some()) {
                table_by_alias.insert(key, s(&table, "name").to_lowercase());
            }
        }
        let part_list = json!([
            l(select, "itemList").iter().map(|item| item["expr"].clone()).collect::<Vec<_>>(),
            l(select, "joinList").iter().map(|join| join["on"].clone()).collect::<Vec<_>>(),
            select["where"],
            select["groupList"],
            select["having"],
            l(select, "orderList").iter().map(|order| order["expr"].clone()).collect::<Vec<_>>(),
        ]);
        let mut seen: Vec<(String, String)> = Vec::new();
        walk(&part_list, &mut |node| {
            if t(node) == "column" {
                if let Some(table) = so(node, "table").filter(|one| !one.is_empty()) {
                    if let Some(found) = table_by_alias.get(&table.to_lowercase()) {
                        seen.push((found.clone(), s(node, "name").to_lowercase()));
                    }
                }
            }
        });
        for (table, name) in seen {
            self.column_seen.entry(table).or_default().insert(name);
        }
    }

    // ---------- the SELECT list, ORDER BY
    fn item_list(&mut self, scope: ScopeId, select: &Value, is_aggregate: bool) -> Step<Vec<Value>> {
        let mut out = Vec::new();
        let mut taken: HashSet<String> = HashSet::new();
        for (index, item) in l(select, "itemList").iter().enumerate() {
            let expr = self.resolve(Some(scope), &item["expr"], is_aggregate, false)?;
            let mut name = so(item, "alias").filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| if t(&item["expr"]) == "column" { s(&item["expr"], "name").to_string() } else { String::new() });
            if name.is_empty() {
                name = format!("column{}", index + 1);
                let text = format!("{} has no name: the column is called {name}. Name it with AS", self.snippet(&item["expr"]));
                self.warn(&text, &item["expr"], "warning", &[TAG_NOT_CRITICAL]);
            }
            if taken.contains(&name.to_lowercase()) {
                let mut count = 2;
                while taken.contains(&format!("{name}_{count}").to_lowercase()) {
                    count += 1;
                }
                self.warn(&format!("two columns are called {name}: the later one is called {name}_{count}"), &item["expr"], "warning", &[TAG_NOT_CRITICAL]);
                name = format!("{name}_{count}");
            }
            taken.insert(name.to_lowercase());
            let label = self.label_after(crate::node::n(item, "end"));
            let sql_text = self.sql_slice(crate::node::n(&item["expr"], "pos"), crate::node::n(&item["expr"], "end"));
            out.push(obj(vec![
                ("name", json!(name)),
                ("label", json!(label)),
                ("expr", expr),
                ("sqlText", json!(sql_text)),
                ("isHidden", json!(false)),
                ("pos", item["pos"].clone()),
                ("end", item["end"].clone()),
                ("source", item.clone()),
            ]));
        }
        Ok(out)
    }

    /// what ORDER BY sorts by, each a column of the rows the SELECT list answers: one it names (by its
    /// name, its place, or the same expression), else a column added for the sort alone
    fn order_list(&mut self, scope: ScopeId, select: &Value, item_list: &mut Vec<Value>, is_aggregate: bool) -> Step<Vec<Value>> {
        let mut out = Vec::new();
        for order in l(select, "orderList") {
            let expr = &order["expr"];
            let mut found: Option<usize> = None;
            if t(expr) == "literal" && s(expr, "kind") == "number" {
                let index: usize = if crate::node::is_digit(s(expr, "value")) { s(expr, "value").parse().unwrap_or(0) } else { 0 };
                if !(index > 0 && index <= l(select, "itemList").len()) {
                    return Err(self.stop(&format!("ORDER BY {} names no column of the SELECT list", s(expr, "value")), expr, "sql"));
                }
                found = Some(index - 1);
            } else if t(expr) == "column" && !b(expr, "table") {
                let name = s(expr, "name").to_lowercase();
                found = item_list.iter().position(|one| !b(one, "isHidden") && b(&one["source"], "alias") && s(one, "name").to_lowercase() == name);
            }
            if found.is_none() {
                let text = words(&self.sql_slice(crate::node::n(expr, "pos"), crate::node::n(expr, "end"))).to_lowercase();
                found = item_list.iter().position(|one| !b(one, "isHidden") && words(s(one, "sqlText")).to_lowercase() == text);
            }
            let found = match found {
                Some(found) => found,
                None => {
                    if b(select, "isDistinct") {
                        let text = format!("{}: with DISTINCT, ORDER BY names a column of the SELECT list", self.snippet(expr));
                        return Err(self.stop(&text, expr, "sql"));
                    }
                    let resolved = self.resolve(Some(scope), expr, is_aggregate, false)?;
                    let sql_text = self.sql_slice(crate::node::n(expr, "pos"), crate::node::n(expr, "end"));
                    item_list.push(obj(vec![
                        ("name", json!(format!("#order{}", out.len() + 1))),
                        ("label", json!("")),
                        ("expr", resolved),
                        ("sqlText", json!(sql_text)),
                        ("isHidden", json!(true)),
                        ("pos", expr["pos"].clone()),
                        ("end", expr["end"].clone()),
                        ("source", json!({ "alias": null })),
                    ]));
                    item_list.len() - 1
                }
            };
            let is_desc = b(order, "isDesc");
            out.push(json!({ "column": item_list[found]["name"], "isDesc": is_desc, "sqlText": format!("{}{}", self.snippet(expr), if is_desc { " DESC" } else { "" }) }));
        }
        Ok(out)
    }

    // ---------- what is said, and small things
    /// how many times each common table expression is read
    pub(super) fn cte_use_count(&mut self, select: &Value, owner: Option<usize>) {
        let _ = owner;
        let mut table_list = vec![select["table"].clone()];
        table_list.extend(l(select, "joinList").iter().map(|join| join["table"].clone()));
        for table in table_list {
            let mut table = table;
            while b(&table, "pivot") {
                table = table["pivot"]["table"].clone();
            }
            if let Some(inner) = o(&table, "select").cloned() {
                self.cte_use_count(&inner, owner);
            } else if !b(&table, "func") && l(&table, "partList").len() == 1 {
                if let Some(index) = self.cte_get(&s(&table, "name").to_lowercase()) {
                    self.cte_by_key[index].1.use_count += 1;
                }
            }
        }
    }

    /// what a comment standing right after a part of the statement, on its line, calls it
    pub(super) fn label_after(&self, end: usize) -> String {
        for (offset, text) in &self.comment_list {
            if *offset < end {
                continue;
            }
            if !self.sql_slice(end, *offset).trim_matches([' ', '\t', ',']).is_empty() {
                return String::new();
            }
            for part in text.split("--") {
                let part = label_strip(dmt_base::value::strip(part));
                let part = dmt_base::value::strip(&part);
                if !part.is_empty() {
                    return part.to_string();
                }
            }
            return String::new();
        }
        String::new()
    }

    /// a name for the rows of a step, as the program calls them
    pub(super) fn var_new(&mut self, wanted: &str) -> String {
        let found = identifier_of(wanted);
        let base = if found.is_empty() { "rows".to_string() } else { found };
        let (mut name, mut count) = (base.clone(), 1);
        while self.var_taken.contains(&name) || is_word_taken(&name) {
            count += 1;
            name = format!("{base}{count}");
        }
        self.var_taken.insert(name.clone());
        name
    }

    /// the tables that have rows: the metadata views are written away
    pub(super) fn row_list(&self, scope: ScopeId) -> Vec<SrcId> {
        self.scope[scope].source_list.iter().copied().filter(|one| matches!(self.source[*one].kind.as_str(), "entity" | "sub" | "split")).collect()
    }
}

/// python's re.sub(r'^(\[[^\]]*\]\s*)+', '', text): the bracketed words a comment starts with taken away
fn label_strip(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let mut index = 0;
    let mut matched_end = 0;
    loop {
        if index >= chars.len() || chars[index] != '[' {
            break;
        }
        let Some(close) = chars[index + 1..].iter().position(|one| *one == ']').map(|at| index + 1 + at) else { break };
        let mut after = close + 1;
        while after < chars.len() && dmt_base::value::is_space(chars[after]) {
            after += 1;
        }
        index = after;
        matched_end = after;
    }
    chars[matched_end..].iter().collect()
}
