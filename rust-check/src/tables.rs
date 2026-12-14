//! The tables of a check plan worked on (`dmt/plan/plan_take.py` as a check plan uses them; `dmt/check/check_plan.py`
//! plan_table_*): the work itself is rust-core's `plan/tables.rs`, written once for every kind of plan; here
//! what a check plan says of its users (its actions) and the calls of the apis.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::plan::document::PlanDocument;
use dmt_core::plan::resolve::TableResolver;
use dmt_core::plan::tables::{self as generic, Names, PlanUsers};
use dmt_core::plan::take::choice_take;
use dmt_core::resource::Store;
use dmt_core::schema::SchemaIndex;

use crate::action::action_write;
use crate::plan::{here_check, plan_get, plan_open, plan_resolve, table_describe_list_of};
use crate::resolve::PlanResolver;

fn resolver_of<'a>(store: &'a Store, data: &Value) -> Result<PlanResolver<'a>> {
    let option = crate::plan::option_resolve(store, data.get("option"))?;
    let map_by: Map<String, Value> = crate::plan::choice_map_list_of(data).into_iter().collect();
    Ok(PlanResolver::new(store, list_at(data, "paramList"), map_by, option, list_at(data, "tableList"), list_at(data, "choiceList")))
}

/// a check plan as the tables of a plan are worked on: its users are its actions
pub struct CheckPlanUsers;

impl PlanUsers for CheckPlanUsers {
    type Resolver<'a> = PlanResolver<'a>;
    const USER_KEY: &'static str = "actionList";
    const WHO_WORD: &'static str = "action";

    fn base<'r, 'a: 'r>(resolver: &'r mut PlanResolver<'a>) -> &'r mut TableResolver<'a> {
        &mut resolver.base
    }

    fn resolver<'a>(store: &'a Store, data: &Value) -> Result<PlanResolver<'a>> {
        resolver_of(store, data)
    }

    fn open(store: &Store, pid: &str) -> Result<PlanDocument> {
        plan_open(store, pid, "")
    }

    fn held_check(store: &Store, pid: &str, data: &Value) -> Result<()> {
        here_check(store, pid, data)
    }

    fn changed_check(_: &Value) -> Result<()> {
        Ok(())
    }

    fn user_names(user: &Value) -> Names {
        crate::depend::action_name_list(user, None)
    }

    fn user_column_rename(user: &Value, side: &str, before: &str, after: &str) -> Value {
        crate::depend::action_column_rename(user, side, before, after)
    }

    /// the parts of an action naming a column taken out; refused where the column is part of its key or a
    /// condition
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

    fn user_write<'a>(data: &mut Value, resolver: &mut PlanResolver<'a>, uid: &str, user: &Value, is_accepted: bool) -> Result<Value> {
        action_write(data, resolver, uid, user, is_accepted)
    }

    fn resolved_tables(store: &Store, data: &Value) -> Result<(Vec<Value>, Vec<Value>)> {
        let resolved = plan_resolve(store, data)?;
        Ok((table_describe_list_of(store, data, &resolved), resolved.param_list.clone()))
    }

    fn plan_get(store: &Store, pid: &str) -> Result<Value> {
        plan_get(store, pid, "")
    }
}

type K = CheckPlanUsers;

/// the users of a table: the actions reading it, each with the sides it is on
pub fn users_on(data: &Value, table: &str, side: &str) -> Vec<(Value, Vec<&'static str>)> {
    generic::users_on::<K>(data, table, side)
}

/// the actions reading a table moved to another table or version
pub fn users_move(data: &mut Value, resolver: &mut PlanResolver, table: &str, to: &str, version: i64, side: &str, id_list: Option<&[String]>) -> Result<Vec<String>> {
    generic::users_move::<K>(data, resolver, table, to, version, side, id_list)
}

fn plan_changed(store: &mut Store, pid: &str, change: &mut dyn FnMut(&Store, &mut Value) -> Result<String>) -> Result<Value> {
    generic::plan_changed::<K>(store, pid, change)
}

