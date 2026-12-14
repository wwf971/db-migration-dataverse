//! The method `local`: a local database (doc/dmt_impl_connection.md#the-local-database), a folder holding
//! the schema in the neutral form (`schema.json`) and the rows (`data.sqlite`), read as the python
//! backend reads it (backend/dmt/local/store.py, backend/dmt/driver/local.py). It is what the examples
//! and the tests of the app check against; this reads it, as every driver here only reads.
//!
//! ```text
//! data.sqlite   a table t_{logical} a table of the schema: (id, sk, data): the id lowercased, sk its
//!               key in the order SQL Server keeps ids (guid_sort_key), data the row as JSON
//! ```
//!
//! One store per folder in a process, shared by the workers reaching it (local_store_open), as python
//! keeps one per folder for the threads of an execution.

use rusqlite::{Connection as Sql, OpenFlags, params_from_iter};
use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};

use super::DriverError;
use crate::ReadColumn;
use crate::webapi::{TableLive, TableRef, lookup_name_key};
use dmt_base::guid::guid_sort_key;
use dmt_base::value::{Row, text_at, text_of};

/// a local database opened: its schema indexed, its rows behind one lock (python's RLock)
pub struct LocalStore {
    pub folder: PathBuf,
    /// its schema as schema.json says it: its tables, option sets, relationships
    pub schema: Value,
    pub(crate) info: Value,
    table_by: HashMap<String, Value>,
    sql: Mutex<Sql>,
}

/// a refusal of the database as python's LocalError says it: its status, its words, its code
fn local_error(status: u16, message: impl Into<String>, code: &str) -> DriverError {
    DriverError { code: code.to_string(), ..DriverError::new(message, status) }
}

fn sql_error(folder: &Path, error: rusqlite::Error) -> DriverError {
    DriverError::new(format!("the local database {} cannot be read: {error}", folder.display()), 500)
}

/// the name of the table of the rows of a table of the schema
fn table_name_of(logical: &str) -> String {
    format!("t_{}", logical.replace('"', ""))
}

fn store_by_folder() -> std::sync::MutexGuard<'static, HashMap<PathBuf, Arc<LocalStore>>> {
    static STORE_BY_FOLDER: OnceLock<Mutex<HashMap<PathBuf, Arc<LocalStore>>>> = OnceLock::new();
    STORE_BY_FOLDER.get_or_init(Default::default).lock().unwrap_or_else(|poison| poison.into_inner())
}

/// the store of a folder no longer kept open in the process (its folder about to be removed, or made again)
pub fn local_store_forget(folder: &Path) {
    store_by_folder().remove(folder);
}

/// A local database made in a folder (python's LocalDataverse.create): its schema with what the database says of
/// itself (info), the rows of before gone. Opened, empty
pub fn local_database_create(folder: &Path, schema: &Value, info: &Map<String, Value>) -> Result<Arc<LocalStore>, DriverError> {
    let failed = |path: &Path, error: std::io::Error| DriverError::new(format!("{}: {error}", path.display()), 500);
    std::fs::create_dir_all(folder).map_err(|error| failed(folder, error))?;
    let mut schema = schema.as_object().cloned().unwrap_or_default();
    schema.insert("format".into(), json!("dmt.schema/1"));
    let mut said = schema.get("info").and_then(Value::as_object).cloned().unwrap_or_default();
    said.insert("organizationId".into(), json!(guid_new()));
    said.insert("userId".into(), json!(guid_new()));
    said.insert("version".into(), json!("9.2.0.0-local"));
    said.extend(info.clone());
    schema.insert("info".into(), Value::Object(said));
    let file = folder.join("schema.json");
    let temp = folder.join(format!(".schema.json.{}.tmp", std::process::id()));
    std::fs::write(&temp, dmt_base::json_text::json_text(&Value::Object(schema), Some(1), false) + "\n").map_err(|error| failed(&temp, error))?;
    std::fs::rename(&temp, &file).map_err(|error| failed(&file, error))?;
    local_store_forget(folder);
    for suffix in ["", "-wal", "-shm"] {
        let data = folder.join(format!("data.sqlite{suffix}"));
        if data.exists() {
            std::fs::remove_file(&data).map_err(|error| failed(&data, error))?;
        }
    }
    local_store_open(folder)
}

/// the store of a folder, opened once in the process
pub fn local_store_open(folder: &Path) -> Result<Arc<LocalStore>, DriverError> {
    let mut by = store_by_folder();
    if let Some(found) = by.get(folder) {
        return Ok(Arc::clone(found));
    }
    let store = Arc::new(LocalStore::open(folder)?);
    by.insert(folder.to_path_buf(), Arc::clone(&store));
    Ok(store)
}

