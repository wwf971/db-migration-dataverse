//! A check plan resolved (`PlanResolver` of `dmt/check/check_plan.py`): its database parameters followed, its
//! own tables looked up (rust-core `plan/resolve.rs`), its actions compiled into the specs a run runs. Whatever
//! the plan says wrongly is a problem; whatever is not found as expected an abnormality besides, said as a
//! warning; never an error.
//!
//! A migration plan parameter is the migration plan as saved (rust-migration `plan.rs`): what an action may take
//! its rules from (its table maps), its option set mappings, and the tables it holds, known of its databases
//! though they are not read there yet.

use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::rc::Rc;

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::pipeline::pipeline_column_list;
use dmt_core::plan::depend::SIDE_LIST;
use dmt_core::plan::resolve::TableResolver;
use dmt_core::plan::table::{python_list, table_label, version_get};
use dmt_core::resource::Store;
use dmt_core::schema::{column_unreadable_reason, is_lookup_type};
use dmt_etl::filter::{filter_check, filter_column_list, filter_text};
use dmt_etl::op::step_list_column_list;
use dmt_logic as logic;

use crate::rowset::{row_set_spec, row_set_text};
use crate::rule::{RuleContext, RuleHost, identify_of_table_map, rule_list_of_table_map};

pub const PARAM_MIG_PLAN: &str = "mig-plan";
pub const PARAM_TYPE_LIST: [&str; 2] = ["database", PARAM_MIG_PLAN];
pub const ACTION_KIND_LIST: [&str; 2] = ["row-compare", "row-count"];
pub const OPTION_KEY_LIST: [&str; 6] = ["batchSize", "pageSize", "maxConcurrency", "sampleMax", "retryMax", "workerCheckMaxSec"];

/// a migration plan a parameter is bound to, as saved (its head version): what its actions take rules from
pub struct MigSaved {
    pub id: String,
    pub name: String,
    pub partition: String,
    pub data: Value,
    pub version: Value,
    /// its table maps as another resource reads them (rust-migration plan.rs map_view_list)
    pub view_list: Vec<Value>,
}

impl MigSaved {
    pub fn open(store: &Store, plan_id: &str) -> Result<MigSaved> {
        let plan = dmt_migration::plan::plan_saved(store, plan_id)?;
        let view_list = dmt_migration::plan::map_view_list(store, &plan.data).unwrap_or_default();
        let name = Some(text_at(&plan.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&plan.id).to_string();
        Ok(MigSaved { id: plan.id.clone(), name, partition: plan.partition.clone(), version: plan.version_info(store), data: plan.data, view_list })
    }

    pub fn database_of(&self, side: &str) -> String {
        dmt_migration::plan::database_of(&self.data, side)
    }

    /// a table map as another resource reads it; None when the plan has none of that id
    pub fn view_of(&self, map_id: &str) -> Option<&Value> {
        self.view_list.iter().rev().find(|one| text_at(one, "id") == map_id)
    }

    /// its table maps by the logical name of their targets, those migrated: what a lookup refers to
    pub fn view_by_target(&self) -> Map<String, Value> {
        let mut out = Map::new();
        for one in &self.view_list {
            if truthy(one.get("target")) && !truthy(one.get("isSkipped")) {
                out.insert(text_of(&one["target"]), one.clone());
            }
        }
        out
    }

    pub fn choice_map_of(&self, key: &str) -> Option<Value> {
        dmt_migration::plan::choice_map_list_of(&self.data).into_iter().rev().find(|(one, _)| one == key).map(|(_, one)| one)
    }
}

/// a check plan against what it is given, its actions compiled
pub struct PlanResolver<'a> {
    pub base: TableResolver<'a>,
    pub choice_map_by_key: Map<String, Value>,
    pub option: Value,
    /// where a rule being compiled is said: its action
    where_now: String,
    /// the migration plans the migration plan parameters are bound to, as saved; None: bound to none, or gone
    mig_by: HashMap<String, Option<Rc<MigSaved>>>,
}

