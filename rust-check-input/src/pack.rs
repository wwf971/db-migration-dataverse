//! The resources of Migration check input in a pack (`dmt/check_input/input_pack.py`,
//! doc/chk_impl_input_format.md#a-pack; the container: doc/dmt_impl_pack.md): what a person chose of the
//! input workspace written as one zip, read again, taken into the workspace.
//!
//! ```text
//! {name}.zip
//!   pack.yaml                 { format: dmt.pack/1, name, description, written, entryList, lock? }
//!   lock.yaml                 a locked pack: the hash of every other file
//!   {kind}/{id}.yaml          each resource of the tool as its file in the input workspace
//! ```
//!
//! A pack may carry base resources and things of plugins beside them (input_entry.py, rust-core `pack_entry.rs`):
//! a base resource is written, read, said against the workspace and taken in by rust-core; a thing of a plugin is
//! written, said and taken in by its plugin (plugin_entry.rs). A file holding one thing alone, not in a pack, is read
//! as a pack of one. Passed on: a file of the input workspace whose YAML does not read.

use std::io::{Cursor, Read};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{text_of, truthy};
use dmt_check::format::{FORMAT_PREFIX, KIND_ACTION, KIND_CHOICE_MAP, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, id_check, kind_check, name_shown, reference_list, resource_check, resource_unknown_key_list, version_plan_of};
use dmt_core::api::pass_on;
use dmt_core::ids::{id_new, time_now};
use dmt_core::pack_entry::{Carried, TYPE_PLUGIN, TYPE_RESOURCE, carried_read, pack_of_resource_file, plugin_entry_read, resource_entry_import, resource_entry_state, resource_file_build_in, resource_kind_check};
use dmt_core::pack_yaml::{YAML_CONTAINER, YamlBuilt, file_name_asked};
use dmt_core::resource::Store;
use dmt_pack::write::{EXTENSION, PACK_FORMAT, pack_zip_write};
use dmt_pack::{LOCK_NAME, MANIFEST_NAME};

use crate::plugin_entry::{plugin_entry_import, plugin_entry_state, plugin_file_build, plugin_file_name};
use crate::problem::{Find, problem_count_of, problem_list_of};
use crate::store::{InputStore, ref_name_set, resource_body, resource_text, text_or, yaml_text_read};

pub const CONFLICT_LIST: [&str; 3] = ["copy", "replace", "skip"];
pub const TYPE_INPUT: &str = "input";
const TYPE_LIST: [&str; 3] = ["input", "resource", "plugin"];
/// the tool of the input workspace, as the kinds of resource files say which tools take them
pub const TOOL_ID: &str = "check-input";
const MANIFEST_HEADER: &str = "A pack of db-migration-tool (doc/dmt_impl_pack.md), written by Migration check input (doc/chk_impl_input_format.md):\neach thing a file beside this one. Read by the input tool, or by the Migration check to make its plans of.";
const ENTRY_COUNT_MAX: usize = 20000;
const ENTRY_SIZE_MAX: usize = 32 * 1024 * 1024;
const LEGACY_PREFIX: &str = "dmt.check-input-pack/";

/// python's repr of two values the same: 1 is not 1.0, nor "1", nor True
pub fn repr_same(one: &Value, two: &Value) -> bool {
    match (one, two) {
        (Value::Number(a), Value::Number(b)) => a.is_f64() == b.is_f64() && a.as_f64() == b.as_f64(),
        _ => one == two,
    }
}

pub fn entry_id(entry_type: &str, kind: &str, rid: &str) -> String {
    format!("{entry_type}:{kind}:{rid}")
}

/// a text as python's repr says it (a quote around it)
fn repr_text(text: &str) -> String {
    if text.contains('\'') && !text.contains('"') { format!("\"{text}\"") } else { format!("'{}'", text.replace('\'', "\\'")) }
}

/// (kind, id) of a resource named { kind, id }
pub fn resource_ref_check(reference: &Value) -> Result<(String, String)> {
    if !reference.is_object() {
        return Err(invalid("a resource is named { kind, id }"));
    }
    Ok((kind_check(reference.get("kind"))?, id_check(reference.get("id"), "the id of a resource")?))
}

/// (type, kind, id) of an entry named { type?, kind, id } or "{type}:{kind}:{id}": a resource of the tool (input), a
/// base resource it takes as a file (resource), a thing of a plugin (plugin)
pub fn entry_ref_check(reference: &Value) -> Result<(String, String, String)> {
    let reference = match reference {
        Value::String(text) => {
            let part: Vec<&str> = text.splitn(3, ':').collect();
            if part.len() != 3 {
                return Err(invalid(format!("{} names no entry: an entry is {{type}}:{{kind}}:{{id}}", repr_text(text))));
            }
            json!({ "type": part[0], "kind": part[1], "id": part[2] })
        }
        Value::Object(_) => reference.clone(),
        _ => return Err(invalid("an entry is named { type, kind, id }")),
    };
    let entry_type = { let said = text_or(reference.get("type")); if said.is_empty() { TYPE_INPUT.to_string() } else { said } };
    if !TYPE_LIST.contains(&entry_type.as_str()) {
        return Err(invalid(format!("an entry is one of {}, not {}", TYPE_LIST.join(", "), repr_text(&entry_type))));
    }
    let (kind, rid) = (text_or(reference.get("kind")), text_or(reference.get("id")));
    if entry_type == TYPE_INPUT {
        let kind = kind_check(Some(&json!(kind)))?;
        let rid = id_check(Some(&json!(rid)), "the id of a resource")?;
        return Ok((entry_type, kind, rid));
    }
    if kind.is_empty() || rid.is_empty() || kind.contains(':') || rid.contains('/') || rid.contains('\\') || rid.starts_with('.') {
        return Err(invalid("an entry is named { type, kind, id }"));
    }
    if entry_type == TYPE_RESOURCE {
        resource_kind_check(&kind, Some(&[TOOL_ID.to_string()]), false)?;
    } else if !kind.contains('.') {
        return Err(invalid(format!("a thing of a plugin is of the kind {{plugin}}.{{what}}, not {}", repr_text(&kind))));
    }
    Ok((entry_type, kind, rid))
}

fn shown_or_id(resource: &Value) -> String {
    let shown = name_shown(resource);
    if shown.is_empty() { text_of(&resource["id"]) } else { shown }
}

fn plural(count: usize) -> &'static str {
    if count == 1 { "" } else { "s" }
}

