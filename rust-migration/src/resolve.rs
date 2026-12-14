//! A migration plan resolved (`MapResolver` of `dmt/mig/mig_plan.py`): its two database parameters followed,
//! its own tables looked up (rust-core `plan/resolve.rs`), each table map held against what it reads; then
//! compiled (`compile.rs`). A map whose table is gone is left out, an entry whose column is gone is left out, the
//! rest compiled; what the plan says wrongly itself is an error and keeps it from running.

use serde_json::{Map, Value, json};

use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::plan::choice::option_problem_list;
use dmt_core::plan::depend::{SIDE_LIST, abnormal};
use dmt_core::plan::resolve::TableResolver;
use dmt_core::plan::table::{table_label, version_get, version_latest};
use dmt_core::resource::Store;
use dmt_core::schema::{SYSTEM_COLUMN_REASON, SchemaIndex};
use dmt_etl::compare::type_compatible;
use dmt_etl::op::step_list_column_list;

use crate::compile::TargetIndex;

/// a migration plan against what it is given, its table maps resolved
pub struct MapResolver<'a> {
    pub base: TableResolver<'a>,
    pub choice_map_by_key: Map<String, Value>,
    pub option: Value,
}

fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a value as a python f-string says it ('None' for none)
fn said(value: Option<&Value>) -> String {
    py_str(value.unwrap_or(&Value::Null))
}

fn number_of(value: Option<&Value>) -> Option<f64> {
    value.filter(|one| truthy(Some(one))).and_then(Value::as_f64)
}

fn flag_or_true(value: &Value, key: &str) -> bool {
    match value.get(key) {
        None => true,
        Some(one) => truthy(Some(one)),
    }
}

impl<'a> MapResolver<'a> {
    pub fn new(store: &'a Store, param_list: &[Value], table_list: &[Value], choice_list: &[Value], choice_map_by_key: Map<String, Value>, option: Value) -> MapResolver<'a> {
        MapResolver { base: TableResolver::new(store, "map", "table map", param_list, table_list, choice_list), choice_map_by_key, option }
    }

    /// the parameters with what each stands for: databases alone
    pub fn param_describe_list(&mut self) -> Vec<Value> {
        let mut other = |_: &mut TableResolver<'a>, _: &Value, _: &mut Map<String, Value>, _: &str| false;
        let mut through = |_: &mut TableResolver<'a>, _: &Value, _: &mut Map<String, Value>, _: &Value, _: &str| {};
        self.base.param_describe_list(&mut other, &mut through, &["database"])
    }

    /// a map without a name of its own, as it is called: its two tables
    pub fn map_label(&self, table_map: &Value) -> String {
        let side_name = |side: &str| {
            let reference = table_map.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            if let Some(table) = self.base.tables.get(&text_or(reference.get("table"))) {
                return table_label(table, version_get(table, reference.get("version")));
            }
            let expected = table_map.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).cloned().unwrap_or_else(|| json!({}));
            [expected.get("name"), expected.get("logical"), reference.get("table")].into_iter().flatten().find(|one| truthy(Some(one))).map(py_str).unwrap_or_else(|| "?".into())
        };
        if truthy(table_map.get("target")) { format!("{} → {}", side_name("source"), side_name("target")) } else { side_name("source") }
    }

    /// the tables of the target parameter (the plan's over its database as read) with the N:N relationships known
    /// of them: what a lookup and an association refer to
    pub fn target_index(&mut self) -> TargetIndex {
        let found = self.base.definition("target");
        let schema = found.as_ref().and_then(|one| one.get("schema")).cloned().unwrap_or_else(|| json!({}));
        let mut relationship_by: Map<String, Value> = Map::new();
        for rel in list_at(&schema, "relationshipManyToManyList") {
            if truthy(rel.get("intersect")) {
                relationship_by.insert(text_of(&rel["intersect"]), rel.clone());
            }
        }
        for table in self.base.tables.of_param("target") {
            let definition = &version_latest(table)["definition"];
            if let Some(Value::Object(rel)) = definition.get("relationship").filter(|one| truthy(Some(one))) {
                let mut one = rel.clone();
                one.insert("intersect".into(), definition["logical"].clone());
                relationship_by.insert(text_of(&definition["logical"]), Value::Object(one));
            }
        }
        let index = SchemaIndex::new(&json!({ "tableList": list_at(&schema, "tableList"), "choiceList": list_at(&schema, "choiceList") }));
        TargetIndex { index, relationship_by_intersect: relationship_by }
    }

