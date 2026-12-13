//! The steps (python's Planner.step, filter_step, subquery_test, mark_step, window_step, pivot_plan,
//! sub_plan, split_step, join_step): what is computed on the rows read, in the order it runs.

use std::collections::{BTreeSet, HashMap};

use serde_json::{Value, json};

use super::block::Ask;
use super::{
    BlockResult, Lineage, MarkSpec, Planner, ScopeId, Source, SrcId, Step, StepId, WINDOW_NUMBER, and_of, col_list_of, column_node_list, conjunct_list, fold_source, has_aggregate, has_node,
    identifier_of, mark_list_of, node_key, prefix_strip, refs_of,
};
use crate::node::{b, l, o, obj, s, so, t};

impl<'a> Planner<'a> {
    // ---------- the steps
    #[allow(clippy::too_many_arguments)]
    pub(super) fn step(&mut self, kind: &str, title: &str, text: &str, var: &str, input_list: &[StepId], lane: i64, node: &Value, detail: Value) -> StepId {
        let index = self.step_list.len() + 1;
        let input_id: Vec<Value> = input_list.iter().map(|one| self.step_list[*one]["id"].clone()).collect();
        self.step_list.push(obj(vec![
            ("id", json!(format!("s{index}"))),
            ("index", json!(index)),
            ("kind", json!(kind)),
            ("title", json!(title)),
            ("text", json!(text)),
            ("var", json!(var)),
            ("inputList", Value::Array(input_id)),
            ("keyInput", Value::Null),
            ("lane", json!(lane)),
            ("pos", node.get("pos").cloned().unwrap_or(json!(0))),
            ("end", node.get("end").cloned().unwrap_or(json!(0))),
            ("detail", detail),
        ]));
        self.step_list.len() - 1
    }

    pub(super) fn filter_step(&mut self, scope: ScopeId, cond_list: &[Value], current: StepId, lane: i64, select: &Value, title: &str) -> Step<StepId> {
        let _ = select;
        for cond in cond_list {
            self.use_(scope, cond);
        }
        // a query inside a test (EXISTS) is answered for each row first, as a column of it
        let current = self.mark_plan(&Value::Array(cond_list.to_vec()), current, lane)?;
        let place = json!({ "pos": cond_list[0]["pos"], "end": cond_list[cond_list.len() - 1]["end"] });
        let cond = and_of(cond_list, &place);
        let text = cond_list.iter().map(|one| self.snippet(one)).collect::<Vec<_>>().join(" AND ");
        let var = self.var_new(&format!("{}Kept", s(&self.step_list[current], "var")));
        Ok(self.step("filter", title, &text, &var, &[current], lane, &place, json!({ "cond": cond })))
    }

