//! The resources of Migration check input as a graph of their own root (`dmt/check_input/input_graph.py`), and what
//! the input workspace holds as the tree a pack is prepared from and the workspace is managed in
//! (`dmt/check_input/input_entry.py` source_tree):
//!
//! ```text
//! /check-input                          the tool: its landing page
//! /connection, /pool, /database …       the base resources of the input workspace (but the API systems)
//! /check-input/{kind}, /{kind}/{id}     the resources of the tool, by kind; under a versioned plan its actions
//! /check-input/plugin, /plugin/{id}     the plugins the tool holds, and what each holds (plugin.rs)
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::format::{KIND_ACTION, KIND_CHOICE_MAP, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, kind_label_many, name_shown, reference_list, version_plan_of};
use dmt_core::api::{ApiContext, ApiEntry, Registry};
use dmt_core::file_kind::file_kind;
use dmt_core::pack_entry::{RESOURCE_ORDERED_SET, RESOURCE_SHOWN_ORDER, TYPE_PLUGIN, TYPE_RESOURCE, count_said, entry_id, example_mark, resource_kind_list, resource_label_many, resource_need, resource_record_list, resource_text};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_core::workspace::folder_is_example;

use crate::pack::{TOOL_ID, TYPE_INPUT, summary_text};
use crate::problem::{action_problem_list, problem_count_of, problem_list_of};
use crate::store::InputStore;

const ROOT_PATH: &str = "/check-input";

fn node_kind(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN => "input-versioned-plan",
        KIND_PLAN => "input-plan",
        KIND_ACTION => "input-action",
        KIND_SCOPE => "input-scope",
        _ => "input-choice-map",
    }
}

fn count_word(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN | KIND_PLAN => "plan",
        KIND_ACTION => "action",
        KIND_SCOPE => "scope",
        _ => "mapping",
    }
}

fn edge_label(kind: &str) -> &'static str {
    match kind {
        KIND_ACTION => "runs",
        KIND_SCOPE => "narrowed by",
        _ => "through",
    }
}

fn resource_path(kind: &str, rid: &str) -> String {
    format!("{ROOT_PATH}/{kind}/{rid}")
}

fn status_of(count: &Value, node: &mut Value) {
    if count["error"].as_i64().unwrap_or(0) > 0 {
        node["status"] = json!("failed");
    } else if count["warning"].as_i64().unwrap_or(0) > 0 {
        node["status"] = json!("warning");
    }
}

fn is_example(store: &InputStore, key: &str) -> bool {
    store.workspace.record(key).is_some_and(|record| folder_is_example(&record.folder))
}

