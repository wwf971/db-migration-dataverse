//! What the plugin Query keeps (`dmt/plugins/query/query_store.py`, doc/dmt_impl_plugin_query.md): its queries, each
//! a file of its instance, read and written here for the graph, the tree of entries and the packs. A query run, its
//! results and the apis of the plugin (plugin/query/*) are python's: a query is asked of a database there (FetchXML
//! read through the local database or the Web API), so nothing here writes or removes a result.

use serde_json::{Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{text_of, truthy};
use dmt_core::api::pass_on;
use dmt_core::resource::Store;

use crate::plugin::{PluginInstance, ResultStore, YamlFolder, ref_check, resource_resolve};

const QUERY_FORMAT: &str = "dmt.plugin-query/1";
const RESULT_FORMAT: &str = "dmt.plugin-query-result/1";
const LANGUAGE_LIST: [&str; 2] = ["sql", "fetchxml"];
const ROW_MAX_DEFAULT: i64 = 1000;
const ROW_MAX_LIMIT: i64 = 1_000_000;
const TEXT_MAX: usize = 200_000;
const QUERY_HEADER: &str = "A query of the plugin Query (doc/dmt_impl_plugin_query.md).\nlanguage: sql (written as FetchXML when it runs) or fetchxml; database: the database it is asked of, by id with the name it had.";

fn row_max_check(value: Option<&Value>) -> Result<i64> {
    match value {
        None | Some(Value::Null) => Ok(ROW_MAX_DEFAULT),
        Some(Value::String(text)) if text.is_empty() => Ok(ROW_MAX_DEFAULT),
        Some(said) => match said.as_i64().filter(|_| said.is_i64() || said.is_u64()) {
            Some(number) if (0..=ROW_MAX_LIMIT).contains(&number) => Ok(number),
            _ => Err(invalid(format!("the rows a run reads at most is a whole number from 0 (every row) to {ROW_MAX_LIMIT}"))),
        },
    }
}

/// a query in its form; refused where it says what a query does not
fn query_check(_store: &Store, data: &Value) -> Result<Value> {
    let language = data.get("language").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "sql".into());
    if !LANGUAGE_LIST.contains(&language.as_str()) {
        return Err(invalid(format!("a query is written in {}, not '{language}'", LANGUAGE_LIST.join(" or "))));
    }
    let text = match data.get("text") {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(text)) if text.chars().count() <= TEXT_MAX => text.clone(),
        Some(_) => return Err(invalid(format!("the text of a query is a text of at most {TEXT_MAX} characters"))),
    };
    let mut out = json!({
        "format": QUERY_FORMAT, "id": text_of(&data["id"]), "name": data.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default().trim(),
        "description": data.get("description").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), "language": language, "text": text, "rowMax": row_max_check(data.get("rowMax"))?,
    });
    if let Some(database) = ref_check(data.get("database"), "the database of a query")? {
        out["database"] = database;
    }
    for key in ["timeCreated", "timeUpdated"] {
        if let Some(said) = data.get(key).filter(|one| truthy(Some(one))) {
            out[key] = json!(text_of(said));
        }
    }
    Ok(out)
}

pub fn query_folder(instance: &PluginInstance) -> YamlFolder {
    YamlFolder::new(instance, "query", QUERY_FORMAT, "Query", query_check, QUERY_HEADER)
}

fn result_store(instance: &PluginInstance) -> ResultStore {
    ResultStore::new(instance, RESULT_FORMAT, "Result")
}

fn count_said(number: usize, word: &str, plural: &str) -> String {
    format!("{number} {}", if number == 1 { word } else { plural })
}

/// its queries under it, then its results kept, in a folder of their own: (what it says of itself, nodes, edges)
pub fn query_graph(store: &Store, instance: &PluginInstance) -> Result<(String, Vec<Value>, Vec<Value>)> {
    let path = instance.app_path();
    let folder = query_folder(instance);
    let result_list = result_store(instance).all();
    let kept_list: Vec<&Value> = result_list.iter().filter(|one| truthy(one.get("isKept"))).collect();
    let mut summary = count_said(folder.id_list().len(), "query", "queries");
    if !kept_list.is_empty() {
        summary += &format!(" · {} kept", count_said(kept_list.len(), "result", "results"));
    }
    let mut node_list = Vec::new();
    let mut edge_list = Vec::new();
    for query in folder.all() {
        let id = text_of(&query["id"]);
        let node_path = format!("{path}/query/{id}");
        let found = resource_resolve(store, query.get("database"));
        let mut node = json!({
            "path": node_path, "parent": path, "kind": "plugin.query.query", "label": query.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)),
            "text": if query.get("language").and_then(Value::as_str) == Some("sql") { "SQL" } else { "FetchXML" },
        });
        if query.get("problem").is_some() {
            node["status"] = json!("failed");
        } else if found.as_ref().is_some_and(|found| !truthy(found.get("isFound"))) {
            node["status"] = json!("warning");
        }
        node_list.push(node);
        if let Some(found) = found.filter(|found| truthy(found.get("isFound"))) {
            edge_list.push(json!({ "source": node_path, "target": format!("/database/{}", text_of(&found["id"])), "label": "asks" }));
        }
    }
    let result_folder = format!("{path}/result");
    node_list.push(json!({ "path": result_folder, "parent": path, "kind": "plugin.query.result", "label": "Results kept", "text": count_said(kept_list.len(), "result", "results"), "isCollection": true }));
    for result in kept_list {
        let id = text_of(&result["id"]);
        let row_count = result.get("rowCount").and_then(Value::as_i64).unwrap_or(0).max(0) as usize;
        let mut node = json!({
            "path": format!("{result_folder}/{id}"), "parent": result_folder, "kind": "plugin.query.result", "label": result.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)),
            "text": count_said(row_count, "row", "rows"),
        });
        if result.get("state").and_then(Value::as_str) == Some("failed") {
            node["status"] = json!("failed");
        }
        node_list.push(node);
    }
    Ok((summary, node_list, edge_list))
}

pub fn query_item_summary(query: &Value) -> String {
    if query.get("language").and_then(Value::as_str) == Some("sql") { "SQL".into() } else { "FetchXML".into() }
}

pub fn query_item_need(query: &Value) -> Vec<Value> {
    query.get("database").filter(|one| truthy(Some(one))).cloned().into_iter().collect()
}

pub fn query_rename(instance: &PluginInstance, part_list: &[String], name: &str) -> Result<()> {
    match part_list {
        [kind, id] if kind == "query" => query_folder(instance).update(id, &json!({ "name": name })).map(|_| ()),
        [kind, _] if kind == "result" => Err(pass_on("a result of Query renamed: the runs of Query are python's")),
        _ => Err(invalid("nothing there can be renamed")),
    }
}