impl<'a> PlanResolver<'a> {
    pub fn new(store: &'a Store, param_list: &[Value], choice_map_by_key: Map<String, Value>, option: Value, table_list: &[Value], choice_list: &[Value]) -> PlanResolver<'a> {
        let mut base = TableResolver::new(store, "action", "action", param_list, table_list, choice_list);
        let mut mig_by: HashMap<String, Option<Rc<MigSaved>>> = HashMap::new();
        for param in param_list {
            if text_at(param, "type") != PARAM_MIG_PLAN {
                continue;
            }
            let pid = text_of(param.get("id").unwrap_or(&Value::Null));
            let found = param.get("plan").filter(|one| truthy(Some(one))).and_then(|plan| MigSaved::open(store, &text_of(plan)).ok()).map(Rc::new);
            if let Some(mig) = &found {
                for side in SIDE_LIST {
                    let table_list: Vec<Value> = list_at(&mig.data, "tableList").iter().filter(|table| text_at(table, "param") == side).cloned().collect();
                    base.elsewhere.push(json!({ "database": mig.database_of(side), "side": side, "plan": mig.id, "planName": mig.name, "tableList": table_list }));
                }
            }
            mig_by.entry(pid).or_insert(found);
        }
        PlanResolver { base, choice_map_by_key, option, where_now: String::new(), mig_by }
    }

    /// the migration plan a parameter is bound to, as saved; None when it is bound to none, or to one gone
    pub fn mig_plan(&self, param_id: &str) -> Option<Rc<MigSaved>> {
        self.mig_by.get(param_id).cloned().flatten()
    }

    /// the table map a rule set is taken from, by its id in a migration plan parameter: (the migration plan as
    /// saved, the map by the logical names of its tables); None when it is not there (said)
    pub fn table_map(&mut self, reference: &Value, where_said: &str) -> Option<(Rc<MigSaved>, Value)> {
        let param_id = reference.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if self.base.param_by_id.get(&param_id).is_none_or(|one| text_at(one, "type") != PARAM_MIG_PLAN) {
            self.base.problem("error", where_said, &format!("its rules come from the parameter {param_id}, which is no migration plan of the plan"), vec![]);
            return None;
        }
        let mig = self.mig_plan(&param_id);
        let map_id = reference.get("map").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let view = mig.as_ref().and_then(|mig| mig.view_of(&map_id).cloned());
        match (mig, view) {
            (Some(mig), Some(view)) => Some((mig, view)),
            (mig, _) => {
                let said = match &mig {
                    None => format!("the migration plan of the parameter {param_id} is gone"),
                    Some(mig) => format!("the migration plan {} has no table map {map_id}", mig.name),
                };
                let one = self.base.abnormal_of_now(
                    "table-map-missing",
                    "action",
                    &format!("{said}: write its rules into the action, or bind the parameter to another migration plan"),
                    vec![("param", json!(param_id)), ("tableMap", if map_id.is_empty() { Value::Null } else { json!(map_id) })],
                );
                self.base.abnormal_add(one, where_said);
                None
            }
        }
    }

    /// the parameters with what each stands for: a database with what it is reached through and its workers
    pub fn param_describe_list(&mut self) -> Vec<Value> {
        let store = self.base.store;
        let mig_by = &self.mig_by;
        let mut other = |base: &mut TableResolver<'a>, param: &Value, one: &mut Map<String, Value>, where_said: &str| mig_param_describe(store, base, mig_by, param, one, where_said);
        let mut through = |base: &mut TableResolver<'a>, param: &Value, one: &mut Map<String, Value>, database: &Value, where_said: &str| through_describe(store, base, param, one, database, where_said);
        self.base.param_describe_list(&mut other, &mut through, &PARAM_TYPE_LIST)
    }

    /// an option set map by how a rule names it: (the map, '') or (None, why not)
    pub fn choice_map_get(&self, reference: &Value) -> (Option<Value>, String) {
        match text_at(reference, "from") {
            "inline" => (
                Some(json!({ "name": "its own map", "optionList": list_at(reference, "optionList"), "onMissing": Some(text_at(reference, "onMissing")).filter(|one| !one.is_empty()).unwrap_or("fail") })),
                String::new(),
            ),
            "plan" => {
                let key = reference.get("key").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
                match self.choice_map_by_key.get(&key) {
                    Some(found) => (Some(found.clone()), String::new()),
                    None => (None, format!("the plan has no option set map {}", python_str(reference.get("key")))),
                }
            }
            PARAM_MIG_PLAN => {
                let param = reference.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
                if !self.base.param_by_id.contains_key(&param) {
                    return (None, format!("the plan has no migration plan parameter {}", python_str(reference.get("param"))));
                }
                let Some(mig) = self.mig_plan(&param) else {
                    return (None, format!("the migration plan of the parameter {} is gone: its option set mapping {} is not known", python_str(reference.get("param")), python_str(reference.get("key"))));
                };
                let key = reference.get("key").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
                match mig.choice_map_of(&key) {
                    Some(found) => (Some(found), String::new()),
                    None => (None, format!("the migration plan {} has no option set mapping {}", mig.name, python_str(reference.get("key")))),
                }
            }
            _ => (None, String::new()),
        }
    }

    /// an action without a name of its own, as it is called: its two tables
    pub fn action_label(&self, action: &Value) -> String {
        let side_name = |side: &str| {
            let reference = action.get(side).cloned().unwrap_or_else(|| json!({}));
            let table_id = reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if let Some(table) = self.base.tables.get(&table_id) {
                return table_label(table, version_get(table, reference.get("version")));
            }
            let expected = action.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).cloned().unwrap_or_else(|| json!({}));
            [expected.get("name"), expected.get("logical"), reference.get("table")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "?".into())
        };
        format!("{} → {}", side_name("source"), side_name("target"))
    }

