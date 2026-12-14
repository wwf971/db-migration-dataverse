//! The Dataverse Web API (OData v4, `{url}/api/data/v{apiVersion}/`), read as the other tools of
//! db-migration-tool read it (backend/dmt/driver/webapi.py), and read only:
//!
//! ```text
//! reading    GET {set}?$select&$filter=pk gt {last} and pk ge {lo} and pk lt {hi}&$orderby=pk asc&$top:
//!            a keyset scan in the order the database keeps ids; a lookup is read as _{logical}_value,
//!            its primary name as the formatted value of that when a rule wants it
//!            rows by their ids: 50 ids a request ($filter=pk eq a or pk eq b …)
//! metadata   EntityDefinitions(LogicalName='…') and its Attributes: whether a table is there, what
//!            its set and its id are called, which columns a row answers
//! limits     429 waits Retry-After; 5xx and the network back off; a 401 asks a new token once
//! ```
//!
//! A `Driver` is one worker's way to one database: it has its own http connection (an ntlm sign-in
//! is of the connection itself), and shares the account (`Connection`) with the other workers.

use reqwest::header::{HeaderMap, HeaderValue};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::error::Error as _;
use std::sync::Arc;
use std::sync::atomic::Ordering;
use std::time::Duration;

use super::auth::{Connection, ntlm_authenticate, ntlm_credentials, ntlm_negotiate};
use super::fetchxml::{FetchPage, MORE_RECORDS, PAGING_COOKIE, cookie_of, fetch_entity, fetch_paged, record_row};
use super::local::{Bound, LocalStore, local_folder_of, local_store_open};
use super::local_fetch;
use super::{DriverError, Stop};
use crate::ReadColumn;
use dmt_base::value::{Row, text_at};

const TRANSIENT_STATUS_LIST: [u16; 5] = [429, 500, 502, 503, 504];
/// the annotation of a value holding what the database shows for it: of a lookup, the primary name
/// of the record it refers to
const FORMATTED_VALUE: &str = "OData.Community.Display.V1.FormattedValue";
/// rows asked by their ids in one request
const ID_GROUP_SIZE: usize = 50;

/// a table as rows of it are asked
#[derive(Debug, Clone)]
pub struct TableRef {
    pub logical: String,
    pub entity_set: String,
    pub primary_id: String,
}

/// a table as the database itself says it is
#[derive(Debug, Clone)]
pub struct TableLive {
    pub logical: String,
    pub entity_set: String,
    pub primary_id: String,
    pub primary_name: String,
    /// its columns: logical name -> (attribute type, whether a row answers it)
    pub column_by: HashMap<String, (String, bool)>,
}

pub(crate) struct Answer {
    pub(crate) status: u16,
    pub(crate) header: HeaderMap,
    pub(crate) body: Vec<u8>,
}

impl Answer {
    pub(crate) fn text(&self) -> String {
        String::from_utf8_lossy(&self.body).to_string()
    }
}

/// what a request asks: its method, and what it sends
pub(crate) struct Ask<'a> {
    pub(crate) method: &'a str,
    pub(crate) body: Option<Vec<u8>>,
}

impl Ask<'_> {
    /// how a message says the request: GET and its path without the query; another method with its path
    fn said(&self, path: &str) -> String {
        if self.method == "GET" { format!("GET {}", path.split('?').next().unwrap_or(path)) } else { format!("{} {path}", self.method) }
    }
}

/// a way to the database of a connection, for one worker: the Web API, or a local database read in
/// the process (the method `local`: local.rs)
pub struct Driver {
    pub connection: Arc<Connection>,
    way: Way,
    stop: Stop,
    /// rows of one table read with one list of columns remembered (a table comparison keeps the rows it judged)
    recorder: Option<Arc<Recorder>>,
    /// the name of the set of each table in the Web API, asked once per table (a FetchXML query)
    entity_set_by: std::sync::Mutex<HashMap<String, String>>,
}

/// The rows of one table a driver answered with one list of columns, remembered by their id (lowercase) until they
/// are taken: what a batch read, kept with what became of each row. Anything else read through the driver (the ids
/// scanned to cut batches, the keys of the target) is not remembered
pub struct Recorder {
    logical: String,
    primary: String,
    read: Vec<ReadColumn>,
    row_by: std::sync::Mutex<Vec<(String, Row)>>,
}

