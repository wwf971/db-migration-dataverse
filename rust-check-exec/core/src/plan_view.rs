//! A plan read as the Migration check shows a plan (doc/chk_impl_exec_tool.md#the-window): the plan chosen on
//! the first page, or the plan a folder holds (of a run, of a folder examined), **described as `check/plan/get`
//! of the Migration check describes a plan of its own**, so the page draws it with the views of that tool: as a
//! document, and as its scenes. Nothing is changed by it and nothing is kept: the plan is described over a
//! workspace holding nothing (`dmt-check-tool` plan_input.rs `store_of_nothing`).
//!
//! ```text
//! plan/view { from?: setup | run | examine }
//!   → { from, source: check-plan | check-input,
//!       plan: { … what check/plan/get answers: paramList, tableList, actionList (as written, and resolved),
//!                 choiceMapList, tableById, choiceByParam, version … },
//!       actionList: [{ id, runId, order }],   noteList: [ … ] }
//! ```
//!
//! | the plan file | what is described |
//! | --- | --- |
//! | a migration check plan as the app keeps it (`dmt.resource/1`, kind check-plan) | its document, as it is written: every action of it, those the tool leaves out too |
//! | a plan of the format of the input (`dmt.check-input/1`: a plan file, a pack) | the plan as run, written as the document the Migration check would make of it (`dmt-check-input` check_import.rs `plan_document_of`, the translation its import of a pack makes) |
//!
//! Of a folder, the plan is the one kept in it: the file as it was given (`plan/source.*`) when that is a plan
//! of the app, else the plan as run (`plan/plan.json`). `actionList` says, for each action of the plan
//! described, the id it has in the plan as run and its place among the actions that run (null: it does not).

use serde_json::{Map, Value, json};
use std::path::Path;

use dmt_check_input::check_import::plan_document_of;
use dmt_check_tool::plan::{CHECK_PLAN, document_of, plan_describe};
use dmt_check_tool::plan_input::{plan_resource_read, store_of_nothing};
use dmt_core::plan::document::PlanDocument;

use crate::check_plan::{SOURCE_CHECK_PLAN, check_plan_said};
use crate::compile::plan_compile;
use crate::error::{Result, conflict, invalid};
use crate::format::KIND_CHOICE_MAP;
use crate::output::{json_file_read, manifest_read};
use crate::plan::PlanFile;
use crate::value::{list_at, text_at, text_of, truthy};

/// what the file of a plan described is, when it is a file of the format of the input
pub const SOURCE_CHECK_INPUT: &str = "check-input";
const FROM_LIST: [&str; 3] = ["setup", "run", "examine"];

/// A document described as a plan of the Migration check is, over a workspace holding nothing. **Only the plan
/// itself is answered**: over such a workspace whatever the plan names outside itself is not found, which is no
/// finding about the plan, so what a description says of how a plan stands in its workspace (its problems, what
/// is not found as expected, what cannot run and why) is left out. What the tool leaves out of a run, and what
/// it was told of the plan, are lists of its own (`plan/open`: leftOutList, problemList; the manifest of a run)
fn describe(id: &str, document: Value) -> Result<Value> {
    let store = store_of_nothing()?;
    let plan = PlanDocument { kind: &CHECK_PLAN, id: id.to_string(), partition: "real".into(), head: None, version_view: String::new(), is_dirty: false, rank: String::new(), data: document };
    let mut view = plan_describe(&store, &plan)?;
    if let Some(map) = view.as_object_mut() {
        map.remove("isRunnable");
        map.insert("problemList".into(), json!([]));
        map.insert("dependList".into(), json!([]));
    }
    let stand_drop = |one: &mut Value| {
        if let Some(map) = one.as_object_mut() {
            map.remove("isRunnable");
            for (key, nothing) in [("isLeftOut", json!(false)), ("leftOutWhy", json!("")), ("problemList", json!([])), ("dependCount", json!(0))] {
                if map.contains_key(key) {
                    map.insert(key.into(), nothing);
                }
            }
        }
    };
    view["actionList"].as_array_mut().into_iter().flatten().for_each(stand_drop);
    for table in view["tableList"].as_array_mut().into_iter().flatten() {
        table["actionList"].as_array_mut().into_iter().flatten().for_each(stand_drop);
    }
    Ok(view)
}

