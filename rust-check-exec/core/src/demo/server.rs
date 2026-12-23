//! The two simulated databases answered as the Dataverse Web API, inside the tool, on this machine
//! alone (127.0.0.1): `http://127.0.0.1:{port}/legacy` and `/cloud`, each a database a connection
//! file names by its url (doc/chk_impl_exec_tool_demo.md#the-simulated-web-api). The engine and the
//! driver reach it as they reach a real one, and do not know it is not: the demonstration changes
//! nothing of how a run works.
//!
//! It answers what the driver asks (driver/webapi.rs) and nothing more:
//!
//! ```text
//! WhoAmI, RetrieveVersion
//! EntityDefinitions(LogicalName='…')[/Attributes]           a table, its columns
//! {set}?$select&$orderby={id} asc&$top&$filter=…              rows in the order of the ids (SQL Server's),
//!                                                             after / from / before an id; rows by their ids
//! ```
//!
//! What a real one does besides, it does too, so that a person sees it: every answer takes its time,
//! the cloud recommends a parallelism on every answer (x-ms-dop-hint, 8: what auto workers follow), and one page of the contacts of the legacy side fails the first time it is asked (503), so that its
//! batch is tried again (the connection of that side asks a request once: connection option retryMax 1).
use percent_encoding::percent_decode_str;
use regex::Regex;
use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::sync::{Mutex, OnceLock};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::time::Duration;

use super::data::{Database, Table, World};
use crate::guid::guid_sort_key;

const FORMATTED_VALUE: &str = "OData.Community.Display.V1.FormattedValue";
/// the parallelism the simulated cloud recommends (x-ms-dop-hint), as Dataverse online does
const DOP_HINT_CLOUD: &str = "8";

/// how long an answer takes, in milliseconds: a database is not instant (the tests do not wait)
const LATENCY_META: u64 = if cfg!(test) { 0 } else { 20 };
const LATENCY_PAGE: u64 = if cfg!(test) { 2 } else { 250 };
const LATENCY_BY_ID: u64 = if cfg!(test) { 1 } else { 120 };

/// the rows of the legacy contacts whose batch fails once: those from this place in the order of ids
const FAIL_FROM: usize = 400;
const FAIL_TO: usize = 600;

/// The simulated Web API started: its port. Listened on 127.0.0.1 alone, a port the system gives.
///
/// HTTP/1.1 written here, a thread a connection, its requests one after the other while the client keeps
/// it: every worker of a run holds a connection of its own for the whole of an action, and each is
/// answered as soon as it asks. (A server whose threads are shared by connections makes the eighth
/// worker that connects at once wait for the first to let its connection go: tiny_http did, and the
/// request timed out.)
pub fn start(world: &'static World) -> std::io::Result<u16> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let port = listener.local_addr()?.port();
    std::thread::Builder::new().name("chkexec-demo-webapi".into()).spawn(move || {
        for stream in listener.incoming() {
            let Ok(stream) = stream else { continue };
            let _ = std::thread::Builder::new().name("chkexec-demo-connection".into()).spawn(move || connection_serve(world, stream));
        }
    })?;
    Ok(port)
}

fn reason_of(status: u16) -> &'static str {
    match status {
        200 => "OK",
        400 => "Bad Request",
        404 => "Not Found",
        405 => "Method Not Allowed",
        503 => "Service Unavailable",
        _ => "Status",
    }
}

