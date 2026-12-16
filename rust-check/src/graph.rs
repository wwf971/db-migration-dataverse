//! The resources of the tool Migration check as a graph of their own root (`dmt/check/check_graph.py`;
//! doc/chk_impl.md#as-resources), in the form of the graph of the workspace (rust-migration `graph.rs`):
//!
//! ```text
//! /check                          the tool: its landing page draws this graph
//! /api, /connection, /pool, …     what every tool working on databases stands on, under /check
//! /check/plan, /check/plan/{id}   the check plans; under each its tables (/table/{table}) and its scopes
//! /check/exec, /check/exec/{id}   the check executions, and the report of each once it is complete
//! /check/report, /check/report/{id}   the reports read from files
//! ```
//!
//! An execution has no edge to the plan it was made from, nor to the execution it was derived from.

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, py_str, text_at, truthy};
use dmt_core::graph::{count_said, example_mark, more_of, node_of};
use dmt_core::resource::Store;
use dmt_core::run::instance::EARLIER_VERSION_TEXT;
use dmt_migration::graph::{base_graph, scope_node_list};

const ROOT_PATH: &str = "/check";
const PLAN_PATH: &str = "/check/plan";
const EXEC_PATH: &str = "/check/exec";

/// the state of an execution as the status of its mark
fn exec_status_of(one: &Value) -> &'static str {
    match text_at(one, "state") {
        "ongoing" => "running",
        "paused" => match text_at(one, "reason") {
            "crash" => "interrupted",
            "failed" => "failed",
            _ => "paused",
        },
        "complete" => {
            if truthy(one.get("isClean")) {
                "completed"
            } else {
                "warning"
            }
        }
        _ => "created",
    }
}

fn marked(list: Vec<(&str, Value)>, one: &Value) -> Map<String, Value> {
    let mut out = more_of(list);
    out.extend(example_mark(one));
    out
}

fn name_or(one: &Value, key_list: &[&str]) -> String {
    key_list.iter().map(|key| text_at(one, key)).find(|said| !said.is_empty()).unwrap_or("").to_string()
}

fn number_of(value: Option<&Value>) -> usize {
    value.and_then(Value::as_u64).unwrap_or(0) as usize
}

