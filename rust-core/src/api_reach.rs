//! What reaches a database through a connection, answered in Rust under the names, parameters and answers of
//! python's (`dmt/api/api_resource.py`, the actions of `dmt/core/message.py`, `dmt/driver/api_system.py`):
//!
//! ```text
//! api/system/list                    the API systems: built in, each available when a driver speaks it
//! connection/test                    who the connection is (WhoAmI) and the version of the database
//! connection/signin/start, poll      a sign-in with a Microsoft account (entra-user): the device code flow
//! connection/environment/list        the environments the account sees, the url settled where no person need choose
//! connection.test, pool.test         the message actions of a connection and of a pool (message.rs declares them)
//! ```

use serde_json::{Value, json};
use std::sync::Arc;
use std::time::Instant;

use dmt_base::error::{Result, external, invalid};
use dmt_base::value::text_at;
use dmt_driver::auth::{Connection, DISCOVERY_DEFAULT, environment_find, environment_hint_of};
use dmt_driver::webapi::Driver;
use dmt_driver::{DriverError, Stop};

use crate::api::{ApiContext, ApiEntry, Registry, need, text_param};
use crate::connect::{connection_of, driver_of_connection, reached_here};
use crate::project::project_of;
use crate::resource::Store;

/// the API systems (python's API_SYSTEM_LIST): id, name, description, what it can do, why it is not available
const API_SYSTEM_LIST: [(&str, &str, &str, &[&str]); 5] = [
    (
        "webapi",
        "Dataverse Web API",
        "OData v4 over HTTP ({url}/api/data/v9.2/), which the online database and an on-premises one (8.0 and later) both expose.",
        &["table names in one request", "global option sets", "the schema of a table", "keyset reads", "writes in $batch requests"],
    ),
    (
        "local",
        "Local database",
        "A folder holding a schema and its rows (sqlite), behaving as a Dataverse database does where a migration meets it: for rehearsals and tests.",
        &["table names", "global option sets", "the schema of a table", "keyset reads", "writes"],
    ),
    ("sdk-dotnet", ".NET SDK (Organization Service)", "The SOAP organization service through the .NET SDK (IOrganizationService): what XrmToolBox speaks, and the only way into a database older than 8.0.", &[]),
    ("tds", "TDS endpoint (SQL, read-only)", "The SQL endpoint of an online database: reads in SQL, no writes.", &[]),
    ("sqlserver", "SQL Server (filtered views)", "The SQL Server of an on-premises database, read through its filtered views: fast reads where the Web API is slow or missing.", &[]),
];

/// the methods a driver speaks here
const METHOD_AVAILABLE_LIST: [&str; 2] = ["webapi", "local"];

/// the API systems, each saying whether a driver speaks it
pub fn api_system_list() -> Vec<Value> {
    API_SYSTEM_LIST
        .iter()
        .map(|(id, name, description, capability_list)| {
            let is_available = METHOD_AVAILABLE_LIST.contains(id);
            let mut one = json!({ "id": id, "name": name, "description": description, "capabilityList": capability_list, "isBuiltIn": true, "isAvailable": is_available });
            if !is_available {
                one["reason"] = json!("no driver yet");
            }
            one
        })
        .collect()
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 5] = [
        ApiEntry { name: "api/system/list", description: "the API systems the tool can speak to a database: built in, each available when a driver speaks it", is_project: false, param_list: &[], is_open: false, call: api_api_system_list },
        ApiEntry { name: "connection/test", description: "who the connection is (WhoAmI) and the version of the database", is_project: true, param_list: const { &[need("id")] }, is_open: false, call: api_connection_test },
        ApiEntry {
            name: "connection/signin/start",
            description: "a sign-in with a Microsoft account, started (auth entra-user): a code to type on Microsoft's page.",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_connection_signin_start,
        },
        ApiEntry {
            name: "connection/signin/poll",
            description: "{ status: pending } until the person has signed in; then the refresh token is stored as a secret",
            is_project: true,
            param_list: const { &[need("id"), need("deviceCode")] },
            is_open: false,
            call: api_connection_signin_poll,
        },
        ApiEntry {
            name: "connection/environment/list",
            description: "the environments the Microsoft account of a connection sees ({ id, organizationId, name, url, … }),",
            is_project: true,
            param_list: const { &[need("id")] },
            is_open: false,
            call: api_connection_environment_list,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
    crate::hook::action_bind("connection.test", action_connection_test, Some(ready_connection));
    crate::hook::action_bind("pool.test", action_pool_test, Some(ready_pool));
}

fn api_api_system_list(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "apiList": api_system_list() }))
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// who a connection is, as python's driver says it: { userId, organizationId, businessUnitId?, version, method, url };
/// what the driver refused said in its words
fn who_of(driver: &Driver) -> std::result::Result<Value, DriverError> {
    let mut who = driver.who_am_i()?;
    if driver.local().is_none() {
        who.as_object_mut().map(|one| one.remove("dopHint"));
        who["method"] = json!("webapi");
    }
    Ok(who)
}

