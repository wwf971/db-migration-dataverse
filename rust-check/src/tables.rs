//! The tables of a check plan worked on (`dmt/plan/plan_take.py` table_*, choice_copy, as a check plan uses
//! them; `dmt/check/check_plan.py` plan_table_*): what a form offers of a parameter, a table of the plan in
//! detail, a table taken into the plan, changed, given a version, read by its actions at a version, removed;
//! option sets copied in.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::plan::table::{choice_used_of, column_check, definition_check, difference_text, table_difference, table_label, table_new, version_add, version_get, version_latest};
use dmt_core::plan::take::{choice_take, read_table, table_put};
use dmt_core::resource::Store;
use dmt_core::schema::SchemaIndex;

use crate::action::action_write;
use crate::plan::{here_check, plan_get, plan_open, plan_resolve, table_describe_list_of};
use crate::resolve::PlanResolver;

const TABLE_PATCH_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];

fn resolver_of<'a>(store: &'a Store, data: &Value) -> Result<PlanResolver<'a>> {
    let option = crate::plan::option_resolve(store, data.get("option"))?;
    let map_by: Map<String, Value> = crate::plan::choice_map_list_of(data).into_iter().collect();
    Ok(PlanResolver::new(store, list_at(data, "paramList"), map_by, option, list_at(data, "tableList"), list_at(data, "choiceList")))
}