/// what a resource holds, in a few words
pub fn summary_text(resource: &Value) -> String {
    if let Some(problem) = resource.get("problem") {
        return text_of(problem);
    }
    let count_of = |value: &Value| value.as_array().map_or(0, Vec::len);
    match resource.get("kind").and_then(Value::as_str).unwrap_or("") {
        KIND_PLAN => {
            let count = count_of(&resource["actionList"]);
            format!("{count} action{}", plural(count))
        }
        KIND_VERSIONED_PLAN => {
            let count = count_of(&version_plan_of(resource, None)["actionList"]);
            let version = count_of(&resource["versionList"]);
            format!("{count} action{} · {version} version{}", plural(count), plural(version))
        }
        KIND_ACTION => {
            if resource.get("check").and_then(Value::as_str) != Some("row-compare") {
                return "row count".into();
            }
            let compared = resource.get("columnList").and_then(Value::as_array).into_iter().flatten().filter(|rule| rule.get("compare").and_then(Value::as_str) != Some("ignore")).count();
            format!("row comparison · {compared} column{} compared", plural(compared))
        }
        KIND_SCOPE => {
            let count = count_of(&resource["itemList"]);
            format!("{count} {}{}", if resource.get("type").and_then(Value::as_str) == Some("table") { "table" } else { "option set" }, plural(count))
        }
        KIND_CHOICE_MAP => {
            let count = count_of(&resource["optionList"]);
            format!("{count} pair{}", plural(count))
        }
        _ => String::new(),
    }
}

fn sort_key(one: &Value) -> (usize, String, String) {
    (KIND_LIST.iter().position(|kind| *kind == one["kind"].as_str().unwrap_or("")).unwrap_or(0), text_or(one.get("timeCreated")), text_of(&one["id"]))
}

fn store_find(store: &InputStore) -> impl Fn(&str, &str) -> Option<Value> + '_ {
    move |kind: &str, rid: &str| store.find(kind, rid).ok().flatten()
}

/// the resources a pack of these would hold: those chosen, then (is_named_taken) what they name, and what
/// that names; what is named and not here. { resourceList, addedList, missingList }
pub fn pack_select(store: &InputStore, ref_list: &[Value], is_named_taken: bool) -> Result<Value> {
    let chosen: Vec<(String, String)> = ref_list.iter().map(resource_ref_check).collect::<Result<_>>()?;
    let mut seen: Vec<((String, String), Value)> = Vec::new();
    let mut added = Vec::new();
    let mut missing = Vec::new();
    let mut queue: std::collections::VecDeque<(String, String)> = chosen.iter().cloned().collect();
    while let Some((kind, rid)) = queue.pop_front() {
        if seen.iter().any(|(key, _)| *key == (kind.clone(), rid.clone())) {
            continue;
        }
        let resource = if chosen.contains(&(kind.clone(), rid.clone())) { Some(store.get(&kind, &rid)?) } else { store.find(&kind, &rid)? };
        let Some(resource) = resource else { continue };
        seen.push(((kind.clone(), rid.clone()), resource.clone()));
        if !chosen.contains(&(kind.clone(), rid.clone())) {
            added.push(json!({ "kind": kind, "id": rid, "name": shown_or_id(&resource) }));
        }
        if resource.get("problem").is_some() {
            continue;
        }
        for (ref_kind, ref_id, ref_name, place) in reference_list(&resource) {
            if store.find(&ref_kind, &ref_id)?.is_none() {
                missing.push(json!({
                    "kind": ref_kind, "id": ref_id, "name": if ref_name.is_empty() { ref_id.clone() } else { ref_name }, "where": place,
                    "by": { "kind": kind, "id": rid, "name": shown_or_id(&resource) },
                }));
            } else if is_named_taken {
                queue.push_back((ref_kind, ref_id));
            }
        }
    }
    let mut ordered: Vec<Value> = seen.into_iter().map(|(_, one)| one).collect();
    ordered.sort_by_key(sort_key);
    Ok(json!({ "resourceList": ordered, "addedList": added, "missingList": missing }))
}

/// resources written as the bytes of a pack, with its manifest. entry_list: everything it holds in the
/// order the person put it, else the resources
pub fn pack_bytes(resource_list: &[Value], name: &str, description: &str, carried: Vec<(String, Vec<u8>)>, entry_list: Option<Vec<Value>>, is_locked: bool) -> Result<(Vec<u8>, Value)> {
    let listed: Vec<Value> = resource_list
        .iter()
        .map(|one| json!({ "type": TYPE_INPUT, "kind": one["kind"], "id": one["id"], "name": shown_or_id(one), "file": format!("{}/{}.yaml", text_of(&one["kind"]), text_of(&one["id"])) }))
        .collect();
    let mut manifest = json!({
        "format": PACK_FORMAT, "name": name, "description": description,
        "written": { "time": time_now(), "by": "db-migration-tool", "version": dmt_core::TOOL_VERSION },
        "entryList": entry_list.unwrap_or(listed),
    });
    let mut file_list: Vec<(String, Vec<u8>)> =
        resource_list.iter().map(|one| (format!("{}/{}.yaml", text_of(&one["kind"]), text_of(&one["id"])), resource_text(one).into_bytes())).collect();
    file_list.extend(carried);
    let mark = is_locked.then(|| json!({ "time": time_now(), "by": "db-migration-tool", "version": dmt_core::TOOL_VERSION }));
    let data = pack_zip_write(&manifest, &file_list, mark.as_ref(), MANIFEST_HEADER)?;
    if let Some(mark) = mark {
        manifest["lock"] = mark;
    }
    Ok((data, manifest))
}

fn problem_said(store: &InputStore, one: &Value) -> Option<Value> {
    let find = store_find(store);
    let count = problem_count_of(&problem_list_of(one, Some(&find)));
    if count["error"] == 0 && count["warning"] == 0 {
        return None;
    }
    Some(json!({ "kind": one["kind"], "id": one["id"], "name": shown_or_id(one), "error": count["error"], "warning": count["warning"] }))
}

/// (what pack_select says of the resources chosen, the resources, the problems of each counted); refused when one
/// of them is not read, or none is chosen
fn selected_build(store: &InputStore, ref_list: &[Value], is_named_taken: bool) -> Result<(Value, Vec<Value>, Vec<Value>)> {
    let selected = pack_select(store, ref_list, is_named_taken)?;
    let resource_list = selected["resourceList"].as_array().cloned().unwrap_or_default();
    if let Some(unread) = resource_list.iter().find(|one| one.get("problem").is_some()) {
        return Err(invalid(format!("{}: {}. Put it right or leave it out, then write the pack", shown_or_id(unread), text_of(&unread["problem"]))));
    }
    if resource_list.is_empty() {
        return Err(invalid("a pack holds at least one resource: choose what goes into it"));
    }
    let problem_list: Vec<Value> = resource_list.iter().filter_map(|one| problem_said(store, one)).collect();
    Ok((selected, resource_list, problem_list))
}

