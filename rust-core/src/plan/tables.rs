//! The tables of a plan worked on, whatever kind of plan it is (`dmt/plan/plan_take.py` table_*, choice_copy,
//! depend_*, and the users of a plan of `plan_document.py`): what a form offers of a parameter, a table of
//! the plan in detail, a table taken into the plan, changed, given a version, read by its users at a version,
//! removed; option sets copied in; what its users depend on pointed elsewhere, accepted, dropped.
//!
//! A kind of plan says what is its own (`PlanUsers`): its users (the actions of a check plan, the table maps
//! of a migration plan), what each names, how one is written, and its resolver.

use std::collections::BTreeMap;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};

use crate::plan::document::PlanDocument;
use crate::plan::resolve::TableResolver;
use crate::plan::table::{choice_used_of, column_check, definition_check, difference_text, python_str, table_difference, table_label, table_new, version_add, version_get, version_latest};
use crate::plan::take::{choice_take, read_table, table_put};
use crate::resource::Store;
use crate::schema::SchemaIndex;

/// the columns a user names on each side, and where: { side: { column: [where] } }
pub type Names = BTreeMap<String, BTreeMap<String, Vec<String>>>;

const TABLE_PATCH_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];

/// what a kind of plan answers of its users and of its resolver, for the work on its tables
pub trait PlanUsers {
    type Resolver<'a>;
    /// where its users are kept: actionList, tableMapList
    const USER_KEY: &'static str;
    /// how a message calls one: action, table map
    const WHO_WORD: &'static str;

    fn base<'r, 'a: 'r>(resolver: &'r mut Self::Resolver<'a>) -> &'r mut TableResolver<'a>;
    fn resolver<'a>(store: &'a Store, data: &Value) -> Result<Self::Resolver<'a>>;
    fn open(store: &Store, pid: &str) -> Result<PlanDocument>;
    /// the plan read is one Rust answers (else the call is passed on, before anything is written)
    fn held_check(store: &Store, pid: &str, data: &Value) -> Result<()>;
    /// the plan changed is still one Rust answers
    fn changed_check(data: &Value) -> Result<()>;
    fn user_names(user: &Value) -> Names;
    fn user_column_rename(user: &Value, side: &str, before: &str, after: &str) -> Value;
    /// the parts of a user naming a column taken out; refused where it cannot go without it
    fn user_column_drop(user: &Value, side: &str, column: &str) -> Result<Value>;
    /// a user put into the plan (replacing the one of its id, else last), what it expects written
    fn user_write<'a>(data: &mut Value, resolver: &mut Self::Resolver<'a>, uid: &str, user: &Value, is_accepted: bool) -> Result<Value>;
    /// the tables of the plan as its page lists them, and its parameters described: the plan resolved
    fn resolved_tables(store: &Store, data: &Value) -> Result<(Vec<Value>, Vec<Value>)>;
    fn plan_get(store: &Store, pid: &str) -> Result<Value>;
}

fn user_id(one: &Value) -> String {
    text_of(one.get("id").unwrap_or(&Value::Null))
}

// ---------- the tables as a page reads them

/// what each side of a user reads, as a page says it: { side: { id, version, param, logical, name, versionCount,
/// isLatest, isMissing? } }
pub fn table_by_side_of(base: &TableResolver, user: &Value) -> Value {
    let mut out = Map::new();
    for side in ["source", "target"] {
        if side == "target" && user.get("target").is_none() {
            continue;
        }
        let reference = user.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let table_id = reference.get("table").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let table = base.tables.get(&table_id);
        let version = table.and_then(|table| version_get(table, reference.get("version")));
        match (table, version) {
            (Some(table), Some(version)) => {
                let definition = &version["definition"];
                let count = list_at(table, "versionList").len();
                out.insert(
                    side.into(),
                    json!({ "id": table["id"], "version": version["number"], "param": table["param"], "logical": text_at(definition, "logical"), "name": text_at(definition, "name"),
                            "versionCount": count, "isLatest": version["number"].as_u64() == Some(count as u64) }),
                );
            }
            _ => {
                let expected = user.get("expect").and_then(|one| one.get(side)).and_then(|one| one.get("table")).cloned().unwrap_or_else(|| json!({}));
                out.insert(
                    side.into(),
                    json!({ "id": reference.get("table"), "version": reference.get("version"), "param": table.map(|one| one["param"].clone()).unwrap_or(Value::Null),
                            "logical": text_at(&expected, "logical"), "name": text_at(&expected, "name"), "isMissing": true }),
                );
            }
        }
    }
    Value::Object(out)
}

