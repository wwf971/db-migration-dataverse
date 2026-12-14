//! The apis of connections and pools answered in Rust, under the names, parameters and answers of
//! python's (`dmt/api/api_resource.py`, `dmt/api/api_pool.py`):
//!
//! ```text
//! connection/method/list, list, get, create, update, move, secret/set, remove
//! pool/list, get, create, update, remove, account/add
//! database/list, get, create, update, bind, move, remove, connection/add, connection/remove
//! ```
//!
//! What reaches a database (connection/test, a sign-in, the environments of an account) is api_reach.rs's;
//! what is read from one (its readings, its canvases) rust-migration's: a database answers the summaries of
//! its readings as the entry of the workspace object keeps them, and the first database/get of a database
//! whose option sets were listed before their scan made a canvas has rust-migration make that canvas
//! (hook.rs). Passed on: a database made with an API system named (python knows which of its drivers it has).

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use crate::project::project_of;
use crate::resource::Store;

/// what a form asks for each method and kind of authentication (python's METHOD_INFO, AUTH_INFO,
/// CONNECTION_OPTION_DEFAULT, answered as they are: tests.test_transport holds the two the same)
const METHOD_LIST_TEXT: &str = include_str!("connection_method.json");

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 23] = [
        ApiEntry { name: "database/list", description: "the databases of the project", is_project: true, param_list: &[], is_open: false, call: api_database_list },
        ApiEntry { name: "database/get", description: "one database. A list of option sets scanned before such a scan made a canvas is given its canvas now", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_database_get },
        ApiEntry {
            name: "database/create",
            description: "a new database; without id it is given one, without name a name of its own (Database 2). api:",
            is_project: true,
            param_list: const { &[may("id"), may("name"), may("description"), may("connection"), may("note"), may("api")] },
            is_open: false,
            call: api_database_create,
        },
        ApiEntry { name: "database/update", description: "keys of a database changed (null removes one); its API system is not one of them", is_project: true, param_list: const { &[need("id"), need("patch")] }, is_open: false, call: api_database_update },
        ApiEntry { name: "database/bind", description: "the connection a database is reached through by default: made the first of its connections (none: reached by nothing)", is_project: true, param_list: const { &[need("id"), may("connection")] }, is_open: false, call: api_database_bind },
        ApiEntry {
            name: "database/move",
            description: "a database put in another place among the databases of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the databases it passes), nothing else",
            is_project: true,
            param_list: const { &[need("id"), may("before"), may("after")] },
            is_open: false,
            call: api_database_move,
        },
        ApiEntry { name: "database/remove", description: "a database removed with its readings (off the lists of the workspace object, their files kept, marked deleted)", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_database_remove },
        ApiEntry { name: "database/connection/add", description: "more connections reaching a database (other accounts, another method); the first stays the one it is reached through by default", is_project: true, param_list: const { &[need("id"), need("connectionList")] }, is_open: false, call: api_database_connection_add },
        ApiEntry { name: "database/connection/remove", description: "a connection no longer reaching a database; refused while a pool of the database holds it", is_project: true, param_list: const { &[need("id"), need("connection")] }, is_open: false, call: api_database_connection_remove },
        ApiEntry { name: "connection/method/list", description: "the methods of reaching a database and the kinds of authentication, with what each asks", is_project: false, param_list: &[], is_open: false, call: api_connection_method_list },
        ApiEntry { name: "connection/list", description: "the connections of the project, without their secrets", is_project: true, param_list: &[], is_open: false, call: api_connection_list },
        ApiEntry { name: "connection/get", description: "one connection, without its secrets", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_connection_get },
        ApiEntry {
            name: "connection/create",
            description: "a new connection; its secrets, if given, go to the secret file. Without id it is given one,",
            is_project: true,
            param_list: const { &[may("id"), may("method"), may("url"), may("name"), may("description"), may("apiVersion"), may("auth"), may("option"), may("secret")] },
            is_open: false,
            call: api_connection_create,
        },
        ApiEntry { name: "connection/move", description: "a connection put in another place among the connections: right before one (before), right after one (after), or last; its rank changes, nothing else", is_project: true, param_list: const { &[need("id"), may("before"), may("after")] }, is_open: false, call: api_connection_move },
        ApiEntry { name: "connection/update", description: "keys of a connection changed: auth and option a key at a time (null removes one)", is_project: true, param_list: const { &[need("id"), need("patch")] }, is_open: false, call: api_connection_update },
        ApiEntry { name: "connection/secret/set", description: "secrets of a connection (password, clientSecret, token; refreshToken, which a sign-in writes) written to the secret file; empty removes one", is_project: true, param_list: const { &[need("id"), need("secret")] }, is_open: false, call: api_connection_secret_set },
        ApiEntry { name: "connection/remove", description: "a connection removed with its secrets; refused while a database is bound to it", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_connection_remove },
        ApiEntry { name: "pool/list", description: "the connection pools of the project", is_project: true, param_list: &[], is_open: false, call: api_pool_list },
        ApiEntry { name: "pool/get", description: "one pool, with its connections described (without their secrets)", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_pool_get },
        ApiEntry {
            name: "pool/create",
            description: "a pool of a database: { database, name?, connectionList?, workerPerConnection? }",
            is_project: true,
            param_list: const { &[need("database"), may("name"), may("description"), may("connectionList"), may("workerPerConnection"), may("id")] },
            is_open: false,
            call: api_pool_create,
        },
        ApiEntry {
            name: "pool/update",
            description: "the name, the description, the connections, the workers per connection of a pool",
            is_project: true,
            param_list: const { &[need("id"), may("name"), may("description"), may("connectionList"), may("workerPerConnection")] },
            is_open: false,
            call: api_pool_update,
        },
        ApiEntry { name: "pool/remove", description: "a pool removed; its connections stay", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_pool_remove },
        ApiEntry {
            name: "pool/account/add",
            description: "accounts added to a pool at once: a connection made for each, like a connection the pool or its database already has (template), with its own user and password",
            is_project: true,
            param_list: const { &[need("id"), need("accountList"), may("template")] },
            is_open: false,
            call: api_pool_account_add,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// a parameter of a mapping, an empty one when left out
fn map_param(param: &Value, name: &str) -> Result<Map<String, Value>> {
    match param_of(param, name) {
        None => Ok(Map::new()),
        Some(Value::Object(map)) => Ok(map.clone()),
        Some(_) => Err(invalid(format!("AttributeError: {name} is a mapping"))),
    }
}

fn text_or(param: &Value, name: &str, default: &str) -> Result<String> {
    match param.get(name) {
        None => Ok(default.to_string()),
        _ => text_param(param, name),
    }
}

fn api_database_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let list: Vec<Value> = store.database_list()?.into_iter().map(|one| store.database_view(one)).collect::<Result<_>>()?;
    Ok(json!({ "databaseList": list }))
}

fn api_database_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let id = text_param(param, "id")?;
    let mut database = store.database_get(&id)?;
    if store.choice_canvas_is_owed(&id)? {
        // the canvas of the option sets is made from their list by the migration (rust-migration), else by python
        let Some(adopt) = crate::hook::adopt_of() else { return Err(crate::api::pass_on("the canvas of the option sets is made from their list")) };
        adopt(&mut store, &id)?;
        store = Store::open(store.project.clone())?;
        database = store.database_get(&id)?;
    }
    store.database_view(database)
}

