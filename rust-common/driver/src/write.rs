//! What the migration writes, and what it asks to find what is there already (`backend/dmt/driver/webapi.py`
//! writes, row_find, count; `local.py`; `base.py` result_ok, result_error): a record created, updated, an N:N
//! association made. A write answers a result per operation, never an error:
//!
//! ```text
//! { ok: true, id, status, isTransient: false, isExisting? }     written (isExisting: it was there already)
//! { ok: false, status, code, error, isTransient }               refused
//! ```
//!
//! The Web API is written a $batch at a time (requestPerBatch, useBatchRequest), what is refused for a reason
//! that passes sent again; a local database a row at a time, with what Dataverse checks of a write.

use serde_json::{Map, Value, json};
use std::sync::atomic::Ordering;

use super::DriverError;
use super::local::guid_new;
use super::webapi::{Ask, Driver, TableRef, quote};
use crate::ReadColumn;
use dmt_base::value::{Row, py_str, text_at, truthy};

/// the codes a database refuses a duplicate by: what is written is there already
pub const CODE_DUPLICATE_LIST: [&str; 2] = ["0x80040237", "0x80060892"];
const TRANSIENT_STATUS_LIST: [u16; 5] = [429, 500, 502, 503, 504];

pub fn result_ok(id: Value, status: u16, is_existing: bool) -> Value {
    let mut out = json!({ "ok": true, "id": id, "status": status, "isTransient": false });
    if is_existing {
        out["isExisting"] = json!(true);
    }
    out
}

pub fn result_error(error: &DriverError) -> Value {
    json!({ "ok": false, "status": error.status, "code": error.code, "error": error.message, "isTransient": error.is_transient })
}

/// a value as an OData literal names it
fn odata_literal(value: &Value, is_guid: bool) -> String {
    match value {
        Value::Null => "null".into(),
        Value::Bool(flag) => (if *flag { "true" } else { "false" }).into(),
        Value::Number(_) => py_str(value),
        other => {
            let text = py_str(other);
            if is_guid { text } else { format!("'{}'", text.replace('\'', "''")) }
        }
    }
}

impl Driver {
    fn write_header(&self) -> Vec<(&'static str, &'static str)> {
        let bypass = self.connection.config.option.get("bypassPlugin").is_some_and(|one| truthy(Some(one)));
        if bypass { vec![("MSCRM.BypassCustomPluginExecution", "true")] } else { Vec::new() }
    }

    /// the method, the path, the body and the headers of one write
    fn op_request(&self, op: &Value, base: &str) -> (&'static str, String, Value, Vec<(&'static str, &'static str)>) {
        let table = &op["table"];
        let entity_set = text_at(table, "entitySet");
        let id = py_str(op.get("id").unwrap_or(&Value::Null));
        let kind = text_at(op, "op");
        if kind == "associate" {
            let target_set = text_at(&op["target"], "entitySet");
            let target_id = py_str(op.get("targetId").unwrap_or(&Value::Null));
            return ("POST", format!("{entity_set}({id})/{}/$ref", text_at(op, "navigation")), json!({ "@odata.id": format!("{base}{target_set}({target_id})") }), Vec::new());
        }
        let mut body: Map<String, Value> = op.get("values").and_then(Value::as_object).cloned().unwrap_or_default();
        for (_, lookup) in op.get("lookups").and_then(Value::as_object).into_iter().flatten() {
            body.insert(format!("{}@odata.bind", text_at(lookup, "navigation")), json!(format!("/{}({})", text_at(lookup, "entitySet"), py_str(lookup.get("id").unwrap_or(&Value::Null)))));
        }
        match kind {
            "create" => {
                if truthy(op.get("id")) {
                    body.insert(text_at(table, "primaryId").to_string(), op["id"].clone());
                }
                ("POST", entity_set.to_string(), Value::Object(body), Vec::new())
            }
            "update" => ("PATCH", format!("{entity_set}({id})"), Value::Object(body), vec![("If-Match", "*")]),
            _ => ("PATCH", format!("{entity_set}({id})"), Value::Object(body), Vec::new()),
        }
    }