impl LocalStore {
    fn open(folder: &Path) -> Result<LocalStore, DriverError> {
        let schema_file = folder.join("schema.json");
        let text = std::fs::read_to_string(&schema_file).map_err(|_| local_error(404, format!("no local database at {}: schema.json is missing", folder.display()), ""))?;
        let schema: Value = serde_json::from_str(&text).map_err(|error| local_error(500, format!("{}: not JSON: {error}", schema_file.display()), ""))?;
        let sql = Sql::open_with_flags(folder.join("data.sqlite"), OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_CREATE | OpenFlags::SQLITE_OPEN_FULL_MUTEX)
            .map_err(|error| sql_error(folder, error))?;
        // as python opens it: written ahead, and a table for every table of the schema
        let _ = sql.pragma_update(None, "journal_mode", "WAL");
        let _ = sql.pragma_update(None, "synchronous", "NORMAL");
        sql.busy_timeout(std::time::Duration::from_secs(30)).map_err(|error| sql_error(folder, error))?;
        let mut table_by = HashMap::new();
        for table in schema.get("tableList").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[]) {
            let logical = text_at(table, "logical").to_string();
            let name = table_name_of(&logical);
            sql.execute_batch(&format!("CREATE TABLE IF NOT EXISTS \"{name}\" (id TEXT PRIMARY KEY, sk TEXT NOT NULL, data TEXT NOT NULL); CREATE INDEX IF NOT EXISTS \"{name}_sk\" ON \"{name}\" (sk);"))
                .map_err(|error| sql_error(folder, error))?;
            table_by.insert(logical, table.clone());
        }
        Ok(LocalStore { folder: folder.to_path_buf(), info: schema.get("info").cloned().unwrap_or_else(|| json!({})), table_by, sql: Mutex::new(sql), schema })
    }

    pub(crate) fn table_require(&self, logical: &str) -> Result<&Value, DriverError> {
        self.table_by.get(logical).ok_or_else(|| local_error(404, format!("the table {logical} does not exist"), "0x80040217"))
    }

    /// who a connection reaches it as: what its schema says of it
    pub fn who_am_i(&self) -> Value {
        json!({ "userId": self.info.get("userId"), "organizationId": self.info.get("organizationId"), "version": self.info.get("version"), "method": "local", "url": self.folder.to_string_lossy() })
    }

    /// a table as its schema says it is; None when it has no such table
    pub fn table_live(&self, logical: &str) -> Option<TableLive> {
        let table = self.table_by.get(logical)?;
        let column_by = table
            .get("columnList")
            .and_then(Value::as_array)
            .map(|list| list.iter().map(|column| (text_at(column, "logical").to_string(), (text_at(column, "type").to_string(), column.get("isValidForRead") != Some(&Value::Bool(false))))).collect())
            .unwrap_or_default();
        Some(TableLive {
            logical: logical.to_string(),
            entity_set: text_at(table, "entitySet").to_string(),
            primary_id: text_at(table, "primaryId").to_string(),
            primary_name: text_at(table, "primaryName").to_string(),
            column_by,
        })
    }

    /// the rows a statement answers, each its JSON
    fn row_query(&self, statement: &str, arg_list: Vec<String>) -> Result<Vec<Map<String, Value>>, DriverError> {
        let sql = self.sql.lock().unwrap_or_else(|poison| poison.into_inner());
        let mut prepared = sql.prepare_cached(statement).map_err(|error| sql_error(&self.folder, error))?;
        let text_list = prepared.query_map(params_from_iter(arg_list.iter()), |row| row.get::<_, String>(0)).map_err(|error| sql_error(&self.folder, error))?;
        let mut out = Vec::new();
        for text in text_list {
            let text = text.map_err(|error| sql_error(&self.folder, error))?;
            match serde_json::from_str::<Value>(&text) {
                Ok(Value::Object(row)) => out.push(row),
                _ => return Err(DriverError::new(format!("a row of the local database {} is not JSON", self.folder.display()), 500)),
            }
        }
        Ok(out)
    }

    /// one row by its id, as stored
    pub(crate) fn row_get(&self, logical: &str, id: &str) -> Result<Option<Map<String, Value>>, DriverError> {
        self.table_require(logical)?;
        Ok(self.row_query(&format!("SELECT data FROM \"{}\" WHERE id = ?", table_name_of(logical)), vec![id.to_lowercase()])?.into_iter().next())
    }

    /// the primary name of the record a lookup refers to: looked for in each table it may refer to
    fn lookup_name(&self, logical: &str, column: &str, id: &Value) -> Result<Value, DriverError> {
        let id = text_of(id);
        if id.is_empty() || id == "null" {
            return Ok(Value::Null);
        }
        let target_list = self
            .table_by
            .get(logical)
            .and_then(|table| table.get("columnList"))
            .and_then(Value::as_array)
            .and_then(|list| list.iter().find(|one| text_at(one, "logical") == column))
            .map(|one| dmt_base::value::list_at(one, "targetList").to_vec())
            .unwrap_or_default();
        for target in target_list {
            let target = text_of(&target);
            let Some(table) = self.table_by.get(&target) else { continue };
            let primary_name = text_at(table, "primaryName");
            if primary_name.is_empty() {
                continue;
            }
            if let Some(found) = self.row_get(&target, &id)? {
                return Ok(found.get(primary_name).cloned().unwrap_or(Value::Null));
            }
        }
        Ok(Value::Null)
    }

    /// a row as it is asked: every column of it when none is named, else its id and the columns named
    /// (a lookup with the name of what it refers to when that is wanted)
    fn project(&self, row: Map<String, Value>, table: &TableRef, column_list: &[ReadColumn]) -> Result<Row, DriverError> {
        if column_list.is_empty() {
            return Ok(row.into_iter().collect());
        }
        let mut out = Row::new();
        out.insert(table.primary_id.clone(), row.get(&table.primary_id).cloned().unwrap_or(Value::Null));
        for column in column_list {
            let value = row.get(&column.logical).cloned().unwrap_or(Value::Null);
            if column.is_name_wanted {
                out.insert(lookup_name_key(&column.logical), self.lookup_name(&table.logical, &column.logical, &value)?);
            }
            out.insert(column.logical.clone(), value);
        }
        Ok(out)
    }

    /// rows in the order of their ids as SQL Server keeps them, after an id, within [lo, hi) or from
    /// `from` to `to` (both in)
    pub fn row_page(&self, table: &TableRef, column_list: &[ReadColumn], after: Option<&str>, page_size: usize, bound: Bound) -> Result<Vec<Row>, DriverError> {
        self.table_require(&table.logical)?;
        let mut condition: Vec<&str> = Vec::new();
        let mut arg_list: Vec<String> = Vec::new();
        if let Some(after) = after.filter(|id| !id.is_empty()) {
            condition.push("sk > ?");
            arg_list.push(guid_sort_key(after));
        }
        match bound {
            Bound::Range(lo, hi) => {
                if let Some(lo) = lo.filter(|id| !id.is_empty()) {
                    condition.push("sk >= ?");
                    arg_list.push(guid_sort_key(lo));
                }
                if let Some(hi) = hi.filter(|id| !id.is_empty()) {
                    condition.push("sk < ?");
                    arg_list.push(guid_sort_key(hi));
                }
            }
            Bound::Between(from, to) => {
                condition.push("sk >= ?");
                arg_list.push(guid_sort_key(from));
                condition.push("sk <= ?");
                arg_list.push(guid_sort_key(to));
            }
        }
        let mut statement = format!("SELECT data FROM \"{}\"", table_name_of(&table.logical));
        if !condition.is_empty() {
            statement.push_str(&format!(" WHERE {}", condition.join(" AND ")));
        }
        statement.push_str(&format!(" ORDER BY sk LIMIT {}", page_size.max(1)));
        self.row_query(&statement, arg_list)?.into_iter().map(|row| self.project(row, table, column_list)).collect()
    }

    /// rows by their ids, { id (lowercased): row }; what is not found is absent
    pub fn row_get_many(&self, table: &TableRef, id_list: &[String], column_list: &[ReadColumn]) -> Result<HashMap<String, Row>, DriverError> {
        self.table_require(&table.logical)?;
        let mut out = HashMap::new();
        for group in id_list.chunks(200) {
            let mark = vec!["?"; group.len()].join(",");
            let statement = format!("SELECT data FROM \"{}\" WHERE id IN ({mark})", table_name_of(&table.logical));
            for row in self.row_query(&statement, group.iter().map(|id| id.to_lowercase()).collect())? {
                let id = text_of(row.get(&table.primary_id).unwrap_or(&Value::Null)).to_lowercase();
                out.insert(id, self.project(row, table, column_list)?);
            }
        }
        Ok(out)
    }
}

