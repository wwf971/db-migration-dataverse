//! A migration plan as one document kept in versions (`dmt/mig/mig_plan.py`, doc/dmt_core_mig_plan.md), on the
//! plan document of rust-core (`plan/document.rs`): its kind, its document in its form, the plan resolved and
//! compiled (`resolve.rs`, `compile.rs`) as its page reads it, made, changed, its parameters bound, frozen for
//! an execution, and what the other parts of the tool ask of the plans of a workspace. Its tables, table maps,
//! option set mappings and dependencies are `plan_map.rs`'s.
//!
//! ```text
//! {id}             mig-plan          the plan as saved, a version per save as a new version
//! {id}.draft       mig-plan-draft    what is changed and not saved yet
//! {id}.scope.{s}   scope             a scope of the plan's own, kept beside its versions
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::api::pass_on;
use dmt_core::plan::depend::abnormality_group_list;
use dmt_core::plan::document::{PlanDocument, PlanKind, plan_move as plan_document_move, plan_record_sorted};
use dmt_core::plan::table::{table_clean, version_get, version_latest};
use dmt_core::plan::take::side_definition;
use dmt_core::plan::tables::{choice_by_param_of, table_by_id_of, table_by_side_of, table_describe_list};
use dmt_core::resource::Store;
use dmt_core::schema::{SchemaIndex, is_lookup_type};
use dmt_core::scope::{ScopeStore, group_id_list_resolve, scope_ref_check};
use dmt_core::workspace::folder_describe;

use crate::compile::{manual_check, option_resolve, plan_compile};
use crate::map::{PROCESS_LIST, process_count_of};
use crate::resolve::MapResolver;

pub const KIND_PLAN: &str = "mig-plan";
pub const KIND_DRAFT: &str = "mig-plan-draft";
pub const PLAN_FORMAT: &str = "dmt.mig-plan/2";
pub const DRAFT_FORMAT: &str = "dmt.mig-plan-draft/1";
pub const FROZEN_FORMAT: &str = "dmt.mig-plan-frozen/1";
pub const ROOT_PATH: &str = "/mig-plan";
pub const SCOPE_KEY_LIST: [(&str, &str); 2] = [("table", "tableScope"), ("choice", "choiceScope")];
pub const SIDE_LIST: [&str; 2] = ["source", "target"];

pub fn plan_path(pid: &str) -> String {
    format!("{ROOT_PATH}/{pid}")
}

fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a plan as one document, its parts in their places (what is compared to say whether it changed)
pub fn document_of(data: &Value) -> Value {
    let data = if data.is_object() { data.clone() } else { json!({}) };
    let object_list = |key: &str| -> Vec<Value> { list_at(&data, key).iter().filter(|one| one.is_object()).cloned().collect() };
    let param_list: Vec<Value> = object_list("paramList").into_iter().filter(|one| one.get("id").and_then(Value::as_str).is_some_and(|id| SIDE_LIST.contains(&id))).collect();
    let table_list: Vec<Value> = list_at(&data, "tableList").iter().filter_map(table_clean).collect();
    let mut choice_list: Vec<Value> = object_list("choiceList").into_iter().filter(|one| truthy(one.get("name"))).collect();
    choice_list.sort_by(|a, b| (text_or(a.get("param")), text_of(&a["name"])).cmp(&(text_or(b.get("param")), text_of(&b["name"]))));
    let map_list: Vec<Value> = object_list("tableMapList")
        .into_iter()
        .filter(|one| truthy(one.get("id")))
        .map(|one| Value::Object(one.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect()))
        .collect();
    let mut choice_map_list: Vec<Value> = object_list("choiceMapList").into_iter().filter(|one| truthy(one.get("key"))).collect();
    choice_map_list.sort_by_key(|one| text_of(&one["key"]));
    let mut out = Map::new();
    out.insert("format".into(), json!(PLAN_FORMAT));
    out.insert("name".into(), json!(text_or(data.get("name"))));
    out.insert("description".into(), json!(text_or(data.get("description"))));
    out.insert("note".into(), json!(text_or(data.get("note"))));
    out.insert("paramList".into(), Value::Array(param_list));
    out.insert("tableList".into(), Value::Array(table_list));
    out.insert("choiceList".into(), Value::Array(choice_list));
    out.insert("tableMapList".into(), Value::Array(map_list));
    out.insert("choiceMapList".into(), Value::Array(choice_map_list));
    out.insert("manualList".into(), Value::Array(object_list("manualList")));
    out.insert("option".into(), data.get("option").filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({})));
    out.insert("timeCreated".into(), data.get("timeCreated").cloned().unwrap_or(Value::Null));
    Value::Object(out)
}

