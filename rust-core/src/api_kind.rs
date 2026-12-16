//! The one api every kind of resource answers (doc/dmt_core_resource.md#one-api; python's `dmt/api/api_kind.py`, under
//! its names, parameters and answers):
//!
//! ```text
//! kind/list, resource/list
//! item/list, item/get, item/read, item/find, item/load, item/copy, item/file, item/remove, item/rename
//! action/list, action/run, execution/list, execution/get, execution/remove
//! export/list, export/run, export/record/list
//! ```
//!
//! What a plugin's code does is asked of its host (kind_host.rs): this program resolves what it takes and hands it over.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{text_at, text_of, truthy};

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use crate::kind_declare::kind_set;
use crate::kind_find::{item_find, origin_state, ref_state};
use crate::kind_resource::{Resource, code_of, item_ref_of, kind_is_hosted, resource_list, resource_open};
use crate::project::project_of;
use crate::resource::Store;

pub fn api_register(registry: &mut Registry) {
    crate::kind_resource::core_implement();
    let list: [ApiEntry; 19] = [
        ApiEntry {
            name: "kind/list",
            description: "the kinds of resource this program has, each as declared: the items it holds, its actions, its slots, its special exports, whether it has code here",
            is_project: false,
            param_list: &[],
            is_open: false,
            call: api_kind_list,
        },
        ApiEntry { name: "resource/list", description: "the resources there are, of a kind or of every kind: [{ kind, id, name }]", is_project: true, param_list: const { &[may("kind")] }, is_open: false, call: api_resource_list },
        ApiEntry {
            name: "item/list",
            description: "the items a resource holds, of a type or of every type, each with its record and whether what it came from is still there",
            is_project: true,
            param_list: const { &[need("resource"), may("type")] },
            is_open: false,
            call: api_item_list,
        },
        ApiEntry { name: "item/get", description: "one item of a resource: its record, how it came to be held against what is there", is_project: true, param_list: const { &[need("resource"), need("item")] }, is_open: false, call: api_item_get },
        ApiEntry { name: "item/read", description: "the data of an item, or of a part of it (a place: /schema)", is_project: true, param_list: const { &[need("resource"), need("item"), may("part")] }, is_open: false, call: api_item_read },
        ApiEntry {
            name: "item/find",
            description: "every item of the workspace that is of a type, or serves for it (an older version it reads, a part of a larger item, a narrowed type), whoever holds it",
            is_project: true,
            param_list: const { &[need("type")] },
            is_open: false,
            call: api_item_find,
        },
        ApiEntry { name: "action/list", description: "the actions of a resource, each with what it takes and gives", is_project: true, param_list: const { &[need("resource")] }, is_open: false, call: api_action_list },
        ApiEntry {
            name: "execution/list",
            description: "the executions a resource keeps, the newest first, each with what it took and gave held against what is there",
            is_project: true,
            param_list: const { &[need("resource")] },
            is_open: false,
            call: api_execution_list,
        },
        ApiEntry { name: "execution/get", description: "one execution of a resource", is_project: true, param_list: const { &[need("resource"), need("execution")] }, is_open: false, call: api_execution_get },
        ApiEntry {
            name: "export/list",
            description: "the special exports there are, of every kind or for a type: what each is an export of, what it writes, who writes it",
            is_project: true,
            param_list: const { &[may("type")] },
            is_open: false,
            call: api_export_list,
        },
        ApiEntry {
            name: "export/record/list",
            description: "what a resource wrote as special exports before: the item each was of, its parameters, when, the name of its file",
            is_project: true,
            param_list: const { &[need("resource")] },
            is_open: false,
            call: api_export_record_list,
        },
        ApiEntry {
            name: "item/load",
            description: "an item loaded from a file into a resource: the file of an item (dmt.item-file/1), or its data alone saying its format. Held, saying the file; removed whenever asked",
            is_project: true,
            param_list: const { &[need("resource"), may("file"), may("text"), may("name"), may("type")] },
            is_open: false,
            call: api_item_load,
        },
        ApiEntry {
            name: "item/copy",
            description: "an item another resource holds copied into a resource (localized): held there, saying what it was copied from, and kept when that is removed; a resource keeps a copy of what it loads from a file. item: its reference (a part, a version); type: what it is held as, when it serves for more than one; name: else its own",
            is_project: true,
            param_list: const { &[need("resource"), need("item"), may("type"), may("name")] },
            is_open: false,
            call: api_item_copy,
        },
        ApiEntry {
            name: "item/file",
            description: "an item written as a file, to be loaded again as the same item: its record and its data (dmt.item-file/1). to: where it is written; without it, answered as text",
            is_project: true,
            param_list: const { &[need("resource"), need("item"), may("to")] },
            is_open: false,
            call: api_item_file,
        },
        ApiEntry {
            name: "item/remove",
            description: "an item removed from a resource: what was loaded from a file, what an action gave and is no longer wanted. What was made from it stays, saying it is gone",
            is_project: true,
            param_list: const { &[need("resource"), need("item")] },
            is_open: false,
            call: api_item_remove,
        },
        ApiEntry { name: "item/rename", description: "the name of an item of a resource", is_project: true, param_list: const { &[need("resource"), need("item"), need("name")] }, is_open: false, call: api_item_rename },
        ApiEntry {
            name: "action/run",
            description: "an action of a resource run: input { name: reference of an item }, param its parameters. Answers its execution; an action not recorded answers { answer }",
            is_project: true,
            param_list: const { &[need("resource"), need("action"), may("param"), may("input")] },
            is_open: false,
            call: api_action_run,
        },
        ApiEntry {
            name: "execution/remove",
            description: "an execution removed: the items it gave stay, and say their origin is gone",
            is_project: true,
            param_list: const { &[need("resource"), need("execution")] },
            is_open: false,
            call: api_execution_remove,
        },
        ApiEntry {
            name: "export/run",
            description: "a special export written: of an item (its reference), by the resource whose kind declares it; input: what else it is told as items ({ name: reference }: a scope to narrow by). to: the file it is written into; without it, answered as base64. Never held: a record of it is kept",
            is_project: true,
            param_list: const { &[need("resource"), need("export"), need("item"), may("param"), may("input"), may("to")] },
            is_open: false,
            call: api_export_run,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn kind_said(kind: &Value) -> Result<Value> {
    let kinds = kind_set()?;
    let (has_code, why) = match code_of(kind) {
        Ok(Some(_)) => (true, String::new()),
        Ok(None) => (false, "it has no code in python".to_string()),
        Err(why) => (false, format!("its code does not load: {why}")),
    };
    let mut out = kinds.describe(kind).as_object().cloned().unwrap_or_default();
    let mut language_list: Vec<String> = kind["implement"].as_object().into_iter().flatten().map(|(language, _)| language.clone()).collect();
    language_list.sort();
    if language_list.is_empty() && has_code {
        language_list.push("python".into());
    }
    out.insert("languageList".into(), json!(language_list));
    out.insert("isRunnable".into(), json!(has_code));
    if kind_is_hosted(kind) {
        out.insert("isHosted".into(), json!(true));
    }
    if !why.is_empty() {
        out.insert("why".into(), json!(why));
    }
    Ok(Value::Object(out))
}

fn api_kind_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let kinds = kind_set()?;
    let kind_list = kinds.list().into_iter().map(kind_said).collect::<Result<Vec<_>>>()?;
    Ok(json!({ "kindList": kind_list, "problemList": kinds.problems() }))
}

fn api_resource_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let kind = text_param(param, "kind")?;
    let store = store_of(ctx)?;
    Ok(json!({ "resourceList": resource_list(&store, Some(kind.as_str()).filter(|one| !one.is_empty()))? }))
}

/// an item as it is said: its record, its reference, whether what it came from is still there
fn item_said(store: &Store, resource: &dyn Resource, record: &Value) -> Result<Value> {
    let mut out = record.as_object().cloned().unwrap_or_default();
    out.insert("ref".into(), item_ref_of(&resource.reference(), record, "", ""));
    for (key, value) in origin_state(store, resource, record)?.as_object().into_iter().flatten() {
        out.insert(key.clone(), value.clone());
    }
    Ok(Value::Object(out))
}

fn opened(ctx: &ApiContext, param: &Value) -> Result<(Store, Box<dyn Resource>)> {
    let store = store_of(ctx)?;
    let resource = resource_open(&store, param_of(param, "resource").unwrap_or(&Value::Null))?;
    Ok((store, resource))
}

fn item_get(store: &Store, resource: &dyn Resource, item_id: &str) -> Result<Value> {
    resource.item_find(store, item_id)?.ok_or_else(|| not_found(format!("{} holds no item {item_id}", resource.name())))
}

fn api_item_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let type_ref = text_param(param, "type")?;
    let mut item_list = Vec::new();
    for record in resource.item_list(&store, Some(type_ref.as_str()).filter(|one| !one.is_empty()))? {
        item_list.push(item_said(&store, resource.as_ref(), &record)?);
    }
    Ok(json!({ "resource": resource.reference(), "itemList": item_list }))
}