    // ---------- a query inside a condition: EXISTS, IN (SELECT ...)
    /// EXISTS (SELECT ...) and value IN (SELECT ...) as the plan keeps them: a column of the rows the condition
    /// is tested for (mark), computed by a step before the test (mark_step)
    pub(super) fn subquery_test(&mut self, scope: ScopeId, node: &Value, place: &Value) -> Step<Value> {
        let cache_key = node_key(node);
        if let Some(index) = self.mark_by_node.get(&cache_key) {
            return Ok(self.mark_list[*index].mark.clone());
        }
        let select = node["select"].clone();
        let kind = if t(node) == "exists" { "EXISTS" } else { "IN" };
        let said = format!("{}: {kind} of a query", self.snippet(node));
        let item_expr = Value::Array(l(&select, "itemList").iter().map(|item| item["expr"].clone()).collect());
        if b(&select, "groupList") || b(&select, "having") || has_aggregate(&item_expr) {
            return Err(self.stop(&format!("{said} that groups or aggregates has no rule yet. Write it as a join of a query in FROM"), node, "convert"));
        }
        if kind == "IN" && (b(&select, "top") || o(&select, "offset").is_some()) {
            return Err(self.stop(&format!("{said} with TOP has no rule yet"), node, "convert"));
        }
        if kind == "IN" && (l(&select, "itemList").len() != 1 || t(&select["itemList"][0]["expr"]) == "star") {
            return Err(self.stop(&format!("{said} answering one column is what IN takes"), node, "sql"));
        }
        let mut table_list = vec![&select["table"]];
        table_list.extend(l(&select, "joinList").iter().map(|join| &join["table"]));
        let inner_set: BTreeSet<String> = table_list.iter().map(|table| so(table, "alias").filter(|one| !one.is_empty()).unwrap_or(s(table, "name")).to_lowercase()).collect();
        let is_outer = |planner: &Planner, column: &Value| -> bool {
            so(column, "table").filter(|one| !one.is_empty()).is_some_and(|table| {
                let lower = table.to_lowercase();
                !inner_set.contains(&lower) && planner.scope[scope].get(&lower).is_some()
            })
        };
        let (mut outer_list, mut own_list) = (Vec::new(), Vec::new());
        for cond in conjunct_list(o(&select, "where")) {
            if column_node_list(&cond).iter().any(|one| is_outer(self, one)) {
                outer_list.push(cond);
            } else {
                own_list.push(cond);
            }
        }
        let elsewhere_part = json!([
            l(&select, "itemList").iter().map(|item| item["expr"].clone()).collect::<Vec<_>>(),
            l(&select, "joinList").iter().map(|join| join["on"].clone()).collect::<Vec<_>>(),
            l(&select, "joinList").iter().map(|join| join["table"].get("func").cloned().unwrap_or(Value::Null)).collect::<Vec<_>>(),
        ]);
        let elsewhere: Vec<Value> = column_node_list(&elsewhere_part).into_iter().filter(|one| is_outer(self, one)).collect();
        if let Some(first) = elsewhere.first() {
            let text = format!(
                "{}: the query of {kind} names a table of the statement around it elsewhere than in a test of its WHERE joined by AND: this has no rule yet",
                self.snippet(first)
            );
            return Err(self.stop(&text, first, "convert"));
        }
        if has_node(&Value::Array(outer_list.clone()), "select") {
            return Err(self.stop(&format!("{said} holding another query that names the statement around it has no rule yet"), node, "convert"));
        }
        let column = format!("#exists{}", self.mark_list.len() + 1);
        // the columns of its own tables that the tests naming the statement around it use: what the query answers
        let mut name_by_column: Vec<(String, String)> = Vec::new();
        let mut item_list: Vec<Value> = Vec::new();
        let mut rewritten_list = Vec::new();
        for cond in &outer_list {
            let mut cond = cond.clone();
            let found = column_node_list(&cond);
            // the columns found, in the order walk finds them, each changed where it stands
            let mut change: Vec<(Value, String)> = Vec::new();
            for one in &found {
                if is_outer(self, one) {
                    continue;
                }
                let text = format!("{}.{}", so(one, "table").unwrap_or("").to_lowercase(), s(one, "name").to_lowercase());
                let alias = match name_by_column.iter().find(|(found, _)| *found == text) {
                    Some((_, alias)) => alias.clone(),
                    None => {
                        let alias = format!("#k{}", name_by_column.len() + 1);
                        name_by_column.push((text, alias.clone()));
                        item_list.push(json!({ "expr": one, "alias": alias, "pos": one["pos"], "end": one["end"] }));
                        alias
                    }
                };
                change.push((one.clone(), alias));
            }
            let mut queue = change.into_iter();
            rename_columns(&mut cond, &mut queue, &column);
            rewritten_list.push(cond);
        }
        if kind == "IN" {
            let item = &select["itemList"][0];
            item_list.push(json!({ "expr": item["expr"], "alias": "#in", "pos": item["pos"], "end": item["end"] }));
        }
        if item_list.is_empty() {
            item_list.push(json!({ "expr": { "type": "literal", "kind": "number", "value": "1", "pos": place["pos"], "end": place["end"] }, "alias": "#one", "pos": place["pos"], "end": place["end"] }));
        }
        let where_ = if own_list.is_empty() { Value::Null } else { and_of(&own_list, &json!({ "pos": own_list[0]["pos"], "end": own_list[own_list.len() - 1]["end"] })) };
        let mut inner = select.clone();
        inner["itemList"] = json!(item_list);
        inner["where"] = where_;
        inner["isDistinct"] = json!(false);
        inner["top"] = if kind == "EXISTS" { Value::Null } else { select["top"].clone() };
        inner["orderList"] = json!([]);
        inner["cteList"] = json!([]);
        let mut source = Source::new(
            obj(vec![
                ("name", json!(column)),
                ("partList", json!([column])),
                ("alias", json!(column)),
                ("hintList", json!([])),
                ("select", inner.clone()),
                ("pivot", Value::Null),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ]),
            None,
        );
        source.kind = "exists".into();
        source.column_list = Some(item_list.iter().map(|one| s(one, "alias").to_string()).collect());
        source.is_merged = true;
        let source_key = source.key.clone();
        let source = self.source_push(source);
        self.scope_add(scope, source)?;
        let (mut pair_list, mut cond_list) = (Vec::new(), Vec::new());
        for cond in &rewritten_list {
            let resolved = self.resolve(Some(scope), cond, false, false)?;
            let mut pair = None;
            if t(&resolved) == "compare" && s(&resolved, "op") == "=" {
                for (own, other) in [(&resolved["left"], &resolved["right"]), (&resolved["right"], &resolved["left"])] {
                    if t(own) == "col" && s(own, "alias") == source_key && !col_list_of(other).iter().any(|one| s(one, "alias") == source_key) {
                        pair = Some((other.clone(), own.clone()));
                        break;
                    }
                }
            }
            match pair {
                Some(pair) => pair_list.push(pair),
                None => cond_list.push(resolved),
            }
        }
        let value = if kind == "IN" { Some(self.resolve(Some(scope), &node["expr"], false, false)?) } else { None };
        let mut outer: Vec<Value> = pair_list.iter().map(|pair| pair.0.clone()).collect();
        outer.extend(cond_list.iter().cloned());
        outer.extend(value.iter().cloned());
        let mark = obj(vec![
            ("type", json!("mark")),
            ("column", json!(column)),
            ("isNot", json!(b(node, "isNot"))),
            ("outerList", Value::Array(outer)),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]);
        self.mark_list.push(MarkSpec { mark: mark.clone(), column, kind: kind.into(), node: node.clone(), scope, source, select: inner, pair_list, cond_list, value, step: None });
        self.mark_by_node.insert(cache_key, self.mark_list.len() - 1);
        Ok(mark)
    }