    fn missing(&mut self, kind: &str, at: &str, message: &str, detail: Vec<(&str, Value)>) {
        let detail: Map<String, Value> = detail.into_iter().map(|(key, value)| (key.to_string(), value)).collect();
        self.base.missing(kind, at, message, detail);
    }

    /// A map held against what it reads: (its state, what is compiled of it). State: ready (compiled), skipped
    /// (not migrated, a person said so), undecided (no target table chosen yet), left-out (what it needs is not
    /// there: base.left_out_why). Its entries whose columns are gone are left out, the rest compiled; what it
    /// says wrongly is an error of the plan
    pub fn map_resolve(&mut self, mid: &str, table_map: &Value) -> (&'static str, Option<Value>) {
        let name = text_or(table_map.get("name"));
        self.base.left_out_why = String::new();
        let abnormal_before = self.base.abnormal_list.len();
        let label = if name.is_empty() { self.map_label(table_map) } else { name.clone() };
        self.base.now = Map::new();
        self.base.now.insert("id".into(), json!(mid));
        self.base.now.insert("name".into(), json!(label));
        self.base.now.insert("expect".into(), table_map.get("expect").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        self.base.now.insert("effect".into(), json!("action"));
        let where_said = format!("table map {label}");
        let Some((source, source_table)) = self.base.table_side(table_map.get("source"), "source", &where_said) else {
            self.base.left_out(abnormal_before);
            return ("left-out", None);
        };
        if truthy(table_map.get("isSkipped")) {
            let reason = if truthy(table_map.get("reason")) { format!(": {}", said(table_map.get("reason"))) } else { String::new() };
            self.base.problem("note", &where_said, &format!("not migrated (移管対象外){reason}"), vec![]);
            return ("skipped", None);
        }
        if !truthy(table_map.get("target")) {
            self.base.problem("warning", &where_said, "no target table chosen yet: the table is not migrated", vec![]);
            return ("undecided", None);
        }
        let Some((target, target_table)) = self.base.table_side(table_map.get("target"), "target", &where_said) else {
            self.base.left_out(abnormal_before);
            return ("left-out", None);
        };
        let mut param_of = Map::new();
        param_of.insert("source".into(), source["param"].clone());
        param_of.insert("target".into(), target["param"].clone());
        let mut table_of = Map::new();
        table_of.insert("source".into(), source_table.clone());
        table_of.insert("target".into(), target_table.clone());
        self.base.now.insert("logical".into(), json!({ "source": source_table.get("logical"), "target": target_table.get("logical") }));
        self.base.now.insert("tableId".into(), json!({ "source": source["tableId"], "target": target["tableId"] }));
        self.base.expect_check(table_map, &table_of, &param_of, &where_said);
        let source_column: Map<String, Value> = list_at(&source_table, "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect();
        let target_column: Map<String, Value> = list_at(&target_table, "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect();
        let source_choice = self.base.choice_by(text_at(&source, "param"));
        let target_choice = self.base.choice_by(text_at(&target, "param"));
        let mut kept: Vec<Value> = Vec::new();
        let mut left: Vec<Value> = Vec::new();
        let mut fed: Vec<String> = Vec::new();
        self.base.now.insert("effect".into(), json!("rule"));
        for entry in list_at(table_map, "columnList") {
            let process = entry.get("process").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "undecided".into());
            let label_value = entry.get("source").filter(|one| truthy(Some(one))).or(entry.get("target")).cloned().unwrap_or(Value::Null);
            let label = py_str(&label_value);
            let at = format!("{where_said} · {label}");
            if process == "skip" || process == "undecided" {
                if truthy(entry.get("source")) && !source_column.contains_key(&text_of(&entry["source"])) {
                    let message = format!("the source table has no column {}", said(entry.get("source")));
                    self.missing("column-missing", &label, &message, vec![("side", json!("source")), ("column", entry["source"].clone()), ("isIgnored", json!(true))]);
                }
                if process == "undecided" {
                    self.base.problem("warning", &at, "not decided: left out until a process is chosen", vec![]);
                }
                kept.push(entry.clone());
                continue;
            }
            if !truthy(entry.get("target")) {
                self.base.problem("error", &at, &format!("a column of process {process} names its target column"), vec![]);
                continue;
            }
            let mut missing: Vec<String> = Vec::new();
            let mut name_list: Vec<String> = if truthy(entry.get("source")) { vec![text_of(&entry["source"])] } else { Vec::new() };
            name_list.extend(step_list_column_list(list_at(entry, "stepList")));
            for name in name_list {
                if !source_column.contains_key(&name) {
                    let message = format!("the source table has no column {name}: the column is not migrated");
                    missing.push(name.clone());
                    self.missing("column-missing", &label, &message, vec![("side", json!("source")), ("column", json!(name))]);
                }
            }
            let target_name = text_of(&entry["target"]);
            if !target_column.contains_key(&target_name) {
                missing.push(target_name.clone());
                let message = format!("the target table has no column {target_name}: the column is not migrated");
                self.missing("column-missing", &label, &message, vec![("side", json!("target")), ("column", entry["target"].clone())]);
            }
            if !missing.is_empty() {
                let reason = self.base.abnormal_list.last().map(|one| one["message"].clone()).unwrap_or(Value::Null);
                left.push(json!({ "column": label_value, "process": process, "reason": reason }));
                continue;
            }
            let scol = source_column.get(&text_or(entry.get("source"))).cloned();
            let tcol = target_column[&target_name].clone();
            if !fed.contains(&target_name) {
                fed.push(target_name.clone());
            }
            let step_list = list_at(entry, "stepList");
            if let Some(scol) = &scol {
                let source_type = text_or(scol.get("type"));
                let target_type = text_or(tcol.get("type"));
                if process == "copy" && step_list.is_empty() && !type_compatible(&source_type, &target_type) {
                    self.base.problem("warning", &at, &format!("{} into {}: check the value fits", said(scol.get("type")), said(tcol.get("type"))), vec![]);
                }
                if let (true, Some(source_max), Some(target_max)) = (process == "copy", number_of(scol.get("maxLength")), number_of(tcol.get("maxLength"))) {
                    if source_max > target_max && !step_list.iter().any(|step| ["truncate", "check-length"].contains(&text_at(step, "op"))) {
                        let message = format!("the source holds up to {} characters, the target {}: add truncate or check-length", said(scol.get("maxLength")), said(tcol.get("maxLength")));
                        self.base.problem("warning", &at, &message, vec![]);
                    }
                }
            }
            if process == "choice" {
                if truthy(entry.get("choiceMap")) {
                    if !self.choice_map_by_key.contains_key(&text_of(&entry["choiceMap"])) {
                        self.base.problem("error", &at, &format!("the plan has no option set mapping {}", said(entry.get("choiceMap"))), vec![]);
                        continue;
                    }
                } else if entry.get("choiceMapInline").is_some_and(|one| !one.is_null()) {
                    let source_found = source_choice.get(&scol.as_ref().map(|one| text_or(one.get("choice"))).unwrap_or_default());
                    let target_found = target_choice.get(&text_or(tcol.get("choice")));
                    for one in option_problem_list(&entry["choiceMapInline"], source_found, target_found) {
                        self.base.problem(text_at(&one, "level"), &at, text_at(&one, "message"), vec![]);
                    }
                } else {
                    self.base.problem("error", &at, "a column of process choice names an option set mapping, or has one of its own", vec![]);
                    continue;
                }
            }
            kept.push(entry.clone());
        }
        self.base.now.insert("effect".into(), json!("action"));
        let match_said = table_map.get("match").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "guid".into());
        if match_said == "key" {
            if list_at(table_map, "matchColumnList").is_empty() {
                self.base.problem("error", &where_said, "a table found by key names its match columns", vec![]);
            }
            for one in list_at(table_map, "matchColumnList") {
                let source_said = one.get("source").cloned().unwrap_or(Value::Null);
                let target_said = one.get("target").cloned().unwrap_or(Value::Null);
                if !source_said.as_str().is_some_and(|name| source_column.contains_key(name)) {
                    let message = format!("the match column {} is not a column of the source table: rows cannot be found", py_str(&source_said));
                    self.missing("column-missing", "match key", &message, vec![("side", json!("source")), ("column", source_said.clone()), ("use", json!("key"))]);
                }
                if !target_said.as_str().is_some_and(|name| target_column.contains_key(name)) {
                    let message = format!("the match column {} is not a column of the target table: rows cannot be found", py_str(&target_said));
                    self.missing("column-missing", "match key", &message, vec![("side", json!("target")), ("column", target_said.clone()), ("use", json!("key"))]);
                }
            }
        }
        let write = table_map.get("write").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "none".into());
        let is_written = !(match_said == "key" && write == "none") && match_said != "pair";
        for column in list_at(&target_table, "columnList") {
            let logical = text_at(column, "logical");
            if is_written
                && truthy(column.get("isRequired"))
                && !fed.iter().any(|one| one == logical)
                && Some(logical) != target_table.get("primaryId").and_then(Value::as_str)
                && flag_or_true(column, "isValidForCreate")
                && !SYSTEM_COLUMN_REASON.iter().any(|(one, _)| *one == logical)
                && !["ownerid", "statecode", "statuscode"].contains(&logical)
            {
                self.base.problem("warning", &where_said, &format!("the target column {logical} is required and fed by nothing"), vec![]);
            }
        }
        if self.base.is_action_left_out(abnormal_before) {
            self.base.left_out(abnormal_before);
            return ("left-out", None);
        }
        let mut out = Map::new();
        out.insert("key".into(), json!(mid));
        out.insert("name".into(), self.base.now["name"].clone());
        out.insert("source".into(), source_table);
        out.insert("target".into(), target_table);
        out.insert("sourceInfo".into(), source);
        out.insert("targetInfo".into(), target);
        out.insert("match".into(), json!(match_said));
        out.insert("write".into(), table_map.get("write").cloned().unwrap_or(Value::Null));
        out.insert("matchColumnList".into(), json!(list_at(table_map, "matchColumnList")));
        out.insert("columnList".into(), json!(kept));
        out.insert("leftList".into(), json!(left));
        ("ready", Some(Value::Object(out)))
    }