fn read_of(data: &Value) -> Result<Value> {
    Ok(document_of(data))
}

pub static MIG_PLAN: PlanKind = PlanKind { kind: KIND_PLAN, kind_draft: KIND_DRAFT, draft_format: DRAFT_FORMAT, word: "migration plan", document_of, path_of: plan_path, read_of };

pub fn plan_open(store: &Store, pid: &str, version: &str) -> Result<PlanDocument> {
    PlanDocument::open(store, &MIG_PLAN, pid, version)
}

/// the database a parameter of a plan is bound to ('' when none)
pub fn database_of(data: &Value, side: &str) -> String {
    list_at(data, "paramList").iter().find(|one| one["id"] == side).map(|one| text_or(one.get("database"))).unwrap_or_default()
}

/// the logical names of the tables the migration plans of the workspace hold, assumed to be in a parameter
/// bound to a database, and those their lookups refer to
pub fn tables_of_database(store: &Store, database_id: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    let key_list: Vec<String> = store.workspace.records(Some(KIND_PLAN)).iter().map(|one| one.key.clone()).collect();
    for key in key_list {
        let Ok(plan) = plan_open(store, &key, "") else { continue };
        for side in SIDE_LIST {
            if database_of(&plan.data, side) != database_id {
                continue;
            }
            for table in list_at(&plan.data, "tableList") {
                if table.get("param").and_then(Value::as_str) != Some(side) {
                    continue;
                }
                let definition = &version_latest(table)["definition"];
                let mut found = vec![text_or(definition.get("logical"))];
                for column in list_at(definition, "columnList") {
                    if column.get("type").and_then(Value::as_str).is_some_and(is_lookup_type) {
                        found.extend(list_at(column, "targetList").iter().map(|one| text_or(Some(one))));
                    }
                }
                for one in found {
                    if !one.is_empty() && !out.contains(&one) {
                        out.push(one);
                    }
                }
            }
        }
    }
    out
}

// ---------- the plan resolved

/// the option set mappings of a plan, each with its key apart
pub fn choice_map_list_of(data: &Value) -> Vec<(String, Value)> {
    list_at(data, "choiceMapList")
        .iter()
        .map(|one| (text_of(one.get("key").unwrap_or(&Value::Null)), Value::Object(one.as_object().into_iter().flatten().filter(|(key, _)| *key != "key").map(|(key, value)| (key.clone(), value.clone())).collect())))
        .collect()
}

/// the option set mappings of a plan as a page reads them: { key, ...mapping }
fn choice_map_said_list(data: &Value) -> Vec<Value> {
    choice_map_list_of(data)
        .into_iter()
        .map(|(key, one)| {
            let mut said = Map::new();
            said.insert("key".into(), json!(key));
            said.extend(one.as_object().cloned().unwrap_or_default());
            Value::Object(said)
        })
        .collect()
}

/// what resolves a plan: its parameters, its own tables and option sets, its mappings, its options
pub fn resolver_of<'a>(store: &'a Store, data: &Value) -> Result<MapResolver<'a>> {
    let option = option_resolve(store, data.get("option"))?;
    let map_by: Map<String, Value> = choice_map_list_of(data).into_iter().collect();
    Ok(MapResolver::new(store, list_at(data, "paramList"), list_at(data, "tableList"), list_at(data, "choiceList"), map_by, option))
}

/// a map as a message names it: its name, else its two tables
pub fn map_label_of(resolver: &MapResolver, table_map: &Value) -> String {
    table_map.get("name").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_else(|| resolver.map_label(table_map))
}

/// what a plan resolved is: its resolver, its parameters described, its maps as the page reads them, what each
/// table is against its database as read, the plan compiled
pub struct Resolved<'a> {
    pub resolver: MapResolver<'a>,
    pub param_list: Vec<Value>,
    pub map_list: Vec<Value>,
    pub table_state: Map<String, Value>,
    pub compiled: Value,
}