fn api_item_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let record = item_get(&store, resource.as_ref(), &text_param(param, "item")?)?;
    Ok(json!({ "resource": resource.reference(), "item": item_said(&store, resource.as_ref(), &record)? }))
}

fn api_item_read(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let item_id = text_param(param, "item")?;
    let record = item_get(&store, resource.as_ref(), &item_id)?;
    let mut data = resource.item_read(&store, &item_id, "")?;
    let part = text_param(param, "part")?;
    if !part.is_empty() {
        let found = type_system::place_value_list(&data, &part);
        if found.len() != 1 {
            let name = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).unwrap_or(&item_id);
            return Err(not_found(format!("{name} holds nothing at {part}")));
        }
        data = found[0]["value"].clone();
    }
    Ok(json!({ "ref": item_ref_of(&resource.reference(), &record, &part, ""), "data": data }))
}

fn api_item_find(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let type_ref = text_param(param, "type")?;
    let store = store_of(ctx)?;
    Ok(json!({ "type": type_ref, "itemList": item_find(&store, &type_ref)? }))
}

fn api_action_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (_store, resource) = opened(ctx, param)?;
    let kinds = kind_set()?;
    let kind = kinds.get(&text_of(&resource.reference()["kind"]))?;
    Ok(json!({ "resource": resource.reference(), "actionList": kind["actionList"] }))
}

