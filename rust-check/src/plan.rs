//! The check plan (doc/chk_impl.md#the-check-plan), as python keeps it (`dmt/check/check_plan.py`): a series of
//! check actions on the parameters the plan is given and the tables it holds, **one document kept in versions**
//! (rust-core `plan/document.rs`):
//!
//! ```text
//! {id}           check-plan        { format, name, description, note, paramList, tableList, choiceList,
//!                                    option, actionList, choiceMapList, timeCreated }
//! {id}.draft     check-plan-draft  what is changed and not saved yet
//! {id}.scope.{s} scope             a scope of the plan's own, kept beside its versions
//! ```
//!
//! A document of the format before the plan held its tables (`dmt.check-plan/2`) is python's to read: it
//! makes its tables first.

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::api::pass_on;
use dmt_core::plan::document::{PlanDocument, PlanKind, plan_move as plan_document_move, plan_record_sorted};
use dmt_core::plan::table::table_clean;
use dmt_core::resource::Store;
use dmt_core::workspace::folder_describe;

pub const KIND_PLAN: &str = "check-plan";
pub const KIND_DRAFT: &str = "check-plan-draft";
pub const PLAN_FORMAT: &str = "dmt.check-plan/3";
pub const DRAFT_FORMAT: &str = "dmt.check-plan-draft/1";
const ROOT_PATH: &str = "/check";

pub fn plan_path(pid: &str) -> String {
    format!("{ROOT_PATH}/plan/{pid}")
}

fn str_or_empty(value: Option<&Value>) -> Value {
    json!(value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default())
}

/// a plan as one document, its parts in their places (what is compared to say whether it changed)
pub fn document_of(data: &Value) -> Value {
    let empty = json!({});
    let data = if data.is_object() { data } else { &empty };
    let action_list: Vec<Value> = list_at(data, "actionList")
        .iter()
        .filter(|one| one.is_object() && truthy(one.get("id")))
        .map(|one| Value::Object(one.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect()))
        .collect();
    let mut choice_list: Vec<Value> = list_at(data, "choiceList").iter().filter(|one| one.is_object() && truthy(one.get("name"))).cloned().collect();
    choice_list.sort_by_key(|one| (one.get("param").filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default(), text_of(&one["name"])));
    let mut map_list: Vec<Value> = list_at(data, "choiceMapList").iter().filter(|one| one.is_object() && truthy(one.get("key"))).cloned().collect();
    map_list.sort_by_key(|one| text_of(&one["key"]));
    let mut out = Map::new();
    out.insert("format".into(), json!(PLAN_FORMAT));
    out.insert("name".into(), str_or_empty(data.get("name")));
    out.insert("description".into(), str_or_empty(data.get("description")));
    out.insert("note".into(), str_or_empty(data.get("note")));
    out.insert("paramList".into(), json!(list_at(data, "paramList").iter().filter(|one| one.is_object()).cloned().collect::<Vec<_>>()));
    out.insert("tableList".into(), json!(list_at(data, "tableList").iter().filter_map(table_clean).collect::<Vec<_>>()));
    out.insert("choiceList".into(), json!(choice_list));
    out.insert("option".into(), data.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
    out.insert("actionList".into(), json!(action_list));
    out.insert("choiceMapList".into(), json!(map_list));
    out.insert("timeCreated".into(), data.get("timeCreated").cloned().unwrap_or(Value::Null));
    if let Some(local) = data.get("local").filter(|one| truthy(Some(one))) {
        out.insert("local".into(), local.clone());
    }
    Value::Object(out)
}

/// a document of the format before the plan held its tables: an action naming { param, table }
pub fn is_before_tables(data: &Value) -> bool {
    truthy(data.get("local")) || list_at(data, "actionList").iter().any(|one| ["source", "target"].iter().any(|side| one.get(*side).is_some_and(|ref_| ref_.get("param").is_some())))
}

fn read_of(data: &Value) -> Result<Value> {
    let document = document_of(data);
    if is_before_tables(&document) {
        return Err(pass_on("a check plan of the format before it held its tables: python makes them"));
    }
    Ok(document)
}

pub static CHECK_PLAN: PlanKind = PlanKind { kind: KIND_PLAN, kind_draft: KIND_DRAFT, draft_format: DRAFT_FORMAT, word: "check plan", document_of, path_of: plan_path, read_of };

pub fn plan_open(store: &Store, pid: &str, version: &str) -> Result<PlanDocument> {
    PlanDocument::open(store, &CHECK_PLAN, pid, version)
}

/// a table of the plan in short, read as the document holds it: what the graph holds of them
fn table_summary_of(table: &Value) -> Value {
    let version_list: Vec<&Value> = list_at(table, "versionList").iter().filter(|one| one.is_object()).collect();
    let definition = version_list.last().and_then(|one| one.get("definition")).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    json!({ "id": table["id"], "param": str_or_empty(table.get("param")), "logical": str_or_empty(definition.get("logical")), "name": str_or_empty(definition.get("name")),
            "version": if version_list.is_empty() { 1 } else { version_list.len() } })
}

/// a plan in short, as the list shows it (nothing resolved)
pub fn plan_describe_short(store: &Store, plan: &PlanDocument) -> Value {
    let data = &plan.data;
    let action_list = list_at(data, "actionList");
    let table_list = list_at(data, "tableList");
    let mut out = Map::new();
    out.insert("id".into(), json!(plan.id));
    out.insert("name".into(), json!(Some(text_at(data, "name")).filter(|one| !one.is_empty()).unwrap_or(&plan.id)));
    out.insert("description".into(), json!(text_at(data, "description")));
    out.insert("note".into(), json!(text_at(data, "note")));
    out.extend(folder_describe(&plan.partition));
    out.insert("timeCreated".into(), data.get("timeCreated").cloned().unwrap_or(Value::Null));
    out.insert("paramList".into(), json!(list_at(data, "paramList")));
    out.insert("actionCount".into(), json!(action_list.len()));
    out.insert("actionDisabledCount".into(), json!(action_list.iter().filter(|one| truthy(one.get("isDisabled"))).count()));
    out.insert("choiceMapCount".into(), json!(list_at(data, "choiceMapList").len()));
    out.insert("tableCount".into(), json!(table_list.len()));
    out.insert("choiceCount".into(), json!(list_at(data, "choiceList").len()));
    out.insert("version".into(), plan.version_info(store));
    out.insert("tableSummaryList".into(), json!(table_list.iter().filter(|one| one.is_object() && truthy(one.get("id"))).map(table_summary_of).collect::<Vec<_>>()));
    Value::Object(out)
}

/// the plans in the order a person gave them: by data folder, by rank, those never moved after them
pub fn plan_list(store: &Store) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for record in plan_record_sorted(store, KIND_PLAN)? {
        let key = text_at(&record, "key").to_string();
        match plan_open(store, &key, "") {
            Ok(plan) => {
                let mut one = plan_describe_short(store, &plan);
                one["rank"] = record["rank"].clone();
                out.push(one);
            }
            Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
            Err(error) => {
                let mut one = Map::new();
                one.insert("id".into(), json!(key));
                one.insert("name".into(), json!(Some(text_at(&record, "name")).filter(|one| !one.is_empty()).unwrap_or(&key)));
                one.insert("problem".into(), json!(error.message));
                one.insert("rank".into(), record["rank"].clone());
                one.extend(folder_describe(text_at(&record, "partition")));
                out.push(Value::Object(one));
            }
        }
    }
    Ok(out)
}