    /// what an answer to one write says of it
    fn result_of(op: &Value, status: u16, entity_id: &str, text: &str) -> Value {
        if status < 300 {
            let mut id = op.get("id").cloned().unwrap_or(Value::Null);
            let trimmed = entity_id.trim_end();
            if let (Some(open), true) = (trimmed.rfind('('), trimmed.ends_with(')')) {
                let inside = &trimmed[open + 1..trimmed.len() - 1];
                if inside.len() == 36 && inside.chars().all(|one| one.is_ascii_hexdigit() || one == '-') {
                    id = json!(inside);
                }
            }
            return result_ok(id, status, false);
        }
        let mut code = String::new();
        let mut message: String = text.chars().take(500).collect();
        if let Ok(Value::Object(body)) = serde_json::from_str::<Value>(text) {
            if let Some(error) = body.get("error").filter(|one| one.is_object()) {
                code = error.get("code").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
                if let Some(said) = error.get("message").filter(|one| truthy(Some(one))) {
                    message = py_str(said);
                }
            }
        }
        if CODE_DUPLICATE_LIST.contains(&code.as_str()) {
            return result_ok(op.get("id").cloned().unwrap_or(Value::Null), status, true);
        }
        let mut error = DriverError::new(message, status);
        error.code = code;
        error.is_transient = TRANSIENT_STATUS_LIST.contains(&status);
        result_error(&error)
    }

    /// Operations written ({ op: create | update | associate, table, id, values?, lookups?, navigation?, target?,
    /// targetId? }): a result each, in their order
    pub fn write(&self, op_list: &[Value]) -> Vec<Value> {
        if op_list.is_empty() {
            return Vec::new();
        }
        let result_list: Vec<Value> = match self.local() {
            Some(store) => op_list
                .iter()
                .map(|op| {
                    if let Err(error) = self.stop().check() {
                        return result_error(&error);
                    }
                    self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
                    let found = match text_at(op, "op") {
                        "associate" => store
                            .associate(text_at(&op["table"], "logical"), &py_str(&op["id"]), text_at(op, "navigation"), text_at(&op["target"], "logical"), &py_str(&op["targetId"]))
                            .map(|_| result_ok(Value::Null, 204, false)),
                        kind => {
                            let mut values: Map<String, Value> = op.get("values").and_then(Value::as_object).cloned().unwrap_or_default();
                            for (logical, lookup) in op.get("lookups").and_then(Value::as_object).into_iter().flatten() {
                                values.insert(logical.clone(), json!({ "table": lookup.get("table"), "id": lookup.get("id") }));
                            }
                            let rid = op.get("id").filter(|one| truthy(Some(one))).map(py_str);
                            store.upsert(text_at(&op["table"], "logical"), rid.as_deref(), &values, kind).map(|(id, is_created)| result_ok(json!(id), if is_created { 201 } else { 204 }, false))
                        }
                    };
                    match found {
                        Ok(result) => result,
                        Err(error) if CODE_DUPLICATE_LIST.contains(&error.code.as_str()) => result_ok(op.get("id").cloned().unwrap_or(Value::Null), 204, true),
                        Err(error) => result_error(&error),
                    }
                })
                .collect(),
            None => {
                let option = &self.connection.config.option;
                let size = option.get("requestPerBatch").and_then(Value::as_f64).unwrap_or(50.0).clamp(1.0, 1000.0) as usize;
                let is_batch = option.get("useBatchRequest").is_none_or(|one| truthy(Some(one)));
                if !is_batch || op_list.len() == 1 {
                    op_list.iter().map(|op| self.write_one(op)).collect()
                } else {
                    op_list.chunks(size).flat_map(|chunk| self.write_batch(chunk)).collect()
                }
            }
        };
        let written = result_list.iter().filter(|one| one["ok"] == json!(true)).count() as u64;
        self.connection.stat.row_written.fetch_add(written, Ordering::Relaxed);
        result_list
    }

    fn write_one(&self, op: &Value) -> Value {
        let Ok((_, base, _)) = self.web() else { return result_error(&DriverError::new("no Web API to write to", 400)) };
        let base = base.to_string();
        let (method, path, body, header) = self.op_request(op, &base);
        let mut said = self.write_header();
        said.extend(header);
        said.push(("Content-Type", "application/json; charset=utf-8"));
        let ask = Ask { method, body: Some(dmt_base::json_text::json_text(&body, None, false).into_bytes()) };
        match self.send(&ask, &path, &said) {
            Ok(answer) => {
                let entity_id = answer.header.get("odata-entityid").and_then(|value| value.to_str().ok()).unwrap_or("").to_string();
                Self::result_of(op, answer.status, &entity_id, &answer.text())
            }
            Err(error) => result_error(&error),
        }
    }