/// the users of a table: the actions reading it, each with the sides it is on
pub fn users_on(data: &Value, table: &str, side: &str) -> Vec<(Value, Vec<&'static str>)> {
    let mut out = Vec::new();
    for one in list_at(data, "actionList") {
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

/// the actions reading a table (those listed; none listed: all, on the side said or on either) moved to
/// another table or version: what each expects is kept, held against what it reads then
pub fn users_move(data: &mut Value, resolver: &mut PlanResolver, table: &str, to: &str, version: i64, side: &str, id_list: Option<&[String]>) -> Result<Vec<String>> {
    let mut changed = Vec::new();
    for (one, sides) in users_on(data, table, side) {
        let id = text_of(one.get("id").unwrap_or(&Value::Null));
        if id_list.is_some_and(|list| !list.contains(&id)) {
            continue;
        }
        let mut next = one.clone();
        for each in sides {
            next[each] = json!({ "table": to, "version": version });
        }
        if next != one {
            action_write(data, resolver, &id, &next, false)?;
            changed.push(id);
        }
    }
    Ok(changed)
}

/// What a form offers of a database parameter: its tables and option sets of concern, the plan's own there
/// over its database as read
fn tables_offered(store: &Store, data: &Value, param: &str) -> Result<Value> {
    let mut resolver = resolver_of(store, data)?;
    let Some(reading) = resolver.base.reading(param) else {
        return Err(invalid(format!("the plan has no database parameter {param}, or nothing is known of its tables: scan the tables of its database, or make a table in the plan")));
    };
    let mut used: [Vec<String>; 2] = [Vec::new(), Vec::new()];
    for user in list_at(data, "actionList") {
        for (index, side) in ["source", "target"].iter().enumerate() {
            let table_id = user.get(*side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            if let Some(table) = resolver.base.tables.get(&table_id).filter(|table| text_at(table, "param") == param) {
                used[index].push(text_at(table, "id").to_string());
            }
        }
    }
    let read_set: Vec<String> = resolver.base.external(param).map(|read| list_at(&read["schema"], "tableList").iter().map(|one| text_at(one, "logical").to_string()).collect()).unwrap_or_default();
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
fn table_detail(store: &Store, data: &Value, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    let mut resolver = resolver_of(store, data)?;
    let Some(found) = resolver.base.tables.get(table).cloned() else {
        if param.is_empty() {
            return Err(not_found(format!("the plan has no table {table}")));
        }
        let reading = resolver.base.reading(param);
        let definition = resolver.base.definition(param).and_then(|read| SchemaIndex::new(&read["schema"]).table(table).cloned());
        let Some(definition) = definition else {
            return Err(not_found(format!("nothing defined of the parameter {param} is a table {table}")));
        };
        let own = resolver.base.tables.find(param, table).cloned();
        let is_of_concern = reading.is_some_and(|read| list_at(&read["schema"], "tableList").iter().any(|one| text_at(one, "logical") == table));
        return Ok(json!({ "param": param, "table": definition, "isOfConcern": is_of_concern, "tableId": own.as_ref().map(|one| one["id"].clone()), "isPlan": own.is_some() }));
    };
    let Some(chosen) = version_get(&found, version).cloned() else {
        return Err(not_found(format!("the table {} has no version {}", table_label(&found, None), dmt_core::plan::table::python_str(version))));
    };
    let resolved = plan_resolve(store, data)?;
    let described = table_describe_list_of(store, data, &resolved).into_iter().find(|one| one["id"] == found["id"]).unwrap_or(Value::Null);
    let mut resolver = resolved.resolver;
    let param_of = text_at(&found, "param").to_string();
    let external = resolver.base.external(&param_of);
    let logical = text_at(&chosen["definition"], "logical").to_string();
    let mut difference = match &external {
        Some(read) => table_difference(&chosen["definition"], SchemaIndex::new(&read["schema"]).table(&logical)),
        None => json!({ "state": "unknown" }),
    };
    difference["text"] = json!(if external.is_some() { difference_text(&difference) } else { String::new() });
    let choice_by = resolver.base.choice_by(&param_of);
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
        json!(resolved.param_list.iter().filter(|one| text_at(one, "type") == "database").map(|one| json!({ "id": one["id"], "name": one.get("name").filter(|name| truthy(Some(name))).cloned().unwrap_or_else(|| one["id"].clone()) })).collect::<Vec<_>>()),
    );
    Ok(Value::Object(out))
}

fn table_of_plan<'d>(data: &'d mut Value, table_id: &str) -> Result<&'d mut Value> {
    let Some(Value::Array(list)) = data.get_mut("tableList") else { return Err(not_found(format!("the plan has no table {table_id}"))) };
    list.iter_mut().find(|one| text_at(one, "id") == table_id).ok_or_else(|| not_found(format!("the plan has no table {table_id}")))
}

fn latest_definition_mut(table: &mut Value) -> &mut Value {
    let list = table["versionList"].as_array_mut().expect("a table holds its versions");
    &mut list.last_mut().expect("a table holds a version")["definition"]
}

/// what a call on the tables of a plan is: the plan read, held to what Rust answers, changed, written
fn plan_changed(store: &mut Store, pid: &str, change: &mut dyn FnMut(&Store, &mut Value) -> Result<String>) -> Result<Value> {
    let mut plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let mut data = plan.data.clone();
    let note = change(store, &mut data)?;
    crate::resolve::resolvable_check(&data)?;
    plan.data = data;
    plan.write(store, &note)?;
    Ok(plan.data)
}

/// A table taken into the plan, assumed to be in a database parameter, copied once from wherever it was
pub fn plan_table_add(store: &mut Store, pid: &str, param: &str, from_said: Option<&Value>, logical: &str, name: &str, note: &str) -> Result<Value> {
    let mut made_id = String::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        if resolver.base.param_by_id.get(param).is_none_or(|one| text_at(one, "type") != "database") {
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
            table_put(data, &mut resolver.base, made, logical, name)?
        } else if truthy(said.get("table")) && resolver.base.tables.get(&text_of(&said["table"])).is_some() {
            let other = resolver.base.tables.get(&text_of(&said["table"])).cloned().expect("found above");
            let Some(other_version) = version_get(&other, said.get("version")).cloned() else {
                return Err(not_found(format!("the table {} has no version {}", table_label(&other, None), dmt_core::plan::table::python_str(said.get("version")))));
            };
            let from = json!({ "kind": "table", "table": other["id"], "tableName": table_label(&other, Some(&other_version)), "version": other_version["number"] });
            let made = table_put(data, &mut resolver.base, table_new(param, &other_version["definition"], Some(&from), note, "")?, logical, name)?;
            choice_take(data, &mut resolver.base, param, &choice_used_of(Some(&other_version["definition"])), text_at(&other, "param"), "");
            made
        } else if truthy(said.get("table")) {
            let from_param = if truthy(said.get("param")) { text_of(&said["param"]) } else if truthy(said.get("database")) { String::new() } else { param.to_string() };
            let database = said.get("database").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
            let (read, read_from) = read_table(&mut resolver.base, &from_param, &database, &text_of(&said["table"]))?;
            let made = table_put(data, &mut resolver.base, table_new(param, &read, Some(&read_from), note, "")?, logical, name)?;
            choice_take(data, &mut resolver.base, param, &choice_used_of(Some(&read)), &said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default(), &database);
            made
        } else {
            if logical.is_empty() {
                return Err(invalid("a table written new is given its logical name"));
            }
            let definition = definition_check(&json!({ "logical": logical, "name": name, "columnList": [] }))?;
            table_put(data, &mut resolver.base, table_new(param, &definition, Some(&json!({ "kind": "new" })), note, "")?, "", "")?
        };
        made_id = text_at(&table, "id").to_string();
        Ok(format!("table {} taken into the plan", table_label(&table, None)))
    })?;
    table_answer(store, pid, &made_id)
}

