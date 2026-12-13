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
    info: Value,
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

/// the store of a folder, opened once in the process
pub fn local_store_open(folder: &Path) -> Result<Arc<LocalStore>, DriverError> {
    static STORE_BY_FOLDER: OnceLock<Mutex<HashMap<PathBuf, Arc<LocalStore>>>> = OnceLock::new();
    let mut by = STORE_BY_FOLDER.get_or_init(Default::default).lock().unwrap_or_else(|poison| poison.into_inner());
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
        Ok(LocalStore { folder: folder.to_path_buf(), info: schema.get("info").cloned().unwrap_or_else(|| json!({})), table_by, sql: Mutex::new(sql) })
    }

    fn table_require(&self, logical: &str) -> Result<&Value, DriverError> {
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
    fn row_get(&self, logical: &str, id: &str) -> Result<Option<Map<String, Value>>, DriverError> {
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
