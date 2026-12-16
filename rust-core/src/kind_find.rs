//! References, and what is found by type (doc/dmt_core_resource.md#references, #slots-and-what-is-found-by-type;
//! python's `dmt/kind/kind_find.py`, answer for answer).
//!
//! ```text
//! ref_state(store, ref)           a reference held against what is there: { state: found | changed | gone | unreached,
//!                                 why?, name? }. Never an error: said in words
//! origin_state(store, resource, record)   whether what an item says it came from is still there: { isOriginThere, why? }
//! item_find(store, type)          every item of the workspace that is of the type asked for, or serves for it,
//!                                 whoever holds it: [{ ref, time, origin, serves, summary?, versionList? }], the newest first
//! input_resolve(store, ref, type) an item handed over where a type is asked for: { ref, data, record }
//! copy_type_of(store, kind, ref)  the type an item is copied into a kind as: the narrowest it loads that holds
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{text_at, text_of, truthy};

use crate::kind_declare::kind_set;
use crate::kind_resource::{Resource, code_of, item_ref_of, resource_open};
use crate::resource::Store;

pub const STATE_FOUND: &str = "found";
pub const STATE_CHANGED: &str = "changed";
pub const STATE_GONE: &str = "gone";
pub const STATE_UNREACHED: &str = "unreached";

fn resource_name(said: &Value) -> String {
    let resource = said.get("resource").filter(|one| one.is_object()).unwrap_or(said);
    [text_at(resource, "name"), text_at(resource, "id")].into_iter().find(|one| !one.is_empty()).unwrap_or("what it names").to_string()
}

fn state(state: &str, list: Vec<(&str, Value)>) -> Value {
    let mut out = Map::new();
    out.insert("state".into(), json!(state));
    for (key, value) in list {
        out.insert(key.into(), value);
    }
    Value::Object(out)
}

pub fn ref_state(store: &Store, said: &Value) -> Value {
    if !said.is_object() {
        return state(STATE_GONE, vec![("why", json!("it names nothing"))]);
    }
    let has_item = said.as_object().is_some_and(|map| map.contains_key("item"));
    let resource_ref = if has_item { said.get("resource").cloned().unwrap_or(Value::Null) } else { said.clone() };
    let kind_id = resource_ref.get("kind").map(text_of).unwrap_or_default();
    let Ok(kinds) = kind_set() else { return state(STATE_UNREACHED, vec![("why", json!("the kinds of this program do not read"))]) };
    let Some(kind) = kinds.find(&kind_id) else {
        return state(STATE_UNREACHED, vec![("why", json!(format!("this program has no kind {}", if resource_ref.get("kind").is_none_or(Value::is_null) { "None".to_string() } else { kind_id })))]);
    };
    match code_of(kind) {
        Ok(None) => return state(STATE_UNREACHED, vec![("why", json!(format!("{} has no code in this program", text_at(kind, "label"))))]),
        Err(why) => return state(STATE_UNREACHED, vec![("why", json!(format!("{} does not answer: {why}", text_at(kind, "label"))))]),
        Ok(Some(_)) => {}
    }
    let resource = match resource_open(store, &resource_ref) {
        Ok(one) => one,
        Err(error) if error.code == dmt_base::error::not_found("").code => return state(STATE_GONE, vec![("why", json!(format!("{} is not here any more", resource_name(said))))]),
        Err(error) => return state(STATE_GONE, vec![("why", json!(error.message))]),
    };
    if !has_item {
        return state(STATE_FOUND, vec![("name", json!(resource.name()))]);
    }
    let item_id = said.get("item").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let record = match resource.item_find(store, &item_id) {
        Ok(one) => one,
        Err(error) => return state(STATE_GONE, vec![("why", json!(error.message))]),
    };
    let Some(record) = record else {
        let name = Some(text_at(said, "name")).filter(|name| !name.is_empty()).unwrap_or("the item");
        return state(STATE_GONE, vec![("why", json!(format!("{name} is not in {} any more", resource.name())))]);
    };
    let record_name = text_at(&record, "name").to_string();
    let shown = if record_name.is_empty() { "the item".to_string() } else { record_name.clone() };
    if truthy(said.get("version")) {
        // a version named: there or not, and never written again
        if !resource.item_version_has(store, text_at(&record, "id"), &text_of(&said["version"])) {
            return state(STATE_GONE, vec![("name", json!(record_name)), ("why", json!(format!("the version of {shown} it names is not kept any more")))]);
        }
        return state(STATE_FOUND, vec![("name", json!(record_name))]);
    }
    if truthy(said.get("hash")) && truthy(record.get("hash")) && said["hash"] != record["hash"] {
        return state(STATE_CHANGED, vec![("name", json!(record_name)), ("why", json!(format!("{shown} was written again since")))]);
    }
    state(STATE_FOUND, vec![("name", json!(record_name))])
}

