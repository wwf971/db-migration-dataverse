//! What a migration plan is made of, worked on (`dmt/mig/mig_plan.py`): its tables (the work itself is rust-core's
//! `plan/tables.rs`, written once for every kind of plan: here what a migration plan says of its users, its table
//! maps), its table maps added, written, proposed again, taken out, its option set mappings, what it depends on
//! localized, pointed elsewhere, accepted, dropped.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_core::plan::choice::{ON_MISSING_LIST, choice_map_build, map_id_of};
use dmt_core::plan::depend::{abnormality_group_list, expect_update_of};
use dmt_core::plan::document::PlanDocument;
use dmt_core::plan::resolve::TableResolver;
use dmt_core::plan::table::{choice_used_of, python_list, version_latest};
use dmt_core::plan::take::{choice_take, side_definition, sides_take};
use dmt_core::plan::tables::{self as generic, Names, PlanUsers, table_by_side_of};
use dmt_core::resource::Store;
use dmt_core::schema::SchemaIndex;

use crate::map::{map_check, map_column_drop, map_column_rename, map_key_of, map_names, map_propose, process_count_of};
use crate::plan::{SCOPE_KEY_LIST, choice_map_list_of, here_check, not_found_map, plan_get, plan_open, resolved_tables, resolver_of};
use crate::resolve::MapResolver;

/// a migration plan as the tables of a plan are worked on: its users are its table maps
pub struct MigPlanUsers;

impl PlanUsers for MigPlanUsers {
    type Resolver<'a> = MapResolver<'a>;
    const USER_KEY: &'static str = "tableMapList";
    const WHO_WORD: &'static str = "table map";

    fn base<'r, 'a: 'r>(resolver: &'r mut MapResolver<'a>) -> &'r mut TableResolver<'a> {
        &mut resolver.base
    }

    fn resolver<'a>(store: &'a Store, data: &Value) -> Result<MapResolver<'a>> {
        resolver_of(store, data)
    }

    fn open(store: &Store, pid: &str) -> Result<PlanDocument> {
        plan_open(store, pid, "")
    }

    fn held_check(store: &Store, pid: &str, _: &Value) -> Result<()> {
        here_check(store, pid)
    }

    fn changed_check(_: &Value) -> Result<()> {
        Ok(())
    }

    fn user_names(user: &Value) -> Names {
        map_names(user)
    }

    fn user_column_rename(user: &Value, side: &str, before: &str, after: &str) -> Value {
        map_column_rename(user, side, before, after)
    }

    fn user_column_drop(user: &Value, side: &str, column: &str) -> Result<Value> {
        map_column_drop(user, side, column)
    }

    fn user_write<'a>(data: &mut Value, resolver: &mut MapResolver<'a>, uid: &str, user: &Value, is_accepted: bool) -> Result<Value> {
        map_write(data, resolver, uid, user, is_accepted)
    }

    fn resolved_tables(store: &Store, data: &Value) -> Result<(Vec<Value>, Vec<Value>)> {
        resolved_tables(store, data)
    }

    fn plan_get(store: &Store, pid: &str) -> Result<Value> {
        plan_get(store, pid, "")
    }
}

type K = MigPlanUsers;

fn plan_changed(store: &mut Store, pid: &str, change: &mut dyn FnMut(&Store, &mut Value) -> Result<String>) -> Result<Value> {
    generic::plan_changed::<K>(store, pid, change)
}

fn plan_with(store: &Store, pid: &str, key: &str, value: Value) -> Result<Value> {
    let mut out = plan_get(store, pid, "")?;
    out[key] = value;
    Ok(out)
}

