//! Resolving a plan against what it depends on (doc/dmt_core_plan.md#resolving), whatever kind of plan it is,
//! as python resolves it (`dmt/plan/plan_resolve.py`): its database parameters followed, its own tables looked
//! up, what each of its users expects of what it reads held against what it reads now, every table held
//! against its database as read. A kind of plan resolves what is its own on top of it (rust-check `resolve.rs`).
//!
//! What the plan says wrongly itself is a problem ({ level, where, message }); what is not found as expected an
//! abnormality besides, said as a warning; never an error.

use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, HashMap};

use dmt_base::value::{list_at, text_at, text_of, truthy};

use super::depend::{SIDE_LIST, abnormal, column_change_list};
use super::table::{PlanTableSet, difference_text, table_difference, table_label, version_get, version_latest};
use crate::fileio::hash_data;
use crate::resource::Store;
use crate::schema::{SchemaIndex, reading_active};

/// The definitions of a database parameter, what a form offers of it: the plan's own tables and option sets
/// assumed to be in it (local), over the active reading of the database it is bound to (external): { schema,
/// tableTime, tableFrom, choiceFrom, meta }. None when there is neither
pub fn definition_merge(external: Option<&Value>, local_table: &[Value], local_choice: &[Value]) -> Option<Value> {
    if external.is_none() && local_table.is_empty() && local_choice.is_empty() {
        return None;
    }
    let empty = json!({});
    let read = external.unwrap_or(&empty);
    let schema = read.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let table_set: Vec<&str> = local_table.iter().map(|one| text_at(one, "logical")).collect();
    let choice_set: Vec<&str> = local_choice.iter().map(|one| text_at(one, "name")).collect();
    let mut table_list: Vec<Value> = list_at(&schema, "tableList").iter().filter(|one| !table_set.contains(&text_at(one, "logical"))).cloned().collect();
    table_list.extend(local_table.iter().cloned());
    let mut choice_list: Vec<Value> = list_at(&schema, "choiceList").iter().filter(|one| !choice_set.contains(&text_at(one, "name"))).cloned().collect();
    choice_list.extend(local_choice.iter().cloned());
    let read_from = read.get("tableFrom").and_then(Value::as_object).cloned().unwrap_or_default();
    let mut table_from: Map<String, Value> = read_from.iter().filter(|(key, _)| !table_set.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
    for one in local_table {
        let logical = text_at(one, "logical").to_string();
        let is_read = read_from.contains_key(&logical);
        table_from.insert(logical, json!({ "isPlan": true, "tableId": one.get("tableId"), "version": one.get("version"), "isRead": is_read }));
    }
    let mut choice_from: Map<String, Value> = read.get("choiceFrom").and_then(Value::as_object).into_iter().flatten().filter(|(key, _)| !choice_set.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
    for one in local_choice {
        let mut said = Map::new();
        said.insert("isPlan".into(), json!(true));
        if let Some(from) = one.get("from").and_then(Value::as_object) {
            said.extend(from.clone());
        }
        choice_from.insert(text_at(one, "name").to_string(), Value::Object(said));
    }
    let meta_read = read.get("meta").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let mut plan_part: Vec<Value> = local_table.iter().map(|one| json!([one["logical"], one.get("tableId"), one.get("version")])).collect();
    plan_part.extend(local_choice.iter().map(|one| json!([one["name"], one.get("from").and_then(|from| from.get("time"))])));
    let count_of = |key: &str| meta_read.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0));
    let meta = json!({
        "hash": hash_data(&json!({ "read": meta_read.get("hash"), "plan": plan_part })),
        "time": meta_read.get("time"), "tableCount": table_list.len(), "choiceCount": choice_list.len(), "canvasCount": count_of("canvasCount"),
        "readTableCount": count_of("tableCount"), "readChoiceCount": count_of("choiceCount"),
        "planTableCount": local_table.len(), "planChoiceCount": local_choice.len(), "isBound": external.is_some(),
    });
    let table_time: Map<String, Value> = read.get("tableTime").and_then(Value::as_object).into_iter().flatten().filter(|(key, _)| !table_set.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
    let mut merged = schema.as_object().cloned().unwrap_or_default();
    merged.insert("tableList".into(), json!(table_list));
    merged.insert("choiceList".into(), json!(choice_list));
    Some(json!({ "schema": merged, "tableTime": table_time, "tableFrom": table_from, "choiceFrom": choice_from, "meta": meta }))
}

/// a plan against what it is given: its database parameters followed, its own tables looked up, what a user
/// of them expects held against them. who: how an abnormality names who meets it (action, map); who_word:
/// how a message says it
pub struct TableResolver<'a> {
    pub store: &'a Store,
    pub who: &'static str,
    pub who_word: &'static str,
    pub param_list: Vec<Value>,
    pub param_by_id: Map<String, Value>,
    pub problem_list: Vec<Value>,
    pub abnormal_list: Vec<Value>,
    external_by: HashMap<String, Option<Value>>,
    external_index_by: HashMap<String, Option<SchemaIndex>>,
    pub tables: PlanTableSet,
    pub choice_list: Vec<Value>,
    definition_by: HashMap<String, Option<Value>>,
    reading_by: HashMap<String, Option<Value>>,
    /// the tables the users read (by table, the versions read), and those their lookups refer to
    pub table_used: BTreeMap<String, BTreeMap<i64, Value>>,
    pub table_referred: Map<String, Value>,
    /// a parameter its users cannot run through, and why
    pub param_unrunnable: Map<String, Value>,
    /// the user being resolved (who meets an abnormality): { id, name, expect, effect, param, logical, tableId }
    pub now: Map<String, Value>,
    pub left_out_why: String,
    /// tables of a database known otherwise than by its reading, as a kind of plan knows them (a check plan,
    /// through the migration plans it is given): [{ database, plan, planName, side, tableList }], in order
    pub elsewhere: Vec<Value>,
}

