//! The plugin Query (`dmt/plugins/query/`, doc/dmt_impl_plugin_query.md): its queries, each a file of its instance; a
//! query run on its database (FetchXML read through the local database or the Web API, rust-common driver
//! `fetchxml.rs`), its rows kept as a result; and its apis (plugin/query/*), by the names of the python plugin.
//!
//! ```text
//! query_fetch(store, query)    -> { isOk, fetchXml, problemList, table }: of SQL its translation (rust-sql2fetchxml), its
//!                                 names looked up in what was read of the database; of FetchXML itself once well formed
//! query_run(…)                 a run begun: rows read page by page until the query answers no more or rowMax is reached
//! a row kept                   { v: { key: raw }, t: { key: what is shown } }
//! a column                     { key, label, name?, type?, table? }: in the order the query names them, then whatever
//!                              else a row answered; its display name and type from what was read of the database
//! ```
//!
//! Its workbook (result/excel) is python's still.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_base::xml::{Element, parse};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_driver::Stop;

use crate::plugin::{Job, PluginInstance, ResultStore, YamlFolder, database_driver, database_table_by, instance_get, ref_check, resource_list, resource_ref, resource_resolve};

const PLUGIN_ID: &str = "query";
const PAGE_SIZE: i64 = 500;
const QUERY_FORMAT: &str = "dmt.plugin-query/1";
const RESULT_FORMAT: &str = "dmt.plugin-query-result/1";
const LANGUAGE_LIST: [&str; 2] = ["sql", "fetchxml"];
const ROW_MAX_DEFAULT: i64 = 1000;
const ROW_MAX_LIMIT: i64 = 1_000_000;
const TEXT_MAX: usize = 200_000;
const QUERY_HEADER: &str = "A query of the plugin Query (doc/dmt_impl_plugin_query.md).\nlanguage: sql (written as FetchXML when it runs) or fetchxml; database: the database it is asked of, by id with the name it had.";
/// what a new query holds, so its page shows something to run at once
const TEXT_SQL_DEFAULT: &str = "SELECT TOP 50 *\nFROM account";
const TEXT_FETCHXML_DEFAULT: &str = "<fetch top=\"50\">\n  <entity name=\"account\">\n    <all-attributes />\n  </entity>\n</fetch>";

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

/// a result without what it froze: what a list shows
fn result_summary(result: &Value) -> Value {
    let mut out = Map::new();
    for key in ["id", "name", "state", "owner", "timeStart", "timeEnd", "timeKept", "rowCount", "isMore", "error", "progress"] {
        if let Some(value) = result.get(key).filter(|one| !one.is_null()) {
            out.insert(key.into(), value.clone());
        }
    }
    let name_of = |key: &str| result.get(key).and_then(|one| one.get("name")).filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(""));
    out.insert("isKept".into(), json!(truthy(result.get("isKept"))));
    out.insert("queryName".into(), name_of("query"));
    out.insert("databaseName".into(), name_of("database"));
    out.insert("columnCount".into(), json!(result.get("columnList").and_then(Value::as_array).map_or(0, Vec::len)));
    Value::Object(out)
}

/// a query with its database held against what the host has now, and its results
fn query_described(store: &Store, instance: &PluginInstance, query: &Value) -> Value {
    let result_list: Vec<Value> = result_store(instance).all().iter().filter(|one| one.get("owner") == query.get("id")).map(result_summary).collect();
    let mut out = query.clone();
    out["databaseFound"] = resource_resolve(store, query.get("database")).unwrap_or(Value::Null);
    out["resultLatest"] = result_list.iter().find(|one| !truthy(one.get("isKept"))).cloned().unwrap_or(Value::Null);
    out["resultKeptList"] = Value::Array(result_list.into_iter().filter(|one| truthy(one.get("isKept"))).collect());
    out
}

