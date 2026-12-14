//! The apis of the suggestions (doc/dmt_impl_suggest.md) and of the migration order of tables, as python names
//! them in `dmt/api/api_scope.py`. A suggestion is given the tables it works on as a set of tables: what was
//! read of a database narrowed by scopes ({ database, tableScope?, choiceScope? }), or what is of concern of a
//! plan's parameter ({ plan, param }: of a check plan or of a migration plan).

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, pass_on, text_param};
use dmt_core::project::project_of;
use dmt_core::plan::resolve::TableResolver;
use dmt_core::resource::Store;
use dmt_core::schema::reading_active;
use dmt_core::suggest::{MATCH_SCORE_MIN, PAIR_SCORE_MIN, column_exclude_list, column_match, column_rank, suggest_list, table_pair, table_rank};

use crate::order::TableOrderStore;
use crate::reading::{Index, Known};

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("suggest/list", "the suggestions the tool can make, each with what it tells from and what a caller may say (its options and their defaults)", [], api_list),
        entry!("suggest/table/match", "given a source table, the tables of a target it most likely corresponds to, the likeliest first: source, target: sets of tables ({ plan, param } or { database, … }); table: the source table", [need("source"), need("table"), need("target"), may("limit")], api_table_match),
        entry!("suggest/table/pair", "a target table for every source table of a set (tableList: those alone), one to one: [{ source, target | null, score, reasonList, candidateList }]", [need("source"), need("target"), may("tableList"), may("scoreMin")], api_table_pair),
        entry!("suggest/column/match", "the columns of a pair of tables matched one to one: { pairList, excludeList, unmatchedSourceList, unmatchedTargetList }; excludeList: the columns left out (logical or display names; not said: the config check.columnMatchExcludeList)", [need("source"), need("sourceTable"), need("target"), need("targetTable"), may("excludeList"), may("scoreMin")], api_column_match),
        entry!("suggest/column/rank", "given a column of a source table, the columns of a target table it most likely corresponds to, the likeliest first; takenList: target columns held against another column already", [need("source"), need("sourceTable"), need("column"), need("target"), need("targetTable"), may("limit"), may("takenList")], api_column_rank),
        entry!("database/order/list", "the migration orders computed for a database, the latest first: each with what it was computed from and its counts", [need("id")], api_order_list),
        entry!("database/order/run", "a migration order of tables computed and kept: from a scan result (canvas, at its head or a version) or the active reading, of every table or of those of a table scope ({ holder?, scope, groupList? })", [need("id"), may("canvas"), may("version"), may("scope"), may("name")], api_order_run),
        entry!("database/order/get", "one migration order: what it was computed from, its tables in order, its groups (cycles with the lookups deferred), its levels, the lookups between its tables", [need("id"), need("order")], api_order_get),
        entry!("database/order/remove", "a migration order removed", [need("id"), need("order")], api_order_remove),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// a set of tables as a suggestion is given it: its schema narrowed to what is of concern
fn table_set(store: &Store, said: &Value) -> Result<Value> {
    if !said.is_object() {
        return Err(invalid("a set of tables is { plan, param } or { database, tableScope?, choiceScope? }"));
    }
    if truthy(said.get("plan")) {
        // a plan of a check or of a migration: its parameter's tables of concern (the plan's own over its database as read)
        let plan_id = py_str(&said["plan"]);
        let param = said.get("param").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
        let kind = store.workspace.record(&plan_id).map(|one| one.kind.clone()).unwrap_or_default();
        let found = if kind == crate::plan::KIND_PLAN {
            let plan = crate::plan::plan_open(store, &plan_id, "")?;
            crate::plan::resolver_of(store, &plan.data)?.base.reading(&param)
        } else {
            if kind != "check-plan" {
                return Err(not_found(format!("no check plan {plan_id}")));
            }
            let data = dmt_core::scope::plan_data_of(store, &plan_id);
            let is_before_tables = truthy(data.get("local")) || list_at(&data, "actionList").iter().any(|one| ["source", "target"].iter().any(|side| one.get(*side).is_some_and(|said| said.get("param").is_some())));
            if is_before_tables {
                return Err(pass_on("a check plan of the format before it held its tables: python makes them"));
            }
            TableResolver::new(store, "action", "action", list_at(&data, "paramList"), list_at(&data, "tableList"), list_at(&data, "choiceList")).reading(&param)
        };
        return found.ok_or_else(|| invalid(format!("the plan has no database parameter {}, or nothing was read of its database", dmt_core::plan::table::python_str(said.get("param")))));
    }
    if !truthy(said.get("database")) {
        return Err(invalid("a set of tables names a plan (of a check, of a migration) and its parameter, or a database"));
    }
    let known = Known::open(store, &py_str(&said["database"]))?;
    let mut reference = Vec::new();
    for (scope_type, key) in [("table", "tableScope"), ("choice", "choiceScope")] {
        let mut one = dmt_core::scope::scope_ref_check(said.get(key), scope_type)?;
        if let Some(found) = one.as_mut() {
            if truthy(found.get("scope")) && !truthy(found.get("holder")) {
                found["holder"] = json!(known.id);
            }
        }
        reference.push(one);
    }
    let found = dmt_core::scope::reading_scoped(store, &reading_active(&store.workspace, &known.id)?, reference[0].as_ref(), reference[1].as_ref())?;
    if let Some(error) = list_at(&found, "problemList").iter().find(|one| one["level"] == "error") {
        return Err(invalid(text_of(&error["message"])));
    }
    Ok(found)
}