/// who a connection is: what keeps it from being opened, or what the database refused, said as python's action says it
fn who_am_i(store: &Store, connection_id: &str) -> Result<Value> {
    let driver = driver_of_connection(store, connection_id, &Stop::new())?;
    who_of(&driver).map_err(|error| external(error.message))
}

fn api_connection_test(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let id = text_param(param, "id")?;
    let driver = driver_of_connection(&store, &id, &Stop::new())?;
    let start = Instant::now();
    // a database that does not answer the version of the Web API the connection says is asked the others: the
    // one it answers is said with the refusal
    let mut who = who_of(&driver).map_err(|error| {
        let hint = connection_of(&store, &id).ok().map(Arc::new).and_then(|connection| {
            dmt_driver::webapi::api_version_probe(&connection, &error).map(|found| dmt_driver::webapi::api_version_hint(&connection.config.api_version, &found))
        });
        external(format!("the connection {id} failed: {}{}", error.message, hint.unwrap_or_default()))
    })?;
    who["elapsedMs"] = json!(start.elapsed().as_millis() as i64);
    Ok(who)
}

/// the connection of a Microsoft account (auth entra-user), refused for any other
fn entra_connection(store: &Store, id: &str) -> Result<Connection> {
    let raw = store.connection_raw(id)?;
    if raw.get("auth").map(|auth| text_at(auth, "kind")) != Some("entra-user") {
        return Err(invalid("only a connection of a Microsoft account (auth entra-user) signs in and has environments to choose from"));
    }
    connection_of(store, id)
}

fn api_connection_signin_start(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let connection = entra_connection(&store, &text_param(param, "id")?)?;
    let url = connection.config.url.clone();
    // no database named yet: the sign-in is for the discovery service, which says what there is
    let resource = if !url.is_empty() && environment_hint_of(&url).is_empty() {
        url
    } else {
        Some(text_at(&connection.config.auth, "discovery")).filter(|said| !said.is_empty()).unwrap_or(DISCOVERY_DEFAULT).to_string()
    };
    connection.signin_start_for(&resource).map_err(|error| external(error.message))
}

fn api_connection_signin_poll(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let id = text_param(param, "id")?;
    let connection = entra_connection(&store, &id)?;
    let Some(body) = connection.signin_poll_body(&text_param(param, "deviceCode")?).map_err(|error| external(error.message))? else {
        return Ok(json!({ "status": "pending" }));
    };
    let refresh_token = text_at(&body, "refresh_token");
    if refresh_token.is_empty() {
        return Err(external("Microsoft gave no refresh token: the app signed in as does not allow offline_access"));
    }
    store.connection_secret_set(&id, &json!({ "refreshToken": refresh_token }))?;
    let mut out = json!({ "status": "done" });
    for (key, value) in environment_settle(&mut store, &id)?.as_object().into_iter().flatten() {
        out[key] = value.clone();
    }
    Ok(out)
}

/// what the account sees, and the url of the connection set from it where that needs no person: the
/// environment the connection named by an id, or the only one there is. { connection, environmentList }
fn environment_settle(store: &mut Store, id: &str) -> Result<Value> {
    let connection = connection_of(store, id)?;
    let environment_list = connection.environment_list().map_err(|error| external(error.message))?;
    // what the sign-in wrote (a newer refresh token) is read again
    let raw = store.connection_raw(id)?;
    let url = text_at(&Value::Object(raw), "url").to_string();
    let hint = environment_hint_of(&url);
    if !hint.is_empty() {
        let found = environment_find(&environment_list, &hint).map_err(|error| external(error.message))?;
        store.connection_update(id, json!({ "url": found["url"] }).as_object().unwrap_or(&Default::default()))?;
    } else if url.is_empty() && environment_list.len() == 1 {
        store.connection_update(id, json!({ "url": environment_list[0]["url"] }).as_object().unwrap_or(&Default::default()))?;
    }
    let store = Store::open(store.project.clone())?;
    Ok(json!({ "connection": store.connection_get(id)?, "environmentList": environment_list }))
}