/// an intersect table taken into the plan keeps the N:N relationship its database as read says of it (what an
/// association is written by), as a reading says it: once, on the version that lacks it. Answers whether one did
pub fn relationship_keep(data: &mut Value, resolver: &mut TableResolver) -> bool {
    let mut is_changed = false;
    let count = list_at(data, "tableList").len();
    for index in 0..count {
        let table = data["tableList"][index].clone();
        let definition = &version_latest(&table)["definition"];
        if !truthy(definition.get("isIntersect")) || truthy(definition.get("relationship")) {
            continue;
        }
        let external = resolver.external(text_at(&table, "param"));
        let logical = definition.get("logical").cloned().unwrap_or(Value::Null);
        let rel = external.as_ref().and_then(|read| list_at(&read["schema"], "relationshipManyToManyList").iter().find(|one| one.get("intersect") == Some(&logical)).cloned());
        if let Some(Value::Object(rel)) = rel {
            let kept: Map<String, Value> = rel.into_iter().filter(|(key, _)| key != "intersect").collect();
            if let Some(Value::Array(version_list)) = data["tableList"][index].get_mut("versionList") {
                if let Some(last) = version_list.last_mut() {
                    last["definition"]["relationship"] = Value::Object(kept);
                    is_changed = true;
                }
            }
        }
    }
    if is_changed {
        resolver.tables_set(list_at(data, "tableList"), list_at(data, "choiceList"));
    }
    is_changed
}

/// A table map put into the plan (replacing the one of its id, else last): its sides tables of the plan (what it
/// names to take taken into it), and what it expects of what it reads written by the plan: what it named before
/// keeps what was expected of it, whatever table or version it reads now
pub fn map_write(data: &mut Value, resolver: &mut MapResolver, mid: &str, table_map: &Value, is_accepted: bool) -> Result<Value> {
    let before = list_at(data, "tableMapList").iter().find(|one| text_at(one, "id") == mid).cloned();
    let table_map = sides_take(data, &mut resolver.base, table_map, true)?;
    relationship_keep(data, &mut resolver.base);
    let mut table_by: Map<String, Value> = Map::new();
    for side in ["source", "target"] {
        let definition = if truthy(table_map.get(side)) { side_definition(&resolver.base, table_map.get(side)) } else { None };
        table_by.insert(side.into(), definition.unwrap_or(Value::Null));
    }
    let mut written = Map::new();
    written.insert("id".into(), json!(mid));
    for (key, value) in table_map.as_object().into_iter().flatten() {
        if !["id", "expect", "tableBySide"].contains(&key.as_str()) && !value.is_null() {
            written.insert(key.clone(), value.clone());
        }
    }
    let expect_before = before.as_ref().unwrap_or(&table_map).get("expect").cloned();
    let expect = expect_update_of(expect_before.as_ref(), &map_names(&Value::Object(written.clone())), &table_by, is_accepted);
    written.insert("expect".into(), expect);
    let written = Value::Object(written);
    let mut map_list = list_at(data, "tableMapList").to_vec();
    if before.is_some() {
        for one in map_list.iter_mut() {
            if text_at(one, "id") == mid {
                *one = written.clone();
            }
        }
    } else {
        map_list.push(written.clone());
    }
    data["tableMapList"] = json!(map_list);
    Ok(written)
}

/// the side of a map reading the table of a logical name in the target: one of the plan, else one of the target
/// as read to take; None when the target has none of that name
fn target_of(resolver: &mut MapResolver, logical: &str) -> Option<Value> {
    if let Some(own) = resolver.base.tables.find("target", logical) {
        return Some(json!({ "table": own["id"] }));
    }
    let index = resolver.base.definition("target").map(|read| SchemaIndex::new(&read["schema"]));
    index.filter(|index| index.table(logical).is_some()).map(|_| json!({ "param": "target", "table": logical }))
}