    fn filter_resolve(&mut self, node: &Value, type_by: &Map<String, Value>, key: &str, where_said: &str, is_column_checked: bool) -> Vec<(String, Value)> {
        if logic::is_empty(node) {
            return vec![(key.into(), Value::Null), (format!("{key}Text"), json!("")), (format!("{key}TypeByColumn"), json!({}))];
        }
        let type_map: std::collections::HashMap<String, String> = type_by.iter().map(|(key, value)| (key.clone(), value.as_str().map(str::to_string).unwrap_or_default())).collect();
        for one in filter_check(node, if is_column_checked { Some(&type_map) } else { None }) {
            self.base.problem(&one.level, &format!("{where_said} · filter"), &one.message, vec![]);
        }
        let type_of: Map<String, Value> = filter_column_list(node).into_iter().map(|logical| {
            let kind = type_by.get(&logical).cloned().unwrap_or(Value::Null);
            (logical, kind)
        }).collect();
        vec![(key.into(), node.clone()), (format!("{key}Text"), json!(filter_text(node))), (format!("{key}TypeByColumn"), Value::Object(type_of))]
    }

    fn unreadable_check(&mut self, spec: &Map<String, Value>, source_table: &Value, target_table: &Value, where_said: &str) {
        for (side, table, key) in [("source", source_table, "readSource"), ("target", target_table, "readTarget")] {
            let column_by: Map<String, Value> = list_at(table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
            for one in spec.get(key).and_then(Value::as_array).into_iter().flatten() {
                let logical = text_at(one, "logical");
                let unreadable = column_unreadable_reason(column_by.get(logical));
                if !unreadable.is_empty() {
                    self.base.problem("error", &format!("{where_said} · {logical}"), &format!("the {side} column {logical} is read (by the key, a filter or a step) and cannot be: {unreadable}"), vec![]);
                }
            }
        }
    }

    /// An action compiled into its spec (doc/chk_impl_action.md#the-spec). None when it cannot run: an error
    /// of the plan, or what it needs is not there (left_out_why)
    pub fn action_resolve(&mut self, aid: &str, action: &Value) -> Option<Value> {
        let kind = Some(text_at(action, "kind")).filter(|one| !one.is_empty()).unwrap_or("row-compare").to_string();
        let mut name = text_at(action, "name").to_string();
        let mut where_said = format!("action {}", if name.is_empty() { aid } else { &name });
        self.base.left_out_why = String::new();
        if !ACTION_KIND_LIST.contains(&kind.as_str()) {
            self.base.problem("error", &where_said, &format!("an action is one of {}, not {kind}", ACTION_KIND_LIST.join(", ")), vec![]);
            return None;
        }
        let error_before = self.base.error_count();
        let abnormal_before = self.base.abnormal_list.len();
        let label = if name.is_empty() { self.action_label(action) } else { name.clone() };
        self.base.now = Map::new();
        self.base.now.insert("id".into(), json!(aid));
        self.base.now.insert("name".into(), json!(label));
        self.base.now.insert("expect".into(), action.get("expect").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        self.base.now.insert("effect".into(), json!("action"));
        let found_source = self.base.table_side(action.get("source"), "source", &where_said);
        let found_target = self.base.table_side(action.get("target"), "target", &where_said);
        let (Some((source, source_table)), Some((target, target_table))) = (found_source, found_target) else {
            self.base.left_out(abnormal_before);
            return None;
        };
        let source_table = self.base.readable_of(text_at(&source, "param"), &source_table);
        let target_table = self.base.readable_of(text_at(&target, "param"), &target_table);
        if name.is_empty() {
            let side_name = |side: &Value| [side["table"].get("name"), side["table"].get("logical")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            name = format!("{} → {}", side_name(&source), side_name(&target));
            where_said = format!("action {name}");
            self.base.now.insert("name".into(), json!(name));
        }
        let mut param_of = Map::new();
        param_of.insert("source".into(), source["param"].clone());
        param_of.insert("target".into(), target["param"].clone());
        let mut table_of = Map::new();
        table_of.insert("source".into(), source_table.clone());
        table_of.insert("target".into(), target_table.clone());
        self.base.now.insert("logical".into(), json!({ "source": source["table"]["logical"], "target": target["table"]["logical"] }));
        self.base.now.insert("tableId".into(), json!({ "source": source["tableId"], "target": target["tableId"] }));
        let mut spec = Map::new();
        spec.insert("id".into(), json!(aid));
        spec.insert("kind".into(), json!(kind));
        spec.insert("name".into(), json!(name));
        spec.insert("source".into(), source.clone());
        spec.insert("target".into(), target.clone());
        spec.insert("noteList".into(), json!([]));
        spec.insert("leftOutList".into(), json!([]));
        self.base.expect_check(action, &table_of, &param_of, &where_said);
        let type_by = |table: &Value| -> Map<String, Value> { list_at(table, "columnList").iter().map(|column| (text_at(column, "logical").to_string(), column.get("type").cloned().unwrap_or(Value::Null))).collect() };
        let source_type = type_by(&source_table);
        let target_type = type_by(&target_table);
        // which rows are checked: a filter of the source rows, and one of the rows of the target
        for (key, side, types) in [("filter", "source", &source_type), ("targetFilter", "target", &target_type)] {
            let node = action.get(key).cloned().unwrap_or(Value::Null);
            let missing: Vec<String> = filter_column_list(&node).into_iter().filter(|logical| !types.contains_key(logical)).collect();
            for logical in &missing {
                let mut detail = Map::new();
                detail.insert("side".into(), json!(side));
                detail.insert("column".into(), json!(logical));
                detail.insert("use".into(), json!("filter"));
                self.base.missing("column-missing", &format!("{side} filter"), &format!("the {side} table has no column {logical} (a condition of its rows checked)"), detail);
            }
            for (key, value) in self.filter_resolve(&node, types, key, &where_said, missing.is_empty()) {
                spec.insert(key, value);
            }
        }
        // which rows of the source are read: every row of its table, or a set of them given by their ids
        if let Some(row_set) = action.get("rowSet").filter(|one| truthy(Some(one))) {
            if kind != "row-compare" {
                self.base.problem("error", &format!("{where_said} · rows"), "a set of rows is of a row comparison: a row count counts its two tables whole", vec![]);
            } else {
                let made = row_set_spec(row_set);
                let text = row_set_text(&made);
                spec.insert("rowSet".into(), made);
                spec.insert("rowSetText".into(), json!(text));
            }
        }
        if kind == "row-count" {
            let read_of_filter = |table: &Value, node: &Value, types: &Map<String, Value>| -> Vec<Value> { filter_column_list(node).into_iter().filter(|logical| types.contains_key(logical)).map(|logical| read_of(table, &logical, false)).collect() };
            spec.insert("readSource".into(), json!(read_of_filter(&source_table, spec.get("filter").unwrap_or(&Value::Null), &source_type)));
            spec.insert("readTarget".into(), json!(read_of_filter(&target_table, spec.get("targetFilter").unwrap_or(&Value::Null), &target_type)));
            self.unreadable_check(&spec, &source_table, &target_table, &where_said);
            if self.base.error_count() != error_before {
                return None;
            }
            if self.base.is_action_left_out(abnormal_before) {
                self.base.left_out(abnormal_before);
                return None;
            }
            return Some(Value::Object(spec));
        }
        let source_choice = self.base.choice_by(text_at(&source, "param"));
        let target_choice = self.base.choice_by(text_at(&target, "param"));
        let identify_said = action.get("identify").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "from": "inline", "by": "guid" }));
        let column_said = action.get("column").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "from": "inline", "columnList": [] }));
        spec.insert("identifyFrom".into(), json!(Some(text_at(&identify_said, "from")).filter(|one| !one.is_empty()).unwrap_or("inline")));
        spec.insert("columnFrom".into(), json!(Some(text_at(&column_said, "from")).filter(|one| !one.is_empty()).unwrap_or("inline")));
        self.where_now = where_said.clone();
        // how a row of the source finds its row of the target, and how each column is judged: as the action
        // says, or as a table map of a migration plan parameter does
        let identify_from_map = if text_at(&identify_said, "from") == "table-map" {
            match self.table_map(&identify_said, &where_said) {
                Some((_, view)) => match identify_of_table_map(&view) {
                    Ok(one) => Some(one),
                    Err(error) => {
                        self.base.problem("error", &where_said, &error.message, vec![]);
                        None
                    }
                },
                None => None,
            }
        } else {
            Some(identify_said.clone())
        };
        self.base.now.insert("effect".into(), json!("action"));
        let identify = match &identify_from_map {
            Some(said) => {
                let mut host = Host { resolver: self };
                let mut ctx = RuleContext::new(&source_table, &target_table, &source_choice, &target_choice, &mut host);
                ctx.identify_compile(said)
            }
            None => None,
        };
        let mut rule_list: Vec<Value> = list_at(&column_said, "columnList").to_vec();
        if text_at(&column_said, "from") == "table-map" {
            rule_list = Vec::new();
            if let Some((mig, table_map)) = self.table_map(&column_said, &where_said) {
                let (rules, note_list) = rule_list_of_table_map(&table_map, &source_table, &target_table, &mig.view_by_target(), &python_str(column_said.get("param")));
                rule_list = rules;
                if let Some(Value::Array(list)) = spec.get_mut("noteList") {
                    list.extend(note_list.into_iter().map(Value::from));
                }
                for (expected, side) in [(table_map.get("source"), &source), (table_map.get("target"), &target)] {
                    if expected.is_some_and(|one| truthy(Some(one)) && Some(one) != side["table"].get("logical")) {
                        let message = format!(
                            "its rules come from the table map {} → {}, and it checks {} → {}",
                            python_str(table_map.get("source")),
                            python_str(table_map.get("target")),
                            python_str(source["table"].get("logical")),
                            python_str(target["table"].get("logical"))
                        );
                        self.base.problem("warning", &where_said, &message, vec![]);
                        break;
                    }
                }
            }
        }
        let (column_list, left_out) = {
            let mut host = Host { resolver: self };
            let mut ctx = RuleContext::new(&source_table, &target_table, &source_choice, &target_choice, &mut host);
            ctx.host_effect_set("rule");
            let mut column_list = Vec::new();
            let mut left_out = Vec::new();
            for (index, rule) in rule_list.iter().enumerate() {
                let missing_before = ctx.host_abnormal_count();
                match ctx.rule_compile(rule, index) {
                    Some(compiled) => column_list.push(compiled),
                    None => {
                        if let Some(last) = ctx.host_abnormal_since(missing_before) {
                            left_out.push(json!({ "index": index, "source": rule.get("source"), "target": rule.get("target"), "compare": Some(text_at(rule, "compare")).filter(|one| !one.is_empty()).unwrap_or("same"),
                                                  "why": last["message"], "kind": last["kind"] }));
                        }
                    }
                }
            }
            ctx.host_effect_set("action");
            (column_list, left_out)
        };
        spec.insert("identify".into(), identify.clone().unwrap_or(Value::Null));
        spec.insert("ruleList".into(), json!(rule_list));
        spec.insert("columnList".into(), json!(column_list));
        spec.insert("leftOutList".into(), json!(left_out));
        if !column_list.iter().any(|column| text_at(column, "judge") == "equal") && self.base.error_count() == error_before && !self.base.is_action_left_out(abnormal_before) {
            self.base.problem("warning", &where_said, "no column is compared: a row is only looked for in the target", vec![]);
        }
        let batch_size = action.get("batchSize").filter(|one| truthy(Some(one))).and_then(Value::as_i64).or_else(|| self.option.get("batchSize").and_then(Value::as_i64)).unwrap_or(1000);
        spec.insert("batchSize".into(), json!(batch_size));
        if identify.is_some() {
            let (read_source, read_target) = read_list_of(&spec, &source_table, &target_table);
            spec.insert("readSource".into(), json!(read_source));
            spec.insert("readTarget".into(), json!(read_target));
            self.unreadable_check(&spec, &source_table, &target_table, &where_said);
        }
        if self.base.error_count() != error_before {
            return None;
        }
        if self.base.is_action_left_out(abnormal_before) || identify.is_none() {
            self.base.left_out(abnormal_before);
            return None;
        }
        Some(Value::Object(spec))
    }
}