/// check-input/graph
pub fn input_graph(store: &InputStore, core: &mut Store) -> Result<Value> {
    let find = |kind: &str, rid: &str| store.find(kind, rid).ok().flatten();
    let find_dyn: &dyn Fn(&str, &str) -> Option<Value> = &find;
    let mut node_list = vec![json!({ "path": ROOT_PATH, "parent": null, "kind": "check-input", "label": "Migration check input", "text": "" })];
    let mut edge_list: Vec<Value> = Vec::new();
    let everything = store.everything()?;
    for kind in KIND_LIST {
        let found = everything.get(kind).and_then(Value::as_array).cloned().unwrap_or_default();
        let collection = format!("{ROOT_PATH}/{kind}");
        let word = count_word(kind);
        node_list.push(json!({ "path": collection, "parent": ROOT_PATH, "kind": node_kind(kind), "label": kind_label_many(kind), "text": count_said(found.len() as i64, word), "isCollection": true }));
        for one in &found {
            let rid = text_of(&one["id"]);
            let path = resource_path(kind, &rid);
            let count = problem_count_of(&problem_list_of(one, Some(find_dyn)));
            let shown = name_shown(one);
            let mut node = json!({ "path": path, "parent": collection, "kind": node_kind(kind), "label": if shown.is_empty() { "Not named yet".to_string() } else { shown.clone() }, "text": summary_text(one) });
            status_of(&count, &mut node);
            if shown.is_empty() {
                node["isUnnamed"] = json!(true);
            }
            if kind == KIND_VERSIONED_PLAN && !truthy(one.get("problem")) {
                if is_example(store, &rid) {
                    node["isExample"] = json!(true);
                }
                node_list.push(node);
                plan_action_nodes(one, &path, &mut node_list, &mut edge_list, find_dyn);
                continue;
            }
            node_list.push(node);
            if truthy(one.get("problem")) {
                continue;
            }
            for (ref_kind, ref_id, _name, _where) in reference_list(one) {
                if find(&ref_kind, &ref_id).is_some() {
                    edge_list.push(json!({ "source": path, "target": resource_path(&ref_kind, &ref_id), "label": edge_label(&ref_kind) }));
                }
            }
        }
    }
    // what tables are found through: the base resources of the input workspace, but the API systems
    let (base_node, base_edge) = dmt_migration::graph::base_graph(core, ROOT_PATH)?;
    node_list.extend(base_node.into_iter().filter(|one| one["kind"] != "api"));
    edge_list.extend(base_edge.into_iter().filter(|one| !text_at(one, "target").starts_with("/api/")));
    let (mut plugin_node, plugin_edge) = crate::plugin::plugin_graph(core, crate::plugin::HOST_ID)?;
    // and the plugins of the framework (dmt_core::kind), the workspace's: under the same node Plugins
    let kind_node = dmt_core::kind::kind_graph(&core.project, ROOT_PATH, false);
    let count_of = |path: &str, list: &[Value]| list.iter().filter(|one| text_at(one, "parent") == path).count();
    for index in 0..plugin_node.len() {
        if text_at(&plugin_node[index], "kind") == dmt_core::kind::KIND_LIST {
            let path = text_at(&plugin_node[index], "path").to_string();
            let count = count_of(&path, &plugin_node) + count_of(&path, &kind_node);
            plugin_node[index]["text"] = json!(format!("{count} plugin{}", if count == 1 { "" } else { "s" }));
        }
    }
    node_list.extend(plugin_node);
    node_list.extend(kind_node);
    edge_list.extend(plugin_edge);
    let mut seen: Vec<(String, String, String)> = Vec::new();
    edge_list.retain(|one| {
        let key = (text_at(one, "source").to_string(), text_at(one, "target").to_string(), text_at(one, "label").to_string());
        if seen.contains(&key) {
            return false;
        }
        seen.push(key);
        true
    });
    Ok(json!({ "nodeList": node_list, "edgeList": edge_list }))
}

/// the actions a versioned plan holds in its latest version, each a node under it; its scopes and the mappings its
/// actions go through, edges
fn plan_action_nodes(plan: &Value, path: &str, node_list: &mut Vec<Value>, edge_list: &mut Vec<Value>, find: &dyn Fn(&str, &str) -> Option<Value>) {
    let body = version_plan_of(plan, None);
    for (_side, said) in body.get("scope").and_then(Value::as_object).into_iter().flatten() {
        for (_type, reference) in said.as_object().into_iter().flatten() {
            let id = text_of(&reference["id"]);
            if find(KIND_SCOPE, &id).is_some() {
                edge_list.push(json!({ "source": path, "target": resource_path(KIND_SCOPE, &id), "label": edge_label(KIND_SCOPE) }));
            }
        }
    }
    for action in list_at(&body, "actionList") {
        let action_path = format!("{ROOT_PATH}/{KIND_VERSIONED_PLAN}/{}/action/{}", text_of(&plan["id"]), text_of(&action["id"]));
        let count = problem_count_of(&action_problem_list(action, Some(find)));
        let mut said = action.clone();
        said["kind"] = json!(KIND_ACTION);
        let shown = name_shown(&said);
        let mut node = json!({ "path": action_path, "parent": path, "kind": "input-plan-action", "label": if shown.is_empty() { "Not named yet".to_string() } else { shown.clone() }, "text": summary_text(&said) });
        status_of(&count, &mut node);
        if shown.is_empty() {
            node["isUnnamed"] = json!(true);
        }
        node_list.push(node);
        for rule in list_at(action, "columnList") {
            let reference = rule.get("choice").and_then(|one| one.get("map")).and_then(|one| one.get("ref")).filter(|one| truthy(Some(one))).map(text_of);
            if let Some(reference) = reference.filter(|reference| find(KIND_CHOICE_MAP, reference).is_some()) {
                edge_list.push(json!({ "source": action_path, "target": resource_path(KIND_CHOICE_MAP, &reference), "label": edge_label(KIND_CHOICE_MAP) }));
            }
        }
    }
}