/// The tables of the plan as its page lists them: what each is, where it is assumed to be, where it came from,
/// its versions, the users reading each version ({who}List; label: how one is called), what it is against its
/// database as read
pub fn table_describe_list(base: &TableResolver, param_list: &[Value], user_out: &[Value], table_state: &Map<String, Value>, who: &str, label: &dyn Fn(&Value) -> String) -> Vec<Value> {
    let mut database_name: Map<String, Value> = Map::new();
    for param in param_list {
        let id = text_of(param.get("id").unwrap_or(&Value::Null));
        database_name.insert(id.clone(), param.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(id)));
    }
    for param in param_list {
        if text_at(param, "type") == "database" && truthy(param.get("database")) {
            let database_id = text_of(&param["database"]);
            let name = base.store.find("database", &database_id).and_then(|one| one.get("name").filter(|name| truthy(Some(name))).cloned()).unwrap_or_else(|| json!(database_id));
            database_name.insert(text_of(param.get("id").unwrap_or(&Value::Null)), name);
        }
    }
    let mut out = Vec::new();
    for table in &base.tables.table_list {
        let latest = version_latest(table);
        let table_id = text_at(table, "id");
        let mut reader_list = Vec::new();
        for one in user_out {
            for side in ["source", "target"] {
                let reference = one.get(side).cloned().unwrap_or_else(|| json!({}));
                if truthy(reference.get("table")) && reference.get("table").map(text_of).as_deref() == Some(table_id) {
                    reader_list.push(json!({ "id": one["id"], "name": label(one), "side": side, "version": reference.get("version"), "isLeftOut": truthy(one.get("isLeftOut")) }));
                }
            }
        }
        let definition = &latest["definition"];
        let param = text_at(table, "param");
        let version_list: Vec<Value> = list_at(table, "versionList")
            .iter()
            .map(|one| {
                let reader_count = reader_list.iter().filter(|each| each["version"] == one["number"]).count();
                json!({ "number": one["number"], "time": one.get("time"), "note": text_at(one, "note"), "columnCount": list_at(&one["definition"], "columnList").len(),
                        "logical": text_at(&one["definition"], "logical"), "readerCount": reader_count })
            })
            .collect();
        let mut said = Map::new();
        said.insert("id".into(), table["id"].clone());
        said.insert("param".into(), json!(param));
        said.insert("databaseName".into(), database_name.get(param).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(param)));
        said.insert("logical".into(), json!(text_at(definition, "logical")));
        said.insert("name".into(), json!(text_at(definition, "name")));
        said.insert("note".into(), json!(text_at(table, "note")));
        said.insert("from".into(), table.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})));
        said.insert("columnCount".into(), json!(list_at(definition, "columnList").len()));
        said.insert("version".into(), latest["number"].clone());
        said.insert("versionList".into(), json!(version_list));
        said.insert(format!("{who}List"), json!(reader_list));
        said.insert("isReferred".into(), json!(base.table_referred.contains_key(table_id)));
        said.insert("state".into(), table_state.get(table_id).cloned().unwrap_or_else(|| json!({ "state": "unused", "text": "" })));
        out.push(Value::Object(said));
    }
    out
}

/// every table of the plan with the definition of each version a user reads and of the latest: { id: { id,
/// param, version (the latest), versionCount, definitionByVersion: { number: definition } } }
pub fn table_by_id_of(base: &TableResolver) -> Value {
    let mut out = Map::new();
    for table in &base.tables.table_list {
        let table_id = text_at(table, "id").to_string();
        let latest = version_latest(table)["number"].as_i64().unwrap_or(0);
        let mut wanted: Vec<i64> = base.table_used.get(&table_id).map(|by| by.keys().copied().collect()).unwrap_or_default();
        wanted.push(latest);
        let definition_by: Map<String, Value> = list_at(table, "versionList")
            .iter()
            .filter(|one| one["number"].as_i64().is_some_and(|number| wanted.contains(&number)))
            .map(|one| (text_of(&one["number"]), one["definition"].clone()))
            .collect();
        out.insert(table_id.clone(), json!({ "id": table_id, "param": table["param"], "version": latest, "versionCount": list_at(table, "versionList").len(), "definitionByVersion": definition_by }));
    }
    Value::Object(out)
}

