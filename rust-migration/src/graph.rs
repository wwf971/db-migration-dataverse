//! The resources of a workspace as a graph (`dmt/core/graph.py`; doc/dmt_impl_project.md#the-resources-as-a-graph):
//! every resource has a path, the path of what holds it is its parent, and it may use other resources.
//!
//! ```text
//! base_graph      what every tool working on databases stands on: the API systems, the connections and their
//!                 pools, the databases with their canvases, scopes and migration orders (the migration check
//!                 draws it under its own root)
//! project_graph   project/graph: the migration's, with its plans, executions, reports read from files, diagrams
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::graph::{count_said, example_mark, more_of, node_of};
use dmt_core::resource::Store;
use dmt_core::run::instance::EARLIER_VERSION_TEXT;
use dmt_core::scope::ScopeStore;

use crate::order::TableOrderStore;
use crate::reading::{KIND_TABLE_LIST, Known};

/// what a resource holds one level down: /database/{id}/canvas/{id}, /database/{id}/scope/{id}, /database/{id}/order/{id}
const HELD_KIND_LIST: [&str; 3] = ["canvas", "scope", "table-order"];

/// a number of a value (None when it is not one), as python says it in a text
fn number_of(value: Option<&Value>) -> usize {
    value.and_then(Value::as_u64).unwrap_or(0) as usize
}

/// what came before the last `/` of a path ("" for a path of one part)
fn parent_path(path: &str) -> &str {
    path.rsplit_once('/').map(|(head, _)| head).unwrap_or("")
}

/// the label of a node: the one said, else the last part of its path
fn label_or(label: &str, path: &str) -> String {
    if label.is_empty() { path.rsplit('/').next().unwrap_or("").to_string() } else { label.to_string() }
}

fn more(list: Vec<(&str, Value)>, mark: Map<String, Value>) -> Map<String, Value> {
    let mut out = more_of(list);
    out.extend(mark);
    out
}

fn name_or_id(one: &Value) -> String {
    Some(text_at(one, "name")).filter(|said| !said.is_empty()).unwrap_or(text_at(one, "id")).to_string()
}

fn edge(source: &str, target: &str, label: &str) -> Value {
    json!({ "source": source, "target": target, "label": label })
}

/// the scopes of a holder as nodes of a graph: [{ path, label, text, scopeType }]
pub fn scope_node_list(store: &Store, holder_id: &str) -> Result<Vec<Value>> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut out = Vec::new();
    for scope in scopes.list(store, None)? {
        let count = list_at(&scope, "itemList").len();
        let word = match scope.get("type").and_then(Value::as_str) {
            Some("table") => "tables",
            Some("choice") => "option sets",
            _ => "items",
        };
        let id = text_of(&scope["id"]);
        out.push(json!({
            "path": format!("{}/scope/{id}", text_of(&scopes.holder["path"])), "label": Some(text_at(&scope, "name")).filter(|said| !said.is_empty()).unwrap_or(&id),
            "scopeType": scope.get("type").cloned().unwrap_or(Value::Null),
            "text": format!("{count} {}", if count == 1 { &word[..word.len() - 1] } else { word }),
        }));
    }
    Ok(out)
}