/// the columns the database sets itself, never required of a write
const SYSTEM_COLUMN_AUTO: [&str; 4] = ["createdon", "modifiedon", "createdby", "modifiedby"];
const CHOICE_TYPE_LIST: [&str; 4] = ["Picklist", "State", "Status", "MultiSelectPicklist"];
const LOOKUP_TYPE_LIST: [&str; 3] = ["Lookup", "Customer", "Owner"];

/// a guid as python's uuid.UUID reads one: 32 hex digits, its hyphens, braces and urn: prefix aside
pub fn guid_is(value: &Value) -> bool {
    let text = match value {
        Value::String(text) => text.clone(),
        Value::Null => return false,
        other => py_str(other),
    };
    let hex: String = text.replace("urn:", "").replace("uuid:", "").trim_matches(['{', '}']).replace('-', "");
    hex.len() == 32 && hex.chars().all(|one| one.is_ascii_hexdigit())
}

/// a new guid, made at random (version 4)
pub fn guid_new() -> String {
    use std::hash::{BuildHasher, Hasher};
    static COUNT: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let state = std::collections::hash_map::RandomState::new();
    let mut part = [0u64; 2];
    for (index, one) in part.iter_mut().enumerate() {
        let mut hasher = state.build_hasher();
        hasher.write_u64(COUNT.fetch_add(1, std::sync::atomic::Ordering::Relaxed));
        hasher.write_usize(index);
        hasher.write_u128(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|now| now.as_nanos()).unwrap_or(0));
        *one = hasher.finish();
    }
    let mut byte: Vec<u8> = part.iter().flat_map(|one| one.to_be_bytes()).collect();
    byte[6] = (byte[6] & 0x0f) | 0x40;
    byte[8] = (byte[8] & 0x3f) | 0x80;
    let hex: String = byte.iter().map(|one| format!("{one:02x}")).collect();
    format!("{}-{}-{}-{}-{}", &hex[0..8], &hex[8..12], &hex[12..16], &hex[16..20], &hex[20..32])
}