impl Recorder {
    pub fn new(logical: &str, primary: &str, read: &[ReadColumn]) -> Arc<Recorder> {
        Arc::new(Recorder { logical: logical.to_string(), primary: primary.to_string(), read: read.to_vec(), row_by: std::sync::Mutex::new(Vec::new()) })
    }

    fn keep<'a>(&self, table: &TableRef, row_list: impl Iterator<Item = &'a Row>, column_list: &[ReadColumn]) {
        if table.logical != self.logical || column_list != self.read.as_slice() {
            return;
        }
        let Ok(mut by) = self.row_by.lock() else { return };
        for row in row_list {
            let Some(id) = row.get(&self.primary).filter(|one| !one.is_null()) else { continue };
            let id = dmt_base::value::text_of(id).to_lowercase();
            match by.iter_mut().find(|(one, _)| *one == id) {
                Some(found) => found.1 = row.clone(),
                None => by.push((id, row.clone())),
            }
        }
    }

    /// the rows remembered, and forgotten
    pub fn take(&self) -> Vec<(String, Row)> {
        self.row_by.lock().map(|mut by| std::mem::take(&mut *by)).unwrap_or_default()
    }
}

enum Way {
    Web { client: reqwest::blocking::Client, base: String, retry_max: u32 },
    Local(Arc<LocalStore>),
}