fn table_answer(store: &Store, pid: &str, table: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let mut out = table_detail(store, &plan.data, table, "", None)?;
    out["plan"] = plan_get(store, pid, "")?;
    Ok(out)
}

/// A table of the plan changed: where it is assumed to be, its note, what its latest version says of itself
pub fn plan_table_set(store: &mut Store, pid: &str, table: &str, patch: &Value) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        table_of_plan(data, table)?;
        let found_param = text_at(table_of_plan(data, table)?, "param").to_string();
        if let Some(param) = patch.get("param").filter(|one| !one.is_null()).map(text_of).filter(|one| *one != found_param) {
            if resolver.base.param_by_id.get(&param).is_none_or(|one| text_at(one, "type") != "database") {
                return Err(invalid(format!("a table of the plan is assumed to be in a database parameter of the plan, not {param}")));
            }
            let logical = text_at(&version_latest(table_of_plan(data, table)?)["definition"], "logical").to_string();
            if resolver.base.tables.find(&param, &logical).is_some() {
                return Err(conflict(format!("the plan has a table {logical} in {param} already")));
            }
            let found = table_of_plan(data, table)?;
            found["param"] = json!(param);
            let used = choice_used_of(Some(&version_latest(found)["definition"]));
            let from_param = resolver.base.tables.get(table).map(|one| text_at(one, "param").to_string()).unwrap_or_default();
            choice_take(data, &mut resolver.base, &param, &used, &from_param, "");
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
                if let Some(other) = resolver.base.tables.find(&param_now, &value) {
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
    })?;
    table_answer(store, pid, table)
}

/// A column of the latest version of a table of the plan written (column: its logical name before; none: a
/// new column, last)
pub fn plan_table_column_set(store: &mut Store, pid: &str, table: &str, column_said: &Value, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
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
            let mut resolver = resolver_of(store, data)?;
            choice_take(data, &mut resolver.base, &param, &[choice], "", "");
        }
        Ok(format!("column {written_logical} of {logical}"))
    })?;
    table_answer(store, pid, table)
}

/// a column taken out of the latest version of a table of the plan
pub fn plan_table_column_remove(store: &mut Store, pid: &str, table: &str, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| {
        let definition = latest_definition_mut(table_of_plan(data, table)?);
        let logical = text_at(definition, "logical").to_string();
        if !list_at(definition, "columnList").iter().any(|one| text_at(one, "logical") == column) {
            return Err(not_found(format!("the table {logical} has no column {column}")));
        }
        let kept: Vec<Value> = list_at(definition, "columnList").iter().filter(|one| text_at(one, "logical") != column).cloned().collect();
        definition["columnList"] = json!(kept);
        Ok(format!("column {column} of {logical} removed"))
    })?;
    table_answer(store, pid, table)
}