/// the option sets the tables of a plan use (the versions its users read and the latest), by parameter, of the
/// plan's own; and those its option set maps name: what its pages draw. A map not naming the parameter of a side
/// names the parameter of that name (is_param_side: a migration plan's), else nothing
pub fn choice_by_param_of(base: &TableResolver, data: &Value, choice_map_list: &[Value], is_param_side: bool) -> Value {
    let mut used_by_param: Vec<(String, Vec<String>)> = Vec::new();
    for table in list_at(data, "tableList") {
        let table_id = text_at(table, "id").to_string();
        let param = text_at(table, "param").to_string();
        let mut number_list: Vec<i64> = base.table_used.get(&table_id).map(|by| by.keys().copied().collect()).unwrap_or_default();
        let latest = version_latest(table)["number"].as_i64().unwrap_or(0);
        if !number_list.contains(&latest) {
            number_list.push(latest);
        }
        let used = match used_by_param.iter_mut().position(|(one, _)| *one == param) {
            Some(place) => &mut used_by_param[place].1,
            None => {
                used_by_param.push((param.clone(), Vec::new()));
                &mut used_by_param.last_mut().expect("just pushed").1
            }
        };
        for number in number_list {
            let version = version_get(table, Some(&json!(number)));
            for name in choice_used_of(version.map(|one| &one["definition"])) {
                if !used.contains(&name) {
                    used.push(name);
                }
            }
        }
    }
    let mut choice_by_param = Map::new();
    for (param, used) in &used_by_param {
        let found: Map<String, Value> = base.choice_by(param).into_iter().filter(|(name, _)| used.contains(name)).collect();
        choice_by_param.insert(param.clone(), Value::Object(found));
    }
    for one in choice_map_list {
        for side in ["source", "target"] {
            let said = one.get(side).cloned().unwrap_or_else(|| json!({}));
            let param = said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| if is_param_side { side.to_string() } else { String::new() });
            let name = said.get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if param.is_empty() || name.is_empty() {
                continue;
            }
            if let Some(choice) = base.choice_by(&param).get(&name).cloned() {
                let entry = choice_by_param.entry(param).or_insert_with(|| json!({}));
                entry[name.as_str()] = choice;
            }
        }
    }
    Value::Object(choice_by_param)
}

/// the users reading a table of the plan (by its id), each with the sides it is on
pub fn users_on<K: PlanUsers>(data: &Value, table: &str, side: &str) -> Vec<(Value, Vec<&'static str>)> {
    let mut out = Vec::new();
    for one in list_at(data, K::USER_KEY) {
        let sides: Vec<&'static str> = ["source", "target"]
            .into_iter()
            .filter(|each| (side.is_empty() || *each == side) && one.get(*each).and_then(|said| said.get("table")).filter(|value| truthy(Some(value))).map(text_of).as_deref() == Some(table))
            .collect();
        if !sides.is_empty() {
            out.push((one.clone(), sides));
        }
    }
    out
}

/// the users reading a table (those listed; none listed: all, on the side said or on either) moved to another
/// table or version: what each expects is kept, held against what it reads then
pub fn users_move<K: PlanUsers>(data: &mut Value, resolver: &mut K::Resolver<'_>, table: &str, to: &str, version: i64, side: &str, id_list: Option<&[String]>) -> Result<Vec<String>> {
    let mut changed = Vec::new();
    for (one, sides) in users_on::<K>(data, table, side) {
        let id = user_id(&one);
        if id_list.is_some_and(|list| !list.contains(&id)) {
            continue;
        }
        let mut next = one.clone();
        for each in sides {
            next[each] = json!({ "table": to, "version": version });
        }
        if next != one {
            K::user_write(data, resolver, &id, &next, false)?;
            changed.push(id);
        }
    }
    Ok(changed)
}