fn table_of(set: &Value, logical: &Value, side: &str) -> Result<Value> {
    let logical = if logical.is_null() || logical == "" { String::new() } else { py_str(logical) };
    let index = Index::new(&set["schema"]);
    index.table(&logical).cloned().ok_or_else(|| not_found(format!("the {side} has no table {logical} among its tables of concern")))
}

fn number_param(param: &Value, name: &str, default: f64) -> Result<f64> {
    match param.get(name) {
        None | Some(Value::Null) => Ok(default),
        Some(value) => value.as_f64().or_else(|| value.as_str().and_then(|text| text.trim().parse().ok())).ok_or_else(|| invalid(format!("could not convert string to float: {}", py_str(value)))),
    }
}

fn limit_param(param: &Value, name: &str, default: usize) -> usize {
    match param.get(name) {
        None | Some(Value::Null) => default,
        Some(value) => value.as_f64().map(|one| one.max(0.0) as usize).unwrap_or(default),
    }
}

fn api_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let suggest = suggest_list();
    let default = suggest[1]["optionList"][0]["default"].clone();
    Ok(json!({ "suggestList": suggest, "columnExcludeList": column_exclude_list(&store.project, None)?, "columnExcludeDefault": default }))
}

fn api_table_match(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (source, target) = (table_set(&store, &param["source"])?, table_set(&store, &param["target"])?);
    let table = table_of(&source, &param["table"], "source")?;
    Ok(json!({ "table": param["table"], "candidateList": table_rank(&table, list_at(&target["schema"], "tableList"), limit_param(param, "limit", 8), None) }))
}

fn api_table_pair(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (source, target) = (table_set(&store, &param["source"])?, table_set(&store, &param["target"])?);
    let wanted: Option<Vec<String>> = param.get("tableList").filter(|one| !one.is_null()).map(|one| one.as_array().into_iter().flatten().map(text_of).collect());
    let source_list: Vec<Value> = list_at(&source["schema"], "tableList").iter().filter(|one| wanted.as_ref().is_none_or(|wanted| wanted.contains(&text_of(&one["logical"])))).cloned().collect();
    let target_list = list_at(&target["schema"], "tableList");
    let pair_list = table_pair(&source_list, target_list, number_param(param, "scoreMin", PAIR_SCORE_MIN)?, 3);
    Ok(json!({ "pairList": pair_list, "sourceCount": source_list.len(), "targetCount": target_list.len() }))
}

fn api_column_match(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (source, target) = (table_set(&store, &param["source"])?, table_set(&store, &param["target"])?);
    let exclude = column_exclude_list(&store.project, param.get("excludeList"))?;
    let mut found = column_match(&table_of(&source, &param["sourceTable"], "source")?, &table_of(&target, &param["targetTable"], "target")?, Some(&exclude), number_param(param, "scoreMin", MATCH_SCORE_MIN)?);
    found["excludeSaid"] = json!(exclude);
    Ok(found)
}

fn api_column_rank(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let (source, target) = (table_set(&store, &param["source"])?, table_set(&store, &param["target"])?);
    let source_table = table_of(&source, &param["sourceTable"], "source")?;
    let column = text_of(&param["column"]);
    let Some(found) = list_at(&source_table, "columnList").iter().find(|one| one["logical"] == column.as_str()).cloned() else {
        return Err(not_found(format!("{} has no column {column}", py_str(&param["sourceTable"]))));
    };
    let taken: Vec<String> = list_at(param, "takenList").iter().map(text_of).collect();
    Ok(json!({ "column": param["column"], "candidateList": column_rank(&found, &table_of(&target, &param["targetTable"], "target")?, limit_param(param, "limit", 12), &taken) }))
}

fn api_order_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let orders = TableOrderStore::open(&store, &text_param(param, "id")?)?;
    let canvas_list: Vec<Value> = orders
        .known
        .canvas_summary_list(&store)?
        .into_iter()
        .filter(|one| truthy(one.get("tableCount")))
        .map(|one| json!({ "id": one["id"], "name": one["name"], "origin": one.get("origin").cloned().unwrap_or(Value::Null), "action": one.get("action").cloned().unwrap_or(Value::Null), "time": one.get("time").cloned().unwrap_or(Value::Null), "tableCount": one.get("tableCount").cloned().unwrap_or(Value::Null) }))
        .collect();
    Ok(json!({ "orderList": orders.list(&store)?, "canvasList": canvas_list }))
}

fn api_order_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let orders = TableOrderStore::open(&store, &text_param(param, "id")?)?;
    let one = orders.run(&mut store, &text_param(param, "canvas")?, &text_param(param, "version")?, param.get("scope"), &text_param(param, "name")?)?;
    let mut said = one.clone();
    said["count"] = one["result"]["count"].clone();
    said["isOrdered"] = one["result"]["isOrdered"].clone();
    Ok(json!({ "order": TableOrderStore::summary_of(&said) }))
}

fn api_order_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let orders = TableOrderStore::open(&store, &text_param(param, "id")?)?;
    let order = orders.get(&store, &text_param(param, "order")?)?;
    Ok(json!({ "order": order, "database": { "id": orders.known.id, "name": orders.known.label(), "isExample": orders.known.is_example } }))
}

fn api_order_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let order = text_param(param, "order")?;
    TableOrderStore::open(&store, &text_param(param, "id")?)?.remove(&mut store, &order)?;
    Ok(json!({ "removed": order }))
}