/// whether what an item says it came from is still there: an execution is asked of its own resource; a copy of what
/// it names; a file, a person and what was there before are only said
pub fn origin_state(store: &Store, resource: &dyn Resource, record: &Value) -> Result<Value> {
    let origin = record.get("origin").cloned().unwrap_or_else(|| json!({}));
    match text_at(&origin, "by") {
        "execution" => {
            let found = resource.execution_find(store, &origin.get("execution").map(text_of).unwrap_or_else(|| "None".into()))?;
            Ok(if found.is_some() { json!({ "isOriginThere": true }) } else { json!({ "isOriginThere": false, "why": "the execution that made it was removed" }) })
        }
        "copy" => {
            let said = ref_state(store, origin.get("from").unwrap_or(&Value::Null));
            let mut out = json!({ "isOriginThere": matches!(text_at(&said, "state"), STATE_FOUND | STATE_CHANGED) });
            if truthy(said.get("why")) {
                out["why"] = said["why"].clone();
            }
            Ok(out)
        }
        _ => Ok(json!({ "isOriginThere": true })),
    }
}

pub fn item_find(store: &Store, type_ref: &str) -> Result<Vec<Value>> {
    let kinds = kind_set()?;
    let types = &kinds.types;
    if types.get(type_ref).is_none() {
        return Err(invalid(format!("{type_ref} is not declared here")));
    }
    let mut out: Vec<Value> = Vec::new();
    for kind in kinds.list() {
        let mut serving: Vec<(String, Value)> = Vec::new();
        for hold in kind["holdList"].as_array().into_iter().flatten() {
            let held = text_at(hold, "type").to_string();
            let answer = types.given_where_asked(&held, type_ref);
            if answer["how"] != "no" {
                serving.retain(|(said, _)| *said != held);
                serving.push((held, answer));
            }
        }
        if serving.is_empty() {
            continue;
        }
        let Ok(Some(code)) = code_of(kind) else { continue };
        let Ok(resource_ref_list) = (code.list)(store, kind) else { continue };
        for resource_ref in resource_ref_list {
            // a resource that does not answer hides nothing else
            let _ = (|| -> Result<()> {
                let resource = resource_open(store, &resource_ref)?;
                for (held, answer) in &serving {
                    for record in resource.item_list(store, Some(held))? {
                        let item_id = text_at(&record, "id").to_string();
                        if answer["how"] == "narrowed" && !types.is_of(&resource.item_read(store, &item_id, "")?, type_ref) {
                            continue;
                        }
                        let version_list = resource.item_version_list(store, &item_id);
                        let mut one = Map::new();
                        one.insert("ref".into(), item_ref_of(&resource.reference(), &record, "", ""));
                        one.insert("time".into(), json!(text_at(&record, "time")));
                        one.insert("origin".into(), record.get("origin").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "by": "before" })));
                        let serves: Map<String, Value> = answer.as_object().into_iter().flatten().filter(|(key, _)| ["how", "partList", "isMany", "isAsItIs"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
                        one.insert("serves".into(), Value::Object(serves));
                        if truthy(record.get("summary")) {
                            one.insert("summary".into(), record["summary"].clone());
                        }
                        // an item kept in versions: those a reference may name beside its head
                        if version_list.len() > 1 {
                            one.insert("versionList".into(), Value::Array(version_list));
                        }
                        out.push(Value::Object(one));
                    }
                }
                Ok(())
            })();
        }
    }
    out.sort_by(|a, b| text_at(b, "time").cmp(text_at(a, "time")));
    Ok(out)
}

/// an item handed over where a type is asked for: { ref, data, record }: its data read, brought to the version asked,
/// the part asked for taken out
/// the resource holding what a reference names, and its record; refused in words when it names nothing, or what it
/// names is not there any more. asked: what it is given for, as the refusal says it
pub fn ref_record(store: &Store, said: &Value, asked: &str) -> Result<(Box<dyn Resource>, Value)> {
    if !said.is_object() || !said.get("resource").is_some_and(Value::is_object) || !truthy(said.get("item")) {
        return Err(invalid(format!("what is given for {asked} names an item: {{ resource: {{ kind, id }}, item }}")));
    }
    let resource = match resource_open(store, &said["resource"]) {
        Ok(one) => one,
        Err(error) if error.code == not_found("").code => return Err(not_found(format!("{} is not here any more", resource_name(said)))),
        Err(error) => return Err(error),
    };
    let item_id = text_of(&said["item"]);
    let Some(record) = resource.item_find(store, &item_id)? else {
        let name = Some(text_at(said, "name").to_string()).filter(|name| !name.is_empty()).unwrap_or(item_id);
        return Err(not_found(format!("{name} is not in {} any more: choose another", resource.name())));
    };
    Ok((resource, record))
}