/// What a form offers of a database parameter: its tables and option sets of concern, the plan's own there
/// over its database as read
pub fn tables_offered<K: PlanUsers>(store: &Store, data: &Value, param: &str) -> Result<Value> {
    let mut resolver = K::resolver(store, data)?;
    let base = K::base(&mut resolver);
    let Some(reading) = base.reading(param) else {
        return Err(invalid(format!("the plan has no database parameter {param}, or nothing is known of its tables: scan the tables of its database, or make a table in the plan")));
    };
    let mut used: [Vec<String>; 2] = [Vec::new(), Vec::new()];
    for user in list_at(data, K::USER_KEY) {
        for (index, side) in ["source", "target"].iter().enumerate() {
            let table_id = user.get(*side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if let Some(table) = base.tables.get(&table_id).filter(|table| text_at(table, "param") == param) {
                used[index].push(text_at(table, "id").to_string());
            }
        }
    }
    let read_set: Vec<String> = base.external(param).map(|read| list_at(&read["schema"], "tableList").iter().map(|one| text_at(one, "logical").to_string()).collect()).unwrap_or_default();
    let table_list: Vec<Value> = list_at(&reading["schema"], "tableList")
        .iter()
        .map(|table| {
            let logical = text_at(table, "logical");
            let said_from = reading.get("tableFrom").and_then(|from| from.get(logical)).cloned().unwrap_or_else(|| json!({}));
            let table_id = said_from.get("tableId").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            json!({
                "logical": logical, "name": Some(text_at(table, "name")).filter(|one| !one.is_empty()).unwrap_or(logical), "isCustom": truthy(table.get("isCustom")), "isIntersect": truthy(table.get("isIntersect")),
                "columnCount": list_at(table, "columnList").len(), "timeRead": said_from.get("timeRead"), "tableId": if table_id.is_empty() { Value::Null } else { json!(table_id) },
                "version": said_from.get("version"), "isPlan": !table_id.is_empty(), "isRead": read_set.iter().any(|one| one == logical),
                "isSource": !table_id.is_empty() && used[0].contains(&table_id), "isTarget": !table_id.is_empty() && used[1].contains(&table_id),
            })
        })
        .collect();
    let choice_list: Vec<Value> = list_at(&reading["schema"], "choiceList")
        .iter()
        .map(|choice| {
            let name = text_at(choice, "name");
            let is_plan = reading.get("choiceFrom").and_then(|from| from.get(name)).is_some_and(|from| truthy(from.get("isPlan")));
            json!({ "name": name, "displayName": text_at(choice, "displayName"), "isGlobal": truthy(choice.get("isGlobal")), "optionCount": list_at(choice, "optionList").len(), "isPlan": is_plan })
        })
        .collect();
    Ok(json!({ "time": reading["meta"].get("time"), "concern": reading.get("concern"), "tableList": table_list, "choiceList": choice_list }))
}

/// A table of the plan (table: its id) in detail; or, with param and the logical name of a table, that table
/// among the definitions of the parameter
pub fn table_detail<K: PlanUsers>(store: &Store, data: &Value, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    let mut resolver = K::resolver(store, data)?;
    let base = K::base(&mut resolver);
    let Some(found) = base.tables.get(table).cloned() else {
        if param.is_empty() {
            return Err(not_found(format!("the plan has no table {table}")));
        }
        let reading = base.reading(param);
        let definition = base.definition(param).and_then(|read| SchemaIndex::new(&read["schema"]).table(table).cloned());
        let Some(definition) = definition else {
            return Err(not_found(format!("nothing defined of the parameter {param} is a table {table}")));
        };
        let own = base.tables.find(param, table).cloned();
        let is_of_concern = reading.is_some_and(|read| list_at(&read["schema"], "tableList").iter().any(|one| text_at(one, "logical") == table));
        return Ok(json!({ "param": param, "table": definition, "isOfConcern": is_of_concern, "tableId": own.as_ref().map(|one| one["id"].clone()), "isPlan": own.is_some() }));
    };
    let Some(chosen) = version_get(&found, version).cloned() else {
        return Err(not_found(format!("the table {} has no version {}", table_label(&found, None), python_str(version))));
    };
    let (described_list, param_list) = K::resolved_tables(store, data)?;
    let described = described_list.into_iter().find(|one| one["id"] == found["id"]).unwrap_or(Value::Null);
    let param_of = text_at(&found, "param").to_string();
    let external = base.external(&param_of);
    let logical = text_at(&chosen["definition"], "logical").to_string();
    let mut difference = match &external {
        Some(read) => table_difference(&chosen["definition"], SchemaIndex::new(&read["schema"]).table(&logical)),
        None => json!({ "state": "unknown" }),
    };
    difference["text"] = json!(if external.is_some() { difference_text(&difference) } else { String::new() });
    let choice_by = base.choice_by(&param_of);
    let used = choice_used_of(Some(&chosen["definition"]));
    let mut out = described.as_object().cloned().unwrap_or_default();
    out.insert("versionNumber".into(), chosen["number"].clone());
    out.insert("isLatest".into(), json!(chosen["number"].as_u64() == Some(list_at(&found, "versionList").len() as u64)));
    out.insert("definition".into(), chosen["definition"].clone());
    out.insert("difference".into(), difference);
    out.insert("readTime".into(), external.as_ref().and_then(|read| read.get("meta")).and_then(|meta| meta.get("time")).cloned().unwrap_or(Value::Null));
    out.insert("choiceList".into(), json!(used.iter().filter_map(|name| choice_by.get(name).cloned()).collect::<Vec<_>>()));
    out.insert("choiceMissingList".into(), json!(used.iter().filter(|name| !choice_by.contains_key(*name)).collect::<Vec<_>>()));
    out.insert(
        "paramOptionList".into(),
        json!(param_list.iter().filter(|one| text_at(one, "type") == "database").map(|one| json!({ "id": one["id"], "name": one.get("name").filter(|name| truthy(Some(name))).cloned().unwrap_or_else(|| one["id"].clone()) })).collect::<Vec<_>>()),
    );
    Ok(Value::Object(out))
}

/// a table of the plan as its document holds it (changed in place)
pub fn table_of_plan<'d>(data: &'d mut Value, table_id: &str) -> Result<&'d mut Value> {
    let Some(Value::Array(list)) = data.get_mut("tableList") else { return Err(not_found(format!("the plan has no table {table_id}"))) };
    list.iter_mut().find(|one| text_at(one, "id") == table_id).ok_or_else(|| not_found(format!("the plan has no table {table_id}")))
}

fn latest_definition_mut(table: &mut Value) -> &mut Value {
    let list = table["versionList"].as_array_mut().expect("a table holds its versions");
    &mut list.last_mut().expect("a table holds a version")["definition"]
}

/// what a call on the tables of a plan is: the plan read, held to what Rust answers, changed, written
pub fn plan_changed<K: PlanUsers>(store: &mut Store, pid: &str, change: &mut dyn FnMut(&Store, &mut Value) -> Result<String>) -> Result<Value> {
    let mut plan = K::open(store, pid)?;
    K::held_check(store, pid, &plan.data)?;
    let mut data = plan.data.clone();
    let note = change(store, &mut data)?;
    K::changed_check(&data)?;
    plan.data = data;
    plan.write(store, &note)?;
    Ok(plan.data)
}