/// a pack of the resources chosen: { data, manifest, addedList, missingList, problemList }. A resource the
/// format refused is not written (it is no resource); one with problems is, and said
pub fn pack_build(store: &InputStore, ref_list: &[Value], name: &str, description: &str, is_named_taken: bool, is_locked: bool) -> Result<(Vec<u8>, Value)> {
    let (selected, resource_list, problem_list) = selected_build(store, ref_list, is_named_taken)?;
    let (data, manifest) = pack_bytes(&resource_list, name, description, Vec::new(), None, is_locked)?;
    Ok((data, json!({ "manifest": manifest, "addedList": selected["addedList"], "missingList": selected["missingList"], "problemList": problem_list })))
}

/// a resource of the tool as a thing built: its file of the fixed format, the very text a pack carries
fn input_built(resource: &Value, file_name: Option<Value>) -> YamlBuilt {
    YamlBuilt { entry_type: TYPE_INPUT.into(), kind: text_of(&resource["kind"]), id: text_of(&resource["id"]), name: shown_or_id(resource), file_name, data: resource_text(resource).into_bytes() }
}

/// the resources chosen (with what they name), each as a YAML file of its own instead of a pack (pack_yaml.rs):
/// (the things built, { addedList, missingList, problemList })
pub fn yaml_build(store: &InputStore, ref_list: &[Value], is_named_taken: bool) -> Result<(Vec<YamlBuilt>, Value)> {
    let (selected, resource_list, problem_list) = selected_build(store, ref_list, is_named_taken)?;
    Ok((resource_list.iter().map(|one| input_built(one, None)).collect(), json!({ "addedList": selected["addedList"], "missingList": selected["missingList"], "problemList": problem_list })))
}

/// a resource given another name (for a pack, or where it is taken in); a versioned plan: its latest version
/// says it, the versions before keep theirs
fn name_set(resource: &mut Value, name: &str) {
    resource["name"] = json!(name);
    if resource["kind"] == KIND_VERSIONED_PLAN {
        if let Some(last) = resource.get_mut("versionList").and_then(Value::as_array_mut).and_then(|list| list.last_mut()) {
            last["plan"]["name"] = json!(name);
        }
    }
}

/// the entries listed, each built, in their order and once each
struct EntriesBuilt {
    /// every entry as a thing built, with the file it is in a pack (kind/id.yaml, resource/…, plugin/…)
    built_list: Vec<(YamlBuilt, String)>,
    /// the resources of the tool among them, as they are written
    resource_list: Vec<Value>,
    missing_list: Vec<Value>,
    problem_list: Vec<Value>,
}

/// container: the one a base resource is written in, else its kind's own
fn entries_build(store: &InputStore, entry_list: &[Value], container: Option<&str>) -> Result<EntriesBuilt> {
    let mut chosen: Vec<(String, String, String, String, Option<Value>)> = Vec::new();
    for one in entry_list {
        let (entry_type, kind, rid) = entry_ref_check(one)?;
        if chosen.iter().any(|(t, k, r, ..)| *t == entry_type && *k == kind && *r == rid) {
            continue;
        }
        let said = if one.is_object() { text_or(one.get("name")).trim().to_string() } else { String::new() };
        chosen.push((entry_type, kind, rid, said, file_name_asked(one)));
    }
    if chosen.is_empty() {
        return Err(invalid(if container.is_some() { "at least one thing is written: choose what" } else { "a pack holds at least one thing: choose what goes into it" }));
    }
    let mut resource_by: Vec<((String, String), Value)> = Vec::new();
    let mut renamed: Vec<(String, String, String)> = Vec::new();
    for (entry_type, kind, rid, said, _) in &chosen {
        if entry_type != TYPE_INPUT {
            continue;
        }
        let mut resource = store.get(kind, rid)?;
        if let Some(problem) = resource.get("problem") {
            return Err(invalid(format!("{}: {}. Put it right or leave it out, then write the pack", { let shown = name_shown(&resource); if shown.is_empty() { rid.clone() } else { shown } }, text_of(problem))));
        }
        if !said.is_empty() && *said != name_shown(&resource) {
            name_set(&mut resource, said);
            renamed.push((kind.clone(), rid.clone(), said.clone()));
        }
        resource_by.push(((kind.clone(), rid.clone()), resource));
    }
    // a name given for the pack is the name the other resources of the pack name it by
    for (kind, rid, said) in &renamed {
        for (_, other) in resource_by.iter_mut() {
            ref_name_set(other, kind, rid, said);
        }
    }
    let core = if chosen.iter().any(|(entry_type, ..)| entry_type == TYPE_RESOURCE) { Some(Store::open(store.project.clone())?) } else { None };
    let mut built_list: Vec<(YamlBuilt, String)> = Vec::new();
    for (entry_type, kind, rid, said, file_name) in &chosen {
        if entry_type == TYPE_INPUT {
            let resource = &resource_by.iter().find(|(key, _)| *key == (kind.clone(), rid.clone())).expect("a resource read").1;
            built_list.push((input_built(resource, file_name.clone()), format!("{kind}/{rid}.yaml")));
            continue;
        }
        if entry_type == TYPE_PLUGIN {
            let (file, shown, data) = plugin_file_build(&store.project, kind, rid, said)?;
            built_list.push((YamlBuilt { entry_type: entry_type.clone(), kind: kind.clone(), id: rid.clone(), name: shown, file_name: file_name.clone(), data }, file));
            continue;
        }
        let built = resource_file_build_in(core.as_ref().expect("the workspace of the base resources"), kind, rid, said, Some(&[TOOL_ID.to_string()]), false, false, container)?;
        built_list.push((YamlBuilt { entry_type: entry_type.clone(), kind: kind.clone(), id: rid.clone(), name: built.name, file_name: file_name.clone(), data: built.data }, built.file));
    }
    let resource_list: Vec<Value> = built_list
        .iter()
        .filter(|(one, _)| one.entry_type == TYPE_INPUT)
        .map(|(one, _)| resource_by.iter().find(|(key, _)| *key == (one.kind.clone(), one.id.clone())).expect("a resource read").1.clone())
        .collect();
    let mut missing_list = Vec::new();
    let mut problem_list = Vec::new();
    for one in &resource_list {
        for (ref_kind, ref_id, ref_name, place) in reference_list(one) {
            if !resource_by.iter().any(|(key, _)| *key == (ref_kind.clone(), ref_id.clone())) {
                missing_list.push(json!({
                    "kind": ref_kind, "id": ref_id, "name": if ref_name.is_empty() { ref_id.clone() } else { ref_name }, "where": place, "isHere": store.find(&ref_kind, &ref_id)?.is_some(),
                    "by": { "kind": one["kind"], "id": one["id"], "name": shown_or_id(one) },
                }));
            }
        }
        if let Some(said) = problem_said(store, one) {
            problem_list.push(said);
        }
    }
    Ok(EntriesBuilt { built_list, resource_list, missing_list, problem_list })
}

