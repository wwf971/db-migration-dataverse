//! The apis of what was read from a database (`dmt/api/api_canvas.py`, doc/dmt_core_database.md#readings): the
//! names of its tables and option sets, the versions of what was read, its canvases; the scans and what they
//! are at (`database/action/*`), a canvas given tables read now or read again (`scan.rs`). A canvas narrowed by
//! scopes draws what is of concern (rust-core `scope.rs` reading_scoped).

use serde_json::{Value, json};

use dmt_base::error::{Result, not_found};
use dmt_base::value::{list_at, text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_list_param, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_core::schema::reading_active;

use crate::plan::tables_of_database;
use crate::reading::{KIND_CHOICE_LIST, KIND_TABLE_LIST, Known, canvas_list_all, table_view};

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("database/table/list", "the names of every table of a database as they were listed last ({ time: null } when never): what a search of tables reads; with isRead, each says whether its columns were read", [need("id"), may("isRead")], api_table_list),
        entry!("database/table/get", "one table with its columns, option sets and relationships: as read last, or (never read, or isLive) read from the database now", [need("id"), need("table"), may("isLive")], api_table_get),
        entry!("database/choice/list", "the option sets of a database: the global ones as they were listed last, and the local ones of the tables read", [need("id")], api_choice_list),
        entry!("database/choice/get", "one option set with its options, and the columns of the tables read that use it", [need("id"), need("name")], api_choice_get),
        entry!("database/action/list", "the scans of a database, each with what it made last", [need("id")], api_action_list),
        entry!("database/action/run", "a scan run now: the names of the tables or the option sets (a new version of the list), or tables read into the canvas of the scan; param: the parameters of the option-set scan { scope, columns }", [need("id"), need("action"), may("param")], api_action_run),
        entry!("database/action/progress", "what a scan running on a database is at: { action, done, total, table }, or null", [need("id")], api_action_progress),
        entry!("database/item/version/list", "the versions of a data item of a database (key: table-list, choice-list, canvas.{id}), the latest first, the head marked", [need("id"), need("key")], api_item_version_list),
        entry!("database/item/get", "a data item of a database as the asset layer keeps it: its record, its item file, its versions, its events, and the start of the data of one version (the head without one)", [need("id"), need("key"), may("version")], api_item_get),
        entry!("database/item/head/set", "the head of a data item moved to one of its versions: what is read from now on; a later reading is made from it", [need("id"), need("key"), need("version")], api_item_head_set),
        entry!("database/item/version/remove", "a version of a data item removed for good: never its head, never its only one", [need("id"), need("key"), need("version")], api_item_version_remove),
        entry!("canvas/list", "the canvases: of one database, or of every one", [may("database")], api_canvas_list),
        entry!("canvas/get", "a canvas with what it draws: its tables and option sets as items, the tables they look up outside it, how it is drawn, its changes and versions; version: one of its versions (its head without one); tableScope, choiceScope: scopes of the database { scope, groupList? } narrowing what is drawn to what is of concern", [need("database"), need("id"), may("version"), may("tableScope"), may("choiceScope")], api_canvas_get),
        entry!("canvas/create", "a canvas of a person on a database, empty or with tables read now", [need("database"), may("name"), may("tableList"), may("description")], api_canvas_create),
        entry!("canvas/update", "the name, the description of a canvas, whether the system columns are drawn; answers what it draws now", [need("database"), need("id"), may("name"), may("description"), may("isSystemColumnShown")], api_canvas_update),
        entry!("canvas/table/add", "tables read from the database now and put on a canvas of a person; answers what it draws now", [need("database"), need("id"), need("tableList")], api_canvas_table_add),
        entry!("canvas/table/remove", "tables taken off a canvas of a person; answers what it draws now", [need("database"), need("id"), need("tableList")], api_canvas_table_remove),
        entry!("canvas/save", "how a canvas of a person is drawn (a diagram), and with tableList the tables it still holds; a new version", [need("database"), need("id"), may("diagram"), may("tableList")], api_canvas_save),
        entry!("canvas/refresh", "a canvas read again from the database: a new version, with what changed (tables gone, columns added, removed, changed, options)", [need("database"), need("id")], api_canvas_refresh),
        entry!("canvas/duplicate", "a copy of a canvas a person may change, under another name", [need("database"), need("id"), may("name")], api_canvas_duplicate),
        entry!("canvas/remove", "a canvas removed", [need("database"), need("id")], api_canvas_remove),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn flag(param: &Value, name: &str, default: bool) -> bool {
    match param.get(name) {
        None => default,
        Some(value) => truthy(Some(value)),
    }
}

fn list_param(param: &Value, name: &str) -> Result<Vec<String>> {
    Ok(text_list_param(param, name)?.unwrap_or_default())
}

/// a canvas with what it draws, and whether a migration plan holds a table of its database
fn full(store: &Store, known: &Known, canvas_id: &str, version: Option<&str>, table_scope: Option<&Value>, choice_scope: Option<&Value>) -> Result<Value> {
    let table_set = tables_of_database(store, &known.id);
    let mut out = known.canvas_view(store, canvas_id, &table_set, version, table_scope, choice_scope)?;
    out["isPlanBound"] = json!(!table_set.is_empty());
    Ok(out)
}

fn api_table_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let doc = known.name_list_get(&store, KIND_TABLE_LIST)?.unwrap_or_else(|| json!({}));
    let read_time = if flag(param, "isRead", true) { reading_active(&store.workspace, &known.id)?["tableTime"].clone() } else { json!({}) };
    let mut out = known.name_list_summary(&store, KIND_TABLE_LIST)?;
    out["change"] = doc.get("change").cloned().unwrap_or(Value::Null);
    out["tableList"] = Value::Array(
        list_at(&doc, "itemList")
            .iter()
            .map(|one| {
                let mut one = one.clone();
                one["timeRead"] = read_time.get(text_of(&one["logical"])).cloned().unwrap_or(Value::Null);
                one
            })
            .collect(),
    );
    Ok(out)
}