/// a map whose sides are tables of the plan, its columns proposed from the names (map_propose): the mappings of
/// option sets it needs made in the plan
fn map_propose_into(data: &mut Value, resolver: &mut MapResolver, table_map: &Value) -> Value {
    let Some(source) = side_definition(&resolver.base, table_map.get("source")) else { return table_map.clone() };
    let target = if truthy(table_map.get("target")) { side_definition(&resolver.base, table_map.get("target")) } else { None };
    let mut by_source: Map<String, Value> = Map::new();
    for (key, one) in choice_map_list_of(data) {
        if let Some(choice) = one.get("source").and_then(|side| side.get("choice")).filter(|value| truthy(Some(value))) {
            by_source.insert(text_of(choice), json!(key));
        }
    }
    let mut made: Map<String, Value> = Map::new();
    let proposed = map_propose(&source, target.as_ref(), &resolver.base.choice_by("source"), &resolver.base.choice_by("target"), &mut by_source, &mut made, ("source", "target"));
    for (key, one) in made {
        if !list_at(data, "choiceMapList").iter().any(|each| each.get("key").and_then(Value::as_str) == Some(key.as_str())) {
            let mut said = Map::new();
            said.insert("key".into(), json!(key));
            said.extend(one.as_object().cloned().unwrap_or_default());
            if !data.get("choiceMapList").is_some_and(Value::is_array) {
                data["choiceMapList"] = json!([]);
            }
            if let Some(Value::Array(list)) = data.get_mut("choiceMapList") {
                list.push(Value::Object(said));
            }
        }
    }
    resolver.choice_map_by_key = choice_map_list_of(data).into_iter().collect();
    let mut out = table_map.as_object().cloned().unwrap_or_default();
    for (key, value) in proposed.as_object().into_iter().flatten() {
        out.insert(key.clone(), value.clone());
    }
    Value::Object(out)
}

/// Table maps added, one of three ways: { tableList: [logical], isProposed? } one per table of the source, its
/// target the table of the same name in the target when there is one; { pairList: [{ source, target? }],
/// isProposed? } one per pair; { map } one, written whole. Answers their ids
pub fn map_add_into(_store: &Store, data: &mut Value, add: &Value, resolver: &mut MapResolver) -> Result<Vec<String>> {
    let mut taken: Vec<String> = list_at(data, "tableMapList").iter().map(|one| text_of(one.get("id").unwrap_or(&Value::Null))).collect();
    let mut made = Vec::new();
    let is_proposed = add.get("isProposed") != Some(&Value::Bool(false));
    if truthy(add.get("map")) {
        let one = map_check(&add["map"])?;
        let table = one["source"].get("table").filter(|value| truthy(Some(value))).map(py_str).unwrap_or_else(|| "map".into());
        let mid = map_key_of(&table, &taken);
        made.push(text_of(&map_write(data, resolver, &mid, &one, false)?["id"]));
        return Ok(made);
    }
    let pair_list: Vec<Value> = if add.get("tableList").is_some_and(|one| !one.is_null()) {
        let mut out = Vec::new();
        for logical in add["tableList"].as_array().into_iter().flatten() {
            let logical = py_str(logical);
            let mut pair = json!({ "source": { "param": "source", "table": logical } });
            if let Some(target) = target_of(resolver, &logical) {
                pair["target"] = target;
            }
            out.push(pair);
        }
        out
    } else if add.get("pairList").is_some_and(|one| !one.is_null()) {
        match &add["pairList"] {
            Value::Array(list) => list.clone(),
            _ => Vec::new(),
        }
    } else {
        vec![json!({ "source": add.get("source"), "target": add.get("target") })]
    };
    if pair_list.is_empty() {
        return Err(invalid("table maps are added for tables of the source (tableList: [logical]), or for pairs of tables (pairList: [{ source, target? }])"));
    }
    for pair in pair_list {
        let mut said = json!({ "source": pair.get("source") });
        if truthy(pair.get("target")) {
            said["target"] = pair["target"].clone();
        }
        let mut one = map_check(&said)?;
        one = sides_take(data, &mut resolver.base, &one, true)?;
        if is_proposed {
            one = map_propose_into(data, resolver, &one);
        }
        let logical = side_definition(&resolver.base, one.get("source")).and_then(|table| table.get("logical").filter(|value| truthy(Some(value))).map(text_of)).unwrap_or_else(|| "map".into());
        let mid = map_key_of(&logical, &taken);
        taken.push(mid.clone());
        made.push(text_of(&map_write(data, resolver, &mid, &one, false)?["id"]));
    }
    Ok(made)
}

