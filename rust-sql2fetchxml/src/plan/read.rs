//! The reads (python's Planner.read_new, read_step, share_by_key, link_fold, where_fold, where_narrow,
//! read_finish): what of a SELECT one FetchXML query says (the joins folded as link-entities, the tests of
//! WHERE), the keys a read takes, a table read once for several joins, and the FetchXML of each read.

use std::collections::{BTreeSet, HashMap};

use serde_json::{Value, json};

use super::{
    LABEL_SUFFIX, Link, Planner, ReadId, ReadSpec, ScopeId, SrcId, Step, StepId, and_of, col_list_of, col_node, date_day_of, date_shift_of, date_wrap_of, fold_source, func_node, has_node, identifier_of,
    is_date_text, key_pair_of, narrow_of, number_node, obj, part_node, plain_text, refs_of, walk_mut,
};
use crate::node::{b, l, s, t};
use crate::translate::{Fail, FetchBuilder, xml_text};

impl<'a> Planner<'a> {
    // ---------- the reads
    pub(super) fn read_new(&mut self, root: SrcId) -> ReadId {
        let index = self.read_list.len() + 1;
        self.read_list.push(ReadSpec {
            index,
            id: format!("read{index}"),
            root,
            source_list: vec![root],
            link_list: Vec::new(),
            where_list: Vec::new(),
            pre_list: Vec::new(),
            param_list: Vec::new(),
            key: None,
            is_paging_cookie: true,
            member_list: None,
            step: None,
            fetch_xml: String::new(),
            file: String::new(),
        });
        let read = self.read_list.len() - 1;
        self.source[root].read = Some(read);
        read
    }

    pub(super) fn read_step(&mut self, read: ReadId, lane: i64) -> StepId {
        let root = self.read_list[read].root;
        let (table, label) = (self.source[root].table.clone(), self.source[root].label.clone());
        let table_text = format!("{table}{}", if label.is_empty() { String::new() } else { format!(" ({label})") });
        let link_text: String = self.read_list[read]
            .link_list
            .iter()
            .map(|one| format!(", with {} ({})", self.source[one.source].table, if one.kind == "inner" { "inner" } else { "outer" }))
            .collect();
        let name = self.read_list[read].name(&self.source);
        let var = self.var_new(&name);
        let node = self.source[root].node.clone();
        let id = self.read_list[read].id.clone();
        let step = self.step("read", &format!("Read {table}"), &format!("{table_text}{link_text}"), &var, &[], lane, &node, json!({ "read": id }));
        self.read_list[read].step = Some(step);
        step
    }

    /// the joins of a SELECT that read the same table by the same key and differ only in what they test of
    /// it, as a script writes one join per number of a question: such a table is read once, for the rows any
    /// of the joins tests for. By the key of each table that shares a read: the share it is of
    pub(super) fn share_by_key(&mut self, scope: ScopeId) -> Step<HashMap<String, usize>> {
        let mut list_by_text: Vec<(String, Vec<SrcId>)> = Vec::new();
        for source in self.scope[scope].source_list[1..].to_vec() {
            let one = &self.source[source];
            if one.kind != "entity" || one.read.is_some() || !matches!(one.join_kind(), "inner" | "left") {
                continue;
            }
            if has_node(&Value::Array(one.on_list.clone()), "select") {
                // tested by a query of its own, a table is read for itself
                continue;
            }
            let mut pair_list: Vec<String> = Vec::new();
            for cond in self.source[source].on_list.clone() {
                let resolved = match self.resolve(Some(scope), &cond, false, false) {
                    Ok(resolved) => resolved,
                    Err(Fail::Stop) => {
                        // what is wrong is said once, however often it is read: the join itself is planned later
                        pair_list.clear();
                        break;
                    }
                    Err(error) => return Err(error),
                };
                if let Some(pair) = key_pair_of(&resolved, &self.source[source]) {
                    pair_list.push(format!("{} = {}", plain_text(&pair.0), s(&pair.1, "name")));
                }
            }
            if !pair_list.is_empty() {
                pair_list.sort();
                let text = py_json_list(&json!([self.source[source].table, self.source[source].is_no_lock, pair_list]));
                match list_by_text.iter_mut().find(|(found, _)| *found == text) {
                    Some(found) => found.1.push(source),
                    None => list_by_text.push((text, vec![source])),
                }
            }
        }
        let mut out = HashMap::new();
        for (_, source_list) in list_by_text {
            if source_list.len() > 1 {
                self.share_list.push(None);
                let share = self.share_list.len() - 1;
                for source in source_list {
                    out.insert(self.source[source].key.clone(), share);
                }
            }
        }
        Ok(out)
    }