fn api_database_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    if !text_param(param, "api")?.is_empty() {
        return Err(crate::api::pass_on("an API system named: python knows which of its drivers it has"));
    }
    let mut store = store_of(ctx)?;
    let mut data = Map::new();
    for key in ["id", "name", "description", "note"] {
        data.insert(key.into(), json!(text_param(param, key)?));
    }
    let connection = text_param(param, "connection")?;
    if !connection.is_empty() {
        data.insert("connection".into(), json!(connection));
    }
    store.database_create(&data)
}

fn api_database_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    // the readings are named by the key of the database: nothing follows a new name
    store_of(ctx)?.database_update(&text_param(param, "id")?, &map_param(param, "patch")?)
}

fn api_database_bind(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.database_bind(&text_param(param, "id")?, &text_param(param, "connection")?)
}

fn api_database_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.database_move(&text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_database_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.database_remove(&text_param(param, "id")?)?;
    Ok(json!({}))
}

fn api_database_connection_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let list: Vec<String> = param_of(param, "connectionList").and_then(Value::as_array).into_iter().flatten().map(dmt_base::value::text_of).collect();
    store_of(ctx)?.database_connection_add(&text_param(param, "id")?, &list)
}

fn api_database_connection_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.database_connection_remove(&text_param(param, "id")?, &text_param(param, "connection")?)
}

fn api_connection_method_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    serde_json::from_str(METHOD_LIST_TEXT).map_err(|error| invalid(error.to_string()))
}

fn api_connection_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "connectionList": store_of(ctx)?.connection_list()? }))
}

fn api_connection_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.connection_get(&text_param(param, "id")?)
}

fn api_connection_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let mut data = Map::new();
    for (key, default) in [("id", ""), ("name", ""), ("description", ""), ("method", "webapi"), ("url", ""), ("apiVersion", "9.2")] {
        data.insert(key.into(), json!(text_or(param, key, default)?));
    }
    let auth = param_of(param, "auth").filter(|auth| dmt_base::value::truthy(Some(auth))).cloned().unwrap_or(json!({ "kind": "none" }));
    data.insert("auth".into(), auth);
    if let Some(option) = param_of(param, "option").filter(|option| dmt_base::value::truthy(Some(option))) {
        data.insert("option".into(), option.clone());
    }
    let made = store.connection_create(&data)?;
    match param_of(param, "secret").filter(|secret| dmt_base::value::truthy(Some(secret))) {
        Some(secret) => store.connection_secret_set(made["id"].as_str().unwrap_or(""), secret),
        None => Ok(made),
    }
}

fn api_connection_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.connection_move(&text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_connection_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.connection_update(&text_param(param, "id")?, &map_param(param, "patch")?)
}