/// an execution as it is read: its state now, and each thing it took and gave held against what is there
fn execution_said(store: &Store, record: &Value) -> Value {
    let held = |one: &Value| -> Value {
        let found = ref_state(store, one.get("ref").unwrap_or(&Value::Null));
        let mut out = one.as_object().cloned().unwrap_or_default();
        out.insert("state".into(), found["state"].clone());
        if truthy(found.get("why")) {
            out.insert("why".into(), found["why"].clone());
        }
        if truthy(found.get("name")) {
            out.insert("nameNow".into(), found["name"].clone());
        }
        Value::Object(out)
    };
    let state_list = record["stateList"].as_array().cloned().unwrap_or_default();
    let now = state_list.last().cloned().unwrap_or_else(|| json!({ "state": "interrupted", "time": "" }));
    let mut out: Map<String, Value> = record.as_object().cloned().unwrap_or_default();
    for key in ["state", "error"] {
        if let Some(value) = now.get(key) {
            out.insert(key.into(), value.clone());
        }
    }
    out.insert("time".into(), state_list.first().and_then(|first| first.get("time")).cloned().unwrap_or(Value::Null));
    out.insert("inputList".into(), Value::Array(record["inputList"].as_array().into_iter().flatten().map(held).collect()));
    out.insert("outputList".into(), Value::Array(record["outputList"].as_array().into_iter().flatten().map(held).collect()));
    Value::Object(out)
}

fn api_execution_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let list: Vec<Value> = resource.execution_list(&store)?.iter().map(|record| execution_said(&store, record)).collect();
    Ok(json!({ "resource": resource.reference(), "executionList": list }))
}

fn api_execution_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let execution_id = text_param(param, "execution")?;
    let Some(record) = resource.execution_find(&store, &execution_id)? else {
        return Err(not_found(format!("{} keeps no execution {execution_id}", resource.name())));
    };
    Ok(json!({ "resource": resource.reference(), "execution": execution_said(&store, &record) }))
}

fn api_export_list(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    let type_ref = text_param(param, "type")?;
    let kinds = kind_set()?;
    let mut out = Vec::new();
    for kind in kinds.list() {
        for export in kind["exportList"].as_array().into_iter().flatten() {
            if type_ref.is_empty() || kinds.types.given_where_asked(&type_ref, text_at(export, "of"))["how"] != "no" {
                let mut one = export.as_object().cloned().unwrap_or_default();
                one.insert("kind".into(), kind["id"].clone());
                one.insert("kindLabel".into(), kind["label"].clone());
                one.insert("isRunnable".into(), json!(matches!(code_of(kind), Ok(Some(_)))));
                out.push(Value::Object(one));
            }
        }
    }
    Ok(json!({ "exportList": out }))
}

fn api_export_record_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let mut list = Vec::new();
    for record in resource.export_record_list(&store)? {
        let found = ref_state(&store, record.get("item").unwrap_or(&Value::Null));
        let mut one = record.as_object().cloned().unwrap_or_default();
        one.insert("state".into(), found["state"].clone());
        if truthy(found.get("why")) {
            one.insert("why".into(), found["why"].clone());
        }
        list.push(Value::Object(one));
    }
    Ok(json!({ "resource": resource.reference(), "recordList": list }))
}

// ---------- what changes what a resource holds