/// A pack of exactly the entries listed, in their order, each under the name given for the pack: a resource of the
/// tool, a base resource (its resource file), a thing of a plugin (its file, as its plugin keeps it)
pub fn pack_build_entries(store: &InputStore, entry_list: &[Value], name: &str, description: &str, is_locked: bool) -> Result<(Vec<u8>, Value)> {
    let built = entries_build(store, entry_list, None)?;
    let listed: Vec<Value> = built.built_list.iter().map(|(one, file)| json!({ "type": one.entry_type, "kind": one.kind, "id": one.id, "name": one.name, "file": file })).collect();
    let carried: Vec<(String, Vec<u8>)> = built.built_list.into_iter().filter(|(one, _)| one.entry_type != TYPE_INPUT).map(|(one, file)| (file, one.data)).collect();
    let (data, manifest) = pack_bytes(&built.resource_list, name, description, carried, Some(listed.clone()), is_locked)?;
    Ok((data, json!({ "manifest": manifest, "entryList": listed, "addedList": [], "missingList": built.missing_list, "problemList": built.problem_list })))
}

/// Exactly the entries listed, each as a YAML file of its own instead of a pack (pack_yaml.rs), under the name given:
/// (the things built, { addedList, missingList, problemList }). A resource of the tool is its file of the fixed
/// format, a base resource its resource file with every item inline, a thing of a plugin its file: what an entry of
/// a pack holds, so each is read again alone (pack_read: a pack of one)
pub fn yaml_build_entries(store: &InputStore, entry_list: &[Value]) -> Result<(Vec<YamlBuilt>, Value)> {
    let built = entries_build(store, entry_list, Some(YAML_CONTAINER))?;
    Ok((built.built_list.into_iter().map(|(one, _)| one).collect(), json!({ "addedList": [], "missingList": built.missing_list, "problemList": built.problem_list })))
}

/// the name a pack is written under when none is given: its own, else its only thing's, else what it is
pub fn pack_file_name(name: &str, listed: &[Value]) -> String {
    let said = if !name.is_empty() {
        name.to_string()
    } else if listed.len() == 1 {
        let only = &listed[0];
        if truthy(only.get("type")) { text_or(only.get("name")) } else { name_shown(only) }
    } else {
        String::new()
    };
    let mut text = String::new();
    let mut is_run = false;
    for one in said.chars() {
        if "<>:\"/\\|?*".contains(one) || (one as u32) < 0x20 {
            if !is_run {
                text.push('-');
            }
            is_run = true;
        } else {
            text.push(one);
            is_run = false;
        }
    }
    let text: String = text.trim_matches([' ', '.', '-']).chars().take(100).collect();
    format!("{}{EXTENSION}", if text.is_empty() { "migration-check-input" } else { &text })
}

// ---------- read

/// the files of a zip ([(path, bytes)], in the order they lie), its folders left out; refused when it is no
/// zip, or names a place outside itself
pub fn zip_file_list(data: &[u8], what: &str) -> Result<Vec<(String, Vec<u8>)>> {
    let mut archive = zip::ZipArchive::new(Cursor::new(data)).map_err(|_| invalid(format!("{what} is no pack: a pack is a zip")))?;
    if archive.len() > ENTRY_COUNT_MAX {
        return Err(invalid(format!("{what} holds more than {ENTRY_COUNT_MAX} entries")));
    }
    let mut out = Vec::new();
    for index in 0..archive.len() {
        let mut file = archive.by_index(index).map_err(|_| invalid(format!("{what} is no pack: a pack is a zip")))?;
        let name = file.name().map_err(|_| invalid(format!("{what} is no pack: a pack is a zip")))?.to_string();
        if name.ends_with('/') {
            continue;
        }
        if name.starts_with('/') || name.split('/').any(|part| part == "..") || name.contains('\\') || name.contains(':') {
            return Err(invalid(format!("{what} names a file outside itself ({name}): it is not read")));
        }
        let mut bytes = Vec::new();
        file.read_to_end(&mut bytes).map_err(|_| invalid(format!("{what} is no pack: a pack is a zip")))?;
        out.push((name, bytes));
    }
    Ok(out)
}

/// whether bytes are a pack: a zip holding pack.yaml
pub fn is_pack(data: &[u8]) -> bool {
    zip::ZipArchive::new(Cursor::new(data)).is_ok_and(|archive| archive.file_names().any(|name| name.is_ok_and(|name| name == MANIFEST_NAME)))
}

/// what pack.yaml says, its format checked: (manifest, isLegacy)
fn format_check(manifest: &Value, what: &str) -> Result<(Value, bool)> {
    if !manifest.is_object() {
        return Err(invalid(format!("{what}: {MANIFEST_NAME} holds no manifest")));
    }
    let said = text_or(manifest.get("format"));
    for prefix in ["dmt.pack/", LEGACY_PREFIX] {
        let Some(rest) = said.strip_prefix(prefix) else { continue };
        let Ok(number) = rest.parse::<i64>() else { break };
        if prefix == "dmt.pack/" && number > 1 {
            return Err(invalid(format!("{what} is written in the format {said}, which this version of the tool does not read yet (it reads up to {PACK_FORMAT}): update the tool")));
        }
        if prefix != "dmt.pack/" && number > 1 {
            return Err(invalid(format!("{what} is written in the format {said}, which this version of the tool does not read")));
        }
        return Ok((manifest.clone(), prefix != "dmt.pack/"));
    }
    Err(invalid(format!("{what}: {MANIFEST_NAME} says the format {}, not {PACK_FORMAT}", if said.is_empty() { "nothing" } else { &said })))
}

fn utf8_sig(bytes: &[u8]) -> Option<String> {
    let bytes = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(bytes);
    String::from_utf8(bytes.to_vec()).ok()
}

/// A pack read: value { fileName, manifest, integrity, isLegacy, isResourceFile?, resourceList, refusedList, noteList,
/// entryOrder } and the entries it carries that are no resource of the tool (carried: a base resource, a thing of a
/// plugin)
pub struct PackRead {
    pub value: Value,
    pub carried: Vec<Carried>,
}