    fn is_primary_key(&self, source: SrcId, column: &str) -> bool {
        let table = &self.source[source].table;
        if let Some(known) = self.lookup.table(table).filter(|known| !known.primary_id.is_empty()) {
            return known.primary_id == column;
        }
        column == format!("{table}id") || (ACTIVITY_TABLE_LIST.contains(&table.as_str()) && column == "activityid")
    }

    /// the joins the FetchXML of a read says itself, as link-entities: an inner or left join of a table of
    /// Dataverse on two equal columns, to a table already in the read, whose ON tests nothing else but its own
    /// columns against values
    pub(super) fn link_fold(&mut self, scope: ScopeId, read: ReadId) -> Step<()> {
        let mut is_progress = true;
        while is_progress {
            is_progress = false;
            for source in self.scope[scope].source_list[1..].to_vec() {
                let one = &self.source[source];
                if one.kind != "entity" || one.read.is_some() || !matches!(one.join_kind(), "inner" | "left") {
                    continue;
                }
                if self.read_list[read].link_list.len() as i64 >= self.option.link_entity_max {
                    return Ok(());
                }
                if let Some(link) = self.link_of(scope, read, source)? {
                    self.source[source].read = Some(read);
                    self.source[source].parent = Some(link.parent);
                    self.source[source].link_kind = link.kind.clone();
                    self.read_list[read].source_list.push(source);
                    if !link.is_one {
                        self.read_list[read].is_paging_cookie = false;
                    }
                    self.read_list[read].link_list.push(link);
                    is_progress = true;
                }
            }
        }
        Ok(())
    }

    fn is_inner_path(&self, source: SrcId) -> bool {
        let mut at = source;
        while let Some(parent) = self.source[at].parent {
            if self.source[at].link_kind != "inner" {
                return false;
            }
            at = parent;
        }
        true
    }

    fn link_of(&mut self, scope: ScopeId, read: ReadId, source: SrcId) -> Step<Option<Link>> {
        let mut pair: Option<(Value, Value)> = None;
        let mut cond_list = Vec::new();
        let in_read: BTreeSet<String> = self.read_list[read].source_list.iter().map(|one| self.source[*one].key.clone()).collect();
        let key = self.source[source].key.clone();
        for cond in self.source[source].on_list.clone() {
            let resolved = match self.resolve(Some(scope), &cond, false, false) {
                Ok(resolved) => resolved,
                Err(Fail::Stop) => return Ok(None),
                Err(error) => return Err(error),
            };
            let sides: Vec<Value> = if t(&resolved) == "compare" && s(&resolved, "op") == "=" { vec![resolved["left"].clone(), resolved["right"].clone()] } else { Vec::new() };
            if pair.is_none() && sides.len() == 2 && sides.iter().all(|one| t(one) == "col" && !b(one, "isLabel")) {
                let own = sides.iter().position(|one| s(one, "alias") == key);
                let other = sides.iter().enumerate().position(|(index, one)| Some(index) != own && in_read.contains(s(one, "alias")));
                if let (Some(own), Some(other)) = (own, other) {
                    pair = Some((sides[own].clone(), sides[other].clone()));
                    continue;
                }
            }
            if fold_source(&resolved).as_deref() != Some(key.as_str()) {
                return Ok(None);
            }
            cond_list.push(resolved);
        }
        let Some(pair) = pair else { return Ok(None) };
        let Some(parent) = self.scope[scope].get(s(&pair.1, "alias")) else { return Ok(None) };
        let kind = self.source[source].join_kind().to_string();
        // an inner join under an outer one would, in FetchXML, drop only the rows of the outer table
        if kind == "inner" && !self.is_inner_path(parent) {
            return Ok(None);
        }
        let is_one = self.is_primary_key(source, s(&pair.0, "name"));
        if !is_one && !self.option.is_link_many {
            return Ok(None);
        }
        Ok(Some(Link { source, kind, parent, pair, cond_list, is_one }))
    }