    /// the queries inside these conditions that no step answers yet, each answered for the rows so far
    pub(super) fn mark_plan(&mut self, expr_list: &Value, mut current: StepId, lane: i64) -> Step<StepId> {
        for mark in mark_list_of(expr_list) {
            let Some(index) = self.mark_list.iter().position(|one| one.column == s(&mark, "column")) else { continue };
            if self.mark_list[index].step.is_none() {
                current = self.mark_step(index, current, lane)?;
            }
        }
        Ok(current)
    }

    /// the rows so far, each with what EXISTS or IN answers for it: the rows of the query, planned beside
    /// them, looked up by those values and tested by the rest of what ties them
    fn mark_step(&mut self, index: usize, current: StepId, lane: i64) -> Step<StepId> {
        let spec = self.mark_list[index].clone();
        let number = spec.column.trim_start_matches("#exists").to_string();
        let result = self.block(&spec.select, &format!("exists{number}"), lane + 1, None)?;
        let used = json!([spec.pair_list.iter().map(|pair| pair.0.clone()).collect::<Vec<_>>(), spec.cond_list, spec.value]);
        self.use_(spec.scope, &used);
        let current_var = s(&self.step_list[current], "var").to_string();
        let current_id = self.step_list[current]["id"].clone();
        if self.option.is_keyed_read {
            for (outer, own) in &spec.pair_list {
                if let Some(found) = result.lineage.get(s(own, "name")) {
                    if self.read_list[found.read].key.is_none() {
                        if let Some(read_step) = self.read_list[found.read].step {
                            self.read_list[found.read].key = Some(json!({ "attribute": found.attribute, "fromVar": current_var, "fromExpr": outer, "fromStep": current_id }));
                            self.step_list[read_step]["keyInput"] = current_id.clone();
                            self.step_list[read_step]["detail"]["keyExpr"] = outer.clone();
                            break;
                        }
                    }
                }
            }
        }
        // the rows of the query name their columns without the name the test knows them by
        let source_key = self.source[spec.source].key.clone();
        let own_of = |name: &str| {
            obj(vec![
                ("type", json!("col")),
                ("key", json!(name)),
                ("alias", json!(source_key)),
                ("name", json!(name)),
                ("isLabel", json!(false)),
                ("pos", spec.mark["pos"].clone()),
                ("end", spec.mark["end"].clone()),
            ])
        };
        let cond_list = &spec.cond_list;
        let detail = obj(vec![
            ("column", json!(spec.column)),
            ("rightPrefix", json!(self.source[spec.source].prefix)),
            ("keyList", Value::Array(spec.pair_list.iter().map(|(outer, own)| json!({ "left": outer, "right": own_of(s(own, "name")) })).collect())),
            ("on", if cond_list.is_empty() { Value::Null } else { and_of(cond_list, &json!({ "pos": cond_list[0]["pos"], "end": cond_list[cond_list.len() - 1]["end"] })) }),
            ("value", spec.value.clone().unwrap_or(Value::Null)),
            ("valueRight", if spec.kind == "IN" { own_of("#in") } else { Value::Null }),
        ]);
        let text = self.snippet(&spec.node);
        let var = self.var_new(&format!("{current_var}Tested"));
        let step = self.step("exists", &format!("Test {}", spec.kind), &text, &var, &[current, result.step], lane, &spec.node, detail);
        self.mark_list[index].step = Some(step);
        Ok(step)
    }