/// the versions of a plan, the latest first, and the one read
pub fn plan_version_list(store: &Store, pid: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let mut version_list = plan.version_list(store);
    version_list.reverse();
    Ok(json!({ "versionList": version_list, "version": plan.version_info(store) }))
}

/// a plan put right before one, right after one, or last among the plans of its data folder
pub fn plan_move(store: &mut Store, pid: &str, before: &str, after: &str) -> Result<Value> {
    // every plan read first: one python must read (a format before) passes the whole call on, nothing written
    for record in plan_record_sorted(store, KIND_PLAN)? {
        plan_open(store, text_at(&record, "key"), "").map(|_| ()).or_else(|error| if dmt_core::project::is_pass(&error) { Err(error) } else { Ok(()) })?;
    }
    plan_document_move(store, &CHECK_PLAN, pid, before, after)
}

/// a version given a name for people, renamed, or its name taken away
pub fn plan_version_alias_set(store: &mut Store, pid: &str, version: &str, alias: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let one = plan.version_alias_set(store, version, Some(alias))?;
    let mut version_list = plan.version_list(store);
    version_list.reverse();
    Ok(json!({ "version": one, "versionList": version_list }))
}

/// a plan taken out with its versions and its scopes: { removedList }
pub fn plan_remove(store: &mut Store, pid: &str) -> Result<Value> {
    plan_open(store, pid, "")?;
    let mut removed = store.workspace.remove_prefix(&format!("{pid}."))?;
    store.workspace.remove(pid)?;
    removed.push(pid.to_string());
    Ok(json!({ "removedList": removed }))
}

// ---------- the plan resolved

const OPTION_DEFAULT: [(&str, i64); 6] = [("batchSize", 1000), ("pageSize", 500), ("maxConcurrency", 4), ("sampleMax", 100), ("retryMax", 3), ("workerCheckMaxSec", 120)];
const OPTION_LIMIT: [(&str, i64, i64); 6] = [("batchSize", 1, 100000), ("pageSize", 1, 5000), ("maxConcurrency", 1, 64), ("sampleMax", 0, 5000), ("retryMax", 1, 10), ("workerCheckMaxSec", 5, 3600)];

/// the options of a plan: the defaults, the config of the workspace, what the plan says
pub fn option_resolve(store: &Store, option: Option<&Value>) -> dmt_base::error::Result<Value> {
    let mut out: Map<String, Value> = OPTION_DEFAULT.iter().map(|(key, value)| (key.to_string(), json!(value))).collect();
    let mut project = store.project.clone();
    match dmt_core::app_config::AppConfig::open(&mut project).and_then(|config| config.get()) {
        Ok(config) => {
            for (key, name) in [("batchSize", "check.batchSize"), ("maxConcurrency", "check.maxConcurrency")] {
                if let Some(value) = config.get("value").and_then(|value| value.get(name)) {
                    out.insert(key.into(), value.clone());
                }
            }
        }
        Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
        Err(_) => {}
    }
    for (key, value) in option.and_then(Value::as_object).into_iter().flatten() {
        let Some((_, low, high)) = OPTION_LIMIT.iter().find(|(one, _, _)| one == key) else {
            let mut name_list: Vec<&str> = OPTION_DEFAULT.iter().map(|(one, _)| *one).collect();
            name_list.sort();
            return Err(dmt_base::error::invalid(format!("a check plan has no option {key}: {}", dmt_core::plan::table::python_list(&name_list))));
        };
        if value.is_null() || value.as_str() == Some("") {
            continue;
        }
        if !value.as_i64().is_some_and(|number| (*low..=*high).contains(&number)) || value.is_boolean() || value.is_f64() {
            return Err(dmt_base::error::invalid(format!("the option {key} is a whole number from {low} to {high}")));
        }
        out.insert(key.clone(), value.clone());
    }
    Ok(Value::Object(out))
}