    /// the plan's own option set mappings against the option sets they name: a mapping is value to value, so an
    /// option set not defined is said and the mapping still works
    pub fn choice_map_check(&mut self, choice_map_list: &[(String, Value)]) {
        for (key, one) in choice_map_list {
            let name = one.get("name").filter(|value| truthy(Some(value))).map(py_str).unwrap_or_else(|| key.clone());
            let where_said = format!("option set mapping {name}");
            let mut found: Map<String, Value> = Map::new();
            for side in SIDE_LIST {
                let said_side = one.get(side).filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({}));
                let param = said_side.get("param").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| side.to_string());
                match self.base.choice_by(&param).get(&text_or(said_side.get("choice"))).cloned() {
                    Some(choice) => {
                        found.insert(side.into(), choice);
                    }
                    None => {
                        let message = format!("the option set {} of the {side} is not defined in the plan: the mapping {name} still maps its values", said(said_side.get("choice")));
                        let param_said = said_side.get("param").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!(side));
                        let one = abnormal("choice-missing", "none", &message, vec![("param", param_said), ("choice", said_side.get("choice").cloned().unwrap_or(Value::Null)), ("choiceMap", json!(key))]);
                        self.base.abnormal_add(one, &where_said);
                    }
                }
            }
            for problem in option_problem_list(one, found.get("source"), found.get("target")) {
                self.base.problem(text_at(&problem, "level"), &where_said, text_at(&problem, "message"), vec![]);
            }
        }
    }
}