    /// a test of WHERE said by the FetchXML of the read. true: said wholly there. false: it is tested by a
    /// filter step; the read may still say a wider test of its own (pre), so that fewer rows are read
    pub(super) fn where_fold(&mut self, scope: ScopeId, read: ReadId, cond: &Value) -> bool {
        let _ = scope;
        let in_read: Vec<(String, SrcId)> = self.read_list[read].source_list.iter().map(|one| (self.source[*one].key.clone(), *one)).collect();
        let key = fold_source(cond);
        if let Some(found) = key.as_ref().and_then(|key| in_read.iter().find(|(name, _)| name == key)).map(|(_, one)| *one) {
            if self.is_inner_path(found) {
                // said once, when WHERE and the ON of an inner join both test it
                let text = plain_text(cond);
                if !self.read_list[read].where_list.iter().any(|one| plain_text(one) == text) {
                    self.read_list[read].where_list.push(cond.clone());
                }
                return true;
            }
        }
        let key_set: BTreeSet<String> = in_read.iter().map(|(name, _)| name.clone()).collect();
        if refs_of(cond).is_subset(&key_set) && t(cond) == "compare" {
            self.where_narrow(read, &in_read, cond);
        }
        false
    }

    /// column >= a value computed when the program runs, and CONVERT(varchar(10), DATEADD(hour, 9, column), 120)
    /// >= a date: the read tests the column against a bound that keeps every row the exact test keeps
    pub(super) fn where_narrow(&mut self, read: ReadId, in_read: &[(String, SrcId)], cond: &Value) {
        let op = match s(cond, "op") {
            "!<" => ">=",
            "!>" => "<=",
            "!=" => "<>",
            other => other,
        }
        .to_string();
        if op == "<>" {
            return;
        }
        let flip = match op.as_str() {
            "<" => ">",
            ">" => "<",
            "<=" => ">=",
            ">=" => "<=",
            other => other,
        }
        .to_string();
        for (left, right, way) in [(cond["left"].clone(), cond["right"].clone(), op.clone()), (cond["right"].clone(), cond["left"].clone(), flip)] {
            if !col_list_of(&right).is_empty() {
                continue;
            }
            let (column, low, high);
            if t(&left) == "col" && !b(&left, "isLabel") {
                // the column itself against a value computed when the program runs, or against a date written as a text
                let mut right = right;
                if t(&right) == "literal" {
                    if s(&right, "kind") != "string" || !is_date_text(s(&right, "value")) {
                        continue;
                    }
                    let text = format!(
                        "{}: {} is taken to be a date, since it is compared with a text that reads as one. The read narrows by it as a date (in UTC, as the database stores it)",
                        self.snippet(cond),
                        s(&left, "name")
                    );
                    self.warn(&text, cond, "note", &[]);
                    right = obj(vec![
                        ("type", json!("cast")),
                        ("expr", right.clone()),
                        ("typeName", json!("datetime")),
                        ("typeArgList", json!([])),
                        ("typeText", json!("datetime")),
                        ("style", Value::Null),
                        ("pos", right["pos"].clone()),
                        ("end", right["end"].clone()),
                    ]);
                }
                column = left;
                low = right.clone();
                high = right;
            } else if let Some(shift) = date_shift_of(&left) {
                // DATEADD(hour, 9, column) >= value  is  column >= DATEADD(hour, -9, value)
                column = shift["column"].clone();
                let value = func_node("dateadd", vec![part_node(s(&shift, "part")), json!({ "type": "unary", "op": "-", "operand": shift["count"], "pos": 0, "end": 0 }), right]);
                low = value.clone();
                high = value;
            } else {
                let found = date_wrap_of(&left);
                let day = date_day_of(&right, found.as_ref());
                let (Some(found), Some(day)) = (found, day) else { continue };
                column = found["column"].clone();
                let part = s(&found, "part").to_string();
                let undo = |value: Value| -> Value {
                    if part.is_empty() {
                        value
                    } else {
                        func_node("dateadd", vec![part_node(&part), json!({ "type": "unary", "op": "-", "operand": found["count"] }), value])
                    }
                };
                // the day of (column + k) >= D  is  column >= D - k;  <= D  is  column < D + 1 day - k
                low = undo(day.clone());
                high = undo(func_node("dateadd", vec![part_node("day"), number_node(1), day]));
            }
            let source = in_read.iter().find(|(name, _)| name == s(&column, "alias")).map(|(_, one)| *one);
            let Some(source) = source.filter(|one| self.is_inner_path(*one)) else { continue };
            let _ = source;
            if matches!(way.as_str(), ">" | ">=" | "=") {
                self.narrow_add(read, &column, ">=", func_node("#low", vec![low.clone()]), "from");
            }
            if matches!(way.as_str(), "<" | "<=" | "=") {
                self.narrow_add(read, &column, "<=", func_node("#high", vec![high.clone()]), "to");
            }
            return;
        }
    }

