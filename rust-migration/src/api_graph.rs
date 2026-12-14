//! What the migration gives the core (rust-core `hook.rs`) and its graph: `project/graph` (`graph.rs`), the
//! paths of its resources renamed (`dmt/core/resource_rename.py`: a canvas, a migration order, a plan and a
//! table of its own, an execution, a diagram), the message actions of a database (`dmt/core/message.py`: a
//! scan, a migration order planned), and the canvas of a database's option sets made from their list.

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, py_str, text_at, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry};
use dmt_core::connect::reached_here;
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::order::TableOrderStore;
use crate::reading::{KIND_CANVAS, Known, scan_action_list};
use crate::scan::choice_scan_tag;

pub fn api_register(registry: &mut Registry) {
    registry.add(ApiEntry {
        name: "project/graph",
        description: "the resources of the project as a graph: each with its path, what holds it, what it uses",
        is_project: true,
        param_list: &[],
        is_open: false,
        call: api_project_graph,
    });
    dmt_core::hook::rename_add("migration", rename);
    dmt_core::hook::action_bind("database.scan", action_database_scan, Some(ready_database));
    dmt_core::hook::action_bind("database.order", action_database_order, None);
    dmt_core::hook::adopt_set(adopt);
    dmt_core::hook::rebuild_set(rebuild);
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn api_project_graph(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    crate::graph::project_graph(&mut store_of(ctx)?)
}

fn rebuild(store: &mut Store, database_id: &str) -> Result<()> {
    Known::open(store, database_id)?.summary_rebuild(store)
}

fn adopt(store: &mut Store, database_id: &str) -> Result<()> {
    Known::open(store, database_id)?.choice_canvas_adopt(store).map(|_| ())
}

/// a path of the migration's own given another name: Ok(false) when it is not one
fn rename(ctx: &ApiContext, part: &[String], name: &str) -> Result<bool> {
    let part: Vec<&str> = part.iter().map(String::as_str).collect();
    let named = json!({ "name": name });
    match part.as_slice() {
        ["database", database, "canvas", canvas] => {
            let mut store = store_of(ctx)?;
            Known::open(&store, database)?.canvas_update(&mut store, canvas, &[("name", Some(json!(name)))])?;
        }
        ["database", database, "order", order] => {
            let mut store = store_of(ctx)?;
            TableOrderStore::open(&store, database)?.rename(&mut store, order, name)?;
        }
        // a table of a plan's own: the name its latest version says (the versions before keep theirs)
        ["mig-plan", plan, "table", table] => {
            crate::plan_map::plan_table_set(&mut store_of(ctx)?, plan, table, &named)?;
        }
        ["mig-plan", plan] => {
            crate::plan::plan_update(&mut store_of(ctx)?, plan, &named)?;
        }
        ["mig-exec", exec] => {
            crate::exec::exec_update(&store_of(ctx)?, exec, &named)?;
        }
        ["diagram", diagram] => {
            crate::diagram::diagram_update(&mut store_of(ctx)?, diagram, &[("name", Some(&json!(name)))])?;
        }
        _ => return Ok(false),
    }
    Ok(true)
}

// ---------- the message actions of a database

/// a scan through a connection Rust does not reach is python's
fn ready_database(ctx: &ApiContext, target: &str, _param: &Value) -> Result<()> {
    let store = store_of(ctx)?;
    let Ok(database) = store.database_get(target.split('/').nth(2).unwrap_or("")) else { return Ok(()) };
    let Some(connection) = database.get("connection").filter(|one| truthy(Some(one))).map(py_str) else { return Ok(()) };
    match store.connection_raw(&connection) {
        Ok(raw) => reached_here(&Value::Object(raw)),
        Err(_) => Ok(()),
    }
}

fn field(label: &str, value: Value) -> Value {
    json!({ "label": label, "value": value })
}

fn resource_link(path: String) -> Value {
    json!({ "type": "component", "name": "resource-link", "data": { "path": path } })
}

/// a scan of a database (doc/dmt_impl_schema.md#scans): param { action, param? }. The names of its tables or its
/// option sets, or tables read into the canvas of the scan
fn action_database_scan(ctx: &ApiContext, target: &str, param: &Value) -> Result<Value> {
    let action_list = scan_action_list();
    let said = param.get("action").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
    let Some(action) = action_list.iter().find(|one| text_at(one, "id") == said) else {
        let mut id_list: Vec<String> = action_list.iter().map(|one| text_at(one, "id").to_string()).collect();
        id_list.sort();
        return Err(invalid(format!("a scan is one of {}", dmt_core::plan::table::python_list(&id_list.iter().map(String::as_str).collect::<Vec<_>>()))));
    };
    let database_id = target.split('/').nth(2).unwrap_or("").to_string();
    let mut store = store_of(ctx)?;
    let out = Known::open(&store, &database_id)?.scan_run(&mut store, text_at(action, "id"), param.get("param").filter(|one| !one.is_null()))?;
    let mut item_list = vec![field("Action", action["label"].clone())];
    if truthy(out.get("param")) {
        let chosen = list_at(action, "paramChoiceList").iter().find(|one| one["param"] == out["param"]).map(|one| text_at(one, "label").to_string()).unwrap_or_default();
        item_list.push(field("Parameters", json!(format!("{chosen} ({})", choice_scan_tag(&out["param"])))));
    }
    let count = out.get("count").cloned().unwrap_or(Value::Null);
    if text_at(&out, "kind") == KIND_CANVAS {
        let canvas = &out["canvas"];
        let change = list_at(canvas, "changeList").first().cloned().unwrap_or(Value::Null);
        item_list.push(field("Tables read", count.clone()));
        item_list.push(field("Option sets", json!(list_at(&canvas["schema"], "choiceList").len())));
        item_list.push(field("Canvas", canvas["name"].clone()));
        if truthy(Some(&change)) && change.get("time") == canvas.get("time") {
            item_list.push(field("Changed since the last scan", change.get("count").cloned().unwrap_or(json!(0))));
        }
        let content = vec![json!({ "type": "fields", "itemList": item_list }), resource_link(format!("/database/{database_id}/canvas/{}", text_at(canvas, "id")))];
        return Ok(json!({ "title": format!("{} tables read", py_str(&count)), "content": content }));
    }
    let change = out.get("nameList").and_then(|one| one.get("change")).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    item_list.push(field("Listed", count.clone()));
    let (added, removed) = (list_at(&change, "added"), list_at(&change, "removed"));
    if !added.is_empty() || !removed.is_empty() {
        let first = |list: &[Value]| list.iter().take(20).map(py_str).collect::<Vec<_>>().join(", ");
        item_list.push(field("New since the last list", json!(Some(first(added)).filter(|one| !one.is_empty()).unwrap_or_else(|| "none".into()))));
        item_list.push(field("Gone since the last list", json!(Some(first(removed)).filter(|one| !one.is_empty()).unwrap_or_else(|| "none".into()))));
    }
    let mut content = vec![json!({ "type": "fields", "itemList": item_list })];
    if truthy(out.get("canvas")) {
        content.push(resource_link(format!("/database/{database_id}/canvas/{}", text_at(&out["canvas"], "id"))));
    }
    Ok(json!({ "title": format!("{} listed", py_str(&count)), "content": content }))
}

/// the migration order of the tables of a database (doc/dmt_core_database.md#the-migration-order-of-tables):
/// param { canvas?, version?, scope?, name? }, computed from what was read
fn action_database_order(ctx: &ApiContext, target: &str, param: &Value) -> Result<Value> {
    let database_id = target.split('/').nth(2).unwrap_or("").to_string();
    let mut store = store_of(ctx)?;
    let said = |key: &str| param.get(key).filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
    let orders = TableOrderStore::open(&store, &database_id)?;
    let one = orders.run(&mut store, &said("canvas"), &said("version"), param.get("scope").filter(|one| !one.is_null()), &said("name"))?;
    let count = one["result"]["count"].clone();
    let number = |key: &str| count.get(key).and_then(Value::as_i64).unwrap_or(0);
    let source = &one["from"];
    let scope = one.get("scope").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let scope_said = [text_at(&scope, "text"), text_at(&scope, "name")].into_iter().find(|one| !one.is_empty()).unwrap_or("every table read").to_string();
    let item_list = vec![
        field("Computed from", if text_at(source, "kind") == "canvas" { source.get("name").cloned().unwrap_or(Value::Null) } else { json!("the active reading") }),
        field("Scope", json!(scope_said)),
        field("Tables", count["table"].clone()),
        field("Levels", count["level"].clone()),
        field("Cycles", if number("cycle") > 0 { json!(format!("{} ({} tables)", py_str(&count["cycle"]), py_str(&count["cycleTable"]))) } else { json!("none") }),
        field("Tables looking themselves up", count["self"].clone()),
        field("Lookups deferred", count["deferred"].clone()),
    ];
    let mut content = vec![json!({ "type": "fields", "itemList": item_list })];
    for text in list_at(&one, "warningList") {
        content.push(json!({ "type": "text", "text": text, "tone": "warning" }));
    }
    content.push(resource_link(format!("/database/{database_id}/order/{}", text_at(&one, "id"))));
    let said_count = |number: i64, word: &str| format!("{number} {word}{}", if number == 1 { "" } else { "s" });
    let mut title = format!("{} in {}", said_count(number("table"), "table"), said_count(number("level"), "level"));
    if number("cycle") > 0 {
        title += &format!(", {}", said_count(number("cycle"), "cycle"));
    }
    Ok(json!({ "status": "ok", "title": title, "content": content }))
}