/// a text as part of a url: everything but letters, digits and `-._~/` escaped
pub(crate) fn quote(text: &str) -> String {
    let mut out = String::with_capacity(text.len() * 3);
    for byte in text.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'.' | b'_' | b'~' | b'/') {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

/// a text as python's quote(text, safe='') writes it into a url: all but letters, digits and _.-~ escaped
fn quote_all(text: &str) -> String {
    quote(text).replace('/', "%2F")
}

/// an error with what caused it, as one line: a refused certificate or an unreachable proxy says so
fn error_chain(error: &reqwest::Error) -> String {
    let mut text = error.to_string();
    let mut source = error.source();
    while let Some(cause) = source {
        let said = cause.to_string();
        if !text.contains(&said) {
            text.push_str(": ");
            text.push_str(&said);
        }
        source = cause.source();
    }
    text
}

pub(crate) fn error_of_answer(answer: &Answer, what: &str) -> DriverError {
    let text = answer.text();
    let mut code = String::new();
    let mut message: String = text.chars().take(500).collect();
    if let Ok(body) = serde_json::from_str::<Value>(&text) {
        let error = &body["error"];
        if error.is_object() {
            code = text_at(error, "code").to_string();
            if !text_at(error, "message").is_empty() {
                message = text_at(error, "message").to_string();
            }
        }
    }
    DriverError { code, is_transient: TRANSIENT_STATUS_LIST.contains(&answer.status), ..DriverError::new(format!("{what}: {message}"), answer.status) }
}

impl Driver {
    /// a way to the database of a connection, for one worker. stop: asked before every request
    pub fn new(connection: Arc<Connection>, stop: Stop) -> Result<Driver, DriverError> {
        let config = &connection.config;
        if config.method == "local" {
            if config.url.is_empty() {
                return Err(DriverError::new("a local connection names the folder of its database as its url", 400));
            }
            let store = local_store_open(&local_folder_of(&config.url))?;
            return Ok(Driver { connection, way: Way::Local(store), stop, recorder: None, entity_set_by: Default::default() });
        }
        let timeout = config.option_f64("timeoutSec", 60.0).clamp(1.0, 3600.0);
        // a database on this machine is never asked through a proxy of the system: Windows itself
        // never sends a loopback address to one, while the http client would (the simulated databases
        // of the demonstration, a mock Web API of a test)
        let is_loopback = reqwest::Url::parse(&config.url)
            .ok()
            .and_then(|url| url.host_str().map(|host| host.trim_matches(['[', ']']).to_string()))
            .is_some_and(|host| host.eq_ignore_ascii_case("localhost") || host.parse::<std::net::IpAddr>().is_ok_and(|ip| ip.is_loopback()));
        let builder = if is_loopback { reqwest::blocking::Client::builder().no_proxy() } else { reqwest::blocking::Client::builder() };
        let client = builder
            .timeout(Duration::from_secs_f64(timeout))
            .connect_timeout(Duration::from_secs_f64(timeout.min(30.0)))
            // one connection kept: an ntlm sign-in is of the connection, and the next request goes on it
            .pool_max_idle_per_host(1)
            .http1_only()
            .user_agent("db-migration-tool check-exec")
            .build()
            .map_err(|error| DriverError::new(format!("the http client could not be made: {}", error_chain(&error)), 0))?;
        Ok(Driver {
            way: Way::Web {
                base: format!("{}/api/data/v{}/", config.url.trim_end_matches('/'), config.api_version),
                retry_max: config.option_f64("retryMax", 4.0).clamp(1.0, 20.0) as u32,
                client,
            },
            connection,
            stop,
            recorder: None,
            entity_set_by: Default::default(),
        })
    }

    /// the driver remembering the rows of one table read with one list of columns
    pub fn record(mut self, recorder: Arc<Recorder>) -> Driver {
        self.recorder = Some(recorder);
        self
    }

    fn keep<'a>(&self, table: &TableRef, row_list: impl Iterator<Item = &'a Row>, column_list: &[ReadColumn]) {
        if let Some(recorder) = &self.recorder {
            recorder.keep(table, row_list, column_list);
        }
    }

    pub fn name(&self) -> &str {
        &self.connection.config.name
    }

    /// the local database it reads, when it is one
    pub fn local(&self) -> Option<&Arc<LocalStore>> {
        match &self.way {
            Way::Local(store) => Some(store),
            Way::Web { .. } => None,
        }
    }

    /// another way to the same database, for another worker: an http connection of its own
    pub fn worker(&self) -> Result<Driver, DriverError> {
        Driver::new(Arc::clone(&self.connection), self.stop.clone())
    }

    pub fn stop(&self) -> &Stop {
        &self.stop
    }

    // ---------- transport

    /// the http client, the root of the Web API, how many times a request is made: of a way over http alone
    pub(crate) fn web(&self) -> Result<(&reqwest::blocking::Client, &str, u32), DriverError> {
        match &self.way {
            Way::Web { client, base, retry_max } => Ok((client, base, *retry_max)),
            Way::Local(store) => Err(DriverError::new(format!("{} is a local database: it has no Web API to ask", store.folder.display()), 400)),
        }
    }

    fn url_of(base: &str, path: &str) -> String {
        if path.starts_with("http://") || path.starts_with("https://") { path.to_string() } else { format!("{base}{path}") }
    }

    fn send_once(&self, ask: &Ask, path: &str, header: &[(&str, &str)], authorization: Option<&str>) -> Result<Answer, DriverError> {
        let (client, base, _) = self.web()?;
        let method = reqwest::Method::from_bytes(ask.method.as_bytes()).map_err(|_| DriverError::new(format!("no http method {}", ask.method), 0))?;
        let mut request = client.request(method, Self::url_of(base, path)).header("OData-MaxVersion", "4.0").header("OData-Version", "4.0").header("Accept", "application/json");
        if let Some(body) = &ask.body {
            request = request.body(body.clone());
        }
        for (key, value) in header {
            request = request.header(*key, *value);
        }
        if let Some(value) = authorization {
            let mut value = HeaderValue::from_str(value).map_err(|_| DriverError::new("the authorization of the connection holds characters a header cannot", 401))?;
            value.set_sensitive(true);
            request = request.header("Authorization", value);
        }
        let short = ask.said(path);
        let answer = request.send().map_err(|error| DriverError::transient(format!("{short}: {}", error_chain(&error)), 0))?;
        let status = answer.status().as_u16();
        let header = answer.headers().clone();
        // read whole, whatever the status: a connection is only used again once its answer was read
        let body = answer.bytes().map_err(|error| DriverError::transient(format!("{short}: the answer broke off: {}", error_chain(&error)), 0))?;
        Ok(Answer { status, header, body: body.to_vec() })
    }

    /// the handshake of ntlm, made on the connection a 401 came from: negotiate, the challenge of
    /// the server, authenticate. The connection is signed in from then on
    fn ntlm_handshake(&self, ask: &Ask, path: &str, header: &[(&str, &str)], first: Answer) -> Result<Answer, DriverError> {
        let offered: Vec<String> = first.header.get_all("www-authenticate").iter().filter_map(|value| value.to_str().ok()).map(str::to_string).collect();
        let scheme = if offered.iter().any(|value| value.to_ascii_lowercase().starts_with("ntlm")) {
            "NTLM"
        } else if offered.iter().any(|value| value.to_ascii_lowercase().starts_with("negotiate")) {
            "Negotiate"
        } else {
            return Ok(first);
        };
        let Some(password) = self.connection.secret_get("password") else {
            return Err(DriverError::new("the connection has no password (auth ntlm)", 401));
        };
        let credentials = ntlm_credentials(&self.connection.config, &password);
        let second = self.send_once(ask, path, header, Some(&format!("{scheme} {}", ntlm_negotiate()?)))?;
        if second.status != 401 {
            return Ok(second);
        }
        let challenge = second
            .header
            .get_all("www-authenticate")
            .iter()
            .filter_map(|value| value.to_str().ok())
            .find_map(|value| value.get(..scheme.len()).filter(|head| head.eq_ignore_ascii_case(scheme)).map(|_| value[scheme.len()..].trim().to_string()))
            .filter(|challenge| !challenge.is_empty());
        let Some(challenge) = challenge else {
            return Err(DriverError::new("the server did not answer the ntlm negotiation with a challenge (the connection may not have been kept between the two requests: a proxy between)", 401));
        };
        let third = self.send_once(ask, path, header, Some(&format!("{scheme} {}", ntlm_authenticate(&challenge, &credentials)?)))?;
        if third.status == 401 {
            return Err(DriverError::new(format!("the server refused the user and password of {} (ntlm)", credentials.username), 401));
        }
        Ok(third)
    }

    fn request_once(&self, ask: &Ask, path: &str, header: &[(&str, &str)]) -> Result<Answer, DriverError> {
        self.stop.check()?;
        self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
        let authorization = self.connection.authorization()?;
        let mut answer = self.send_once(ask, path, header, authorization.as_deref())?;
        if answer.status == 401 && self.connection.config.auth_kind() == "ntlm" {
            answer = self.ntlm_handshake(ask, path, header, answer)?;
        }
        let short = ask.said(path);
        if answer.status == 401 && self.connection.token_refresh()? {
            return Err(DriverError::transient(format!("{short}: 401, the token was asked again"), 401));
        }
        if TRANSIENT_STATUS_LIST.contains(&answer.status) {
            let mut error = DriverError::transient(format!("{short}: {} {}", answer.status, answer.text().chars().take(200).collect::<String>()), answer.status);
            if answer.status == 429 {
                self.connection.stat.throttled.fetch_add(1, Ordering::Relaxed);
                error.retry_after = answer.header.get("retry-after").and_then(|value| value.to_str().ok()).and_then(|value| value.trim().parse::<f64>().ok()).map(|seconds| seconds.max(0.0));
            }
            return Err(error);
        }
        Ok(answer)
    }

    /// a GET, asked again while it fails for a reason that passes, at most retryMax times
    fn request(&self, path: &str, header: &[(&str, &str)]) -> Result<Answer, DriverError> {
        self.send(&Ask { method: "GET", body: None }, path, header)
    }

    /// a request, asked again while it fails for a reason that passes, at most retryMax times
    pub(crate) fn send(&self, ask: &Ask, path: &str, header: &[(&str, &str)]) -> Result<Answer, DriverError> {
        let retry_max = self.web()?.2;
        let mut attempt = 0u32;
        loop {
            attempt += 1;
            match self.request_once(ask, path, header) {
                Ok(answer) => return Ok(answer),
                Err(error) => {
                    if error.is_stopped {
                        return Err(error);
                    }
                    if !error.is_transient || attempt >= retry_max {
                        self.connection.stat.failed.fetch_add(1, Ordering::Relaxed);
                        return Err(error);
                    }
                    // a little apart each time, so the workers of one account do not all come back at once
                    let jitter = 0.75 + 0.5 * (std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|now| now.subsec_nanos()).unwrap_or(0) as f64 / 1e9);
                    let wait = error.retry_after.map(|seconds| seconds.min(600.0)).unwrap_or_else(|| (0.5 * 2f64.powi(attempt as i32 - 1)).min(30.0) * jitter);
                    self.connection.stat.retried.fetch_add(1, Ordering::Relaxed);
                    self.connection.stat.wait_add(wait);
                    self.stop.wait(wait)?;
                }
            }
        }
    }

    /// the JSON a path answers; None when there is nothing there (404)
    pub fn get_json(&self, path: &str, header: &[(&str, &str)]) -> Result<Option<Value>, DriverError> {
        let answer = self.request(path, header)?;
        let short = path.split('?').next().unwrap_or(path).to_string();
        if answer.status == 404 {
            return Ok(None);
        }
        if answer.status >= 400 {
            return Err(error_of_answer(&answer, &format!("GET {path}")));
        }
        serde_json::from_slice(&answer.body).map(Some).map_err(|error| DriverError::new(format!("GET {short}: the answer is no JSON ({error}): {}", answer.text().chars().take(200).collect::<String>()), answer.status))
    }

    /// every value a path answers, page after page
    pub fn get_all(&self, path: &str, header: &[(&str, &str)]) -> Result<Vec<Value>, DriverError> {
        let mut out = Vec::new();
        let mut next = Some(path.to_string());
        while let Some(path) = next {
            let Some(mut data) = self.get_json(&path, header)? else { break };
            next = data.get("@odata.nextLink").and_then(Value::as_str).filter(|link| !link.is_empty()).map(str::to_string);
            if let Some(Value::Array(list)) = data.get_mut("value").map(Value::take) {
                out.extend(list);
            }
        }
        Ok(out)
    }

    // ---------- reads

    /// who the connection reaches the database as: { userId, organizationId, businessUnitId, version }
    pub fn who_am_i(&self) -> Result<Value, DriverError> {
        if let Way::Local(store) = &self.way {
            self.stop.check()?;
            self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
            return Ok(store.who_am_i());
        }
        let answer = self.request("WhoAmI", &[])?;
        if answer.status >= 400 && answer.status != 404 {
            return Err(error_of_answer(&answer, "GET WhoAmI"));
        }
        // the parallelism the database recommends for its environment (Dataverse online says it on
        // every answer; an on-premises server says nothing): what auto workers follow (throughput.rs)
        let hint = answer.header.get("x-ms-dop-hint").and_then(|value| value.to_str().ok()).and_then(|value| value.trim().parse::<usize>().ok()).filter(|hint| *hint > 0);
        self.connection.dop_hint_set(hint);
        let data: Value = if answer.status == 404 { json!({}) } else { serde_json::from_slice(&answer.body).unwrap_or_else(|_| json!({})) };
        if text_at(&data, "UserId").is_empty() {
            return Err(DriverError::new(format!("{} did not answer who the connection is (WhoAmI): is it the url of a Dataverse database?", self.connection.config.url), 404));
        }
        let version = match self.get_json("RetrieveVersion", &[]) {
            Ok(Some(said)) => text_at(&said, "Version").to_string(),
            Ok(None) => String::new(),
            Err(error) if error.is_stopped => return Err(error),
            Err(_) => String::new(),
        };
        Ok(json!({ "userId": data["UserId"], "organizationId": data["OrganizationId"], "businessUnitId": data["BusinessUnitId"], "version": version, "url": self.connection.config.url, "dopHint": hint }))
    }

    /// a table as the database says it is; None when it has no such table
    pub fn table_live(&self, logical: &str) -> Result<Option<TableLive>, DriverError> {
        if let Way::Local(store) = &self.way {
            self.stop.check()?;
            return Ok(store.table_live(logical));
        }
        let root = format!("EntityDefinitions(LogicalName='{}')", quote(logical));
        let Some(definition) = self.get_json(&format!("{root}?$select=LogicalName,EntitySetName,PrimaryIdAttribute,PrimaryNameAttribute"), &[])? else {
            return Ok(None);
        };
        let mut column_by = HashMap::new();
        for attribute in self.get_all(&format!("{root}/Attributes?$select=LogicalName,AttributeType,IsValidForRead,AttributeOf"), &[])? {
            let name = text_at(&attribute, "LogicalName");
            if name.is_empty() {
                continue;
            }
            column_by.insert(name.to_string(), (text_at(&attribute, "AttributeType").to_string(), attribute.get("IsValidForRead") != Some(&Value::Bool(false))));
        }
        Ok(Some(TableLive {
            logical: logical.to_string(),
            entity_set: text_at(&definition, "EntitySetName").to_string(),
            primary_id: text_at(&definition, "PrimaryIdAttribute").to_string(),
            primary_name: text_at(&definition, "PrimaryNameAttribute").to_string(),
            column_by,
        }))
    }

    pub(crate) fn select_of(table: &TableRef, column_list: &[ReadColumn]) -> String {
        let mut name_list: Vec<String> = vec![table.primary_id.clone()];
        for column in column_list {
            let name = if column.is_lookup { format!("_{}_value", column.logical) } else { column.logical.clone() };
            if column.logical != table.primary_id && !name_list.contains(&name) {
                name_list.push(name);
            }
        }
        name_list.join(",")
    }

    pub(crate) fn row_of(table: &TableRef, record: &Value, column_list: &[ReadColumn]) -> Row {
        let mut row = Row::new();
        row.insert(table.primary_id.clone(), record.get(&table.primary_id).cloned().unwrap_or(Value::Null));
        for column in column_list {
            let key = if column.is_lookup { format!("_{}_value", column.logical) } else { column.logical.clone() };
            row.insert(column.logical.clone(), record.get(&key).cloned().unwrap_or(Value::Null));
            if column.is_name_wanted {
                row.insert(lookup_name_key(&column.logical), record.get(&format!("{key}@{FORMATTED_VALUE}")).cloned().unwrap_or(Value::Null));
            }
        }
        row
    }

    /// the name of what a lookup refers to is an annotation of its value, sent when asked for
    pub(crate) fn read_header(column_list: &[ReadColumn]) -> Vec<(&'static str, String)> {
        if column_list.iter().any(|column| column.is_name_wanted) { vec![("Prefer", format!("odata.include-annotations=\"{FORMATTED_VALUE}\""))] } else { Vec::new() }
    }

    /// rows in the order of the primary id as the database orders it, after an id, within [lo, hi)
    pub fn row_page(&self, table: &TableRef, column_list: &[ReadColumn], after: Option<&str>, page_size: usize, lo: Option<&str>, hi: Option<&str>) -> Result<Vec<Row>, DriverError> {
        let row_list = self.row_page_read(table, column_list, after, page_size, lo, hi)?;
        self.keep(table, row_list.iter(), column_list);
        Ok(row_list)
    }

    fn row_page_read(&self, table: &TableRef, column_list: &[ReadColumn], after: Option<&str>, page_size: usize, lo: Option<&str>, hi: Option<&str>) -> Result<Vec<Row>, DriverError> {
        if let Way::Local(store) = &self.way {
            return self.local_read(|| store.row_page(table, column_list, after, page_size, Bound::Range(lo, hi)));
        }
        let key = &table.primary_id;
        let mut condition: Vec<String> = Vec::new();
        if let Some(after) = after.filter(|id| !id.is_empty()) {
            condition.push(format!("{key} gt {after}"));
        }
        if let Some(lo) = lo.filter(|id| !id.is_empty()) {
            condition.push(format!("{key} ge {lo}"));
        }
        if let Some(hi) = hi.filter(|id| !id.is_empty()) {
            condition.push(format!("{key} lt {hi}"));
        }
        let mut path = format!("{}?$select={}&$orderby={key}%20asc&$top={page_size}", table.entity_set, Self::select_of(table, column_list));
        if !condition.is_empty() {
            path.push_str(&format!("&$filter={}", quote(&condition.join(" and "))));
        }
        let header = Self::read_header(column_list);
        let header: Vec<(&str, &str)> = header.iter().map(|(key, value)| (*key, value.as_str())).collect();
        let data = self.get_json(&path, &header)?.unwrap_or_else(|| json!({}));
        let record_list = data.get("value").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]);
        self.connection.stat.row_read.fetch_add(record_list.len() as u64, Ordering::Relaxed);
        Ok(record_list.iter().map(|record| Self::row_of(table, record, column_list)).collect())
    }

    /// rows whose ids lie from `from` to `to`, both in, in the order the database keeps ids, after an id:
    /// the rows of a target a page of the source finds by the same id are among them (a page of ids in
    /// one request, not 50 ids a request)
    pub fn row_page_between(&self, table: &TableRef, column_list: &[ReadColumn], after: Option<&str>, from: &str, to: &str, page_size: usize) -> Result<Vec<Row>, DriverError> {
        let row_list = self.row_page_between_read(table, column_list, after, from, to, page_size)?;
        self.keep(table, row_list.iter(), column_list);
        Ok(row_list)
    }

    fn row_page_between_read(&self, table: &TableRef, column_list: &[ReadColumn], after: Option<&str>, from: &str, to: &str, page_size: usize) -> Result<Vec<Row>, DriverError> {
        if let Way::Local(store) = &self.way {
            return self.local_read(|| store.row_page(table, column_list, after, page_size, Bound::Between(from, to)));
        }
        let key = &table.primary_id;
        let mut condition = vec![format!("{key} ge {from}"), format!("{key} le {to}")];
        if let Some(after) = after.filter(|id| !id.is_empty()) {
            condition.push(format!("{key} gt {after}"));
        }
        let path = format!("{}?$select={}&$orderby={key}%20asc&$top={page_size}&$filter={}", table.entity_set, Self::select_of(table, column_list), quote(&condition.join(" and ")));
        let header = Self::read_header(column_list);
        let header: Vec<(&str, &str)> = header.iter().map(|(key, value)| (*key, value.as_str())).collect();
        let data = self.get_json(&path, &header)?.unwrap_or_else(|| json!({}));
        let record_list = data.get("value").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]);
        self.connection.stat.row_read.fetch_add(record_list.len() as u64, Ordering::Relaxed);
        Ok(record_list.iter().map(|record| Self::row_of(table, record, column_list)).collect())
    }

    /// rows by their ids, { id (lowercased): row }; what is not found is absent
    pub fn row_get_many(&self, table: &TableRef, id_list: &[String], column_list: &[ReadColumn]) -> Result<HashMap<String, Row>, DriverError> {
        let found = self.row_get_many_read(table, id_list, column_list)?;
        self.keep(table, found.values(), column_list);
        Ok(found)
    }

    fn row_get_many_read(&self, table: &TableRef, id_list: &[String], column_list: &[ReadColumn]) -> Result<HashMap<String, Row>, DriverError> {
        if let Way::Local(store) = &self.way {
            self.stop.check()?;
            self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
            let found = store.row_get_many(table, id_list, column_list)?;
            self.connection.stat.row_read.fetch_add(found.len() as u64, Ordering::Relaxed);
            return Ok(found);
        }
        let mut out = HashMap::new();
        let key = &table.primary_id;
        let header = Self::read_header(column_list);
        let header: Vec<(&str, &str)> = header.iter().map(|(key, value)| (*key, value.as_str())).collect();
        for group in id_list.chunks(ID_GROUP_SIZE) {
            let condition: Vec<String> = group.iter().map(|id| format!("{key} eq {id}")).collect();
            let path = format!("{}?$select={}&$filter={}", table.entity_set, Self::select_of(table, column_list), quote(&condition.join(" or ")));
            let record_list = self.get_all(&path, &header)?;
            self.connection.stat.row_read.fetch_add(record_list.len() as u64, Ordering::Relaxed);
            for record in &record_list {
                let row = Self::row_of(table, record, column_list);
                let id = row.get(key).and_then(Value::as_str).unwrap_or("").to_lowercase();
                out.insert(id, row);
            }
        }
        Ok(out)
    }
}