/// a query removed, with the result of its last run nobody kept; the results kept stay
pub fn query_remove(instance: &PluginInstance, rid: &str) -> Result<Value> {
    let out = query_folder(instance).remove(rid)?;
    result_store(instance).prune(rid, "");
    Ok(out)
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
        [kind, id] if kind == "result" => result_store(instance).update(id, &[("name", json!(name))]).map(|_| ()),
        _ => Err(invalid("nothing there can be renamed")),
    }
}

// ---------- a query run

/// python's str.strip(): its whitespace
fn py_strip(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_whitespace() || ('\u{1C}'..='\u{1F}').contains(&c))
}

fn problem_at(kind: &str, text: &str, line: usize, column: usize) -> Value {
    json!({ "level": "error", "kind": kind, "text": text, "offset": 0, "length": 0, "line": line, "column": column })
}

/// the FetchXML query a query is, with what keeps it from being one
pub fn query_fetch(store: &Store, query: &Value) -> Value {
    let text = query.get("text").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if py_strip(&text).is_empty() {
        return json!({ "isOk": false, "fetchXml": "", "table": "", "problemList": [problem_at("sql", "the query is empty", 1, 1)] });
    }
    if query.get("language").and_then(Value::as_str) == Some("fetchxml") {
        let fetch = match parse(py_strip(&text)) {
            Ok(fetch) => fetch,
            Err(error) => return json!({ "isOk": false, "fetchXml": "", "table": "", "problemList": [problem_at("fetchxml", &format!("the FetchXML is not well formed: {error}"), error.line, error.column + 1)] }),
        };
        let entity = if fetch.tag == "fetch" { fetch.find("entity") } else { None };
        let Some(name) = entity.and_then(|entity| entity.get("name")).filter(|name| !name.is_empty()) else {
            return json!({ "isOk": false, "fetchXml": "", "table": "", "problemList": [problem_at("fetchxml", "a FetchXML query is <fetch> holding an <entity name=\"…\">", 1, 1)] });
        };
        return json!({ "isOk": true, "fetchXml": py_strip(&text), "table": name.to_lowercase(), "problemList": [] });
    }
    // what was read of the database, for the translation (its tables and their primary keys); none when nothing
    // names one that is here
    let found = resource_resolve(store, query.get("database")).filter(|found| truthy(found.get("isFound")));
    let lookup = found.and_then(|found| dmt_sql2fetchxml::lookup::DatabaseLookup::new(store, text_at(&found, "id")).ok());
    let out = match &lookup {
        Some(lookup) => dmt_sql2fetchxml::translate::sql_translate(&text, lookup),
        None => dmt_sql2fetchxml::translate::sql_translate(&text, &dmt_sql2fetchxml::translate::NoLookup),
    };
    json!({
        "isOk": out["isOk"], "fetchXml": out["fetchXml"], "table": out.get("table").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")), "problemList": out["problemList"],
    })
}

/// the columns a FetchXML query names, in its order: [{ key, table, column, isAlias, aggregate? }]. A query
/// answering every column (all-attributes) names none here: its rows say them
fn column_key_list(fetch_xml: &str) -> Vec<Value> {
    let Ok(fetch) = parse(fetch_xml) else { return Vec::new() };
    let mut out = Vec::new();
    let mut count = 0;
    fn walk(el: &Element, alias: Option<&str>, count: &mut usize, out: &mut Vec<Value>) {
        let table = el.get("name").unwrap_or("").to_lowercase();
        for attribute in el.find_all("attribute") {
            let name = attribute.get("name").unwrap_or("").to_lowercase();
            let said = attribute.get("alias").filter(|said| !said.is_empty());
            let key = match (said, alias) {
                (Some(said), _) => said.to_string(),
                (None, None) => name.clone(),
                (None, Some(alias)) => format!("{alias}.{name}"),
            };
            let mut one = json!({ "key": key, "table": table, "column": name, "isAlias": said.is_some() });
            if let Some(aggregate) = attribute.get("aggregate").filter(|said| !said.is_empty()) {
                one["aggregate"] = json!(aggregate);
            }
            out.push(one);
        }
        for link in el.find_all("link-entity") {
            *count += 1;
            let alias = match link.get("alias").filter(|said| !said.is_empty()) {
                Some(said) => said.to_lowercase(),
                None => format!("{}{count}", link.get("name").unwrap_or("None").to_lowercase()),
            };
            walk(link, Some(&alias), count, out);
        }
    }
    if let Some(entity) = fetch.find("entity") {
        walk(entity, None, &mut count, &mut out);
    }
    out
}