/// every map resolved once and the plan compiled
pub fn plan_resolve<'a>(store: &'a Store, data: &Value) -> Result<Resolved<'a>> {
    let mut resolver = resolver_of(store, data)?;
    let param_list = resolver.param_describe_list();
    let mut map_out = Vec::new();
    let mut ready = Vec::new();
    for one in list_at(data, "tableMapList") {
        let before = resolver.base.problem_list.len();
        let abnormal_before = resolver.base.abnormal_list.len();
        let (state, resolved) = resolver.map_resolve(&text_of(one.get("id").unwrap_or(&Value::Null)), one);
        let unreachable = if state == "ready" { SIDE_LIST.iter().find_map(|side| resolver.base.param_unrunnable.get(*side).map(text_of)).unwrap_or_default() } else { String::new() };
        let left_list = resolved.as_ref().map(|one| list_at(one, "leftList").to_vec()).unwrap_or_default();
        if let Some(resolved) = resolved {
            ready.push(resolved);
        }
        let mut said = one.as_object().cloned().unwrap_or_default();
        said.insert("tableBySide".into(), table_by_side_of(&resolver.base, one));
        said.insert("state".into(), json!(state));
        said.insert("isLeftOut".into(), json!(state == "left-out"));
        said.insert("leftOutWhy".into(), json!(if state == "left-out" { resolver.base.left_out_why.clone() } else { String::new() }));
        said.insert("isRunnable".into(), json!(state == "ready" && unreachable.is_empty()));
        said.insert("unreachableWhy".into(), json!(unreachable));
        said.insert("count".into(), Value::Object(process_count_of(one)));
        said.insert("leftColumnList".into(), json!(left_list));
        said.insert("problemList".into(), json!(resolver.base.problem_list[before..].to_vec()));
        said.insert("dependCount".into(), json!(resolver.base.abnormal_list.len() - abnormal_before));
        map_out.push(Value::Object(said));
    }
    let choice_map_list = choice_map_list_of(data);
    resolver.choice_map_check(&choice_map_list);
    let mut map_by_table: Map<String, Value> = Map::new();
    for one in &map_out {
        for side in SIDE_LIST {
            let table_id = text_or(one.get(side).and_then(|said| said.get("table")));
            if table_id.is_empty() {
                continue;
            }
            let pair = json!([one["id"], map_label_of(&resolver, one)]);
            if let Value::Array(list) = map_by_table.entry(table_id).or_insert_with(|| json!([])) {
                list.push(pair);
            }
        }
    }
    let table_state = resolver.base.table_state_check(&map_by_table);
    let target_index = resolver.target_index();
    let choice_map: Map<String, Value> = choice_map_list.into_iter().collect();
    let manual_list = manual_check(data.get("manualList"))?;
    let option = resolver.option.clone();
    let base = &mut resolver.base;
    let mut problem = |level: &str, where_said: &str, message: &str| base.problem(level, where_said, message, vec![]);
    let mut compiled = plan_compile(&ready, &target_index, &choice_map, &option, &manual_list, &mut problem);
    compiled["source"] = json!({ "database": database_of(data, "source") });
    compiled["target"] = json!({ "database": database_of(data, "target") });
    Ok(Resolved { resolver, param_list, map_list: map_out, table_state, compiled })
}

/// why the plan cannot be executed, in a sentence; '' when it can
fn runnable_why(resolver: &MapResolver, map_list: &[Value], compiled: &Value) -> String {
    let error_count = resolver.base.error_count();
    if error_count > 0 {
        let first = resolver.base.problem_list.iter().find(|one| text_at(one, "level") == "error").cloned().unwrap_or(Value::Null);
        let more = if error_count > 1 { format!(" (and {} more errors)", error_count - 1) } else { String::new() };
        return format!("{}: {}{more}", text_at(&first, "where"), text_at(&first, "message"));
    }
    if list_at(compiled, "actionList").is_empty() || !map_list.iter().any(|one| truthy(one.get("isRunnable"))) {
        let unreachable = map_list.iter().find_map(|one| one.get("unreachableWhy").filter(|value| truthy(Some(value))).map(text_of)).unwrap_or_default();
        return if unreachable.is_empty() { "no table map of the plan is migrated: add a table map with its target table".into() } else { unreachable };
    }
    String::new()
}

fn database_name_of(store: &Store, database_id: &str) -> Value {
    store.find("database", database_id).and_then(|one| one.get("name").cloned()).unwrap_or(Value::Null)
}