/// check/graph
pub fn check_graph(store: &mut Store) -> Result<Value> {
    let mut node_list = vec![node_of(ROOT_PATH, Value::Null, "check", "Migration check", "", Map::new())];
    let (base_node_list, mut edge_list) = base_graph(store, ROOT_PATH)?;
    node_list.extend(base_node_list);
    let plans = crate::plan::plan_list(store)?;
    node_list.push(node_of(PLAN_PATH, json!(ROOT_PATH), "check-plan", "Migration check plans", &count_said(plans.len(), "plan", ""), more_of(vec![("isCollection", json!(true))])));
    for one in &plans {
        let path = format!("{PLAN_PATH}/{}", text_at(one, "id"));
        let version = one.get("version").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let problem = text_at(one, "problem");
        let text = if !problem.is_empty() {
            problem.to_string()
        } else {
            let mut said = count_said(number_of(one.get("actionCount")), "action", "");
            if truthy(version.get("number")) {
                said += &format!(" · v{}", py_str(&version["number"]));
            }
            if truthy(version.get("isDirty")) {
                said += " · not saved";
            }
            said
        };
        let mut more = example_mark(one);
        if !problem.is_empty() {
            more.insert("status".into(), json!("failed"));
        }
        node_list.push(node_of(&path, json!(PLAN_PATH), "check-plan", &name_or(one, &["name", "id"]), &text, more));
        let edge = |target: String, label: String| json!({ "source": path, "target": target, "label": label });
        for param in list_at(one, "paramList") {
            let param_id = py_str(param.get("id").unwrap_or(&Value::Null));
            if text_at(param, "type") == "database" && truthy(param.get("database")) {
                edge_list.push(edge(format!("/database/{}", py_str(&param["database"])), param_id));
                if truthy(param.get("pool")) {
                    edge_list.push(edge(format!("/pool/{}", py_str(&param["pool"])), "through".into()));
                } else if truthy(param.get("connection")) {
                    edge_list.push(edge(format!("/connection/{}", py_str(&param["connection"])), "through".into()));
                }
            } else if text_at(param, "type") == "mig-plan" && truthy(param.get("plan")) {
                edge_list.push(edge(format!("/mig-plan/{}", py_str(&param["plan"])), "rules from".into()));
            }
        }
        // the tables of the plan's own, under one node of them: a plan holds many
        let table_list = list_at(one, "tableSummaryList");
        if !table_list.is_empty() {
            let table_path = format!("{path}/table");
            node_list.push(node_of(&table_path, json!(path), "check-table", "Tables", &count_said(table_list.len(), "table", ""), marked(vec![("isCollection", json!(true))], one)));
            for table in table_list {
                let version = table.get("version").cloned().unwrap_or(json!(1));
                let part_list = [
                    if truthy(table.get("name")) { text_at(table, "logical").to_string() } else { String::new() },
                    text_at(table, "param").to_string(),
                    if version.as_f64().is_some_and(|number| number > 1.0) { format!("v{}", py_str(&version)) } else { String::new() },
                ];
                let text = part_list.into_iter().filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" · ");
                node_list.push(node_of(&format!("{table_path}/{}", text_at(table, "id")), json!(table_path), "check-table", &name_or(table, &["name", "logical", "id"]), &text, example_mark(one)));
            }
        }
        // the scopes of the plan's own: what it holds, as a database holds its own
        if problem.is_empty() {
            for scope in scope_node_list(store, text_at(one, "id"))? {
                node_list.push(node_of(text_at(&scope, "path"), json!(path), "scope", text_at(&scope, "label"), text_at(&scope, "text"), marked(vec![("scopeType", scope["scopeType"].clone())], one)));
            }
        }
    }
    let executions = crate::exec::exec_list(&store.project)?;
    node_list.push(node_of(EXEC_PATH, json!(ROOT_PATH), "check-exec", "Migration check executions", &count_said(executions.len(), "execution", ""), more_of(vec![("isCollection", json!(true))])));
    for one in &executions {
        let path = format!("{EXEC_PATH}/{}", text_at(one, "id"));
        let progress = one.get("progress").filter(|one| truthy(Some(one)));
        let is_earlier = truthy(one.get("isEarlierVersion"));
        let problem = text_at(one, "problem");
        let text = if is_earlier {
            EARLIER_VERSION_TEXT.to_string()
        } else if !problem.is_empty() {
            problem.to_string()
        } else if let Some(progress) = progress {
            let said = |key: &str| progress.get(key).map(py_str).unwrap_or_else(|| "0".into());
            format!("{}{} of {} actions", if truthy(one.get("derivedFrom")) { "derived · " } else { "" }, said("actionDone"), said("actionTotal"))
        } else {
            String::new()
        };
        let status = if !problem.is_empty() && !is_earlier { "failed" } else { exec_status_of(one) };
        let mut more = more_of(vec![("status", json!(status)), ("state", one.get("state").cloned().unwrap_or(Value::Null))]);
        if let Some(derived) = one.get("derivedFrom").filter(|one| truthy(Some(one))) {
            more.insert("derivedFrom".into(), json!({ "exec": derived.get("exec").cloned().unwrap_or(Value::Null), "execName": derived.get("execName").cloned().unwrap_or(Value::Null) }));
        }
        more.extend(example_mark(one));
        node_list.push(node_of(&path, json!(EXEC_PATH), "check-exec", &name_or(one, &["name", "id"]), &text, more));
        if truthy(one.get("hasReport")) {
            let is_clean = truthy(one.get("isClean"));
            node_list.push(node_of(
                &format!("{path}/report"),
                json!(path),
                "check-report",
                "Report",
                if is_clean { "clean" } else { "with differences" },
                marked(vec![("status", json!(if is_clean { "completed" } else { "warning" }))], one),
            ));
        }
    }
    // the reports read from files: each says which execution it is of, and relates to nothing (no edge)
    node_list.extend(dmt_core::run::report_file::report_node_list(&crate::report::SPEC, store, ROOT_PATH, "Migration check execution reports")?);
    // the plugins of the tool (Query, Table comparison: rust-check-input's mechanism, through the core's hook), each a
    // node with what it holds under it, and the plugins of the framework (dmt_core::kind), the workspace's, under the
    // same node (python's check_graph.py)
    match dmt_core::hook::plugin_graph_of() {
        Some(plugin_graph) => {
            let (mut plugin_node, plugin_edge) = plugin_graph(store, "check")?;
            let kind_node = dmt_core::kind::kind_graph(&store.project, ROOT_PATH, false);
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
        }
        None => node_list.extend(dmt_core::kind::kind_graph(&store.project, ROOT_PATH, true)),
    }
    // an edge to a resource of another tool (a migration plan) is kept: whoever holds both graphs draws it
    Ok(json!({ "nodeList": node_list, "edgeList": edge_list }))
}