/// the actions of a plan in the order they run, each as written with its id first
fn action_list_of(data: &Value) -> Vec<(String, Value)> {
    list_at(data, "actionList")
        .iter()
        .map(|one| {
            let id = text_of(one.get("id").unwrap_or(&Value::Null));
            let mut action = Map::new();
            action.insert("id".into(), json!(id));
            for (key, value) in one.as_object().into_iter().flatten() {
                if key != "id" {
                    action.insert(key.clone(), value.clone());
                }
            }
            (id, Value::Object(action))
        })
        .collect()
}

/// what each side of a user reads, as a page says it: { side: { id, version, param, logical, name, versionCount,
/// isLatest, isMissing? } }
pub fn table_by_side_of(resolver: &crate::resolve::PlanResolver, user: &Value) -> Value {
    let mut out = Map::new();
    for side in ["source", "target"] {
        if side == "target" && user.get("target").is_none() {
            continue;
        }
        let reference = user.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let table_id = reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let table = resolver.base.tables.get(&table_id);
        let version = table.and_then(|table| dmt_core::plan::table::version_get(table, reference.get("version")));
        match (table, version) {
            (Some(table), Some(version)) => {
                let definition = &version["definition"];
                let count = list_at(table, "versionList").len();
                out.insert(
                    side.into(),
                    json!({ "id": table["id"], "version": version["number"], "param": table["param"], "logical": text_at(definition, "logical"), "name": text_at(definition, "name"),
                            "versionCount": count, "isLatest": version["number"].as_u64() == Some(count as u64) }),
                );
            }
            _ => {
                let expected = user.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).cloned().unwrap_or_else(|| json!({}));
                out.insert(
                    side.into(),
                    json!({ "id": reference.get("table"), "version": reference.get("version"), "param": table.map(|one| one["param"].clone()).unwrap_or(Value::Null),
                            "logical": text_at(&expected, "logical"), "name": text_at(&expected, "name"), "isMissing": true }),
                );
            }
        }
    }
    Value::Object(out)
}

/// a spec as a page reads it: without what only a batch needs
pub fn spec_summary(spec: &Value) -> Value {
    let mut out = Map::new();
    for key in ["name", "source", "target", "filter", "filterText", "targetFilter", "targetFilterText", "rowSetText", "identify", "identifyFrom", "columnFrom", "ruleList", "columnList", "leftOutList", "batchSize", "noteList"] {
        if let Some(value) = spec.get(key).filter(|one| !one.is_null()) {
            out.insert(key.into(), value.clone());
        }
    }
    if let Some(row_set) = spec.get("rowSet").filter(|one| truthy(Some(one))) {
        out.insert("rowSet".into(), crate::rowset::row_set_shown(row_set));
    }
    if let Some(column_list) = spec.get("columnList").filter(|one| !one.is_null()) {
        out.insert("compareCount".into(), crate::rule::compare_count_of(column_list.as_array().map(Vec::as_slice).unwrap_or(&[])));
    }
    Value::Object(out)
}

/// what a plan resolved is: its resolver, its parameters described, its actions as the page reads them, the
/// spec of each that runs, what each table is against its database as read
pub struct Resolved<'a> {
    pub resolver: crate::resolve::PlanResolver<'a>,
    pub param_list: Vec<Value>,
    pub action_list: Vec<Value>,
    pub spec_by_id: Map<String, Value>,
    pub table_state: Map<String, Value>,
}

pub fn choice_map_list_of(data: &Value) -> Vec<(String, Value)> {
    list_at(data, "choiceMapList")
        .iter()
        .map(|one| (text_of(one.get("key").unwrap_or(&Value::Null)), Value::Object(one.as_object().into_iter().flatten().filter(|(key, _)| *key != "key").map(|(key, value)| (key.clone(), value.clone())).collect())))
        .collect()
}

/// every action resolved once
pub fn plan_resolve<'a>(store: &'a Store, data: &Value) -> dmt_base::error::Result<Resolved<'a>> {
    crate::resolve::resolvable_check(data)?;
    let option = option_resolve(store, data.get("option"))?;
    let choice_map_by: Map<String, Value> = choice_map_list_of(data).into_iter().collect();
    let mut resolver = crate::resolve::PlanResolver::new(store, list_at(data, "paramList"), choice_map_by, option, list_at(data, "tableList"), list_at(data, "choiceList"));
    let param_list = resolver.param_describe_list();
    let mut action_out = Vec::new();
    let mut spec_by_id = Map::new();
    for (aid, action) in action_list_of(data) {
        let before = resolver.base.problem_list.len();
        let abnormal_before = resolver.base.abnormal_list.len();
        let spec = resolver.action_resolve(&aid, &action);
        if let Some(spec) = &spec {
            spec_by_id.insert(aid.clone(), spec.clone());
        }
        // the parameters its tables are assumed to be in: what it is read through
        let param_used: Vec<String> = ["source", "target"]
            .iter()
            .map(|side| {
                let table_id = action.get(*side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
                resolver.base.tables.get(&table_id).map(|table| text_at(table, "param").to_string()).unwrap_or_default()
            })
            .collect();
        let unreachable = param_used.iter().find_map(|one| resolver.base.param_unrunnable.get(one).map(text_of)).unwrap_or_default();
        let left_out = if !resolver.base.left_out_why.is_empty() { resolver.base.left_out_why.clone() } else if spec.is_some() { unreachable.clone() } else { String::new() };
        let mut one = action.as_object().cloned().unwrap_or_default();
        one.insert("tableBySide".into(), table_by_side_of(&resolver, &action));
        one.insert("isRunnable".into(), json!(spec.is_some() && !truthy(action.get("isDisabled")) && unreachable.is_empty()));
        one.insert("isLeftOut".into(), json!(!left_out.is_empty()));
        one.insert("leftOutWhy".into(), json!(left_out));
        one.insert("resolved".into(), spec.as_ref().map(spec_summary).unwrap_or(Value::Null));
        one.insert("problemList".into(), json!(resolver.base.problem_list[before..].to_vec()));
        one.insert("dependCount".into(), json!(resolver.base.abnormal_list.len() - abnormal_before));
        action_out.push(Value::Object(one));
    }
    choice_map_check(data, &mut resolver);
    // every table read held against its database as read
    let mut action_by_table: Map<String, Value> = Map::new();
    for one in &action_out {
        let name = Some(text_at(one, "name")).filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| resolver.action_label(one));
        for side in ["source", "target"] {
            let table_id = one.get(side).and_then(|side| side.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if table_id.is_empty() {
                continue;
            }
            let pair = json!([one["id"], name]);
            let list = action_by_table.entry(table_id).or_insert_with(|| json!([]));
            if let Value::Array(list) = list {
                if !list.contains(&pair) {
                    list.push(pair);
                }
            }
        }
    }
    let table_state = resolver.base.table_state_check(&action_by_table);
    Ok(Resolved { resolver, param_list, action_list: action_out, spec_by_id, table_state })
}