/// each side as its scenes draw it: { database, name, tableList (the version each map reads, the latest of the
/// rest), choiceList, relationshipManyToManyList }
fn side_view(store: &Store, data: &Value, resolver: &MapResolver, map_list: &[Value]) -> Value {
    let mut out = Map::new();
    for side in SIDE_LIST {
        let mut wanted: Map<String, Value> = Map::new();
        for one in map_list {
            let reference = one.get(side).filter(|value| truthy(Some(value))).cloned().unwrap_or_else(|| json!({}));
            if let Some(table) = resolver.base.tables.get(&text_or(reference.get("table"))).filter(|table| text_at(table, "param") == side) {
                wanted.insert(text_at(table, "id").to_string(), reference.get("version").filter(|value| truthy(Some(value))).cloned().unwrap_or(json!(1)));
            }
        }
        let mut table_list = Vec::new();
        let mut rel_list = Vec::new();
        for table in resolver.base.tables.of_param(side) {
            let version = wanted.get(text_at(table, "id")).and_then(|number| version_get(table, Some(number))).unwrap_or_else(|| version_latest(table));
            let mut definition = version["definition"].as_object().cloned().unwrap_or_default();
            definition.insert("tableId".into(), table["id"].clone());
            definition.insert("version".into(), version["number"].clone());
            if let Some(Value::Object(rel)) = definition.get("relationship").filter(|one| truthy(Some(one))) {
                let mut one = rel.clone();
                one.insert("intersect".into(), definition.get("logical").cloned().unwrap_or(Value::Null));
                rel_list.push(Value::Object(one));
            }
            table_list.push(Value::Object(definition));
        }
        let database_id = database_of(data, side);
        out.insert(
            side.into(),
            json!({ "database": if database_id.is_empty() { Value::Null } else { json!(database_id) }, "name": if database_id.is_empty() { json!("") } else { database_name_of(store, &database_id) },
                    "tableList": table_list, "choiceList": resolver.base.choice_list_of(side), "relationshipManyToManyList": rel_list }),
        );
    }
    Value::Object(out)
}

/// a plan in short, as the list shows it (nothing resolved)
pub fn plan_describe_short(store: &Store, plan: &PlanDocument) -> Value {
    let data = &plan.data;
    let map_list = list_at(data, "tableMapList");
    let mut count: Map<String, Value> = PROCESS_LIST.iter().map(|one| (one.to_string(), json!(0))).collect();
    for one in map_list {
        for (process, value) in process_count_of(one) {
            let now = count.get(&process).and_then(Value::as_i64).unwrap_or(0);
            count.insert(process, json!(now + value.as_i64().unwrap_or(0)));
        }
    }
    let mut out = Map::new();
    out.insert("id".into(), json!(plan.id));
    out.insert("name".into(), json!(Some(text_at(data, "name")).filter(|one| !one.is_empty()).unwrap_or(&plan.id)));
    out.insert("description".into(), json!(text_at(data, "description")));
    out.insert("note".into(), json!(text_at(data, "note")));
    out.extend(folder_describe(&plan.partition));
    out.insert("timeCreated".into(), data.get("timeCreated").cloned().unwrap_or(Value::Null));
    out.insert("paramList".into(), json!(list_at(data, "paramList")));
    for side in SIDE_LIST {
        let database_id = database_of(data, side);
        let name = if database_id.is_empty() {
            json!("")
        } else {
            store.find("database", &database_id).and_then(|one| one.get("name").filter(|name| truthy(Some(name))).cloned()).unwrap_or_else(|| json!(database_id))
        };
        out.insert(side.into(), json!({ "database": if database_id.is_empty() { Value::Null } else { json!(database_id) }, "name": name }));
    }
    out.insert("tableMapCount".into(), json!(map_list.len()));
    out.insert("tableSkippedCount".into(), json!(map_list.iter().filter(|one| truthy(one.get("isSkipped"))).count()));
    out.insert("choiceMapCount".into(), json!(list_at(data, "choiceMapList").len()));
    out.insert("tableCount".into(), json!(list_at(data, "tableList").len()));
    out.insert("manualCount".into(), json!(list_at(data, "manualList").len()));
    out.insert("columnCountByProcess".into(), Value::Object(count));
    out.insert("version".into(), plan.version_info(store));
    Value::Object(out)
}