/// the table of a plan in detail with the plan: what a change of a table answers
pub fn table_answer<K: PlanUsers>(store: &Store, pid: &str, table: &str) -> Result<Value> {
    let plan = K::open(store, pid)?;
    let mut out = table_detail::<K>(store, &plan.data, table, "", None)?;
    out["plan"] = K::plan_get(store, pid)?;
    Ok(out)
}

/// A table taken into the plan, assumed to be in a database parameter, copied once from wherever it was;
/// answers its id
pub fn table_add<K: PlanUsers>(store: &Store, data: &mut Value, param: &str, from_said: Option<&Value>, logical: &str, name: &str, note: &str) -> Result<(String, String)> {
    let mut resolver = K::resolver(store, data)?;
    let base = K::base(&mut resolver);
    if base.param_by_id.get(param).is_none_or(|one| text_at(one, "type") != "database") {
        return Err(invalid(format!("a table of the plan is assumed to be in a database parameter of the plan, not {}", if param.is_empty() { "nothing" } else { param })));
    }
    let said = from_said.filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}));
    let table = if said.get("definition").is_some_and(|one| !one.is_null()) {
        let mut from = Map::new();
        from.insert("kind".into(), json!("file"));
        if let Some(file) = said.get("file").filter(|one| truthy(Some(one))) {
            from.insert("file".into(), json!(text_of(file)));
        }
        let made = table_new(param, &definition_check(&said["definition"])?, Some(&Value::Object(from)), note, "")?;
        table_put(data, base, made, logical, name)?
    } else if truthy(said.get("table")) && base.tables.get(&text_of(&said["table"])).is_some() {
        let other = base.tables.get(&text_of(&said["table"])).cloned().expect("found above");
        let Some(other_version) = version_get(&other, said.get("version")).cloned() else {
            return Err(not_found(format!("the table {} has no version {}", table_label(&other, None), python_str(said.get("version")))));
        };
        let from = json!({ "kind": "table", "table": other["id"], "tableName": table_label(&other, Some(&other_version)), "version": other_version["number"] });
        let made = table_put(data, base, table_new(param, &other_version["definition"], Some(&from), note, "")?, logical, name)?;
        choice_take(data, base, param, &choice_used_of(Some(&other_version["definition"])), text_at(&other, "param"), "");
        made
    } else if truthy(said.get("table")) {
        let from_param = if truthy(said.get("param")) { text_of(&said["param"]) } else if truthy(said.get("database")) { String::new() } else { param.to_string() };
        let database = said.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let (read, read_from) = read_table(base, &from_param, &database, &text_of(&said["table"]))?;
        let made = table_put(data, base, table_new(param, &read, Some(&read_from), note, "")?, logical, name)?;
        choice_take(data, base, param, &choice_used_of(Some(&read)), &said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), &database);
        made
    } else {
        if logical.is_empty() {
            return Err(invalid("a table written new is given its logical name"));
        }
        let definition = definition_check(&json!({ "logical": logical, "name": name, "columnList": [] }))?;
        table_put(data, base, table_new(param, &definition, Some(&json!({ "kind": "new" })), note, "")?, "", "")?
    };
    Ok((text_at(&table, "id").to_string(), format!("table {} taken into the plan", table_label(&table, None))))
}

/// A table of the plan changed: where it is assumed to be, its note, what its latest version says of itself
pub fn table_set<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, patch: &Value) -> Result<String> {
    let mut resolver = K::resolver(store, data)?;
    let base = K::base(&mut resolver);
    table_of_plan(data, table)?;
    let found_param = text_at(table_of_plan(data, table)?, "param").to_string();
    if let Some(param) = patch.get("param").filter(|one| !one.is_null()).map(text_of).filter(|one| *one != found_param) {
        if base.param_by_id.get(&param).is_none_or(|one| text_at(one, "type") != "database") {
            return Err(invalid(format!("a table of the plan is assumed to be in a database parameter of the plan, not {param}")));
        }
        let logical = text_at(&version_latest(table_of_plan(data, table)?)["definition"], "logical").to_string();
        if base.tables.find(&param, &logical).is_some() {
            return Err(conflict(format!("the plan has a table {logical} in {param} already")));
        }
        let found = table_of_plan(data, table)?;
        found["param"] = json!(param);
        let used = choice_used_of(Some(&version_latest(found)["definition"]));
        let from_param = base.tables.get(table).map(|one| text_at(one, "param").to_string()).unwrap_or_default();
        choice_take(data, base, &param, &used, &from_param, "");
    }
    if let Some(note) = patch.get("note").filter(|one| !one.is_null()) {
        table_of_plan(data, table)?["note"] = json!(text_of(note));
    }
    let param_now = text_at(table_of_plan(data, table)?, "param").to_string();
    for key in TABLE_PATCH_KEY_LIST {
        let Some(value) = patch.get(key).filter(|one| !one.is_null()) else { continue };
        let value = text_of(value).trim().to_string();
        if key == "logical" {
            let mut said = latest_definition_mut(table_of_plan(data, table)?).clone();
            said["logical"] = json!(value);
            said["columnList"] = json!([]);
            definition_check(&said)?;
            if let Some(other) = base.tables.find(&param_now, &value) {
                if text_at(other, "id") != table {
                    return Err(conflict(format!("the plan has a table {value} in {param_now} already")));
                }
            }
        }
        let definition = latest_definition_mut(table_of_plan(data, table)?);
        if value.is_empty() {
            if let Some(map) = definition.as_object_mut() {
                map.remove(key);
            }
        } else {
            definition[key] = json!(value);
        }
    }
    Ok(format!("table {} changed", table_label(table_of_plan(data, table)?, None)))
}

