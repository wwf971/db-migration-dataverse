//! An execution derived from another (doc/chk_impl.md#a-derived-execution), as python derives it
//! (`dmt/check/check_derive.py`): the rows of some outcomes an execution found, gathered across its batches into
//! a set of rows per action, checked again by the actions chosen, in the plan it froze narrowed to them. It says
//! where it came from and follows none of it.

use regex::Regex;
use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_core::project::Project;
use dmt_core::resource::Store;
use dmt_core::run::journal::jsonl_iter;

use crate::exec::{CheckExec, STATE_COMPLETE, STATE_ONGOING, exec_list, exec_put};
use crate::receipt::{OUTCOME_LIST, OUTCOME_PROBLEM_LIST, outcome_file};
use crate::rowset::{row_set_check, row_set_shown, row_set_spec, row_set_text};

/// the outcomes whose rows are checked again, in their order; none said: those that are a problem
fn outcome_list_check(outcome_list: Option<&Value>) -> Result<Vec<String>> {
    let Some(said) = outcome_list.filter(|one| !one.is_null()) else {
        return Ok(OUTCOME_PROBLEM_LIST.iter().map(|one| one.to_string()).collect());
    };
    let Some(list) = said.as_array().filter(|list| !list.is_empty()) else {
        return Err(invalid(format!("the rows checked again are those of one outcome or more: {}", OUTCOME_LIST.join(", "))));
    };
    if let Some(wrong) = list.iter().find(|one| !one.as_str().is_some_and(|text| OUTCOME_LIST.contains(&text))) {
        return Err(invalid(format!("an outcome is one of {}, not {}", OUTCOME_LIST.join(", "), text_of(wrong))));
    }
    Ok(OUTCOME_LIST.iter().filter(|one| list.iter().any(|said| said.as_str() == Some(**one))).map(|one| one.to_string()).collect())
}

/// the execution derived from and the plan it froze: refused when it holds no plan as frozen, or while it goes
fn parent_of(project: &Project, eid: &str) -> Result<(CheckExec, Value, Map<String, Value>)> {
    let one = CheckExec::open(Store::open(project.clone())?, eid)?;
    let name = one.name();
    let frozen = one.frozen().map_err(|error| invalid(format!("the execution {name} holds no plan as frozen, so nothing can be derived from it: {}", error.message)))?;
    let state = one.state_of(&one.state());
    if state["state"] == json!(STATE_ONGOING) {
        return Err(conflict(format!("the execution {name} is going: what it finds changes while it goes. Pause it first, or let it end")));
    }
    Ok((one, frozen, state))
}

/// the ids of the source rows of those outcomes, across the batches done, and how many rows of each outcome
fn gather(one: &CheckExec, spec: &Value, batch_list: &[Value], outcome_set: &[String]) -> (Vec<String>, Map<String, Value>) {
    let mut id_list: Vec<String> = Vec::new();
    let mut count_by = Map::new();
    for batch in batch_list {
        if text_at(batch, "state") != "done" {
            continue;
        }
        let index = batch.get("index").and_then(Value::as_i64).unwrap_or(0);
        for row in jsonl_iter(&outcome_file(&one.dir, text_at(spec, "id"), index)) {
            let said = text_at(&row, "outcome").to_string();
            let before = count_by.get(&said).and_then(Value::as_i64).unwrap_or(0);
            count_by.insert(said.clone(), json!(before + 1));
            if outcome_set.contains(&said) && truthy(row.get("id")) {
                let id = text_of(&row["id"]).to_lowercase();
                if !id_list.contains(&id) {
                    id_list.push(id);
                }
            }
        }
    }
    (id_list, count_by)
}