/// A pack read. Refused whole: no zip, no manifest, a manifest of another format or of a later one, an entry naming a
/// place outside the pack. An entry the format refuses is said in refusedList, the others read. A file holding one
/// thing alone (a resource file of the tools, dmt.resource/1; a resource of the input tool; a thing of a plugin: what
/// Export writes as YAML files, and what a version before packs wrote) is read as a pack of one
pub fn pack_read(data: &[u8], file_name: &str) -> Result<PackRead> {
    let what = if file_name.is_empty() { "the file" } else { file_name };
    if !is_pack(data) {
        if let Some(alone) = pack_of_input_file(data, file_name)? {
            return Ok(alone);
        }
        let (value, carried) = pack_of_resource_file(data, file_name)?;
        return Ok(PackRead { value, carried: vec![carried] });
    }
    let file_list = zip_file_list(data, what)?;
    let manifest_bytes = file_list.iter().find(|(name, _)| name == MANIFEST_NAME).map(|(_, bytes)| bytes.clone()).unwrap_or_default();
    let manifest_text = utf8_sig(&manifest_bytes).ok_or_else(|| pass_on("a manifest that does not read as UTF-8"))?;
    let raw = if manifest_text.trim().is_empty() { json!({}) } else { yaml_text_read(&manifest_text)? };
    let raw = if raw.is_null() { json!({}) } else { raw };
    let (manifest, is_legacy) = format_check(&raw, what)?;
    let mut resource_list: Vec<Value> = Vec::new();
    let mut refused_list: Vec<Value> = Vec::new();
    let mut note_list: Vec<String> = Vec::new();
    let mut carried: Vec<Carried> = Vec::new();
    let entry_regex = regex::Regex::new(r"^(?P<kind>[a-z][a-z-]*)/(?P<id>[a-z0-9][a-z0-9-]{0,63})\.yaml$").expect("the form of an entry");
    for (name, entry_data) in &file_list {
        if name == MANIFEST_NAME || name == LOCK_NAME {
            continue;
        }
        let found = entry_regex.captures(name).filter(|found| KIND_LIST.contains(&&found["kind"]));
        let Some(found) = found else {
            // a base resource or a thing of a plugin the pack carries: read as its own file says it
            match carried_read(entry_data, name) {
                None => note_list.push(format!("{name} is nothing a pack holds: left out")),
                Some(Err(refused)) => refused_list.push(refused),
                Some(Ok(one)) => match carried.iter().position(|each| each.id() == one.id()) {
                    Some(at) => carried[at] = one,
                    None => carried.push(one),
                },
            }
            continue;
        };
        let (kind, rid) = (found["kind"].to_string(), found["id"].to_string());
        let read = || -> Result<(Value, Value)> {
            if entry_data.len() > ENTRY_SIZE_MAX {
                return Err(invalid(format!("{name} of the pack is larger than a resource may be")));
            }
            let text = String::from_utf8(entry_data.clone()).map_err(|_| invalid(format!("{name} of the pack is no UTF-8 text")))?;
            let raw_one = if text.trim().is_empty() { json!({}) } else { yaml_text_read(&text)? };
            let raw_one = if raw_one.is_null() { json!({}) } else { raw_one };
            let said = match &raw_one {
                Value::Object(map) => {
                    let mut map = map.clone();
                    map.insert("kind".into(), if truthy(raw_one.get("kind")) { raw_one["kind"].clone() } else { json!(kind) });
                    map.insert("id".into(), if truthy(raw_one.get("id")) { raw_one["id"].clone() } else { json!(rid) });
                    Value::Object(map)
                }
                other => other.clone(),
            };
            let resource = resource_check(&said, &kind)?;
            if resource["id"] != rid.as_str() {
                return Err(invalid(format!("it says the id {}, and stands as {rid}", text_of(&resource["id"]))));
            }
            Ok((resource, raw_one))
        };
        match read() {
            Ok((resource, raw_one)) => {
                let mut said = raw_one.as_object().cloned().unwrap_or_default();
                said.insert("kind".into(), json!(kind));
                let unknown = resource_unknown_key_list(&Value::Object(said));
                if !unknown.is_empty() {
                    note_list.push(format!("{name}: {} {} not of the format this version reads: left out", unknown.join(", "), if unknown.len() == 1 { "is" } else { "are" }));
                }
                resource_list.push(resource);
            }
            Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
            Err(error) => refused_list.push(json!({ "file": name, "kind": kind, "id": rid, "why": error.message })),
        }
    }
    // what the manifest says it holds and the zip lacks
    let file_set: Vec<&String> = file_list.iter().map(|(name, _)| name).collect();
    let said_list: Vec<Value> = [manifest.get("entryList"), manifest.get("resourceList")].into_iter().flatten().filter_map(Value::as_array).flatten().cloned().collect();
    for one in said_list.iter().filter(|one| one.is_object()) {
        let said_file = text_or(one.get("file"));
        if !said_file.is_empty() && !file_set.contains(&&said_file) && !refused_list.iter().any(|refused| refused["file"] == said_file.as_str()) {
            let shown = { let name = text_or(one.get("name")); if name.is_empty() { one.get("id").map(text_of).unwrap_or_else(|| "None".into()) } else { name } };
            let note = format!("the pack says it holds {shown} ({}), and does not", one.get("kind").map(text_of).unwrap_or_else(|| "None".into()));
            if !note_list.contains(&note) {
                note_list.push(note);
            }
        }
    }
    resource_list.sort_by_key(sort_key);
    let mut manifest_said = Map::new();
    for key in ["format", "name", "description", "written", "lock", "copiedFrom", "base"] {
        if let Some(value) = manifest.get(key).filter(|one| !one.is_null()) {
            manifest_said.insert(key.into(), value.clone());
        }
    }
    let integrity = dmt_pack::read::integrity_said(data, what)?;
    let entry_order = entry_order(&manifest, &resource_list, &carried);
    Ok(PackRead {
        value: json!({
            "fileName": file_name, "manifest": manifest_said, "integrity": integrity, "isLegacy": is_legacy, "resourceList": resource_list,
            "refusedList": refused_list, "noteList": note_list, "entryOrder": entry_order,
        }),
        carried,
    })
}

