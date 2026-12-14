//! The tables of a plan worked on (doc/dmt_core_plan.md#the-tables-of-a-plan), whatever kind of plan it is, as
//! python works on them (`dmt/plan/plan_take.py`): a table taken into the plan (copied once from wherever it
//! was, following none of it), with the option sets its columns use. Every operation changes the document of
//! the plan (`data`) and the resolver reading it; the kind of plan writes it.
//!
//! ```text
//! a side    { table, version? }           a table of the plan and the version it reads
//!           { param, table }              the table of that logical name the plan has in the parameter,
//!                                         else copied from its database as read
//!           { param, copyOf: source }     a copy of the table the other side reads
//!           { param, from: { param | database, table } }   copied from another database as read
//!           { param, definition }         written whole
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};

use super::depend::SIDE_LIST;
use super::resolve::TableResolver;
use super::table::{choice_used_of, definition_check, table_label, table_new, version_get, version_latest};
use crate::ids::time_now;
use crate::schema::{SchemaIndex, reading_active};

pub const SIDE_TAKE_WORD: &str = "a table of the plan { table, version? }; or one taken into it, assumed to be in a database parameter: { param, table } (of its database as read), { param, copyOf: source } (a copy of the table of the other side), { param, from: { param | database, table } } (of another database as read), { param, definition } (written whole)";

/// a side of a user as it may be written: a table of the plan and the version it reads, or what is taken
/// into the plan for it when the user is written
pub fn side_check(reference: &Value, side: &str, who_word: &str) -> Result<Value> {
    let empty = json!({});
    let reference = if reference.is_object() { reference } else { &empty };
    let mut out = Map::new();
    if truthy(reference.get("param")) {
        out.insert("param".into(), json!(text_of(&reference["param"])));
        if reference.get("definition").is_some_and(|one| !one.is_null()) {
            out.insert("definition".into(), definition_check(&reference["definition"])?);
        } else if truthy(reference.get("copyOf")) {
            let copy_of = text_of(&reference["copyOf"]);
            if !SIDE_LIST.contains(&copy_of.as_str()) || copy_of == side {
                let other = SIDE_LIST.iter().find(|one| **one != side).copied().unwrap_or("source");
                return Err(invalid(format!("the {side} table is a copy of the table of the other side: copyOf names it ({other})")));
            }
            out.insert("copyOf".into(), json!(copy_of));
        } else if reference.get("from").is_some_and(|from| from.is_object() && truthy(from.get("table")) && (truthy(from.get("param")) || truthy(from.get("database")))) {
            let from = &reference["from"];
            out.insert("from".into(), Value::Object(["param", "database", "table"].iter().filter(|key| truthy(from.get(**key))).map(|key| (key.to_string(), json!(text_of(&from[*key])))).collect()));
        } else if truthy(reference.get("table")) {
            out.insert("table".into(), json!(text_of(&reference["table"])));
        } else {
            return Err(invalid(format!("the {side} table of an {who_word} is {SIDE_TAKE_WORD}")));
        }
        for key in ["logical", "name"] {
            if let Some(value) = reference.get(key).filter(|one| truthy(Some(one))) {
                out.insert(key.into(), json!(text_of(value)));
            }
        }
        return Ok(Value::Object(out));
    }
    if !truthy(reference.get("table")) {
        return Err(invalid(format!("the {side} table of an {who_word} is {SIDE_TAKE_WORD}")));
    }
    out.insert("table".into(), json!(text_of(&reference["table"])));
    if let Some(version) = reference.get("version").filter(|one| !one.is_null() && one.as_str() != Some("")) {
        let text = text_of(version);
        let number: i64 = match version {
            Value::Number(number) => number.as_i64().ok_or_else(|| invalid(format!("the version of the {side} table is its number")))?,
            _ => text.trim_start_matches('v').trim().parse().map_err(|_| invalid(format!("the version of the {side} table is its number")))?,
        };
        out.insert("version".into(), json!(number));
    }
    Ok(Value::Object(out))
}