    /// one $batch request; the operations refused for a reason that passes are sent again
    fn write_batch(&self, op_list: &[Value]) -> Vec<Value> {
        let Ok((_, base, _)) = self.web() else { return op_list.iter().map(|_| result_error(&DriverError::new("no Web API to write to", 400))).collect() };
        let base = base.to_string();
        let retry_max = self.connection.config.option_f64("retryMax", 4.0).max(1.0) as u32;
        let mut result_by: Vec<Option<Value>> = vec![None; op_list.len()];
        let mut pending: Vec<usize> = (0..op_list.len()).collect();
        let mut attempt = 0u32;
        while !pending.is_empty() {
            attempt += 1;
            let boundary = format!("batch_{}", guid_new().replace('-', ""));
            let raw = self.batch_body(&boundary, &pending.iter().map(|index| op_list[*index].clone()).collect::<Vec<_>>(), &base);
            let content_type = format!("multipart/mixed; boundary=\"{boundary}\"");
            let mut header: Vec<(&str, &str)> = vec![("Content-Type", content_type.as_str()), ("Prefer", "odata.continue-on-error")];
            header.extend(self.write_header());
            let answer = match self.send(&Ask { method: "POST", body: Some(raw) }, "$batch", &header) {
                Ok(answer) => answer,
                Err(error) => {
                    for index in &pending {
                        result_by[*index] = Some(result_error(&error));
                    }
                    break;
                }
            };
            if answer.status >= 400 {
                let error = error_of_batch(&answer.text(), answer.status);
                for index in &pending {
                    result_by[*index] = Some(result_error(&error));
                }
                break;
            }
            let content_type = answer.header.get("content-type").and_then(|value| value.to_str().ok()).unwrap_or("").to_string();
            let part_list = batch_response_parse(&content_type, &answer.body);
            let mut again = Vec::new();
            for (position, index) in pending.iter().enumerate() {
                let Some((status, part_header, text)) = part_list.get(position) else {
                    let error = DriverError { is_transient: true, ..DriverError::new("the $batch answer has fewer parts than requests", 500) };
                    result_by[*index] = Some(result_error(&error));
                    again.push(*index);
                    continue;
                };
                let entity_id = part_header.iter().find(|(key, _)| key == "odata-entityid").map(|(_, value)| value.clone()).unwrap_or_default();
                let result = Self::result_of(&op_list[*index], *status, &entity_id, text);
                if result["ok"] != json!(true) && result["isTransient"] == json!(true) {
                    again.push(*index);
                }
                result_by[*index] = Some(result);
            }
            if again.is_empty() || attempt >= retry_max {
                break;
            }
            self.connection.stat.retried.fetch_add(again.len() as u64, Ordering::Relaxed);
            pending = again;
            if self.stop().wait((0.5 * 2f64.powi(attempt as i32 - 1)).min(10.0)).is_err() {
                break;
            }
        }
        result_by.into_iter().map(|one| one.unwrap_or_else(|| result_error(&DriverError::stopped()))).collect()
    }

    fn batch_body(&self, boundary: &str, op_list: &[Value], base: &str) -> Vec<u8> {
        let mut chunk = Vec::new();
        for op in op_list {
            let (method, path, body, header) = self.op_request(op, base);
            let mut line = vec![
                format!("--{boundary}"),
                "Content-Type: application/http".to_string(),
                "Content-Transfer-Encoding: binary".to_string(),
                String::new(),
                format!("{method} {base}{path} HTTP/1.1"),
                "Content-Type: application/json; type=entry".to_string(),
            ];
            let mut said = self.write_header();
            said.extend(header);
            for (key, value) in said {
                line.push(format!("{key}: {value}"));
            }
            line.push(String::new());
            line.push(dmt_base::json_text::json_text(&body, None, false));
            chunk.push(line.join("\r\n"));
        }
        format!("{}\r\n--{boundary}--\r\n", chunk.join("\r\n")).into_bytes()
    }