fn api_table_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let mut found = known.table_read(&store, &text_of(&param["table"]), flag(param, "isLive", false))?;
    found["view"] = table_view(&found["table"]);
    Ok(found)
}

fn api_choice_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let doc = known.name_list_get(&store, KIND_CHOICE_LIST)?.unwrap_or_else(|| json!({}));
    let schema = reading_active(&store.workspace, &known.id)?["schema"].clone();
    let mut out: Vec<Value> = Vec::new();
    for choice in list_at(&schema, "choiceList") {
        if out.iter().any(|one| one["name"] == choice["name"]) {
            continue;
        }
        out.push(json!({
            "name": choice["name"], "displayName": choice.get("displayName").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
            "isGlobal": truthy(choice.get("isGlobal")), "optionCount": list_at(choice, "optionList").len(),
        }));
    }
    out.sort_by(|a, b| (a["isGlobal"] != true, text_of(&a["name"])).cmp(&(b["isGlobal"] != true, text_of(&b["name"]))));
    let mut said = known.name_list_summary(&store, KIND_CHOICE_LIST)?;
    said["change"] = doc.get("change").cloned().unwrap_or(Value::Null);
    said["choiceList"] = Value::Array(out);
    Ok(said)
}

fn api_choice_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let name = text_of(&param["name"]);
    let schema = reading_active(&store.workspace, &known.id)?["schema"].clone();
    let Some(choice) = list_at(&schema, "choiceList").iter().find(|one| one["name"] == name.as_str()).cloned() else {
        return Err(not_found(format!("no option set {name} was read from the database")));
    };
    let mut use_list = Vec::new();
    for table in list_at(&schema, "tableList") {
        for column in list_at(table, "columnList") {
            if column.get("choice") == Some(&json!(name)) {
                use_list.push(json!({
                    "table": table["logical"], "tableName": table.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
                    "column": column["logical"], "columnName": column.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
                }));
            }
        }
    }
    Ok(json!({ "choice": choice, "useList": use_list }))
}

fn api_item_version_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let key = text_param(param, "key")?;
    let version_list = Known::open(&store, &text_param(param, "id")?)?.item_version_list(&store, &key)?;
    Ok(json!({ "key": key, "versionList": version_list }))
}