/// A YAML file holding a resource of the input tool alone (it says the fixed format and its kind) or a thing of a
/// plugin alone (it says the format its plugin declares) as a pack of one; None when it is neither. What its format
/// refuses is refused in words: there is no other entry to read
fn pack_of_input_file(data: &[u8], file_name: &str) -> Result<Option<PackRead>> {
    let what = if file_name.is_empty() { "the file" } else { file_name };
    if dmt_core::file_pack::container_of("", Some(data)) != "yaml" || data.len() > ENTRY_SIZE_MAX {
        return Ok(None);
    }
    let Some(raw) = utf8_sig(data).and_then(|text| dmt_base::yaml::yaml_read(&text).ok()) else { return Ok(None) };
    let said = if raw.is_object() { text_or(raw.get("format")) } else { String::new() };
    let refused = |error: dmt_base::error::Error| if dmt_core::project::is_pass(&error) { error } else { invalid(format!("{what} is not read: {}", error.message)) };
    let mut note_list: Vec<String> = Vec::new();
    let (manifest_name, resource_list, carried, entry_order) = if said.starts_with(FORMAT_PREFIX) {
        let resource = resource_check(&raw, "").map_err(refused)?;
        let mut keyed = raw.as_object().cloned().unwrap_or_default();
        keyed.insert("kind".into(), resource["kind"].clone());
        let unknown = resource_unknown_key_list(&Value::Object(keyed));
        if !unknown.is_empty() {
            note_list.push(format!("{what}: {} {} not of the format this version reads: left out", unknown.join(", "), if unknown.len() == 1 { "is" } else { "are" }));
        }
        let id = entry_id(TYPE_INPUT, &text_of(&resource["kind"]), &text_of(&resource["id"]));
        (name_shown(&resource), vec![resource], Vec::new(), id)
    } else {
        let Some((plugin, item_what)) = crate::plugin::plugin_kind_of_format(&said) else { return Ok(None) };
        let read = || -> Result<Carried> {
            let rid = id_check(raw.get("id"), "the id of a thing")?;
            plugin_entry_read(&plugin_file_name(&format!("{plugin}.{item_what}"), &rid)?, plugin, item_what, &rid, &raw)
        };
        let carried = read().map_err(refused)?;
        (carried.name(), Vec::new(), vec![carried.clone()], carried.id())
    };
    note_list.push(format!("{what} is a resource file on its own, not in a pack: read as a pack of one"));
    Ok(Some(PackRead {
        value: json!({
            "fileName": file_name, "manifest": { "format": said, "name": manifest_name, "description": "", "written": {} },
            "integrity": { "isLocked": false, "packHash": dmt_pack::sha256_hex(data) }, "isLegacy": true, "isResourceFile": true, "resourceList": resource_list,
            "refusedList": [], "noteList": note_list, "entryOrder": [entry_order],
        }),
        carried,
    }))
}

/// the ids of everything a pack holds, in the order its manifest lists them; what it does not list after, the
/// resources of the tool first
fn entry_order(manifest: &Value, resource_list: &[Value], carried: &[Carried]) -> Vec<String> {
    let mut held: Vec<String> = resource_list.iter().map(|one| entry_id(TYPE_INPUT, &text_of(&one["kind"]), &text_of(&one["id"]))).collect();
    held.extend(carried.iter().map(Carried::id));
    let mut out: Vec<String> = Vec::new();
    for one in manifest.get("entryList").and_then(Value::as_array).into_iter().flatten().filter(|one| one.is_object()) {
        let entry_type = { let said = text_or(one.get("type")); if said.is_empty() { TYPE_INPUT.to_string() } else { said } };
        let said = entry_id(&entry_type, &text_or(one.get("kind")), &text_or(one.get("id")));
        if held.contains(&said) && !out.contains(&said) {
            out.push(said);
        }
    }
    for one in held {
        if !out.contains(&one) {
            out.push(one);
        }
    }
    out
}

/// resource_find over the resources of a pack
fn pack_find(pack: &PackRead) -> impl Fn(&str, &str) -> Option<Value> + '_ {
    move |kind: &str, rid: &str| pack.value["resourceList"].as_array().into_iter().flatten().find(|one| one["kind"] == kind && one["id"] == rid).cloned()
}

/// what a resource of a pack is to the one of its id here: new, same, differs; of a versioned plan also
/// continues and earlier
pub fn state_against(here: Option<&Value>, one: &Value) -> &'static str {
    let Some(here) = here else { return "new" };
    if here.get("problem").is_some() {
        return "differs";
    }
    if one["kind"] == KIND_VERSIONED_PLAN {
        let relation = crate::version::history_relation(here, one);
        if relation == "continues" || relation == "earlier" {
            return relation;
        }
        if relation == "same" {
            return if resource_body(here) == resource_body(one) { "same" } else { "differs" };
        }
        return "differs";
    }
    if resource_body(here) == resource_body(one) { "same" } else { "differs" }
}