/// the plan's own option set maps against the option sets they name: an option set not defined is said
fn choice_map_check(data: &Value, resolver: &mut crate::resolve::PlanResolver) {
    for (key, one) in choice_map_list_of(data) {
        let where_said = format!("option set map {key}");
        let mut found: Map<String, Value> = Map::new();
        for side in ["source", "target"] {
            let said = one.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let param = said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            let choice = said.get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            match resolver.base.choice_by(&param).get(&choice).cloned() {
                Some(choice_found) => {
                    found.insert(side.into(), choice_found);
                }
                None => {
                    let name = Some(text_at(&one, "name")).filter(|one| !one.is_empty()).unwrap_or(&key).to_string();
                    let message = format!(
                        "the option set {} of the parameter {} is not defined: the mapping {name} still maps its values",
                        dmt_core::plan::table::python_str(said.get("choice")),
                        dmt_core::plan::table::python_str(said.get("param"))
                    );
                    let abnormal = dmt_core::plan::depend::abnormal(
                        "choice-missing",
                        "none",
                        &message,
                        vec![("param", said.get("param").cloned().unwrap_or(Value::Null)), ("choice", said.get("choice").cloned().unwrap_or(Value::Null)), ("choiceMap", json!(key))],
                    );
                    resolver.base.abnormal_add(abnormal, &where_said);
                }
            }
        }
        if let Some(target) = found.get("target") {
            let value_list: Vec<Value> = list_at(target, "optionList").iter().map(|option| option.get("value").cloned().unwrap_or(Value::Null)).collect();
            for pair in list_at(&one, "optionList") {
                let target_value = pair.get("target").cloned().unwrap_or(Value::Null);
                if !target_value.is_null() && !value_list.iter().any(|one| dmt_core::plan::choice::python_equal(one, &target_value)) {
                    let message = format!("{} maps to {}, which the target option set lacks", dmt_core::plan::table::python_str(pair.get("source")), text_of(&target_value));
                    resolver.base.problem("warning", &where_said, &message, vec![]);
                }
            }
        }
    }
}

/// the tables of the plan as its page lists them: what each is, where it is assumed to be, where it came
/// from, its versions, the actions reading each version, what it is against its database as read
fn table_describe_list(store: &Store, data: &Value, resolver: &crate::resolve::PlanResolver, action_out: &[Value], table_state: &Map<String, Value>) -> Vec<Value> {
    let mut database_name: Map<String, Value> = Map::new();
    for param in list_at(data, "paramList") {
        let id = text_of(param.get("id").unwrap_or(&Value::Null));
        database_name.insert(id.clone(), param.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)));
    }
    for param in list_at(data, "paramList") {
        if text_at(param, "type") == "database" && truthy(param.get("database")) {
            let database_id = text_of(&param["database"]);
            let name = store.find("database", &database_id).and_then(|one| one.get("name").filter(|name| truthy(Some(name))).cloned()).unwrap_or_else(|| json!(database_id));
            database_name.insert(text_of(param.get("id").unwrap_or(&Value::Null)), name);
        }
    }
    let mut out = Vec::new();
    for table in &resolver.base.tables.table_list {
        let latest = dmt_core::plan::table::version_latest(table);
        let table_id = text_at(table, "id");
        let mut reader_list = Vec::new();
        for one in action_out {
            for side in ["source", "target"] {
                let reference = one.get(side).cloned().unwrap_or_else(|| json!({}));
                if reference.get("table").map(text_of).as_deref() == Some(table_id) && truthy(reference.get("table")) {
                    let name = Some(text_at(one, "name")).filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| resolver.action_label(one));
                    reader_list.push(json!({ "id": one["id"], "name": name, "side": side, "version": reference.get("version"), "isLeftOut": truthy(one.get("isLeftOut")) }));
                }
            }
        }
        let definition = &latest["definition"];
        let param = text_at(table, "param");
        let version_list: Vec<Value> = list_at(table, "versionList")
            .iter()
            .map(|one| {
                let reader_count = reader_list.iter().filter(|each| each["version"] == one["number"]).count();
                json!({ "number": one["number"], "time": one.get("time"), "note": text_at(one, "note"), "columnCount": list_at(&one["definition"], "columnList").len(),
                        "logical": text_at(&one["definition"], "logical"), "readerCount": reader_count })
            })
            .collect();
        out.push(json!({
            "id": table["id"], "param": param, "databaseName": database_name.get(param).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(param)),
            "logical": text_at(definition, "logical"), "name": text_at(definition, "name"), "note": text_at(table, "note"),
            "from": table.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})), "columnCount": list_at(definition, "columnList").len(),
            "version": latest["number"], "versionList": version_list, "actionList": reader_list, "isReferred": resolver.base.table_referred.contains_key(table_id),
            "state": table_state.get(table_id).cloned().unwrap_or_else(|| json!({ "state": "unused", "text": "" })),
        }));
    }
    out
}