pub const ITEM_FILE_FORMAT: &str = "dmt.item-file/1";

/// python's os.path.splitext(name)[0]: the name without its extension (dots leading it are not one)
fn name_stem(name: &str) -> &str {
    let lead = name.len() - name.trim_start_matches('.').len();
    match name[lead..].rfind('.') {
        Some(at) => &name[..lead + at],
        None => name,
    }
}

/// a file read as data: its value, and what is said of the file ({ name, hash, time })
fn file_read(file: &str, text: Option<&str>, name: &str) -> Result<(Value, Value)> {
    let (raw, name) = if !file.is_empty() {
        let path = crate::fileio::path_absolute(file);
        if !path.is_file() {
            return Err(not_found(format!("no file {file}")));
        }
        let raw = std::fs::read(&path)?;
        let name = if name.is_empty() { path.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default() } else { name.to_string() };
        (raw, name)
    } else if let Some(text) = text {
        (text.as_bytes().to_vec(), name.to_string())
    } else {
        return Err(invalid("a file is named by its path (file), or given as its text (text, with name)"));
    };
    let read = || -> std::result::Result<Value, String> {
        let said = std::str::from_utf8(&raw).map_err(|error| error.to_string())?;
        if said.trim_start().starts_with('{') {
            serde_json::from_str(said).map_err(|error| error.to_string())
        } else {
            crate::yaml_text::yaml_text_read(said).map_err(|error| error.message)
        }
    };
    let value = read().map_err(|error| invalid(format!("{} does not read: {error}", if name.is_empty() { "the file" } else { name.as_str() })))?;
    let said = json!({ "name": if name.is_empty() { "a file".to_string() } else { name }, "hash": dmt_pack::sha256_hex(&raw), "time": crate::ids::time_now() });
    Ok((value, said))
}

fn api_item_load(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let file = text_param(param, "file")?;
    let text = match param_of(param, "text") {
        None => None,
        Some(Value::String(text)) => Some(text.clone()),
        Some(_) => return Err(invalid("text is a text")),
    };
    let (mut value, mut said) = file_read(&file, text.as_deref(), &text_param(param, "name")?)?;
    let mut type_ref = text_param(param, "type")?;
    let mut item_name = String::new();
    if value.is_object() && value.get("format").and_then(Value::as_str) == Some(ITEM_FILE_FORMAT) {
        let item = value.get("item").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        if type_ref.is_empty() {
            type_ref = item.get("type").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        }
        item_name = item.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if let Some(held_by) = value.get("heldBy").filter(|one| one.is_object()) {
            // who held it when the file was written, as the file says: said, never followed
            let mut out = Map::new();
            for key in ["kind", "id", "name"] {
                if let Some(one) = held_by.get(key).filter(|one| truthy(Some(one))) {
                    out.insert(key.into(), one.clone());
                }
            }
            said["heldBy"] = Value::Object(out);
        }
        value = value.get("data").cloned().unwrap_or(Value::Null);
    }
    let kinds = kind_set()?;
    let kind = kinds.get(&text_of(&resource.reference()["kind"]))?;
    if type_ref.is_empty() {
        // the type the data says, or the one type of the kind it is given where asked
        let said_type = kinds.types.type_of(&value);
        let loadable: Vec<&str> = kind["holdList"].as_array().into_iter().flatten().filter(|hold| truthy(hold.get("isLoadable"))).map(|hold| text_at(hold, "type")).collect();
        let candidate: Vec<&str> = match &said_type {
            Some(said_type) => loadable.iter().copied().filter(|hold| !matches!(kinds.types.given_where_asked(said_type, hold)["how"].as_str(), Some("no" | "part"))).collect(),
            None => Vec::new(),
        };
        if candidate.is_empty() {
            return Err(invalid(format!(
                "{} holds {}: {} loads {}",
                text_at(&said, "name"),
                said_type.as_deref().unwrap_or("data saying no format"),
                text_at(kind, "label"),
                if loadable.is_empty() { "nothing".to_string() } else { loadable.join(", ") }
            )));
        }
        // the narrowest that holds: a type narrowed from another says more of the item
        let narrowest = candidate.iter().find(|one| kinds.types.get(one).is_some_and(|declared| truthy(declared.get("narrows"))) && kinds.types.check(&value, Some(one)).is_empty());
        type_ref = narrowest.copied().unwrap_or(candidate[0]).to_string();
    }
    let name = if item_name.is_empty() { name_stem(text_at(&said, "name")).to_string() } else { item_name };
    let record = crate::kind_resource::item_load(&store, resource.as_ref(), &type_ref, &value, &name, &said)?;
    Ok(json!({ "resource": resource.reference(), "item": item_said(&store, resource.as_ref(), &record)? }))
}