/// a migration plan parameter described: the plan with its two databases
fn mig_param_describe(_store: &Store, base: &mut TableResolver, mig_by: &HashMap<String, Option<Rc<MigSaved>>>, param: &Value, one: &mut Map<String, Value>, where_said: &str) -> bool {
    if text_at(param, "type") != PARAM_MIG_PLAN {
        return false;
    }
    let pid = text_of(param.get("id").unwrap_or(&Value::Null));
    let plan_said = param.get("plan").filter(|value| truthy(Some(value))).cloned();
    match mig_by.get(&pid).cloned().flatten() {
        None => {
            one.insert("name".into(), json!(plan_said.as_ref().map(text_of).unwrap_or_default()));
            one.insert("isMissing".into(), json!(true));
            one.insert("binding".into(), json!(if plan_said.is_some() { "missing" } else { "none" }));
            let (kind, message) = match &plan_said {
                Some(plan) => ("binding-missing", format!("the migration plan {} the parameter {pid} is bound to is gone: bind it to another, or localize what the actions take from it", python_str(Some(plan)))),
                None => ("binding-none", format!("the parameter {pid} is bound to no migration plan")),
            };
            let said = dmt_core::plan::depend::abnormal(kind, "none", &message, vec![("param", json!(pid))]);
            base.abnormal_add(said, where_said);
        }
        Some(mig) => {
            one.insert("name".into(), json!(mig.name));
            one.insert("isExample".into(), json!(dmt_core::workspace::folder_is_example(&mig.partition)));
            one.insert("source".into(), json!(mig.database_of("source")));
            one.insert("target".into(), json!(mig.database_of("target")));
            one.insert("tableMapCount".into(), json!(list_at(&mig.data, "tableMapList").len()));
            one.insert("choiceMapCount".into(), json!(list_at(&mig.data, "choiceMapList").len()));
            one.insert("version".into(), mig.version.clone());
            one.insert("binding".into(), json!("bound"));
        }
    }
    true
}