    /// the window functions of a SELECT list: each a column added to the rows, which the SELECT list then names
    pub(super) fn window_step(&mut self, scope: ScopeId, window_list: &[Value], current: StepId, lane: i64) -> StepId {
        for window in window_list {
            let used = json!([window["partitionList"], l(window, "orderList").iter().map(|one| one["expr"].clone()).collect::<Vec<_>>(), window["agg"]]);
            self.use_(scope, &used);
        }
        let is_number = window_list.iter().all(|one| WINDOW_NUMBER.contains(&s(one, "kind")));
        let place = json!({ "pos": window_list[0]["pos"], "end": window_list[window_list.len() - 1]["end"] });
        let text = window_list.iter().map(|one| s(one, "sqlText").to_string()).collect::<Vec<_>>().join("; ");
        let var = self.var_new(&format!("{}{}", s(&self.step_list[current], "var"), if is_number { "Numbered" } else { "Over" }));
        self.step("window", if is_number { "Number the rows" } else { "Compute over the rows" }, &text, &var, &[current], lane, &place, json!({ "windowList": window_list }))
    }

    /// table PIVOT ( MAX(value) FOR column IN ([a], [b]) ) p: one row per different values of the columns the
    /// PIVOT does not name, with a column per value of its list, computed as a GROUP BY
    fn pivot_plan(&mut self, source: SrcId, lane: i64) -> Step<BlockResult> {
        let pivot = self.source[source].pivot.clone().unwrap_or(Value::Null);
        let inner = self.source_new(&pivot["table"], None)?;
        let result = self.sub_plan(inner, lane)?;
        let place = json!({ "pos": pivot["pos"], "end": pivot["end"] });
        let (value_name, for_name) = (s(&pivot["valueColumn"], "name").to_lowercase(), s(&pivot["forColumn"], "name").to_lowercase());
        // the rows of the table name their columns as its SELECT list does
        let inner_key = self.source[inner].key.clone();
        let col = |name: &str, node: &Value| {
            obj(vec![
                ("type", json!("col")),
                ("key", json!(name)),
                ("alias", json!(inner_key)),
                ("name", json!(name.to_lowercase())),
                ("isLabel", json!(false)),
                ("pos", node["pos"].clone()),
                ("end", node["end"].clone()),
            ])
        };
        let key_list: Vec<Value> = result.column_list.iter().filter(|one| { let name = s(one, "name").to_lowercase(); name != value_name && name != for_name }).cloned().collect();
        let mut item_list: Vec<Value> = key_list
            .iter()
            .map(|one| {
                obj(vec![
                    ("name", one["name"].clone()),
                    ("label", one["label"].clone()),
                    ("expr", col(s(one, "name"), &place)),
                    ("sqlText", one["name"].clone()),
                    ("isHidden", json!(false)),
                    ("pos", place["pos"].clone()),
                    ("end", place["end"].clone()),
                    ("source", json!({ "alias": null })),
                ])
            })
            .collect();
        let agg = pivot["agg"].clone();
        for value in l(&pivot, "valueList") {
            let when = obj(vec![
                ("type", json!("compare")),
                ("op", json!("=")),
                ("left", col(s(&pivot["forColumn"], "name"), &pivot["forColumn"])),
                ("right", json!({ "type": "literal", "kind": "string", "value": value["name"], "pos": value["pos"], "end": value["end"] })),
                ("pos", value["pos"].clone()),
                ("end", value["end"].clone()),
            ]);
            let case = obj(vec![
                ("type", json!("case")),
                ("operand", Value::Null),
                ("whenList", json!([{ "when": when, "then": col(s(&pivot["valueColumn"], "name"), &pivot["valueColumn"]) }])),
                ("else", Value::Null),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ]);
            let sql_text = format!("{} FOR {} = [{}]", self.snippet(&agg), s(&pivot["forColumn"], "name"), s(value, "name"));
            item_list.push(obj(vec![
                ("name", value["name"].clone()),
                ("label", json!("")),
                ("expr", obj(vec![("type", json!("agg")), ("name", agg["name"].clone()), ("arg", case), ("isDistinct", agg["isDistinct"].clone()), ("pos", place["pos"].clone()), ("end", place["end"].clone())])),
                ("sqlText", json!(sql_text)),
                ("isHidden", json!(false)),
                ("pos", value["pos"].clone()),
                ("end", value["end"].clone()),
                ("source", json!({ "alias": null })),
            ]));
        }
        let value_text = l(&pivot, "valueList").iter().map(|one| s(one, "name").to_string()).collect::<Vec<_>>().join(", ");
        let head = if key_list.is_empty() { "one row of all rows".to_string() } else { format!("one row per {}", key_list.iter().map(|one| s(one, "name").to_string()).collect::<Vec<_>>().join(", ")) };
        let text = format!("{head}; a column per {} ({value_text}): {}", s(&pivot["forColumn"], "name"), self.snippet(&agg));
        let alias = self.source[source].alias.clone();
        let var = self.var_new(&self.source[source].key.clone());
        let detail = json!({ "keyList": key_list.iter().map(|one| col(s(one, "name"), &place)).collect::<Vec<_>>(), "having": null, "itemList": item_list });
        let step = self.step("pivot", &format!("Pivot into {alias}"), &text, &var, &[result.step], lane, &place, detail);
        // a column the PIVOT groups by comes from its table unchanged: a read behind it may take keys
        let lineage: HashMap<String, Lineage> = key_list.iter().filter_map(|one| { let name = s(one, "name").to_lowercase(); result.lineage.get(&name).map(|found| (name, found.clone())) }).collect();
        let column_list = item_list.iter().map(|one| json!({ "name": one["name"], "label": one["label"] })).collect();
        Ok(BlockResult { step, var, column_list, lineage, label_set: Default::default() })
    }