/// a table says the database it is assumed to be in by the name its parameter is called by (name_by_param)
fn database_name_set(view: &mut Value, name_by_param: &[(String, String)]) {
    for table in view["tableList"].as_array_mut().into_iter().flatten() {
        if let Some((_, name)) = name_by_param.iter().find(|(param, _)| param == text_at(table, "param")) {
            table["databaseName"] = json!(name);
        }
    }
}

/// A migration check plan as the app keeps it (its resource file), described as it is written: (its view, the id
/// each of its actions has in the plan as run). A parameter bound to what the file does not hold is called as
/// the file says it was (needList)
fn resource_view(raw: &Value) -> Result<(Value, Vec<(String, String)>)> {
    // read as the tool reads it to run it: refused in the same words, and the ids its actions have in the format
    let made = plan_resource_read(raw)?;
    let data = &raw["itemList"][0]["data"];
    let mut view = describe(text_at(&made.resource, "id"), document_of(data))?;
    let named: Vec<(String, String)> = list_at(raw, "needList").iter().filter(|one| truthy(one.get("key")) && truthy(one.get("name"))).map(|one| (text_of(&one["key"]), text_of(&one["name"]))).collect();
    let mut name_by_param: Vec<(String, String)> = Vec::new();
    for param in view["paramList"].as_array_mut().into_iter().flatten() {
        let key = [param.get("database"), param.get("plan")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        // (described over a workspace holding nothing, what it is bound to is not there: called by its key)
        if let Some((_, name)) = named.iter().find(|(one, _)| *one == key).filter(|_| truthy(param.get("isMissing"))) {
            param["name"] = json!(name);
            name_by_param.push((text_of(&param["id"]), name.clone()));
        }
    }
    database_name_set(&mut view, &name_by_param);
    let id_by = list_at(&view, "actionList").iter().map(|one| text_of(&one["id"])).map(|id| (made.id_by.get(&id).cloned().unwrap_or_else(|| id.clone()), id)).map(|(run_id, id)| (id, run_id)).collect();
    Ok((view, id_by))
}

/// A plan as run (of the format of the input) described as the plan the Migration check would make of it: (its
/// view, the id each of its actions has in the plan as run, what the translation said)
fn plan_run_view(plan_run: &Value, file_name: &str) -> Result<(Value, Vec<(String, String)>, Vec<String>)> {
    let plan = &plan_run["plan"];
    let mut body = Map::new();
    for key in ["id", "name", "description", "note"] {
        if let Some(said) = plan.get(key) {
            body.insert(key.into(), said.clone());
        }
    }
    for key in ["source", "target", "option", "actionList"] {
        body.insert(key.into(), plan_run.get(key).cloned().unwrap_or(Value::Null));
    }
    // the mappings its rules go through are those the plan as run carries
    let find = |kind: &str, id: &str| -> Option<Value> { (kind == KIND_CHOICE_MAP).then(|| list_at(plan_run, "choiceMapList").iter().find(|one| text_at(one, "id") == id).cloned()).flatten() };
    let from_said = json!({ "kind": "file", "file": file_name, "time": plan_run["version"].get("time").cloned().unwrap_or(Value::Null) });
    let mut note_list = Vec::new();
    let document = plan_document_of(&store_of_nothing()?, &Value::Object(body), &find, from_said, &mut note_list)?;
    let mut view = describe(text_at(plan, "id"), document)?;
    // a side is bound to nothing (the connections ticked say which database it is): called as the plan calls it
    let mut name_by_param: Vec<(String, String)> = Vec::new();
    for param in view["paramList"].as_array_mut().into_iter().flatten() {
        if !truthy(param.get("name")) && truthy(param.get("label")) {
            param["name"] = param["label"].clone();
            name_by_param.push((text_of(&param["id"]), text_of(&param["label"])));
        }
    }
    database_name_set(&mut view, &name_by_param);
    // an action keeps the id it has in the format (one the translation left out is in no view)
    let said: Vec<&str> = list_at(plan_run, "actionList").iter().map(|one| text_at(one, "id")).collect();
    let id_by = list_at(&view, "actionList").iter().map(|one| text_of(&one["id"])).filter(|id| said.contains(&id.as_str())).map(|id| (id.clone(), id)).collect();
    Ok((view, id_by, note_list))
}

/// the version read, as a page of the Migration check says one: of the plan as run (none: a single plan, one version)
fn version_said(plan_run: &Value) -> Value {
    let version = &plan_run["version"];
    let mut out = json!({
        "id": null, "number": version.get("number").cloned().unwrap_or(json!(1)), "count": version.get("count").cloned().unwrap_or(json!(1)),
        "time": version.get("time").filter(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null), "note": text_at(version, "note"),
        "isLocked": truthy(version.get("isLocked")), "isHead": true, "isDirty": false, "isView": true,
    });
    if truthy(version.get("alias")) {
        out["alias"] = version["alias"].clone();
    }
    out
}

/// The view of a plan: raw: its file when that is a plan of the app (else, and when that file cannot be read as
/// one any more, the plan as run is what is described)
fn view_of(from: &str, raw: Option<&Value>, plan_run: &Value, file_name: &str) -> Result<Value> {
    let of_resource = raw.and_then(|raw| resource_view(raw).ok());
    let (source, (mut view, id_by, note_list)) = match of_resource {
        Some((view, id_by)) => (SOURCE_CHECK_PLAN, (view, id_by, Vec::new())),
        None => (SOURCE_CHECK_INPUT, plan_run_view(plan_run, file_name)?),
    };
    view["version"] = version_said(plan_run);
    // the place of each among the actions that run, as the plan compiled says it
    let compiled = plan_compile(plan_run);
    let action_list: Vec<Value> = list_at(&view, "actionList")
        .iter()
        .map(|one| {
            let id = text_of(&one["id"]);
            let run_id = id_by.iter().find(|(said, _)| *said == id).map(|(_, run_id)| run_id.clone());
            let order = run_id.as_ref().and_then(|run_id| compiled.action_list.iter().find(|spec| spec.id == *run_id)).map(|spec| spec.order);
            json!({ "id": id, "runId": run_id, "order": order })
        })
        .collect();
    Ok(json!({ "from": from, "source": source, "plan": view, "actionList": action_list, "noteList": note_list }))
}

/// the plan a folder holds: (its file when that is a plan of the app, the plan as run, the name its file had)
fn folder_plan(dir: &Path) -> Result<(Option<Value>, Value, String)> {
    let manifest = manifest_read(dir)?;
    let plan_run = json_file_read(&dir.join(Some(text_at(&manifest["plan"], "run")).filter(|said| !said.is_empty()).unwrap_or("plan/plan.json")))?;
    let stored = text_at(&manifest["plan"]["file"], "stored");
    let raw = Some(stored).filter(|stored| !stored.is_empty()).and_then(|stored| std::fs::read(dir.join(stored)).ok()).and_then(|bytes| check_plan_said(&bytes));
    Ok((raw, plan_run, text_at(&manifest["plan"]["file"], "name").to_string()))
}

/// `plan/view { from? }`: the plan chosen on the first page (setup, as when nothing is said: its file and the
/// plan as run), the plan of the run open (its folder) or of the folder examined, described
pub fn plan_view(param: &Value, chosen: Option<(&PlanFile, &Value)>, run_dir: Option<&Path>, examined: Option<&Path>) -> Result<Value> {
    let from = Some(text_at(param, "from")).filter(|said| !said.is_empty()).unwrap_or("setup");
    match from {
        "setup" => {
            let (file, plan_run) = chosen.ok_or_else(|| conflict("no plan is chosen"))?;
            let raw = (file.source == SOURCE_CHECK_PLAN).then(|| check_plan_said(&file.bytes)).flatten();
            view_of(from, raw.as_ref(), plan_run, &file.file_name)
        }
        "run" | "examine" => {
            let dir = if from == "run" { run_dir.ok_or_else(|| conflict("no run is open"))? } else { examined.ok_or_else(|| conflict("no folder is examined"))? };
            let (raw, plan_run, file_name) = folder_plan(dir)?;
            view_of(from, raw.as_ref(), &plan_run, &file_name)
        }
        other => Err(invalid(format!("the plan read is of one of {}, not {other}", FROM_LIST.join(", ")))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::Api;

    /// a migration check plan as the app keeps it: an action whose id the format does not take, one switched
    /// off, one taking its rules from a migration plan the file does not hold; a database the file names
    const APP_PLAN: &str = r#"format: dmt.resource/1
kind: check-plan
name: Members
key: p1
toolList: [check]
written: { time: '2026-12-22T16:07:14.218+09:00', by: db-migration-tool, version: 0.1.0, folder: real }
needList: [{ key: db1, kind: database, name: Legacy }, { key: mig1, kind: mig-plan, name: Legacy to Cloud }]
itemList:
- part: ''
  kind: check-plan
  name: Members
  lang: json
  pathList: [/check/plan/p1]
  data:
    format: dmt.check-plan/3
    name: Members
    description: Every member
    note: ''
    paramList:
    - { id: source, type: database, database: db1 }
    - { id: target, type: database, database: null }
    - { id: migration, type: mig-plan, plan: mig1 }
    tableList:
    - id: t1
      param: source
      versionList:
      - { number: 1, definition: { logical: new_member, name: Member, entitySet: new_members, primaryId: new_memberid, columnList: [{ logical: new_code, name: Code, type: String }, { logical: new_name, name: Name, type: String }] } }
    - id: t2
      param: target
      versionList:
      - { number: 1, definition: { logical: new_member, name: Member, entitySet: new_members, primaryId: new_memberid, columnList: [{ logical: new_code, name: Code, type: String }, { logical: new_name, name: Name, type: String }] } }
    choiceList: []
    option: { batchSize: 50 }
    actionList:
    - { id: a_count, kind: row-count, name: Members counted, source: { table: t1, version: 1 }, target: { table: t2, version: 1 } }
    - { id: act_member, kind: row-compare, name: Members, source: { table: t1, version: 1 }, target: { table: t2, version: 1 },
        identify: { from: inline, by: key, columnList: [{ source: new_code, target: new_code }] },
        column: { from: inline, columnList: [{ source: new_name, target: new_name, compare: same }] } }
    - { id: a3, kind: row-compare, name: As migrated, source: { table: t1, version: 1 }, target: { table: t2, version: 1 },
        identify: { from: table-map, param: migration, map: m1 }, column: { from: table-map, param: migration, map: m1 } }
    - { id: a4, kind: row-count, name: Not now, isDisabled: true, source: { table: t1, version: 1 }, target: { table: t2, version: 1 } }
    choiceMapList: []
    timeCreated: '2026-12-17T17:03:45.298+09:00'
"#;

    /// a plan of the format of the input, kept in two versions: the latest counts and compares one table, a
    /// column of it through an option set mapping written in the rule
    const INPUT_PLAN: &str = r#"format: dmt.check-input/1
kind: versioned-plan
id: p-input
name: Accounts
versionList:
- time: '2026-12-10T09:00:00.000+09:00'
  isLocked: true
  plan:
    name: Accounts
    source: { name: Legacy }
    target: { name: Cloud }
    actionList: []
- time: '2026-12-11T09:00:00.000+09:00'
  alias: second
  note: with the ranks
  plan:
    name: Accounts
    description: Every account
    source: { name: Legacy }
    target: { name: Cloud }
    option: { batchSize: 200 }
    actionList:
    - id: account-count
      name: Accounts counted
      check: row-count
      source: { table: &account { logical: account, name: Account, entitySet: accounts, primaryId: accountid, primaryName: name, columnList: [{ logical: name, name: Name, type: String }, { logical: new_rank, name: Rank, type: Picklist, choice: new_rank }] } }
      target: { table: *account }
    - id: account
      name: Accounts
      check: row-compare
      source:
        table: *account
        choiceList: [{ name: new_rank, displayName: Rank, optionList: [{ value: 1, label: A }, { value: 2, label: B }] }]
      target:
        table: *account
        choiceList: [{ name: new_rank, displayName: Rank, optionList: [{ value: 100, label: A }, { value: 101, label: B }] }]
      identify: { by: key, columnList: [{ source: name, target: name }] }
      columnList:
      - { source: name, target: name, compare: same }
      - { source: new_rank, target: new_rank, compare: choice, choice: { by: map, map: { optionList: [{ source: 1, target: 100 }, { source: 2, target: 101 }] } } }
"#;

    fn ask(api: &Api, name: &str, param: Value) -> std::result::Result<Value, String> {
        let answer = api.call(name, &param);
        if answer["code"] == json!(0) { Ok(answer["data"].clone()) } else { Err(text_at(&answer, "message").to_string()) }
    }

    fn file_of(name: &str, text: &str) -> (std::path::PathBuf, String) {
        let dir = std::env::temp_dir().join(format!("chkexec-test-plan-view-{}", crate::output::id_new()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join(name);
        std::fs::write(&path, text).unwrap();
        (dir, path.to_string_lossy().to_string())
    }

    fn id_list(list: &[Value]) -> Vec<&str> {
        list.iter().map(|one| text_at(one, "id")).collect()
    }

    #[test]
    fn a_plan_of_the_app_is_described_as_it_is_written() {
        let (dir, path) = file_of("検証計画-Members.yaml", APP_PLAN);
        let api = Api::new();
        // nothing chosen: nothing to read
        assert_eq!(ask(&api, "plan/view", json!({})).unwrap_err(), "no plan is chosen");
        ask(&api, "plan/open", json!({ "path": path })).unwrap();
        let view = ask(&api, "plan/view", json!({})).unwrap();
        assert_eq!((text_at(&view, "from"), text_at(&view, "source")), ("setup", "check-plan"));
        let plan = &view["plan"];
        assert_eq!((text_at(plan, "id"), text_at(plan, "name"), text_at(plan, "description")), ("p1", "Members", "Every member"));
        // its one version, as old as its file, read only
        assert_eq!((&plan["version"]["number"], &plan["version"]["count"], text_at(&plan["version"], "time"), &plan["version"]["isView"]), (&json!(1), &json!(1), "2026-12-22T16:07:14.218+09:00", &json!(true)));
        // every action of the document, those the tool leaves out too, each with its place among those that run
        assert_eq!(id_list(list_at(plan, "actionList")), ["a_count", "act_member", "a3", "a4"]);
        assert_eq!(
            view["actionList"],
            json!([{ "id": "a_count", "runId": "a-count", "order": 1 }, { "id": "act_member", "runId": "act-member", "order": 2 }, { "id": "a3", "runId": "a3", "order": null }, { "id": "a4", "runId": "a4", "order": null }])
        );
        // an action resolved says how its rows are found and how its columns are compared; one taking its rules from
        // a migration plan the file does not hold is described as written
        let member = &list_at(plan, "actionList")[1];
        assert_eq!((text_at(&member["resolved"]["identify"], "by"), list_at(&member["resolved"], "ruleList").len()), ("key", 1));
        assert_eq!((&list_at(plan, "actionList")[2]["resolved"], &list_at(plan, "actionList")[3]["isDisabled"]), (&Value::Null, &json!(true)));
        // its parameters, a database the file names called as the file says it was; its tables with their columns
        let param_list = list_at(plan, "paramList");
        assert_eq!(id_list(param_list), ["source", "target", "migration"]);
        assert_eq!((text_at(&param_list[0], "name"), text_at(&param_list[2], "name")), ("Legacy", "Legacy to Cloud"));
        assert_eq!(id_list(list_at(plan, "tableList")), ["t1", "t2"]);
        assert_eq!(text_at(&list_at(plan, "tableList")[0], "databaseName"), "Legacy");
        // the plan itself: nothing of how it stands in a workspace (over one holding nothing, nothing it names is found)
        assert_eq!((&plan["problemList"], &plan["dependList"], plan.get("isRunnable")), (&json!([]), &json!([]), None));
        assert!(list_at(plan, "actionList").iter().all(|one| one["problemList"] == json!([]) && one["isLeftOut"] == json!(false) && one.get("isRunnable").is_none()));
        assert_eq!(list_at(&plan["tableById"]["t1"]["definitionByVersion"]["1"], "columnList").len(), 2);
        assert_eq!(ask(&api, "plan/view", json!({ "from": "run" })).unwrap_err(), "no run is open");
        assert_eq!(ask(&api, "plan/view", json!({ "from": "other" })).unwrap_err(), "the plan read is of one of setup, run, examine, not other");
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn a_plan_of_the_input_format_is_described_as_the_plan_made_of_it() {
        let (dir, path) = file_of("検証計画-Accounts.yaml", INPUT_PLAN);
        let api = Api::new();
        ask(&api, "plan/open", json!({ "path": path })).unwrap();
        let view = ask(&api, "plan/view", json!({ "from": "setup" })).unwrap();
        assert_eq!((text_at(&view, "source"), &view["noteList"]), ("check-input", &json!([])));
        let plan = &view["plan"];
        assert_eq!((text_at(plan, "id"), text_at(plan, "name"), text_at(plan, "description")), ("p-input", "Accounts", "Every account"));
        // the version chosen: the latest of its two
        assert_eq!((&plan["version"]["number"], &plan["version"]["count"], text_at(&plan["version"], "alias"), text_at(&plan["version"], "note")), (&json!(2), &json!(2), "second", "with the ranks"));
        // its two sides are the database parameters source and target, called as the plan calls them
        let param_list = list_at(plan, "paramList");
        assert_eq!(id_list(param_list), ["source", "target"]);
        assert_eq!((text_at(&param_list[0], "name"), text_at(&param_list[1], "name"), text_at(&param_list[0], "binding")), ("Legacy", "Cloud", "none"));
        // the tables its actions describe are tables of the plan, one a side; its actions keep their ids
        let table_list = list_at(plan, "tableList");
        assert_eq!(table_list.iter().map(|one| (text_at(one, "param"), text_at(one, "logical"))).collect::<Vec<_>>(), [("source", "account"), ("target", "account")]);
        assert_eq!((text_at(&table_list[0]["from"], "file"), text_at(&table_list[1], "databaseName")), ("検証計画-Accounts.yaml", "Cloud"));
        assert_eq!(view["actionList"], json!([{ "id": "account-count", "runId": "account-count", "order": 1 }, { "id": "account", "runId": "account", "order": 2 }]));
        let account = &list_at(plan, "actionList")[1];
        assert_eq!((text_at(account, "kind"), text_at(&account["resolved"]["identify"], "by")), ("row-compare", "key"));
        let rule_list = list_at(&account["resolved"], "ruleList");
        assert_eq!(rule_list.iter().map(|one| (text_at(one, "source"), text_at(one, "compare"))).collect::<Vec<_>>(), [("name", "same"), ("new_rank", "choice")]);
        // the option sets its columns use are described with it
        assert_eq!(list_at(&plan["choiceByParam"]["target"]["new_rank"], "optionList").len(), 2);

        // an earlier version chosen is the one described
        ask(&api, "plan/choose", json!({ "kind": "versioned-plan", "id": "p-input", "version": 1 })).unwrap();
        let first = ask(&api, "plan/view", json!({})).unwrap();
        assert_eq!((&first["plan"]["version"]["number"], list_at(&first["plan"], "actionList").len()), (&json!(1), 0));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn the_plan_of_a_folder_is_the_one_kept_in_it() {
        // a folder as a run leaves it: its manifest, the plan as run, the file as it was given
        let api = Api::new();
        for (name, text, source, action_count) in [("app.yaml", APP_PLAN, "check-plan", 4), ("input.yaml", INPUT_PLAN, "check-input", 2)] {
            let (dir, path) = file_of(name, text);
            ask(&api, "plan/open", json!({ "path": path })).unwrap();
            let file = crate::check_plan::plan_file_open(&path).unwrap();
            let (kind, id) = file.plan_key_list[0].clone();
            let (plan_run, _) = crate::plan::plan_run_build(&file, &kind, &id, None).unwrap();
            let out = dir.join("out");
            std::fs::create_dir_all(out.join("plan")).unwrap();
            std::fs::write(out.join("plan/source.yaml"), text).unwrap();
            crate::output::json_write(&out.join("plan/plan.json"), &plan_run).unwrap();
            let manifest = json!({ "format": crate::output::OUTPUT_FORMAT, "id": "r1", "plan": { "hash": crate::plan::plan_hash(&plan_run), "file": { "name": name, "container": "yaml", "stored": "plan/source.yaml" }, "run": "plan/plan.json" }, "actionList": [] });
            crate::output::yaml_write(&out.join(crate::output::MANIFEST_NAME), &manifest, "").unwrap();
            let view = view_of("examine", folder_plan(&out).unwrap().0.as_ref(), &folder_plan(&out).unwrap().1, name).unwrap();
            assert_eq!((text_at(&view, "source"), list_at(&view["plan"], "actionList").len()), (source, action_count));
            // read by the api once the folder is examined, the same as the plan chosen
            ask(&api, "examine/open", json!({ "path": out.to_string_lossy() })).unwrap();
            let examined = ask(&api, "plan/view", json!({ "from": "examine" })).unwrap();
            let chosen = ask(&api, "plan/view", json!({ "from": "setup" })).unwrap();
            assert_eq!((text_at(&examined, "from"), &examined["actionList"]), ("examine", &chosen["actionList"]));
            assert_eq!(id_list(list_at(&examined["plan"], "actionList")), id_list(list_at(&chosen["plan"], "actionList")));
            // the file kept gone: the plan as run is what is described
            std::fs::remove_file(out.join("plan/source.yaml")).unwrap();
            let alone = ask(&api, "plan/view", json!({ "from": "examine" })).unwrap();
            assert_eq!((text_at(&alone, "source"), list_at(&alone["plan"], "actionList").len()), ("check-input", 2));
            ask(&api, "examine/close", json!({})).unwrap();
            std::fs::remove_dir_all(&dir).ok();
        }
    }
}