/// what would be derived of an execution, action by action, and the ids of the rows of each kept
fn derive_plan(one: &CheckExec, frozen: &Value, state: &Map<String, Value>, outcome_list: Option<&Value>, action_id_list: Option<&Value>) -> Result<(Value, Vec<(String, Vec<String>)>)> {
    let outcome_list = outcome_list_check(outcome_list)?;
    let chosen: Option<Vec<String>> = match action_id_list.filter(|one| !one.is_null()) {
        None => None,
        Some(Value::Array(list)) => Some(list.iter().map(text_of).collect()),
        Some(_) => return Err(invalid("the actions chosen are a list of their ids")),
    };
    let st = one.state();
    let mut out_list: Vec<Value> = Vec::new();
    let mut id_list_by: Vec<(String, Vec<String>)> = Vec::new();
    for spec in list_at(frozen, "actionList") {
        let found = one.action_state(spec, &st, false);
        let aid = text_at(spec, "id").to_string();
        let mut item = Map::new();
        for (key, value) in [("id", json!(aid)), ("name", found["name"].clone()), ("kind", spec["kind"].clone()), ("source", found["source"].clone()), ("target", found["target"].clone()), ("state", found["state"].clone()),
                             ("isClean", found["isClean"].clone()), ("batchDone", found["batchDone"].clone()), ("batchTotal", found["batchTotal"].clone()), ("rowCount", json!(0))] {
            item.insert(key.into(), value);
        }
        let batch_done = found["batchDone"].as_u64().unwrap_or(0);
        let why = if text_at(spec, "kind") == "row-compare" {
            let (id_list, count_by) = gather(one, spec, list_at(&found, "batchList"), &outcome_list);
            item.insert("countByOutcome".into(), Value::Object(count_by));
            item.insert("rowCount".into(), json!(id_list.len()));
            let why = if !id_list.is_empty() { String::new() } else if batch_done > 0 { format!("none of the rows it checked is {}", outcome_list.join(" or ")) } else { "it checked nothing yet".into() };
            id_list_by.push((aid.clone(), id_list));
            why
        } else {
            // a row count has no rows to narrow to: counted again as it is, when its counts differed
            item.insert("isCountedAgain".into(), json!(true));
            let is_done = text_at(&found, "state") == "done";
            if is_done && !truthy(found.get("isClean")) { String::new() } else if is_done { "its two tables held as many rows".into() } else { "it counted nothing yet".into() }
        };
        item.insert("isPossible".into(), json!(why.is_empty()));
        item.insert("why".into(), json!(why));
        item.insert("isIncluded".into(), json!(why.is_empty() && chosen.as_ref().is_none_or(|list| list.contains(&aid))));
        out_list.push(Value::Object(item));
    }
    if let Some(chosen) = &chosen {
        for action_id in chosen {
            let Some(known) = out_list.iter().find(|item| text_at(item, "id") == action_id) else {
                return Err(invalid(format!("the plan the execution froze has no action {action_id}")));
            };
            if !truthy(known.get("isPossible")) {
                return Err(invalid(format!("{} has nothing to check again: {}", text_of(&known["name"]), text_at(known, "why"))));
            }
        }
    }
    let included: Vec<&Value> = out_list.iter().filter(|item| truthy(item.get("isIncluded"))).collect();
    let row_count: u64 = included.iter().map(|item| item["rowCount"].as_u64().unwrap_or(0)).sum();
    let action_count = included.len();
    let kept: Vec<(String, Vec<String>)> = id_list_by.into_iter().filter(|(id, _)| included.iter().any(|item| text_at(item, "id") == id)).collect();
    let preview = json!({
        "exec": one.id, "execName": one.name(), "state": state["state"], "isComplete": state["state"] == json!(STATE_COMPLETE),
        "from": frozen.get("from").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})),
        "outcomeList": outcome_list, "actionList": out_list, "actionCount": action_count, "rowCount": row_count,
    });
    Ok((preview, kept))
}

/// what deriving would make of an execution, nothing made
pub fn derive_preview(project: &Project, eid: &str, outcome_list: Option<&Value>, action_id_list: Option<&Value>) -> Result<Value> {
    let (one, frozen, state) = parent_of(project, eid)?;
    Ok(derive_plan(&one, &frozen, &state, outcome_list, action_id_list)?.0)
}