/// The resources every tool working on databases stands on: (nodeList, edgeList); root: the path their kinds
/// stand under, the landing page of the tool that draws them (the migration: /, another tool: its own root)
pub fn base_graph(store: &mut Store, root: &str) -> Result<(Vec<Value>, Vec<Value>)> {
    let mut node_list: Vec<Value> = Vec::new();
    let mut edge_list: Vec<Value> = Vec::new();
    let node = |node_list: &mut Vec<Value>, path: &str, kind: &str, label: &str, text: &str, more: Map<String, Value>| {
        let mut parent = Some(parent_path(path)).filter(|head| !head.is_empty()).unwrap_or(root).to_string();
        if HELD_KIND_LIST.contains(&kind) {
            parent = parent_path(parent_path(path)).to_string();
        }
        node_list.push(node_of(path, json!(parent), kind, &label_or(label, path), text, more));
    };
    let api_list = dmt_core::api_reach::api_system_list();
    node(&mut node_list, "/api", "api", "API systems", &count_said(api_list.len(), "API system", ""), more_of(vec![("isCollection", json!(true))]));
    for one in &api_list {
        let is_available = truthy(one.get("isAvailable"));
        let text = if is_available { "built in" } else { "built in · not available yet" };
        node(&mut node_list, &format!("/api/{}", text_at(one, "id")), "api", text_at(one, "name"), text, more_of(vec![("isBuiltIn", json!(true)), ("isAvailable", json!(is_available))]));
    }
    // the connections are the accounts: in the order a person gave them (rank), a folder of the side panel of
    // their own (hasTree)
    let connection_list = store.connection_list()?;
    node(&mut node_list, "/connection", "connection", "Connections", &count_said(connection_list.len(), "connection", ""), more_of(vec![("isCollection", json!(true)), ("hasTree", json!(true))]));
    for one in &connection_list {
        let id = text_at(one, "id");
        let mark = example_mark(one);
        let extra = more_of(vec![("isTree", json!(true)), ("treeKey", json!(format!("connection:{id}"))), ("rank", json!(text_at(one, "rank")))]);
        node(&mut node_list, &format!("/connection/{id}"), "connection", &name_or_id(one), text_at(one, "method"), more(Vec::new(), { let mut all = mark; all.extend(extra); all }));
    }
    let pool_list = store.pool_list()?;
    // a pool is made of connections: its kind stands under theirs
    node(&mut node_list, "/pool", "pool", "Connection pools", &count_said(pool_list.len(), "pool", ""), more_of(vec![("isCollection", json!(true)), ("hasTree", json!(true)), ("isTree", json!(true))]));
    if let Some(last) = node_list.last_mut() {
        last["parent"] = json!("/connection");
    }
    for one in &pool_list {
        let id = text_at(one, "id");
        let account_list = list_at(one, "connectionList").to_vec();
        let text = format!("{} · {}", count_said(account_list.len(), "connection", ""), count_said(number_of(one.get("workerCount")), "worker", ""));
        let mut said = example_mark(one);
        said.extend(more_of(vec![
            ("isTree", json!(true)),
            ("treeKey", json!(format!("pool:{id}"))),
            ("connectionList", json!(account_list)),
            ("database", one.get("database").cloned().unwrap_or(Value::Null)),
        ]));
        node(&mut node_list, &format!("/pool/{id}"), "pool", &name_or_id(one), &text, said);
        edge_list.push(edge(&format!("/pool/{id}"), &format!("/database/{}", py_str(one.get("database").unwrap_or(&Value::Null))), "connections to"));
        for connection in &account_list {
            let mut one_edge = edge(&format!("/pool/{id}"), &format!("/connection/{}", py_str(connection)), "account");
            one_edge["isMany"] = json!(true);
            edge_list.push(one_edge);
        }
    }
    let database_list = store.database_list()?;
    node(&mut node_list, "/database", "database", "Databases", &count_said(database_list.len(), "database", ""), more_of(vec![("isCollection", json!(true))]));
    for one in &database_list {
        let id = text_at(one, "id").to_string();
        let known = Known::open(store, &id)?;
        // a list of option sets scanned before such a scan made a canvas: its canvas, made now, is in the tree
        known.choice_canvas_adopt(store)?;
        let name_list = known.name_list_summary(store, KIND_TABLE_LIST)?;
        let canvas_list = known.canvas_summary_list(store)?;
        let is_time = truthy(name_list.get("time"));
        let is_read = is_time || !canvas_list.is_empty();
        let text = if is_time {
            count_said(number_of(name_list.get("count")), "table", "")
        } else if !is_read {
            "nothing read yet".to_string()
        } else {
            count_said(canvas_list.len(), "canvas", "canvases")
        };
        let mark = example_mark(one);
        node(&mut node_list, &format!("/database/{id}"), "database", &name_or_id(one), &text, more(vec![("status", json!(if is_read { "" } else { "pending" }))], mark.clone()));
        edge_list.push(edge(&format!("/database/{id}"), &format!("/api/{}", py_str(one.get("api").unwrap_or(&Value::Null))), "speaks"));
        for (index, connection) in list_at(one, "connectionList").iter().enumerate() {
            // isMany: one of many of a kind (the accounts of a pool), which a drawing of everything leaves out
            let mut one_edge = edge(&format!("/database/{id}"), &format!("/connection/{}", py_str(connection)), if index == 0 { "reached through" } else { "also reached through" });
            one_edge["isMany"] = json!(index > 0);
            edge_list.push(one_edge);
        }
        for canvas in &canvas_list {
            let (table_count, choice_count) = (number_of(canvas.get("tableCount")), number_of(canvas.get("choiceCount")));
            // a canvas of option sets alone says how many it holds
            let count_text = if table_count == 0 && choice_count > 0 { count_said(choice_count, "option set", "") } else { count_said(table_count, "table", "") };
            let origin = canvas.get("origin").cloned().unwrap_or(Value::Null);
            let text = [if origin == "action" { "scan".to_string() } else { String::new() }, count_text].into_iter().filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" · ");
            node(&mut node_list, &format!("/database/{id}/canvas/{}", text_at(canvas, "id")), "canvas", &name_or_id(canvas), &text, more(Vec::new(), { let mut all = mark.clone(); all.insert("origin".into(), origin); all }));
        }
        // its scopes (sets of tables, sets of option sets) and the migration orders computed for it
        for scope in scope_node_list(store, &id)? {
            let mut said = mark.clone();
            said.insert("scopeType".into(), scope["scopeType"].clone());
            node(&mut node_list, text_at(&scope, "path"), "scope", text_at(&scope, "label"), text_at(&scope, "text"), said);
        }
        for order in TableOrderStore::open(store, &id)?.list(store)? {
            let count = order.get("count").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            let cycle = number_of(count.get("cycle"));
            let text = [count_said(number_of(count.get("table")), "table", ""), if cycle > 0 { count_said(cycle, "cycle", "") } else { String::new() }]
                .into_iter()
                .filter(|part| !part.is_empty())
                .collect::<Vec<_>>()
                .join(" · ");
            let mut said = mark.clone();
            said.insert("status".into(), json!(if cycle > 0 { "warning" } else { "" }));
            node(&mut node_list, text_at(&order, "path"), "table-order", &name_or_id(&order), &text, said);
        }
    }
    Ok((node_list, edge_list))
}

