//! A resource given another name (`dmt/core/resource_rename.py`, doc/dmt_impl_project.md#renaming): one way for
//! every kind, by its path. A name is for people: the id of a resource and its path never change, so nothing
//! naming it has to follow. The kinds of the core are renamed here (a connection, a database, a pool, a scope of
//! any holder, an item of a plugin of the framework: kind.rs); those of a tool by the tool (hook.rs, rename_add), a
//! thing of a plugin of the mechanism by the tool holding it.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{py_str, text_of};

use crate::api::{ApiContext, ApiEntry, Registry, need, param_of, pass_on, text_param};
use crate::project::project_of;
use crate::resource::Store;

/// where the plugins of a host stand: {root}/plugin (the host of Migration check input)
const PLUGIN_ROOT_LIST: [&str; 2] = ["/check-input/plugin", "/check/plugin"];

pub fn api_register(registry: &mut Registry) {
    registry.add(ApiEntry {
        name: "resource/rename",
        description: "a resource given another name, by its path: a connection, a database, a pool, a canvas, a plan, an execution, a verification. Its id and its path stay",
        is_project: true,
        param_list: const { &[need("path"), need("name")] },
        is_open: false,
        call: api_resource_rename,
    });
}

fn api_resource_rename(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let path = text_param(param, "path")?;
    let name = param_of(param, "name").filter(|one| dmt_base::value::truthy(Some(one))).map(|one| if one.is_string() { text_of(one) } else { py_str(one) }).unwrap_or_default().trim().to_string();
    if name.is_empty() {
        return Err(invalid("a name is not empty"));
    }
    let part: Vec<String> = path.split('/').filter(|one| !one.is_empty()).map(str::to_string).collect();
    let said = format!("/{}", part.join("/"));
    // an item of a plugin of the framework: the name of its record (kind.rs)
    if crate::kind::kind_path_parse(&said).is_some() {
        crate::kind::kind_rename(&project_of(ctx.project_root.as_deref())?, &said, &name)?;
        return Ok(json!({ "path": said, "name": name }));
    }
    // a thing of a plugin, or an instance of one: the plugin's to rename, through the tool holding it
    if part.len() > 2 && PLUGIN_ROOT_LIST.iter().any(|root| said == *root || said.starts_with(&format!("{root}/"))) {
        for rename in crate::hook::rename_list() {
            if rename(ctx, &part, &name)? {
                return Ok(json!({ "path": said, "name": name }));
            }
        }
        return Err(pass_on("a thing of a plugin of a tool this build does not hold renamed"));
    }
    let named: Map<String, Value> = [("name".to_string(), json!(name))].into_iter().collect();
    let store_of = || Store::open(project_of(ctx.project_root.as_deref())?);
    match part.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
        ["connection", id] => drop(store_of()?.connection_update(id, &named)?),
        ["database", id] => drop(store_of()?.database_update(id, &named)?),
        ["pool", id] => drop(store_of()?.pool_update(id, &named)?),
        ["database", holder, "scope", scope] | ["mig-plan", holder, "scope", scope] | ["check", "plan", holder, "scope", scope] => {
            crate::scope::scope_update(&mut store_of()?, holder, scope, Some(&json!(name)), None, None)?;
        }
        _ => {
            let mut is_done = false;
            for rename in crate::hook::rename_list() {
                if rename(ctx, &part, &name)? {
                    is_done = true;
                    break;
                }
            }
            if !is_done && part.first().map(String::as_str) == Some("api") {
                return Err(invalid("an API system is built in: it keeps its name"));
            }
            if !is_done {
                return Err(invalid(format!("nothing at {path} can be renamed")));
            }
        }
    }
    Ok(json!({ "path": said, "name": name }))
}