impl Driver {
    // ---------- a FetchXML query (fetchxml.rs)

    /// the name of the set of a table in the Web API, asked once per table
    fn entity_set_of(&self, logical: &str) -> Result<String, DriverError> {
        if let Some(found) = self.entity_set_by.lock().unwrap_or_else(|poison| poison.into_inner()).get(logical) {
            return Ok(found.clone());
        }
        let data = self.get_json(&format!("EntityDefinitions(LogicalName='{}')?$select=EntitySetName", quote(logical)), &[])?.unwrap_or_else(|| json!({}));
        let Some(name) = data.get("EntitySetName").and_then(Value::as_str).filter(|name| !name.is_empty()) else {
            return Err(DriverError::new(format!("no table {logical} in this database"), 404));
        };
        self.entity_set_by.lock().unwrap_or_else(|poison| poison.into_inner()).insert(logical.to_string(), name.to_string());
        Ok(name.to_string())
    }

    /// one page of what a FetchXML query answers: { rowList: [{ value, text }], isMore, cookie }
    pub fn fetch_page(&self, fetch_xml: &str, page: i64, page_size: i64, cookie: Option<&str>) -> Result<FetchPage, DriverError> {
        if let Way::Local(store) = &self.way {
            self.stop.check()?;
            self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
            let found = local_fetch::fetch_run(store, &fetch_paged(fetch_xml, page, page_size, None)?)?;
            self.connection.stat.row_read.fetch_add(found.row_list.len() as u64, Ordering::Relaxed);
            return Ok(FetchPage { row_list: found.row_list, is_more: found.is_more, cookie: None });
        }
        let entity_set = self.entity_set_of(&fetch_entity(fetch_xml)?)?;
        let text = fetch_paged(fetch_xml, page, page_size, cookie)?;
        let data = self.get_json(&format!("{entity_set}?fetchXml={}", quote_all(&text)), &[("Prefer", "odata.include-annotations=\"*\"")])?.unwrap_or_else(|| json!({}));
        let record_list = data.get("value").and_then(Value::as_array).cloned().unwrap_or_default();
        self.connection.stat.row_read.fetch_add(record_list.len() as u64, Ordering::Relaxed);
        Ok(FetchPage {
            row_list: record_list.iter().map(|record| record_row(record.as_object().unwrap_or(&serde_json::Map::new()))).collect(),
            is_more: data.get(MORE_RECORDS) == Some(&Value::Bool(true)),
            cookie: cookie_of(data.get(PAGING_COOKIE)),
        })
    }