/// A column of the latest version of a table of the plan written (column: its logical name before; none: a new
/// column, last)
pub fn table_column_set<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, column_said: &Value, column: &str) -> Result<String> {
    let written = column_check(column_said)?;
    let found = table_of_plan(data, table)?;
    let param = text_at(found, "param").to_string();
    let definition = latest_definition_mut(found);
    let logical = text_at(definition, "logical").to_string();
    let column_list = list_at(definition, "columnList").to_vec();
    let written_logical = text_at(&written, "logical").to_string();
    if column_list.iter().any(|one| text_at(one, "logical") == written_logical && text_at(one, "logical") != column) {
        return Err(conflict(format!("the table {logical} has a column {written_logical} already")));
    }
    if !column.is_empty() {
        if !column_list.iter().any(|one| text_at(one, "logical") == column) {
            return Err(not_found(format!("the table {logical} has no column {column}")));
        }
        definition["columnList"] = json!(column_list.iter().map(|one| if text_at(one, "logical") == column { written.clone() } else { one.clone() }).collect::<Vec<_>>());
    } else {
        let mut next = column_list.clone();
        next.push(written.clone());
        definition["columnList"] = json!(next);
    }
    if let Some(choice) = written.get("choice").filter(|one| truthy(Some(one))).map(text_of) {
        let mut resolver = K::resolver(store, data)?;
        choice_take(data, K::base(&mut resolver), &param, &[choice], "", "");
    }
    Ok(format!("column {written_logical} of {logical}"))
}

/// a column taken out of the latest version of a table of the plan
pub fn table_column_remove(data: &mut Value, table: &str, column: &str) -> Result<String> {
    let definition = latest_definition_mut(table_of_plan(data, table)?);
    let logical = text_at(definition, "logical").to_string();
    if !list_at(definition, "columnList").iter().any(|one| text_at(one, "logical") == column) {
        return Err(not_found(format!("the table {logical} has no column {column}")));
    }
    let kept: Vec<Value> = list_at(definition, "columnList").iter().filter(|one| text_at(one, "logical") != column).cloned().collect();
    definition["columnList"] = json!(kept);
    Ok(format!("column {column} of {logical} removed"))
}

/// A new version of a table of the plan, the latest from then on: the latest copied, or copied again from its
/// database as read; with is_moved every user reading the table reads it
pub fn table_version_add<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, note: &str, is_read: bool, is_moved: bool) -> Result<String> {
    let mut resolver = K::resolver(store, data)?;
    let found = table_of_plan(data, table)?.clone();
    let mut definition = None;
    let mut said_note = note.to_string();
    let param = text_at(&found, "param").to_string();
    if is_read {
        let logical = text_at(&version_latest(&found)["definition"], "logical").to_string();
        let (read, read_from) = read_table(K::base(&mut resolver), &param, "", &logical)?;
        if said_note.is_empty() {
            said_note = "copied again from its database as read".into();
        }
        table_of_plan(data, table)?["from"] = read_from;
        choice_take(data, K::base(&mut resolver), &param, &choice_used_of(Some(&read)), "", "");
        definition = Some(read);
    }
    let made = version_add(table_of_plan(data, table)?, definition.as_ref(), if said_note.is_empty() { "a new version" } else { &said_note }, "");
    if is_moved {
        K::base(&mut resolver).tables_set(list_at(data, "tableList"), list_at(data, "choiceList"));
        users_move::<K>(data, &mut resolver, table, table, made["number"].as_i64().unwrap_or(1), "", None)?;
    }
    Ok(format!("version {} of {}", text_of(&made["number"]), table_label(table_of_plan(data, table)?, None)))
}

/// the users reading a table of the plan moved to one of its versions: (the users changed, the note)
pub fn table_use<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, version: &Value, id_list: Option<&[String]>, side: &str) -> Result<(Vec<String>, String)> {
    let mut resolver = K::resolver(store, data)?;
    let found = K::base(&mut resolver).tables.must(table)?.clone();
    let Some(chosen) = version_get(&found, Some(version)).cloned() else {
        return Err(not_found(format!("the table {} has no version {}", table_label(&found, None), python_str(Some(version)))));
    };
    let changed = users_move::<K>(data, &mut resolver, table, table, chosen["number"].as_i64().unwrap_or(1), side, id_list)?;
    Ok((changed, format!("{}s of {} on version {}", K::WHO_WORD, table_label(&found, None), text_of(&chosen["number"]))))
}