/// one connection: its requests one after the other, until the client lets it go (or says nothing for
/// two minutes). The driver sends GET alone, with no body
fn connection_serve(world: &World, stream: TcpStream) {
    let trace = std::env::var_os("CHK_DEMO_TRACE").is_some();
    let _ = stream.set_nodelay(true);
    let _ = stream.set_read_timeout(Some(Duration::from_secs(120)));
    let Ok(read_half) = stream.try_clone() else { return };
    let mut reader = BufReader::new(read_half);
    let mut writer = stream;
    loop {
        let mut line = String::new();
        match reader.read_line(&mut line) {
            Ok(0) | Err(_) => return,
            Ok(_) => {}
        }
        let line = line.trim_end();
        if line.is_empty() {
            continue;
        }
        let mut part = line.split_whitespace();
        let (method, target) = (part.next().unwrap_or("").to_string(), part.next().unwrap_or("/").to_string());
        // the headers, to the empty line: whether the client lets the connection go after this one
        let (mut length, mut is_close) = (0usize, false);
        loop {
            let mut header = String::new();
            match reader.read_line(&mut header) {
                Ok(0) | Err(_) => return,
                Ok(_) => {}
            }
            let header = header.trim_end();
            if header.is_empty() {
                break;
            }
            if let Some((key, value)) = header.split_once(':') {
                match key.trim().to_ascii_lowercase().as_str() {
                    "content-length" => length = value.trim().parse().unwrap_or(0),
                    "connection" => is_close = value.trim().eq_ignore_ascii_case("close"),
                    _ => {}
                }
            }
        }
        if length > 0 {
            let mut body = vec![0u8; length.min(1 << 20)];
            if reader.read_exact(&mut body).is_err() {
                return;
            }
        }
        let started = std::time::Instant::now();
        let (status, body, latency) = if method == "GET" { answer(world, &target) } else { error(405, "0x80040216", "the simulated database answers GET alone", 0) };
        std::thread::sleep(Duration::from_millis(latency));
        let text = body.to_string();
        let mut head = format!(
            "HTTP/1.1 {status} {}\r\nContent-Type: application/json; odata.metadata=minimal; charset=utf-8\r\nOData-Version: 4.0\r\nContent-Length: {}\r\n",
            reason_of(status),
            text.len()
        );
        // the cloud is Dataverse online: it recommends a parallelism on every answer; the legacy side, a
        // server on premises, says none
        if target.starts_with("/cloud/") {
            head.push_str(&format!("x-ms-dop-hint: {DOP_HINT_CLOUD}\r\n"));
        }
        head.push_str(if is_close { "Connection: close\r\n\r\n" } else { "Connection: keep-alive\r\n\r\n" });
        let written = writer.write_all(head.as_bytes()).and_then(|_| writer.write_all(text.as_bytes())).and_then(|_| writer.flush());
        if trace {
            eprintln!("demo {} {status} in {} ms: {}", writer.peer_addr().map(|one| one.port()).unwrap_or(0), started.elapsed().as_millis(), &target[..target.len().min(90)]);
        }
        if written.is_err() || is_close {
            return;
        }
    }
}

fn error(status: u16, code: &str, message: &str, latency: u64) -> (u16, Value, u64) {
    (status, json!({ "error": { "code": code, "message": message } }), latency)
}

/// what a url is answered: (status, body, how long it takes)
pub fn answer(world: &World, url: &str) -> (u16, Value, u64) {
    let (path, query) = url.split_once('?').unwrap_or((url, ""));
    let path = percent_decode_str(path).decode_utf8_lossy().to_string();
    let mut part = path.trim_start_matches('/').splitn(5, '/');
    let database = match part.next() {
        Some("legacy") => &world.legacy,
        Some("cloud") => &world.cloud,
        _ => return error(404, "0x80040217", "no such database in the demonstration", LATENCY_META),
    };
    if part.next() != Some("api") || part.next() != Some("data") {
        return error(404, "0x80040217", "not a path of the Web API", LATENCY_META);
    }
    // a database answers the versions of the Web API up to its own (9.2 here), as a real one does: a later
    // one is no path of it
    let version = part.next().and_then(|said| said.strip_prefix('v')).and_then(|said| said.parse::<f64>().ok());
    if !version.is_some_and(|version| version <= 9.2) {
        return error(404, "0x8006088a", "Resource not found for the segment: this database does not answer that version of the Web API", LATENCY_META);
    }
    let rest = part.next().unwrap_or("");
    let param: HashMap<String, String> = query
        .split('&')
        .filter_map(|pair| pair.split_once('='))
        .map(|(key, value)| (percent_decode_str(key).decode_utf8_lossy().to_string(), percent_decode_str(value).decode_utf8_lossy().to_string()))
        .collect();
    match rest {
        "WhoAmI" => (200, json!({ "UserId": database.user_id, "BusinessUnitId": database.user_id, "OrganizationId": database.user_id }), LATENCY_META),
        "RetrieveVersion" => (200, json!({ "Version": "9.2.0.0 (simulated)" }), LATENCY_META),
        _ => {
            static DEFINITION: OnceLock<Regex> = OnceLock::new();
            let definition = DEFINITION.get_or_init(|| Regex::new(r"^EntityDefinitions\(LogicalName='([^']*)'\)(/Attributes)?$").unwrap());
            if let Some(found) = definition.captures(rest) {
                return definition_answer(database, &found[1], found.get(2).is_some());
            }
            match database.table_by_set(rest) {
                Some(table) => rows_answer(database, table, &param, url),
                None => error(404, "0x80060888", &format!("Resource not found for the segment '{rest}'."), LATENCY_META),
            }
        }
    }
}

