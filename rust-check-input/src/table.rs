//! Tables found and copied into a resource of the input tool (`dmt/check_input/input_table.py`,
//! doc/chk_impl_input.md#tables-from-a-database), read from the databases of the input workspace as they
//! were read last. Nothing binds a resource to a database: what is taken is a copy in the form of the format.
//!
//! A table never read, or one asked live, is read from the database itself: python reads it (passed on).

use serde_json::{Map, Value, json};
use unicode_normalization::UnicodeNormalization;

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::format::{CHOICE_TYPE_SET, rule_check, table_check};
use dmt_core::api::pass_on;
use dmt_core::ids::time_now;
use dmt_core::resource::Store;

use crate::store::text_or;

const SEARCH_LIMIT: i64 = 40;
const TABLE_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];
const COLUMN_KEY_LIST: [&str; 8] = ["logical", "name", "type", "choice", "targetList", "isRequired", "maxLength", "isValidForRead"];

fn norm(text: &str) -> String {
    text.nfkc().collect::<String>().to_lowercase()
}

fn database_of(store: &Store, database: &str) -> Result<(String, String)> {
    let record = store.database_get(database)?;
    let id = text_at(&record, "id").to_string();
    let name = { let name = text_at(&record, "name").to_string(); if name.is_empty() { id.clone() } else { name } };
    Ok((id, name))
}

/// the tables of a database as its names were listed last, narrowed to those holding every word typed
pub fn table_search(store: &Store, database: &str, text: &str, limit: Option<&Value>) -> Result<Value> {
    let (id, name) = database_of(store, database)?;
    let doc = store.workspace.data(&format!("{id}.table-list"))?.filter(|one| truthy(Some(one))).unwrap_or_else(|| json!({}));
    let reading = dmt_core::schema::reading_active(&store.workspace, &id)?;
    let read_time = reading.get("tableTime").cloned().unwrap_or_else(|| json!({}));
    let mut by_logical: Vec<(String, Value)> = Vec::new();
    for one in list_at(&doc, "itemList") {
        let logical = text_or(one.get("logical"));
        if logical.is_empty() {
            continue;
        }
        let entry = json!({ "logical": logical, "name": text_or(one.get("name")) });
        match by_logical.iter_mut().find(|(key, _)| *key == logical) {
            Some(found) => found.1 = entry,
            None => by_logical.push((logical, entry)),
        }
    }
    for table in reading.get("schema").map(|schema| list_at(schema, "tableList").to_vec()).unwrap_or_default() {
        let logical = text_of(&table["logical"]);
        if !by_logical.iter().any(|(key, _)| *key == logical) {
            by_logical.push((logical.clone(), json!({ "logical": logical, "name": text_or(table.get("name")) })));
        }
    }
    let word_list: Vec<String> = norm(text).split_whitespace().map(str::to_string).collect();
    let mut found: Vec<(u8, String, Value)> = Vec::new();
    for (logical, one) in &by_logical {
        let (hay_logical, hay_name) = (norm(logical), norm(&text_of(&one["name"])));
        if word_list.iter().all(|word| hay_logical.contains(word.as_str()) || hay_name.contains(word.as_str())) {
            let first = word_list.first().cloned().unwrap_or_default();
            let rank = if !first.is_empty() && (hay_logical == first || hay_name == first) {
                0
            } else if !first.is_empty() && (hay_logical.starts_with(&first) || hay_name.starts_with(&first)) {
                1
            } else {
                2
            };
            found.push((rank, logical.clone(), one.clone()));
        }
    }
    found.sort_by(|a, b| (a.0, &a.1).cmp(&(b.0, &b.1)));
    let said = match limit {
        Some(Value::Number(number)) => number.as_f64().map(|one| one as i64).unwrap_or(0),
        Some(Value::String(text)) => text.trim().parse::<i64>().map_err(|_| invalid(format!("invalid literal for int() with base 10: '{text}'")))?,
        _ => 0,
    };
    let limit = (if said == 0 { SEARCH_LIMIT } else { said }).clamp(1, 500) as usize;
    let table_list: Vec<Value> = found
        .iter()
        .take(limit)
        .map(|(_, logical, one)| {
            let mut one = one.clone();
            one["isRead"] = json!(read_time.get(logical).is_some());
            one
        })
        .collect();
    Ok(json!({
        "database": id, "databaseName": name, "isListed": truthy(doc.get("time")) || !by_logical.is_empty(), "time": doc.get("time").cloned().unwrap_or(Value::Null),
        "count": by_logical.len(), "matchCount": found.len(), "tableList": table_list,
    }))
}

/// one table as it was read last, with the option sets its columns use; never read (or live): python reads it
fn table_read(store: &Store, id: &str, logical: &str, is_live: bool) -> Result<(Value, Vec<Value>, Value)> {
    if is_live {
        return Err(pass_on("a table read from the database itself"));
    }
    let reading = dmt_core::schema::reading_active(&store.workspace, id)?;
    let schema = reading.get("schema").cloned().unwrap_or_else(|| json!({}));
    let Some(table) = list_at(&schema, "tableList").iter().find(|one| one["logical"] == logical).cloned() else {
        return Err(pass_on("a table never read, read from the database itself"));
    };
    let mut name_list: Vec<String> = Vec::new();
    for column in list_at(&table, "columnList") {
        let Some(name) = column.get("choice").filter(|one| !one.is_null()).map(text_of) else { continue };
        if !name_list.contains(&name) {
            name_list.push(name);
        }
    }
    let choice_list = name_list.iter().filter_map(|name| list_at(&schema, "choiceList").iter().find(|choice| text_of(&choice["name"]) == *name).cloned()).collect();
    let time = reading.get("tableTime").and_then(|by| by.get(logical)).cloned().unwrap_or(Value::Null);
    Ok((table, choice_list, time))
}