fn api_item_copy(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let item_ref = param_of(param, "item").cloned().unwrap_or(Value::Null);
    let kinds = kind_set()?;
    let kind = kinds.get(&text_of(&resource.reference()["kind"]))?;
    let mut type_ref = text_param(param, "type")?;
    if type_ref.is_empty() {
        type_ref = crate::kind_find::copy_type_of(&store, kind, &item_ref)?;
    }
    let taken = crate::kind_find::input_resolve(&store, &item_ref, &type_ref)?;
    let mut name = text_param(param, "name")?;
    if name.is_empty() {
        name = taken["record"].get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    }
    let record = crate::kind_resource::item_copy(&store, resource.as_ref(), &type_ref, &taken["data"], &name, &taken["ref"])?;
    Ok(json!({ "resource": resource.reference(), "item": item_said(&store, resource.as_ref(), &record)? }))
}

fn api_item_file(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let item_id = text_param(param, "item")?;
    let record = item_get(&store, resource.as_ref(), &item_id)?;
    let mut item = Map::new();
    for key in ["id", "type", "name", "time", "origin"] {
        if let Some(one) = record.get(key).filter(|one| !one.is_null()) {
            item.insert(key.into(), one.clone());
        }
    }
    let value = json!({
        "format": ITEM_FILE_FORMAT, "written": { "time": crate::ids::time_now(), "by": "db-migration-tool" },
        "item": item, "heldBy": resource.reference(), "data": resource.item_read(&store, &item_id, "")?,
    });
    let text = dmt_base::json_text::json_text(&value, None, false);
    let shown = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).map(str::to_string).unwrap_or_else(|| text_of(&record["id"]));
    let file_name = format!("{}.json", shown.replace('/', "-"));
    let to = text_param(param, "to")?;
    if !to.is_empty() {
        let path = crate::fileio::path_absolute(&to);
        crate::fileio::bytes_write_atomic(&path, text.as_bytes())?;
        let base = path.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default();
        return Ok(json!({ "fileName": base, "path": path.to_string_lossy(), "size": text.len() }));
    }
    Ok(json!({ "fileName": file_name, "text": text }))
}

fn api_item_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    Ok(json!({ "removed": resource.item_remove(&store, &text_param(param, "item")?)? }))
}

fn api_item_rename(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let record = resource.item_rename(&store, &text_param(param, "item")?, &text_param(param, "name")?)?;
    Ok(json!({ "item": item_said(&store, resource.as_ref(), &record)? }))
}

fn api_action_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    let answer = crate::kind_resource::action_run(&store, resource.as_ref(), &text_param(param, "action")?, param_of(param, "param"), param_of(param, "input"))?;
    if answer.get("answer").is_some() && answer.get("stateList").is_none() {
        return Ok(answer);
    }
    Ok(json!({ "resource": resource.reference(), "execution": execution_said(&store, &answer) }))
}

fn api_execution_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (store, resource) = opened(ctx, param)?;
    Ok(json!({ "removed": resource.execution_remove(&store, &text_param(param, "execution")?)? }))
}

fn api_export_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    use base64::Engine;
    let (store, resource) = opened(ctx, param)?;
    let item_ref = param_of(param, "item").cloned().unwrap_or(Value::Null);
    let (answer, data) = crate::kind_resource::export_run(&store, resource.as_ref(), &text_param(param, "export")?, &item_ref, param_of(param, "param"), param_of(param, "input"))?;
    let mut out = json!({ "fileName": answer["fileName"], "mediaType": answer["mediaType"], "size": data.len(), "record": answer["record"] });
    if truthy(answer.get("summary")) {
        out["summary"] = answer["summary"].clone();
    }
    let to = text_param(param, "to")?;
    if !to.is_empty() {
        let mut path = crate::fileio::path_absolute(&to);
        if path.is_dir() {
            path = path.join(text_at(&answer, "fileName"));
        }
        crate::fileio::bytes_write_atomic(&path, &data)?;
        out["path"] = json!(path.to_string_lossy());
        return Ok(out);
    }
    out["base64"] = json!(base64::engine::general_purpose::STANDARD.encode(&data));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::name_stem;

    #[test]
    fn a_name_without_its_extension_as_python_says_it() {
        for (name, stem) in [("order.json", "order"), ("a.b.yaml", "a.b"), (".hidden", ".hidden"), ("..a", "..a"), ("..a.b", "..a"), ("plain", "plain"), ("end.", "end"), ("", "")] {
            assert_eq!(name_stem(name), stem, "{name}");
        }
    }
}