/// table maps added; the plan with the ids made (addedList)
pub fn plan_map_add(store: &mut Store, pid: &str, add: &Value) -> Result<Value> {
    let mut made = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        made = map_add_into(store, data, add, &mut resolver)?;
        Ok("table maps added".into())
    })?;
    plan_with(store, pid, "addedList", json!(made))
}

/// one table map as its form reads it: as written, resolved, its problems, what it expects, its two tables with
/// their option sets
pub fn plan_map_get(store: &Store, pid: &str, mid: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let data = &plan.data;
    let Some(found) = list_at(data, "tableMapList").iter().find(|one| text_at(one, "id") == mid).cloned() else { return Err(not_found_map(mid)) };
    let mut resolver = resolver_of(store, data)?;
    resolver.param_describe_list();
    let before = resolver.base.problem_list.len();
    let abnormal_before = resolver.base.abnormal_list.len();
    let (state, resolved) = resolver.map_resolve(mid, &found);
    let mut table = Map::new();
    let mut choice = Map::new();
    for side in ["source", "target"] {
        let definition = if truthy(found.get(side)) { side_definition(&resolver.base, found.get(side)) } else { None };
        let table_id = found.get(side).and_then(|said| said.get("table")).filter(|value| truthy(Some(value))).map(text_of).unwrap_or_default();
        let param = resolver.base.tables.get(&table_id).and_then(|one| one.get("param")).filter(|value| truthy(Some(value))).map(text_of).unwrap_or_else(|| side.to_string());
        let used = choice_used_of(definition.as_ref());
        let choice_list: Vec<Value> = resolver.base.choice_by(&param).into_iter().filter(|(name, _)| used.contains(name)).map(|(_, one)| one).collect();
        table.insert(side.into(), definition.unwrap_or(Value::Null));
        choice.insert(side.into(), json!(choice_list));
    }
    let map_said: Map<String, Value> = found.as_object().into_iter().flatten().filter(|(key, _)| *key != "id").map(|(key, value)| (key.clone(), value.clone())).collect();
    let choice_map_list: Vec<Value> = choice_map_list_of(data)
        .into_iter()
        .map(|(key, one)| {
            let mut said = Map::new();
            said.insert("key".into(), json!(key));
            said.extend(one.as_object().cloned().unwrap_or_default());
            Value::Object(said)
        })
        .collect();
    Ok(json!({
        "id": mid, "plan": pid, "map": map_said, "tableBySide": table_by_side_of(&resolver.base, &found), "state": state, "isLeftOut": state == "left-out",
        "leftOutWhy": resolver.base.left_out_why, "leftColumnList": resolved.as_ref().map(|one| list_at(one, "leftList").to_vec()).unwrap_or_default(),
        "problemList": resolver.base.problem_list[before..].to_vec(), "dependList": abnormality_group_list(&resolver.base.abnormal_list[abnormal_before..], "map"),
        "table": table, "choice": choice, "choiceMapList": choice_map_list, "count": process_count_of(&found),
    }))
}

fn map_found(data: &Value, mid: &str) -> Result<Value> {
    list_at(data, "tableMapList").iter().find(|one| text_at(one, "id") == mid).cloned().ok_or_else(|| not_found_map(mid))
}