/// what a diagram held is, in words (the format of its data: dmt_core_diagram.md)
fn format_text(format: &str) -> &str {
    match format {
        "card-diagram" => "a diagram",
        "card-diagram-switch" => "scenes",
        "card-diagram-animation" => "an animation",
        "migration-scenes" => "migration scenes",
        other => other,
    }
}

/// the state of an execution as the status of its mark
fn exec_status(one: &Value) -> &'static str {
    let (state, reason) = (text_at(one, "state"), text_at(one, "reason"));
    let status = match (state, reason) {
        ("before", "") => "created",
        ("ongoing", "") => "running",
        ("ongoing", "waiting") => "waiting",
        ("exited", "finished") => "completed",
        ("exited", "ended") => "stopped",
        ("paused", _) => "paused",
        _ => "",
    };
    match (state, reason) {
        ("paused", "crash") => "interrupted",
        ("paused", "failed" | "abnormal") => "failed",
        _ => status,
    }
}

/// a number of a progress as python says it: 0 when it is not there
fn progress_said(progress: &Value, key: &str) -> String {
    progress.get(key).map(py_str).unwrap_or_else(|| "0".into())
}

/// project/graph: the resources of the workspace as a graph, each with its path, what holds it, what it uses
pub fn project_graph(store: &mut Store) -> Result<Value> {
    let mut node_list = vec![node_of("/", Value::Null, "home", "Overview", "", Map::new())];
    let (base_node_list, mut edge_list) = base_graph(store, "/")?;
    node_list.extend(base_node_list);
    let node = |node_list: &mut Vec<Value>, path: &str, kind: &str, label: &str, text: &str, more: Map<String, Value>| {
        let parent = Some(parent_path(path)).filter(|head| !head.is_empty()).unwrap_or("/").to_string();
        node_list.push(node_of(path, json!(parent), kind, &label_or(label, path), text, more));
    };
    let plans = crate::plan::plan_list(store)?;
    node(&mut node_list, "/mig-plan", "mig-plan", "Migration plans", &count_said(plans.len(), "plan", ""), more_of(vec![("isCollection", json!(true))]));
    for one in &plans {
        let id = text_at(one, "id");
        let version = one.get("version").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let problem = text_at(one, "problem");
        let text = if !problem.is_empty() {
            problem.to_string()
        } else {
            let mut said = count_said(number_of(one.get("tableMapCount")), "table map", "");
            if truthy(version.get("number")) {
                said += &format!(" · v{}", py_str(&version["number"]));
            }
            if truthy(version.get("isDirty")) {
                said += " · not saved";
            }
            said
        };
        let mut said = example_mark(one);
        if !problem.is_empty() {
            said.insert("status".into(), json!("failed"));
        }
        node(&mut node_list, &format!("/mig-plan/{id}"), "mig-plan", &name_or_id(one), &text, said);
        for param in list_at(one, "paramList") {
            if text_at(param, "type") == "database" && truthy(param.get("database")) {
                edge_list.push(edge(&format!("/mig-plan/{id}"), &format!("/database/{}", py_str(&param["database"])), &py_str(param.get("id").unwrap_or(&Value::Null))));
            }
        }
        if problem.is_empty() {
            for scope in scope_node_list(store, id)? {
                let mut said = more_of(vec![("scopeType", scope["scopeType"].clone())]);
                said.extend(example_mark(one));
                node(&mut node_list, text_at(&scope, "path"), "scope", text_at(&scope, "label"), text_at(&scope, "text"), said);
            }
        }
    }
    let executions = crate::exec::exec_list(store);
    node(&mut node_list, "/mig-exec", "mig-exec", "Migration executions", &count_said(executions.len(), "execution", ""), more_of(vec![("isCollection", json!(true))]));
    for one in &executions {
        let id = text_at(one, "id");
        let progress = one.get("progress").filter(|one| truthy(Some(one))).cloned();
        let text = if truthy(one.get("isEarlierVersion")) {
            EARLIER_VERSION_TEXT.to_string()
        } else if let Some(progress) = &progress {
            format!("{} of {} actions", progress_said(progress, "actionDone"), progress_said(progress, "actionTotal"))
        } else {
            text_at(one, "problem").to_string()
        };
        let status = exec_status(one);
        let mut said = more_of(vec![("status", json!(status)), ("state", one.get("state").cloned().unwrap_or(Value::Null))]);
        said.extend(example_mark(one));
        node(&mut node_list, &format!("/mig-exec/{id}"), "mig-exec", &name_or_id(one), &text, said);
        if truthy(one.get("hasReport")) {
            let mut said = more_of(vec![("status", json!(status))]);
            said.extend(example_mark(one));
            node(&mut node_list, &format!("/mig-exec/{id}/report"), "mig-report", "Report", "kept", said);
        }
        // no edge to the plan: the execution froze it, and says where it came from without following it
        for (side, bound) in one.get("binding").and_then(Value::as_object).into_iter().flatten() {
            if truthy(bound.get("pool")) {
                edge_list.push(edge(&format!("/mig-exec/{id}"), &format!("/pool/{}", py_str(&bound["pool"])), &format!("{side} through")));
            } else if truthy(bound.get("connection")) {
                edge_list.push(edge(&format!("/mig-exec/{id}"), &format!("/connection/{}", py_str(&bound["connection"])), &format!("{side} through")));
            }
        }
    }
    node_list.extend(dmt_core::run::report_file::report_node_list(&crate::report::SPEC, store, "/", "Migration execution reports")?);
    let diagrams = crate::diagram::diagram_list(store, None)?;
    node(&mut node_list, "/diagram", "diagram", "Diagrams", &count_said(diagrams.len(), "diagram", ""), more_of(vec![("isCollection", json!(true))]));
    for one in &diagrams {
        let id = text_at(one, "id");
        let text = if text_at(one, "origin") == "import" { "imported" } else { format_text(text_at(one, "format")) };
        node(&mut node_list, &format!("/diagram/{id}"), "diagram", &name_or_id(one), text, example_mark(one));
        for path in list_at(one, "attachList") {
            edge_list.push(edge(&format!("/diagram/{id}"), &py_str(path), "explains"));
        }
    }
    let path_set: std::collections::HashSet<String> = node_list.iter().map(|one| text_of(&one["path"])).collect();
    edge_list.retain(|one| path_set.contains(text_at(one, "source")) && path_set.contains(text_at(one, "target")));
    Ok(json!({ "nodeList": node_list, "edgeList": edge_list }))
}