    /// the rows of another SELECT (a common table expression, a query in FROM, a PIVOT): its steps, planned
    /// where it is first used; used again, a common table expression is computed once
    pub(super) fn sub_plan(&mut self, source: SrcId, lane: i64) -> Step<BlockResult> {
        if self.source[source].pivot.is_some() {
            if let Some((_, want)) = self.source[source].label_need.first().cloned() {
                let text = format!("a StringMap labels {}, a column of a PIVOT: the label of a computed value has no rule", self.snippet(&want["node"]));
                return Err(self.stop(&text, &want["node"], "convert"));
            }
            return self.pivot_plan(source, lane);
        }
        if let Some(cte_key) = self.source[source].cte.clone() {
            let index = self.cte_get(&cte_key).unwrap_or(0);
            if self.cte_by_key[index].1.result.is_none() {
                if self.cte_by_key[index].1.is_planning {
                    let (alias, node) = (self.source[source].alias.clone(), self.source[source].node.clone());
                    return Err(self.stop(&format!("the common table expression {alias} reads itself: a recursive one has no rule"), &node, "convert"));
                }
                self.cte_by_key[index].1.is_planning = true;
                let hint = identifier_of(&s(&self.cte_by_key[index].1.node, "name").to_lowercase());
                let sub_select = self.source[source].sub_select.clone().unwrap_or(Value::Null);
                let ask = Ask { column_list: None, label_by_name: self.source[source].label_need.clone() };
                let result = self.block(&sub_select, &hint, lane, Some(&ask))?;
                self.cte_by_key[index].1.result = Some(result);
                self.cte_by_key[index].1.is_planning = false;
            }
            let result = self.cte_by_key[index].1.result.clone().unwrap_or_else(|| unreachable_result());
            if let Some((_, want)) = self.source[source].label_need.iter().find(|(name, _)| !result.label_set.contains(name)).cloned() {
                let text = format!(
                    "a StringMap labels {}, a column of a common table expression already computed without its label where it is first used: this has no rule yet. Join the StringMap where the common table expression is first used, or inside it",
                    self.snippet(&want["node"])
                );
                return Err(self.stop(&text, &want["node"], "convert"));
            }
            let cte_node = self.cte_by_key[index].1.node.clone();
            if b(&cte_node, "columnList") {
                let text = format!("the common table expression {} renames its columns in brackets: this has no rule yet; name them with AS in its SELECT", s(&cte_node, "name"));
                return Err(self.stop(&text, &cte_node, "convert"));
            }
            return Ok(result);
        }
        let hint = identifier_of(&self.source[source].key);
        let sub_select = self.source[source].sub_select.clone().unwrap_or(Value::Null);
        let ask = Ask { column_list: self.source[source].star_use.clone(), label_by_name: self.source[source].label_need.clone() };
        self.block(&sub_select, &hint, lane, Some(&ask))
    }