fn api_item_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let version = param_of(param, "version").map(text_of);
    Known::open(&store, &text_param(param, "id")?)?.item_detail(&store, &text_param(param, "key")?, version.as_deref())
}

fn api_item_head_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let key = text_param(param, "key")?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let version_list = known.item_head_set(&mut store, &key, &text_param(param, "version")?)?;
    Ok(json!({ "key": key, "versionList": version_list }))
}

fn api_item_version_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let key = text_param(param, "key")?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let version_list = known.item_version_remove(&mut store, &key, &text_param(param, "version")?)?;
    Ok(json!({ "key": key, "versionList": version_list }))
}

fn api_canvas_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let canvas_list = match param_of(param, "database").filter(|one| truthy(Some(one))) {
        Some(database) => Known::open(&store, &text_of(database))?.canvas_summary_list(&store)?,
        None => canvas_list_all(&store)?,
    };
    Ok(json!({ "canvasList": canvas_list }))
}

fn api_canvas_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let version = param_of(param, "version").filter(|one| truthy(Some(one))).map(text_of);
    full(&store, &known, &text_param(param, "id")?, version.as_deref(), param.get("tableScope"), param.get("choiceScope"))
}

fn api_canvas_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let doc = known.canvas_create(&mut store, &text_param(param, "name")?, &text_param(param, "description")?, &list_param(param, "tableList")?)?;
    Ok(json!({ "id": doc["id"], "database": known.id, "name": doc["name"], "isExample": known.is_example }))
}

fn api_canvas_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let canvas_id = text_param(param, "id")?;
    let patch = [("name", param.get("name").cloned()), ("description", param.get("description").cloned()), ("isSystemColumnShown", param.get("isSystemColumnShown").cloned())];
    known.canvas_update(&mut store, &canvas_id, &patch)?;
    full(&store, &known, &canvas_id, None, None, None)
}

fn api_canvas_table_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let canvas_id = text_param(param, "id")?;
    known.canvas_table_remove(&mut store, &canvas_id, &list_param(param, "tableList")?)?;
    full(&store, &known, &canvas_id, None, None, None)
}

fn api_canvas_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let canvas_id = text_param(param, "id")?;
    let table_list = text_list_param(param, "tableList")?;
    known.canvas_save(&mut store, &canvas_id, param_of(param, "diagram"), table_list.as_deref())?;
    full(&store, &known, &canvas_id, None, None, None)
}

fn api_canvas_duplicate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let doc = known.canvas_duplicate(&mut store, &text_param(param, "id")?, &text_param(param, "name")?)?;
    Ok(json!({ "id": doc["id"], "database": known.id, "name": doc["name"], "isExample": known.is_example }))
}

fn api_canvas_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    known.canvas_remove(&mut store, &text_param(param, "id")?)?;
    Ok(json!({}))
}

fn api_action_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    Ok(json!({ "actionList": known.action_list(&store)?, "progress": crate::scan::scan_progress_get(&store, &known.id) }))
}

fn api_action_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "id")?)?;
    let mut out = known.scan_run(&mut store, &text_param(param, "action")?, param_of(param, "param"))?;
    if truthy(out.get("canvas")) {
        let canvas = out["canvas"].clone();
        let mut said = serde_json::Map::new();
        for key in ["id", "name", "time", "origin", "action"] {
            said.insert(key.into(), canvas.get(key).cloned().unwrap_or(Value::Null));
        }
        out["canvas"] = Value::Object(said);
    }
    Ok(out)
}

fn api_action_progress(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    Ok(json!({ "progress": crate::scan::scan_progress_get(&store, &text_param(param, "id")?) }))
}

fn api_canvas_table_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let canvas_id = text_param(param, "id")?;
    known.canvas_table_add(&mut store, &canvas_id, &list_param(param, "tableList")?)?;
    full(&store, &known, &canvas_id, None, None, None)
}

fn api_canvas_refresh(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let known = Known::open(&store, &text_param(param, "database")?)?;
    let canvas_id = text_param(param, "id")?;
    known.canvas_refresh(&mut store, &canvas_id)?;
    full(&store, &known, &canvas_id, None, None, None)
}