/// What the input workspace holds, as the tree a pack is prepared from and the workspace is managed in
pub fn source_tree(store: &InputStore, core: &Store) -> Result<Value> {
    let find = |kind: &str, rid: &str| store.find(kind, rid).ok().flatten();
    let find_dyn: &dyn Fn(&str, &str) -> Option<Value> = &find;
    let mut item_list: Vec<Value> = Vec::new();
    let everything = store.everything()?;
    for kind in KIND_LIST {
        let found = everything.get(kind).and_then(Value::as_array).cloned().unwrap_or_default();
        let folder = format!("{TYPE_INPUT}:{kind}");
        item_list.push(json!({
            "id": folder, "parentId": null, "isFolder": true, "name": kind_label_many(kind), "nodeKind": node_kind(kind), "make": { "type": TYPE_INPUT, "kind": kind },
            "path": format!("{ROOT_PATH}/{kind}"), "text": found.len().to_string(),
        }));
        for one in &found {
            let rid = text_of(&one["id"]);
            let mut named: Vec<String> = Vec::new();
            let mut missing: Vec<Value> = Vec::new();
            if !truthy(one.get("problem")) {
                for (ref_kind, ref_id, ref_name, _where) in reference_list(one) {
                    if find(&ref_kind, &ref_id).is_some() {
                        let said = entry_id(TYPE_INPUT, &ref_kind, &ref_id);
                        if !named.contains(&said) {
                            named.push(said);
                        }
                    } else {
                        missing.push(json!({ "kind": ref_kind, "id": ref_id, "name": if ref_name.is_empty() { ref_id.clone() } else { ref_name } }));
                    }
                }
            }
            let count = problem_count_of(&problem_list_of(one, Some(find_dyn)));
            let shown = name_shown(one);
            let mut entry = json!({
                "id": entry_id(TYPE_INPUT, kind, &rid), "parentId": folder, "type": TYPE_INPUT, "kind": kind, "key": rid, "name": shown, "isUnnamed": shown.is_empty(), "text": summary_text(one),
                "nodeKind": node_kind(kind), "path": resource_path(kind, &rid), "namedList": named, "needList": [], "missingList": missing, "errorCount": count["error"], "warningCount": count["warning"],
                "isOrdered": true, "timeUpdated": one.get("timeUpdated").cloned().unwrap_or(Value::Null),
            });
            if let Some(problem) = one.get("problem").filter(|said| truthy(Some(said))) {
                entry["problem"] = problem.clone();
            }
            if kind == KIND_VERSIONED_PLAN && is_example(store, &rid) {
                entry["isExample"] = json!(true);
            }
            item_list.push(entry);
        }
    }
    // in the order of the side panel (a pool stands with the connections it is made of)
    let tools = [TOOL_ID.to_string()];
    let mut kind_list = resource_kind_list(Some(&tools), false);
    kind_list.sort_by_key(|kind| RESOURCE_SHOWN_ORDER.iter().position(|one| one == kind).unwrap_or(RESOURCE_SHOWN_ORDER.len()));
    let database_list = resource_record_list(core, "database")?;
    for kind in kind_list {
        let Some(declared) = file_kind(kind) else { continue };
        let folder = format!("{TYPE_RESOURCE}:{kind}");
        if !declared.held_under.is_empty() {
            // held by a database here (a plan holds none in this workspace): a folder a database that has some
            let mut held: Vec<(Value, Vec<Value>)> = Vec::new();
            for database in &database_list {
                let scope_list = dmt_core::scope::ScopeStore::open(core, text_at(database, "id")).and_then(|scopes| scopes.list(core, None)).unwrap_or_default();
                if !scope_list.is_empty() {
                    held.push((database.clone(), scope_list));
                }
            }
            let total: usize = held.iter().map(|(_, list)| list.len()).sum();
            item_list.push(json!({ "id": folder, "parentId": null, "isFolder": true, "name": resource_label_many(kind), "nodeKind": kind, "text": total.to_string() }));
            for (database, scope_list) in held {
                let id = text_at(&database, "id").to_string();
                let name = database.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| id.clone());
                let holder = format!("{folder}@{id}");
                let mut node = json!({ "id": holder, "parentId": folder, "isFolder": true, "name": name, "nodeKind": "database", "text": scope_list.len().to_string(), "path": format!("/database/{id}") });
                extend(&mut node, example_mark(&database));
                item_list.push(node);
                for scope in scope_list {
                    let scope_id = text_of(&scope["id"]);
                    let key = format!("{id}{}{scope_id}", declared.held_under);
                    let count = scope.get("itemList").and_then(Value::as_array).map_or(0, Vec::len) as i64;
                    let mut entry = json!({
                        "id": entry_id(TYPE_RESOURCE, kind, &key), "parentId": holder, "type": TYPE_RESOURCE, "kind": kind, "key": key,
                        "name": scope.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(scope_id)),
                        "text": count_said(count, if scope.get("type").and_then(Value::as_str) == Some("table") { "table" } else { "option set" }),
                        "nodeKind": kind, "path": format!("/database/{id}{}{scope_id}", declared.path_part), "namedList": [], "needList": [], "missingList": [], "holder": id, "holderName": name,
                    });
                    extend(&mut entry, example_mark(&database));
                    item_list.push(entry);
                }
            }
            continue;
        }
        let record_list = resource_record_list(core, kind)?;
        let path_prefix = declared.path_prefix.unwrap_or("");
        item_list.push(json!({
            "id": folder, "parentId": null, "isFolder": true, "name": resource_label_many(kind), "nodeKind": kind, "make": { "type": TYPE_RESOURCE, "kind": kind },
            "path": path_prefix.trim_end_matches('/'), "text": record_list.len().to_string(),
        }));
        for one in &record_list {
            let id = text_at(one, "id").to_string();
            let mut entry = json!({
                "id": entry_id(TYPE_RESOURCE, kind, &id), "parentId": folder, "type": TYPE_RESOURCE, "kind": kind, "key": id,
                "name": one.get("name").filter(|said| truthy(Some(said))).cloned().unwrap_or_else(|| json!(id)), "text": resource_text(kind, one), "nodeKind": kind,
                "path": format!("{path_prefix}{id}"), "namedList": [], "needList": resource_need(kind, one), "missingList": [], "isOrdered": RESOURCE_ORDERED_SET.contains(&kind),
            });
            extend(&mut entry, example_mark(one));
            item_list.push(entry);
        }
    }
    item_list.extend(plugin_tree(core)?);
    // what is needed and not here is left out of needList: only entries of the tree are named
    let here: Vec<String> = item_list.iter().map(|one| text_of(&one["id"])).collect();
    for one in item_list.iter_mut() {
        let own = text_of(&one["id"]);
        if let Some(list) = one.get("needList").and_then(Value::as_array).cloned() {
            one["needList"] = Value::Array(list.into_iter().filter(|each| here.contains(&text_of(each)) && text_of(each) != own).collect());
        }
    }
    Ok(json!({ "itemList": item_list }))
}