/// what a bound database parameter is reached through, and its workers
fn through_describe(store: &Store, base: &mut TableResolver, param: &Value, one: &mut Map<String, Value>, database: &Value, where_said: &str) {
    let pid = text_of(param.get("id").unwrap_or(&Value::Null));
    let database_id = text_at(database, "id").to_string();
    if truthy(param.get("pool")) {
        let pool_id = text_of(&param["pool"]);
        match store.find("pool", &pool_id).filter(|pool| pool.get("database").map(text_of).as_deref() == Some(database_id.as_str())) {
            None => {
                let said = dmt_core::plan::depend::abnormal("through-missing", "run", &format!("the pool {pool_id} the parameter {pid} is reached through is gone, or reaches another database"), vec![("param", json!(pid))]);
                base.unrunnable(&pid, said, where_said);
            }
            Some(pool) => {
                one.insert("throughName".into(), pool.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(pool_id)));
                one.insert("throughPath".into(), json!(format!("/pool/{pool_id}")));
            }
        }
    } else {
        let connection_id = [param.get("connection"), database.get("connection")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let connection = if connection_id.is_empty() { None } else { store.find("connection", &connection_id) };
        let name = one.get("name").map(text_of).unwrap_or_default();
        if connection_id.is_empty() {
            let said = dmt_core::plan::depend::abnormal("through-missing", "run", &format!("the database {name} is reached through no connection: bind one to it, or name one here"), vec![("param", json!(pid))]);
            base.unrunnable(&pid, said, where_said);
        } else if connection.is_none() || !list_at(database, "connectionList").iter().any(|one| text_of(one) == connection_id) {
            let said = dmt_core::plan::depend::abnormal("through-missing", "run", &format!("the connection {connection_id} the parameter {pid} is reached through is gone, or reaches {name} no more"), vec![("param", json!(pid))]);
            base.unrunnable(&pid, said, where_said);
        } else if let Some(connection) = connection {
            one.insert("connection".into(), json!(connection_id));
            one.insert("throughName".into(), connection.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(connection_id)));
            one.insert("throughPath".into(), json!(format!("/connection/{connection_id}")));
            one.insert("isConnectionDefault".into(), json!(!truthy(param.get("connection"))));
        }
    }
    // its workers when the plan runs: each connection it is reached through, so many times at once
    let pool_found = if truthy(param.get("pool")) { store.find("pool", &text_of(&param["pool"])) } else { None };
    let per = param.get("workerPerConnection").filter(|one| truthy(Some(one))).and_then(Value::as_i64).or_else(|| pool_found.as_ref().and_then(|pool| pool.get("workerPerConnection")).filter(|one| truthy(Some(one))).and_then(Value::as_i64)).unwrap_or(1);
    let connection_count = if truthy(param.get("pool")) { pool_found.as_ref().map(|pool| list_at(&Value::Object(pool.clone()), "connectionList").len()).unwrap_or(0) as i64 } else if one.contains_key("connection") { 1 } else { 0 };
    one.insert("worker".into(), json!({ "connectionCount": connection_count, "perConnection": per, "count": connection_count * per, "isOwn": truthy(param.get("workerPerConnection")) }));
}