/// the tables of a plan as its page lists them, of a plan resolved
pub fn table_describe_list_of(store: &Store, data: &Value, resolved: &Resolved) -> Vec<Value> {
    table_describe_list(store, data, &resolved.resolver, &resolved.action_list, &resolved.table_state)
}

/// every table of the plan with the definition of each version an action reads and of the latest
fn table_by_id_of(resolver: &crate::resolve::PlanResolver) -> Value {
    let mut out = Map::new();
    for table in &resolver.base.tables.table_list {
        let table_id = text_at(table, "id").to_string();
        let latest = dmt_core::plan::table::version_latest(table)["number"].as_i64().unwrap_or(0);
        let mut wanted: Vec<i64> = resolver.base.table_used.get(&table_id).map(|by| by.keys().copied().collect()).unwrap_or_default();
        wanted.push(latest);
        let definition_by: Map<String, Value> = list_at(table, "versionList")
            .iter()
            .filter(|one| one["number"].as_i64().is_some_and(|number| wanted.contains(&number)))
            .map(|one| (text_of(&one["number"]), one["definition"].clone()))
            .collect();
        out.insert(table_id.clone(), json!({ "id": table_id, "param": table["param"], "version": latest, "versionCount": list_at(table, "versionList").len(), "definitionByVersion": definition_by }));
    }
    Value::Object(out)
}

/// A check plan as a person works on it (its changes not saved included): its parameters with what each stands
/// for, its actions as written and as resolved, its own option set maps, its problems and what is not found as
/// expected; version: a version of it, read alone
pub fn plan_get(store: &Store, pid: &str, version: &str) -> dmt_base::error::Result<Value> {
    let plan = plan_open(store, pid, version)?;
    plan_describe(store, &plan)
}

pub fn plan_describe(store: &Store, plan: &PlanDocument) -> dmt_base::error::Result<Value> {
    let prefix = format!("{}.scope.", plan.id);
    if store.workspace.records(Some("scope")).iter().any(|one| one.key.starts_with(&prefix)) {
        return Err(pass_on("a check plan holding scopes of its own: scopes are python's"));
    }
    let resolved = plan_resolve(store, &plan.data)?;
    Ok(plan_describe_resolved(store, plan, &resolved))
}

