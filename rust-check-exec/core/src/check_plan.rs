//! A migration check plan as the app keeps it, read as a plan file (doc/chk_impl_exec_tool.md#the-plan-file):
//! one resource file of the other tools (`dmt.resource/1`, kind `check-plan`: what Export… of the page of a
//! plan writes as YAML), handed over as it is. **It is put into the format of the input when it is read**
//! (`dmt-check-tool` plan_input.rs, the Rust version of what the app does when it prepares a folder for
//! this tool): one plan kept in versions holding one version, listed, chosen and run as any other. The
//! file is kept as it was given: a run freezes its bytes, and the plan as run beside them. As a plan file of
//! the format, it may say the folder its runs are written into (`outputFolder`, beside its name).
//!
//! The file holds its plan and nothing the plan names: an action that needs what is not in it (rules taken
//! from a migration plan) is left out and said with why, the others run; a file of which nothing is left to
//! run is refused, saying why.
//!
//! ```text
//! plan_file_open(path)   a plan file read, whatever it is: a pack, a plan of the format, a plan of the app
//! ```

use serde_json::Value;

use crate::compile::LeftOut;
use crate::error::{Result, invalid};
use crate::plan::{PlanFile, plan_file_bytes, plan_file_of_bytes, plan_file_of_plan};
use crate::value::{text_at, text_of, truthy};

/// what a plan file read from a plan of the app says it is (`PlanFile::source`)
pub const SOURCE_CHECK_PLAN: &str = "check-plan";

/// what a file says, when it says it is a migration check plan of the app; None: anything else (a pack,
/// a plan of the format, no YAML)
pub(crate) fn check_plan_said(bytes: &[u8]) -> Option<Value> {
    if bytes.starts_with(b"PK") {
        return None;
    }
    // a file that names no check plan anywhere is none: not read twice
    let text = std::str::from_utf8(bytes).ok().filter(|text| text.contains(SOURCE_CHECK_PLAN))?;
    let raw = dmt_base::yaml::yaml_read(text.strip_prefix('\u{feff}').unwrap_or(text)).ok()?;
    (text_at(&raw, "kind") == SOURCE_CHECK_PLAN).then_some(raw)
}