/// a side naming what is taken into the plan, not a table of it yet
pub fn side_is_taken(reference: &Value) -> bool {
    truthy(reference.get("param"))
}

/// the definition a side reads: of the table of the plan it names, at the version it names
pub fn side_definition(resolver: &TableResolver, reference: Option<&Value>) -> Option<Value> {
    let table_id = reference.and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let table = resolver.tables.get(&table_id)?;
    version_get(table, reference.and_then(|one| one.get("version"))).map(|version| version["definition"].clone())
}

fn database_of_param(resolver: &TableResolver, param_id: &str) -> Value {
    let database_id = resolver.param_by_id.get(param_id).and_then(|param| param.get("database")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    resolver.store.find("database", &database_id).map(Value::Object).unwrap_or_else(|| json!({}))
}

/// a table as its database was read last, and where it was read: (the table, from). Refused when it was read
/// nowhere
pub fn read_table(resolver: &mut TableResolver, param_id: &str, database_id: &str, logical: &str) -> Result<(Value, Value)> {
    let (database, external) = if !database_id.is_empty() {
        let database = resolver.store.database_get(database_id)?;
        let external = reading_active(&resolver.store.workspace, text_at(&database, "id")).ok();
        (database, external)
    } else {
        let param = resolver.param_by_id.get(param_id).cloned();
        if param.as_ref().is_none_or(|one| text_at(one, "type") != "database") {
            return Err(invalid(format!("the plan has no database parameter {param_id}")));
        }
        (database_of_param(resolver, param_id), resolver.external(param_id))
    };
    let found = external.as_ref().and_then(|read| SchemaIndex::new(&read["schema"]).table(logical).cloned());
    if let (Some(found), Some(external)) = (found, external) {
        let read_from = external.get("tableFrom").and_then(|by| by.get(logical)).cloned().unwrap_or_else(|| json!({}));
        let mut from = Map::new();
        from.insert("kind".into(), json!("reading"));
        from.insert("database".into(), database.get("id").cloned().unwrap_or(Value::Null));
        from.insert("databaseName".into(), database.get("name").filter(|one| truthy(Some(one))).or_else(|| database.get("id")).cloned().unwrap_or(Value::Null));
        if !param_id.is_empty() {
            from.insert("param".into(), json!(param_id));
        }
        from.insert("table".into(), json!(logical));
        for key in ["item", "versionId", "timeRead"] {
            from.insert(key.into(), read_from.get(key).cloned().unwrap_or(Value::Null));
        }
        from.insert("time".into(), json!(time_now()));
        return Ok((found, Value::Object(from)));
    }
    let database_found = database.get("id").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if let Some(found) = Some(()).filter(|_| !database_found.is_empty()).and_then(|_| resolver.table_elsewhere(&database_found, logical)) {
        return Ok(found);
    }
    let said = [database.get("name"), Some(&json!(param_id)), Some(&json!(database_id))].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    Err(invalid(format!("{logical} is not in {said} as read: scan its tables, or make the table in the plan")))
}

fn data_list_push(data: &mut Value, key: &str, one: Value) {
    if !data.get(key).is_some_and(Value::is_array) {
        data[key] = json!([]);
    }
    if let Some(Value::Array(list)) = data.get_mut(key) {
        list.push(one);
    }
}

fn tables_reread(data: &Value, resolver: &mut TableResolver) {
    resolver.tables_set(list_at(data, "tableList"), list_at(data, "choiceList"));
}

/// the option sets named copied into the plan, assumed to be in a parameter (those it has there already stay):
/// from the plan's own of another parameter, else from a database as read. Answers those copied
pub fn choice_take(data: &mut Value, resolver: &mut TableResolver, into_param: &str, name_list: &[String], from_param: &str, database_id: &str) -> Vec<String> {
    let mut have: Vec<String> = resolver.choice_list_of(into_param).iter().map(|one| text_at(one, "name").to_string()).collect();
    let mut made = Vec::new();
    let now = time_now();
    for name in name_list {
        if name.is_empty() || have.contains(name) {
            continue;
        }
        let mut found: Option<Value> = None;
        let mut said_from: Option<Value> = None;
        if !from_param.is_empty() && from_param != into_param {
            found = resolver.choice_by(from_param).get(name).cloned();
            if found.is_some() {
                said_from = Some(json!({ "kind": "choice", "param": from_param, "time": now }));
            }
        }
        if found.is_none() {
            let (database, external) = if !database_id.is_empty() {
                let database = resolver.store.find("database", database_id).map(Value::Object).unwrap_or_else(|| json!({}));
                let external = if database.as_object().is_some_and(|map| !map.is_empty()) { reading_active(&resolver.store.workspace, database_id).ok() } else { None };
                (database, external)
            } else {
                let param = if from_param.is_empty() { into_param } else { from_param };
                (database_of_param(resolver, param), resolver.external(param))
            };
            found = external.as_ref().and_then(|read| SchemaIndex::new(&read["schema"]).choice_by.get(name).cloned());
            if found.is_some() {
                let read_from = external.as_ref().and_then(|read| read.get("choiceFrom")).and_then(|by| by.get(name)).cloned().unwrap_or_else(|| json!({}));
                said_from = Some(json!({
                    "kind": "reading", "database": database.get("id"), "databaseName": database.get("name").filter(|one| truthy(Some(one))).or_else(|| database.get("id")),
                    "item": read_from.get("item"), "versionId": read_from.get("versionId"), "timeRead": read_from.get("timeRead"), "time": now,
                }));
            }
        }
        if let Some(found) = found {
            let mut one: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| !["param", "from", "localFrom"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
            one.insert("param".into(), json!(into_param));
            one.insert("from".into(), said_from.unwrap_or(Value::Null));
            data_list_push(data, "choiceList", Value::Object(one));
            have.push(name.clone());
            made.push(name.clone());
        }
    }
    if !made.is_empty() {
        tables_reread(data, resolver);
    }
    made
}

/// an option set copied into the plan as given, unless the parameter has one of its name already
pub fn choice_put(data: &mut Value, resolver: &mut TableResolver, param: &str, choice: &Value, said_from: &Value) {
    let name = text_at(choice, "name");
    if !name.is_empty() && !resolver.choice_by(param).contains_key(name) {
        let mut one: Map<String, Value> = choice.as_object().into_iter().flatten().filter(|(key, _)| !["param", "from", "localFrom"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        one.insert("param".into(), json!(param));
        one.insert("from".into(), said_from.clone());
        data_list_push(data, "choiceList", Value::Object(one));
        tables_reread(data, resolver);
    }
}

/// a table taken into the plan: named as said, refused when the parameter holds a table of its name
pub fn table_put(data: &mut Value, resolver: &mut TableResolver, mut table: Value, logical: &str, name: &str) -> Result<Value> {
    if let Some(Value::Array(version_list)) = table.get_mut("versionList") {
        if let Some(latest) = version_list.last_mut() {
            if !logical.is_empty() {
                latest["definition"]["logical"] = json!(logical);
            }
            if !name.is_empty() {
                latest["definition"]["name"] = json!(name);
            }
        }
    }
    let definition = version_latest(&table)["definition"].clone();
    if !truthy(definition.get("logical")) {
        return Err(invalid("a table has a logical name"));
    }
    let param = text_at(&table, "param").to_string();
    let logical_now = text_at(&definition, "logical").to_string();
    if resolver.tables.find(&param, &logical_now).is_some() {
        return Err(conflict(format!("the plan has a table {logical_now} in {param} already: choose it, or give the new one another logical name")));
    }
    data_list_push(data, "tableList", table.clone());
    tables_reread(data, resolver);
    Ok(table)
}

/// What a side of a user written names, as a table of the plan: { table, version }. A side naming what is
/// taken takes it into the plan, once, with the option sets its columns use
pub fn side_take(data: &mut Value, resolver: &mut TableResolver, reference: &Value, side: &str, user: &Value) -> Result<Value> {
    if !side_is_taken(reference) {
        let table_id = reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let is_version_said = reference.get("version").is_some_and(|one| !one.is_null() && one.as_str() != Some(""));
        if let Some(table) = resolver.tables.get(&table_id).filter(|_| !is_version_said) {
            return Ok(json!({ "table": table["id"], "version": version_latest(table)["number"] }));
        }
        let version = reference.get("version").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(1));
        return Ok(json!({ "table": table_id, "version": version }));
    }
    let param_id = text_of(&reference["param"]);
    let param = resolver.param_by_id.get(&param_id).cloned();
    if param.as_ref().is_none_or(|one| text_at(one, "type") != "database") {
        return Err(invalid(format!("the {side} table is assumed to be in a database parameter of the plan, not {param_id}")));
    }
    let logical = text_at(reference, "logical").to_string();
    let name = text_at(reference, "name").to_string();
    let has_definition = reference.get("definition").is_some_and(|one| !one.is_null());
    let table = if truthy(reference.get("table")) && !(has_definition || truthy(reference.get("copyOf")) || truthy(reference.get("from"))) {
        let wanted = text_of(&reference["table"]);
        if let Some(found) = resolver.tables.find(&param_id, &wanted) {
            return Ok(json!({ "table": found["id"], "version": version_latest(found)["number"] }));
        }
        let (read, read_from) = read_table(resolver, &param_id, "", &wanted)?;
        let table = table_put(data, resolver, table_new(&param_id, &read, Some(&read_from), "", "")?, &logical, &name)?;
        choice_take(data, resolver, &param_id, &choice_used_of(Some(&read)), "", "");
        table
    } else if has_definition {
        let table = table_put(data, resolver, table_new(&param_id, &reference["definition"], Some(&json!({ "kind": "new" })), "", "")?, &logical, &name)?;
        choice_take(data, resolver, &param_id, &choice_used_of(Some(&reference["definition"])), "", "");
        table
    } else if truthy(reference.get("copyOf")) {
        let copy_of = text_of(&reference["copyOf"]);
        let other = user.get(&copy_of).cloned().unwrap_or_else(|| json!({}));
        let other_table = resolver.tables.get(&other.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()).cloned();
        let other_version = other_table.as_ref().and_then(|table| version_get(table, other.get("version")).cloned());
        let (Some(other_table), Some(other_version)) = (other_table, other_version) else {
            return Err(invalid(format!("the {side} table is a copy of the {copy_of} table, which is not read yet")));
        };
        let from = json!({ "kind": "table", "table": other_table["id"], "tableName": table_label(&other_table, Some(&other_version)), "version": other_version["number"] });
        let table = table_put(data, resolver, table_new(&param_id, &other_version["definition"], Some(&from), "", "")?, &logical, &name)?;
        choice_take(data, resolver, &param_id, &choice_used_of(Some(&other_version["definition"])), text_at(&other_table, "param"), "");
        table
    } else {
        let said = &reference["from"];
        let (read, read_from) = read_table(resolver, text_at(said, "param"), text_at(said, "database"), text_at(said, "table"))?;
        let table = table_put(data, resolver, table_new(&param_id, &read, Some(&read_from), "", "")?, &logical, &name)?;
        choice_take(data, resolver, &param_id, &choice_used_of(Some(&read)), text_at(said, "param"), text_at(said, "database"));
        table
    };
    Ok(json!({ "table": table["id"], "version": 1 }))
}

/// a user whose sides name tables of the plan: what a side names to take is taken first, the source before
/// the target (a target may be a copy of the source)
pub fn sides_take(data: &mut Value, resolver: &mut TableResolver, user: &Value, is_target_optional: bool) -> Result<Value> {
    let mut out = user.clone();
    for side in SIDE_LIST {
        if is_target_optional && side == "target" && out.get(side).is_none_or(Value::is_null) {
            continue;
        }
        let reference = out.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let taken = side_take(data, resolver, &reference, side, &out)?;
        out[side] = taken;
    }
    Ok(out)
}