/// the columns of a result: those the query names first, then what the rows answered beside them; each with what
/// was read of its column (its display name, its type) when the database was read
fn column_list_build(fetch_xml: &str, key_seen_list: &[String], table_by: &Map<String, Value>, root_table: &str) -> Vec<Value> {
    let named = column_key_list(fetch_xml);
    let by_key = |key: &str| named.iter().rev().find(|one| text_at(one, "key") == key);
    let alias_table = |alias: &str| {
        named.iter().rev().find(|one| text_at(one, "key").contains('.') && !truthy(one.get("isAlias")) && text_at(one, "key").split('.').next() == Some(alias)).map(|one| text_at(one, "table").to_string()).unwrap_or_default()
    };
    let mut order: Vec<String> = named.iter().map(|one| text_at(one, "key").to_string()).collect();
    order.extend(key_seen_list.iter().filter(|key| by_key(key).is_none()).cloned());
    let primary = table_by.get(root_table).and_then(|table| table.get("primaryId")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| format!("{root_table}id"));
    // the id of the row is answered whether asked for or not: last, unless the query names it
    if order.contains(&primary) && by_key(&primary).is_none() {
        order.retain(|key| *key != primary);
        order.push(primary.clone());
    }
    let mut seen: Vec<&String> = Vec::new();
    let mut out = Vec::new();
    for key in &order {
        if seen.contains(&key) {
            continue;
        }
        seen.push(key);
        let said = by_key(key);
        let (table, column) = match said {
            Some(said) => (text_at(said, "table").to_string(), text_at(said, "column").to_string()),
            None => match key.split_once('.') {
                Some((alias, column)) => (alias_table(alias), column.to_string()),
                None => (root_table.to_string(), key.clone()),
            },
        };
        let found = table_by.get(&table).map(|one| list_at(one, "columnList")).unwrap_or(&[]).iter().find(|one| text_at(one, "logical") == column).filter(|one| one.as_object().is_some_and(|map| !map.is_empty()));
        let mut one = json!({ "key": key, "label": key, "table": table, "column": column });
        if let Some(aggregate) = said.and_then(|said| said.get("aggregate")).filter(|one| truthy(Some(one))) {
            one["aggregate"] = aggregate.clone();
        }
        if let Some(found) = found {
            if let Some(name) = found.get("name").filter(|one| truthy(Some(one))) {
                one["name"] = name.clone();
            }
            if let Some(kind) = found.get("type").filter(|one| truthy(Some(one))) {
                if one.get("aggregate").is_none() {
                    one["type"] = kind.clone();
                }
            }
        }
        if !key_seen_list.contains(key) {
            one["isEmpty"] = json!(true);
        }
        out.push(one);
    }
    out
}