/// the plan an execution froze, narrowed to what is checked again
fn frozen_narrowed(frozen: &Value, preview: &Value, id_list_by: &[(String, Vec<String>)], origin: &Value) -> Result<Value> {
    let mut out = frozen.clone();
    let kept: Vec<String> = list_at(preview, "actionList").iter().filter(|item| truthy(item.get("isIncluded"))).map(|item| text_at(item, "id").to_string()).collect();
    let mut row_set_by: Map<String, Value> = Map::new();
    for (action_id, id_list) in id_list_by {
        row_set_by.insert(action_id.clone(), row_set_check(&json!({ "idList": id_list, "from": origin }))?);
    }
    let mut action_list = Vec::new();
    for action_id in &kept {
        let Some(mut spec) = list_at(frozen, "actionList").iter().find(|one| text_at(one, "id") == action_id).cloned() else { continue };
        if let Some(row_set) = row_set_by.get(action_id) {
            let made = row_set_spec(row_set);
            let text = row_set_text(&made);
            spec["rowSet"] = made;
            spec["rowSetText"] = json!(text);
        }
        action_list.push(spec);
    }
    out["actionList"] = json!(action_list);
    let word = format!("{} rows of {}", list_at(preview, "outcomeList").iter().map(text_of).collect::<Vec<_>>().join(" or "), text_of(&preview["execName"]));
    let mut left_out = list_at(frozen, "leftOutList").to_vec();
    for item in list_at(preview, "actionList").iter().filter(|item| !truthy(item.get("isIncluded"))) {
        let why = if item.get("isPossible") == Some(&Value::Bool(false)) { format!("not checked again: {}", text_at(item, "why")) } else { format!("not chosen to check again the {word}") };
        left_out.push(json!({ "action": item["id"], "name": item["name"], "why": why, "isDerivedOut": true }));
    }
    out["leftOutList"] = json!(left_out);
    if out.get("document").is_some_and(Value::is_object) {
        let document_list: Vec<Value> = list_at(&out["document"], "actionList")
            .iter()
            .filter(|action| kept.iter().any(|id| action.get("id").map(text_of).as_deref() == Some(id.as_str())))
            .map(|action| {
                let mut action = action.clone();
                if let Some(row_set) = row_set_by.get(text_at(&action, "id")) {
                    action["rowSet"] = row_set.clone();
                }
                action
            })
            .collect();
        out["document"]["actionList"] = json!(document_list);
    }
    if out.get("view").is_some_and(Value::is_object) {
        let view_list: Vec<Value> = list_at(&out["view"], "actionList")
            .iter()
            .filter(|action| kept.iter().any(|id| action.get("id").map(text_of).as_deref() == Some(id.as_str())))
            .map(|action| match row_set_by.get(text_at(action, "id")) {
                Some(row_set) => {
                    let shown = row_set_shown(row_set);
                    let mut action = action.clone();
                    action["rowSet"] = shown.clone();
                    let mut resolved = action.get("resolved").and_then(Value::as_object).cloned().unwrap_or_default();
                    resolved.insert("rowSet".into(), shown);
                    resolved.insert("rowSetText".into(), json!(row_set_text(row_set)));
                    action["resolved"] = Value::Object(resolved);
                    action
                }
                None => action.clone(),
            })
            .collect();
        out["view"]["actionList"] = json!(view_list);
    }
    Ok(out)
}

/// base, or base and a number no other name has
fn name_free(base: &str, name_list: &[String]) -> String {
    if !name_list.iter().any(|one| one == base) {
        return base.to_string();
    }
    let mut count = 2;
    while name_list.iter().any(|one| *one == format!("{base} {count}")) {
        count += 1;
    }
    format!("{base} {count}")
}

/// An execution derived from another: made at once, in the data folder of the execution derived from, never run
pub fn exec_derive(project: &Project, eid: &str, outcome_list: Option<&Value>, action_id_list: Option<&Value>, name: &str) -> Result<Value> {
    let (one, frozen, state) = parent_of(project, eid)?;
    let (preview, id_list_by) = derive_plan(&one, &frozen, &state, outcome_list, action_id_list)?;
    let outcome_word = list_at(&preview, "outcomeList").iter().map(text_of).collect::<Vec<_>>().join(" or ");
    if preview["actionCount"].as_u64().unwrap_or(0) == 0 {
        return Err(invalid(format!("nothing to check again: none of the actions of {} found a row that is {outcome_word}, nor a count that differed", text_of(&preview["execName"]))));
    }
    let now = dmt_core::ids::time_now();
    let origin = json!({ "kind": "exec", "exec": one.id, "execName": preview["execName"], "outcomeList": preview["outcomeList"], "time": now });
    let derived_from = json!({ "exec": one.id, "execName": preview["execName"], "outcomeList": preview["outcomeList"], "actionCount": preview["actionCount"], "rowCount": preview["rowCount"], "state": state["state"], "time": now });
    let mut narrowed = frozen_narrowed(&frozen, &preview, &id_list_by, &origin)?;
    narrowed["derivedFrom"] = derived_from.clone();
    narrowed["time"] = json!(now);
    let body: Map<String, Value> = narrowed.as_object().into_iter().flatten().filter(|(key, _)| *key != "time" && *key != "hash").map(|(key, value)| (key.clone(), value.clone())).collect();
    narrowed["hash"] = json!(dmt_core::fileio::hash_data(&Value::Object(body)));
    let base = Regex::new(r" \(derived\)( \d+)?$").expect("a derived name").replace(&text_of(&preview["execName"]), "").to_string();
    let name = if name.trim().is_empty() {
        let name_list: Vec<String> = exec_list(project)?.iter().map(|item| text_of(item.get("name").unwrap_or(&Value::Null))).collect();
        name_free(&format!("{base} (derived)"), &name_list)
    } else {
        name.trim().to_string()
    };
    let mut extra = Map::new();
    extra.insert("derivedFrom".into(), derived_from);
    let mut store = Store::open(project.clone())?;
    let folder = one.folder.clone();
    let new_id = exec_put(&mut store, &narrowed, &name, &folder, Some(&extra))?;
    Ok(CheckExec::open(Store::open(project.clone())?, &new_id)?.describe(true))
}