    /// CROSS APPLY STRING_SPLIT(text, ',') s: each row once per part of its text, the part as the column s.value
    pub(super) fn split_step(&mut self, scope: ScopeId, source: SrcId, current: StepId, there: &BTreeSet<String>, lane: i64) -> Step<StepId> {
        let node = self.source[source].node.clone();
        let arg_list = l(&node["func"], "argList").to_vec();
        let text = self.resolve(Some(scope), &arg_list[0], false, false)?;
        let separator = self.resolve(Some(scope), &arg_list[1], false, false)?;
        let both = json!([text, separator]);
        let unknown: Vec<String> = refs_of(&both).difference(there).cloned().collect();
        if !unknown.is_empty() {
            let message = format!("{} names {}, which is joined later", self.snippet(&node), unknown.join(", "));
            return Err(self.stop(&message, &node, "sql"));
        }
        self.use_(scope, &both);
        let join = self.source[source].join.clone().unwrap_or(Value::Null);
        let is_outer = b(&join, "isOuter");
        let alias = self.source[source].alias.clone();
        let said = format!("{} APPLY {}", if is_outer { "OUTER" } else { "CROSS" }, self.snippet(&node));
        let var = self.var_new(&format!("{}Split", s(&self.step_list[current], "var")));
        let column = format!("{}value", self.source[source].prefix);
        Ok(self.step("split", &format!("Split into {alias}"), &said, &var, &[current], lane, &join, json!({ "column": column, "text": text, "separator": separator, "isOuter": is_outer })))
    }