/// a table map written whole (its target, whether it is migrated, how a row is found, its columns)
pub fn plan_map_set(store: &mut Store, pid: &str, mid: &str, said: &Value) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
        let before = map_found(data, mid)?;
        let mut merged = before.as_object().cloned().unwrap_or_default();
        merged.extend(said.as_object().cloned().unwrap_or_default());
        let source = said.get("source").filter(|one| truthy(Some(one))).or(before.get("source")).cloned().unwrap_or(Value::Null);
        merged.insert("source".into(), source);
        let mut written = map_check(&Value::Object(merged))?;
        if said.get("target").is_some_and(|one| !truthy(Some(one))) {
            if let Some(map) = written.as_object_mut() {
                map.shift_remove("target");
            }
        }
        let mut resolver = resolver_of(store, data)?;
        map_write(data, &mut resolver, mid, &written, false)?;
        Ok(format!("table map {mid}"))
    })?;
    plan_map_get(store, pid, mid)
}

/// one entry of the columns of a table map: the one of the same source column (or, with no source, of the same
/// target column) replaced, else added; index names it when given
pub fn plan_map_column_set(store: &mut Store, pid: &str, mid: &str, entry: &Value, index: Option<&Value>) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
        let mut said = map_found(data, mid)?;
        let mut entry_list = list_at(&said, "columnList").to_vec();
        let place = index.and_then(Value::as_i64).filter(|place| *place >= 0 && (*place as usize) < entry_list.len());
        match place {
            Some(place) => entry_list[place as usize] = entry.clone(),
            None => {
                let found = entry_list.iter().position(|one| {
                    (truthy(entry.get("source")) && one.get("source") == entry.get("source")) || (!truthy(entry.get("source")) && !truthy(one.get("source")) && one.get("target") == entry.get("target"))
                });
                match found {
                    Some(place) => entry_list[place] = entry.clone(),
                    None => entry_list.push(entry.clone()),
                }
            }
        }
        said["columnList"] = json!(entry_list);
        let written = map_check(&said)?;
        let mut resolver = resolver_of(store, data)?;
        map_write(data, &mut resolver, mid, &written, false)?;
        Ok(format!("a column of the table map {mid}"))
    })?;
    plan_map_get(store, pid, mid)
}

/// the columns of a table map proposed again from the names of its two tables (what a person decided is replaced)
pub fn plan_map_propose(store: &mut Store, pid: &str, mid: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| {
        let before = map_found(data, mid)?;
        let mut resolver = resolver_of(store, data)?;
        let proposed = map_propose_into(data, &mut resolver, &before);
        let written = map_check(&proposed)?;
        map_write(data, &mut resolver, mid, &written, false)?;
        Ok(format!("the columns of the table map {mid} proposed again"))
    })?;
    plan_map_get(store, pid, mid)
}

pub fn plan_map_remove(store: &mut Store, pid: &str, mid: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| {
        map_found(data, mid)?;
        let kept: Vec<Value> = list_at(data, "tableMapList").iter().filter(|one| text_at(one, "id") != mid).cloned().collect();
        data["tableMapList"] = json!(kept);
        Ok("table map removed".into())
    })?;
    plan_get(store, pid, "")
}

// ---------- its tables (rust-core plan/tables.rs)

pub fn plan_table_list(store: &Store, pid: &str, param: &str) -> Result<Value> {
    generic::table_list::<K>(store, pid, param)
}

pub fn plan_table_get(store: &Store, pid: &str, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    generic::table_get::<K>(store, pid, table, param, version)
}

/// a table taken into the plan, copied once from wherever it was; an intersect table keeps its relationship
pub fn plan_table_add(store: &mut Store, pid: &str, param: &str, from_said: Option<&Value>, logical: &str, name: &str, note: &str) -> Result<Value> {
    let mut made_id = String::new();
    plan_changed(store, pid, &mut |store, data| {
        let (id, note) = generic::table_add::<K>(store, data, param, from_said, logical, name, note)?;
        made_id = id;
        Ok(note)
    })?;
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        relationship_keep(data, &mut resolver.base);
        Ok("relationships kept".into())
    })?;
    generic::table_answer::<K>(store, pid, &made_id)
}