/// A new version of a table of the plan, the latest from then on: the latest copied, or copied again from its
/// database as read; with is_moved every action reading the table reads it
pub fn plan_table_version_add(store: &mut Store, pid: &str, table: &str, note: &str, is_read: bool, is_moved: bool) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        let found = table_of_plan(data, table)?.clone();
        let mut definition = None;
        let mut said_note = note.to_string();
        let param = text_at(&found, "param").to_string();
        if is_read {
            let logical = text_at(&version_latest(&found)["definition"], "logical").to_string();
            let (read, read_from) = read_table(&mut resolver.base, &param, "", &logical)?;
            if said_note.is_empty() {
                said_note = "copied again from its database as read".into();
            }
            table_of_plan(data, table)?["from"] = read_from;
            choice_take(data, &mut resolver.base, &param, &choice_used_of(Some(&read)), "", "");
            definition = Some(read);
        }
        let made = version_add(table_of_plan(data, table)?, definition.as_ref(), if said_note.is_empty() { "a new version" } else { &said_note }, "");
        if is_moved {
            resolver.base.tables_set(list_at(data, "tableList"), list_at(data, "choiceList"));
            users_move(data, &mut resolver, table, table, made["number"].as_i64().unwrap_or(1), "", None)?;
        }
        Ok(format!("version {} of {}", text_of(&made["number"]), table_label(table_of_plan(data, table)?, None)))
    })?;
    table_answer(store, pid, table)
}

/// the actions reading a table of the plan moved to one of its versions
pub fn plan_table_use(store: &mut Store, pid: &str, table: &str, version: &Value, id_list: Option<Vec<String>>, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        let found = resolver.base.tables.must(table)?.clone();
        let Some(chosen) = version_get(&found, Some(version)).cloned() else {
            return Err(not_found(format!("the table {} has no version {}", table_label(&found, None), dmt_core::plan::table::python_str(Some(version)))));
        };
        changed = users_move(data, &mut resolver, table, table, chosen["number"].as_i64().unwrap_or(1), side, id_list.as_deref())?;
        Ok(format!("actions of {} on version {}", table_label(&found, None), text_of(&chosen["number"])))
    })?;
    let mut out = plan_get(store, pid, "")?;
    out["changedList"] = json!(changed);
    Ok(out)
}

/// a table taken out of the plan: refused while an action reads it
pub fn plan_table_remove(store: &mut Store, pid: &str, table: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| {
        let label = table_label(table_of_plan(data, table)?, None);
        let used: Vec<String> = users_on(data, table, "").iter().map(|(one, _)| one.get("name").filter(|name| truthy(Some(name))).or_else(|| one.get("id")).map(text_of).unwrap_or_default()).collect();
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
    })?;
    plan_get(store, pid, "")
}

/// option sets copied into the plan from the database a parameter is bound to, as read
pub fn plan_choice_copy(store: &mut Store, pid: &str, param: &str, choice_list: &[String]) -> Result<Value> {
    let mut made = Vec::new();
    let mut missing = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        if resolver.base.param_by_id.get(param).is_none_or(|one| text_at(one, "type") != "database") {
            return Err(invalid(format!("the plan has no database parameter {param}")));
        }
        made = choice_take(data, &mut resolver.base, param, choice_list, "", "");
        let have = resolver.base.choice_by(param);
        missing = choice_list.iter().filter(|name| !made.contains(name) && !have.contains_key(*name)).cloned().collect();
        Ok(format!("option sets copied into {param}"))
    })?;
    let mut out = plan_get(store, pid, "")?;
    out["copiedList"] = json!(made);
    out["notFoundList"] = json!(missing);
    Ok(out)
}