/// a run begun: the query frozen into a result, its rows read beside the call
fn query_run(store: &Store, instance: &PluginInstance, query: &Value, owner: &str, is_wait: bool) -> Result<Value> {
    let fetch = query_fetch(store, query);
    if !truthy(fetch.get("isOk")) {
        let problem = list_at(&fetch, "problemList").iter().find(|one| text_at(one, "level") == "error").map(|one| text_of(&one["text"])).unwrap_or_else(|| "the query cannot be run".into());
        return Err(invalid(format!("the query cannot be run: {problem}")));
    }
    let Some(database) = resource_resolve(store, query.get("database")) else { return Err(invalid("choose the database the query is asked of")) };
    if !truthy(database.get("isFound")) {
        return Err(invalid(text_of(&database["why"])));
    }
    let row_max = query.get("rowMax").and_then(Value::as_i64).unwrap_or(0);
    let mut frozen = Map::new();
    for key in ["name", "description", "language", "text", "rowMax"] {
        if let Some(value) = query.get(key).filter(|one| !one.is_null()) {
            frozen.insert(key.into(), value.clone());
        }
    }
    let mut body = Map::new();
    for (key, value) in [
        ("owner", json!(owner)),
        ("name", query.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("Query"))),
        ("query", Value::Object(frozen)),
        ("database", json!({ "type": "database", "id": database["id"], "name": database["name"] })),
        ("fetchXml", fetch["fetchXml"].clone()),
        ("table", fetch["table"].clone()),
        ("problemList", fetch["problemList"].clone()),
        ("rowCount", json!(0)),
        ("columnList", json!([])),
    ] {
        body.insert(key.into(), value);
    }
    let mut results = result_store(instance);
    let result = results.create(body)?;
    let rid = text_of(&result["id"]);
    if !owner.is_empty() {
        results.prune(owner, &rid);
    }
    let root = store.project.root.clone();
    let reference = query.get("database").cloned();
    let fetch_xml = text_of(&fetch["fetchXml"]);
    let table = text_of(&fetch["table"]);
    let work = Box::new(move |job: &mut Job| -> Result<Map<String, Value>> {
        let store = Store::open(dmt_core::project::Project::open(&root)?)?;
        let stop = Stop::new();
        let driver = database_driver(&store, reference.as_ref(), &stop)?;
        let failed = |error: dmt_driver::DriverError| dmt_base::error::Error::new(-1, error.message);
        let mut key_seen: Vec<String> = Vec::new();
        let (mut page, mut cookie, mut is_more) = (1, None::<String>, false);
        loop {
            job.cancel_check()?;
            let count = job.row_set("row")?.count as i64;
            let size = if row_max == 0 { PAGE_SIZE } else { (row_max - count).clamp(1, PAGE_SIZE) };
            let found = driver.fetch_page(&fetch_xml, page, size, cookie.as_deref()).map_err(failed)?;
            let row_set = job.row_set("row")?;
            for row in &found.row_list {
                if row_max != 0 && row_set.count as i64 >= row_max {
                    is_more = true;
                    break;
                }
                let value = row.get("value").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
                let text = row.get("text").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
                row_set.append(&json!({ "v": value, "t": text }))?;
                for key in value.as_object().into_iter().flatten().map(|(key, _)| key) {
                    if !key_seen.contains(key) {
                        key_seen.push(key.clone());
                    }
                }
            }
            let done = row_set.count;
            let mut said = json!({ "text": "reading rows", "done": done });
            if row_max != 0 {
                said["total"] = json!(row_max);
            }
            job.progress(said, false);
            if is_more || !found.is_more || found.row_list.is_empty() {
                break;
            }
            if row_max != 0 && done as i64 >= row_max {
                is_more = true;
                break;
            }
            page += 1;
            cookie = found.cookie.clone();
        }
        let row_count = job.row_set("row")?.count;
        let mut out = Map::new();
        out.insert("rowCount".into(), json!(row_count));
        out.insert("isMore".into(), json!(is_more));
        out.insert("columnList".into(), Value::Array(column_list_build(&fetch_xml, &key_seen, &database_table_by(&store, reference.as_ref()), &table)));
        Ok(out)
    });
    results.job_start(&rid, work, is_wait)
}

// ---------- the apis