    fn narrow_add(&mut self, read: ReadId, column: &Value, op: &str, value: Value, word: &str) {
        let mut name = format!("{}_{word}", s(column, "name"));
        let mut count = 1;
        while self.read_list[read].param_list.iter().any(|one| s(one, "name") == name) {
            count += 1;
            name = format!("{}_{word}{count}", s(column, "name"));
        }
        self.read_list[read].param_list.push(json!({ "name": name, "expr": value, "sqlText": "" }));
        self.read_list[read].pre_list.push(obj(vec![
            ("type", json!("compare")),
            ("op", json!(op)),
            ("left", column.clone()),
            ("right", json!({ "type": "placeholder", "name": name, "pos": column["pos"], "end": column["end"] })),
            ("pos", column["pos"].clone()),
            ("end", column["end"].clone()),
        ]));
    }

    /// the FetchXML of a read, written by the translation of sql2fetchxml from the part of the statement folded into it
    pub(super) fn read_finish(&mut self, read: ReadId) {
        let root = self.read_list[read].root;
        let place = json!({ "pos": self.source[root].node["pos"], "end": self.source[root].node["end"] });
        let table_of = |source: &super::Source| {
            obj(vec![
                ("name", json!(source.table)),
                ("partList", json!([source.table])),
                ("alias", json!(source.alias)),
                ("hintList", if source.is_no_lock { json!(["NOLOCK"]) } else { json!([]) }),
                ("select", Value::Null),
                ("pos", source.node["pos"].clone()),
                ("end", source.node["end"].clone()),
            ])
        };
        let item_of = |table: &str, name: &str| {
            obj(vec![
                ("expr", obj(vec![("type", json!("column")), ("table", json!(table)), ("name", json!(name)), ("pos", place["pos"].clone()), ("end", place["end"].clone())])),
                ("alias", Value::Null),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ])
        };
        let mut item_list: Vec<Value> = Vec::new();
        for source in &self.read_list[read].source_list {
            for (name, _) in &self.source[*source].attr {
                item_list.push(item_of(&self.source[*source].alias, name));
            }
        }
        if let Some(member_list) = self.read_list[read].member_list.clone() {
            // every column a join of it uses, each once
            let mut name_list: Vec<String> = Vec::new();
            for member in &member_list {
                for (name, _) in &self.source[member.source].attr {
                    if !name_list.contains(name) {
                        name_list.push(name.clone());
                    }
                }
            }
            let alias = self.source[root].alias.clone();
            item_list = name_list.iter().map(|name| item_of(&alias, name)).collect();
            self.read_list[read].where_list = self.share_where(read, &place);
        }
        let alias_by_key: HashMap<String, String> = self.read_list[read].source_list.iter().map(|one| (self.source[*one].key.clone(), self.source[*one].alias.clone())).collect();
        let mut join_list = Vec::new();
        for link in &self.read_list[read].link_list {
            let mut on_list = vec![obj(vec![
                ("type", json!("compare")),
                ("op", json!("=")),
                ("left", link.pair.0.clone()),
                ("right", link.pair.1.clone()),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ])];
            on_list.extend(link.cond_list.iter().cloned());
            join_list.push(obj(vec![
                ("kind", json!(link.kind)),
                ("table", table_of(&self.source[link.source])),
                ("on", narrow_of(&and_of(&on_list, &place), &alias_by_key)),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ]));
        }
        let mut where_list: Vec<Value> = self.read_list[read].where_list.iter().chain(self.read_list[read].pre_list.iter()).cloned().collect();
        if let Some(key) = &self.read_list[read].key {
            where_list.push(obj(vec![
                ("type", json!("in")),
                ("expr", col_node(&self.source[root], s(key, "attribute"), false, &place)),
                ("itemList", json!([{ "type": "placeholder", "name": "keys", "pos": place["pos"], "end": place["end"] }])),
                ("isNot", json!(false)),
                ("pos", place["pos"].clone()),
                ("end", place["end"].clone()),
            ]));
        }
        let select = obj(vec![
            ("type", json!("select")),
            ("isDistinct", json!(false)),
            ("top", Value::Null),
            ("itemList", Value::Array(item_list)),
            ("table", table_of(&self.source[root])),
            ("joinList", Value::Array(join_list)),
            ("where", if where_list.is_empty() { Value::Null } else { narrow_of(&and_of(&where_list, &place), &alias_by_key) }),
            ("groupList", json!([])),
            ("having", Value::Null),
            ("orderList", json!([])),
            ("offset", Value::Null),
            ("fetch", Value::Null),
            ("hintList", json!([])),
            ("optionList", json!([])),
            ("cteList", json!([])),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]);
        let text: String = self.sql.iter().collect();
        let mut builder = FetchBuilder::new(&text, select, self.lookup);
        builder.is_read = true;
        let fetch = builder.build().ok();
        let said: Vec<Value> = builder.problem.item_list();
        let table = self.source[root].table.clone();
        for one in &said {
            let (offset, length) = (one["offset"].as_i64().unwrap_or(0), one["length"].as_i64().unwrap_or(0));
            if s(one, "level") == "error" || fetch.is_none() {
                self.problem.add("error", &format!("the FetchXML of the read of {table} could not be written: {}", s(one, "text")), offset, length, "convert", &[]);
            } else {
                let tag_list: Vec<String> = l(one, "tagList").iter().map(|tag| tag.as_str().unwrap_or("").to_string()).collect();
                let tag_ref: Vec<&str> = tag_list.iter().map(String::as_str).collect();
                self.problem.add(s(one, "level"), s(one, "text"), offset, length, "", &tag_ref);
            }
        }
        self.read_list[read].fetch_xml = match fetch {
            Some(fetch) => xml_text(&builder.tree, fetch, 0),
            None => String::new(),
        };
        let name = self.read_list[read].name(&self.source);
        self.read_list[read].file = format!("Query/{:02}-{}.fetchxml", self.read_list[read].index, identifier_of(&name));
        let Some(step) = self.read_list[read].step else { return };
        let spec = &self.read_list[read];
        let test_count = spec.where_list.len();
        let mut said_list: Vec<String> = Vec::new();
        if let Some(member_list) = &spec.member_list {
            let alias_list: Vec<String> = member_list.iter().map(|member| self.source[member.source].alias.clone()).collect();
            said_list.push(format!(
                "once for the {} joins of it ({}{}){}",
                alias_list.len(),
                alias_list.iter().take(3).cloned().collect::<Vec<_>>().join(", "),
                if alias_list.len() > 3 { " ..." } else { "" },
                if test_count > 0 { ": the rows any of them tests for" } else { "" }
            ));
        } else if test_count > 0 {
            said_list.push(format!("{test_count} test{} of WHERE", if test_count == 1 { "" } else { "s" }));
        }
        if !spec.pre_list.is_empty() {
            said_list.push(format!("narrowed by {}", spec.param_list.iter().map(|one| s(one, "name").to_string()).collect::<Vec<_>>().join(", ")));
        }
        if let Some(key) = &spec.key {
            said_list.push(format!("only the rows whose {} is a key of {}", s(key, "attribute"), s(key, "fromVar")));
        }
        if !said_list.is_empty() {
            let text = format!("{}; {}", s(&self.step_list[step], "text"), said_list.join("; "));
            self.step_list[step]["text"] = json!(text);
        }
    }

