//! The apis of SQL to FetchXML answered in Rust (doc/s2f_impl.md#the-apis), named and described as python's
//! `dmt/api/api_sql2fetchxml.py` names them, so the pages cannot tell the two apart.

use serde_json::{Value, json};

use dmt_base::error::Result;
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::example::example_list;
use crate::lookup::DatabaseLookup;
use crate::runtime::runtime_list;
use crate::store::QueryStore;
use crate::translate::{NoLookup, sql_translate};

pub fn api_register(registry: &mut Registry) {
    dmt_core::hook::rename_add("sql2fetchxml", rename);
    let list = [
        ApiEntry {
            name: "sql2fetchxml/translate",
            description: "a SELECT statement as the FetchXML query asking for the same rows, with the problems of the translation; database: a database of the project whose names, as read last, are looked up",
            is_project: false,
            param_list: const { &[need("sql"), may("database")] },
            is_open: false,
            call: api_translate,
        },
        ApiEntry {
            name: "sql2fetchxml/example/list",
            description: "the examples a text can be filled with: of one target (fetchxml, csharp) or of both; the first of a target is what a new query of it starts with",
            is_project: false,
            param_list: const { &[may("target")] },
            is_open: false,
            call: api_example_list,
        },
        ApiEntry {
            name: "sql2fetchxml/runtime/list",
            description: "what a conversion runs on: each runtime with the language, the platform, the API of Dataverse and the packages, and their versions",
            is_project: false,
            param_list: const { &[] },
            is_open: false,
            call: api_runtime_list,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2csharp/convert",
            description: "T-SQL that ran on the SQL Server of the database (a statement, or a batch: variables, a text run by EXEC) as a C# program that reads Dataverse with FetchXML and computes the rest: the plan (reads and steps in the order they run), the files of the program, the problems of the conversion. name: what the program is called; option: sdk, isKeyedRead, isLinkMany, linkEntityMax, nameColumn, inputList (the variables given from outside the text); database: as for translate",
            is_project: false,
            param_list: const { &[need("sql"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2csharp_convert,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2csharp/export",
            description: "the program of a conversion written as a folder {dir}/{Name}: dir is a folder there is; files of the same names are replaced, nothing else is touched",
            is_project: false,
            param_list: const { &[need("sql"), need("dir"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2csharp_export,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2csharp/zip",
            description: "the program of a conversion as a zip of its folder, in base64",
            is_project: false,
            param_list: const { &[need("sql"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2csharp_zip,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2javascript/convert",
            description: "T-SQL that ran on the SQL Server of the database (a statement, or a batch: variables, a text run by EXEC) as a JavaScript program of Node.js that reads Dataverse with FetchXML through the Web API and computes the rest: the plan (the same as for C#), the files of the program, the problems of the conversion. name: what the program is called; option: runtime, isKeyedRead, isLinkMany, linkEntityMax, nameColumn, inputList (the variables given from outside the text); database: as for translate",
            is_project: false,
            param_list: const { &[need("sql"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2javascript_convert,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2javascript/export",
            description: "the JavaScript program of a conversion written as a folder {dir}/{Name}: dir is a folder there is; files of the same names are replaced, nothing else is touched",
            is_project: false,
            param_list: const { &[need("sql"), need("dir"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2javascript_export,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql2javascript/zip",
            description: "the JavaScript program of a conversion as a zip of its folder, in base64",
            is_project: false,
            param_list: const { &[need("sql"), may("name"), may("option"), may("database")] },
            is_open: false,
            call: api_tsql2javascript_zip,
        },
        ApiEntry {
            name: "sql2fetchxml/graph",
            description: "the queries kept, the T-SQL texts with their versions, their groups and the runtimes as a graph of their own root (/sql2fetchxml), in the form of project/graph",
            is_project: true,
            param_list: const { &[] },
            is_open: false,
            call: api_graph,
        },
        ApiEntry {
            name: "sql2fetchxml/query/list",
            description: "the queries kept, the T-SQL texts, and their groups",
            is_project: true,
            param_list: const { &[] },
            is_open: false,
            call: api_query_list,
        },
        ApiEntry {
            name: "sql2fetchxml/query/get",
            description: "a query with its text and its versions; version: the text of that version instead of the head",
            is_project: true,
            param_list: const { &[need("id"), may("version")] },
            is_open: false,
            call: api_query_get,
        },
        ApiEntry {
            name: "sql2fetchxml/query/create",
            description: "a query kept: its text (without one, the first example of its target), and what is said of it (name: the next free one when none is given; description, metadata: any JSON object, group, database; target: what it is written as, fetchxml, csharp or javascript; csharpOption, javascriptOption: the options of its conversion to a program; source: { tsql, version }, a version of a T-SQL text it takes its text from, frozen)",
            is_project: true,
            param_list: const { &[may("sql"), may("name"), may("description"), may("metadata"), may("group"), may("database"), may("target"), may("csharpOption"), may("javascriptOption"), may("source")] },
            is_open: false,
            call: api_query_create,
        },
        ApiEntry {
            name: "sql2fetchxml/query/update",
            description: "a query changed: sql (a new version when it differs from the head, with note), name, description, metadata, group, database, target, csharpOption, javascriptOption, source ({ tsql, version }: bound to that version; null: let go, the text of the version becoming its own); only what is given. A query bound has no sql of its own to change",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: true,
            call: api_query_update,
        },
        ApiEntry {
            name: "sql2fetchxml/query/remove",
            description: "a query removed",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_query_remove,
        },
        ApiEntry {
            name: "sql2fetchxml/query/version/list",
            description: "the versions of the text of a query, the latest first, the head marked",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_query_version_list,
        },
        ApiEntry {
            name: "sql2fetchxml/query/head/set",
            description: "the head of a query moved to one of its versions: its text from now on",
            is_project: true,
            param_list: const { &[need("id"), need("version")] },
            is_open: false,
            call: api_query_head_set,
        },
        ApiEntry {
            name: "sql2fetchxml/query/version/remove",
            description: "a version of a query removed for good: never its head, never its only one",
            is_project: true,
            param_list: const { &[need("id"), need("version")] },
            is_open: false,
            call: api_query_version_remove,
        },
        ApiEntry {
            name: "sql2fetchxml/group/create",
            description: "a group of one place, target: the queries written as fetchxml, csharp or javascript, or the T-SQL texts (tsql); a name (the next free one when none is given), a description",
            is_project: true,
            param_list: const { &[may("name"), may("description"), may("target")] },
            is_open: false,
            call: api_group_create,
        },
        ApiEntry {
            name: "sql2fetchxml/tree/move",
            description: "a query, a T-SQL text or a group (key: query:{id}, tsql:{id}, group:{id}) put at a place of its tree: parent (group:{id}; none: among the groups), right before another (before) or right after one (after), the last there with neither. Only its rank and, of a query or a text, its group change",
            is_project: true,
            param_list: const { &[need("key"), may("parent"), may("before"), may("after")] },
            is_open: false,
            call: api_tree_move,
        },
        ApiEntry {
            name: "sql2fetchxml/group/update",
            description: "a group changed: name, description",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: true,
            call: api_group_update,
        },
        ApiEntry {
            name: "sql2fetchxml/group/remove",
            description: "a group removed: what it holds stays, in no group",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_group_remove,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/list",
            description: "the T-SQL texts kept on their own, in the order of their tree",
            is_project: true,
            param_list: const { &[] },
            is_open: false,
            call: api_tsql_list,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/get",
            description: "a T-SQL text with the text of its head, or of version (its id, or v{number}); its versions, each with the queries bound to it",
            is_project: true,
            param_list: const { &[need("id"), may("version")] },
            is_open: false,
            call: api_tsql_get,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/create",
            description: "a T-SQL text made at once: sql (without one, the first example of a program), name (the next free one: T-SQL 1 ...), description, group; its version 1",
            is_project: true,
            param_list: const { &[may("sql"), may("name"), may("description"), may("group")] },
            is_open: false,
            call: api_tsql_create,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/update",
            description: "what is said of a T-SQL text: name, description, group; only what is given. Its text is saved with tsql/save",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: true,
            call: api_tsql_update,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/save",
            description: "the text of a T-SQL text saved: in place on its head while no query is bound to it; isNewVersion: as a new version (the next number), the only way once the head is frozen. note: of the version. Answers the text with saved (in-place, version, unchanged)",
            is_project: true,
            param_list: const { &[need("id"), need("sql"), may("isNewVersion"), may("note")] },
            is_open: false,
            call: api_tsql_save,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/head/set",
            description: "the head of a T-SQL text moved to one of its versions (its id, or v{number}): the text a new save starts from",
            is_project: true,
            param_list: const { &[need("id"), need("version")] },
            is_open: false,
            call: api_tsql_head_set,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/version/remove",
            description: "a version of a T-SQL text removed for good: only when no query is bound to it; never its head, never its only one",
            is_project: true,
            param_list: const { &[need("id"), need("version")] },
            is_open: false,
            call: api_tsql_version_remove,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/remove",
            description: "a T-SQL text removed: only when no query is bound to any of its versions",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_tsql_remove,
        },
        ApiEntry {
            name: "sql2fetchxml/tsql/from-query",
            description: "the text of a query kept as a T-SQL text of its own (its version 1), the query bound to it at once; name: the next free one when none is given",
            is_project: true,
            param_list: const { &[need("query"), may("name")] },
            is_open: false,
            call: api_tsql_from_query,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

/// a database given (left out, null or empty: none), its store opened
fn database_of(ctx: &ApiContext, param: &Value) -> Result<Option<(Store, String)>> {
    let Some(database) = param_of(param, "database").map(dmt_base::value::text_of).filter(|one| !one.is_empty()) else { return Ok(None) };
    Ok(Some((Store::open(project_of(ctx.project_root.as_deref())?)?, database)))
}

fn api_translate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let sql = text_param(param, "sql")?;
    match database_of(ctx, param)? {
        Some((store, database)) => Ok(sql_translate(&sql, &DatabaseLookup::new(&store, &database)?)),
        None => Ok(sql_translate(&sql, &NoLookup)),
    }
}

fn api_example_list(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    let target = param_of(param, "target").map(dmt_base::value::text_of);
    Ok(json!({ "exampleList": example_list(target.as_deref()) }))
}

fn api_runtime_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "runtimeList": runtime_list() }))
}

/// a conversion to a program of a language, the names of a database looked up when one is given
fn convert(ctx: &ApiContext, param: &Value, language: &str) -> Result<Value> {
    let sql = text_param(param, "sql")?;
    let name = param_of(param, "name").map(dmt_base::value::text_of).unwrap_or_default();
    let option = crate::convert::option_check(param_of(param, "option"), language)?;
    let writer: &dyn crate::convert::ProgramWriter = if language == "javascript" { &crate::javascript::JavascriptWriter } else { &crate::csharp::CsharpWriter };
    let out = match database_of(ctx, param)? {
        Some((store, database)) => crate::convert::program_convert(&sql, &name, option, &DatabaseLookup::new(&store, &database)?, Some(writer)).0,
        None => crate::convert::program_convert(&sql, &name, option, &NoLookup, Some(writer)).0,
    };
    Ok(out)
}

/// a conversion that must have converted: refused, with its errors, when it did not
fn converted(ctx: &ApiContext, param: &Value, language: &str) -> Result<Value> {
    let out = convert(ctx, param, language)?;
    if !dmt_base::value::truthy(out.get("isConverted")) {
        let said = dmt_base::value::list_at(&out, "problemList").iter().filter(|one| dmt_base::value::text_at(one, "level") == "error").map(|one| dmt_base::value::text_at(one, "text").to_string()).collect::<Vec<_>>().join("; ");
        let cut: String = said.chars().take(600).collect();
        return Err(dmt_base::error::invalid(format!("the T-SQL could not be converted: {cut}")));
    }
    Ok(out)
}

/// the files of a program written as the folder {dir}/{Name}: files of the same names are replaced, nothing else is touched
fn export(out: &Value, dir: &str) -> Result<Value> {
    let base = dmt_core::fileio::path_absolute(dir);
    if !base.is_dir() {
        return Err(dmt_base::error::invalid(format!("{dir} is not a folder there is")));
    }
    let name = dmt_base::value::text_at(out, "name").to_string();
    let root = base.join(&name);
    let file_list = dmt_base::value::list_at(out, "fileList");
    for file in file_list {
        let path = dmt_base::value::text_at(file, "path").split('/').fold(root.clone(), |path, part| path.join(part));
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent).map_err(|error| dmt_core::fileio::disk_error(parent, error))?;
        }
        std::fs::write(&path, crate::convert::file_bytes(file)).map_err(|error| dmt_core::fileio::disk_error(&path, error))?;
    }
    Ok(json!({ "dir": root.to_string_lossy(), "name": name, "fileCount": file_list.len() }))
}

/// the folder of a program as a zip, in base64
fn zip(out: &Value) -> Result<Value> {
    use base64::Engine;
    let name = dmt_base::value::text_at(out, "name").to_string();
    let entry_list: Vec<dmt_pack::write::ZipEntry> = dmt_base::value::list_at(out, "fileList")
        .iter()
        .map(|file| dmt_pack::write::ZipEntry::bytes(format!("{name}/{}", dmt_base::value::text_at(file, "path")), crate::convert::file_bytes(file)))
        .collect();
    let data = dmt_pack::write::zip_write(&entry_list)?;
    Ok(json!({ "fileName": format!("{name}.zip"), "mimeType": "application/zip", "base64": base64::engine::general_purpose::STANDARD.encode(data) }))
}

fn api_tsql2csharp_convert(ctx: &ApiContext, param: &Value) -> Result<Value> {
    convert(ctx, param, "csharp")
}

fn api_tsql2csharp_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    export(&converted(ctx, param, "csharp")?, &text_param(param, "dir")?)
}

fn api_tsql2csharp_zip(ctx: &ApiContext, param: &Value) -> Result<Value> {
    zip(&converted(ctx, param, "csharp")?)
}

fn api_tsql2javascript_convert(ctx: &ApiContext, param: &Value) -> Result<Value> {
    convert(ctx, param, "javascript")
}

fn api_tsql2javascript_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    export(&converted(ctx, param, "javascript")?, &text_param(param, "dir")?)
}

fn api_tsql2javascript_zip(ctx: &ApiContext, param: &Value) -> Result<Value> {
    zip(&converted(ctx, param, "javascript")?)
}

// ---------- the queries kept, the T-SQL texts, their groups and their tree (store.rs), the graph (graph.rs)

fn store_of(ctx: &ApiContext) -> Result<QueryStore> {
    Ok(QueryStore::open(project_of(ctx.project_root.as_deref())?))
}

/// a query, a T-SQL text or a group given another name by its path (dmt/core/resource_rename.py): Ok(false)
/// when the path is not one of them
fn rename(ctx: &ApiContext, part: &[String], name: &str) -> Result<bool> {
    let patch: serde_json::Map<String, Value> = [("name".to_string(), Value::String(name.to_string()))].into_iter().collect();
    match part.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
        ["sql2fetchxml", "query", id] => drop(store_of(ctx)?.query_update(id, &patch)?),
        ["sql2fetchxml", "tsql", id] => drop(store_of(ctx)?.tsql_update(id, &patch)?),
        ["sql2fetchxml", "group", id] => drop(store_of(ctx)?.group_update(id, &patch)?),
        _ => return Ok(false),
    }
    Ok(true)
}

/// a parameter of text that may be left out or null: None then
fn text_may(param: &Value, name: &str) -> Result<Option<String>> {
    match param_of(param, name) {
        None => Ok(None),
        Some(_) => text_param(param, name).map(Some),
    }
}

/// what is changed of a thing: every parameter but its id (python's `**patch`)
fn patch_of(param: &Value) -> serde_json::Map<String, Value> {
    let mut patch = param.as_object().cloned().unwrap_or_default();
    patch.remove("id");
    patch
}

fn api_graph(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    crate::graph::sql2fetchxml_graph(project_of(ctx.project_root.as_deref())?)
}

fn api_query_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let tsql_list = if store.has_object() { store.tsql_list() } else { Vec::new() };
    Ok(json!({ "queryList": store.query_list(), "groupList": store.group_list(), "tsqlList": tsql_list }))
}

fn api_query_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.query_get(&text_param(param, "id")?, text_may(param, "version")?.as_deref())
}

fn api_query_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    // a target left out is fetchxml; given as null it is null, and refused, as python refuses it
    let target = param.get("target").cloned().unwrap_or_else(|| json!("fetchxml"));
    store_of(ctx)?.query_create(
        param_of(param, "sql"),
        &text_param(param, "name")?,
        &text_param(param, "description")?,
        param_of(param, "metadata"),
        text_may(param, "group")?.as_deref(),
        text_may(param, "database")?.as_deref(),
        &target,
        param_of(param, "csharpOption"),
        param_of(param, "javascriptOption"),
        param_of(param, "source"),
    )
}

fn api_query_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.query_update(&text_param(param, "id")?, &patch_of(param))
}

fn api_query_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    store_of(ctx)?.query_remove(&id)?;
    Ok(json!({ "id": id }))
}

fn api_query_version_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    let version_list = store_of(ctx)?.version_list(&id)?;
    Ok(json!({ "id": id, "versionList": version_list }))
}

fn api_query_head_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.head_set(&text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_query_version_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.version_remove(&text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_group_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let target = param.get("target").cloned().unwrap_or_else(|| json!("fetchxml"));
    store_of(ctx)?.group_create(&text_param(param, "name")?, &text_param(param, "description")?, &target)
}

fn api_tree_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tree_move(&text_param(param, "key")?, text_may(param, "parent")?.as_deref(), text_may(param, "before")?.as_deref(), text_may(param, "after")?.as_deref())
}

fn api_group_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.group_update(&text_param(param, "id")?, &patch_of(param))
}

fn api_group_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    store_of(ctx)?.group_remove(&id)?;
    Ok(json!({ "id": id }))
}

fn api_tsql_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let tsql_list = if store.has_object() { store.tsql_list() } else { Vec::new() };
    Ok(json!({ "tsqlList": tsql_list }))
}

fn api_tsql_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_get(&text_param(param, "id")?, text_may(param, "version")?.as_deref())
}

fn api_tsql_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_create(param_of(param, "sql"), &text_param(param, "name")?, &text_param(param, "description")?, text_may(param, "group")?.as_deref())
}

fn api_tsql_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_update(&text_param(param, "id")?, &patch_of(param))
}

fn api_tsql_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_new_version = dmt_base::value::truthy(param_of(param, "isNewVersion"));
    store_of(ctx)?.tsql_save(&text_param(param, "id")?, param.get("sql").unwrap_or(&Value::Null), is_new_version, &text_param(param, "note")?)
}

fn api_tsql_head_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_head_set(&text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_tsql_version_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_version_remove(&text_param(param, "id")?, &text_param(param, "version")?)
}

fn api_tsql_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let id = text_param(param, "id")?;
    store_of(ctx)?.tsql_remove(&id)?;
    Ok(json!({ "id": id }))
}

fn api_tsql_from_query(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.tsql_from_query(&text_param(param, "query")?, &text_param(param, "name")?)
}