/// a table taken out of the plan: refused while a user reads it
pub fn table_remove<K: PlanUsers>(data: &mut Value, table: &str) -> Result<String> {
    let label = table_label(table_of_plan(data, table)?, None);
    let used: Vec<String> = users_on::<K>(data, table, "").iter().map(|(one, _)| one.get("name").filter(|name| truthy(Some(name))).or_else(|| one.get("id")).map(text_of).unwrap_or_default()).collect();
    if !used.is_empty() {
        return Err(conflict(format!(
            "the table {label} is read by {}{}: point them at another table first",
            used.iter().take(6).cloned().collect::<Vec<_>>().join(", "),
            if used.len() > 6 { " and more" } else { "" }
        )));
    }
    let kept: Vec<Value> = list_at(data, "tableList").iter().filter(|one| text_at(one, "id") != table).cloned().collect();
    data["tableList"] = json!(kept);
    Ok(format!("table {label} removed"))
}

/// option sets copied into the plan from the database a parameter is bound to, as read: (made, missing)
pub fn choice_copy<K: PlanUsers>(store: &Store, data: &mut Value, param: &str, choice_list: &[String]) -> Result<(Vec<String>, Vec<String>)> {
    let mut resolver = K::resolver(store, data)?;
    let base = K::base(&mut resolver);
    if base.param_by_id.get(param).is_none_or(|one| text_at(one, "type") != "database") {
        return Err(invalid(format!("the plan has no database parameter {param}")));
    }
    let made = choice_take(data, base, param, choice_list, "", "");
    let have = base.choice_by(param);
    let missing = choice_list.iter().filter(|name| !made.contains(name) && !have.contains_key(*name)).cloned().collect();
    Ok((made, missing))
}

/// without param, the tables of the plan; with a database parameter, what a form offers of it
pub fn table_list<K: PlanUsers>(store: &Store, pid: &str, param: &str) -> Result<Value> {
    let plan = K::open(store, pid)?;
    K::held_check(store, pid, &plan.data)?;
    if param.is_empty() {
        return Ok(json!({ "tableList": K::resolved_tables(store, &plan.data)?.0 }));
    }
    tables_offered::<K>(store, &plan.data, param)
}

/// a table of the plan, or one among the definitions of a parameter
pub fn table_get<K: PlanUsers>(store: &Store, pid: &str, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    let plan = K::open(store, pid)?;
    K::held_check(store, pid, &plan.data)?;
    table_detail::<K>(store, &plan.data, table, param, version)
}

// ---------- what is not found as expected, processed

/// what the users depend on pointed at another: another table or version, or another column of it
pub fn depend_rebind<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, to: &str, column: &str, side: &str, version: Option<&Value>) -> Result<(Vec<String>, String)> {
    if !side.is_empty() && !["source", "target"].contains(&side) {
        return Err(invalid("a side is one of ('source', 'target')"));
    }
    let found = users_on::<K>(data, table, side);
    if found.is_empty() {
        return Err(not_found(format!("no {} of the plan reads the table {table}{}", K::WHO_WORD, if side.is_empty() { String::new() } else { format!(" as its {side}") })));
    }
    let mut resolver = K::resolver(store, data)?;
    let mut changed = Vec::new();
    let said;
    if !column.is_empty() {
        if to.is_empty() {
            return Err(invalid("pointed at which column? Say it as to"));
        }
        for (user, sides) in found {
            let mut next = user.clone();
            let mut is_changed = false;
            for each in sides {
                if K::user_names(&next).get(each).is_some_and(|by| by.contains_key(column)) {
                    next = K::user_column_rename(&next, each, column, to);
                    is_changed = true;
                }
            }
            if is_changed {
                let id = user_id(&user);
                K::user_write(data, &mut resolver, &id, &next, false)?;
                changed.push(id);
            }
        }
        if changed.is_empty() {
            return Err(not_found(format!("no {} of the plan names the column {column} of the table {table}", K::WHO_WORD)));
        }
        said = format!("{column} pointed at {to}");
    } else {
        let target_id = if to.is_empty() { table } else { to };
        let target = K::base(&mut resolver).tables.get(target_id).cloned().ok_or_else(|| not_found(format!("the plan has no table {target_id}")))?;
        let Some(chosen) = version_get(&target, version).cloned() else {
            return Err(not_found(format!("the table {} has no version {}", table_label(&target, None), python_str(version))));
        };
        changed = users_move::<K>(data, &mut resolver, table, text_at(&target, "id"), chosen["number"].as_i64().unwrap_or(1), side, None)?;
        said = format!("pointed at {} v{}", table_label(&target, Some(&chosen)), text_of(&chosen["number"]));
    }
    Ok((changed, format!("the table {table} {said}")))
}