/// ISO 8601 with the local offset, to the millisecond, as the tool says a time
pub fn time_now() -> String {
    chrono::Local::now().format("%Y-%m-%dT%H:%M:%S%.3f%:z").to_string()
}

fn py_str(value: &Value) -> String {
    dmt_base::value::py_str(value)
}

/// the rows a statement answers on a database held already, each its JSON
fn query_on(sql: &Sql, folder: &Path, statement: &str, arg_list: Vec<String>) -> Result<Vec<Map<String, Value>>, DriverError> {
    let mut prepared = sql.prepare_cached(statement).map_err(|error| sql_error(folder, error))?;
    let text_list = prepared.query_map(params_from_iter(arg_list.iter()), |row| row.get::<_, String>(0)).map_err(|error| sql_error(folder, error))?;
    let mut out = Vec::new();
    for text in text_list {
        let text = text.map_err(|error| sql_error(folder, error))?;
        match serde_json::from_str::<Value>(&text) {
            Ok(Value::Object(row)) => out.push(row),
            _ => return Err(DriverError::new(format!("a row of the local database {} is not JSON", folder.display()), 500)),
        }
    }
    Ok(out)
}

/// an integer as python's int() makes one of a value: a number cut, a yes-or-no, a text of one
fn int_of(value: &Value) -> Option<i64> {
    match value {
        Value::Bool(flag) => Some(i64::from(*flag)),
        Value::Number(number) => number.as_i64().or_else(|| number.as_f64().filter(|one| one.is_finite()).map(|one| one.trunc() as i64)),
        Value::String(text) => text.trim().replace('_', "").parse::<i64>().ok(),
        _ => None,
    }
}

/// a number as python's float() makes one of a value
pub(crate) fn float_of(value: &Value) -> Option<f64> {
    match value {
        Value::Bool(flag) => Some(if *flag { 1.0 } else { 0.0 }),
        Value::Number(number) => number.as_f64(),
        Value::String(text) => {
            let text = text.trim().to_lowercase();
            match text.as_str() {
                "inf" | "+inf" | "infinity" => Some(f64::INFINITY),
                "-inf" | "-infinity" => Some(f64::NEG_INFINITY),
                "nan" => Some(f64::NAN),
                _ => text.replace('_', "").parse::<f64>().ok(),
            }
        }
        _ => None,
    }
}