    /// a page of a local database, counted as a request is
    fn local_read(&self, read: impl FnOnce() -> Result<Vec<Row>, DriverError>) -> Result<Vec<Row>, DriverError> {
        self.stop.check()?;
        self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
        let page = read()?;
        self.connection.stat.row_read.fetch_add(page.len() as u64, Ordering::Relaxed);
        Ok(page)
    }
}

/// the key under which a row carries the name of what a lookup refers to
pub fn lookup_name_key(logical: &str) -> String {
    format!("{logical}@name")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_url_part_is_escaped() {
        assert_eq!(quote("new_id gt 3f2a-1 and x eq 'a b'"), "new_id%20gt%203f2a-1%20and%20x%20eq%20%27a%20b%27");
    }

    #[test]
    fn what_is_asked_of_a_row() {
        let table = TableRef { logical: "new_a".into(), entity_set: "new_as".into(), primary_id: "new_aid".into() };
        let column_list = vec![
            ReadColumn { logical: "new_name".into(), is_lookup: false, is_name_wanted: false },
            ReadColumn { logical: "new_areaid".into(), is_lookup: true, is_name_wanted: true },
            ReadColumn { logical: "new_aid".into(), is_lookup: false, is_name_wanted: false },
        ];
        assert_eq!(Driver::select_of(&table, &column_list), "new_aid,new_name,_new_areaid_value");
        let record = json!({ "new_aid": "A1", "new_name": "x", "_new_areaid_value": "B2", "_new_areaid_value@OData.Community.Display.V1.FormattedValue": "North" });
        let row = Driver::row_of(&table, &record, &column_list);
        assert_eq!(row["new_areaid"], "B2");
        assert_eq!(row["new_areaid@name"], "North");
        assert_eq!(row["new_aid"], "A1");
    }
}
