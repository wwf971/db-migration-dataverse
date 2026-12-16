//! A thing of a plugin as an entry of a pack (`dmt/pack/pack_entry.py`, the plugin half): written as its file
//! (plugin/{plugin}/{what}/{id}.yaml), said against a workspace and taken in by the plugin keeping it (plugin.rs:
//! item_take, item_state, item_put). Read from a pack by rust-core (`pack_entry::plugin_entry_read`).

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_base::error::{Result, invalid};
use dmt_base::value::text_of;
use dmt_base::yaml_dump::yaml_dump;
use dmt_core::pack_entry::{Carried, TYPE_PLUGIN};
use dmt_core::project::Project;

use crate::plugin::{HOST_ID, PluginInstance, host_find, instance_of_plugin, item_put, item_state, item_take};

const PLUGIN_FOLDER: &str = "plugin";

/// (plugin, what) of a kind {plugin}.{what}
pub fn plugin_kind_split(kind: &str) -> Result<(String, String)> {
    match kind.rsplit_once('.') {
        Some((plugin, what)) if !plugin.is_empty() && !what.is_empty() => Ok((plugin.to_string(), what.to_string())),
        _ => Err(invalid(format!("a thing of a plugin is of the kind {{plugin}}.{{what}}, not '{kind}'"))),
    }
}

pub fn plugin_file_name(kind: &str, rid: &str) -> Result<String> {
    let (plugin, what) = plugin_kind_split(kind)?;
    Ok(format!("{PLUGIN_FOLDER}/{plugin}/{what}/{rid}.yaml"))
}

/// A thing of a plugin of the tool as the text of its file, under the name given: (file, name, bytes)
pub fn plugin_file_build(project: &Project, kind: &str, rid: &str, name: &str) -> Result<(String, String, Vec<u8>)> {
    let (plugin, what) = plugin_kind_split(kind)?;
    let mut data = item_take(&instance_of_plugin(project, HOST_ID, &plugin)?, &what, rid)?;
    if !name.trim().is_empty() {
        data["name"] = json!(name.trim());
    }
    let shown = data.get("name").filter(|one| dmt_base::value::truthy(Some(one))).map(text_of).unwrap_or_else(|| rid.to_string());
    Ok((plugin_file_name(kind, rid)?, shown, yaml_dump(&data).into_bytes()))
}

/// the instance of a plugin the tools hold (of several, the one holding plugins), or why they hold none
fn plugin_instance(project: &Project, plugin: &str, tools: Option<&[String]>) -> std::result::Result<PluginInstance, String> {
    let Some(host) = tools.unwrap_or(&[]).iter().find(|one| host_find(one).is_some()) else {
        return Err("this tool holds no plugin".into());
    };
    let instance = instance_of_plugin(project, host, plugin).map_err(|error| error.message.clone())?;
    if instance.plugin().is_none() {
        return Err(format!("the plugin {plugin} is not of this build"));
    }
    Ok(instance)
}

fn said_text(entry: &Carried, key: &str) -> String {
    text_of(&entry.said[key])
}

/// what a thing of a plugin of a pack is to a workspace: { state: new | same | differs, nameHere?, why? }
pub fn plugin_entry_state(project: &Project, entry: &Carried, tools: Option<&[String]>) -> Value {
    let instance = match plugin_instance(project, &said_text(entry, "plugin"), tools) {
        Ok(found) => found,
        Err(why) => return json!({ "state": "new", "why": why }),
    };
    match item_state(&instance, &said_text(entry, "what"), &entry.said["data"]) {
        Ok(said) => said,
        Err(error) => json!({ "state": "new", "why": error.message }),
    }
}

/// The things of plugins of a pack taken into the instances of the tool; what each names of the base resources
/// taken in under another key (key_after) names them by that key
pub fn plugin_entry_import(
    project: &Project,
    entry_list: &[Carried],
    tools: Option<&[String]>,
    on_conflict: &str,
    name_by: &HashMap<String, String>,
    key_after: &[(String, String)],
    note_list: &mut Vec<String>,
) -> Vec<Value> {
    let mut out = Vec::new();
    for entry in entry_list.iter().filter(|one| one.entry_type() == TYPE_PLUGIN) {
        let given = name_by.get(&entry.id()).cloned().unwrap_or_default();
        let name = if given.is_empty() { entry.name() } else { given.clone() };
        let said = json!({ "entryId": entry.id(), "type": TYPE_PLUGIN, "kind": entry.kind(), "id": entry.key(), "name": name });
        let skipped = |note_list: &mut Vec<String>, why: &str| {
            note_list.push(format!("{name} is not taken: {why}"));
            let mut out = said.clone();
            out["state"] = json!("skipped");
            out
        };
        let instance = match plugin_instance(project, &said_text(entry, "plugin"), tools) {
            Ok(found) => found,
            Err(why) => {
                out.push(skipped(note_list, &why));
                continue;
            }
        };
        let data = ref_rekey(&entry.said["data"], key_after);
        match item_put(&instance, &said_text(entry, "what"), &data, &given, on_conflict) {
            Ok(made) => {
                let mut one = said.clone();
                for key in ["id", "name", "state", "path"] {
                    one[key] = made[key].clone();
                }
                if let Some(before) = made.get("idBefore").filter(|one| dmt_base::value::truthy(Some(one))) {
                    one["idBefore"] = before.clone();
                }
                out.push(one);
            }
            Err(error) => out.push(skipped(note_list, &error.message)),
        }
    }
    out
}

/// a thing of a plugin with its references ({ type, id, name }) to resources taken in under another key following them
fn ref_rekey(value: &Value, key_after: &[(String, String)]) -> Value {
    if key_after.is_empty() {
        return value.clone();
    }
    match value {
        Value::Object(map) => {
            let is_reference = map.get("type").is_some_and(|one| dmt_base::value::truthy(Some(one))) && map.keys().all(|key| ["type", "id", "name"].contains(&key.as_str()));
            if let (true, Some(Value::String(rid))) = (is_reference, map.get("id")) {
                if let Some((_, after)) = key_after.iter().find(|(before, _)| before == rid) {
                    let mut out = map.clone();
                    out.insert("id".into(), json!(after));
                    return Value::Object(out);
                }
            }
            Value::Object(map.iter().map(|(key, one)| (key.clone(), ref_rekey(one, key_after))).collect::<Map<String, Value>>())
        }
        Value::Array(list) => Value::Array(list.iter().map(|one| ref_rekey(one, key_after)).collect()),
        _ => value.clone(),
    }
}