pub fn plan_table_set(store: &mut Store, pid: &str, table: &str, patch: &Value) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_set::<K>(store, data, table, patch))?;
    generic::table_answer::<K>(store, pid, table)
}

pub fn plan_table_column_set(store: &mut Store, pid: &str, table: &str, column_said: &Value, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_column_set::<K>(store, data, table, column_said, column))?;
    generic::table_answer::<K>(store, pid, table)
}

pub fn plan_table_column_remove(store: &mut Store, pid: &str, table: &str, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| generic::table_column_remove(data, table, column))?;
    generic::table_answer::<K>(store, pid, table)
}

pub fn plan_table_version_add(store: &mut Store, pid: &str, table: &str, note: &str, is_read: bool, is_moved: bool) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_version_add::<K>(store, data, table, note, is_read, is_moved))?;
    generic::table_answer::<K>(store, pid, table)
}

pub fn plan_table_use(store: &mut Store, pid: &str, table: &str, version: &Value, id_list: Option<Vec<String>>, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let (said, note) = generic::table_use::<K>(store, data, table, version, id_list.as_deref(), side)?;
        changed = said;
        Ok(note)
    })?;
    plan_with(store, pid, "changedList", json!(changed))
}

pub fn plan_table_remove(store: &mut Store, pid: &str, table: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| generic::table_remove::<K>(data, table))?;
    plan_get(store, pid, "")
}

pub fn plan_choice_copy(store: &mut Store, pid: &str, param: &str, choice_list: &[String]) -> Result<Value> {
    let mut made = Vec::new();
    let mut missing = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        (made, missing) = generic::choice_copy::<K>(store, data, param, choice_list)?;
        Ok(format!("option sets copied into {param}"))
    })?;
    let mut out = plan_get(store, pid, "")?;
    out["copiedList"] = json!(made);
    out["notFoundList"] = json!(missing);
    Ok(out)
}

// ---------- its option set mappings

/// an option set of a side: the plan's own, else of its database as read
fn choice_of(resolver: &mut MapResolver, side: &str, name: &str) -> Result<Value> {
    if let Some(found) = resolver.base.choice_by(side).get(name) {
        return Ok(found.clone());
    }
    resolver
        .base
        .definition(side)
        .and_then(|read| SchemaIndex::new(&read["schema"]).choice_by.get(name).cloned())
        .ok_or_else(|| not_found(format!("{name} is not among the option sets of the {side}: copy it into the plan, or scan the option sets of its database")))
}

/// a mapping of two option sets proposed (pairs by value, then by label)
pub fn plan_choice_propose(store: &Store, pid: &str, source: &str, target: &str) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    let mut resolver = resolver_of(store, &plan.data)?;
    let found_source = choice_of(&mut resolver, "source", source)?;
    let found_target = choice_of(&mut resolver, "target", target)?;
    let name = found_source.get("displayName").filter(|one| truthy(Some(one))).or(found_source.get("name")).map(text_of).unwrap_or_default();
    Ok(choice_map_build(&name, &found_source, &found_target, "source", "target"))
}