    /// a join computed on rows read: the rows so far (left) with a read of a table, or with the rows of another
    /// SELECT (right), by the equal values ON names, and whatever else ON says. share: the table is read once
    /// for several joins; this join takes its rows of it
    #[allow(clippy::too_many_arguments)]
    pub(super) fn join_step(&mut self, scope: ScopeId, source: SrcId, current: StepId, there: &BTreeSet<String>, lane: i64, where_own: &[Value], where_narrow: &[Value], share: Option<usize>) -> Step<StepId> {
        let kind = self.source[source].join_kind().to_string();
        let source_key = self.source[source].key.clone();
        let source_kind = self.source[source].kind.clone();
        let (mut key_list, mut on_list, mut own_list): (Vec<(Value, Value)>, Vec<Value>, Vec<Value>) = (Vec::new(), Vec::new(), Vec::new());
        // the tests of ON holding a query (EXISTS): of the table joined alone, tested on its rows before the join; else, of an inner join, after it
        let (mut before_list, mut after_list) = (Vec::new(), Vec::new());
        for cond in self.source[source].on_list.clone() {
            let resolved = self.resolve(Some(scope), &cond, false, false)?;
            let mut pair = None;
            if t(&resolved) == "compare" && s(&resolved, "op") == "=" {
                for (left, right) in [(&resolved["left"], &resolved["right"]), (&resolved["right"], &resolved["left"])] {
                    let left_ref = refs_of(left);
                    let right_ref = refs_of(right);
                    if !left_ref.is_empty() && left_ref.is_subset(there) && right_ref.len() == 1 && right_ref.contains(&source_key) {
                        pair = Some((left.clone(), right.clone()));
                        break;
                    }
                }
            }
            if let Some(pair) = pair {
                key_list.push(pair);
            } else if source_kind == "entity" && fold_source(&resolved).as_deref() == Some(source_key.as_str()) {
                own_list.push(resolved);
            } else {
                let mut unknown: Vec<String> = refs_of(&resolved).into_iter().filter(|one| !there.contains(one) && *one != source_key).collect();
                unknown.sort();
                if !unknown.is_empty() {
                    let text = format!("{} names {}, which is joined later", self.snippet(&cond), unknown.join(", "));
                    return Err(self.stop(&text, &cond, "sql"));
                }
                let only: BTreeSet<String> = [source_key.clone()].into_iter().collect();
                if mark_list_of(&resolved).is_empty() {
                    on_list.push(resolved);
                } else if source_kind == "entity" && share.is_none() && refs_of(&resolved).is_subset(&only) {
                    before_list.push(resolved);
                } else if kind == "inner" {
                    after_list.push(resolved);
                } else {
                    let text = format!(
                        "{}: a query inside the ON of a LEFT JOIN has a rule only when it names the table joined alone, and that table is a table of Dataverse. Write it as a join of a query in FROM",
                        self.snippet(&cond)
                    );
                    return Err(self.stop(&text, &cond, "convert"));
                }
            }
        }
        for (left, right) in &key_list {
            self.use_(scope, left);
            self.use_(scope, right);
        }
        for cond in &on_list {
            self.use_(scope, cond);
        }
        let right_lane = lane + 1;
        let mut right_cond = Value::Null;
        let (mut right, lineage, right_prefix, right_key_list): (StepId, HashMap<String, Lineage>, String, Vec<Value>);
        if source_kind == "entity" && share.is_some() {
            // what the join tests of the table alone is tested here, on the rows read for all the joins
            let cond_list: Vec<Value> = own_list.iter().chain(where_own.iter()).cloned().collect();
            for cond in &cond_list {
                self.use_(scope, cond);
            }
            let share = share.unwrap_or(0);
            let read = match self.share_list[share] {
                Some(read) => read,
                None => {
                    let read = self.read_new(source);
                    self.share_list[share] = Some(read);
                    self.read_list[read].member_list = Some(Vec::new());
                    self.read_step(read, right_lane);
                    read
                }
            };
            self.source[source].read = Some(read);
            if let Some(member_list) = self.read_list[read].member_list.as_mut() {
                member_list.push(super::Member { source, cond_list: cond_list.clone() });
            }
            right = self.read_list[read].step.unwrap_or(0);
            lineage = key_list.iter().filter(|pair| t(&pair.1) == "col" && !b(&pair.1, "isLabel")).map(|pair| (s(&pair.1, "name").to_string(), Lineage { read, attribute: s(&pair.1, "name").to_string() })).collect();
            right_prefix = self.source[source].prefix.clone();
            right_key_list = key_list.iter().map(|pair| prefix_strip(&pair.1, &source_key)).collect();
            if !cond_list.is_empty() {
                right_cond = prefix_strip(&and_of(&cond_list, &json!({ "pos": cond_list[0]["pos"], "end": cond_list[cond_list.len() - 1]["end"] })), &source_key);
            }
        } else if source_kind == "entity" {
            let read = self.read_new(source);
            self.read_list[read].where_list.extend(own_list.iter().chain(where_own.iter()).cloned());
            let in_read = vec![(source_key.clone(), source)];
            for cond in where_narrow {
                self.where_narrow(read, &in_read, cond);
            }
            right = self.read_step(read, right_lane);
            lineage = key_list.iter().filter(|pair| t(&pair.1) == "col" && !b(&pair.1, "isLabel")).map(|pair| (s(&pair.1, "name").to_string(), Lineage { read, attribute: s(&pair.1, "name").to_string() })).collect();
            right_prefix = String::new();
            right_key_list = key_list.iter().map(|pair| pair.1.clone()).collect();
        } else {
            let result = self.sub_plan(source, right_lane)?;
            right = result.step;
            lineage = result.lineage;
            right_prefix = self.source[source].prefix.clone();
            // the rows of the other SELECT name their columns without the alias until they are joined
            right_key_list = key_list.iter().map(|pair| prefix_strip(&pair.1, &source_key)).collect();
        }
        // only the rows a join needs: the read behind the right side takes the keys of the left side
        let is_single_use = match &self.source[source].cte {
            None => true,
            Some(key) => self.cte_get(key).is_some_and(|index| self.cte_by_key[index].1.use_count == 1),
        };
        if self.option.is_keyed_read && (kind == "inner" || kind == "left") && is_single_use {
            let current_var = s(&self.step_list[current], "var").to_string();
            let current_id = self.step_list[current]["id"].clone();
            for ((left, _), right_key) in key_list.iter().zip(right_key_list.iter()) {
                let found = if t(right_key) == "col" && !b(right_key, "isLabel") { lineage.get(s(right_key, "name")) } else { None };
                if let Some(found) = found {
                    if self.read_list[found.read].key.is_none() {
                        if let Some(read_step) = self.read_list[found.read].step {
                            self.read_list[found.read].key = Some(json!({ "attribute": found.attribute, "fromVar": current_var, "fromExpr": left, "fromStep": current_id }));
                            self.step_list[read_step]["keyInput"] = current_id.clone();
                            self.step_list[read_step]["detail"]["keyExpr"] = left.clone();
                            break;
                        }
                    }
                }
            }
        }
        let join = self.source[source].join.clone().unwrap_or(Value::Null);
        if !before_list.is_empty() {
            // after the keys of the read are set: the rows of the table are read by the keys of the rows so far, then tested
            right = self.filter_step(scope, &before_list, right, right_lane, &join, "Keep the rows of ON")?;
        }
        let alias = self.source[source].alias.clone();
        let on_text = if b(&join, "on") { format!(" ON {}", conjunct_list(join.get("on")).iter().map(|one| self.snippet(one)).collect::<Vec<_>>().join(" AND ")) } else { String::new() };
        let text = format!("{} {} JOIN {alias}{on_text}", s(&self.step_list[current], "var"), kind.to_uppercase());
        let joined = self.join_made(source, &kind, &text, current, right, lane, &right_prefix, right_cond, &key_list, &right_key_list, &on_list);
        if after_list.is_empty() { Ok(joined) } else { self.filter_step(scope, &after_list, joined, lane, &join, "Keep the rows of ON") }
    }