impl<'a> TableResolver<'a> {
    pub fn new(store: &'a Store, who: &'static str, who_word: &'static str, param_list: &[Value], table_list: &[Value], choice_list: &[Value]) -> TableResolver<'a> {
        let param_list: Vec<Value> = param_list.to_vec();
        let param_by_id: Map<String, Value> = param_list.iter().map(|one| (text_of(one.get("id").unwrap_or(&Value::Null)), one.clone())).collect();
        let mut out = TableResolver {
            store,
            who,
            who_word,
            param_list,
            param_by_id,
            problem_list: Vec::new(),
            abnormal_list: Vec::new(),
            external_by: HashMap::new(),
            external_index_by: HashMap::new(),
            tables: PlanTableSet::default(),
            choice_list: Vec::new(),
            definition_by: HashMap::new(),
            reading_by: HashMap::new(),
            table_used: BTreeMap::new(),
            table_referred: Map::new(),
            param_unrunnable: Map::new(),
            now: Map::new(),
            left_out_why: String::new(),
            elsewhere: Vec::new(),
        };
        out.tables_set(table_list, choice_list);
        out
    }

    /// the plan's own tables and option sets, as they are now (again after one is taken into the plan)
    pub fn tables_set(&mut self, table_list: &[Value], choice_list: &[Value]) {
        self.tables = PlanTableSet::new(table_list);
        self.choice_list = choice_list.iter().filter(|one| one.is_object() && truthy(one.get("name"))).cloned().collect();
        self.definition_by.clear();
        self.reading_by.clear();
    }

    /// who meets an abnormality now: { action, actionName } or { map, mapName }
    pub fn who_detail(&self) -> Vec<(String, Value)> {
        vec![(self.who.to_string(), self.now.get("id").cloned().unwrap_or(Value::Null)), (format!("{}Name", self.who), self.now.get("name").cloned().unwrap_or(Value::Null))]
    }

    pub fn problem(&mut self, level: &str, where_said: &str, message: &str, extra: Vec<(&str, Value)>) {
        let mut one = Map::new();
        one.insert("level".into(), json!(level));
        one.insert("where".into(), json!(where_said));
        one.insert("message".into(), json!(message));
        for (key, value) in extra {
            one.insert(key.into(), value);
        }
        self.problem_list.push(Value::Object(one));
    }

    /// an abnormality met: kept, and said as a warning where it is
    pub fn abnormal_add(&mut self, one: Value, where_said: &str) {
        let mut kept = one.as_object().cloned().unwrap_or_default();
        kept.insert("where".into(), json!(where_said));
        self.abnormal_list.push(Value::Object(kept));
        let kind = one["kind"].clone();
        self.problem("warning", where_said, text_at(&one, "message"), vec![("abnormal", kind)]);
    }

    /// an abnormality of who is resolved now: what is said of it, and who meets it
    pub fn abnormal_of_now(&self, kind: &str, effect: &str, message: &str, mut detail: Vec<(&str, Value)>) -> Value {
        let who = self.who_detail();
        let mut out = abnormal(kind, effect, message, std::mem::take(&mut detail));
        if let Value::Object(map) = &mut out {
            for (key, value) in who {
                if !value.is_null() {
                    map.insert(key, value);
                }
            }
        }
        out
    }

    pub fn error_count(&self) -> usize {
        self.problem_list.iter().filter(|one| text_at(one, "level") == "error").count()
    }

    // ----- database parameters

    /// the active reading of the database a parameter is bound to; None when it is bound to none, or nothing
    /// was read of it
    pub fn external(&mut self, param_id: &str) -> Option<Value> {
        if !self.external_by.contains_key(param_id) {
            let param = self.param_by_id.get(param_id).cloned().unwrap_or(Value::Null);
            let database_id = if text_at(&param, "type") == "database" { param.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default() } else { String::new() };
            let mut found = None;
            if !database_id.is_empty() && self.store.find("database", &database_id).is_some() {
                found = reading_active(&self.store.workspace, &database_id).ok();
                if let Some(read) = &found {
                    let schema = read.get("schema").cloned().unwrap_or(Value::Null);
                    if list_at(&schema, "tableList").is_empty() && list_at(&schema, "choiceList").is_empty() {
                        found = None;
                    }
                }
            }
            self.external_by.insert(param_id.to_string(), found);
        }
        self.external_by[param_id].clone()
    }

    pub fn external_index(&mut self, param_id: &str) -> Option<&SchemaIndex> {
        if !self.external_index_by.contains_key(param_id) {
            let index = self.external(param_id).map(|read| SchemaIndex::new(&read["schema"]));
            self.external_index_by.insert(param_id.to_string(), index);
        }
        self.external_index_by[param_id].as_ref()
    }

    /// a table of the plan as rows of it are read: what its database as read says no row answers marked so on
    /// its columns of the same name; the definition itself when nothing is to be marked
    pub fn readable_of(&mut self, param_id: &str, definition: &Value) -> Value {
        let logical = text_at(definition, "logical").to_string();
        let unreadable: Vec<String> = self
            .external_index(param_id)
            .and_then(|index| index.table(&logical))
            .map(|read| list_at(read, "columnList").iter().filter(|one| one.get("isValidForRead") == Some(&Value::Bool(false))).map(|one| text_at(one, "logical").to_string()).collect())
            .unwrap_or_default();
        let column_list = list_at(definition, "columnList");
        if !column_list.iter().any(|one| unreadable.iter().any(|name| name == text_at(one, "logical")) && one.get("isValidForRead") != Some(&Value::Bool(false))) {
            return definition.clone();
        }
        let mut out = definition.clone();
        out["columnList"] = json!(column_list
            .iter()
            .map(|one| {
                if unreadable.iter().any(|name| name == text_at(one, "logical")) {
                    let mut column = one.clone();
                    column["isValidForRead"] = json!(false);
                    column
                } else {
                    one.clone()
                }
            })
            .collect::<Vec<_>>());
        out
    }

    pub fn choice_list_of(&self, param_id: &str) -> Vec<Value> {
        self.choice_list.iter().filter(|one| one.get("param").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default() == param_id).cloned().collect()
    }

    /// the tables and option sets of a database parameter, what a form offers: the plan's own over the active
    /// reading of its database; None when there is neither
    pub fn definition(&mut self, param_id: &str) -> Option<Value> {
        if !self.definition_by.contains_key(param_id) {
            let param = self.param_by_id.get(param_id).cloned().unwrap_or(Value::Null);
            let found = if text_at(&param, "type") == "database" {
                let external = self.external(param_id);
                definition_merge(external.as_ref(), &self.tables.definition_list(param_id), &self.choice_list_of(param_id))
            } else {
                None
            };
            self.definition_by.insert(param_id.to_string(), found);
        }
        self.definition_by[param_id].clone()
    }

    /// What is of concern of a database parameter: its definitions narrowed by the scopes it names (rust-core
    /// `scope.rs` reading_scoped). A scope that is gone, or keeps nothing, narrows nothing: said (lostList),
    /// never an empty side
    pub fn reading(&mut self, param_id: &str) -> Option<Value> {
        if !self.reading_by.contains_key(param_id) {
            let param = self.param_by_id.get(param_id).cloned().unwrap_or(Value::Null);
            let found = self.definition(param_id).map(|read| {
                let table_ref = param.get("tableScope").filter(|one| truthy(Some(one))).cloned();
                let choice_ref = param.get("choiceScope").filter(|one| truthy(Some(one))).cloned();
                if table_ref.is_none() && choice_ref.is_none() {
                    let schema = read["schema"].clone();
                    let table_count = list_at(&schema, "tableList").len();
                    let choice_count = list_at(&schema, "choiceList").len();
                    let mut out = read.as_object().cloned().unwrap_or_default();
                    out.insert("concern".into(), json!({ "tableTotal": table_count, "choiceTotal": choice_count, "tableCount": table_count, "choiceCount": choice_count }));
                    out.insert("problemList".into(), json!([]));
                    out.insert("lostList".into(), json!([]));
                    return Value::Object(out);
                }
                self.reading_scoped(&read, table_ref, choice_ref)
            });
            self.reading_by.insert(param_id.to_string(), found);
        }
        self.reading_by[param_id].clone()
    }

    fn reading_scoped(&self, read: &Value, mut table_ref: Option<Value>, choice_ref: Option<Value>) -> Value {
        let scoped = |table: Option<&Value>, choice: Option<&Value>| -> Value {
            crate::scope::reading_scoped(self.store, read, table, choice).unwrap_or_else(|error| {
                let mut out = read.as_object().cloned().unwrap_or_default();
                out.insert("concern".into(), json!({}));
                out.insert("problemList".into(), json!([{ "level": "error", "message": error.message }]));
                Value::Object(out)
            })
        };
        let has_error = |one: &Value| list_at(one, "problemList").iter().any(|each| text_at(each, "level") == "error");
        let mut found = scoped(table_ref.as_ref(), choice_ref.as_ref());
        let mut lost: Vec<(&str, Value)> = Vec::new();
        if has_error(&found) {
            if let Some(reference) = table_ref.clone().filter(|reference| has_error(&scoped(Some(reference), None))) {
                lost.push(("tableScope", reference));
                table_ref = None;
                found = scoped(None, choice_ref.as_ref());
            }
            if let Some(reference) = choice_ref.clone().filter(|_| has_error(&found)) {
                lost.push(("choiceScope", reference));
                found = scoped(table_ref.as_ref(), None);
            }
        }
        for (key, reference) in &lost {
            let mut said = reference.as_object().cloned().unwrap_or_default();
            said.insert("isMissing".into(), json!(true));
            if !found.get("concern").is_some_and(Value::is_object) {
                found["concern"] = json!({});
            }
            found["concern"][*key] = Value::Object(said);
        }
        found["lostList"] = json!(lost.iter().map(|(key, reference)| json!([key, reference])).collect::<Vec<_>>());
        found
    }

    fn reading_has_table(&mut self, param_id: &str, logical: &str) -> Option<bool> {
        let reading = self.reading(param_id)?;
        Some(list_at(&reading["schema"], "tableList").iter().any(|one| text_at(one, "logical") == logical))
    }

    /// the parameters with what each stands for, what is not as expected said: a database with its definitions
    /// and what of them is of concern; another type as the kind of plan describes it (other); what a bound
    /// database parameter is reached through, as the kind of plan says it (through)
    pub fn param_describe_list(&mut self, other: &mut dyn FnMut(&mut TableResolver<'a>, &Value, &mut Map<String, Value>, &str) -> bool, through: &mut dyn FnMut(&mut TableResolver<'a>, &Value, &mut Map<String, Value>, &Value, &str), type_list: &[&str]) -> Vec<Value> {
        let mut out = Vec::new();
        for param in self.param_list.clone() {
            let pid = text_of(param.get("id").unwrap_or(&Value::Null));
            let where_said = format!("parameter {pid}");
            let mut one = param.as_object().cloned().unwrap_or_default();
            if text_at(&param, "type") == "database" {
                let database_id = param.get("database").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default();
                let database = if database_id.is_empty() { None } else { self.store.find("database", &database_id) };
                if database_id.is_empty() {
                    one.insert("name".into(), json!(""));
                    one.insert("binding".into(), json!("none"));
                    let said = abnormal("binding-none", "run", &format!("the parameter {pid} is bound to no database: bind it to one to run what reads through it"), vec![("param", json!(pid))]);
                    self.unrunnable(&pid, said, &where_said);
                } else if let Some(database) = database {
                    let database = self.store.database_describe(database);
                    one.insert("name".into(), database.get("name").filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| database["id"].clone()));
                    one.insert("isExample".into(), json!(truthy(database.get("isExample"))));
                    one.insert("api".into(), database.get("api").cloned().unwrap_or(Value::Null));
                    one.insert("binding".into(), json!("bound"));
                    through(self, &param, &mut one, &database, &where_said);
                } else {
                    one.insert("name".into(), json!(database_id));
                    one.insert("binding".into(), json!("missing"));
                    one.insert("isMissing".into(), json!(true));
                    let said = abnormal(
                        "binding-missing",
                        "run",
                        &format!("the database {database_id} the parameter {pid} is bound to is gone: bind it to another"),
                        vec![("param", json!(pid)), ("expected", json!({ "database": database_id }))],
                    );
                    self.unrunnable(&pid, said, &where_said);
                }
                let definition = self.definition(&pid);
                let meta = definition.as_ref().and_then(|one| one.get("meta")).cloned().unwrap_or_else(|| json!({}));
                let reading = self.reading(&pid);
                let mut read_said: Map<String, Value> = ["time", "tableCount", "choiceCount", "canvasCount", "hash", "readTableCount", "readChoiceCount", "planTableCount", "planChoiceCount"]
                    .iter()
                    .map(|key| (key.to_string(), meta.get(*key).cloned().unwrap_or(Value::Null)))
                    .collect();
                read_said.insert("isRead".into(), json!(self.external(&pid).is_some()));
                one.insert("reading".into(), Value::Object(read_said));
                one.insert("planTable".into(), json!({ "tableCount": self.tables.of_param(&pid).len(), "choiceCount": self.choice_list_of(&pid).len() }));
                one.insert("concern".into(), reading.as_ref().and_then(|one| one.get("concern")).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "tableCount": 0, "tableTotal": 0, "choiceCount": 0, "choiceTotal": 0 })));
                for pair in reading.as_ref().map(|one| list_at(one, "lostList").to_vec()).unwrap_or_default() {
                    let key = text_of(&pair[0]);
                    let reference = &pair[1];
                    let word = if key == "tableScope" { "tables" } else { "option sets" };
                    let said = abnormal(
                        "scope-missing",
                        "none",
                        &format!("the scope of its {word} of concern is gone or keeps nothing: it narrows nothing"),
                        vec![("param", json!(pid)), ("scope", reference.get("scope").cloned().unwrap_or(Value::Null)), ("expected", reference.clone())],
                    );
                    self.abnormal_add(said, &where_said);
                }
                for said in reading.as_ref().map(|one| list_at(one, "problemList").to_vec()).unwrap_or_default() {
                    let level = text_at(&said, "level");
                    let level = if level == "error" { "warning" } else { level };
                    self.problem(level, &where_said, text_at(&said, "message"), vec![]);
                }
            } else if !other(self, &param, &mut one, &where_said) {
                self.problem("error", &where_said, &format!("a parameter is one of {}", super::table::python_list(type_list)), vec![]);
            }
            out.push(Value::Object(one));
        }
        out
    }

    pub fn unrunnable(&mut self, pid: &str, one: Value, where_said: &str) {
        if !self.param_unrunnable.contains_key(pid) {
            self.param_unrunnable.insert(pid.to_string(), one["message"].clone());
        }
        self.abnormal_add(one, where_said);
    }

    // ----- what a user names

    /// A table of the plan a user reads, and the version it reads: ({ param, database, databaseName, table,
    /// tableId, version, versionCount, from }, the definition of that version). None when it cannot be found
    pub fn table_side(&mut self, reference: Option<&Value>, side: &str, where_said: &str) -> Option<(Value, Value)> {
        let expected = self.now.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let table_id = reference.and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let Some(table) = self.tables.get(&table_id).cloned() else {
            let label = [expected.get("name"), expected.get("logical")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| table_id.clone());
            let said = self.abnormal_of_now(
                "table-missing",
                "action",
                &format!("the {side} table {label} is not a table of the plan: point the {} at one of its tables", self.who_word),
                vec![
                    ("side", json!(side)),
                    ("tableId", if table_id.is_empty() { Value::Null } else { json!(table_id) }),
                    ("table", expected.get("logical").filter(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null)),
                    ("expected", if truthy(Some(&expected)) { expected.clone() } else { Value::Null }),
                ],
            );
            self.abnormal_add(said, where_said);
            return None;
        };
        let version_said = reference.and_then(|one| one.get("version")).cloned();
        let Some(version) = version_get(&table, version_said.as_ref()).cloned() else {
            let latest_logical = version_latest(&table)["definition"].get("logical").cloned().unwrap_or(Value::Null);
            let said = self.abnormal_of_now(
                "version-missing",
                "action",
                &format!("the {side} table {} has no version {}: point the {} at one of its versions", table_label(&table, None), super::table::python_str(version_said.as_ref()), self.who_word),
                vec![
                    ("side", json!(side)),
                    ("tableId", table["id"].clone()),
                    ("table", latest_logical),
                    ("version", version_said.clone().unwrap_or(Value::Null)),
                    ("param", table["param"].clone()),
                    ("expected", if truthy(Some(&expected)) { expected.clone() } else { Value::Null }),
                ],
            );
            self.abnormal_add(said, where_said);
            return None;
        };
        let definition = version["definition"].clone();
        let pid = text_at(&table, "param").to_string();
        let param = self.param_by_id.get(&pid).cloned();
        if param.as_ref().is_none_or(|one| text_at(one, "type") != "database") {
            let message = format!("the {side} table {} is assumed to be in {}, which is no database parameter of the plan", table_label(&table, Some(&version)), if pid.is_empty() { "nothing" } else { &pid });
            self.problem("error", where_said, &message, vec![]);
            return None;
        }
        let param = param.unwrap_or(Value::Null);
        let number = version["number"].as_i64().unwrap_or(0);
        self.table_used.entry(text_at(&table, "id").to_string()).or_default().insert(number, definition.clone());
        let logical = text_at(&definition, "logical").to_string();
        if self.reading_has_table(&pid, &logical) == Some(false) {
            let scope = self.reading(&pid).and_then(|one| one.get("concern").and_then(|concern| concern.get("tableScope")).cloned()).unwrap_or_else(|| json!({}));
            let scope_said = ["text", "name", "scope"].iter().filter_map(|key| scope.get(*key)).find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            self.problem("warning", where_said, &format!("the table {logical} is not among the tables of concern of the parameter {pid}: its scope {scope_said} leaves it out"), vec![]);
        }
        let database_id = param.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let database = self.store.find("database", &database_id).map(Value::Object).unwrap_or_else(|| json!({}));
        let database_name = [database.get("name"), param.get("database")].into_iter().flatten().find(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(pid));
        let mut table_said = Map::new();
        for key in ["logical", "name", "entitySet", "primaryId", "primaryName"] {
            table_said.insert(key.into(), definition.get(key).cloned().unwrap_or(Value::Null));
        }
        let info = json!({
            "param": pid, "database": param.get("database"), "databaseName": database_name, "table": table_said, "tableId": table["id"], "version": number,
            "versionCount": list_at(&table, "versionList").len(), "from": table.get("from"),
        });
        Some((info, definition))
    }

    /// a table of a database known otherwise than by its reading (elsewhere): its latest version, said where it
    /// came from; None when nothing knows it
    pub fn table_elsewhere(&self, database_id: &str, logical: &str) -> Option<(Value, Value)> {
        for one in &self.elsewhere {
            if text_at(one, "database") != database_id {
                continue;
            }
            let tables = PlanTableSet::new(list_at(one, "tableList"));
            if let Some(found) = tables.find(text_at(one, "side"), logical) {
                let latest = version_latest(found);
                let from = json!({ "kind": "mig-plan", "plan": one["plan"], "planName": one["planName"], "table": found["id"], "tableName": table_label(found, Some(latest)),
                                   "version": latest["number"], "time": crate::ids::time_now() });
                return Some((latest["definition"].clone(), from));
            }
        }
        None
    }

    /// a table of the plan assumed to be in a parameter, found by its logical name: the table a lookup refers to
    pub fn table_read(&mut self, param_id: &str, logical: &str) -> Option<Value> {
        let found = self.tables.find(param_id, logical)?.clone();
        let definition = version_latest(&found)["definition"].clone();
        self.table_referred.insert(text_at(&found, "id").to_string(), definition.clone());
        Some(definition)
    }

    /// the option sets of the plan's own assumed to be in a parameter, by name
    pub fn choice_by(&self, param_id: &str) -> Map<String, Value> {
        self.choice_list_of(param_id).into_iter().map(|one| (text_at(&one, "name").to_string(), one)).collect()
    }

    /// every table of the plan a user reads (or a lookup refers to) held against its database as read, by its
    /// logical name: { tableId: { state, …difference, text } }. user_by_table: { tableId: [(id, name)] }
    pub fn table_state_check(&mut self, user_by_table: &Map<String, Value>) -> Map<String, Value> {
        let mut out = Map::new();
        for table in self.tables.table_list.clone() {
            let table_id = text_at(&table, "id").to_string();
            if !self.table_used.contains_key(&table_id) && !self.table_referred.contains_key(&table_id) {
                continue;
            }
            let param_id = text_at(&table, "param").to_string();
            let external = self.external(&param_id);
            let version_number = self.table_used.get(&table_id).and_then(|by| by.keys().max().copied()).unwrap_or_else(|| version_latest(&table)["number"].as_i64().unwrap_or(0));
            let definition = version_get(&table, Some(&json!(version_number))).unwrap_or_else(|| version_latest(&table))["definition"].clone();
            let logical = text_at(&definition, "logical").to_string();
            let Some(external) = external else {
                out.insert(table_id, json!({ "state": "unknown", "text": "" }));
                continue;
            };
            let read = self.external_index(&param_id).and_then(|index| index.table(&logical)).cloned();
            let mut found = table_difference(&definition, read.as_ref());
            found["text"] = json!(difference_text(&found));
            found["timeRead"] = external.get("meta").and_then(|meta| meta.get("time")).cloned().unwrap_or(Value::Null);
            out.insert(table_id.clone(), found.clone());
            let param = self.param_by_id.get(&param_id).cloned().unwrap_or(Value::Null);
            let database_id = param.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            let database = self.store.find("database", &database_id).and_then(|one| one.get("name").filter(|name| truthy(Some(name))).map(text_of)).unwrap_or_else(|| param_id.clone());
            let user_list: Vec<(Value, Value)> = match user_by_table.get(&table_id).and_then(Value::as_array) {
                Some(list) if !list.is_empty() => list.iter().map(|pair| (pair[0].clone(), pair[1].clone())).collect(),
                _ => vec![(json!(""), json!(""))],
            };
            for (uid, name) in user_list {
                let or_null = |value: &Value| if truthy(Some(value)) { value.clone() } else { Value::Null };
                let mut detail: Vec<(&str, Value)> = vec![("param", json!(param_id)), ("tableId", json!(table_id)), ("table", json!(logical)), ("version", json!(version_number))];
                let who_key = self.who;
                let who_name = format!("{}Name", self.who);
                let state = text_at(&found, "state").to_string();
                let where_said = format!("table {}", table_label(&table, None));
                let mut one = if state == "not-read" {
                    abnormal("table-not-read", "none", &format!("the table {logical} is not in {database} as read: not made there yet, or not read since. It is read from there when the plan runs"), std::mem::take(&mut detail))
                } else if state == "differs" {
                    detail.insert(0, ("found", found.clone()));
                    let message = format!("the table {logical} of the plan differs from {database} as read: {}", text_at(&found, "text"));
                    // python: found=found comes first among the details
                    abnormal("table-differs", "none", &message, std::mem::take(&mut detail))
                } else {
                    continue;
                };
                if let Value::Object(map) = &mut one {
                    if !or_null(&uid).is_null() {
                        map.insert(who_key.into(), uid.clone());
                    }
                    if !or_null(&name).is_null() {
                        map.insert(who_name, name.clone());
                    }
                }
                self.abnormal_add(one, &where_said);
            }
        }
        out
    }

    /// the columns a user expects, held against its tables as they are defined now: one there but not as
    /// expected is said, used still
    pub fn expect_check(&mut self, user: &Value, table_of: &Map<String, Value>, param_of: &Map<String, Value>, where_said: &str) {
        self.now.insert("param".into(), Value::Object(param_of.clone()));
        for side in SIDE_LIST {
            let expect = user.get("expect").and_then(|one| one.get(side)).cloned().unwrap_or_else(|| json!({}));
            let table_expected = expect.get("table").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let logical_now = text_at(&table_of[side], "logical").to_string();
            if truthy(table_expected.get("logical")) && text_at(&table_expected, "logical") != logical_now {
                let said = self.abnormal_of_now(
                    "table-changed",
                    "none",
                    &format!("the {side} table is {logical_now}, and the {} was written for {}", self.who_word, text_at(&table_expected, "logical")),
                    vec![
                        ("param", param_of[side].clone()),
                        ("side", json!(side)),
                        ("tableId", json!(user.get(side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default())),
                        ("table", json!(logical_now)),
                        ("expected", table_expected.clone()),
                        ("found", json!({ "logical": logical_now, "name": text_at(&table_of[side], "name") })),
                    ],
                );
                self.abnormal_add(said, where_said);
            }
            let column_by: Map<String, Value> = list_at(&table_of[side], "columnList").iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect();
            for (logical, expected) in expect.get("column").and_then(Value::as_object).cloned().unwrap_or_default() {
                let Some(found) = column_by.get(&logical) else { continue };
                let expected = if expected.is_null() { json!({}) } else { expected };
                let change_list = column_change_list(&expected, found);
                if change_list.is_empty() {
                    continue;
                }
                let said: Vec<String> = change_list
                    .iter()
                    .map(|one| {
                        let or_none = |value: &Value| if truthy(Some(value)) { dmt_base::value::py_str(value) } else { "none".into() };
                        format!("its {} {} → {}", text_at(one, "key"), or_none(&one["expected"]), or_none(&one["found"]))
                    })
                    .collect();
                let found_said: Map<String, Value> = ["name", "type", "choice", "targetList"].iter().filter_map(|key| found.get(*key).filter(|one| truthy(Some(one))).map(|value| (key.to_string(), value.clone()))).collect();
                let table_id = self.now.get("tableId").and_then(|one| one.get(side)).cloned().unwrap_or(Value::Null);
                let one = self.abnormal_of_now(
                    "column-changed",
                    "none",
                    &format!("the {side} column {logical} is not as expected: {}", said.join(", ")),
                    vec![
                        ("param", param_of[side].clone()),
                        ("side", json!(side)),
                        ("table", table_of[side].get("logical").cloned().unwrap_or(Value::Null)),
                        ("tableId", table_id),
                        ("column", json!(logical)),
                        ("expected", expected.clone()),
                        ("found", Value::Object(found_said)),
                        ("changeList", json!(change_list)),
                    ],
                );
                self.abnormal_add(one, &format!("{where_said} · {logical}"));
            }
        }
    }

    /// a dependency a user needs, not there: of a part of it (left out), of its key or of a condition of its
    /// rows (the user left out), of a part that uses nothing anyway (nothing left out)
    pub fn missing(&mut self, kind: &str, at: &str, message: &str, mut detail: Map<String, Value>) {
        let side = detail.remove("side").filter(|one| truthy(Some(one))).map(|one| text_of(&one));
        let param = detail.remove("param").filter(|one| truthy(Some(one)));
        let use_said = detail.remove("use").filter(|one| truthy(Some(one))).map(|one| text_of(&one));
        let is_ignored = detail.remove("isIgnored").is_some_and(|one| truthy(Some(&one)));
        let is_referred = detail.remove("isReferred").is_some_and(|one| truthy(Some(&one)));
        let effect = if matches!(use_said.as_deref(), Some("key") | Some("filter")) {
            "action".to_string()
        } else if is_ignored {
            "none".to_string()
        } else {
            self.now.get("effect").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "rule".into())
        };
        let side_param = side.as_ref().and_then(|side| self.now.get("param").and_then(|one| one.get(side)).cloned());
        let column = detail.remove("column").filter(|one| !one.is_null());
        let mut table = detail.remove("table").filter(|one| !one.is_null());
        if !is_referred {
            if let Some(side) = &side {
                if table.is_none() {
                    table = self
                        .now
                        .get("logical")
                        .and_then(|one| one.get(side))
                        .filter(|one| truthy(Some(one)))
                        .cloned()
                        .or_else(|| self.now.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).and_then(|one| one.get("logical")).cloned());
                }
                if !detail.contains_key("tableId") {
                    detail.insert("tableId".into(), self.now.get("tableId").and_then(|one| one.get(side)).cloned().unwrap_or(Value::Null));
                }
            }
        }
        let mut expected = None;
        if let (Some(column), Some(side)) = (&column, &side) {
            if !is_referred {
                expected = self.now.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("column")).and_then(|one| one.get(text_of(column))).filter(|one| truthy(Some(one))).cloned();
            }
        }
        let mut pair_list: Vec<(&str, Value)> = vec![
            ("param", param.or(side_param).unwrap_or(Value::Null)),
            ("side", side.clone().map(Value::from).unwrap_or(Value::Null)),
            ("table", table.unwrap_or(Value::Null)),
            ("column", column.unwrap_or(Value::Null)),
            ("expected", expected.unwrap_or(Value::Null)),
            ("use", use_said.map(Value::from).unwrap_or(Value::Null)),
            ("isReferred", if is_referred { json!(true) } else { Value::Null }),
        ];
        let who = self.who_detail();
        let mut one = abnormal(kind, &effect, message, std::mem::take(&mut pair_list));
        if let Value::Object(map) = &mut one {
            for (key, value) in who {
                if !value.is_null() {
                    map.insert(key, value);
                }
            }
            for (key, value) in detail {
                if !value.is_null() {
                    map.insert(key, value);
                }
            }
        }
        let name = self.now.get("name").filter(|one| truthy(Some(one))).or_else(|| self.now.get("id")).map(text_of).unwrap_or_default();
        self.abnormal_add(one, &format!("{} {name} · {at}", self.who_word));
    }

    /// whether what was met since abnormal_before leaves the user out (effect action)
    pub fn is_action_left_out(&self, abnormal_before: usize) -> bool {
        self.abnormal_list[abnormal_before..].iter().any(|one| text_at(one, "effect") == "action")
    }

    pub fn left_out(&mut self, abnormal_before: usize) {
        self.left_out_why = self.abnormal_list[abnormal_before..].iter().find(|one| text_at(one, "effect") == "action").map(|one| text_at(one, "message").to_string()).unwrap_or_default();
    }
}
