//! The resources of SQL to FetchXML as a graph of their own root, as python's
//! `dmt/sql2fetchxml/resource_graph.py` draws it (doc/s2f_impl_query.md#as-resources):
//!
//! ```text
//! /sql2fetchxml                         the tool: its landing page draws this graph
//! /sql2fetchxml/playground              the overview of the playgrounds (an edge "lists it" to each)
//! /sql2fetchxml/tsql                    the T-SQL texts kept on their own (hasTree)
//! /sql2fetchxml/tsql/{id}               a text: under its group, or under the T-SQL texts (isTree)
//! /sql2fetchxml/tsql/{id}/v{number}     a version of it (isTree): what a query is bound to
//! /sql2fetchxml/{target}                a conversion: fetchxml, csharp, javascript (hasTree)
//! /sql2fetchxml/{target}/playground     its playground, first under it
//! /sql2fetchxml/group/{id}              a group: under the conversion it is of, or under the T-SQL texts
//! /sql2fetchxml/query/{id}              a query: under its group, or under its conversion (isTree)
//! /sql2fetchxml/runtime[/{id}]          the runtimes, built in
//! ```
//!
//! The uses: a query takes its text from a version of a T-SQL text (text from), runs on a runtime (runs on),
//! and looks its names up in what was read of a database (names from).

use serde_json::{Value, json};

use dmt_base::error::Result;
use dmt_base::value::{text_of, truthy};
use dmt_core::project::Project;

use crate::runtime::{ROOT as RUNTIME_PATH, runtime_list, runtime_path};
use crate::store::{FEATURE_LIST, PLAYGROUND_OVERVIEW_PATH, QueryStore, ROOT_PATH, TSQL, TSQL_PATH};

fn count(number: usize, word: &str, plural: &str) -> String {
    let plural = if plural.is_empty() { format!("{word}s") } else { plural.to_string() };
    format!("{number} {}", if number == 1 { word.to_string() } else { plural })
}

fn number_of(value: &Value) -> usize {
    value.as_u64().unwrap_or(0) as usize
}

/// a value's text when it says something, else the one put in its place (python's `x or '~'`)
fn or_text(value: &Value, instead: &str) -> String {
    if truthy(Some(value)) { text_of(value) } else { instead.to_string() }
}

/// the tree of a place: at the top the groups and the things in no group in the order of their ranks, in a
/// group the things of it
fn tree_add(node_list: &mut Vec<Value>, place_path: &str, group_list: &[&Value], item_list: &[&Value], item_node: &mut dyn FnMut(&Value, &str) -> Result<Vec<Value>>) -> Result<()> {
    let mut top_list: Vec<(String, String, &str, &Value)> = Vec::new();
    for group in group_list {
        top_list.push((or_text(&group["rank"], "~"), or_text(&group["timeCreated"], ""), "group", group));
    }
    for item in item_list {
        if !truthy(Some(&item["group"])) {
            top_list.push((or_text(&item["rank"], "~"), or_text(&item["timeCreated"], ""), "item", item));
        }
    }
    top_list.sort_by(|a, b| (&a.0, &a.1, a.2).cmp(&(&b.0, &b.1, b.2)));
    for (_, _, kind, one) in top_list {
        if kind == "item" {
            node_list.extend(item_node(one, place_path)?);
            continue;
        }
        let number = number_of(&one["count"]);
        let text = if one["target"] == TSQL { count(number, "text", "") } else { count(number, "query", "queries") };
        node_list.push(json!({
            "path": one["path"], "parent": place_path, "kind": "sql-group", "label": one["name"], "text": text,
            "isCollection": true, "isGroup": true, "isTree": true, "treeKey": format!("group:{}", text_of(&one["id"])), "target": one["target"],
        }));
        for item in item_list {
            if item["group"] == one["id"] {
                node_list.extend(item_node(item, &text_of(&one["path"]))?);
            }
        }
    }
    Ok(())
}

