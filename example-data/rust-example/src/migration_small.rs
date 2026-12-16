//! The small example (`example-data/python/dmt_example/migration_small.py`, doc/dmt_impl_example.md#the-small-example): seven tables of Legacy and
//! Cloud and about a hundred rows, every resource of the tools made of them. The rows are seeded as python seeds them
//! (dmt-base `py_random.rs`): the same rows, whichever backend makes them.
//!
//! ```text
//! LEGACY_TEXT,          the tables of the two databases, in the neutral form (example-data/data/
//! CLOUD_TEXT            migration-small-legacy.yaml, migration-small-cloud.yaml)
//! seed_rows             rows of Legacy and what Cloud has already, with records meant to fail and records found in
//!                       the target already, the same or not (a conflict)
//! example_plan_decide   what a person decided in the migration plan beyond what the names told
//! example_check_create  the migration check plan, showing each way a rule may be said, and its execution, run
//! example_check_revise  what a person changed in it after that run: two versions more
//! build                 an instance: local databases, connections, a pool, the scans, a migration plan in two
//!                       versions, an execution of it, two diagrams, a migration check plan in four versions with an
//!                       execution of its second, run
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::Result;
use dmt_base::py_random::{PyRandom, uuid4_of};
use dmt_base::value::{list_at, text_at, text_of};
use dmt_core::resource::Store;

use crate::instance::ExampleBuild;

/// the rows of a database: its tables in the order they were made, each with its rows
pub type TableRows = Vec<(String, Vec<Map<String, Value>>)>;

const LEGACY_TEXT: &str = include_str!("../../data/migration-small-legacy.yaml");
const CLOUD_TEXT: &str = include_str!("../../data/migration-small-cloud.yaml");
const USER_LIST: [(&str, &str, &str); 6] =
    [("CORP", "taro.yamada", "山田 太郎"), ("CORP", "hanako.sato", "佐藤 花子"), ("CORP", "ichiro.suzuki", "鈴木 一郎"), ("CORP", "yuki.tanaka", "田中 由紀"), ("CORP", "ken.ito", "伊藤 健"), ("CORP", "mai.kato", "加藤 舞")];
const TOWN_LIST: [&str; 10] = ["中央", "本町", "栄", "緑ヶ丘", "桜台", "新町", "東山", "西原", "南が丘", "北野"];

/// the tables of Legacy (legacy) or Cloud (cloud) of the small example, in the neutral form
pub fn example_schema_read(db: &str) -> Value {
    dmt_base::yaml::yaml_read(if db == "legacy" { LEGACY_TEXT } else { CLOUD_TEXT }).unwrap_or(Value::Null)
}

pub fn guid(random: &mut PyRandom) -> String {
    uuid4_of(random.getrandbits(128))
}