fn definition_answer(database: &Database, logical: &str, is_attributes: bool) -> (u16, Value, u64) {
    let Some(table) = database.table_list.iter().find(|table| table.logical == logical) else {
        return error(404, "0x80040217", &format!("Could not find an entity with the name {logical}."), LATENCY_META);
    };
    if !is_attributes {
        return (200, json!({ "LogicalName": table.logical, "EntitySetName": table.entity_set, "PrimaryIdAttribute": table.primary_id, "PrimaryNameAttribute": table.primary_name }), LATENCY_META);
    }
    let mut value = vec![json!({ "LogicalName": table.primary_id, "AttributeType": "Uniqueidentifier", "IsValidForRead": true, "AttributeOf": null })];
    value.extend(table.column_list.iter().map(|column| json!({ "LogicalName": column.logical, "AttributeType": column.kind, "IsValidForRead": true, "AttributeOf": null })));
    (200, json!({ "value": value }), LATENCY_META)
}

/// a condition of $filter on the id, as the driver writes them: `{id} gt|ge|lt|eq {guid}`
struct Condition {
    op: String,
    key: String,
}

/// $filter: conditions joined by `and`, or by `or` (rows by their ids); None: a filter it does not read
fn filter_read(table: &Table, said: &str) -> Option<(bool, Vec<Condition>)> {
    let said = said.trim();
    if said.is_empty() {
        return Some((false, Vec::new()));
    }
    let is_or = said.contains(" or ");
    let mut out = Vec::new();
    for one in said.split(if is_or { " or " } else { " and " }) {
        let mut word = one.split_whitespace();
        let (field, op, value) = (word.next()?, word.next()?, word.next()?);
        if field != table.primary_id || !matches!(op, "gt" | "ge" | "lt" | "le" | "eq") {
            return None;
        }
        out.push(Condition { op: op.to_string(), key: guid_sort_key(value.trim_matches('\'')) });
    }
    Some((is_or, out))
}

fn holds(condition: &Condition, key: &str) -> bool {
    match condition.op.as_str() {
        "gt" => key > condition.key.as_str(),
        "ge" => key >= condition.key.as_str(),
        "lt" => key < condition.key.as_str(),
        "le" => key <= condition.key.as_str(),
        _ => key == condition.key,
    }
}

/// the first page of a batch of the legacy contacts from FAIL_FROM to FAIL_TO: failed every other time it is asked
fn is_failed_once(database: &Database, table: &Table, condition_list: &[Condition], url: &str) -> bool {
    if database.key != "legacy" || table.logical != "contact" || condition_list.iter().any(|one| one.op == "gt") {
        return false;
    }
    let Some(lo) = condition_list.iter().find(|one| one.op == "ge") else { return false };
    let position = table.key_list.partition_point(|key| key.as_str() < lo.key.as_str());
    if !(FAIL_FROM..FAIL_TO).contains(&position) {
        return false;
    }
    static ASKED: OnceLock<Mutex<HashMap<String, u64>>> = OnceLock::new();
    let mut asked = ASKED.get_or_init(Default::default).lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    let count = asked.entry(url.to_string()).or_insert(0);
    *count += 1;
    *count % 2 == 1
}

fn rows_answer(database: &Database, table: &Table, param: &HashMap<String, String>, url: &str) -> (u16, Value, u64) {
    let Some((is_or, condition_list)) = filter_read(table, param.get("$filter").map(String::as_str).unwrap_or("")) else {
        return error(400, "0x80060888", "the simulated database reads only the conditions on the id the tool writes", LATENCY_META);
    };
    let latency = if is_or { LATENCY_BY_ID } else { LATENCY_PAGE };
    if is_failed_once(database, table, &condition_list, url) {
        return error(503, "0x80044151", "The service is temporarily unavailable (simulated: the demonstration fails this page once).", latency);
    }
    let top = param.get("$top").and_then(|said| said.parse::<usize>().ok()).unwrap_or(5000).min(5000);
    let select: Vec<&str> = param.get("$select").map(|said| said.split(',').map(str::trim).filter(|one| !one.is_empty()).collect()).unwrap_or_default();
    let mut value = Vec::new();
    for (row, key) in table.row_list.iter().zip(&table.key_list) {
        let is_kept = if condition_list.is_empty() { true } else if is_or { condition_list.iter().any(|one| holds(one, key)) } else { condition_list.iter().all(|one| holds(one, key)) };
        if !is_kept {
            continue;
        }
        value.push(record_of(database, table, row, &select));
        if value.len() >= top {
            break;
        }
    }
    (200, json!({ "@odata.context": format!("$metadata#{}", table.entity_set), "value": value }), latency)
}