    #[allow(clippy::too_many_arguments)]
    fn join_made(&mut self, source: SrcId, kind: &str, text: &str, current: StepId, right: StepId, lane: i64, right_prefix: &str, right_cond: Value, key_list: &[(Value, Value)], right_key_list: &[Value], on_list: &[Value]) -> StepId {
        let alias = self.source[source].alias.clone();
        let join = self.source[source].join.clone().unwrap_or(Value::Null);
        let var = self.var_new("joined");
        let detail = obj(vec![
            ("kind", json!(kind)),
            ("rightPrefix", json!(right_prefix)),
            ("rightCond", right_cond),
            ("keyList", Value::Array(key_list.iter().zip(right_key_list.iter()).map(|(pair, right_key)| json!({ "left": pair.0, "right": right_key })).collect())),
            ("on", if on_list.is_empty() { Value::Null } else { and_of(on_list, &json!({ "pos": on_list[0]["pos"], "end": on_list[on_list.len() - 1]["end"] })) }),
        ]);
        self.step("join", &format!("Join {alias}"), text, &var, &[current, right], lane, &join, detail)
    }
}

fn unreachable_result() -> BlockResult {
    BlockResult { step: 0, var: String::new(), column_list: Vec::new(), lineage: HashMap::new(), label_set: Default::default() }
}

/// the columns of a condition renamed where they stand, in the order walk finds them: a column of the query
/// inside a condition becomes a column of the rows it answers (its table the column of the mark)
fn rename_columns(node: &mut Value, queue: &mut std::vec::IntoIter<(Value, String)>, column: &str) {
    let mut pending: Vec<(Value, String)> = queue.collect();
    rename_walk(node, &mut pending, column, false);
}

fn rename_walk(node: &mut Value, pending: &mut Vec<(Value, String)>, column: &str, is_part: bool) {
    match node {
        Value::Object(map) => {
            let mut part_first = false;
            if map.contains_key("type") {
                let kind = map.get("type").and_then(Value::as_str).unwrap_or("").to_string();
                let name = map.get("name").and_then(Value::as_str).unwrap_or("").to_string();
                if kind == "func" && super::DATE_FUNCTION.contains(&name.as_str()) && map.get("argList").and_then(Value::as_array).is_some_and(|list| !list.is_empty()) {
                    part_first = true;
                }
                if kind == "column" && !is_part {
                    let snapshot = Value::Object(map.clone());
                    if let Some(at) = pending.iter().position(|(found, _)| *found == snapshot) {
                        let (_, alias) = pending.remove(at);
                        map.insert("table".into(), json!(column));
                        map.insert("name".into(), json!(alias));
                    }
                }
            }
            for (key, value) in map.iter_mut() {
                if key == "source" {
                    continue;
                }
                if key == "argList" && part_first {
                    if let Value::Array(list) = value {
                        for (index, one) in list.iter_mut().enumerate() {
                            rename_walk(one, pending, column, index == 0);
                        }
                        continue;
                    }
                }
                rename_walk(value, pending, column, false);
            }
        }
        Value::Array(list) => {
            for one in list {
                rename_walk(one, pending, column, false);
            }
        }
        _ => {}
    }
}