/// an option set mapping of the plan, made or replaced: the option sets it names copied into the plan when it
/// lacks them
pub fn plan_choice_set(store: &mut Store, pid: &str, said: &Value, map_id: &str) -> Result<Value> {
    let mut body = Value::Null;
    plan_changed(store, pid, &mut |store, data| {
        let choice_of_side = |side: &str| said.get(side).and_then(|one| one.get("choice")).filter(|one| truthy(Some(one))).cloned();
        let (Some(source), Some(target)) = (choice_of_side("source"), choice_of_side("target")) else {
            return Err(invalid("an option set mapping names the option set of the source and of the target: { source: { choice }, target: { choice } }"));
        };
        if said.get("onMissing").is_some_and(|one| !one.as_str().is_some_and(|text| ON_MISSING_LIST.contains(&text))) {
            return Err(invalid(format!("onMissing is one of {}", python_list(&ON_MISSING_LIST))));
        }
        let mut resolver = resolver_of(store, data)?;
        for (side, choice) in [("source", &source), ("target", &target)] {
            let name = text_of(choice);
            if !resolver.base.choice_by(side).contains_key(&name) {
                choice_take(data, &mut resolver.base, side, &[name], "", "");
            }
        }
        let key = if map_id.is_empty() { map_id_of(&text_of(&source)) } else { map_id.to_string() };
        let name = said.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| source.clone());
        let on_missing = said.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail"));
        body = json!({ "key": key, "name": name, "source": { "param": "source", "choice": source }, "target": { "param": "target", "choice": target },
                       "optionList": said.get("optionList").and_then(Value::as_array).cloned().unwrap_or_default(), "onMissing": on_missing });
        let mut kept: Vec<Value> = list_at(data, "choiceMapList").iter().filter(|one| one.get("key").and_then(Value::as_str) != Some(key.as_str())).cloned().collect();
        kept.push(body.clone());
        data["choiceMapList"] = json!(kept);
        Ok(format!("option set mapping {key}"))
    })?;
    plan_with(store, pid, "choiceMap", body)
}

/// an option set mapping no column uses taken out
pub fn plan_choice_remove(store: &mut Store, pid: &str, map_id: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| {
        let mut used: Vec<String> = Vec::new();
        for one in list_at(data, "tableMapList") {
            if list_at(one, "columnList").iter().any(|entry| entry.get("choiceMap").and_then(Value::as_str) == Some(map_id)) {
                let name = one.get("name").filter(|value| truthy(Some(value))).or(one.get("id")).map(py_str).unwrap_or_default();
                if !used.contains(&name) {
                    used.push(name);
                }
            }
        }
        used.sort();
        if !used.is_empty() {
            return Err(conflict(format!("the option set mapping {map_id} is used by columns of {}: give them another mapping first", used.join(", "))));
        }
        let kept: Vec<Value> = list_at(data, "choiceMapList").iter().filter(|one| one.get("key").and_then(Value::as_str) != Some(map_id)).cloned().collect();
        data["choiceMapList"] = json!(kept);
        Ok(format!("option set mapping {map_id} removed"))
    })?;
    plan_get(store, pid, "")
}

// ---------- what it depends on: localized, pointed at another name, accepted, dropped

/// what the plan still takes from a database parameter copied into it
pub fn plan_localize(store: &mut Store, pid: &str, param: &str, choice_list: Option<&[String]>, is_scope_taken: bool) -> Result<Value> {
    let key_list: Vec<&str> = SCOPE_KEY_LIST.iter().map(|(_, key)| *key).collect();
    let out = generic::localize_database::<K>(store, pid, param, choice_list, is_scope_taken, &key_list)?;
    plan_with(store, pid, "localized", out)
}

pub fn plan_depend_rebind(store: &mut Store, pid: &str, table: &str, to: &str, column: &str, side: &str, version: Option<&Value>) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let (said, note) = generic::depend_rebind::<K>(store, data, table, to, column, side, version)?;
        changed = said;
        Ok(note)
    })?;
    plan_with(store, pid, "changedList", json!(changed))
}

pub fn plan_depend_accept(store: &mut Store, pid: &str, map_id: &str, table: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        changed = generic::depend_accept::<K>(store, data, map_id, table)?;
        Ok("what is found taken as expected".into())
    })?;
    plan_with(store, pid, "changedList", json!(changed))
}

pub fn plan_depend_drop(store: &mut Store, pid: &str, table: &str, column: &str, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        changed = generic::depend_drop::<K>(store, data, table, column, side)?;
        Ok(format!("what names {column} of the table {table} dropped"))
    })?;
    plan_with(store, pid, "changedList", json!(changed))
}