/// the type an item another resource holds is copied into a kind as (item/copy): one the kind loads that it is given
/// where asked (a part of it when the reference names one), the narrowest that holds; refused in words when none
pub fn copy_type_of(store: &Store, kind: &Value, said: &Value) -> Result<String> {
    let kinds = kind_set()?;
    let types = &kinds.types;
    let (_, record) = ref_record(store, said, "a copy")?;
    let record_type = text_at(&record, "type");
    let loadable: Vec<&str> = kind["holdList"].as_array().into_iter().flatten().filter(|hold| truthy(hold.get("isLoadable"))).map(|hold| text_at(hold, "type")).collect();
    let is_part = truthy(said.get("part"));
    let candidate: Vec<&str> = loadable
        .iter()
        .copied()
        .filter(|one| {
            let how = types.given_where_asked(record_type, one)["how"].as_str().unwrap_or("").to_string();
            how != "no" && (is_part || how != "part")
        })
        .collect();
    if candidate.is_empty() {
        let label = types.get(record_type).map(|one| text_at(one, "label").to_string()).filter(|label| !label.is_empty()).unwrap_or_else(|| record_type.to_string()).to_lowercase();
        let shown = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).unwrap_or("it");
        return Err(invalid(format!(
            "{shown} is a {label} ({record_type}): {} keeps copies of {}",
            text_at(kind, "label"),
            if loadable.is_empty() { "nothing".to_string() } else { loadable.join(", ") }
        )));
    }
    let holds = |one: &str| input_resolve(store, said, one).is_ok_and(|taken| types.check(&taken["data"], Some(one)).is_empty());
    // the narrowest that holds: a type narrowed from another says more of the item
    let narrowest = candidate.iter().find(|one| types.get(one).is_some_and(|declared| truthy(declared.get("narrows"))) && holds(one));
    Ok(narrowest.copied().unwrap_or(candidate[0]).to_string())
}

pub fn input_resolve(store: &Store, said: &Value, type_ref: &str) -> Result<Value> {
    let kinds = kind_set()?;
    let types = &kinds.types;
    let (resource, record) = ref_record(store, said, type_ref)?;
    let record_type = text_at(&record, "type");
    let shown = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).unwrap_or("it");
    let answer = types.given_where_asked(record_type, type_ref);
    if answer["how"] == "no" {
        let label = |said_ref: &str| types.get(said_ref).map(|one| text_at(one, "label").to_string()).filter(|label| !label.is_empty()).unwrap_or_else(|| said_ref.to_string()).to_lowercase();
        return Err(invalid(format!("{shown} is no {} ({type_ref}): it is a {} ({record_type})", label(type_ref), label(record_type))));
    }
    let version = said.get("version").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let mut data = resource.item_read(store, text_at(&record, "id"), &version)?;
    let mut part = said.get("part").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if answer["how"] == "part" {
        if part.is_empty() {
            let found = types.part_list(&data, type_ref, Some(record_type));
            if found.len() != 1 {
                return Err(invalid(format!("{shown} holds {} {type_ref}: say which (part)", found.len())));
            }
            part = text_of(&found[0]["at"]);
            data = found[0]["value"].clone();
        } else {
            let found = type_system::place_value_list(&data, &part);
            if found.len() != 1 {
                return Err(not_found(format!("{shown} holds nothing at {part}")));
            }
            data = found[0]["value"].clone();
        }
    } else if (answer["how"] == "upgrade" || answer.get("through").and_then(Value::as_str) == Some("upgrade")) && !truthy(answer.get("isAsItIs")) {
        let Some(base) = types.base_of(type_ref) else { return Err(invalid(format!("{type_ref} narrows a type that is not declared here"))) };
        let base_ref = text_at(base, "ref").to_string();
        let (upgraded, problem_list) = types.upgrade(&data, &base_ref);
        if let Some(first) = problem_list.first() {
            return Err(invalid(format!("{shown} is not read as {base_ref}: {}", text_at(first, "message"))));
        }
        data = upgraded;
    }
    // a narrowed type asked for: what is handed over meets its conditions, whatever way it was reached
    if !types.where_list_of(type_ref).iter().all(|test| type_system::where_holds(&data, test)) {
        let label = types.get(type_ref).map(|one| text_at(one, "label").to_lowercase()).unwrap_or_default();
        return Err(invalid(format!("{shown}{} is no {label}", if part.is_empty() { String::new() } else { format!(" at {part}") })));
    }
    Ok(json!({ "ref": item_ref_of(&resource.reference(), &record, &part, &version), "data": data, "record": record }))
}