/// a row as the Web API answers it: the columns asked, a lookup as `_{column}_value` with the
/// primary name of the row it refers to as the formatted value of that
fn record_of(database: &Database, table: &Table, row: &Map<String, Value>, select: &[&str]) -> Value {
    let mut out = Map::new();
    let name_list: Vec<String> = if select.is_empty() {
        std::iter::once(table.primary_id.to_string()).chain(table.column_list.iter().map(|column| if column.refers.is_some() { format!("_{}_value", column.logical) } else { column.logical.to_string() })).collect()
    } else {
        select.iter().map(|one| one.to_string()).collect()
    };
    for name in name_list {
        let lookup = name.strip_prefix('_').and_then(|rest| rest.strip_suffix("_value")).and_then(|logical| table.column(logical)).filter(|column| column.refers.is_some());
        match lookup {
            Some(column) => {
                let value = row.get(column.logical).cloned().unwrap_or(Value::Null);
                if let (Some(id), Some(refers)) = (value.as_str(), column.refers) {
                    let referred = database.table(refers);
                    if let Some(index) = referred.by_id.get(&id.to_lowercase()) {
                        out.insert(format!("{name}@{FORMATTED_VALUE}"), referred.row_list[*index].get(referred.primary_name).cloned().unwrap_or(Value::Null));
                    }
                }
                out.insert(name, value);
            }
            None => {
                out.insert(name.clone(), row.get(&name).cloned().unwrap_or(Value::Null));
            }
        }
    }
    Value::Object(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::demo::data::world;

    #[test]
    fn rows_are_answered_as_the_driver_asks_them() {
        let world = world();
        let (status, body, _) = answer(world, "/legacy/api/data/v9.2/WhoAmI");
        assert_eq!(status, 200);
        assert!(body["UserId"].is_string());
        let (status, _, _) = answer(world, "/legacy/api/data/v9.2/EntityDefinitions(LogicalName=%27new_contract%27)");
        assert_eq!(status, 404, "the legacy side has no contracts");
        let (_, body, _) = answer(world, "/cloud/api/data/v9.2/EntityDefinitions%28LogicalName%3D%27contact%27%29/Attributes?$select=LogicalName");
        assert!(body["value"].as_array().unwrap().iter().any(|one| one["LogicalName"] == "parentcustomerid" && one["AttributeType"] == "Lookup"));
        // a page, and the next one after its last id
        let table = world.legacy.table("account");
        let (_, body, _) = answer(world, "/legacy/api/data/v9.2/accounts?$select=accountid,name&$orderby=accountid%20asc&$top=250");
        let page = body["value"].as_array().unwrap();
        assert_eq!(page.len(), 250);
        assert_eq!(page[0]["accountid"], table.row_list[0]["accountid"]);
        let last = page[249]["accountid"].as_str().unwrap();
        let (_, body, _) = answer(world, &format!("/legacy/api/data/v9.2/accounts?$select=accountid&$orderby=accountid%20asc&$top=500&$filter=accountid%20gt%20{last}"));
        assert_eq!(body["value"].as_array().unwrap().len(), 350);
        // rows by their ids, a lookup with the name of what it refers to
        let contact = &world.legacy.table("contact").row_list[7];
        let id = contact["contactid"].as_str().unwrap();
        let (_, body, _) = answer(world, &format!("/legacy/api/data/v9.2/contacts?$select=contactid,_parentcustomerid_value&$filter=contactid%20eq%20{id}%20or%20contactid%20eq%20{}", "00000000-0000-0000-0000-000000000000"));
        let found = &body["value"][0];
        assert_eq!(found["_parentcustomerid_value"], contact["parentcustomerid"]);
        assert!(found[format!("_parentcustomerid_value@{FORMATTED_VALUE}")].is_string());
    }

    #[test]
    fn one_page_of_the_legacy_contacts_fails_once() {
        let world = world();
        let table = world.legacy.table("contact");
        let lo = table.row_list[FAIL_FROM]["contactid"].as_str().unwrap();
        let url = format!("/legacy/api/data/v9.2/contacts?$select=contactid&$orderby=contactid%20asc&$top=200&$filter=contactid%20ge%20{lo}%20and%20contactid%20lt%20{}", table.row_list[FAIL_TO]["contactid"].as_str().unwrap());
        assert_eq!(answer(world, &url).0, 503);
        assert_eq!(answer(world, &url).0, 200);
        let other = format!("/legacy/api/data/v9.2/contacts?$select=contactid&$top=200&$filter=contactid%20ge%20{}", table.row_list[FAIL_TO]["contactid"].as_str().unwrap());
        assert_eq!(answer(world, &other).0, 200);
    }
}