    /// what a table read once for several joins tests: the rows any of the joins tests for (python's
    /// docstring of share_where says how)
    fn share_where(&self, read: ReadId, place: &Value) -> Vec<Value> {
        let spec = &self.read_list[read];
        let root = &self.source[spec.root];
        let as_root = |cond: &Value, source_key: &str| -> Value {
            let mut out = cond.clone();
            walk_mut(&mut out, &mut |node| {
                if t(node) == "col" && s(node, "alias") == source_key {
                    let key = format!("{}{}{}", root.prefix, s(node, "name"), if b(node, "isLabel") { LABEL_SUFFIX } else { "" });
                    node["alias"] = json!(root.key);
                    node["key"] = json!(key);
                }
            });
            out
        };
        let member_list = spec.member_list.clone().unwrap_or_default();
        let cond_list_list: Vec<Vec<Value>> = member_list.iter().map(|member| member.cond_list.iter().map(|cond| as_root(cond, &self.source[member.source].key)).collect()).collect();
        let text_set_list: Vec<BTreeSet<String>> = cond_list_list.iter().map(|list| list.iter().map(plain_text).collect()).collect();
        let common_list: Vec<Value> = cond_list_list[0].iter().filter(|cond| text_set_list.iter().all(|set| set.contains(&plain_text(cond)))).cloned().collect();
        let common_set: BTreeSet<String> = common_list.iter().map(plain_text).collect();
        let rest_list: Vec<Vec<Value>> = cond_list_list.iter().map(|list| list.iter().filter(|cond| !common_set.contains(&plain_text(cond))).cloned().collect()).collect();
        let mut out = common_list;
        if rest_list.iter().any(Vec::is_empty) {
            return out;
        }
        // the same test of several joins is said once
        let mut unique: Vec<(String, Vec<Value>)> = Vec::new();
        for rest in rest_list {
            let text = plain_text(&Value::Array(rest.clone()));
            match unique.iter_mut().find(|(found, _)| *found == text) {
                Some(found) => found.1 = rest,
                None => unique.push((text, rest)),
            }
        }
        let rest_list = value_tests_joined(unique.into_iter().map(|(_, rest)| rest).collect(), place);
        if rest_list.len() == 1 {
            out.extend(rest_list.into_iter().next().unwrap_or_default());
        } else {
            let item_list: Vec<Value> = rest_list.iter().map(|rest| and_of(rest, place)).collect();
            out.push(obj(vec![("type", json!("or")), ("itemList", Value::Array(item_list)), ("pos", place["pos"].clone()), ("end", place["end"].clone())]));
        }
        out
    }
}