/// What a pack holds, for a person to look at before anything is written: each resource with what it is, its
/// problems, and (store given) what it is to the input workspace; entryList says everything the pack holds in its
/// order, the base resources and the things of plugins it carries too, said against a workspace (core: the one of
/// the tools taking them, tools: their ids). A thing of a plugin is its plugin's to say
pub fn pack_describe(pack: &PackRead, store: Option<&InputStore>, core: Option<&Store>, tools: Option<&[String]>, is_read_only_taken: bool, holder: &str) -> Result<Value> {
    let find = pack_find(pack);
    let find_dyn: Find = Some(&find);
    let mut out = Vec::new();
    let mut by_id: Vec<(String, Value)> = Vec::new();
    let resource_list = pack.value["resourceList"].as_array().cloned().unwrap_or_default();
    for one in &resource_list {
        let count = problem_count_of(&problem_list_of(one, find_dyn));
        let mut said = Map::new();
        said.insert("kind".into(), one["kind"].clone());
        said.insert("id".into(), one["id"].clone());
        said.insert("name".into(), json!(shown_or_id(one)));
        said.insert("summary".into(), json!(summary_text(one)));
        said.insert("error".into(), count["error"].clone());
        said.insert("warning".into(), count["warning"].clone());
        if let Some(store) = store {
            let here = store.find(&text_of(&one["kind"]), &text_of(&one["id"]))?;
            said.insert("state".into(), json!(state_against(here.as_ref(), one)));
            if let Some(here) = &here {
                said.insert("nameHere".into(), json!(shown_or_id(here)));
                if one["kind"] == KIND_VERSIONED_PLAN && here.get("problem").is_none() {
                    said.insert("versionCountHere".into(), json!(here["versionList"].as_array().map_or(0, Vec::len)));
                }
            }
        }
        out.push(Value::Object(said.clone()));
        let mut named: Vec<String> = Vec::new();
        for (ref_kind, ref_id, _, _) in reference_list(one) {
            if find(&ref_kind, &ref_id).is_some() {
                let said = entry_id(TYPE_INPUT, &ref_kind, &ref_id);
                if !named.contains(&said) {
                    named.push(said);
                }
            }
        }
        let id = entry_id(TYPE_INPUT, &text_of(&one["kind"]), &text_of(&one["id"]));
        let mut entry = said;
        entry.insert("id".into(), json!(id));
        entry.insert("type".into(), json!(TYPE_INPUT));
        entry.insert("key".into(), one["id"].clone());
        entry.insert("isUnnamed".into(), json!(name_shown(one).is_empty()));
        entry.insert("namedList".into(), json!(named));
        entry.insert("canReplace".into(), json!(true));
        by_id.push((id, Value::Object(entry)));
    }
    let carried_id_list: Vec<String> = pack.carried.iter().map(Carried::id).collect();
    for one in &pack.carried {
        let kind = one.kind();
        let mut said = json!({
            "id": one.id(), "type": one.entry_type(), "kind": kind, "key": one.key(), "name": one.name(), "file": one.said["file"], "error": 0, "warning": 0, "namedList": [],
            "kindLabel": dmt_core::file_kind::file_kind(&kind).map(|declared| declared.label.to_string()).unwrap_or_else(|| kind.clone()), "summary": "",
        });
        if one.entry_type() == TYPE_PLUGIN {
            said["kindLabel"] = json!(crate::plugin::kind_label(&kind));
            said["plugin"] = one.said["plugin"].clone();
            said["what"] = one.said["what"].clone();
            if let Some(project) = core.map(|core| &core.project).or(store.map(|store| &store.project)) {
                for (key, value) in plugin_entry_state(project, one, tools).as_object().into_iter().flatten() {
                    said[key.as_str()] = value.clone();
                }
                said["canReplace"] = json!(true);
            }
            by_id.push((one.id(), said));
            continue;
        }
        let resource_pack = one.pack.as_ref().expect("a base resource carries its pack");
        if let Some(held) = resource_pack.value.get("heldBy").filter(|one| truthy(Some(one))) {
            said["heldBy"] = json!({ "kind": text_or(held.get("kind")), "key": text_or(held.get("key")), "name": text_or(held.get("name")) });
        }
        let item_list = resource_pack.item_list();
        said["itemCount"] = json!(item_list.len());
        if kind == "scope" {
            // what a scope holds, in numbers: what is asked before it is taken into a database or a plan
            let main = item_list.first().and_then(|item| item.get("data")).cloned().unwrap_or(Value::Null);
            if main.is_object() {
                said["scope"] = json!({
                    "type": main.get("type").cloned().unwrap_or(Value::Null),
                    "itemCount": main.get("itemList").and_then(Value::as_array).map_or(0, Vec::len),
                    "groupCount": main.get("groupList").and_then(Value::as_array).map_or(0, Vec::len),
                });
            }
        }
        if let Some(core) = core {
            for (key, value) in resource_entry_state(core, one, tools, &carried_id_list, is_read_only_taken, holder).as_object().into_iter().flatten() {
                said[key.as_str()] = value.clone();
            }
        }
        by_id.push((one.id(), said));
    }
    let mut missing = Vec::new();
    for one in &resource_list {
        for (ref_kind, ref_id, ref_name, place) in reference_list(one) {
            if find(&ref_kind, &ref_id).is_none() {
                missing.push(json!({
                    "kind": ref_kind, "id": ref_id, "name": if ref_name.is_empty() { ref_id.clone() } else { ref_name }, "where": place, "isHere": match store { Some(store) => store.find(&ref_kind, &ref_id)?.is_some(), None => false },
                    "by": { "kind": one["kind"], "id": one["id"], "name": shown_or_id(one) },
                }));
            }
        }
    }
    let order: Vec<String> = match pack.value.get("entryOrder").and_then(Value::as_array).filter(|list| !list.is_empty()) {
        Some(list) => list.iter().map(text_of).collect(),
        None => by_id.iter().map(|(id, _)| id.clone()).collect(),
    };
    let mut count_by_kind = Map::new();
    for kind in KIND_LIST {
        count_by_kind.insert(kind.into(), json!(out.iter().filter(|one| one["kind"] == kind).count()));
    }
    let entry_list: Vec<Value> = order.iter().filter_map(|one| by_id.iter().find(|(id, _)| id == one).map(|(_, entry)| entry.clone())).collect();
    Ok(json!({
        "fileName": text_or(pack.value.get("fileName")), "manifest": pack.value["manifest"], "integrity": pack.value.get("integrity").cloned().unwrap_or_else(|| json!({ "isLocked": false })),
        "isLegacy": truthy(pack.value.get("isLegacy")), "isResourceFile": truthy(pack.value.get("isResourceFile")), "resourceList": out, "refusedList": pack.value["refusedList"], "noteList": pack.value["noteList"],
        "missingList": missing, "countByKind": count_by_kind, "entryList": entry_list,
    }))
}

/// what a resource names of the resources taken in under another id, named by that id from now on
fn reference_follow(resource: &mut Value, id_after: &[((String, String), String)]) {
    if id_after.is_empty() {
        return;
    }
    let after = |kind: &str, rid: &Value| -> Option<String> { id_after.iter().find(|((k, r), _)| k == kind && rid == r.as_str()).map(|(_, new)| new.clone()) };
    let scope_follow = |holder: &mut Value| {
        for said in holder.get_mut("scope").and_then(Value::as_object_mut).into_iter().flat_map(|map| map.values_mut()) {
            for reference in said.as_object_mut().into_iter().flat_map(|map| map.values_mut()) {
                if let Some(new) = after(KIND_SCOPE, &reference["id"]) {
                    reference["id"] = json!(new);
                }
            }
        }
    };
    let rule_follow = |action: &mut Value| {
        for rule in action.get_mut("columnList").and_then(Value::as_array_mut).into_iter().flatten() {
            if let Some(map) = rule.get_mut("choice").and_then(|choice| choice.get_mut("map")).filter(|map| map.is_object()) {
                if truthy(map.get("ref")) {
                    if let Some(new) = after(KIND_CHOICE_MAP, &map["ref"]) {
                        map["ref"] = json!(new);
                    }
                }
            }
        }
    };
    let kind = text_of(&resource["kind"]);
    if kind == KIND_VERSIONED_PLAN {
        for version in resource.get_mut("versionList").and_then(Value::as_array_mut).into_iter().flatten() {
            let plan = &mut version["plan"];
            scope_follow(plan);
            for action in plan.get_mut("actionList").and_then(Value::as_array_mut).into_iter().flatten() {
                rule_follow(action);
            }
        }
        return;
    }
    if kind == KIND_PLAN {
        for one in resource.get_mut("actionList").and_then(Value::as_array_mut).into_iter().flatten() {
            if let Some(new) = after(KIND_ACTION, &one["id"]) {
                one["id"] = json!(new);
            }
        }
        scope_follow(resource);
    }
    if kind == KIND_ACTION {
        rule_follow(resource);
    }
}