/// A migration plan as a person works on it, described in detail, of a plan resolved: its parameters, tables,
/// table maps, option set mappings, manual steps, options; what it compiles to; its problems and what is not found
/// as expected
pub fn plan_describe_resolved(store: &Store, plan: &PlanDocument, resolved: &Resolved) -> Result<Value> {
    let data = &plan.data;
    let mut out = plan_describe_short(store, plan).as_object().cloned().unwrap_or_default();
    let resolver = &resolved.resolver;
    let compiled = &resolved.compiled;
    out.insert("paramList".into(), json!(resolved.param_list));
    out.insert("option".into(), compiled["option"].clone());
    out.insert("optionSaid".into(), data.get("option").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
    out.insert("manualList".into(), json!(manual_check(data.get("manualList"))?));
    out.insert("tableMapList".into(), json!(resolved.map_list));
    let choice_map_list = choice_map_said_list(data);
    out.insert("choiceMapList".into(), json!(choice_map_list));
    let scopes = ScopeStore::open(store, &plan.id)?;
    let scope_list: Vec<Value> = scopes.list(store, None)?.iter().map(|scope| scopes.describe(scope, None, false)).collect();
    out.insert("scopeList".into(), json!(scope_list));
    out.insert("problemList".into(), json!(resolver.base.problem_list));
    out.insert("dependList".into(), json!(abnormality_group_list(&resolver.base.abnormal_list, "map")));
    out.insert("compiled".into(), compiled.clone());
    out.insert("actionCount".into(), json!(list_at(compiled, "actionList").len()));
    let is_runnable = resolver.base.error_count() == 0 && !list_at(compiled, "actionList").is_empty() && resolved.map_list.iter().any(|one| truthy(one.get("isRunnable")));
    out.insert("isRunnable".into(), json!(is_runnable));
    out.insert("runnableWhy".into(), json!(runnable_why(resolver, &resolved.map_list, compiled)));
    let hash_list: Vec<Value> = resolved.param_list.iter().map(|one| one.get("reading").and_then(|reading| reading.get("hash")).cloned().unwrap_or(Value::Null)).collect();
    out.insert("revision".into(), json!(dmt_core::fileio::hash_data(&json!([document_of(data), hash_list]))));
    let label = |one: &Value| map_label_of(resolver, one);
    out.insert("tableList".into(), json!(table_describe_list(&resolver.base, list_at(data, "paramList"), &resolved.map_list, &resolved.table_state, "map", &label)));
    out.insert("tableById".into(), table_by_id_of(&resolver.base));
    out.insert("sideView".into(), side_view(store, data, resolver, &resolved.map_list));
    out.insert("choiceByParam".into(), choice_by_param_of(&resolver.base, data, &choice_map_list, true));
    Ok(Value::Object(out))
}

/// the tables of a plan as its page lists them, and its parameters described: the plan resolved
pub fn resolved_tables(store: &Store, data: &Value) -> Result<(Vec<Value>, Vec<Value>)> {
    let resolved = plan_resolve(store, data)?;
    let label = |one: &Value| map_label_of(&resolved.resolver, one);
    let table_list = table_describe_list(&resolved.resolver.base, list_at(data, "paramList"), &resolved.map_list, &resolved.table_state, "map", &label);
    Ok((table_list, resolved.param_list.clone()))
}

pub fn plan_describe(store: &Store, plan: &PlanDocument) -> Result<Value> {
    let resolved = plan_resolve(store, &plan.data)?;
    plan_describe_resolved(store, plan, &resolved)
}

/// a migration plan as written and resolved; version: that version alone, read only
pub fn plan_get(store: &Store, pid: &str, version: &str) -> Result<Value> {
    let plan = plan_open(store, pid, version)?;
    plan_describe(store, &plan)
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

// ---------- the plan as a document in versions

/// whether Rust answers a call changing a plan: one kept in a file opened as External is python's
pub fn here_check(store: &Store, pid: &str) -> Result<()> {
    if store.workspace.is_external(pid) {
        return Err(pass_on("a migration plan kept in a file opened as External"));
    }
    Ok(())
}

pub fn plan_version_list(store: &Store, pid: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let mut version_list = plan.version_list(store);
    version_list.reverse();
    Ok(json!({ "versionList": version_list, "version": plan.version_info(store) }))
}

pub fn plan_move(store: &mut Store, pid: &str, before: &str, after: &str) -> Result<Value> {
    plan_document_move(store, &MIG_PLAN, pid, before, after)
}

pub fn plan_version_alias_set(store: &mut Store, pid: &str, version: &str, alias: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let one = plan.version_alias_set(store, version, Some(alias))?;
    let mut version_list = plan.version_list(store);
    version_list.reverse();
    Ok(json!({ "version": one, "versionList": version_list }))
}

pub fn plan_version_remove(store: &mut Store, pid: &str, version: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let removed = plan.version_remove(store, version)?;
    let mut version_list = plan.version_list(store);
    version_list.reverse();
    Ok(json!({ "removed": removed, "versionList": version_list, "version": plan.version_info(store) }))
}

pub fn plan_compare(store: &Store, pid: &str, before: &str, after: &str, context: Option<usize>) -> Result<Value> {
    dmt_core::plan::compare::plan_compare(store, &MIG_PLAN, "tableMapList", pid, before, after, context)
}

/// a plan taken out with its scopes: { removedList }
pub fn plan_remove(store: &mut Store, pid: &str) -> Result<Value> {
    plan_open(store, pid, "")?;
    here_check(store, pid)?;
    let mut removed = store.workspace.remove_prefix(&format!("{pid}."))?;
    store.workspace.remove(pid)?;
    removed.push(pid.to_string());
    Ok(json!({ "removedList": removed }))
}

pub fn plan_save(store: &mut Store, pid: &str, is_new_version: bool, note: &str) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid)?;
    plan.save(store, is_new_version, note)?;
    plan_get(store, pid, "")
}