/// without param, the tables of the plan; with a database parameter, what a form offers of it
pub fn plan_table_list(store: &Store, pid: &str, param: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    if param.is_empty() {
        let resolved = plan_resolve(store, &plan.data)?;
        return Ok(json!({ "tableList": table_describe_list_of(store, &plan.data, &resolved) }));
    }
    tables_offered(store, &plan.data, param)
}

/// a table of the plan, or one among the definitions of a parameter
pub fn plan_table_get(store: &Store, pid: &str, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    table_detail(store, &plan.data, table, param, version)
}

// ---------- what is not found as expected, processed

/// the parts of an action naming a column taken out; refused where the column is part of its key or a condition
fn user_column_drop(user: &Value, side: &str, column: &str) -> Result<Value> {
    let names = crate::depend::action_name_list(user, None);
    let where_list: Vec<String> = names.get(side).and_then(|by| by.get(column)).cloned().unwrap_or_default();
    if where_list.iter().any(|one| one != "rule") {
        let part = if where_list.iter().any(|one| one == "key") { "the key" } else { "a condition of the rows checked" };
        let name = user.get("name").filter(|one| truthy(Some(one))).or_else(|| user.get("id")).map(text_of).unwrap_or_default();
        return Err(conflict(format!("the column {column} is part of {part} of {name}: change it in its form")));
    }
    Ok(crate::depend::action_column_drop(user, side, column))
}

fn changed_answer(store: &Store, pid: &str, changed: Vec<String>) -> Result<Value> {
    let mut out = plan_get(store, pid, "")?;
    out["changedList"] = json!(changed);
    Ok(out)
}

/// what the actions depend on pointed at another: another table or version, or another column of it
pub fn plan_depend_rebind(store: &mut Store, pid: &str, table: &str, to: &str, column: &str, side: &str, version: Option<&Value>) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        if !side.is_empty() && !["source", "target"].contains(&side) {
            return Err(invalid("a side is one of ('source', 'target')"));
        }
        let found = users_on(data, table, side);
        if found.is_empty() {
            return Err(not_found(format!("no action of the plan reads the table {table}{}", if side.is_empty() { String::new() } else { format!(" as its {side}") })));
        }
        let mut resolver = resolver_of(store, data)?;
        let said;
        if !column.is_empty() {
            if to.is_empty() {
                return Err(invalid("pointed at which column? Say it as to"));
            }
            for (user, sides) in found {
                let mut next = user.clone();
                let mut is_changed = false;
                for each in sides {
                    if crate::depend::action_name_list(&next, None).get(each).is_some_and(|by| by.contains_key(column)) {
                        next = crate::depend::action_column_rename(&next, each, column, to);
                        is_changed = true;
                    }
                }
                if is_changed {
                    let id = text_of(user.get("id").unwrap_or(&Value::Null));
                    action_write(data, &mut resolver, &id, &next, false)?;
                    changed.push(id);
                }
            }
            if changed.is_empty() {
                return Err(not_found(format!("no action of the plan names the column {column} of the table {table}")));
            }
            said = format!("{column} pointed at {to}");
        } else {
            let target_id = if to.is_empty() { table } else { to };
            let target = resolver.base.tables.get(target_id).cloned().ok_or_else(|| not_found(format!("the plan has no table {target_id}")))?;
            let Some(chosen) = version_get(&target, version).cloned() else {
                return Err(not_found(format!("the table {} has no version {}", table_label(&target, None), dmt_core::plan::table::python_str(version))));
            };
            changed = users_move(data, &mut resolver, table, text_at(&target, "id"), chosen["number"].as_i64().unwrap_or(1), side, None)?;
            said = format!("pointed at {} v{}", table_label(&target, Some(&chosen)), text_of(&chosen["number"]));
        }
        Ok(format!("the table {table} {said}"))
    })?;
    changed_answer(store, pid, changed)
}