    /// the rows whose columns hold what is said ({ column: value }; a lookup by the id it holds), as asked
    pub fn row_find(&self, table: &TableRef, where_said: &[(String, Value)], column_list: &[ReadColumn]) -> Result<Vec<Row>, DriverError> {
        if let Some(store) = self.local() {
            self.stop().check()?;
            self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
            return store.row_find(table, where_said, column_list);
        }
        let is_lookup = |key: &str| column_list.iter().any(|column| column.logical == key && column.is_lookup);
        let condition: Vec<String> = where_said
            .iter()
            .map(|(key, value)| {
                let name = if is_lookup(key) { format!("_{key}_value") } else { key.clone() };
                format!("{name} eq {}", odata_literal(value, is_lookup(key) || *key == table.primary_id))
            })
            .collect();
        let path = format!("{}?$select={}&$filter={}", table.entity_set, Self::select_of(table, column_list), quote(&condition.join(" and ")));
        let header = Self::read_header(column_list);
        let header: Vec<(&str, &str)> = header.iter().map(|(key, value)| (*key, value.as_str())).collect();
        Ok(self.get_all(&path, &header)?.iter().map(|record| Self::row_of(table, record, column_list)).collect())
    }

    /// how many rows a table holds, exactly: its ids paged through
    pub fn count(&self, table: &TableRef) -> Result<i64, DriverError> {
        if let Some(store) = self.local() {
            self.stop().check()?;
            self.connection.stat.request.fetch_add(1, Ordering::Relaxed);
            return store.count(&table.logical);
        }
        let mut total = 0i64;
        let mut after: Option<String> = None;
        loop {
            let page = self.row_page(table, &[], after.as_deref(), 5000, None, None)?;
            total += page.len() as i64;
            if page.len() < 5000 {
                return Ok(total);
            }
            after = page.last().and_then(|row| row.get(&table.primary_id)).map(py_str);
        }
    }
}

fn error_of_batch(text: &str, status: u16) -> DriverError {
    let mut code = String::new();
    let mut message: String = text.chars().take(500).collect();
    if let Ok(Value::Object(body)) = serde_json::from_str::<Value>(text) {
        if let Some(error) = body.get("error").filter(|one| one.is_object()) {
            code = error.get("code").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
            if let Some(said) = error.get("message").filter(|one| truthy(Some(one))) {
                message = py_str(said);
            }
        }
    }
    DriverError { code, is_transient: TRANSIENT_STATUS_LIST.contains(&status), ..DriverError::new(format!("POST $batch: {message}"), status) }
}

/// the parts of a $batch answer: (status, headers lowercased, body text) each
pub fn batch_response_parse(content_type: &str, content: &[u8]) -> Vec<(u16, Vec<(String, String)>, String)> {
    let Some(boundary) = content_type.split("boundary=").nth(1).map(|rest| rest.trim_start_matches('"').split(['"', ';']).next().unwrap_or("").to_string()).filter(|one| !one.is_empty()) else {
        return Vec::new();
    };
    let text = String::from_utf8_lossy(content).to_string();
    let mut out = Vec::new();
    for part in text.split(&format!("--{boundary}")) {
        let part = part.trim_matches(['\r', '\n']);
        if part.is_empty() || part == "--" {
            continue;
        }
        // the mime headers of the part, then the http answer
        let (_, http) = split_once_blank(part);
        let Some(status) = http.strip_prefix("HTTP/1.").and_then(|rest| rest.get(1..)).map(str::trim_start).and_then(|rest| rest.split_whitespace().next()).and_then(|code| code.parse::<u16>().ok()) else {
            continue;
        };
        let (head_text, body) = split_once_blank(http);
        let header: Vec<(String, String)> = head_text
            .lines()
            .skip(1)
            .filter_map(|line| line.split_once(':').map(|(key, value)| (key.trim().to_lowercase(), value.trim().to_string())))
            .collect();
        out.push((status, header, body.trim().to_string()));
    }
    out
}

/// (before, after) the first blank line (python's `\r?\n\r?\n`)
fn split_once_blank(text: &str) -> (&str, &str) {
    let byte = text.as_bytes();
    for at in 0..byte.len() {
        if byte[at] != b'\n' {
            continue;
        }
        let next = at + 1;
        let end = if byte.get(next) == Some(&b'\n') {
            next + 1
        } else if byte.get(next) == Some(&b'\r') && byte.get(next + 1) == Some(&b'\n') {
            next + 2
        } else {
            continue;
        };
        let start = if at > 0 && byte[at - 1] == b'\r' { at - 1 } else { at };
        return (&text[..start], &text[end..]);
    }
    (text, "")
}