pub fn plan_discard(store: &mut Store, pid: &str) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid)?;
    plan.discard(store)?;
    plan_get(store, pid, "")
}

pub fn plan_version_checkout(store: &mut Store, pid: &str, version: &str, is_discarded: bool) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid)?;
    plan.checkout(store, version, is_discarded)?;
    plan_get(store, pid, "")
}

/// its name, description, note; its options; its manual steps; the order of its table maps (mapIdList)
pub fn plan_update(store: &mut Store, pid: &str, patch: &Value) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid)?;
    for key in ["name", "description", "note"] {
        if let Some(value) = patch.get(key).filter(|one| !one.is_null()) {
            plan.data[key] = json!(py_str(value));
        }
    }
    if text_or(plan.data.get("name")).trim().is_empty() {
        return Err(invalid("a migration plan has a name"));
    }
    if let Some(option) = patch.get("option").filter(|one| !one.is_null()) {
        option_resolve(store, Some(option))?;
        plan.data["option"] = Value::Object(option.as_object().into_iter().flatten().filter(|(_, value)| !value.is_null() && value.as_str() != Some("")).map(|(key, value)| (key.clone(), value.clone())).collect());
    }
    if let Some(manual) = patch.get("manualList").filter(|one| !one.is_null()) {
        plan.data["manualList"] = json!(manual_check(Some(manual))?);
    }
    if let Some(order) = patch.get("mapIdList").filter(|one| !one.is_null()) {
        let map_list = list_at(&plan.data, "tableMapList").to_vec();
        // a dict by id keeps the last of an id
        let by_id = |id: &str| map_list.iter().rev().find(|one| text_at(one, "id") == id).cloned();
        let chosen: Vec<String> = order.as_array().into_iter().flatten().map(text_of).filter(|id| by_id(id).is_some()).collect();
        let mut next: Vec<Value> = chosen.iter().filter_map(|id| by_id(id)).collect();
        next.extend(map_list.iter().filter(|one| !chosen.iter().any(|id| id == text_at(one, "id"))).cloned());
        plan.data["tableMapList"] = json!(next);
    }
    plan.write(store, "changed")?;
    plan_get(store, pid, "")
}

// ---------- parameters, and a plan made

/// a parameter as it may be written: source or target, a database it is bound to (or none), the scopes of its
/// tables and option sets of concern
pub fn param_check(store: &Store, param: &Value, plan_id: &str) -> Result<Value> {
    let pid = param.get("id").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
    if !SIDE_LIST.contains(&pid.as_str()) {
        return Err(invalid("a parameter of a migration plan is one of ['source', 'target']"));
    }
    let database = if truthy(param.get("database")) { Some(store.database_get(&py_str(&param["database"]))?) } else { None };
    let database_id = database.as_ref().map(|one| text_of(&one["id"])).unwrap_or_default();
    let mut out = Map::new();
    out.insert("id".into(), json!(pid));
    out.insert("type".into(), json!("database"));
    out.insert("database".into(), database.as_ref().map(|one| one["id"].clone()).unwrap_or(Value::Null));
    for (scope_type, key) in SCOPE_KEY_LIST {
        let mut reference = scope_ref_check(param.get(key), scope_type)?;
        if let Some(said) = reference.clone().filter(|one| truthy(one.get("scope"))) {
            let holder = [text_or(said.get("holder")), database_id.clone(), plan_id.to_string()].into_iter().find(|one| !one.is_empty()).unwrap_or_default();
            if holder.is_empty() {
                return Err(invalid(format!("the {key} of a parameter names the holder of its scope")));
            }
            let scope = ScopeStore::open(store, &holder)?.get(store, &text_of(&said["scope"]), Some(scope_type))?;
            let group_list = group_id_list_resolve(&scope, said.get("groupList"))?;
            let mut one = Map::new();
            one.insert("holder".into(), json!(holder));
            one.insert("scope".into(), said["scope"].clone());
            if !group_list.is_empty() {
                one.insert("groupList".into(), json!(group_list));
            }
            reference = Some(Value::Object(one));
        }
        if let Some(one) = reference.filter(|one| truthy(Some(one))) {
            out.insert(key.into(), one);
        }
    }
    Ok(Value::Object(out))
}