fn extend(node: &mut Value, more: Map<String, Value>) {
    for (key, value) in more {
        node[key.as_str()] = value;
    }
}

fn plugin_tree(core: &Store) -> Result<Vec<Value>> {
    let found: Vec<crate::plugin::PluginInstance> = crate::plugin::instance_list(&core.project, crate::plugin::HOST_ID)?.into_iter().filter(|one| one.plugin().is_some()).collect();
    if found.is_empty() {
        return Ok(Vec::new());
    }
    let mut out = vec![json!({ "id": TYPE_PLUGIN, "parentId": null, "isFolder": true, "name": "Plugins", "nodeKind": "plugin-list", "path": crate::plugin::PLUGIN_ROOT, "text": found.len().to_string() })];
    for instance in &found {
        let plugin = instance.plugin().expect("a plugin of this build");
        let folder = format!("{TYPE_PLUGIN}:{}", instance.plugin_id());
        let thing_list = crate::plugin::item_list(instance);
        out.push(json!({
            "id": folder, "parentId": TYPE_PLUGIN, "isFolder": true, "name": instance.name(), "nodeKind": format!("plugin.{}", instance.plugin_id()), "path": instance.app_path(), "text": thing_list.len().to_string(),
            "make": { "type": TYPE_PLUGIN, "kind": format!("{}.{}", instance.plugin_id(), plugin.item.what), "label": plugin.item.label, "labelNew": plugin.item.label_new },
            "plugin": instance.plugin_id(), "instance": instance.id,
        }));
        for one in thing_list {
            let kind = format!("{}.{}", instance.plugin_id(), text_at(&one, "what"));
            let need: Vec<Value> = list_at(&one, "needList").iter().map(|need| json!(entry_id(TYPE_RESOURCE, Some(text_at(need, "type")).filter(|said| !said.is_empty()).unwrap_or("database"), text_at(need, "id")))).collect();
            let mut entry = json!({
                "id": entry_id(TYPE_PLUGIN, &kind, text_at(&one, "id")), "parentId": folder, "type": TYPE_PLUGIN, "kind": kind, "key": one["id"], "name": one["name"],
                "text": one.get("summary").filter(|said| truthy(Some(said))).cloned().unwrap_or(json!("")), "nodeKind": format!("plugin.{kind}"), "path": one["path"], "namedList": [], "missingList": [],
                "plugin": instance.plugin_id(), "instance": instance.id, "what": one["what"], "kindLabel": one["label"], "needList": need, "timeUpdated": one.get("timeUpdated").cloned().unwrap_or(Value::Null),
            });
            if let Some(problem) = one.get("problem").filter(|said| truthy(Some(said))) {
                entry["problem"] = problem.clone();
            }
            out.push(entry);
        }
    }
    Ok(out)
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 2] = [
        ApiEntry {
            name: "check-input/graph",
            description: "the resources of the tool Migration check input as a graph of the root /check-input: the plans, actions, scopes and option set mappings written, and the base resources tables are found through",
            is_project: true,
            param_list: &[],
            is_open: false,
            call: api_graph,
        },
        ApiEntry {
            name: "check-input/entry/tree",
            description: "everything the input workspace holds that a person makes, names, removes and hands on, as one tree: the kinds as folders (the resources of the tool, the base resources tables are found through, the things of its plugins), each entry with what goes with it into a pack and what it names otherwise",
            is_project: true,
            param_list: &[],
            is_open: false,
            call: api_entry_tree,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn stores_of(ctx: &ApiContext) -> Result<(InputStore, Store)> {
    let project = project_of(ctx.project_root.as_deref())?;
    let input = InputStore::open(project.clone())?;
    Ok((input, Store::open(project)?))
}

fn api_graph(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let (input, mut core) = stores_of(ctx)?;
    input_graph(&input, &mut core)
}

fn api_entry_tree(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let (input, core) = stores_of(ctx)?;
    source_tree(&input, &core)
}