macro_rules! entry {
    ($name:expr, $description:expr, $is_project:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: $is_project, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("plugin/query/home", "what an instance of the plugin Query holds: its queries (each with its database held against what is here), its results, and the databases a query can be asked of", true, [need("host"), need("instance")], api_home),
        entry!("plugin/query/get", "one query, with its database held against what is here and its results", true, [need("host"), need("instance"), need("id")], api_get),
        entry!("plugin/query/create", "a query made at once: an id of its own, a name of its own when none is given, a text to start from", true, [need("host"), need("instance"), may("name"), may("data")], api_create),
        entry!("plugin/query/update", "keys of a query replaced (null takes one away): its name, its text, what it is written in, its database (written as a reference: the id with the name it has now), the rows a run reads at most", true, [need("host"), need("instance"), need("id"), need("patch")], api_update),
        entry!("plugin/query/duplicate", "a copy of a query under an id of its own", true, [need("host"), need("instance"), need("id"), may("name")], api_duplicate),
        entry!("plugin/query/remove", "a query removed, with the result of its last run nobody kept; the results kept stay: each holds the query as it was", true, [need("host"), need("instance"), need("id")], api_remove),
        entry!("plugin/query/translate", "the FetchXML query a query is: of SQL its translation with the problems met (each with its place in the text), of FetchXML itself once it is well formed. Nothing is run", true, [need("host"), need("instance"), may("id"), may("query")], api_translate),
        entry!("plugin/query/run", "a query run on its database: the query kept (id), or as it is being written (query, with id naming the one it is a draft of). Answers its result, running: read it again (plugin/query/result/get) until its state is done, failed or cancelled; isWait: answered when it is over. The result of the run before of the same query that nobody kept is replaced", true, [need("host"), need("instance"), may("id"), may("query"), may("isWait")], api_run),
        entry!("plugin/query/result/list", "the results of an instance, the latest first: of one query (owner) or of all; isKept: those a person kept alone", true, [need("host"), need("instance"), may("owner"), may("isKept")], api_result_list),
        entry!("plugin/query/result/get", "one result: the query as it was when it ran, the database, the FetchXML sent, its state, its columns, how many rows", true, [need("host"), need("instance"), need("id")], api_result_get),
        entry!("plugin/query/result/rows", "rows of a result, a page of them: { rowList: [{ v: values, t: what is shown }], offset, total }", true, [need("host"), need("instance"), need("id"), may("offset"), may("limit")], api_result_rows),
        entry!("plugin/query/result/keep", "a result kept under a name: it stays, with the query as it was, until a person removes it", true, [need("host"), need("instance"), need("id"), may("name")], api_result_keep),
        entry!("plugin/query/result/remove", "a result removed: its rows and what it froze", true, [need("host"), need("instance"), need("id")], api_result_remove),
        entry!("plugin/query/result/cancel", "a running result stopped: what it read so far stays", true, [need("host"), need("instance"), need("id")], api_result_cancel),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn instance_of(store: &Store, param: &Value) -> Result<PluginInstance> {
    instance_get(&store.project, &text_param(param, "host")?, &text_param(param, "instance")?, PLUGIN_ID)
}

/// a reference to a database as a query writes it: the id, with the name it has now
fn database_written(store: &Store, body: &mut Map<String, Value>) -> Result<()> {
    if let Some(said) = body.get("database").filter(|one| truthy(Some(one))).cloned() {
        let reference = ref_check(Some(&said), "a reference")?.unwrap_or(Value::Null);
        body.insert("database".into(), resource_ref(store, "database", text_at(&reference, "id"))?);
    }
    Ok(())
}

fn api_home(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let query_list: Vec<Value> = query_folder(&instance).all().iter().map(|one| query_described(&store, &instance, one)).collect();
    Ok(json!({
        "instance": instance.describe(), "queryList": query_list, "resultList": result_store(&instance).all().iter().map(result_summary).collect::<Vec<_>>(),
        "databaseList": resource_list(&store, "database")?, "languageList": LANGUAGE_LIST, "rowMaxDefault": ROW_MAX_DEFAULT,
        "textDefault": { "sql": TEXT_SQL_DEFAULT, "fetchxml": TEXT_FETCHXML_DEFAULT },
    }))
}

fn api_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let found = query_folder(&instance).get(&text_param(param, "id")?)?;
    Ok(query_described(&store, &instance, &found))
}

fn api_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let mut body = match param_of(param, "data").filter(|one| truthy(Some(one))) {
        None => Map::new(),
        Some(Value::Object(map)) => map.clone(),
        Some(_) => return Err(invalid("the data of a query is a mapping of its keys")),
    };
    if !body.contains_key("language") {
        body.insert("language".into(), json!("sql"));
    }
    if !body.contains_key("text") {
        let text = match body.get("language").and_then(Value::as_str) {
            Some("sql") => TEXT_SQL_DEFAULT,
            Some("fetchxml") => TEXT_FETCHXML_DEFAULT,
            _ => "",
        };
        body.insert("text".into(), json!(text));
    }
    database_written(&store, &mut body)?;
    let made = query_folder(&instance).create(&Value::Object(body), &text_param(param, "name")?)?;
    Ok(query_described(&store, &instance, &made))
}