/// a parameter bound anew: to another database (or none), its scopes of concern
pub fn plan_param_set(store: &mut Store, pid: &str, param: &Value) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid)?;
    let checked = param_check(store, param, pid)?;
    let mut param_list: Vec<Value> = list_at(&plan.data, "paramList").iter().filter(|one| one.get("id") != checked.get("id")).cloned().collect();
    param_list.push(checked.clone());
    param_list.sort_by_key(|one| SIDE_LIST.iter().position(|side| one.get("id").and_then(Value::as_str) == Some(*side)).unwrap_or(SIDE_LIST.len()));
    plan.data["paramList"] = json!(param_list);
    plan.write(store, &format!("parameter {}", text_of(&checked["id"])))?;
    plan_get(store, pid, "")
}

/// the source tables a plan made without a list starts with: those of concern of the source when a scope says
/// which; else the custom tables of the source found by name in the target; else every custom table
fn table_list_default(resolver: &mut MapResolver) -> Vec<String> {
    let Some(reading) = resolver.base.reading("source") else { return Vec::new() };
    let concern = reading.get("concern").cloned().unwrap_or_else(|| json!({}));
    let table_list = list_at(&reading["schema"], "tableList");
    if concern.get("tableScope").is_some_and(|scope| truthy(Some(scope)) && !truthy(scope.get("isMissing"))) {
        let mut out: Vec<String> = table_list.iter().map(|one| text_at(one, "logical").to_string()).collect();
        out.sort();
        return out;
    }
    let custom: Vec<String> = table_list.iter().filter(|one| truthy(one.get("isCustom")) && !truthy(one.get("isIntersect"))).map(|one| text_at(one, "logical").to_string()).collect();
    let target = resolver.base.definition("target").map(|read| SchemaIndex::new(&read["schema"]));
    let mut both: Vec<String> = custom.iter().filter(|logical| target.as_ref().is_some_and(|index| index.table(logical).is_some())).cloned().collect();
    let mut out = if both.is_empty() { custom } else { std::mem::take(&mut both) };
    out.sort();
    out
}