/// a table of a reading as the format keeps it: its names and its columns
fn table_of_reading(table: &Value) -> Result<Value> {
    let mut out = Map::new();
    for key in TABLE_KEY_LIST {
        if let Some(value) = table.get(key).filter(|one| !one.is_null() && *one != "") {
            out.insert(key.into(), value.clone());
        }
    }
    let column_list: Vec<Value> = list_at(table, "columnList")
        .iter()
        .filter(|column| truthy(column.get("logical")))
        .map(|column| {
            let mut one = Map::new();
            for key in COLUMN_KEY_LIST {
                let Some(value) = column.get(key) else { continue };
                if value.is_null() || value == "" || value == &json!([]) || (key == "isValidForRead" && value != &json!(false)) {
                    continue;
                }
                one.insert(key.into(), value.clone());
            }
            Value::Object(one)
        })
        .collect();
    out.insert("columnList".into(), Value::Array(column_list));
    table_check(&Value::Object(out), "a table")
}

fn choice_of_reading(choice: &Value) -> Value {
    let mut out = Map::new();
    out.insert("name".into(), choice["name"].clone());
    if truthy(choice.get("displayName")) {
        out.insert("displayName".into(), choice["displayName"].clone());
    }
    if let Some(is_global) = choice.get("isGlobal").filter(|one| !one.is_null()) {
        out.insert("isGlobal".into(), json!(truthy(Some(is_global))));
    }
    out.insert("optionList".into(), Value::Array(list_at(choice, "optionList").iter().map(|option| json!({ "value": option.get("value").cloned().unwrap_or(Value::Null), "label": text_or(option.get("label")) })).collect()));
    Value::Object(out)
}

/// one table as a side of an action keeps it: { side: { table, from, choiceList? }, timeRead, isLive }
pub fn side_take(store: &Store, database: &str, table: &str, is_live: bool) -> Result<Value> {
    let (id, name) = database_of(store, database)?;
    let (found, choice_list, time) = table_read(store, &id, table, is_live)?;
    let mut side = Map::new();
    side.insert("table".into(), table_of_reading(&found)?);
    side.insert("from".into(), json!({ "kind": "database", "databaseName": name, "time": if truthy(Some(&time)) { text_of(&time) } else { time_now() } }));
    let choice_list: Vec<Value> = choice_list.iter().map(choice_of_reading).collect();
    if !choice_list.is_empty() {
        side.insert("choiceList".into(), Value::Array(choice_list));
    }
    Ok(json!({ "side": side, "timeRead": time, "isLive": false }))
}

/// a table a lookup refers to, in the form of the format: the columns of its records to pair
pub fn table_referred(store: &Store, database: &str, table: &str) -> Result<Value> {
    let (id, _) = database_of(store, database)?;
    let (found, _, _) = table_read(store, &id, table, false)?;
    Ok(json!({ "table": table_of_reading(&found)? }))
}

/// The rules of a pair of tables proposed from their columns, as the migration check proposes them, each
/// put in the form of the format: { ruleList, comparedCount, ignoredCount }
pub fn rule_propose(source_table: &Value, target_table: &Value, exclude_list: Option<&Value>) -> Result<Value> {
    let source = table_check(source_table, "the source table")?;
    let target = table_check(target_table, "the target table")?;
    let exclude: Option<Vec<String>> = match exclude_list {
        None | Some(Value::Null) => None,
        Some(Value::Array(list)) if list.iter().all(Value::is_string) => Some(list.iter().map(text_of).collect()),
        Some(_) => return Err(invalid("the columns left out are a list of logical or display names")),
    };
    let proposed = dmt_check_tool::rule::rule_list_propose(&source, &target, exclude.as_deref());
    let rule_list: Vec<Value> = proposed.iter().map(rule_check).collect::<Result<_>>()?;
    let compared = rule_list.iter().filter(|rule| rule["compare"] != "ignore").count();
    Ok(json!({ "ruleList": rule_list, "comparedCount": compared, "ignoredCount": rule_list.len() - compared }))
}

/// the option set of a column, as a side of a mapping keeps it
pub fn choice_take(store: &Store, database: &str, table: &str, column: &str) -> Result<Value> {
    let (id, _) = database_of(store, database)?;
    let (found, choice_list, _) = table_read(store, &id, table, false)?;
    let Some(said) = list_at(&found, "columnList").iter().find(|one| one["logical"] == column) else {
        return Err(not_found(format!("{table} has no column {column}")));
    };
    let kind = text_or(said.get("type"));
    if !CHOICE_TYPE_SET.contains(&kind.as_str()) || !truthy(said.get("choice")) {
        return Err(invalid(format!("{column} of {table} holds no option set")));
    }
    let choice_name = text_of(&said["choice"]);
    let Some(choice) = choice_list.iter().find(|one| text_of(&one["name"]) == choice_name) else {
        return Err(not_found(format!("the option set {choice_name} of {column} was not read with its table: read the table again")));
    };
    let out = choice_of_reading(choice);
    let mut answer = Map::new();
    answer.insert("choice".into(), out["name"].clone());
    if truthy(out.get("displayName")) {
        answer.insert("displayName".into(), out["displayName"].clone());
    }
    answer.insert("table".into(), json!(table));
    answer.insert("column".into(), json!(column));
    answer.insert("optionList".into(), out["optionList"].clone());
    Ok(Value::Object(answer))
}