fn python_str(value: Option<&Value>) -> String {
    dmt_core::plan::table::python_str(value)
}

/// what a rule being compiled reaches of the resolver: its problems, what it misses, its maps, its tables
struct Host<'r, 'a> {
    resolver: &'r mut PlanResolver<'a>,
}

impl RuleHost for Host<'_, '_> {
    fn problem_add(&mut self, level: &str, column: &str, message: &str) {
        let at = format!("{} · {column}", self.resolver.where_now);
        self.resolver.base.problem(level, &at, message, vec![]);
    }

    fn missing_add(&mut self, kind: &str, at: &str, message: &str, detail: Map<String, Value>) {
        self.resolver.base.missing(kind, at, message, detail);
    }

    fn choice_map_get(&mut self, reference: &Value) -> (Option<Value>, String) {
        self.resolver.choice_map_get(reference)
    }

    fn table_get(&mut self, side: &str, logical: &str) -> Option<Value> {
        let param = self.resolver.base.now.get("param").and_then(|one| one.get(side)).map(text_of).unwrap_or_default();
        let found = self.resolver.base.table_read(&param, logical)?;
        Some(self.resolver.base.readable_of(&param, &found))
    }

    fn effect_set(&mut self, effect: &str) {
        self.resolver.base.now.insert("effect".into(), json!(effect));
    }