pub fn sql2fetchxml_graph(project: Project) -> Result<Value> {
    let store = QueryStore::open(project);
    let query_list = store.query_list();
    let group_list = store.group_list();
    let tsql_list = if store.has_object() { store.tsql_list() } else { Vec::new() };
    let mut node_list = vec![
        json!({ "path": ROOT_PATH, "parent": null, "kind": "sql2fetchxml", "label": "SQL to FetchXML", "text": "" }),
        json!({ "path": PLAYGROUND_OVERVIEW_PATH, "parent": ROOT_PATH, "kind": "playground-list", "label": "Playgrounds", "text": count(FEATURE_LIST.len(), "playground", ""), "isCollection": true }),
    ];
    let mut edge_list = Vec::new();

    // the T-SQL texts, each with its versions, the latest first
    node_list.push(json!({
        "path": TSQL_PATH, "parent": ROOT_PATH, "kind": "tsql-list", "label": "T-SQL texts", "text": count(tsql_list.len(), "text", ""),
        "isCollection": true, "hasTree": true, "target": TSQL,
    }));
    let mut tsql_node = |tsql: &Value, parent: &str| -> Result<Vec<Value>> {
        let tsql_id = text_of(&tsql["id"]);
        let use_count = number_of(&tsql["useCount"]);
        let use_text = if use_count > 0 { format!(" · {}", count(use_count, "use", "")) } else { String::new() };
        let mut out = vec![json!({
            "path": tsql["path"], "parent": parent, "kind": "tsql-text", "label": tsql["name"], "isTree": true, "treeKey": format!("tsql:{tsql_id}"),
            "text": format!("{}{use_text}", count(number_of(&tsql["versionCount"]), "version", "")), "isFolder": true,
        })];
        for version in store.version_view_list(&tsql_id)? {
            let mut word = Vec::new();
            if truthy(Some(&version["isHead"])) {
                word.push("current".to_string());
            }
            let use_number = version["useList"].as_array().map_or(0, Vec::len);
            if use_number > 0 {
                word.push(count(use_number, "use", ""));
            }
            out.push(json!({
                "path": version["path"], "parent": tsql["path"], "kind": "tsql-version", "label": format!("v{}", text_of(&version["number"])),
                "text": word.join(" · "), "isTree": true, "treeKey": format!("tsqlv:{tsql_id}:{}", text_of(&version["versionId"])),
                "isHead": version["isHead"], "isFrozen": version["isFrozen"], "number": version["number"], "time": version["time"],
            }));
        }
        Ok(out)
    };
    let tsql_group_list: Vec<&Value> = group_list.iter().filter(|one| one["target"] == TSQL).collect();
    let tsql_ref_list: Vec<&Value> = tsql_list.iter().collect();
    tree_add(&mut node_list, TSQL_PATH, &tsql_group_list, &tsql_ref_list, &mut tsql_node)?;

    // each conversion with its playground first under it, then its queries and their groups
    for (target, kind, label, text) in FEATURE_LIST {
        let feature_path = format!("{ROOT_PATH}/{target}");
        node_list.push(json!({ "path": feature_path, "parent": ROOT_PATH, "kind": kind, "label": label, "text": text, "isCollection": true, "hasTree": true, "target": target }));
        node_list.push(json!({ "path": format!("{feature_path}/playground"), "parent": feature_path, "kind": "playground", "label": "Playground", "text": text, "target": target }));
        edge_list.push(json!({ "source": PLAYGROUND_OVERVIEW_PATH, "target": format!("{feature_path}/playground"), "label": "lists it" }));
        let mut query_node = |query: &Value, parent: &str| -> Result<Vec<Value>> {
            let source = &query["source"];
            let text = if truthy(Some(source)) {
                format!("v{} of {}", text_of(&source["number"]), text_of(&source["name"]))
            } else {
                count(number_of(&query["versionCount"]), "version", "")
            };
            Ok(vec![json!({
                "path": query["path"], "parent": parent, "kind": "sql-query", "label": query["name"], "target": query["target"], "isTree": true,
                "treeKey": format!("query:{}", text_of(&query["id"])), "text": text, "isBound": truthy(Some(source)),
            })])
        };
        let place_group_list: Vec<&Value> = group_list.iter().filter(|one| one["target"] == target).collect();
        let place_query_list: Vec<&Value> = query_list.iter().filter(|one| one["target"] == target).collect();
        tree_add(&mut node_list, &feature_path, &place_group_list, &place_query_list, &mut query_node)?;
    }

    // the runtimes, built in
    let runtime_all = runtime_list();
    node_list.push(json!({ "path": RUNTIME_PATH, "parent": ROOT_PATH, "kind": "runtime-list", "label": "Runtimes", "text": count(runtime_all.len(), "runtime", ""), "isCollection": true }));
    for runtime in &runtime_all {
        node_list.push(json!({
            "path": runtime_path(&text_of(&runtime["id"])), "parent": RUNTIME_PATH, "kind": "runtime", "label": runtime["label"], "text": runtime["text"], "target": runtime["target"],
        }));
    }

    for query in &query_list {
        let source = &query["source"];
        if truthy(Some(source)) && truthy(Some(&source["versionPath"])) {
            edge_list.push(json!({ "source": query["path"], "target": source["versionPath"], "label": "text from" }));
        }
        edge_list.push(json!({ "source": query["path"], "target": runtime_path(&text_of(&query["runtime"])), "label": "runs on" }));
        if truthy(Some(&query["database"])) {
            edge_list.push(json!({ "source": query["path"], "target": format!("/database/{}", text_of(&query["database"])), "label": "names from" }));
        }
    }
    Ok(json!({ "nodeList": node_list, "edgeList": edge_list }))
}