/// a plan described in detail, of a plan resolved
pub fn plan_describe_resolved(store: &Store, plan: &PlanDocument, resolved: &Resolved) -> Value {
    let data = &plan.data;
    let mut out = plan_describe_short(store, plan).as_object().cloned().unwrap_or_default();
    let resolver = &resolved.resolver;
    out.insert("paramList".into(), json!(resolved.param_list));
    out.insert("option".into(), resolver.option.clone());
    out.insert("optionSaid".into(), data.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
    out.insert("actionList".into(), json!(resolved.action_list));
    let choice_map_list: Vec<Value> = choice_map_list_of(data)
        .into_iter()
        .map(|(key, one)| {
            let mut said = Map::new();
            said.insert("key".into(), json!(key));
            said.extend(one.as_object().cloned().unwrap_or_default());
            Value::Object(said)
        })
        .collect();
    out.insert("choiceMapList".into(), json!(choice_map_list));
    out.insert("scopeList".into(), json!([]));
    out.insert("problemList".into(), json!(resolver.base.problem_list));
    out.insert("dependList".into(), json!(dmt_core::plan::depend::abnormality_group_list(&resolver.base.abnormal_list, "action")));
    let is_runnable = resolver.base.error_count() == 0 && resolved.action_list.iter().any(|one| truthy(one.get("isRunnable")));
    out.insert("isRunnable".into(), json!(is_runnable));
    let hash_list: Vec<Value> = resolved.param_list.iter().map(|one| one.get("reading").and_then(|reading| reading.get("hash")).cloned().unwrap_or(Value::Null)).collect();
    let revision = dmt_core::fileio::hash_data(&json!([document_of(data), hash_list]));
    out.insert("revision".into(), json!(revision));
    out.insert("versionByKey".into(), json!({ plan.id.clone(): revision }));
    out.insert("tableList".into(), json!(table_describe_list(store, data, resolver, &resolved.action_list, &resolved.table_state)));
    out.insert("tableById".into(), table_by_id_of(resolver));
    // the option sets the columns of those use: what the pages draw
    let mut used_by_param: Vec<(String, Vec<String>)> = Vec::new();
    for table in list_at(data, "tableList") {
        let table_id = text_at(table, "id").to_string();
        let param = text_at(table, "param").to_string();
        let mut number_list: Vec<i64> = resolver.base.table_used.get(&table_id).map(|by| by.keys().copied().collect()).unwrap_or_default();
        let latest = dmt_core::plan::table::version_latest(table)["number"].as_i64().unwrap_or(0);
        if !number_list.contains(&latest) {
            number_list.push(latest);
        }
        let used = match used_by_param.iter_mut().find(|(one, _)| *one == param) {
            Some((_, used)) => used,
            None => {
                used_by_param.push((param.clone(), Vec::new()));
                &mut used_by_param.last_mut().expect("just pushed").1
            }
        };
        for number in number_list {
            let version = dmt_core::plan::table::version_get(table, Some(&json!(number)));
            for name in dmt_core::plan::table::choice_used_of(version.map(|one| &one["definition"])) {
                if !used.contains(&name) {
                    used.push(name);
                }
            }
        }
    }
    let mut choice_by_param = Map::new();
    for (param, used) in &used_by_param {
        let found: Map<String, Value> = resolver.base.choice_by(param).into_iter().filter(|(name, _)| used.contains(name)).collect();
        choice_by_param.insert(param.clone(), Value::Object(found));
    }
    // and the option sets of the plan's own mappings: their scenes draw both with their options
    for one in &choice_map_list {
        for side in ["source", "target"] {
            let said = one.get(side).cloned().unwrap_or_else(|| json!({}));
            let param = said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            let name = said.get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if param.is_empty() || name.is_empty() {
                continue;
            }
            if let Some(choice) = resolver.base.choice_by(&param).get(&name).cloned() {
                let entry = choice_by_param.entry(param).or_insert_with(|| json!({}));
                entry[name.as_str()] = choice;
            }
        }
    }
    out.insert("choiceByParam".into(), Value::Object(choice_by_param));
    Value::Object(out)
}

pub const FROZEN_FORMAT: &str = "dmt.check-plan-frozen/3";

/// The plan as an execution runs it, a resource of its own depending on nothing: the plan as it is read now,
/// every action that is not switched off compiled, the parameters, what is left out and why, the plan drawn.
/// Refused while the plan has an error, or nothing to run
pub fn plan_freeze(store: &Store, plan: &PlanDocument) -> dmt_base::error::Result<Value> {
    let resolved = plan_resolve(store, &plan.data)?;
    let mut view = plan_describe_resolved(store, plan, &resolved);
    let resolver = &resolved.resolver;
    let error_count = resolver.base.error_count();
    if error_count > 0 {
        let first = resolver.base.problem_list.iter().find(|one| text_at(one, "level") == "error").cloned().unwrap_or(Value::Null);
        return Err(dmt_base::error::invalid(format!(
            "the plan cannot run yet: {}: {}{}",
            text_at(&first, "where"),
            text_at(&first, "message"),
            if error_count > 1 { format!(" (and {} more)", error_count - 1) } else { String::new() }
        )));
    }
    let mut action_list = Vec::new();
    let mut left_out = Vec::new();
    for one in &resolved.action_list {
        let name = [one.get("resolved").and_then(|resolved| resolved.get("name")), one.get("name"), one.get("id")].into_iter().flatten().find(|value| truthy(Some(value))).cloned().unwrap_or(Value::Null);
        if truthy(one.get("isDisabled")) {
            left_out.push(json!({ "action": one["id"], "name": name, "why": "switched off", "isDisabled": true }));
        } else if truthy(one.get("isRunnable")) {
            action_list.push(resolved.spec_by_id.get(&text_of(&one["id"])).cloned().unwrap_or(Value::Null));
        } else {
            let why = one.get("leftOutWhy").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!("it cannot be resolved"));
            left_out.push(json!({ "action": one["id"], "name": name, "why": why }));
        }
    }
    if action_list.is_empty() {
        let why = left_out.iter().find(|one| !truthy(one.get("isDisabled"))).map(|one| text_of(&one["why"])).unwrap_or_default();
        return Err(dmt_base::error::invalid(format!("the plan has no action to run{}", if why.is_empty() { String::new() } else { format!(": {why}") })));
    }
    let version = plan.version_info(store);
    if let Some(map) = view.as_object_mut() {
        map.remove("versionByKey");
        map.insert("isFrozen".into(), json!(true));
    }
    let mut frozen = Map::new();
    frozen.insert("format".into(), json!(FROZEN_FORMAT));
    frozen.insert("from".into(), json!({ "plan": plan.id, "planName": Some(text_at(&plan.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&plan.id), "versionId": version["id"], "versionNumber": version["number"], "versionCount": version["count"], "isUnsaved": plan.is_dirty, "timeSaved": version["time"] }));
    frozen.insert("time".into(), json!(dmt_core::ids::time_now()));
    frozen.insert("option".into(), resolver.option.clone());
    frozen.insert("paramList".into(), json!(resolved.param_list));
    frozen.insert("actionList".into(), json!(action_list));
    frozen.insert("leftOutList".into(), json!(left_out));
    frozen.insert("problemList".into(), json!(resolver.base.problem_list));
    frozen.insert("dependList".into(), view["dependList"].clone());
    frozen.insert("view".into(), view);
    frozen.insert("document".into(), document_of(&plan.data));
    let body: Map<String, Value> = frozen.iter().filter(|(key, _)| *key != "time" && *key != "hash").map(|(key, value)| (key.clone(), value.clone())).collect();
    frozen.insert("hash".into(), json!(dmt_core::fileio::hash_data(&Value::Object(body))));
    Ok(Value::Object(frozen))
}

// ---------- the plan changed

/// whether Rust answers a call on a plan whatever it writes: what it reads now and what it reads after are
/// both resolved in Rust (else the call is passed on whole, before anything is written)
pub fn here_check(store: &Store, pid: &str, data: &Value) -> dmt_base::error::Result<()> {
    crate::resolve::resolvable_check(data)?;
    let prefix = format!("{pid}.scope.");
    if store.workspace.records(Some("scope")).iter().any(|one| one.key.starts_with(&prefix)) {
        return Err(pass_on("a check plan holding scopes of its own: scopes are python's"));
    }
    if store.workspace.is_external(pid) {
        return Err(pass_on("a check plan kept in a file opened as External"));
    }
    Ok(())
}

/// two versions of a check plan compared (dmt_core::plan::compare): nothing written, nothing resolved
pub fn plan_compare(store: &Store, pid: &str, before: &str, after: &str, context: Option<usize>) -> dmt_base::error::Result<Value> {
    dmt_core::plan::compare::plan_compare(store, &CHECK_PLAN, "actionList", pid, before, after, context)
}

/// the changes of a plan saved: into the version checked out, or as a new version
pub fn plan_save(store: &mut Store, pid: &str, is_new_version: bool, note: &str) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    plan.save(store, is_new_version, note)?;
    plan_get(store, pid, "")
}