    fn abnormal_count(&self) -> usize {
        self.resolver.base.abnormal_list.len()
    }

    fn abnormal_last_since(&self, before: usize) -> Option<Value> {
        if self.resolver.base.abnormal_list.len() > before { self.resolver.base.abnormal_list.last().cloned() } else { None }
    }
}

fn read_of(table: &Value, logical: &str, is_name_wanted: bool) -> Value {
    let column = list_at(table, "columnList").iter().find(|one| text_at(one, "logical") == logical).cloned().unwrap_or_else(|| json!({}));
    let is_lookup = is_lookup_type(text_at(&column, "type"));
    let mut out = Map::new();
    out.insert("logical".into(), json!(logical));
    out.insert("isLookup".into(), json!(is_lookup));
    if is_name_wanted && is_lookup {
        out.insert("isNameWanted".into(), json!(true));
    }
    Value::Object(out)
}

/// the columns read of each side: those a rule compares (a lookup with its name where a rule wants it), those
/// a pipeline looks at beside its value, those of the key, those of the filter
fn read_list_of(spec: &Map<String, Value>, source_table: &Value, target_table: &Value) -> (Vec<Value>, Vec<Value>) {
    let mut wanted: [Vec<(String, bool)>; 2] = [Vec::new(), Vec::new()];
    let mut add = |side: usize, logical: Option<&Value>, is_name: bool| {
        let Some(logical) = logical.filter(|one| truthy(Some(one))).map(text_of) else { return };
        match wanted[side].iter_mut().find(|(one, _)| *one == logical) {
            Some((_, said)) => *said = *said || is_name,
            None => wanted[side].push((logical, is_name)),
        }
    };
    for column in spec.get("columnList").and_then(Value::as_array).into_iter().flatten() {
        if text_at(column, "judge") == "ignore" {
            continue;
        }
        let lookup = column.get("lookup").cloned().unwrap_or_else(|| json!({}));
        let is_name = text_at(&lookup, "by") == "name" || truthy(lookup.get("isNameChecked"));
        add(0, column.get("source"), is_name);
        add(1, column.get("target"), is_name);
        let named = match column.get("match") {
            Some(_) => pipeline_column_list(column),
            None => [step_list_column_list(list_at(column, "stepList")), step_list_column_list(list_at(column, "targetStepList"))],
        };
        for (side, list) in named.iter().enumerate() {
            for logical in list {
                add(side, Some(&json!(logical)), false);
            }
        }
    }
    for one in spec.get("identify").map(|identify| list_at(identify, "columnList").to_vec()).unwrap_or_default() {
        add(0, one.get("source"), false);
        add(1, one.get("target"), false);
        for logical in step_list_column_list(list_at(&one, "stepList")) {
            add(0, Some(&json!(logical)), false);
        }
    }
    for logical in filter_column_list(spec.get("filter").unwrap_or(&Value::Null)) {
        add(0, Some(&json!(logical)), false);
    }
    for logical in filter_column_list(spec.get("targetFilter").unwrap_or(&Value::Null)) {
        add(1, Some(&json!(logical)), false);
    }
    let known = |table: &Value| list_at(table, "columnList").iter().map(|column| text_at(column, "logical").to_string()).collect::<Vec<_>>();
    let (source_known, target_known) = (known(source_table), known(target_table));
    let source = wanted[0].iter().filter(|(logical, _)| source_known.contains(logical) && logical != text_at(source_table, "primaryId")).map(|(logical, is_name)| read_of(source_table, logical, *is_name)).collect();
    let target = wanted[1].iter().filter(|(logical, _)| target_known.contains(logical) && logical != text_at(target_table, "primaryId")).map(|(logical, is_name)| read_of(target_table, logical, *is_name)).collect();
    (source, target)
}

/// the type list said in a problem
pub fn param_type_list_text() -> String {
    python_list(&PARAM_TYPE_LIST)
}

/// the sides an action names
pub fn side_list() -> [&'static str; 2] {
    SIDE_LIST
}