/// A plan file read, whatever it is: a pack or a plan of the format of the input (plan.rs), or a migration
/// check plan as the app keeps it, put into the format. Of the last, what its file alone cannot say is in
/// `left_out_list`; one of which nothing can be run is refused, saying why
pub fn plan_file_open(path: &str) -> Result<PlanFile> {
    let (file_name, bytes) = plan_file_bytes(path)?;
    let Some(raw) = check_plan_said(&bytes) else {
        return plan_file_of_bytes(path, &file_name, bytes);
    };
    let made = dmt_check_tool::plan_input::plan_resource_read(&raw).map_err(|error| invalid(format!("{file_name} (a migration check plan of the app) cannot be run: {}", error.message)))?;
    // an action switched off is said as this tool says one of a plan of the format (compile.rs)
    let left_out_list = made
        .left_out_list
        .iter()
        .map(|one| {
            let is_disabled = truthy(one.get("isDisabled"));
            LeftOut { id: text_at(one, "id").into(), name: text_at(one, "name").into(), kind: text_at(one, "kind").into(), why: if is_disabled { "switched off in the plan".into() } else { text_at(one, "why").into() }, is_disabled }
        })
        .collect();
    let mut file = plan_file_of_plan(path, &file_name, bytes, SOURCE_CHECK_PLAN, &made.resource, left_out_list)?;
    // the folder its runs are written into, when a person wrote one into the file (outputFolder, as a plan file of the format says it)
    file.output_folder = raw.get("outputFolder").filter(|said| said.is_string()).map(text_of).unwrap_or_default().trim().to_string();
    file.action_output_default = raw.get("actionOutputFolder").filter(|said| said.is_string()).map(text_of).unwrap_or_default().trim().to_string();
    // and the folder each action says its results go into (outputFolder of the action, beside its name), by
    // the id the action has in the format
    for action in crate::value::list_at(&raw["itemList"][0]["data"], "actionList") {
        let said = action.get("outputFolder").filter(|said| said.is_string()).map(text_of).unwrap_or_default().trim().to_string();
        let id = action.get("id").map(text_of).unwrap_or_default();
        if !said.is_empty() && !id.is_empty() {
            file.action_output_list.push((0, made.id_by.get(&id).cloned().unwrap_or(id), said));
        }
    }
    Ok(file)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::Api;
    use crate::value::list_at;
    use serde_json::json;

    /// a migration check plan as the app keeps it: an action that says everything itself, one taking its
    /// rules from a migration plan, one switched off
    const APP_PLAN: &str = r#"# A resource of db-migration-tool
format: dmt.resource/1
kind: check-plan
name: Members
outputFolder: 01.マスタ比較/Members
key: p1
toolList: [check]
written: { time: '2026-12-22T16:07:14.218+09:00', by: db-migration-tool, version: 0.1.0, folder: real }
needList: [{ key: mig1, kind: mig-plan, name: Legacy to Cloud }]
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
    - { id: source, type: database, database: null }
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
    - { id: act_member, kind: row-compare, name: Members, source: { table: t1, version: 1 }, target: { table: t2, version: 1 },
        identify: { from: inline, by: key, columnList: [{ source: new_code, target: new_code }] },
        column: { from: inline, columnList: [{ source: new_name, target: new_name, compare: same }] } }
    - { id: a2, kind: row-count, name: Members counted, source: { table: t1, version: 1 }, target: { table: t2, version: 1 } }
    - { id: a3, kind: row-compare, name: As migrated, source: { table: t1, version: 1 }, target: { table: t2, version: 1 },
        identify: { from: table-map, param: migration, map: m1 }, column: { from: table-map, param: migration, map: m1 } }
    - { id: a4, kind: row-count, name: Not now, isDisabled: true, source: { table: t1, version: 1 }, target: { table: t2, version: 1 } }
    choiceMapList: []
    timeCreated: '2026-12-17T17:03:45.298+09:00'
"#;

    fn ask(api: &Api, name: &str, param: Value) -> std::result::Result<Value, String> {
        let answer = api.call(name, &param);
        if answer["code"] == json!(0) { Ok(answer["data"].clone()) } else { Err(text_at(&answer, "message").to_string()) }
    }

    #[test]
    fn a_plan_of_the_app_is_opened_and_chosen_as_a_plan_file_is() {
        let dir = std::env::temp_dir().join(format!("chkexec-test-check-plan-{}", crate::output::id_new()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("検証計画-Members.yaml");
        std::fs::write(&path, APP_PLAN).unwrap();
        let whole = path.to_string_lossy().to_string();

        // the file as it was given, and the one plan it holds in the format
        let file = plan_file_open(&whole).unwrap();
        assert_eq!((file.container, file.source, file.bytes.as_slice(), file.plan_key_list.len()), ("yaml", SOURCE_CHECK_PLAN, APP_PLAN.as_bytes(), 1));
        assert_eq!(file.file_hash, crate::plan::sha256_hex(APP_PLAN.as_bytes()));
        assert_eq!(file.left_out_list.iter().map(|one| (one.id.as_str(), one.is_disabled)).collect::<Vec<_>>(), [("a3", false), ("a4", true)]);
        assert_eq!(file.output_folder, "01.マスタ比較/Members");

        // opened by the api: its one plan chosen at once, its latest (and only) version
        let api = Api::new();
        let setup = ask(&api, "plan/open", json!({ "path": whole })).unwrap();
        let plan = &setup["plan"];
        assert_eq!((text_at(&plan["file"], "container"), text_at(&plan["file"], "source"), text_at(&plan["file"], "hash")), ("yaml", "check-plan", file.file_hash.as_str()));
        assert_eq!(list_at(plan, "planList").len(), 1);
        let chosen = &plan["chosen"];
        assert_eq!((text_at(chosen, "kind"), text_at(chosen, "id"), text_at(chosen, "name"), text_at(chosen, "description")), ("versioned-plan", "p1", "Members", "Every member"));
        assert_eq!(text_at(chosen, "outputFolder"), "01.マスタ比較/Members");
        assert_eq!(chosen["version"], json!({ "number": 1, "count": 1, "alias": "", "note": "", "time": "2026-12-22T16:07:14.218+09:00", "isLocked": true }));
        assert_eq!((&chosen["sideName"], &chosen["option"]), (&json!({ "source": "source", "target": "target" }), &json!({ "batchSize": 50, "pageSize": 500, "retryMax": 3 })));
        // an id of the app the format does not take is given one it does
        let action_list: Vec<(&str, &str)> = list_at(chosen, "actionList").iter().map(|one| (text_at(one, "id"), text_at(one, "kind"))).collect();
        assert_eq!(action_list, [("act-member", "row-compare"), ("a2", "row-count")]);
        assert_eq!(chosen["errorCount"], json!(0), "{}", chosen["problemList"]);
        // what the file alone cannot say is left out with why, as an action switched off is
        let left_out: Vec<(&str, &str, bool)> = list_at(chosen, "leftOutList").iter().map(|one| (text_at(one, "id"), text_at(one, "why"), one["isDisabled"] == json!(true))).collect();
        assert_eq!(
            left_out,
            [
                ("a3", "it takes its rules from a table map of the migration plan Legacy to Cloud, which the file does not hold: copy them into the plan in the app (Localize…) and export it again", false),
                ("a4", "switched off in the plan", true),
            ]
        );

        // chosen by hand as any plan kept in versions: the same plan as run (its hash), and a version it has not refused
        let hash = text_at(chosen, "hash").to_string();
        let again = ask(&api, "plan/choose", json!({ "kind": "versioned-plan", "id": "p1", "version": 1 })).unwrap();
        assert_eq!(text_at(&again["plan"]["chosen"], "hash"), hash);
        assert_eq!(list_at(&again["plan"]["chosen"], "leftOutList").len(), 2);
        assert!(ask(&api, "plan/choose", json!({ "kind": "versioned-plan", "id": "p1", "version": 2 })).unwrap_err().contains("has no version 2"));
        // the same file read by another window is the same plan
        assert_eq!(text_at(&ask(&Api::new(), "plan/open", json!({ "path": whole })).unwrap()["plan"]["chosen"], "hash"), hash);

        // a plan of which nothing is left to run is no plan file, and says why
        let none = dir.join("nothing.yaml");
        std::fs::write(&none, APP_PLAN.replace("    - { id: act_member", "    - { isDisabled: true, id: act_member").replace("    - { id: a2,", "    - { isDisabled: true, id: a2,")).unwrap();
        assert_eq!(
            ask(&api, "plan/open", json!({ "path": none.to_string_lossy() })).unwrap_err(),
            "nothing.yaml (a migration check plan of the app) cannot be run: none of its 4 actions can be run by the execution tool: As migrated: it takes its rules from a table map of the migration plan Legacy to Cloud, which the file does not hold: copy them into the plan in the app (Localize…) and export it again"
        );
        // a plan file of the format is read as ever
        let own = dir.join("own.yaml");
        std::fs::write(&own, "format: dmt.check-input/1\nkind: versioned-plan\nid: p9\nname: Own\nnote: beside a check-plan\nversionList:\n- plan:\n    name: Own\n    source: { name: L }\n    target: { name: C }\n    actionList: []\n").unwrap();
        let file = plan_file_open(&own.to_string_lossy()).unwrap();
        assert_eq!((file.source, file.left_out_list.len(), file.plan_key_list.len()), ("", 0, 1));
        std::fs::remove_dir_all(&dir).ok();
    }
}