fn api_connection_environment_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let id = text_param(param, "id")?;
    entra_connection(&store, &id)?;
    environment_settle(&mut store, &id)
}

// ---------- the message actions

fn ready_connection(ctx: &ApiContext, target: &str, _param: &Value) -> Result<()> {
    let store = store_of(ctx)?;
    match store.connection_raw(target.split('/').nth(2).unwrap_or("")) {
        Ok(raw) => reached_here(&Value::Object(raw)),
        // not found: said in the reply, as python says it
        Err(_) => Ok(()),
    }
}

fn ready_pool(ctx: &ApiContext, target: &str, _param: &Value) -> Result<()> {
    let store = store_of(ctx)?;
    let Ok(pool) = store.pool_get(target.split('/').nth(2).unwrap_or("")) else { return Ok(()) };
    for connection in pool["connectionList"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        if let Ok(raw) = store.connection_raw(connection) {
            reached_here(&Value::Object(raw))?;
        }
    }
    Ok(())
}

/// who the connection is (WhoAmI) and the version of the database
fn action_connection_test(ctx: &ApiContext, target: &str, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let id = target.split('/').nth(2).unwrap_or("");
    let start = Instant::now();
    let mut who = who_am_i(&store, id)?;
    who["elapsedMs"] = json!(start.elapsed().as_millis() as i64);
    Ok(json!({ "title": "The connection answers", "content": [{ "type": "component", "name": "connection-identity", "data": who }] }))
}

/// WhoAmI through each connection of the pool, side by side: which accounts answer, as whom
fn action_pool_test(ctx: &ApiContext, target: &str, _param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let pool = store.pool_get(target.split('/').nth(2).unwrap_or(""))?;
    let connection_list: Vec<String> = pool["connectionList"].as_array().into_iter().flatten().filter_map(Value::as_str).map(str::to_string).collect();
    let one = |connection_id: &String| -> Value {
        let record = store.connection_get(connection_id).unwrap_or_else(|_| json!({}));
        let mut row = json!({ "id": connection_id, "name": record.get("name").cloned().unwrap_or(Value::Null), "user": record.get("auth").map(|auth| text_at(auth, "user")).unwrap_or("") });
        let start = Instant::now();
        match who_am_i(&store, connection_id) {
            Ok(who) => {
                // a local database has no accounts: everything answers as its one user
                let user_id = if text_at(&who, "method") == "local" { Value::Null } else { who.get("userId").cloned().unwrap_or(Value::Null) };
                row["status"] = json!("ok");
                row["userId"] = user_id;
                row["url"] = who.get("url").cloned().unwrap_or(Value::Null);
            }
            Err(error) => {
                row["status"] = json!("error");
                row["error"] = json!(error.message);
            }
        }
        row["elapsedMs"] = json!(start.elapsed().as_millis() as i64);
        row
    };
    let row_list: Vec<Value> = std::thread::scope(|scope| {
        let handle_list: Vec<_> = connection_list.iter().map(|connection_id| scope.spawn(move || one(connection_id))).collect();
        handle_list.into_iter().map(|handle| handle.join().unwrap_or_else(|_| json!({ "status": "error", "error": "the test of the connection stopped" }))).collect()
    });
    let failed = row_list.iter().filter(|row| row["status"] != "ok").count();
    // every account must be an account of its own: two connections answering as one user share its limits
    let user_of = |row: &Value| row.get("userId").and_then(Value::as_str).filter(|one| !one.is_empty()).map(str::to_string);
    let shared = row_list.iter().filter(|row| user_of(row).is_some_and(|user| row_list.iter().filter(|other| user_of(other).as_deref() == Some(user.as_str())).count() > 1)).count();
    let title = format!("{} of {} connections answer", row_list.len() - failed, row_list.len());
    Ok(json!({ "status": if failed > 0 { "error" } else { "ok" }, "title": title, "content": [{ "type": "component", "name": "pool-test", "data": { "rowList": row_list, "sharedCount": shared } }] }))
}