/// the tables of activities share one primary key
const ACTIVITY_TABLE_LIST: [&str; 17] = [
    "activitypointer", "appointment", "email", "fax", "letter", "phonecall", "task", "socialactivity", "campaignactivity", "campaignresponse", "serviceappointment", "recurringappointmentmaster",
    "opportunityclose", "orderclose", "quoteclose", "incidentresolution", "bulkoperation",
];

/// json.dumps(value): python's text of a list of plain values (", " between, ensure_ascii)
fn py_json_list(value: &Value) -> String {
    dmt_base::json_text::json_text(value, None, true)
}

/// (column, value) of column = value, a value written out
fn value_test_of(cond: &Value) -> Option<(Value, Value)> {
    if t(cond) != "compare" || s(cond, "op") != "=" || fold_source(cond).is_none() {
        return None;
    }
    Some(if t(&cond["left"]) == "col" { (cond["left"].clone(), cond["right"].clone()) } else { (cond["right"].clone(), cond["left"].clone()) })
}

/// lists of tests, of which one must hold: those that differ only in the value one column is equal to are one
/// list, testing the column with IN. The column that joins the most is taken
fn value_tests_joined(rest_list: Vec<Vec<Value>>, place: &Value) -> Vec<Vec<Value>> {
    let mut best: Vec<(String, Vec<(usize, usize)>)> = Vec::new();
    let column_set: BTreeSet<String> = rest_list.iter().flatten().filter_map(value_test_of).map(|(column, _)| plain_text(&column)).collect();
    for column in &column_set {
        let mut group_by_other: Vec<(String, Vec<(usize, usize)>)> = Vec::new();
        for (index, rest) in rest_list.iter().enumerate() {
            let test_list: Vec<usize> = rest.iter().enumerate().filter(|(_, cond)| value_test_of(cond).is_some_and(|(found, _)| plain_text(&found) == *column)).map(|(at, _)| at).collect();
            if test_list.len() == 1 {
                let mut other_list: Vec<String> = rest.iter().enumerate().filter(|(at, _)| *at != test_list[0]).map(|(_, cond)| plain_text(cond)).collect();
                other_list.sort();
                let other = dmt_base::json_text::json_text(&json!(other_list), None, true);
                match group_by_other.iter_mut().find(|(found, _)| *found == other) {
                    Some(found) => found.1.push((index, test_list[0])),
                    None => group_by_other.push((other, vec![(index, test_list[0])])),
                }
            }
        }
        group_by_other.retain(|(_, group)| group.len() > 1);
        let count = |list: &[(String, Vec<(usize, usize)>)]| list.iter().map(|(_, group)| group.len()).sum::<usize>();
        if count(&group_by_other) > count(&best) {
            best = group_by_other;
        }
    }
    if best.is_empty() {
        return rest_list;
    }
    let joined: BTreeSet<usize> = best.iter().flat_map(|(_, group)| group.iter().map(|(index, _)| *index)).collect();
    let mut out: Vec<Vec<Value>> = rest_list.iter().enumerate().filter(|(index, _)| !joined.contains(index)).map(|(_, rest)| rest.clone()).collect();
    for (_, group) in &best {
        let (first_index, first_test) = group[0];
        let first_rest = &rest_list[first_index];
        let column = value_test_of(&first_rest[first_test]).map(|(column, _)| column).unwrap_or(Value::Null);
        let item_list: Vec<Value> = group.iter().filter_map(|(index, at)| value_test_of(&rest_list[*index][*at]).map(|(_, value)| value)).collect();
        let test = obj(vec![
            ("type", json!("in")),
            ("expr", column),
            ("itemList", Value::Array(item_list)),
            ("isNot", json!(false)),
            ("pos", place["pos"].clone()),
            ("end", place["end"].clone()),
        ]);
        let mut list: Vec<Value> = first_rest.iter().enumerate().filter(|(at, _)| *at != first_test).map(|(_, cond)| cond.clone()).collect();
        list.push(test);
        out.push(list);
    }
    out
}