fn row(pair_list: Vec<(&str, Value)>) -> Map<String, Value> {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

fn id_of(one: &Map<String, Value>, key: &str) -> Value {
    one.get(key).cloned().unwrap_or(Value::Null)
}

/// { legacy, cloud } of tables and rows: row_count members and properties, twice as many rooms, master_count masters;
/// the members whose town is too long, the properties without a name, by their index
pub fn seed_rows(row_count: usize, seed: u128, master_count: usize, member_fail: &[usize], property_empty: &[usize]) -> (TableRows, TableRows) {
    let mut random = PyRandom::new(seed);
    let mut legacy: TableRows = Vec::new();
    let mut cloud: TableRows = Vec::new();
    let user_pw: Vec<Map<String, Value>> = USER_LIST
        .iter()
        .map(|(domain, user, name)| {
            let id = guid(&mut random);
            row(vec![("systemuserid", json!(id)), ("domainname", json!(format!("{domain}\\{user}"))), ("fullname", json!(name)), ("internalemailaddress", json!(format!("{user}@corp.local")))])
        })
        .collect();
    legacy.push(("systemuser".into(), user_pw.clone()));
    // Cloud has the users of its own: other ids, UPNs; the last user of Legacy is not there
    let mut cloud_user: Vec<Map<String, Value>> = USER_LIST[..USER_LIST.len() - 1]
        .iter()
        .map(|(_, user, name)| {
            let id = guid(&mut random);
            row(vec![("systemuserid", json!(id)), ("domainname", json!(format!("{user}@example.com"))), ("fullname", json!(name)), ("internalemailaddress", json!(format!("{user}@example.com")))])
        })
        .collect();
    let id = guid(&mut random);
    cloud_user.push(row(vec![("systemuserid", json!(id)), ("domainname", json!("admin@example.com")), ("fullname", json!("管理者")), ("internalemailaddress", json!("admin@example.com"))]));
    cloud.push(("systemuser".into(), cloud_user));
    let area: Vec<Map<String, Value>> = TOWN_LIST
        .iter()
        .map(|name| {
            let id = guid(&mut random);
            row(vec![("new_areaid", json!(id)), ("new_name", json!(format!("{name}エリア")))])
        })
        .collect();
    legacy.push(("new_area".into(), area.clone()));
    // two areas are in Cloud already with the same ids: one the same, one renamed since (a conflict)
    let mut renamed = area[1].clone();
    renamed.insert("new_name".into(), json!(format!("{}（改称）", text_of(&area[1]["new_name"]))));
    cloud.push(("new_area".into(), vec![area[0].clone(), renamed]));
    let mut pair_list: Vec<Map<String, Value>> = Vec::new();
    let mut pair_seen: Vec<(String, String)> = Vec::new();
    for user in &user_pw {
        for one in random.sample(&area, 3) {
            let pair = (text_of(&user["systemuserid"]), text_of(&one["new_areaid"]));
            if pair_seen.contains(&pair) {
                continue;
            }
            pair_seen.push(pair);
            let id = guid(&mut random);
            pair_list.push(row(vec![("new_systemuser_new_areaid", json!(id)), ("systemuserid", id_of(user, "systemuserid")), ("new_areaid", id_of(&one, "new_areaid"))]));
        }
    }
    legacy.push(("new_systemuser_new_area".into(), pair_list));
    let master: Vec<Map<String, Value>> = (0..master_count)
        .map(|index| {
            let id = guid(&mut random);
            row(vec![("new_propertymasterid", json!(id)), ("new_code", json!(format!("B-{:03}", index + 1))), ("new_name", json!(format!("物件マスタ {}", index + 1)))])
        })
        .collect();
    legacy.push(("new_propertymaster".into(), master.clone()));
    // half of the masters exist in Cloud already, with ids of their own: found by their code
    let cloud_master: Vec<Map<String, Value>> = master
        .iter()
        .step_by(2)
        .map(|one| {
            let id = guid(&mut random);
            row(vec![("new_propertymasterid", json!(id)), ("new_code", id_of(one, "new_code")), ("new_name", id_of(one, "new_name"))])
        })
        .collect();
    cloud.push(("new_propertymaster".into(), cloud_master));
    let stamp = |index: usize| format!("20{}-0{}-1{}T0{}:1{}:00+09:00", 19 + index % 5, 1 + index % 9, index % 9, index % 10, index % 6);
    let mut member = Vec::new();
    for index in 0..row_count {
        let mut town = format!("{}{}丁目", random.choice(&TOWN_LIST), index % 9 + 1);
        if member_fail.contains(&index) {
            // longer than the 50 characters of Cloud: the record fails
            town = "長い町名の例".repeat(12);
        }
        let id = guid(&mut random);
        let created_by = id_of(random.choice(&user_pw), "systemuserid");
        let created_on = stamp(index);
        let modified_by = id_of(random.choice(&user_pw), "systemuserid");
        let modified_on = stamp(index + 3);
        let desired = if index % 3 != 0 { id_of(random.choice(&master), "new_propertymasterid") } else { Value::Null };
        let bonus = if index % 4 != 0 { json!(random.randrange(0, 200) as f64) } else { Value::Null };
        let contact = *random.choice(&[1, 2, 3]);
        let web_join = *random.choice(&["0", "1"]);
        member.push(row(vec![
            ("new_memberbasicid", json!(id)),
            ("createdby", created_by),
            ("createdon", json!(created_on)),
            ("modifiedby", modified_by),
            ("modifiedon", json!(modified_on)),
            ("new_desiredmasterid", desired),
            ("new_bonusplan", bonus),
            ("new_street", json!(format!("{}-{}-{}", index % 9 + 1, index % 20 + 1, index % 7 + 1))),
            ("new_town", json!(town)),
            ("new_phone", json!(format!("090-{:04}-{:04}", 1000 + index, 5678 + index % 4000))),
            ("new_phonearea", json!(format!("0{}", 3 + index % 6))),
            ("new_contactmethod", json!(contact)),
            ("importsequencenumber", json!(index)),
            ("new_webjoin", json!(web_join)),
        ]));
    }
    legacy.push(("new_memberbasic".into(), member));
    let mut property = Vec::new();
    for index in 0..row_count {
        let id = guid(&mut random);
        let name = if property_empty.contains(&index) { String::new() } else { format!("物件 {:04}", index + 1) };
        let created_by = id_of(random.choice(&user_pw), "systemuserid");
        let created_on = stamp(index);
        let modified_by = id_of(random.choice(&user_pw), "systemuserid");
        let modified_on = stamp(index + 5);
        let master_id = id_of(random.choice(&master), "new_propertymasterid");
        let area_id = id_of(random.choice(&area), "new_areaid");
        let comment = if index % 5 != 0 { json!(format!("お知らせ {}", index % 12)) } else { Value::Null };
        let mail = *random.choice(&[100000000, 100000001, 100000002]);
        let address = format!("{} {}-{}", random.choice(&TOWN_LIST), index % 30 + 1, index % 12 + 1);
        let listing = *random.choice(&[1, 2, 3]);
        property.push(row(vec![
            ("new_propertyid", json!(id)),
            ("new_name", json!(name)),
            ("createdby", created_by),
            ("createdon", json!(created_on)),
            ("modifiedby", modified_by),
            ("modifiedon", json!(modified_on)),
            ("new_propertymasterid", master_id),
            ("new_thirdareaid", area_id),
            ("new_areamailcomment1", comment),
            ("new_areamailstatus", json!(mail)),
            ("new_address", json!(address)),
            ("new_listingstatus", json!(listing)),
            ("importsequencenumber", json!(index)),
        ]));
    }
    let unit: Vec<Map<String, Value>> = (0..row_count * 2)
        .map(|index| {
            let id = guid(&mut random);
            let layout = *random.choice(&[1, 2, 3]);
            row(vec![
                ("new_unitid", json!(id)),
                ("new_number", json!(format!("{}", 100 + index % 12 + (index / 12 % 3) * 100))),
                ("new_propertyid", id_of(&property[index / 2], "new_propertyid")),
                ("new_layout", json!(layout)),
            ])
        })
        .collect();
    legacy.push(("new_property".into(), property));
    legacy.push(("new_unit".into(), unit));
    (legacy, cloud)
}

pub fn row_count_of(table_rows: &TableRows) -> usize {
    table_rows.iter().map(|(_, row_list)| row_list.len()).sum()
}

// ---------- what a person decided in the migration plan, beyond what the names told

/// an entry of the columns of a table map: { process, ...more, source?, target? }
fn entry(source: &str, target: &str, process: &str, more: Value) -> Value {
    let mut out = Map::new();
    out.insert("process".into(), json!(process));
    out.extend(more.as_object().cloned().unwrap_or_default());
    if !source.is_empty() {
        out.insert("source".into(), json!(source));
    }
    if !target.is_empty() {
        out.insert("target".into(), json!(target));
    }
    Value::Object(out)
}

fn copy(source: &str, target: &str) -> Value {
    entry(source, target, "copy", json!({}))
}

fn copy_with(source: &str, target: &str, more: Value) -> Value {
    entry(source, target, "copy", more)
}

fn skip(source: &str, reason: &str) -> Value {
    entry(source, "", "skip", json!({ "reason": reason }))
}

fn target_of(logical: &str) -> Value {
    json!({ "param": "target", "table": logical })
}

/// what a person decides of the example's migration plan (its table maps are keyed by the source tables)
pub fn example_plan_decide(store: &mut Store, pid: &str) -> Result<()> {
    use dmt_migration::plan_map::{plan_choice_propose, plan_choice_set, plan_map_get, plan_map_set};
    let mut choice = Map::new();
    for (source, target) in [("new_areamailstatus", "new_areamailstatus"), ("new_listingstatus", "new_status"), ("new_layout", "new_layout")] {
        let proposed = plan_choice_propose(store, pid, source, target)?;
        let set = plan_choice_set(store, pid, &proposed, &source.replace('_', "-"))?;
        choice.insert(source.into(), set["choiceMap"]["key"].clone());
    }
    let system: Vec<Value> = ["createdby", "modifiedby", "modifiedon"].iter().map(|name| skip(name, "written by the platform")).collect();
    let user_skip: Vec<Value> = ["systemuserid", "domainname", "fullname", "internalemailaddress", "createdon", "modifiedon", "overriddencreatedon", "createdby", "modifiedby"]
        .iter()
        .map(|name| skip(name, "the users are not migrated, only found"))
        .collect();
    plan_map_set(
        store,
        pid,
        "systemuser",
        &json!({
            "target": target_of("systemuser"), "match": "key", "write": "none", "note": "the users exist in Cloud: found by their sign-in name",
            "matchColumnList": [{ "source": "domainname", "target": "domainname", "stepList": [{ "op": "upn", "name": "UPN", "domainMap": { "CORP": "example.com" } }] }],
            "columnList": user_skip,
        }),
    )?;
    let with_system = |list: Vec<Value>| -> Vec<Value> { list.into_iter().chain(system.iter().cloned()).collect() };
    let skip_created = || skip("overriddencreatedon", "createdon is written into it");
    plan_map_set(
        store,
        pid,
        "new_propertymaster",
        &json!({
            "target": target_of("new_propertymaster"), "match": "key", "write": "create", "note": "half of the masters are in Cloud with ids of their own: found by code, the rest created",
            "matchColumnList": [{ "source": "new_code", "target": "new_code" }],
            "columnList": with_system(vec![copy("new_propertymasterid", "new_propertymasterid"), copy("new_code", "new_code"), copy("new_name", "new_name"), copy("createdon", "createdon"), skip_created()]),
        }),
    )?;
    let length = |max: i64| json!({ "op": "check-length", "max": max, "name": "桁数の確認" });
    let mut member = vec![copy("new_memberbasicid", "new_memberid"), copy("createdon", "createdon")];
    member.extend(system.iter().cloned());
    member.extend([
        copy("new_desiredmasterid", "new_desiredmasterid"),
        copy("new_bonusplan", "new_bonusplan"),
        copy_with("new_street", "new_street", json!({ "stepList": [length(50)] })),
        copy_with("new_town", "new_town", json!({ "stepList": [length(50)] })),
        copy_with("new_phone", "new_phone", json!({ "stepList": [{ "op": "digits", "name": "ハイフンを除く" }, { "op": "check-length", "max": 15 }] })),
        copy("new_phonearea", "new_phone1"),
        entry(
            "new_contactmethod",
            "new_preferredcontact",
            "choice",
            json!({ "choiceMapInline": { "optionList": [{ "source": 1, "target": 10 }, { "source": 2, "target": 20 }, { "source": 3, "target": 30 }], "onMissing": "fail" } }),
        ),
        skip("importsequencenumber", "a number of an import of the source"),
        skip("new_webjoin", "移管対象外: the target keeps no web sign-up flag"),
        skip_created(),
    ]);
    plan_map_set(store, pid, "new_memberbasic", &json!({ "target": target_of("new_member"), "match": "guid", "columnList": member }))?;
    let mut property = vec![copy("new_propertyid", "new_estateid"), copy("new_name", "new_name"), copy("createdon", "createdon")];
    property.extend(system.iter().cloned());
    property.extend([
        copy("new_propertymasterid", "new_propertymasterid"),
        copy("new_thirdareaid", "new_thirdareaid"),
        copy("new_areamailcomment1", "new_areamailcomment1"),
        entry("new_areamailstatus", "new_areamailstatus", "choice", json!({ "choiceMap": choice["new_areamailstatus"] })),
        copy_with("new_address", "new_location", json!({ "stepList": [{ "op": "check-length", "max": 100 }] })),
        entry("new_listingstatus", "new_status", "choice", json!({ "choiceMap": choice["new_listingstatus"] })),
        skip("importsequencenumber", "a number of an import of the source"),
        skip_created(),
        entry("", "new_source", "const", json!({ "value": "Legacy" })),
    ]);
    plan_map_set(store, pid, "new_property", &json!({ "target": target_of("new_estate"), "match": "guid", "columnList": property }))?;
    let mut unit = vec![
        copy("new_unitid", "new_roomid"),
        copy("new_number", "new_number"),
        copy("new_propertyid", "new_estateid"),
        entry("new_layout", "new_layout", "choice", json!({ "choiceMap": choice["new_layout"] })),
        copy("createdon", "createdon"),
    ];
    unit.extend(system.iter().cloned());
    unit.push(skip_created());
    plan_map_set(store, pid, "new_unit", &json!({ "target": target_of("new_room"), "match": "guid", "columnList": unit }))?;
    plan_map_set(
        store,
        pid,
        "new_systemuser_new_area",
        &json!({
            "target": target_of("new_systemuser_new_area"), "match": "pair", "write": "associate", "note": "the areas each user is in charge of: associations of the N:N relationship",
            "columnList": [copy("new_systemuser_new_areaid", "new_systemuser_new_areaid"), copy("systemuserid", "systemuserid"), copy("new_areaid", "new_areaid")],
        }),
    )?;
    // the areas keep the proposal (every column of the same name), but the audit columns
    let mut one = plan_map_get(store, pid, "new_area")?["map"].clone();
    let column_list: Vec<Value> = list_at(&one, "columnList").iter().map(|said| if text_at(said, "source") != "overriddencreatedon" { said.clone() } else { skip_created() }).collect();
    one["columnList"] = Value::Array(column_list);
    plan_map_set(store, pid, "new_area", &one)?;
    Ok(())
}

// ---------- the example check

/// The migration check plan of the example, showing each way a rule may be said (python's example_check_create),
/// saved as its second version, its versions named, and one execution of it, run
pub fn example_check_create(b: &ExampleBuild, mig_plan_id: &str, batch_size: i64) -> Result<(String, String)> {
    use dmt_check_tool::action::{plan_action_add, plan_action_inline, plan_action_set};
    use dmt_check_tool::plan::{plan_create, plan_save, plan_update, plan_version_alias_set};
    use dmt_check_tool::tables::{plan_choice_propose, plan_choice_set};
    let mut store = b.store()?;
    let plan = plan_create(
        &mut store,
        &b.name("Check"),
        "Whether the rows of Legacy are in Cloud, and the same: the tables the example migration plan migrates, by its own rules",
        mig_plan_id,
        None,
    )?;
    let pid = text_of(&plan["id"]);
    // small batches, so the tables of the example are checked in several
    let mut store = b.store()?;
    plan_update(&mut store, &pid, &json!({ "option": { "batchSize": batch_size } }))?;
    let action_of = |logical: &str| list_at(&plan, "actionList").iter().find(|one| one["tableBySide"]["source"]["logical"] == logical).map(|one| text_of(&one["id"])).unwrap_or_default();
    let mut store = b.store()?;
    plan_action_set(
        &mut store,
        &pid,
        &action_of("systemuser"),
        &json!({
            "kind": "row-compare", "source": { "param": "source", "table": "systemuser" }, "target": { "param": "target", "table": "systemuser" },
            "filter": { "op": "and", "itemList": [{ "column": "domainname", "op": "starts-with", "value": "CORP\\" }, { "op": "not", "itemList": [{ "column": "fullname", "op": "is-empty" }] }] },
            "identify": { "from": "inline", "by": "key", "columnList": [{ "source": "domainname", "target": "domainname", "stepList": [{ "op": "upn", "name": "UPN", "domainMap": { "CORP": "example.com" } }] }] },
            "column": { "from": "inline", "columnList": [
                { "source": "fullname", "target": "fullname", "compare": "pipeline", "stepList": [{ "op": "nfkc" }, { "op": "collapse-space" }], "targetStepList": [{ "op": "nfkc" }, { "op": "collapse-space" }],
                  "note": "the same name, whatever the width of its characters and its spaces" },
                { "source": "internalemailaddress", "target": "internalemailaddress", "compare": "pipeline", "stepList": [{ "op": "replace", "pattern": "@corp.local", "with": "@example.com", "name": "ドメインの置換" }] },
                { "source": "createdon", "compare": "ignore", "reason": "the users of Cloud were made there" },
            ] },
            "note": "the users exist in Cloud with ids of their own: found by their sign-in name",
        }),
    )?;
    let mut store = b.store()?;
    let mut proposed = plan_choice_propose(&store, &pid, &json!({ "param": "source", "choice": "new_contactmethod" }), &json!({ "param": "target", "choice": "new_preferredcontact" }))?;
    proposed["name"] = json!("連絡方法");
    proposed["optionList"] = json!([{ "source": 1, "target": 10 }, { "source": 2, "target": 20 }, { "source": 3, "target": 30 }]);
    plan_choice_set(&mut store, &pid, &proposed, "contact-method")?;
    let mut store = b.store()?;
    let member_id = action_of("new_memberbasic");
    let mut member = plan_action_inline(&mut store, &pid, &member_id)?["action"].clone();
    if let Some(list) = member.get_mut("column").and_then(|one| one.get_mut("columnList")).and_then(Value::as_array_mut) {
        for rule in list.iter_mut() {
            if rule.get("source").and_then(Value::as_str) == Some("new_contactmethod") {
                rule["choice"] = json!({ "by": "map", "map": { "from": "plan", "key": "contact-method" } });
            }
        }
    }
    let mut store = b.store()?;
    plan_action_set(&mut store, &pid, &member_id, &member)?;
    let mut store = b.store()?;
    plan_action_add(&mut store, &pid, &json!({ "action": { "kind": "row-count", "source": { "param": "source", "table": "new_property" }, "target": { "param": "target", "table": "new_estate" } } }))?;
    // version 1 is the plan as made from the migration plan; what was changed since is version 2, run
    let mut store = b.store()?;
    plan_save(&mut store, &pid, true, "the users found by their sign-in name, the members through the mapping of the contact method, the properties counted")?;
    // its two versions named for people, as a tag names a commit
    let mut store = b.store()?;
    plan_version_alias_set(&mut store, &pid, "v1", "as derived")?;
    let mut store = b.store()?;
    plan_version_alias_set(&mut store, &pid, "v2", "reviewed")?;
    let execution = dmt_check_tool::exec::exec_create(&b.project()?, &pid, &b.name("Check execution"))?;
    let eid = text_of(&execution["id"]);
    dmt_check_tool::exec::CheckExec::open(b.store()?, &eid)?.run(None)?;
    Ok((pid, eid))
}

/// what the example check plan says of itself after its first run (version 3, two lines), then with an empty line between
/// them (version 4)
const CHECK_DESCRIPTION_AFTER: &str =
    "Whether the rows of Legacy are in Cloud, and the same: the tables the example migration plan migrates, by its own rules.\nThe properties without a name are left to the migration; the rooms are counted.";

/// the actions of a check plan as plan_get answers them, by the logical name of the table of their source (a row count
/// by it and `#count`)
pub fn check_action_by(plan: &Value) -> Map<String, Value> {
    list_at(plan, "actionList")
        .iter()
        .map(|one| {
            let count = if text_at(one, "kind") == "row-count" { "#count" } else { "" };
            (format!("{}{count}", text_of(&one["tableBySide"]["source"]["logical"])), one["id"].clone())
        })
        .collect()
}

/// the id of an action of check_action_by
pub fn check_action_of(action_by: &Map<String, Value>, key: &str) -> String {
    action_by.get(key).map(text_of).unwrap_or_default()
}

/// the note of an action one space wider after its first colon: a change of spacing alone
pub fn check_note_spaced(b: &ExampleBuild, pid: &str, aid: &str) -> Result<()> {
    use dmt_check_tool::action::{plan_action_get, plan_action_set};
    let mut action = plan_action_get(&b.store()?, pid, aid)?["action"].clone();
    action["note"] = json!(text_at(&action, "note").replacen(": ", ":  ", 1));
    plan_action_set(&mut b.store()?, pid, aid, &action)?;
    Ok(())
}

/// What a person changed in the example check plan after its first run (python's example_check_revise): version 3,
/// "after the first run" (rules changed, a filter added, an action taken out, one added, one moved, the description
/// changed), and version 4, the latest, a change of spacing alone. Version 2, which the execution was made from,
/// stays as it was
pub fn example_check_revise(b: &ExampleBuild, pid: &str) -> Result<()> {
    use dmt_check_tool::action::{plan_action_add, plan_action_get, plan_action_remove, plan_action_set};
    use dmt_check_tool::plan::{plan_get, plan_save, plan_update, plan_version_alias_set};
    let action_by = check_action_by(&plan_get(&b.store()?, pid, "")?);
    let member_id = check_action_of(&action_by, "new_memberbasic");
    let mut member = plan_action_get(&b.store()?, pid, &member_id)?["action"].clone();
    if let Some(list) = member.get_mut("column").and_then(|one| one.get_mut("columnList")).and_then(Value::as_array_mut) {
        for rule in list.iter_mut() {
            match rule.get("source").and_then(Value::as_str) {
                Some("new_phonearea") => {
                    *rule = json!({ "source": "new_phonearea", "compare": "ignore", "reason": "the second phone is changed by the members themselves in Cloud" });
                }
                Some("new_phone") => {
                    rule["targetStepList"] = json!([{ "op": "digits", "name": "ハイフンを除く" }]);
                }
                _ => {}
            }
        }
    }
    plan_action_set(&mut b.store()?, pid, &member_id, &member)?;
    let estate_id = check_action_of(&action_by, "new_property");
    let mut estate = plan_action_get(&b.store()?, pid, &estate_id)?["action"].clone();
    estate["filter"] = json!({ "op": "and", "itemList": [{ "column": "new_name", "op": "is-not-empty" }] });
    estate["note"] = json!("a property without a name is refused by Cloud: the migration says so");
    plan_action_set(&mut b.store()?, pid, &estate_id, &estate)?;
    plan_action_remove(&mut b.store()?, pid, &check_action_of(&action_by, "new_property#count"))?;
    plan_action_add(&mut b.store()?, pid, &json!({ "action": { "kind": "row-count", "source": { "param": "source", "table": "new_unit" }, "target": { "param": "target", "table": "new_room" } } }))?;
    plan_update(&mut b.store()?, pid, &json!({ "description": CHECK_DESCRIPTION_AFTER, "actionIdList": [member_id] }))?;
    plan_save(
        &mut b.store()?,
        pid,
        true,
        "after the first run: the second phone of the members no longer compared, their phone without hyphens on both sides, the properties without a name left out, the rooms counted instead of the properties, the members first",
    )?;
    plan_version_alias_set(&mut b.store()?, pid, "v3", "after the first run")?;
    check_note_spaced(b, pid, &check_action_of(&action_by, "systemuser"))?;
    plan_update(&mut b.store()?, pid, &json!({ "description": CHECK_DESCRIPTION_AFTER.replacen('\n', "\n\n", 1) }))?;
    plan_save(&mut b.store()?, pid, true, "spacing alone")?;
    Ok(())
}

// ---------- diagrams

fn diagram_record() -> Value {
    let note = |id: &str, x: i64, y: i64, width: i64, title: &str, text: &str, tone: &str, handle: Value| {
        json!({ "id": id, "renderer": { "type": "card-note" }, "position": { "x": x, "y": y }, "size": { "width": width, "height": "auto" },
                "data": { "title": title, "text": text, "tone": tone }, "handles": handle })
    };
    let out = json!({ "id": "out", "direction": "out", "anchor": { "side": "right" } });
    let into = json!({ "id": "in", "direction": "in", "anchor": { "side": "left" } });
    let link = |id: &str, source: &str, target: &str| json!({ "id": id, "source": { "nodeId": source, "handleId": "out" }, "target": { "nodeId": target, "handleId": "in" } });
    json!({
        "defaults": { "connection": { "renderer": { "type": "smoothstep" }, "markerEnd": "arrowClosed" } },
        "nodes": [
            note("read", 0, 120, 200, "Read a page", "records of one range of ids, from the source", "blue", json!([out])),
            note("convert", 280, 120, 200, "Convert", "each column by its table map: steps, option set maps, lookups", "violet", json!([into, out])),
            note("ask", 560, 120, 220, "The same id in the target?", "asked for the whole page at once", "amber", json!([into, out])),
            note("created", 880, 0, 200, "created", "none there: created with the id of the source", "green", json!([into])),
            note("same", 880, 130, 200, "same", "there, every column equal: nothing done", "slate", json!([into])),
            note("conflict", 880, 260, 200, "conflict", "there, a column differs: logged, never overwritten", "red", json!([into])),
        ],
        "connections": [
            link("read-convert", "read", "convert"), link("convert-ask", "convert", "ask"), link("ask-created", "ask", "created"), link("ask-same", "ask", "same"), link("ask-conflict", "ask", "conflict"),
        ],
    })
}

const EXPLAIN_DOC: &str = r#"---
title: How the example migrates
---

The diagrams of this document are imported by the workspace as diagrams (doc/dmt_core_diagram.md):
the workspace names this doc page as a source, and each block below as one diagram of it.

<!--renderComp=CardDiagramSwitch,height=420,title=Tables and what they become-->
```yaml
version: 1
sceneList:
  - path: /tables
    label: Tables and what they become
    diagram:
      defaults:
        connection: { renderer: { type: smoothstep }, markerEnd: arrowClosed }
      nodes:
        - { id: member, renderer: { type: card-note }, position: { x: 0, y: 0 }, size: { width: 200, height: auto }, data: { title: 会員基本情報, text: new_memberbasic, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
        - { id: property, renderer: { type: card-note }, position: { x: 0, y: 130 }, size: { width: 200, height: auto }, data: { title: 物件基本, text: new_property, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
        - { id: member2, renderer: { type: card-note }, position: { x: 320, y: 0 }, size: { width: 200, height: auto }, data: { title: 会員情報, text: new_member, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
        - { id: estate, renderer: { type: card-note }, position: { x: 320, y: 130 }, size: { width: 200, height: auto }, data: { title: 物件基本, text: new_estate, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
      connections:
        - { id: m, source: { nodeId: member, handleId: out }, target: { nodeId: member2, handleId: in } }
        - { id: p, source: { nodeId: property, handleId: out }, target: { nodeId: estate, handleId: in } }
```

<!--renderComp=CardDiagram,height=320,title=Users found by key-->
```yaml
defaults:
  connection: { renderer: { type: smoothstep }, markerEnd: arrowClosed }
nodes:
  - { id: legacy, renderer: { type: card-note }, position: { x: 0, y: 0 }, size: { width: 220, height: auto }, data: { title: 'CORP\taro.yamada', text: the sign-in name in Legacy, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
  - { id: upn, renderer: { type: card-note }, position: { x: 300, y: 0 }, size: { width: 200, height: auto }, data: { title: upn, text: 'DOMAIN\user → user@domain', tone: violet }, handles: [{ id: in, direction: in, anchor: { side: left } }, { id: out, direction: out, anchor: { side: right } }] }
  - { id: cloud, renderer: { type: card-note }, position: { x: 580, y: 0 }, size: { width: 220, height: auto }, data: { title: taro.yamada@example.com, text: found in Cloud, its id taken, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
connections:
  - { id: a, source: { nodeId: legacy, handleId: out }, target: { nodeId: upn, handleId: in } }
  - { id: b, source: { nodeId: upn, handleId: out }, target: { nodeId: cloud, handleId: in } }
```
"#;

/// the connections to the two databases of an instance (local, or the mock Web API) and its databases: { side: id }.
/// what: the description of a database, followed by "from" or "to"
pub fn database_make(b: &mut ExampleBuild, what: &str) -> Result<Map<String, Value>> {
    let via = if b.is_webapi { "mock Web API" } else { "local" };
    let mut database = Map::new();
    for (side, label) in [("source", "Legacy"), ("target", "Cloud")] {
        let more = if b.is_webapi && side == "target" { json!({ "option": { "bypassPlugin": true } }) } else { json!({}) };
        let connection = b.connection(side, &b.name(&format!("{label} ({via})")), more.as_object().unwrap_or(&Map::new()))?;
        let description = format!("{what} {}", if side == "source" { "from" } else { "to" });
        database.insert(side.into(), json!(b.database(&b.name(label), &description, &[connection])?));
    }
    Ok(database)
}

/// the pool of four accounts of the target of an instance
pub fn pool_make(b: &mut ExampleBuild, database_target: &str, description: &str) -> Result<Value> {
    let name = b.name("accounts");
    let mut connection_list = Vec::new();
    for index in 1..=4 {
        let label = b.name(&format!("account {index}"));
        connection_list.push(b.connection("target", &label, &Map::new())?);
    }
    let mut data = Map::new();
    data.insert("name".into(), json!(name));
    data.insert("database".into(), json!(database_target));
    data.insert("description".into(), json!(description));
    data.insert("connectionList".into(), json!(connection_list));
    b.store()?.pool_create(&data)
}

/// an instance of the small example: every resource in its data folder, its files in example/{instance}/
pub fn build(b: &mut ExampleBuild) -> Result<()> {
    let (legacy, cloud) = seed_rows(10, 7, 8, &[3], &[5]);
    b.local_database("source", &example_schema_read("legacy"), &legacy)?;
    b.local_database("target", &example_schema_read("cloud"), &cloud)?;
    let said = format!("{} ({} rows), {} ({} rows)", b.rel(&["local-db", "source"]), row_count_of(&legacy), b.rel(&["local-db", "target"]), row_count_of(&cloud));
    b.step("databases", &said);
    let database = database_make(b, "A local database of example rows: what the example migrates")?;
    let said = format!("to each database one of its API system ({}){}", if b.is_webapi { "webapi" } else { "local" }, if b.is_webapi { ": serve them with dmt local serve" } else { "" });
    b.step("connections", &said);
    let target = text_of(&database["target"]);
    let pool = pool_make(b, &target, "Four connections to the example target, as four accounts would be: bound to an execution, they work side by side")?;
    let said = format!("{}: {} connections to the target", text_of(&pool["id"]), list_at(&pool, "connectionList").len());
    b.step("pool", &said);
    b.out.insert("database".into(), Value::Object(database.clone()));
    b.out.insert("pool".into(), pool["id"].clone());
    if b.is_webapi {
        let (source_port, target_port) = b.port()?;
        let said = format!(
            "serve the two databases (dmt local serve {} --port {source_port}, and the target on {target_port}), scan them, then make a migration plan of them",
            &b.rel(&["local-db", "source"])[2..]
        );
        b.step("next", &said);
        return Ok(());
    }
    for (side, label) in [("source", "Legacy"), ("target", "Cloud")] {
        let mut store = b.store()?;
        let known = dmt_migration::reading::Known::open(&store, &text_of(&database[side]))?;
        let scanned = known.scan_run(&mut store, "scan-all", None)?;
        let mut store = b.store()?;
        known.scan_run(&mut store, "scan-choice-list", Some(&json!({ "scope": "all", "columns": true })))?;
        let said = format!("{label}: {} tables read (Scan: every table), option sets with their columns", text_of(&scanned["count"]));
        b.step("scan", &said);
    }
    let mut store = b.store()?;
    let source = text_of(&database["source"]);
    let canvas = dmt_migration::reading::Known::open(&store, &source)?.canvas_create(
        &mut store,
        &b.name("canvas"),
        "The member and property tables of the example source, and what they look up.",
        &["new_memberbasic".to_string(), "new_property".to_string()],
    )?;
    let said = format!("{}: new_memberbasic, new_property", text_of(&canvas["id"]));
    b.step("canvas", &said);
    let source_table: Vec<Value> = list_at(&example_schema_read("legacy"), "tableList").iter().map(|one| one["logical"].clone()).collect();
    let mut store = b.store()?;
    let made = dmt_migration::plan::plan_create(
        &mut store,
        &source,
        &target,
        &b.name("migration"),
        "Legacy into Cloud: members, properties, rooms, areas, the users found by name",
        Some(&Value::Array(source_table.clone())),
        None,
        true,
    )?;
    let pid = text_of(&made["id"]);
    example_plan_decide(&mut b.store()?, &pid)?;
    dmt_migration::plan::plan_update(
        &mut b.store()?,
        &pid,
        &json!({
            "option": { "rangeCount": 4, "pageSize": 5, "maxConcurrency": 6 },
            "manualList": [{ "id": "plugins-off", "label": "Switch off the plugins of the target", "place": "before", "text": "Or bind accounts whose connections bypass them (bypassPlugin). Say it is done to go on." }],
        }),
    )?;
    // version 1 is the plan as made (its maps proposed from the names); what a person decided is version 2
    dmt_migration::plan::plan_save(&mut b.store()?, &pid, true, "the users found by their sign-in name, the masters by code, option sets mapped, a step done by hand")?;
    let plan = dmt_migration::plan::plan_get(&b.store()?, &pid, "")?;
    let is_runnable = plan.get("isRunnable") == Some(&Value::Bool(true));
    let said = format!(
        "{pid}: {} tables of Legacy mapped into Cloud; {} actions in {} groups, runnable: {}",
        source_table.len(),
        list_at(&plan["compiled"], "actionList").len(),
        list_at(&plan["compiled"], "groupList").len(),
        if is_runnable { "True" } else { "False" }
    );
    b.step("plan", &said);
    if is_runnable {
        let execution = dmt_migration::exec::exec_create(&mut b.store()?, &pid, &b.name("execution"), Some(&json!({ "target": { "pool": pool["id"] } })), None)?;
        b.out.insert("exec".into(), execution["id"].clone());
        let said = format!("{}: version 2 of the plan frozen; the target worked through the pool", text_of(&execution["id"]));
        b.step("execution", &said);
    }
    let attach = json!([format!("/mig-plan/{pid}")]);
    let held = dmt_migration::diagram::diagram_create(
        &mut b.store()?,
        &b.name("How a record is migrated"),
        "card-diagram",
        Some(&diagram_record()),
        Some(&attach),
        "Every record: read, converted, asked for in the target, then created, passed over or logged as a conflict",
        None,
    )?;
    dmt_core::fileio::text_write_atomic(&b.dir(&["doc", "explain.md"]), EXPLAIN_DOC)?;
    let source_doc = dmt_migration::diagram::source_create(&mut b.store()?, &b.rel(&["doc"]), &b.name("documents"))?;
    let sid = text_of(&source_doc["id"]);
    let offered = dmt_migration::diagram::source_scan(&b.store()?, &sid)?;
    let locator_list: Vec<Value> = list_at(&offered, "candidateList").iter().filter(|one| one["locator"].get("document").and_then(Value::as_str) == Some("explain.md")).map(|one| one["locator"].clone()).collect();
    let imported = dmt_migration::diagram::diagram_import(&mut b.store()?, &sid, &locator_list, Some(&attach))?;
    let said = format!("{} (held), {} imported from {}", text_of(&held["id"]), imported.len(), b.rel(&["doc", "explain.md"]));
    b.step("diagrams", &said);
    b.out.insert("plan".into(), json!(pid));
    let (check_plan, check_exec) = example_check_create(b, &pid, 10)?;
    example_check_revise(b, &check_plan)?;
    b.out.insert("checkPlan".into(), json!(check_plan));
    b.out.insert("checkExec".into(), json!(check_exec));
    let said = format!("{check_plan}: the tables of the migration plan looked for in Cloud, in 4 versions; its execution {check_exec} run from version 2 (before the migration, most rows are missing)");
    b.step("check", &said);
    let exec = b.out.get("exec").map(text_of).unwrap_or_else(|| "None".into());
    let said = format!("dmt --project {} mig-exec run {exec}", b.root.display());
    b.step("next", &said);
    Ok(())
}