fn changed_answer(store: &Store, pid: &str, changed: Vec<String>) -> Result<Value> {
    let mut out = plan_get(store, pid, "")?;
    out["changedList"] = json!(changed);
    Ok(out)
}

/// A table taken into the plan, assumed to be in a database parameter, copied once from wherever it was
pub fn plan_table_add(store: &mut Store, pid: &str, param: &str, from_said: Option<&Value>, logical: &str, name: &str, note: &str) -> Result<Value> {
    let mut made_id = String::new();
    plan_changed(store, pid, &mut |store, data| {
        let (id, note) = generic::table_add::<K>(store, data, param, from_said, logical, name, note)?;
        made_id = id;
        Ok(note)
    })?;
    generic::table_answer::<K>(store, pid, &made_id)
}

/// A table of the plan changed
pub fn plan_table_set(store: &mut Store, pid: &str, table: &str, patch: &Value) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_set::<K>(store, data, table, patch))?;
    generic::table_answer::<K>(store, pid, table)
}

/// A column of the latest version of a table of the plan written
pub fn plan_table_column_set(store: &mut Store, pid: &str, table: &str, column_said: &Value, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_column_set::<K>(store, data, table, column_said, column))?;
    generic::table_answer::<K>(store, pid, table)
}

/// a column taken out of the latest version of a table of the plan
pub fn plan_table_column_remove(store: &mut Store, pid: &str, table: &str, column: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| generic::table_column_remove(data, table, column))?;
    generic::table_answer::<K>(store, pid, table)
}

/// A new version of a table of the plan
pub fn plan_table_version_add(store: &mut Store, pid: &str, table: &str, note: &str, is_read: bool, is_moved: bool) -> Result<Value> {
    plan_changed(store, pid, &mut |store, data| generic::table_version_add::<K>(store, data, table, note, is_read, is_moved))?;
    generic::table_answer::<K>(store, pid, table)
}

/// the actions reading a table of the plan moved to one of its versions
pub fn plan_table_use(store: &mut Store, pid: &str, table: &str, version: &Value, id_list: Option<Vec<String>>, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let (said, note) = generic::table_use::<K>(store, data, table, version, id_list.as_deref(), side)?;
        changed = said;
        Ok(note)
    })?;
    changed_answer(store, pid, changed)
}

/// a table taken out of the plan: refused while an action reads it
pub fn plan_table_remove(store: &mut Store, pid: &str, table: &str) -> Result<Value> {
    plan_changed(store, pid, &mut |_, data| generic::table_remove::<K>(data, table))?;
    plan_get(store, pid, "")
}

/// option sets copied into the plan from the database a parameter is bound to, as read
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

/// without param, the tables of the plan; with a database parameter, what a form offers of it
pub fn plan_table_list(store: &Store, pid: &str, param: &str) -> Result<Value> {
    generic::table_list::<K>(store, pid, param)
}

/// a table of the plan, or one among the definitions of a parameter
pub fn plan_table_get(store: &Store, pid: &str, table: &str, param: &str, version: Option<&Value>) -> Result<Value> {
    generic::table_get::<K>(store, pid, table, param, version)
}

// ---------- what is not found as expected, processed

/// what the actions depend on pointed at another: another table or version, or another column of it
pub fn plan_depend_rebind(store: &mut Store, pid: &str, table: &str, to: &str, column: &str, side: &str, version: Option<&Value>) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        let (said, note) = generic::depend_rebind::<K>(store, data, table, to, column, side, version)?;
        changed = said;
        Ok(note)
    })?;
    changed_answer(store, pid, changed)
}

/// what is found now taken as what is expected: of an action, of the actions reading a table, of all
pub fn plan_depend_accept(store: &mut Store, pid: &str, action: &str, table: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        changed = generic::depend_accept::<K>(store, data, action, table)?;
        Ok("what is found taken as expected".into())
    })?;
    changed_answer(store, pid, changed)
}