/// what is found now taken as what is expected: of an action, of the actions reading a table, of all
pub fn plan_depend_accept(store: &mut Store, pid: &str, action: &str, table: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        for one in list_at(data, "actionList").to_vec() {
            let id = text_of(one.get("id").unwrap_or(&Value::Null));
            if !action.is_empty() && id != action {
                continue;
            }
            if !table.is_empty() && !["source", "target"].iter().any(|side| one.get(*side).and_then(|said| said.get("table")).filter(|value| truthy(Some(value))).map(text_of).as_deref() == Some(table)) {
                continue;
            }
            action_write(data, &mut resolver, &id, &one, true)?;
            changed.push(id);
        }
        Ok("what is found taken as expected".into())
    })?;
    changed_answer(store, pid, changed)
}

/// the rules naming a column of a table of the plan taken out of every action reading it
pub fn plan_depend_drop(store: &mut Store, pid: &str, table: &str, column: &str, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        for (one, sides) in users_on(data, table, side) {
            let mut next = one.clone();
            for each in sides {
                next = user_column_drop(&next, each, column)?;
            }
            // python holds every action on the table changed: what it drops is a copy, whatever it dropped
            let id = text_of(one.get("id").unwrap_or(&Value::Null));
            action_write(data, &mut resolver, &id, &next, false)?;
            changed.push(id);
        }
        Ok(format!("what names {column} of the table {table} dropped"))
    })?;
    changed_answer(store, pid, changed)
}

// ---------- the option set maps of the plan

/// an option set of a database parameter: the plan's own, else its database's as read
fn choice_of(resolver: &mut PlanResolver, said: &Value, side: &str) -> Result<Value> {
    let param = said.get("param").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    let name = said.get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    if let Some(found) = resolver.base.choice_by(&param).get(&name) {
        return Ok(found.clone());
    }
    resolver
        .base
        .definition(&param)
        .and_then(|read| SchemaIndex::new(&read["schema"]).choice_by.get(&name).cloned())
        .ok_or_else(|| invalid(format!("the {side} of an option set map names an option set of a database parameter: {{ param, choice }} (of the plan, or of its database as read)")))
}

/// an option set of a database parameter with its options, as it is defined
pub fn plan_choice_get(store: &Store, pid: &str, param: &str, choice: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let mut resolver = resolver_of(store, &plan.data)?;
    choice_of(&mut resolver, &json!({ "param": param, "choice": choice }), "side")
}

/// an option set map proposed for two option sets: options paired by value, then by label
pub fn plan_choice_propose(store: &Store, pid: &str, source: &Value, target: &Value) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let mut resolver = resolver_of(store, &plan.data)?;
    let source_choice = choice_of(&mut resolver, source, "source")?;
    let target_choice = choice_of(&mut resolver, target, "target")?;
    let name = source_choice.get("displayName").filter(|one| truthy(Some(one))).or_else(|| source_choice.get("name")).map(text_of).unwrap_or_default();
    let mut out = dmt_core::plan::choice::choice_map_build(&name, &source_choice, &target_choice, "", "");
    out["source"] = json!({ "param": source.get("param"), "choice": source_choice["name"] });
    out["target"] = json!({ "param": target.get("param"), "choice": target_choice["name"] });
    Ok(out)
}