/// what is found now taken as what is expected: of a user, of the users reading a table, of all
pub fn depend_accept<K: PlanUsers>(store: &Store, data: &mut Value, uid: &str, table: &str) -> Result<Vec<String>> {
    let mut resolver = K::resolver(store, data)?;
    let mut changed = Vec::new();
    for one in list_at(data, K::USER_KEY).to_vec() {
        let id = user_id(&one);
        if !uid.is_empty() && id != uid {
            continue;
        }
        if !table.is_empty() && !["source", "target"].iter().any(|side| one.get(*side).and_then(|said| said.get("table")).filter(|value| truthy(Some(value))).map(text_of).as_deref() == Some(table)) {
            continue;
        }
        K::user_write(data, &mut resolver, &id, &one, true)?;
        changed.push(id);
    }
    Ok(changed)
}

/// the parts naming a column of a table of the plan taken out of every user reading it
pub fn depend_drop<K: PlanUsers>(store: &Store, data: &mut Value, table: &str, column: &str, side: &str) -> Result<Vec<String>> {
    let mut resolver = K::resolver(store, data)?;
    let mut changed = Vec::new();
    for (one, sides) in users_on::<K>(data, table, side) {
        let mut next = one.clone();
        for each in sides {
            next = K::user_column_drop(&next, each, column)?;
        }
        // python holds every user on the table changed: what it drops is a copy, whatever it dropped
        let id = user_id(&one);
        K::user_write(data, &mut resolver, &id, &next, false)?;
        changed.push(id);
    }
    Ok(changed)
}

/// What the plan still takes from a database parameter, copied into it, so it no longer depends on it; nothing of
/// its users changes. The option sets its tables use that the plan lacks are copied from its database as read,
/// and (is_scope_taken) the scopes of that database it narrows its tables or option sets by are copied into the
/// plan, the parameter naming the copies (scope_key_list: the keys a parameter names them by). What is not there
/// to copy is said: { tableList, choiceList, notFoundList, scopeList }
pub fn localize_database<K: PlanUsers>(store: &mut Store, pid: &str, param: &str, choice_list: Option<&[String]>, is_scope_taken: bool, scope_key_list: &[&str]) -> Result<Value> {
    let mut plan = K::open(store, pid)?;
    K::held_check(store, pid, &plan.data)?;
    let mut data = plan.data.clone();
    let Some(mut said) = list_at(&data, "paramList").iter().find(|one| one.get("id").is_some_and(|id| text_of(id) == param)).cloned() else {
        return Err(not_found(format!("the plan has no parameter {param}")));
    };
    let (choice_made, not_found_list) = {
        let mut resolver = K::resolver(store, &data)?;
        let base = K::base(&mut resolver);
        let wanted: Vec<String> = match choice_list {
            Some(list) => list.to_vec(),
            None => {
                let mut name_list: Vec<String> = Vec::new();
                for table in base.tables.of_param(param) {
                    for one in list_at(table, "versionList") {
                        for name in choice_used_of(one.get("definition")) {
                            if !name_list.contains(&name) {
                                name_list.push(name);
                            }
                        }
                    }
                }
                name_list.sort();
                name_list
            }
        };
        let mut made = Vec::new();
        if truthy(said.get("database")) && store.find("database", &text_of(&said["database"])).is_some() {
            made = choice_take(&mut data, base, param, &wanted, "", "");
        }
        let have = base.choice_by(param);
        let missing: Vec<Value> = wanted.iter().filter(|name| !have.contains_key(*name)).map(|name| json!({ "kind": "choice", "name": name })).collect();
        (made, missing)
    };
    let mut scope_list = Vec::new();
    if is_scope_taken && truthy(said.get("database")) {
        let database = said["database"].clone();
        for key in scope_key_list {
            let reference = said.get(*key).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            if truthy(reference.get("scope")) && reference.get("holder") == Some(&database) {
                let made = crate::scope::scope_import(store, pid, &text_of(&database), &text_of(&reference["scope"]), "")?;
                let mut next = reference.as_object().cloned().unwrap_or_default();
                next.insert("holder".into(), json!(pid));
                next.insert("scope".into(), made["id"].clone());
                said[*key] = Value::Object(next);
                scope_list.push(json!({ "key": key, "scope": made["id"], "name": made.get("name") }));
            }
        }
    }
    let param_list: Vec<Value> = list_at(&data, "paramList").iter().map(|one| if one.get("id").is_some_and(|id| text_of(id) == param) { said.clone() } else { one.clone() }).collect();
    data["paramList"] = json!(param_list);
    K::changed_check(&data)?;
    plan.data = data;
    plan.write(store, &format!("what is taken from {param} localized"))?;
    Ok(json!({ "tableList": [], "choiceList": choice_made, "notFoundList": not_found_list, "scopeList": scope_list }))
}