impl LocalStore {
    fn sql(&self) -> std::sync::MutexGuard<'_, Sql> {
        self.sql.lock().unwrap_or_else(|poison| poison.into_inner())
    }

    fn row_on(&self, sql: &Sql, logical: &str, id: &str) -> Result<Option<Map<String, Value>>, DriverError> {
        Ok(query_on(sql, &self.folder, &format!("SELECT data FROM \"{}\" WHERE id = ?", table_name_of(logical)), vec![id.to_lowercase()])?.into_iter().next())
    }

    /// how many rows a table holds
    pub fn count(&self, logical: &str) -> Result<i64, DriverError> {
        self.table_require(logical)?;
        let sql = self.sql();
        sql.query_row(&format!("SELECT COUNT(*) FROM \"{}\"", table_name_of(logical)), [], |row| row.get::<_, i64>(0)).map_err(|error| sql_error(&self.folder, error))
    }

    /// every row of a table, in the order of their ids
    pub fn row_all(&self, logical: &str) -> Result<Vec<Map<String, Value>>, DriverError> {
        self.table_require(logical)?;
        self.row_query(&format!("SELECT data FROM \"{}\" ORDER BY sk", table_name_of(logical)), Vec::new())
    }

    /// rows whose columns hold what is said (a text against a text whatever its case), as they are asked
    pub fn row_find(&self, table: &TableRef, where_said: &[(String, Value)], column_list: &[ReadColumn]) -> Result<Vec<Row>, DriverError> {
        let equal = |stored: Option<&Value>, wanted: &Value| match (stored, wanted) {
            (Some(Value::String(one)), Value::String(two)) => one.to_lowercase() == two.to_lowercase(),
            (stored, wanted) => stored.unwrap_or(&Value::Null) == wanted,
        };
        let mut out = Vec::new();
        for row in self.row_all(&table.logical)? {
            if where_said.iter().all(|(key, value)| equal(row.get(key), value)) {
                out.push(self.project(row, table, column_list)?);
            }
        }
        Ok(out)
    }

    fn value_check(&self, sql: &Sql, table: &Value, column: &Value, value: &Value) -> Result<Value, DriverError> {
        let logical = text_at(column, "logical");
        let kind = text_at(column, "type");
        if value.is_null() {
            return Ok(Value::Null);
        }
        let refused = |message: String, code: &str| local_error(400, message, code);
        if kind == "Uniqueidentifier" {
            if !guid_is(value) {
                return Err(refused(format!("the value of {logical} is not a guid: {}", py_str(value)), ""));
            }
            return Ok(json!(py_str(value).to_lowercase()));
        }
        if kind == "String" || kind == "Memo" {
            let text = py_str(value);
            if let Some(limit) = column.get("maxLength").filter(|one| dmt_base::value::truthy(Some(one))).and_then(int_of) {
                if text.chars().count() as i64 > limit {
                    return Err(refused(
                        format!("A validation error occurred. The length of the '{logical}' attribute of the '{}' entity exceeded the maximum allowed length of '{}'.", text_at(table, "logical"), py_str(&column["maxLength"])),
                        "0x80044331",
                    ));
                }
            }
            return Ok(json!(text));
        }
        if kind == "Integer" || kind == "BigInt" {
            return int_of(value).map(|one| json!(one)).ok_or_else(|| refused(format!("the value of {logical} is not an integer: {}", py_str(value)), ""));
        }
        if kind == "Decimal" || kind == "Double" || kind == "Money" {
            return float_of(value).map(|one| json!(one)).ok_or_else(|| refused(format!("the value of {logical} is not a number: {}", py_str(value)), ""));
        }
        if kind == "Boolean" {
            if !value.is_boolean() {
                return Err(refused(format!("the value of {logical} is not true or false: {}", py_str(value)), ""));
            }
            return Ok(value.clone());
        }
        if CHOICE_TYPE_LIST.contains(&kind) {
            let Some(number) = int_of(value) else { return Err(refused(format!("the value of {logical} is not an option value: {}", py_str(value)), "")) };
            let choice_name = text_at(column, "choice");
            let choice = dmt_base::value::list_at(&self.schema, "choiceList").iter().rev().find(|one| text_at(one, "name") == choice_name);
            if let Some(choice) = choice {
                if !dmt_base::value::list_at(choice, "optionList").iter().any(|option| option.get("value").and_then(int_of) == Some(number)) {
                    return Err(refused(format!("A validation error occurred. The value {number} of '{logical}' on record of type '{}' is outside the valid range.", text_at(table, "logical")), "0x8004431a"));
                }
            }
            return Ok(json!(number));
        }
        if LOOKUP_TYPE_LIST.contains(&kind) {
            let target_list: Vec<String> = dmt_base::value::list_at(column, "targetList").iter().map(text_of).collect();
            let (target, id) = match value {
                Value::Object(said) => (said.get("table").map(text_of).unwrap_or_default(), said.get("id").cloned().unwrap_or(Value::Null)),
                other => (target_list.first().cloned().unwrap_or_default(), other.clone()),
            };
            if !target_list.is_empty() && !target_list.contains(&target) {
                return Err(refused(format!("{logical} cannot refer to the table {target}"), ""));
            }
            if !guid_is(&id) {
                return Err(refused(format!("the lookup {logical} is not a guid: {}", py_str(&id)), ""));
            }
            let id = py_str(&id).to_lowercase();
            if self.table_by.contains_key(&target) && self.row_on(sql, &target, &id)?.is_none() {
                return Err(refused(format!("{target} With Id = {id} Does Not Exist"), "0x80040217"));
            }
            return Ok(json!(id));
        }
        Ok(value.clone())
    }

    fn values_check(&self, sql: &Sql, table: &Value, values: &Map<String, Value>, is_create: bool) -> Result<Map<String, Value>, DriverError> {
        let mut out = Map::new();
        let column_list = dmt_base::value::list_at(table, "columnList");
        for (logical, value) in values {
            if logical == "overriddencreatedon" && is_create {
                out.insert("createdon".into(), value.clone());
                continue;
            }
            let Some(column) = column_list.iter().rev().find(|one| text_at(one, "logical") == logical) else {
                return Err(local_error(400, format!("An undeclared property '{logical}' which only has property annotations in the payload but no property value was found in the payload."), "0x80060888"));
            };
            if is_create && column.get("isValidForCreate") == Some(&Value::Bool(false)) {
                return Err(local_error(400, format!("the column {logical} cannot be set on create"), "0x80048d19"));
            }
            if !is_create && column.get("isValidForUpdate") == Some(&Value::Bool(false)) {
                return Err(local_error(400, format!("the column {logical} cannot be set on update"), "0x80048d19"));
            }
            out.insert(logical.clone(), self.value_check(sql, table, column, value)?);
        }
        Ok(out)
    }

    fn required_check(table: &Value, row: &Map<String, Value>) -> Result<(), DriverError> {
        let primary = text_at(table, "primaryId");
        for column in dmt_base::value::list_at(table, "columnList") {
            let logical = text_at(column, "logical");
            if dmt_base::value::truthy(column.get("isRequired")) && logical != primary && !SYSTEM_COLUMN_AUTO.contains(&logical) {
                let value = row.get(logical).unwrap_or(&Value::Null);
                if value.is_null() || value.as_str() == Some("") {
                    return Err(local_error(400, format!("A record with the specified key values does not exist or required field missing: {logical} of {} is required", text_at(table, "logical")), "0x80040220"));
                }
            }
        }
        Ok(())
    }

    /// A row written: mode create (refused when it exists), update (refused when it does not), else either.
    /// Answers its id and whether it was created
    pub fn upsert(&self, logical: &str, rid: Option<&str>, values: &Map<String, Value>, mode: &str) -> Result<(String, bool), DriverError> {
        let table = self.table_require(logical)?.clone();
        let primary = text_at(&table, "primaryId").to_string();
        let mut values = values.clone();
        let mut rid = rid.filter(|one| !one.is_empty()).map(str::to_string);
        if let Some(given) = values.shift_remove(&primary) {
            if rid.is_none() && dmt_base::value::truthy(Some(&given)) {
                rid = Some(py_str(&given));
            }
        }
        let rid = rid.map(|one| one.to_lowercase());
        let sql = self.sql();
        let existing = match &rid {
            Some(rid) => self.row_on(&sql, logical, rid)?,
            None => None,
        };
        if existing.is_some() && mode == "create" {
            return Err(local_error(409, format!("Cannot insert duplicate key: {logical} {}", rid.clone().unwrap_or_default()), "0x80040237"));
        }
        if existing.is_none() && mode == "update" {
            return Err(local_error(404, format!("{logical} With Id = {} Does Not Exist", rid.clone().unwrap_or_else(|| "None".into())), "0x80040217"));
        }
        let is_create = existing.is_none();
        let checked = self.values_check(&sql, &table, &values, is_create)?;
        let now = time_now();
        let name = table_name_of(logical);
        match existing {
            None => {
                let rid = rid.unwrap_or_else(guid_new).to_lowercase();
                if !guid_is(&json!(rid)) {
                    return Err(local_error(400, format!("the id is not a guid: {rid}"), ""));
                }
                let mut row = Map::new();
                row.insert(primary.clone(), json!(rid));
                row.insert("createdon".into(), json!(now));
                row.insert("modifiedon".into(), json!(now));
                row.extend(checked);
                Self::required_check(&table, &row)?;
                sql.execute(&format!("INSERT INTO \"{name}\" (id, sk, data) VALUES (?, ?, ?)"), rusqlite::params![rid, guid_sort_key(&rid), dmt_base::json_text::json_text(&Value::Object(row), None, false)])
                    .map_err(|error| sql_error(&self.folder, error))?;
                Ok((rid, true))
            }
            Some(mut row) => {
                let rid = rid.unwrap_or_default();
                row.extend(checked);
                row.insert("modifiedon".into(), json!(now));
                Self::required_check(&table, &row)?;
                sql.execute(&format!("UPDATE \"{name}\" SET data = ? WHERE id = ?"), rusqlite::params![dmt_base::json_text::json_text(&Value::Object(row), None, false), rid]).map_err(|error| sql_error(&self.folder, error))?;
                Ok((rid, false))
            }
        }
    }

    /// a row taken away; refused when there is none
    pub fn delete(&self, logical: &str, rid: &str) -> Result<(), DriverError> {
        self.table_require(logical)?;
        let sql = self.sql();
        let count = sql.execute(&format!("DELETE FROM \"{}\" WHERE id = ?", table_name_of(logical)), rusqlite::params![rid.to_lowercase()]).map_err(|error| sql_error(&self.folder, error))?;
        if count == 0 {
            return Err(local_error(404, format!("{logical} With Id = {rid} Does Not Exist"), "0x80040217"));
        }
        Ok(())
    }

    /// rows put in as they are, unchecked: a database seeded (python's bulk_insert), in one transaction
    pub fn bulk_insert(&self, logical: &str, row_list: &[Map<String, Value>]) -> Result<(), DriverError> {
        let table = self.table_require(logical)?.clone();
        let primary = text_at(&table, "primaryId").to_string();
        let name = table_name_of(logical);
        let mut sql = self.sql();
        let transaction = sql.transaction().map_err(|error| sql_error(&self.folder, error))?;
        for one in row_list {
            let given = one.get(&primary).filter(|said| dmt_base::value::truthy(Some(said))).map(py_str);
            let rid = given.unwrap_or_else(guid_new).to_lowercase();
            let mut row = one.clone();
            row.insert(primary.clone(), json!(rid));
            transaction
                .execute(&format!("INSERT OR REPLACE INTO \"{name}\" (id, sk, data) VALUES (?, ?, ?)"), rusqlite::params![rid, guid_sort_key(&rid), dmt_base::json_text::json_text(&Value::Object(row), None, false)])
                .map_err(|error| sql_error(&self.folder, error))?;
        }
        transaction.commit().map_err(|error| sql_error(&self.folder, error))
    }

    /// an N:N association: a row of the intersect table holding both ids
    pub fn associate(&self, table: &str, rid: &str, navigation: &str, target_table: &str, target_id: &str) -> Result<String, DriverError> {
        let _ = target_table;
        let found = dmt_base::value::list_at(&self.schema, "relationshipManyToManyList").iter().find_map(|rel| {
            if text_at(rel, "table1") == table && text_at(rel, "navigation1") == navigation {
                Some((rel.clone(), 1))
            } else if text_at(rel, "table2") == table && text_at(rel, "navigation2") == navigation {
                Some((rel.clone(), 2))
            } else {
                None
            }
        });
        let Some((rel, side)) = found else { return Err(local_error(400, format!("no many-to-many relationship {navigation} on {table}"), "")) };
        let (id1, id2) = if side == 1 { (rid, target_id) } else { (target_id, rid) };
        let sql = self.sql();
        for (table_said, id) in [(text_at(&rel, "table1"), id1), (text_at(&rel, "table2"), id2)] {
            self.table_require(table_said)?;
            if self.row_on(&sql, table_said, id)?.is_none() {
                return Err(local_error(404, format!("{table_said} With Id = {id} Does Not Exist"), "0x80040217"));
            }
        }
        let intersect_name = text_at(&rel, "intersect").to_string();
        let intersect = self.table_require(&intersect_name)?.clone();
        let (column1, column2) = (text_at(&rel, "column1").to_string(), text_at(&rel, "column2").to_string());
        let (id1, id2) = (id1.to_lowercase(), id2.to_lowercase());
        for row in query_on(&sql, &self.folder, &format!("SELECT data FROM \"{}\" ORDER BY sk", table_name_of(&intersect_name)), Vec::new())? {
            if row.get(&column1).and_then(Value::as_str) == Some(id1.as_str()) && row.get(&column2).and_then(Value::as_str) == Some(id2.as_str()) {
                return Err(local_error(409, "Cannot insert duplicate key.", "0x80040237"));
            }
        }
        let rid_new = guid_new();
        let mut row = Map::new();
        row.insert(text_at(&intersect, "primaryId").to_string(), json!(rid_new));
        row.insert(column1, json!(id1));
        row.insert(column2, json!(id2));
        sql.execute(&format!("INSERT INTO \"{}\" (id, sk, data) VALUES (?, ?, ?)", table_name_of(&intersect_name)), rusqlite::params![rid_new, guid_sort_key(&rid_new), dmt_base::json_text::json_text(&Value::Object(row), None, true)])
            .map_err(|error| sql_error(&self.folder, error))?;
        Ok(rid_new)
    }
}