fn choice_put(data: &mut Value, resolver: &mut PlanResolver, said: &Value, map_id: &str) -> Result<Value> {
    let source_choice = choice_of(resolver, said.get("source").unwrap_or(&json!({})), "source")?;
    let target_choice = choice_of(resolver, said.get("target").unwrap_or(&json!({})), "target")?;
    // the two option sets the plan's own from then on: copied from the databases as read when they are not
    for (side, choice) in [("source", &source_choice), ("target", &target_choice)] {
        let param = text_of(&said[side]["param"]);
        choice_take(data, &mut resolver.base, &param, &[text_of(&choice["name"])], "", "");
    }
    let on_missing = said.get("onMissing").cloned().unwrap_or(json!("fail"));
    if !on_missing.as_str().is_some_and(|one| dmt_core::plan::choice::ON_MISSING_LIST.contains(&one)) {
        return Err(invalid(format!("onMissing is one of {}", dmt_core::plan::table::python_list(&dmt_core::plan::choice::ON_MISSING_LIST))));
    }
    let map_id = if map_id.is_empty() { dmt_core::plan::choice::map_id_of(&text_of(&source_choice["name"])) } else { map_id.to_string() };
    let is_key = map_id.chars().next().is_some_and(|one| one.is_ascii_lowercase() || one.is_ascii_digit()) && map_id.chars().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit() || one == '-');
    if !is_key {
        return Err(invalid("the key of an option set map is lowercase letters, digits and \"-\""));
    }
    let name = [said.get("name"), source_choice.get("displayName"), source_choice.get("name")].into_iter().flatten().find(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null);
    let mut body = Map::new();
    body.insert("key".into(), json!(map_id));
    body.insert("name".into(), name);
    body.insert("source".into(), json!({ "choice": source_choice["name"], "param": text_of(&said["source"]["param"]) }));
    body.insert("target".into(), json!({ "choice": target_choice["name"], "param": text_of(&said["target"]["param"]) }));
    body.insert("optionList".into(), json!(list_at(said, "optionList").iter().map(|pair| json!({ "source": pair.get("source"), "target": pair.get("target") })).collect::<Vec<_>>()));
    body.insert("onMissing".into(), said.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail")));
    let from = said.get("from").cloned().unwrap_or_else(|| json!({}));
    if truthy(from.get("param")) && truthy(from.get("key")) {
        let mut said_from = Map::new();
        said_from.insert("param".into(), json!(text_of(&from["param"])));
        said_from.insert("key".into(), json!(text_of(&from["key"])));
        if let Some(plan) = from.get("plan").filter(|one| truthy(Some(one))) {
            said_from.insert("plan".into(), plan.clone());
        }
        body.insert("from".into(), Value::Object(said_from));
    }
    let body = Value::Object(body);
    let mut map_list: Vec<Value> = list_at(data, "choiceMapList").iter().filter(|one| text_at(one, "key") != map_id).cloned().collect();
    map_list.push(body.clone());
    data["choiceMapList"] = json!(map_list);
    Ok(body)
}

/// an option set map of the plan made or replaced
pub fn plan_choice_set(store: &mut Store, pid: &str, said: &Value, map_id: &str) -> Result<Value> {
    let mut body = Value::Null;
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        body = choice_put(data, &mut resolver, said, map_id)?;
        Ok(format!("option set map {}", text_of(&body["key"])))
    })?;
    Ok(json!({ "choiceMap": body }))
}

/// an option set map of the plan no action uses taken out
pub fn plan_choice_remove(store: &mut Store, pid: &str, map_id: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| {
        let mut used: Vec<String> = Vec::new();
        for action in list_at(data, "actionList") {
            for rule in action.get("column").map(|one| list_at(one, "columnList").to_vec()).unwrap_or_default() {
                let map = rule.get("choice").and_then(|one| one.get("map")).cloned().unwrap_or(Value::Null);
                if text_at(&map, "from") == "plan" && map.get("key").map(text_of).as_deref() == Some(map_id) {
                    used.push(action.get("name").filter(|one| truthy(Some(one))).or_else(|| action.get("id")).map(text_of).unwrap_or_default());
                }
            }
        }
        if !used.is_empty() {
            used.sort();
            used.dedup();
            return Err(conflict(format!("the option set map {map_id} is used by {}: give their columns another map first", used.join(", "))));
        }
        let kept: Vec<Value> = list_at(data, "choiceMapList").iter().filter(|one| text_at(one, "key") != map_id).cloned().collect();
        data["choiceMapList"] = json!(kept);
        Ok(format!("option set map {map_id} removed"))
    })?;
    plan_get(store, pid, "")
}