/// the changes of a plan not saved yet thrown away
pub fn plan_discard(store: &mut Store, pid: &str) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    here_check(store, pid, &document_of(&store.workspace.data(pid)?.unwrap_or_else(|| json!({}))))?;
    plan.discard(store)?;
    plan_get(store, pid, "")
}

/// a version of a plan checked out: what is read and changed from then on
pub fn plan_version_checkout(store: &mut Store, pid: &str, version: &str, is_discarded: bool) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    if let Ok(chosen) = plan.version_id_of(store, version) {
        here_check(store, pid, &document_of(&store.workspace.data_of_version(pid, Some(&chosen))?))?;
    }
    plan.checkout(store, version, is_discarded)?;
    plan_get(store, pid, "")
}

/// the name, description, note of a plan; its options; the order of its actions
pub fn plan_update(store: &mut Store, pid: &str, patch: &Value) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    for key in ["name", "description", "note"] {
        if let Some(value) = patch.get(key).filter(|one| !one.is_null()) {
            plan.data[key] = json!(text_of(value));
        }
    }
    if text_at(&plan.data, "name").trim().is_empty() {
        return Err(dmt_base::error::invalid("a check plan has a name"));
    }
    if let Some(option) = patch.get("option").filter(|one| !one.is_null()) {
        option_resolve(store, Some(option))?;
        plan.data["option"] = Value::Object(option.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null() && value.as_str() != Some("")).map(|(key, value)| (key.clone(), value.clone())).collect());
    }
    if let Some(order) = patch.get("actionIdList").filter(|one| !one.is_null()) {
        let action_list = list_at(&plan.data, "actionList").to_vec();
        let mut chosen: Vec<String> = Vec::new();
        for id in order.as_array().into_iter().flatten().map(text_of) {
            if action_list.iter().any(|one| text_at(one, "id") == id) {
                chosen.push(id);
            }
        }
        // a dict by id keeps the last of an id
        let by_id = |id: &str| action_list.iter().rev().find(|one| text_at(one, "id") == id).cloned();
        let mut next: Vec<Value> = chosen.iter().filter_map(|id| by_id(id)).collect();
        next.extend(action_list.iter().filter(|one| !chosen.iter().any(|id| id == text_at(one, "id"))).cloned());
        plan.data["actionList"] = json!(next);
    }
    plan.write(store, "changed")?;
    plan_get(store, pid, "")
}

// ---------- parameters, and a plan made

const WORKER_PER_CONNECTION_MAX: i64 = 16;

fn param_id_ok(text: &str) -> bool {
    let mut chars = text.chars();
    chars.next().is_some_and(|first| first.is_ascii_lowercase()) && text.len() <= 32 && chars.all(|one| one.is_ascii_lowercase() || one.is_ascii_digit() || one == '-')
}