fn api_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let mut patch = match param_of(param, "patch").filter(|one| truthy(Some(one))) {
        None => Map::new(),
        Some(Value::Object(map)) => map.clone(),
        Some(_) => return Err(invalid("a change is a mapping of keys")),
    };
    database_written(&store, &mut patch)?;
    let written = query_folder(&instance).update(&text_param(param, "id")?, &Value::Object(patch))?;
    Ok(query_described(&store, &instance, &written))
}

fn api_duplicate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let made = query_folder(&instance).duplicate(&text_param(param, "id")?, &text_param(param, "name")?)?;
    Ok(query_described(&store, &instance, &made))
}

fn api_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    query_remove(&instance_of(&store, param)?, &text_param(param, "id")?)
}

/// the query a call works on: the one given as it is being written (put in its form), else the one kept
fn query_of(store: &Store, instance: &PluginInstance, param: &Value) -> Result<Value> {
    let id = param_of(param, "id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if let Some(given) = param_of(param, "query").filter(|one| !one.is_null()) {
        let Some(map) = given.as_object() else { return Err(invalid("a query is a mapping of its keys")) };
        let mut said = map.clone();
        said.insert("id".into(), json!(if id.is_empty() { "draft".to_string() } else { id }));
        return query_check(store, &Value::Object(said));
    }
    if id.is_empty() {
        return Err(invalid("name a query (id), or give one (query)"));
    }
    query_folder(instance).get(&id)
}

fn api_translate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    Ok(query_fetch(&store, &query_of(&store, &instance, param)?))
}

fn api_run(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let query = query_of(&store, &instance, param)?;
    let owner = param_of(param, "id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    query_run(&store, &instance, &query, &owner, truthy(param_of(param, "isWait")))
}

fn api_result_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let instance = instance_of(&store, param)?;
    let owner = param_of(param, "owner").filter(|one| !one.is_null()).map(text_of);
    let is_kept = param_of(param, "isKept").filter(|one| !one.is_null()).map(|one| truthy(Some(one)));
    let found: Vec<Value> = result_store(&instance)
        .all()
        .iter()
        .filter(|one| owner.as_ref().is_none_or(|owner| one.get("owner").map(text_of).as_deref() == Some(owner.as_str())) && is_kept.is_none_or(|kept| truthy(one.get("isKept")) == kept))
        .map(result_summary)
        .collect();
    Ok(json!({ "resultList": found }))
}

fn api_result_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).get(&text_param(param, "id")?)
}

fn api_result_rows(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let results = result_store(&instance_of(&store, param)?);
    let id = text_param(param, "id")?;
    let result = results.get(&id)?;
    let row_set = results.row_set(&id, "row")?;
    let number = |name: &str, default: i64| param_of(param, name).and_then(|one| one.as_i64().or_else(|| one.as_str().and_then(|text| text.trim().parse().ok()))).unwrap_or(default);
    let offset = number("offset", 0);
    let total = if text_at(&result, "state") != "running" { result.get("rowCount").and_then(Value::as_i64).unwrap_or(0) } else { row_set.count_read() as i64 };
    Ok(json!({ "rowList": row_set.page(offset, number("limit", 100)), "offset": offset.max(0), "total": total }))
}

fn api_result_keep(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).keep(&text_param(param, "id")?, &text_param(param, "name")?)
}

fn api_result_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).remove(&text_param(param, "id")?)
}

fn api_result_cancel(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    result_store(&instance_of(&store, param)?).job_cancel(&text_param(param, "id")?)
}
