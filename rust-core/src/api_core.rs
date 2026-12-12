//! The apis of the core answered in Rust, under the names, parameters and answers of python's
//! (`dmt/api/api_config.py`, the instance apis of `dmt/api/api_project.py`):
//!
//! ```text
//! config/get, config/update                     config.yaml of the data folder (config.rs)
//! ui-state/get, update, prune, reset, entry/list  ui-state.json (ui_state.rs)
//! instance/state, instance/take                 the windows of a data folder, the lease (app_instance.rs)
//! ```

use serde_json::{Value, json};

use dmt_base::error::Result;

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_list_param, text_param};
use crate::app_instance::area_of_root;
use crate::config::{config_get, config_update};
use crate::ui_state::{entry_list_describe, ui_state_get, ui_state_prune, ui_state_reset, ui_state_update};

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 9] = [
        ApiEntry { name: "config/get", description: "effective application-wide settings from the data folder", is_project: false, param_list: &[], is_open: false, call: api_config_get },
        ApiEntry { name: "config/update", description: "update application settings; restart the app to apply network trust to all sessions", is_project: false, param_list: const { &[need("patch")] }, is_open: false, call: api_config_update },
        ApiEntry {
            name: "ui-state/get",
            description: "the shape the app was left in, of one build target: its valid entries; and every stale entry of the file (with targetIdList, a target not in it is stale too)",
            is_project: false,
            param_list: const { &[need("target"), may("targetIdList")] },
            is_open: false,
            call: api_ui_state_get,
        },
        ApiEntry { name: "ui-state/update", description: "entries of the shape of a build target written (a value null removes one); each must be a valid entry of its type", is_project: false, param_list: const { &[need("target"), need("patch")] }, is_open: false, call: api_ui_state_update },
        ApiEntry { name: "ui-state/prune", description: "every stale entry removed: one the app no longer declares, a value not of its type, and with targetIdList a target not in it", is_project: false, param_list: const { &[may("targetIdList")] }, is_open: false, call: api_ui_state_prune },
        ApiEntry { name: "ui-state/reset", description: "everything remembered of a build target forgotten: it starts as its defaults say", is_project: false, param_list: const { &[need("target")] }, is_open: false, call: api_ui_state_reset },
        ApiEntry { name: "ui-state/entry/list", description: "the valid entries of the shape: their keys, types and defaults", is_project: false, param_list: &[], is_open: false, call: api_ui_state_entry_list },
        ApiEntry {
            name: "instance/state",
            description: "the windows working on the area of the workspace this window shows now (project: the workspaces of the tools, or the workspace of Migration check input): this one (its id, its target), whether it holds the lease of that area (may write), the others showing it. target, name: what this window is, said by it",
            is_project: false,
            param_list: const { &[may("target"), may("name")] },
            is_open: false,
            call: api_instance_state,
        },
        ApiEntry { name: "instance/take", description: "this window takes the lease of the area of the workspace it shows (project): it writes there, and the others showing it are covered until one of them takes it back", is_project: false, param_list: &[], is_open: false, call: api_instance_take },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_config_get(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    config_get(&ctx.home)
}

fn api_config_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    config_update(&ctx.home, param_of(param, "patch").unwrap_or(&Value::Null))
}

fn api_ui_state_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let target_id_list = text_list_param(param, "targetIdList")?;
    ui_state_get(&ctx.home, target_of(param), target_id_list.as_deref())
}

fn api_ui_state_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    ui_state_update(&ctx.home, target_of(param), param_of(param, "patch").unwrap_or(&Value::Null))
}

fn api_ui_state_prune(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let target_id_list = text_list_param(param, "targetIdList")?;
    ui_state_prune(&ctx.home, target_id_list.as_deref())
}

fn api_ui_state_reset(ctx: &ApiContext, param: &Value) -> Result<Value> {
    ui_state_reset(&ctx.home, target_of(param))
}

/// the build target named ('' for anything else: refused as python refuses it, by its form)
fn target_of(param: &Value) -> &str {
    param.get("target").and_then(Value::as_str).unwrap_or("")
}

fn api_ui_state_entry_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "entryList": entry_list_describe() }))
}

fn api_instance_state(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (target, name) = (text_param(param, "target")?, text_param(param, "name")?);
    let Some(instance) = &ctx.instance else {
        // not a backend serving a window (the command line): nothing to share with
        return Ok(json!({ "id": "", "target": target, "isHolder": true, "holder": "", "otherList": [], "isAlone": true }));
    };
    if !target.is_empty() {
        instance.said_set(&target, &name);
    }
    instance.state(area_of_root(&ctx.home, ctx.project_root.as_deref()))
}

fn api_instance_take(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let Some(instance) = &ctx.instance else { return Ok(json!({ "id": "", "isHolder": true, "otherList": [], "isAlone": true })) };
    let area = area_of_root(&ctx.home, ctx.project_root.as_deref());
    instance.take(area)?;
    instance.state(area)
}