/// A migration plan made at once, its first version: its two databases as parameters, and a table map for each
/// table of the source named (none named: those of concern of the source, else its custom tables found by name
/// in the target), each proposed from the names and its tables copied into the plan
#[allow(clippy::too_many_arguments)]
pub fn plan_create(store: &mut Store, source: &str, target: &str, name: &str, description: &str, table_list: Option<&Value>, param_list: Option<&Value>, is_proposed: bool) -> Result<Value> {
    let said_of = |side: &str| param_list.and_then(Value::as_array).into_iter().flatten().rev().find(|one| one.get("id").and_then(Value::as_str) == Some(side)).cloned();
    let mut checked = Vec::new();
    for side in SIDE_LIST {
        let mut said = said_of(side).and_then(|one| one.as_object().cloned()).unwrap_or_default();
        let database = said.get("database").filter(|one| truthy(Some(one))).cloned().or_else(|| Some(if side == "source" { source } else { target }).filter(|one| !one.is_empty()).map(|one| json!(one)));
        said.insert("id".into(), json!(side));
        said.insert("database".into(), database.unwrap_or(Value::Null));
        checked.push(param_check(store, &Value::Object(said), "")?);
    }
    let name = if name.trim().is_empty() {
        let name_list: Vec<String> = plan_list(store)?.iter().map(|one| text_of(one.get("name").unwrap_or(&Value::Null))).collect();
        dmt_core::resource::name_default("Migration plan", &name_list)
    } else {
        name.trim().to_string()
    };
    let reference_list = dmt_core::isolation::references_of(KIND_PLAN, &json!({ "paramList": checked }))?;
    let partition = dmt_core::isolation::folder_for(&store.workspace, &reference_list, &format!("the migration plan {name}"))?;
    let pid = dmt_core::ids::id_new();
    let mut data = document_of(&json!({ "name": name, "description": description, "paramList": checked, "timeCreated": dmt_core::ids::time_now() }));
    {
        let mut resolver = resolver_of(store, &data)?;
        let wanted: Vec<String> = match table_list.filter(|one| !one.is_null()) {
            Some(list) => {
                let mut out: Vec<String> = Vec::new();
                for one in list.as_array().into_iter().flatten().map(py_str) {
                    if !out.contains(&one) {
                        out.push(one);
                    }
                }
                out
            }
            None => table_list_default(&mut resolver),
        };
        if !wanted.is_empty() {
            crate::plan_map::map_add_into(store, &mut data, &json!({ "tableList": wanted, "isProposed": is_proposed }), &mut resolver)?;
        }
    }
    let path_list = vec![plan_path(&pid)];
    let document = document_of(&data);
    let Store { project, workspace } = store;
    workspace.put(project, KIND_PLAN, &pid, &document, &dmt_core::workspace::Put { folder: Some(&partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note: "made", ..Default::default() })?;
    plan_get(store, &pid, "")
}

// ---------- frozen: what an execution runs

/// The plan as an execution runs it, a resource of its own depending on nothing: the plan as it is read now
/// (its changes not saved included), compiled, the parameters with what each stands for, what is left out and
/// why, and the plan drawn as its page draws it. It says where it came from. Refused while the plan has an
/// error, or nothing to run
pub fn plan_freeze(store: &Store, plan: &PlanDocument) -> Result<Value> {
    let resolved = plan_resolve(store, &plan.data)?;
    let view = plan_describe_resolved(store, plan, &resolved)?;
    if !truthy(view.get("isRunnable")) {
        return Err(invalid(format!("the plan cannot run yet: {}", text_at(&view, "runnableWhy"))));
    }
    let left_out: Vec<Value> = resolved
        .map_list
        .iter()
        .filter(|one| !truthy(one.get("isRunnable")))
        .map(|one| {
            let why = [one.get("leftOutWhy"), one.get("unreachableWhy"), one.get("state")].into_iter().flatten().find(|value| truthy(Some(value))).cloned().unwrap_or(Value::Null);
            json!({ "map": one["id"], "name": map_label_of(&resolved.resolver, one), "why": why, "state": one["state"] })
        })
        .collect();
    let mut view_frozen = view.as_object().cloned().unwrap_or_default();
    view_frozen.insert("isFrozen".into(), json!(true));
    let mut frozen = Map::new();
    frozen.insert("format".into(), json!(FROZEN_FORMAT));
    frozen.insert("from".into(), plan.from_said(store));
    frozen.insert("time".into(), json!(dmt_core::ids::time_now()));
    frozen.insert("paramList".into(), json!(resolved.param_list));
    frozen.insert("compiled".into(), resolved.compiled.clone());
    frozen.insert("leftOutList".into(), json!(left_out));
    frozen.insert("problemList".into(), json!(resolved.resolver.base.problem_list));
    frozen.insert("dependList".into(), view["dependList"].clone());
    frozen.insert("view".into(), Value::Object(view_frozen));
    frozen.insert("document".into(), document_of(&plan.data));
    let body: Map<String, Value> = frozen.iter().filter(|(key, _)| *key != "time" && *key != "hash").map(|(key, value)| (key.clone(), value.clone())).collect();
    frozen.insert("hash".into(), json!(dmt_core::fileio::hash_data(&Value::Object(body))));
    Ok(Value::Object(frozen))
}

// ---------- what other parts read of the plans

/// the plan as saved (its head version), whatever is changed and not saved: what another resource depending on
/// it reads (a check plan taking its rules from its table maps)
pub fn plan_saved(store: &Store, pid: &str) -> Result<PlanDocument> {
    let plan = plan_open(store, pid, "")?;
    match (&plan.head, plan.is_dirty) {
        (Some(head), true) => plan_open(store, pid, head),
        _ => Ok(plan),
    }
}

/// every table map as another resource reads it, by the logical names of its tables: { id, source, target
/// (logical names), match, matchColumnList, write, columnList, isSkipped, sourceTable, targetTable }
pub fn map_view_list(store: &Store, data: &Value) -> Result<Vec<Value>> {
    let resolver = resolver_of(store, data)?;
    let mut out = Vec::new();
    for found in list_at(data, "tableMapList") {
        let source = side_definition(&resolver.base, found.get("source"));
        let target = if truthy(found.get("target")) { side_definition(&resolver.base, found.get("target")) } else { None };
        let mut one: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| !["source", "target", "expect"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        one.insert("source".into(), source.as_ref().and_then(|table| table.get("logical")).cloned().unwrap_or(Value::Null));
        one.insert("target".into(), target.as_ref().and_then(|table| table.get("logical")).cloned().unwrap_or(Value::Null));
        one.insert("sourceTable".into(), source.unwrap_or(Value::Null));
        one.insert("targetTable".into(), target.unwrap_or(Value::Null));
        out.push(Value::Object(one));
    }
    Ok(out)
}

/// a table map as another resource reads it; None when the plan has none of that id
pub fn map_view_of(store: &Store, data: &Value, mid: &str) -> Result<Option<Value>> {
    Ok(map_view_list(store, data)?.into_iter().rev().find(|one| text_at(one, "id") == mid))
}

pub fn not_found_map(mid: &str) -> dmt_base::error::Error {
    not_found(format!("the plan has no table map {mid}"))
}