/// a parameter as it may be written: a name, a type, and what it is bound to (an instance of the type that is
/// there, or none). A parameter naming a scope, or a migration plan, is python's for now
fn param_check(store: &Store, param: &Value, taken: &[String]) -> dmt_base::error::Result<Value> {
    let kind = text_at(param, "type").to_string();
    if !crate::resolve::PARAM_TYPE_LIST.contains(&kind.as_str()) {
        return Err(dmt_base::error::invalid(format!("a parameter of a check plan is one of {}", dmt_core::plan::table::python_list(&crate::resolve::PARAM_TYPE_LIST))));
    }
    if kind != "database" {
        return Err(pass_on("a migration plan parameter: migration plans are python's"));
    }
    if truthy(param.get("tableScope")) || truthy(param.get("choiceScope")) {
        return Err(pass_on("a parameter naming a scope: scopes are python's"));
    }
    let mut out = Map::new();
    out.insert("type".into(), json!(kind));
    let database = if truthy(param.get("database")) { Some(store.database_get(&text_of(&param["database"]))?) } else { None };
    out.insert("database".into(), database.as_ref().map(|one| one["id"].clone()).unwrap_or(Value::Null));
    if let (Some(database), true) = (&database, truthy(param.get("pool"))) {
        let pool = store.pool_get(&text_of(&param["pool"]))?;
        if pool.get("database") != database.get("id") {
            let name = [database.get("name"), database.get("id")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            return Err(dmt_base::error::invalid(format!("the pool {} is of another database than {name}", text_of(&pool["name"]))));
        }
        out.insert("pool".into(), pool["id"].clone());
    } else if let Some(database) = &database {
        let connection = [param.get("connection"), database.get("connection")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if !connection.is_empty() {
            let found = store.connection_get(&connection)?;
            if !list_at(&found, "databaseList").iter().any(|one| *one == database["id"]) {
                let name = [database.get("name"), database.get("id")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
                return Err(dmt_base::error::invalid(format!("the connection {} does not reach the database {name}", text_of(&found["name"]))));
            }
            out.insert("connection".into(), json!(connection));
        }
    }
    if let Some(per) = param.get("workerPerConnection").filter(|one| !one.is_null() && one.as_str() != Some("")) {
        if !per.as_i64().is_some_and(|number| (1..=WORKER_PER_CONNECTION_MAX).contains(&number)) || per.is_boolean() || per.is_f64() {
            return Err(dmt_base::error::invalid(format!("workerPerConnection is a whole number from 1 to {WORKER_PER_CONNECTION_MAX}")));
        }
        out.insert("workerPerConnection".into(), per.clone());
    }
    let word = if !taken.iter().any(|one| one == "source") { "source" } else if !taken.iter().any(|one| one == "target") { "target" } else { "database" };
    let mut pid = param.get("id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if pid.is_empty() {
        pid = word.to_string();
        let mut count = 2;
        while taken.contains(&pid) {
            pid = format!("{word}{count}");
            count += 1;
        }
    }
    if !param_id_ok(&pid) {
        return Err(dmt_base::error::invalid("the id of a parameter is lowercase letters, digits and \"-\", starting with a letter"));
    }
    if let Some(label) = param.get("label").filter(|one| truthy(Some(one))) {
        out.insert("label".into(), json!(text_of(label)));
    }
    let mut said = Map::new();
    said.insert("id".into(), json!(pid));
    said.extend(out);
    Ok(Value::Object(said))
}

/// parameters as they may be written, each given an id of its own when it has none
pub fn param_check_list(store: &Store, param_list: &[Value]) -> dmt_base::error::Result<Vec<Value>> {
    let mut checked: Vec<Value> = Vec::new();
    for one in param_list {
        let taken: Vec<String> = checked.iter().map(|param| text_of(&param["id"])).collect();
        checked.push(param_check(store, one, &taken)?);
    }
    Ok(checked)
}

/// a parameter added, or the one of its id bound anew (its type is kept)
pub fn plan_param_set(store: &mut Store, pid: &str, param: &Value) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let current = list_at(&plan.data, "paramList").to_vec();
    let existing = current.iter().position(|one| param.get("id").is_some_and(|id| one.get("id") == Some(id)));
    let taken: Vec<String> = current.iter().enumerate().filter(|(index, _)| Some(*index) != existing).map(|(_, one)| text_of(one.get("id").unwrap_or(&Value::Null))).collect();
    let checked = param_check(store, param, &taken)?;
    if let Some(index) = existing {
        if current[index].get("type") != checked.get("type") {
            return Err(dmt_base::error::invalid(format!("the parameter {} is a {}: a parameter keeps its type", text_of(&current[index]["id"]), text_of(&current[index]["type"]))));
        }
    }
    let mut next = current.clone();
    match existing {
        Some(index) => next[index] = checked.clone(),
        None => next.push(checked.clone()),
    }
    plan.data["paramList"] = json!(next);
    crate::resolve::resolvable_check(&plan.data)?;
    plan.write(store, &format!("parameter {}", text_of(&checked["id"])))?;
    plan_get(store, pid, "")
}

/// a parameter nothing of the plan uses taken out
pub fn plan_param_remove(store: &mut Store, pid: &str, param_id: &str) -> dmt_base::error::Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let mut used: Vec<String> = Vec::new();
    for one in list_at(&plan.data, "actionList") {
        let said = [one.get("identify").and_then(|one| one.get("param")), one.get("column").and_then(|one| one.get("param"))];
        if said.iter().flatten().any(|value| text_of(value) == param_id) {
            used.push(one.get("name").filter(|name| truthy(Some(name))).map(text_of).unwrap_or_else(|| text_of(one.get("id").unwrap_or(&Value::Null))));
        }
    }
    for (key, one) in choice_map_list_of(&plan.data) {
        let said = [one.get("source").and_then(|side| side.get("param")), one.get("target").and_then(|side| side.get("param"))];
        if said.iter().flatten().any(|value| text_of(value) == param_id) {
            used.push(format!("option set map {key}"));
        }
    }
    let tables = dmt_core::plan::table::PlanTableSet::new(list_at(&plan.data, "tableList"));
    for table in tables.of_param(param_id) {
        used.push(format!("the table {}", dmt_core::plan::table::table_label(table, None)));
    }
    if !used.is_empty() {
        return Err(dmt_base::error::conflict(format!(
            "the parameter {param_id} is used by {}{}: change or remove them first (a table is moved to another parameter on its page)",
            used.iter().take(6).cloned().collect::<Vec<_>>().join(", "),
            if used.len() > 6 { " and more" } else { "" }
        )));
    }
    let param_list: Vec<Value> = list_at(&plan.data, "paramList").iter().filter(|one| one.get("id").map(text_of).as_deref() != Some(param_id)).cloned().collect();
    let choice_list: Vec<Value> = list_at(&plan.data, "choiceList").iter().filter(|one| one.get("param").map(text_of).as_deref() != Some(param_id)).cloned().collect();
    plan.data["paramList"] = json!(param_list);
    plan.data["choiceList"] = json!(choice_list);
    plan.write(store, &format!("parameter {param_id} removed"))?;
    plan_get(store, pid, "")
}

/// A check plan made at once, its first version: empty, or with the parameters given (one made from a
/// migration plan is python's)
pub fn plan_create(store: &mut Store, name: &str, description: &str, mig_plan: &str, param_list: Option<&Value>) -> dmt_base::error::Result<Value> {
    if !mig_plan.is_empty() {
        return Err(pass_on("a check plan made from a migration plan"));
    }
    let mut checked: Vec<Value> = Vec::new();
    for one in param_list.and_then(Value::as_array).into_iter().flatten() {
        let taken: Vec<String> = checked.iter().map(|param| text_of(&param["id"])).collect();
        checked.push(param_check(store, one, &taken)?);
    }
    let pid = dmt_core::ids::id_new();
    let name = if name.trim().is_empty() {
        let name_list: Vec<String> = plan_list(store)?.iter().map(|one| text_of(one.get("name").unwrap_or(&Value::Null))).collect();
        dmt_core::resource::name_default("Check plan", &name_list)
    } else {
        name.trim().to_string()
    };
    let reference_list = dmt_core::isolation::references_of(KIND_PLAN, &json!({ "paramList": checked }))?;
    let partition = dmt_core::isolation::folder_for(&store.workspace, &reference_list, &format!("the check plan {name}"))?;
    let data = document_of(&json!({ "name": name, "description": description, "paramList": checked, "timeCreated": dmt_core::ids::time_now() }));
    let path_list = vec![plan_path(&pid)];
    let Store { project, workspace } = store;
    workspace.put(project, KIND_PLAN, &pid, &data, &dmt_core::workspace::Put { folder: Some(&partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note: "made", ..Default::default() })?;
    plan_get(store, &pid, "")
}