/// the rules naming a column of a table of the plan taken out of every action reading it
pub fn plan_depend_drop(store: &mut Store, pid: &str, table: &str, column: &str, side: &str) -> Result<Value> {
    let mut changed = Vec::new();
    plan_changed(store, pid, &mut |store, data| {
        changed = generic::depend_drop::<K>(store, data, table, column, side)?;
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

/// an option set map put into the plan (made, or the one of its key replaced): its two option sets the plan's own
pub fn choice_put(data: &mut Value, resolver: &mut PlanResolver, said: &Value, map_id: &str) -> Result<Value> {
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

// ---------- what a check plan takes from a migration plan parameter

/// an option set mapping of a migration plan parameter copied into the plan under a name of its own: its option
/// sets those of the database parameters standing for the migration plan's databases, copied in when the plan
/// lacks them; it says where it came from
fn choice_import(store: &Store, data: &mut Value, resolver: &mut PlanResolver, param: &str, key: &str, name: &str) -> Result<Value> {
    let Some(mig) = resolver.mig_plan(param) else {
        return Err(invalid(format!("the plan has no migration plan parameter {param} bound to a migration plan that is there")));
    };
    let Some(found) = mig.choice_map_of(key) else {
        return Err(dmt_base::error::not_found(format!("the migration plan has no option set mapping {key}")));
    };
    let param_of = |side: &str| -> Result<String> {
        let database = mig.database_of(side);
        if let Some(one) = list_at(data, "paramList").iter().find(|one| text_at(one, "type") == "database" && one.get("database").and_then(Value::as_str) == Some(database.as_str())) {
            return Ok(text_of(&one["id"]));
        }
        let name_of = store.find("database", &database).and_then(|one| one.get("name").filter(|name| truthy(Some(name))).map(text_of)).unwrap_or_else(|| database.clone());
        Err(invalid(format!("the plan is given no database parameter for {name_of}, the {side} of the migration plan: add it first")))
    };
    let name = [Some(name.to_string()).filter(|one| !one.is_empty()), found.get("name").filter(|one| truthy(Some(one))).map(text_of)].into_iter().flatten().next().unwrap_or_else(|| key.to_string());
    let source_param = param_of("source")?;
    let target_param = param_of("target")?;
    let pair_of = |pair: &Value, key: &str, other: &str| pair.get(key).or_else(|| pair.get(other)).cloned().unwrap_or(Value::Null);
    let said = json!({
        "name": name,
        "source": { "param": source_param, "choice": found.get("source").and_then(|side| side.get("choice")) },
        "target": { "param": target_param, "choice": found.get("target").and_then(|side| side.get("choice")) },
        "optionList": list_at(&found, "optionList").iter().map(|pair| json!({ "source": pair_of(pair, "source", "from"), "target": pair_of(pair, "target", "to") })).collect::<Vec<_>>(),
        "onMissing": found.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail")),
        "from": { "param": param, "key": key, "plan": mig.id },
    });
    // the two option sets as the migration plan holds them, when this plan has them not
    let mig_resolver = dmt_migration::plan::resolver_of(store, &mig.data)?;
    for side in ["source", "target"] {
        let choice_name = said[side].get("choice").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        if let Some(choice) = mig_resolver.base.choice_by(side).get(&choice_name).cloned() {
            let from = json!({ "kind": "mig-plan", "plan": mig.id, "planName": mig.name, "time": dmt_core::ids::time_now() });
            dmt_core::plan::take::choice_put(data, &mut resolver.base, &text_of(&said[side]["param"]), &choice, &from);
        }
    }
    let taken: Vec<String> = list_at(data, "choiceMapList").iter().map(|one| text_at(one, "key").to_string()).collect();
    let mut map_id = dmt_core::plan::choice::map_id_of(&name);
    while taken.contains(&map_id) {
        let number = map_id.rsplit_once('-').and_then(|(head, tail)| tail.parse::<u64>().ok().filter(|_| !tail.is_empty() && tail.chars().all(|one| one.is_ascii_digit())).map(|number| (head.to_string(), number)));
        map_id = match number {
            Some((head, number)) => format!("{head}-{}", number + 1),
            None => format!("{map_id}-2"),
        };
    }
    choice_put(data, resolver, &said, &map_id)
}

/// an option set mapping of a migration plan parameter copied into the plan
pub fn plan_choice_import(store: &mut Store, pid: &str, param: &str, key: &str, name: &str) -> Result<Value> {
    let mut body = Value::Null;
    plan_changed(store, pid, &mut |store, data| {
        let mut resolver = resolver_of(store, data)?;
        body = choice_import(store, data, &mut resolver, param, key, name)?;
        Ok(format!("option set map {} imported", text_of(&body["key"])))
    })?;
    Ok(json!({ "choiceMap": body }))
}

/// every rule and way rows are found an action takes from a table map of a migration plan parameter written into
/// the action, every option set mapping of it a rule goes through copied into the plan
fn mig_plan_localize(store: &Store, data: &mut Value, param: &str) -> Result<Value> {
    let mut resolver = resolver_of(store, data)?;
    let mut action_out: Vec<String> = Vec::new();
    let mut map_out: Vec<String> = Vec::new();
    let mut imported: Vec<(String, String)> = Vec::new();
    for action in list_at(data, "actionList").to_vec() {
        let aid = text_of(action.get("id").unwrap_or(&Value::Null));
        if ["identify", "column"].iter().any(|key| action.get(*key).is_some_and(|said| text_at(said, "from") == "table-map" && said.get("param").and_then(Value::as_str) == Some(param))) {
            crate::action::action_inline(data, &mut resolver, &aid)?;
            action_out.push(aid);
        }
    }
    let count = list_at(data, "actionList").len();
    for index in 0..count {
        let mut is_changed = false;
        let rule_count = data["actionList"][index].get("column").map(|one| list_at(one, "columnList").len()).unwrap_or(0);
        for rule_index in 0..rule_count {
            let reference = data["actionList"][index]["column"]["columnList"][rule_index].get("choice").and_then(|one| one.get("map")).cloned().unwrap_or(Value::Null);
            if text_at(&reference, "from") != crate::resolve::PARAM_MIG_PLAN || reference.get("param").and_then(Value::as_str) != Some(param) || !truthy(reference.get("key")) {
                continue;
            }
            let key = text_of(&reference["key"]);
            let made = match imported.iter().find(|(one, _)| *one == key) {
                Some((_, made)) => made.clone(),
                None => {
                    let made = text_of(&choice_import(store, data, &mut resolver, param, &key, "")?["key"]);
                    imported.push((key.clone(), made.clone()));
                    map_out.push(made.clone());
                    made
                }
            };
            data["actionList"][index]["column"]["columnList"][rule_index]["choice"]["map"] = json!({ "from": "plan", "key": made });
            is_changed = true;
        }
        let aid = text_of(data["actionList"][index].get("id").unwrap_or(&Value::Null));
        if is_changed && !action_out.contains(&aid) {
            action_out.push(aid);
        }
    }
    Ok(json!({ "actionList": action_out, "choiceMapList": map_out }))
}

/// What the plan takes from a parameter, copied into it, so it no longer depends on it: of a database, the option
/// sets its tables use and the scopes it is narrowed by; of a migration plan, the rules and mappings its actions
/// take from it
pub fn plan_localize(store: &mut Store, pid: &str, param: &str, choice_list: Option<&[String]>, is_scope_taken: bool) -> Result<Value> {
    let plan = plan_open(store, pid, "")?;
    here_check(store, pid, &plan.data)?;
    let Some(said) = list_at(&plan.data, "paramList").iter().find(|one| one.get("id").and_then(Value::as_str) == Some(param)).cloned() else {
        return Err(dmt_base::error::not_found(format!("the plan has no parameter {param}")));
    };
    let out = if text_at(&said, "type") == crate::resolve::PARAM_MIG_PLAN {
        let mut out = Value::Null;
        plan_changed(store, pid, &mut |store, data| {
            out = mig_plan_localize(store, data, param)?;
            Ok(format!("what is taken from {param} localized"))
        })?;
        out
    } else {
        generic::localize_database::<K>(store, pid, param, choice_list, is_scope_taken, &["tableScope", "choiceScope"])?
    };
    let mut answer = plan_get(store, pid, "")?;
    answer["localized"] = out;
    Ok(answer)
}