fn api_connection_secret_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.connection_secret_set(&text_param(param, "id")?, param_of(param, "secret").unwrap_or(&Value::Null))
}

fn api_connection_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.connection_remove(&text_param(param, "id")?)?;
    Ok(json!({}))
}

fn api_pool_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "poolList": store_of(ctx)?.pool_list()? }))
}

fn api_pool_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let mut pool = store.pool_get(&text_param(param, "id")?)?;
    let detail: Vec<Value> = pool["connectionList"].as_array().cloned().unwrap_or_default().iter().map(|one| store.connection_get(one.as_str().unwrap_or(""))).collect::<Result<_>>()?;
    pool["connectionDetailList"] = Value::Array(detail);
    Ok(pool)
}

fn api_pool_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let mut data = Map::new();
    for key in ["id", "name", "description", "database"] {
        data.insert(key.into(), json!(text_param(param, key)?));
    }
    data.insert("connectionList".into(), param_of(param, "connectionList").cloned().filter(|value| dmt_base::value::truthy(Some(value))).unwrap_or(json!([])));
    data.insert("workerPerConnection".into(), param.get("workerPerConnection").cloned().unwrap_or(json!(1)));
    store.pool_create(&data)
}

fn api_pool_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let mut patch = Map::new();
    for key in ["name", "description", "connectionList", "workerPerConnection"] {
        patch.insert(key.into(), param.get(key).cloned().unwrap_or(Value::Null));
    }
    store.pool_update(&text_param(param, "id")?, &patch)
}

fn api_pool_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.remove("pool", &text_param(param, "id")?)?;
    Ok(json!({}))
}

/// accountList: [{ user, password?, name? }]. template: the connection each is made like (its method, url,
/// authentication, options); empty: the first of the pool, else of its database. A user the pool already
/// has a connection of is passed over. Answers { pool, createdList, skippedList }
fn api_pool_account_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let id = text_param(param, "id")?;
    let pool = store.pool_get(&id)?;
    let pool_connection_list: Vec<String> = pool["connectionList"].as_array().into_iter().flatten().filter_map(|one| one.as_str().map(str::to_string)).collect();
    let template = text_param(param, "template")?;
    let template_id = if !template.is_empty() {
        template
    } else if let Some(first) = pool_connection_list.first() {
        first.clone()
    } else {
        let database = store.read("database", pool["database"].as_str().unwrap_or(""))?;
        crate::resource::connection_list_of(&database).first().cloned().unwrap_or_default()
    };
    if template_id.is_empty() {
        return Err(invalid("the pool and its database have no connection yet to make the others like: add one first"));
    }
    let base = store.connection_raw(&template_id)?;
    let base_auth = base.get("auth").and_then(Value::as_object).cloned().unwrap_or_default();
    let mut have: Vec<String> = pool_connection_list.iter().map(|one| store.connection_raw(one).map(|raw| raw["auth"].get("user").map(dmt_base::value::text_of).unwrap_or_default().to_lowercase())).collect::<Result<_>>()?;
    let (mut created, mut skipped) = (Vec::new(), Vec::new());
    for account in param_of(param, "accountList").and_then(Value::as_array).cloned().unwrap_or_default() {
        let user = account.get("user").filter(|one| dmt_base::value::truthy(Some(one))).map(dmt_base::value::text_of).unwrap_or_default().trim().to_string();
        if user.is_empty() {
            return Err(invalid("an account names its user"));
        }
        if have.contains(&user.to_lowercase()) {
            skipped.push(user);
            continue;
        }
        have.push(user.to_lowercase());
        let mut record = Map::new();
        for key in ["method", "url", "apiVersion", "description"] {
            if let Some(value) = base.get(key).filter(|value| !value.is_null()) {
                record.insert(key.into(), value.clone());
            }
        }
        let mut auth: Map<String, Value> = base_auth.iter().filter(|(key, _)| !["password", "clientSecret", "token", "refreshToken"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        auth.insert("user".into(), json!(user));
        record.insert("auth".into(), Value::Object(auth));
        record.insert("option".into(), base.get("option").cloned().unwrap_or(json!({})));
        record.insert("name".into(), account.get("name").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(user)));
        // an account of a pool lies in the data folder of the pool: an example pool takes accounts of its instance
        record.insert("partition".into(), pool.get("partition").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!("real")));
        let made = store.connection_create(&record)?;
        let made_id = made["id"].as_str().unwrap_or("").to_string();
        if let Some(password) = account.get("password").filter(|one| dmt_base::value::truthy(Some(one))) {
            store.connection_secret_set(&made_id, &json!({ "password": password }))?;
        }
        created.push(made_id);
    }
    let mut connection_list = pool_connection_list.clone();
    connection_list.extend(created.iter().cloned());
    let mut patch = Map::new();
    patch.insert("connectionList".into(), json!(connection_list));
    let pool = store.pool_update(&id, &patch)?;
    Ok(json!({ "pool": pool, "createdList": created, "skippedList": skipped }))
}
