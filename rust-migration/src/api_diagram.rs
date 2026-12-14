//! The apis of the diagrams (`dmt/api/api_mig.py`, doc/dmt_core_diagram.md), by the names and words python gives
//! them.

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{py_str, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::diagram::{
    Diagram, diagram_attach, diagram_create, diagram_import, diagram_import_drop, diagram_import_locate, diagram_import_refresh, diagram_list, diagram_move, diagram_remove, diagram_update,
    source_create, source_list, source_move, source_scan, source_update,
};

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("diagram/list", "the diagrams of the workspace; with path, those attached to that resource", [may("path")], api_diagram_list),
        entry!("diagram/get", "a diagram with its data, and the state of its import checked now", [need("id")], api_diagram_get),
        entry!("diagram/create", "a diagram held by the workspace: { name, format, data, attachList }", [may("name"), may("format"), may("data"), may("attachList"), may("description")], api_diagram_create),
        entry!("diagram/update", "the name, the description, or the data of a held diagram", [need("id"), may("name"), may("description"), may("data"), may("format")], api_diagram_update),
        entry!("diagram/remove", "a diagram taken out", [need("id")], api_diagram_remove),
        entry!("diagram/move", "a diagram put in another place among the diagrams of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the diagrams it passes), in place: no version of it", [need("id"), may("before"), may("after")], api_diagram_move),
        entry!("diagram/attach", "a diagram attached to a resource it explains (by its path)", [need("id"), need("path")], api_diagram_attach),
        entry!("diagram/detach", "a diagram no longer attached to a resource", [need("id"), need("path")], api_diagram_detach),
        entry!("diagram/source/list", "the places diagrams are imported from, each found or missing", [], api_diagram_source_list),
        entry!("diagram/source/create", "a place diagrams are imported from: a doc page (a folder) or a file, by a path relative to the workspace or absolute", [need("path"), may("name")], api_diagram_source_create),
        entry!("diagram/source/update", "a source relinked to another path, or renamed: every diagram of it follows", [need("id"), may("path"), may("name")], api_diagram_source_update),
        entry!("diagram/source/move", "a place diagrams are imported from put in another place among those of its data folder: right before one (before), right after one (after), or last; its rank changes, in place", [need("id"), may("before"), may("after")], api_diagram_source_move),
        entry!("diagram/source/scan", "what a source offers: the diagram blocks of its documents, its migration objects", [need("id")], api_diagram_source_scan),
        entry!("diagram/import", "diagrams made from what a source offers, one per locator", [need("source"), need("locatorList"), may("attachList")], api_diagram_import),
        entry!("diagram/import/refresh", "an imported diagram takes its source again (a new version when it changed)", [need("id")], api_diagram_import_refresh),
        entry!("diagram/import/locate", "an imported diagram pointed at another place of its source, or of another source", [need("id"), need("locator"), may("source")], api_diagram_import_locate),
        entry!("diagram/import/drop", "an imported diagram kept as held: what it took last is its own", [need("id")], api_diagram_import_drop),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// a text given (null and left out: none)
fn text_given(param: &Value, name: &str) -> Option<String> {
    param_of(param, name).filter(|one| !one.is_null()).map(py_str)
}

fn api_diagram_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(json!({ "diagramList": diagram_list(&store_of(ctx)?, text_given(param, "path").as_deref())? }))
}

fn api_diagram_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    Diagram::open(&store, &text_param(param, "id")?)?.describe(&store, true, true)
}

fn api_diagram_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let format = text_given(param, "format").unwrap_or_else(|| "card-diagram".into());
    diagram_create(&mut store_of(ctx)?, &text_param(param, "name")?, &format, param_of(param, "data"), param_of(param, "attachList"), &text_param(param, "description")?, None)
}

fn api_diagram_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let patch = [("name", param_of(param, "name")), ("description", param_of(param, "description")), ("data", param_of(param, "data")), ("format", param_of(param, "format"))];
    diagram_update(&mut store_of(ctx)?, &text_param(param, "id")?, &patch)
}

fn api_diagram_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    diagram_remove(&mut store_of(ctx)?, &id)?;
    Ok(json!({ "id": id }))
}

fn api_diagram_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_move(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_diagram_attach(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_attach(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "path")?, true)
}

fn api_diagram_detach(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_attach(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "path")?, false)
}

fn api_diagram_source_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "sourceList": source_list(&store_of(ctx)?)? }))
}

fn api_diagram_source_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let path = text_given(param, "path").unwrap_or_default();
    if path.trim().is_empty() {
        return Err(invalid("a source names its path"));
    }
    source_create(&mut store_of(ctx)?, &path, &text_param(param, "name")?)
}

fn api_diagram_source_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    source_update(&mut store_of(ctx)?, &text_param(param, "id")?, text_given(param, "path").as_deref(), text_given(param, "name").as_deref())
}

fn api_diagram_source_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    source_move(&mut store_of(ctx)?, &text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_diagram_source_scan(ctx: &ApiContext, param: &Value) -> Result<Value> {
    source_scan(&store_of(ctx)?, &text_param(param, "id")?)
}

fn api_diagram_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let locator_list = param_of(param, "locatorList").and_then(Value::as_array).cloned().unwrap_or_default();
    let attach = param_of(param, "attachList").filter(|one| truthy(Some(one)));
    Ok(json!({ "diagramList": diagram_import(&mut store_of(ctx)?, &text_param(param, "source")?, &locator_list, attach)? }))
}

fn api_diagram_import_refresh(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_import_refresh(&mut store_of(ctx)?, &text_param(param, "id")?)
}

fn api_diagram_import_locate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_import_locate(&mut store_of(ctx)?, &text_param(param, "id")?, param_of(param, "locator").unwrap_or(&Value::Null), text_given(param, "source").as_deref())
}

fn api_diagram_import_drop(ctx: &ApiContext, param: &Value) -> Result<Value> {
    diagram_import_drop(&mut store_of(ctx)?, &text_param(param, "id")?)
}