/// What is picked of a pack taken into the workspace: { importedList, refusedList, noteList, count }
pub fn pack_import(store: &mut InputStore, pack: &PackRead, on_conflict: &str, pick_list: Option<&[Value]>, name_by: Option<&Map<String, Value>>) -> Result<Value> {
    if !CONFLICT_LIST.contains(&on_conflict) {
        return Err(invalid(format!("a resource already here is taken as one of {}", CONFLICT_LIST.join(", "))));
    }
    let name_by: Vec<(String, String)> = name_by.into_iter().flatten().map(|(key, value)| (key.clone(), if value.is_null() { String::new() } else { text_of(value).trim().to_string() })).filter(|(_, value)| !value.is_empty()).collect();
    let picked: Option<Vec<String>> = match pick_list {
        None => None,
        Some(pick_list) => {
            let mut picked = Vec::new();
            for reference in pick_list {
                let (entry_type, kind, rid) = entry_ref_check(reference)?;
                let said = entry_id(&entry_type, &kind, &rid);
                if !picked.contains(&said) {
                    picked.push(said);
                }
            }
            Some(picked)
        }
    };
    let input_id = |one: &Value| entry_id(TYPE_INPUT, &text_of(&one["kind"]), &text_of(&one["id"]));
    let mut taken: Vec<Value> = pack.value["resourceList"].as_array().into_iter().flatten().filter(|one| picked.as_ref().is_none_or(|picked| picked.contains(&input_id(one)))).cloned().collect();
    let carried: Vec<Carried> = pack.carried.iter().filter(|one| picked.as_ref().is_none_or(|picked| picked.contains(&one.id()))).cloned().collect();
    if taken.is_empty() && carried.is_empty() {
        return Err(invalid("nothing of the pack was chosen"));
    }
    // what a plugin keeps now, carried by a resource written before (python loads it), before anything is written
    dmt_core::pack_entry::before_part_pass(&carried)?;
    // a name given here is the name the others taken in name it by
    for index in 0..taken.len() {
        let said = name_by.iter().find(|(key, _)| *key == input_id(&taken[index])).map(|(_, value)| value.clone());
        if let Some(said) = said {
            if said != name_shown(&taken[index]) {
                name_set(&mut taken[index], &said);
                let (kind, rid) = (text_of(&taken[index]["kind"]), text_of(&taken[index]["id"]));
                for other in taken.iter_mut() {
                    ref_name_set(other, &kind, &rid, &said);
                }
            }
        }
    }
    // first what each becomes, so that what names a resource taken in under another id follows it
    let mut plan: Vec<(Value, &'static str, String)> = Vec::new();
    let mut id_after: Vec<((String, String), String)> = Vec::new();
    for one in &taken {
        let (kind, rid) = (text_of(&one["kind"]), text_of(&one["id"]));
        let here = store.find(&kind, &rid)?;
        let relation = state_against(here.as_ref(), one);
        let state = if here.is_none() {
            "added"
        } else if relation == "same" || relation == "earlier" {
            "same"
        } else if relation == "continues" {
            "extended"
        } else if on_conflict == "replace" {
            "replaced"
        } else if on_conflict == "skip" {
            "skipped"
        } else {
            id_after.push(((kind.clone(), rid.clone()), id_new()));
            "copied"
        };
        let new_id = id_after.iter().find(|((k, r), _)| *k == kind && *r == rid).map(|(_, new)| new.clone()).unwrap_or(rid);
        plan.push((one.clone(), state, new_id));
    }
    let mut done: Vec<(String, Value)> = Vec::new();
    for (mut one, state, rid) in plan {
        let before = text_of(&one["id"]);
        let kind = text_of(&one["kind"]);
        let id = input_id(&one);
        if state == "same" || state == "skipped" {
            done.push((id.clone(), json!({ "entryId": id, "type": TYPE_INPUT, "kind": kind, "id": before, "name": shown_or_id(&one), "state": state, "path": format!("/check-input/{kind}/{before}") })));
            continue;
        }
        reference_follow(&mut one, &id_after);
        one["id"] = json!(rid);
        if state == "copied" {
            one["timeCreated"] = json!(time_now());
        }
        if !truthy(one.get("timeUpdated")) {
            one["timeUpdated"] = json!(time_now());
        }
        let written = store.write(&one)?;
        let mut said = json!({ "entryId": id, "type": TYPE_INPUT, "kind": kind, "id": written["id"], "name": shown_or_id(&written), "state": state, "path": format!("/check-input/{}/{}", text_of(&written["kind"]), text_of(&written["id"])) });
        if rid != before {
            said["idBefore"] = json!(before);
        }
        done.push((id, said));
    }
    let mut note_list: Vec<String> = pack.value["noteList"].as_array().into_iter().flatten().map(text_of).collect();
    if !carried.is_empty() {
        let mut core = Store::open(store.project.clone())?;
        let name_map: std::collections::HashMap<String, String> = name_by.iter().cloned().collect();
        let resource_list: Vec<Carried> = carried.iter().filter(|one| one.entry_type() == TYPE_RESOURCE).cloned().collect();
        let (resource_out, key_after) = resource_entry_import(
            &mut core,
            &resource_list,
            Some(&[TOOL_ID.to_string()]),
            on_conflict,
            &name_map,
            &mut note_list,
            false,
            "",
            &text_or(pack.value.get("fileName")),
        )?;
        // the project as the base resources taken in left it (its workspace object made by the first of them)
        let plugin_out = plugin_entry_import(&core.project, &carried, Some(&[TOOL_ID.to_string()]), on_conflict, &name_map, &key_after, &mut note_list);
        for one in resource_out.into_iter().chain(plugin_out) {
            let id = text_of(&one["entryId"]);
            match done.iter().position(|(each, _)| *each == id) {
                Some(at) => done[at].1 = one,
                None => done.push((id, one)),
            }
        }
    }
    let order: Vec<String> = match &picked {
        Some(picked) => picked.clone(),
        None => match pack.value.get("entryOrder").and_then(Value::as_array).filter(|list| !list.is_empty()) {
            Some(list) => list.iter().map(text_of).collect(),
            None => done.iter().map(|(id, _)| id.clone()).collect(),
        },
    };
    let mut out: Vec<Value> = order.iter().filter_map(|one| done.iter().find(|(id, _)| id == one).map(|(_, said)| said.clone())).collect();
    out.extend(done.iter().filter(|(id, _)| !order.contains(id)).map(|(_, said)| said.clone()));
    let mut count = Map::new();
    for state in ["added", "replaced", "copied", "same", "skipped", "extended"] {
        count.insert(state.into(), json!(out.iter().filter(|one| one["state"] == state).count()));
    }
    Ok(json!({ "importedList": out, "refusedList": pack.value["refusedList"], "noteList": note_list, "count": count }))
}