/// which ids a page reads: [lo, hi), or from one to another, both in
#[derive(Debug, Clone, Copy)]
pub enum Bound<'a> {
    Range(Option<&'a str>, Option<&'a str>),
    Between(&'a str, &'a str),
}

/// the folder a local connection names: its url, a folder (or file:///folder)
pub fn local_folder_of(url: &str) -> PathBuf {
    match url.strip_prefix("file://") {
        Some(rest) => PathBuf::from(percent_decode(rest)),
        None => PathBuf::from(url),
    }
}

fn percent_decode(text: &str) -> String {
    let byte_list = text.as_bytes();
    let mut out = Vec::with_capacity(byte_list.len());
    let mut index = 0;
    while index < byte_list.len() {
        if byte_list[index] == b'%' && index + 2 < byte_list.len() {
            if let Some(byte) = std::str::from_utf8(&byte_list[index + 1..index + 3]).ok().and_then(|hex| u8::from_str_radix(hex, 16).ok()) {
                out.push(byte);
                index += 3;
                continue;
            }
        }
        out.push(byte_list[index]);
        index += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn store_make(folder: &Path) {
        std::fs::create_dir_all(folder).unwrap();
        let schema = json!({ "format": "dmt.schema/1", "info": { "userId": "u1", "organizationId": "o1", "version": "9.2.0.0-local" },
            "tableList": [
                { "logical": "new_a", "entitySet": "new_as", "primaryId": "new_aid", "primaryName": "new_name", "columnList": [
                    { "logical": "new_aid", "type": "Uniqueidentifier" }, { "logical": "new_name", "type": "String" }, { "logical": "new_bid", "type": "Lookup", "targetList": ["new_b"] } ] },
                { "logical": "new_b", "entitySet": "new_bs", "primaryId": "new_bid", "primaryName": "new_title", "columnList": [
                    { "logical": "new_bid", "type": "Uniqueidentifier" }, { "logical": "new_title", "type": "String" } ] } ] });
        std::fs::write(folder.join("schema.json"), schema.to_string()).unwrap();
        let sql = Sql::open(folder.join("data.sqlite")).unwrap();
        for (table, list) in [("new_a", vec![json!({ "new_aid": "00000000-0000-0000-0000-000000000002", "new_name": "two", "new_bid": "00000000-0000-0000-0000-0000000000b1" }),
                                              json!({ "new_aid": "ffffffff-0000-0000-0000-000000000001", "new_name": "one" }),
                                              json!({ "new_aid": "00000000-0000-0000-0001-000000000001", "new_name": "three" })]),
                              ("new_b", vec![json!({ "new_bid": "00000000-0000-0000-0000-0000000000b1", "new_title": "B one" })])] {
            let name = table_name_of(table);
            sql.execute_batch(&format!("CREATE TABLE IF NOT EXISTS \"{name}\" (id TEXT PRIMARY KEY, sk TEXT NOT NULL, data TEXT NOT NULL)")).unwrap();
            for row in list {
                let id = text_at(&row, &format!("{table}id")).to_string();
                sql.execute(&format!("INSERT INTO \"{name}\" (id, sk, data) VALUES (?1, ?2, ?3)"), rusqlite::params![id, guid_sort_key(&id), row.to_string()]).unwrap();
            }
        }
    }

    #[test]
    fn rows_are_read_in_the_order_of_the_database() {
        let folder = std::env::temp_dir().join(format!("dmt-local-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&folder);
        store_make(&folder);
        let store = local_store_open(&folder).unwrap();
        let table = TableRef { logical: "new_a".into(), entity_set: "new_as".into(), primary_id: "new_aid".into() };
        let read = vec![ReadColumn { logical: "new_bid".into(), is_lookup: true, is_name_wanted: true }];
        let page = store.row_page(&table, &read, None, 10, Bound::Range(None, None)).unwrap();
        let name_list: Vec<String> = page.iter().map(|row| text_of(&row["new_aid"])).collect();
        assert_eq!(name_list, vec!["ffffffff-0000-0000-0000-000000000001", "00000000-0000-0000-0001-000000000001", "00000000-0000-0000-0000-000000000002"]);
        assert_eq!(page[2]["new_bid@name"], json!("B one"));
        assert_eq!(page[0]["new_bid@name"], Value::Null);
        let after = store.row_page(&table, &[], Some("ffffffff-0000-0000-0000-000000000001"), 1, Bound::Range(None, None)).unwrap();
        assert_eq!(after.len(), 1);
        assert_eq!(after[0]["new_name"], json!("three"));
        let found = store.row_get_many(&table, &["00000000-0000-0000-0000-000000000002".to_string(), "00000000-0000-0000-0000-00000000dead".to_string()], &[]).unwrap();
        assert_eq!(found.len(), 1);
        assert!(store.row_page(&TableRef { logical: "new_x".into(), entity_set: String::new(), primary_id: String::new() }, &[], None, 1, Bound::Range(None, None)).is_err());
        assert_eq!(store.who_am_i()["userId"], json!("u1"));
        let _ = std::fs::remove_dir_all(&folder);
    }

    #[test]
    fn a_folder_without_a_schema_is_no_local_database() {
        let error = local_store_open(Path::new("/nowhere/at/all")).err().unwrap();
        assert_eq!(error.status, 404);
        assert!(error.message.contains("schema.json is missing"));
        assert_eq!(local_folder_of("file:///a%20b/c"), PathBuf::from("/a b/c"));
    }
}
