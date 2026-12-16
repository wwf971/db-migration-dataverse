//! The example check plan of the demonstration, written as Migration check input writes one: a pack
//! (`dmt.check-input-pack/1`) holding a versioned plan of five actions, and the connections of its two
//! simulated databases (doc/chk_impl_exec_tool_demo.md#the-example-plan). The plan is the same every
//! time (its ids, its times, its words): its hash too, so a demonstration stopped is gone on with as
//! any run is. Only the connections change, with the port the simulated Web API was given.
//!
//! ```text
//! 1 取引先の件数              件数比較  account → account
//! 2 取引先                    データ比較 account → account          by id: a name, a number, a telephone
//!                                                                    through 全角→半角, a rank by its label, sales
//! 3 取引先担当者              データ比較 contact → contact          by id: mail addresses in lower case, a
//!                                                                    telephone of 13 characters at most, the company
//! 4 賃貸契約 → 契約           データ比較 new_lease → new_contract   by the contract number
//! 5 取引先担当者の件数        件数比較  contact → contact
//! ```
use serde_json::{Value, json};
use std::io::{Cursor, Write};

use super::data::{Database, Table, world};
use crate::error::{Result, external};
use crate::output::{TOOL_VERSION, yaml_text};

pub const PLAN_ID: &str = "demo-check-plan";
pub const PLAN_NAME: &str = "デモ用の移行検証計画";
/// the keys of the two connections the pack carries
pub const CONNECTION_LEGACY: &str = "demo-legacy";
pub const CONNECTION_CLOUD: &str = "demo-cloud";
const FORMAT: &str = "dmt.check-input/1";
const TIME: &str = "2026-12-11T09:00:00.000+09:00";

fn table_said(table: &Table) -> Value {
    let column_list: Vec<Value> = table
        .column_list
        .iter()
        .map(|column| {
            let mut one = json!({ "logical": column.logical, "name": column.name, "type": column.kind });
            if let Some(choice) = column.choice {
                one["choice"] = json!(choice);
            }
            if let Some(refers) = column.refers {
                one["targetList"] = json!([refers]);
            }
            one
        })
        .collect();
    json!({ "logical": table.logical, "name": table.name, "entitySet": table.entity_set, "primaryId": table.primary_id, "primaryName": table.primary_name, "columnList": column_list })
}

/// a side of an action: its table, the option sets its columns use, where it was copied from
fn side(database: &Database, logical: &str) -> Value {
    let table = database.table(logical);
    let mut out = json!({ "table": table_said(table) });
    let choice_list: Vec<Value> = table
        .column_list
        .iter()
        .filter_map(|column| column.choice.and_then(|name| database.choice(name)))
        .map(|choice| json!({ "name": choice.name, "displayName": choice.display, "isGlobal": false, "optionList": choice.option_list.iter().map(|(value, label)| json!({ "value": value, "label": label })).collect::<Vec<_>>() }))
        .collect();
    if !choice_list.is_empty() {
        out["choiceList"] = json!(choice_list);
    }
    out["from"] = json!({ "kind": "database", "databaseName": database.name, "time": TIME });
    out
}

fn same(source: &str, target: &str) -> Value {
    json!({ "source": source, "target": target, "compare": "same" })
}

/// the actions of the plan, in the order they run
fn action_list() -> Vec<Value> {
    let world = world();
    let (legacy, cloud) = (&world.legacy, &world.cloud);
    vec![
        json!({
            "id": "demo-account-count", "name": "取引先の件数", "description": "移行元と移行先で、取引先の件数が同じか。",
            "check": "row-count", "source": side(legacy, "account"), "target": side(cloud, "account"),
        }),
        json!({
            "id": "demo-account", "name": "取引先", "description": "取引先の各行が、同じ ID の行として移行先にあり、同じ内容か。",
            "check": "row-compare", "source": side(legacy, "account"), "target": side(cloud, "account"),
            "identify": { "by": "guid" },
            "columnList": [
                same("name", "name"),
                same("accountnumber", "accountnumber"),
                { "source": "telephone1", "target": "telephone1", "compare": "pipeline", "stepList": [{ "op": "half-width" }], "note": "移行元には全角で入力された番号がある" },
                { "source": "new_rank", "target": "new_rank", "compare": "choice", "choice": { "by": "label" }, "note": "移行先の選択肢は値を振り直したため、ラベルで比べる" },
                same("revenue", "revenue"),
                { "source": "createdon", "target": "createdon", "compare": "ignore", "reason": "移行時に設定し直されるため" },
            ],
        }),
        json!({
            "id": "demo-contact", "name": "取引先担当者", "description": "取引先担当者の各行が、同じ ID の行として移行先にあり、同じ内容か。",
            "check": "row-compare", "source": side(legacy, "contact"), "target": side(cloud, "contact"),
            "identify": { "by": "guid" },
            "columnList": [
                same("lastname", "lastname"),
                same("firstname", "firstname"),
                { "source": "emailaddress1", "target": "emailaddress1", "compare": "pipeline", "stepList": [{ "op": "lower" }], "targetStepList": [{ "op": "lower" }] },
                { "source": "telephone1", "target": "telephone1", "compare": "pipeline", "stepList": [{ "op": "half-width" }, { "op": "check-length", "max": 13 }], "note": "移行先の列は 13 文字まで" },
                { "source": "parentcustomerid", "target": "parentcustomerid", "compare": "lookup", "lookup": { "by": "id" } },
                same("birthdate", "birthdate"),
            ],
        }),
        json!({
            "id": "demo-lease", "name": "賃貸契約 → 契約", "description": "移行先では ID が振り直されたため、契約番号で対応する行を探す。",
            "check": "row-compare", "source": side(legacy, "new_lease"), "target": side(cloud, "new_contract"),
            "identify": { "by": "key", "columnList": [{ "source": "new_name", "target": "new_contractnumber" }] },
            "columnList": [
                { "source": "new_accountid", "target": "new_accountid", "compare": "lookup", "lookup": { "by": "id" } },
                same("new_rent", "new_monthlyrent"),
                same("new_startdate", "new_startdate"),
            ],
        }),
        json!({
            "id": "demo-contact-count", "name": "取引先担当者の件数", "description": "移行元と移行先で、取引先担当者の件数が同じか。",
            "check": "row-count", "source": side(legacy, "contact"), "target": side(cloud, "contact"),
        }),
    ]
}

/// the plan, kept in versions as Migration check input keeps one: one version, kept as it is
pub fn plan_resource() -> Value {
    let description = "デモ用の例です。このツールの中の模擬データベースに対して実行し、実際のデータベースには接続しません。A demonstration: run against databases simulated inside the tool, never a real one.";
    json!({
        "format": FORMAT, "kind": "versioned-plan", "id": PLAN_ID, "name": PLAN_NAME, "description": description,
        "timeCreated": TIME, "timeUpdated": TIME,
        "versionList": [{
            "time": TIME, "alias": "デモ", "isLocked": true,
            "plan": {
                "name": PLAN_NAME, "description": description,
                "source": { "name": "Legacy" }, "target": { "name": "Cloud" },
                "option": { "batchSize": 200, "pageSize": 200, "maxConcurrency": 4, "retryMax": 3 },
                "actionList": action_list(),
            },
        }],
    })
}

/// a connection file of a simulated database (dmt.resource/1): no secret, since it asks for none.
/// A request is asked once (retryMax 1): a page the database fails fails its batch, which is tried again
fn connection_resource(key: &str, database: &Database, url: &str) -> Value {
    let data = json!({ "name": database.name, "method": "webapi", "url": url, "auth": { "kind": "none" }, "option": { "retryMax": 1, "timeoutSec": 30 } });
    json!({
        "format": "dmt.resource/1", "kind": "connection", "name": database.name, "key": key, "toolList": ["check"],
        "itemList": [{ "part": "", "kind": "connection", "name": database.name, "lang": "yaml", "data": data }],
    })
}

/// the connection file of a simulated database as the other tools export one, its url on the port given
/// (the demonstration of a config folder adds them by their files: the plan file there carries none)
pub fn connection_text(key: &str, port: u16) -> Result<String> {
    let world = world();
    let (database, path) = if key == CONNECTION_LEGACY { (&world.legacy, "legacy") } else { (&world.cloud, "cloud") };
    yaml_text(&connection_resource(key, database, &format!("http://127.0.0.1:{port}/{path}")))
}

/// the pack: the plan and the two connections, their urls on the port given
pub fn pack_bytes(port: u16) -> Result<Vec<u8>> {
    pack_bytes_of(Some(port))
}

/// the pack of the plan alone, carrying no connection (the sample of a config folder: there the
/// databases are the demonstration's whatever port it is given). The same bytes every time
pub fn plan_pack_bytes() -> Result<Vec<u8>> {
    pack_bytes_of(None)
}

fn pack_bytes_of(port: Option<u16>) -> Result<Vec<u8>> {
    let world = world();
    let plan = plan_resource();
    let plan_file = format!("versioned-plan/{PLAN_ID}.yaml");
    let mut entry_list = vec![json!({ "type": "input", "kind": "versioned-plan", "id": PLAN_ID, "name": PLAN_NAME, "file": plan_file })];
    let mut file_list = vec![(plan_file.clone(), plan)];
    if let Some(port) = port {
        for (key, database, path) in [(CONNECTION_LEGACY, &world.legacy, "legacy"), (CONNECTION_CLOUD, &world.cloud, "cloud")] {
            let file = format!("resource/connection/{key}.yaml");
            entry_list.push(json!({ "type": "resource", "kind": "connection", "id": key, "name": database.name, "file": file }));
            file_list.push((file, connection_resource(key, database, &format!("http://127.0.0.1:{port}/{path}"))));
        }
    }
    let manifest = json!({
        "format": "dmt.check-input-pack/1", "name": PLAN_NAME, "description": "Migration check execution tool: the demonstration",
        "written": { "time": TIME, "by": "Migration check execution tool (demonstration)", "version": TOOL_VERSION },
        "resourceList": [{ "kind": "versioned-plan", "id": PLAN_ID, "name": PLAN_NAME, "file": plan_file }],
        "entryList": entry_list,
    });
    let mut writer = zip::ZipWriter::new(Cursor::new(Vec::new()));
    let time = zip::DateTime::from_date_and_time(2026, 12, 11, 9, 0, 0).map_err(|_| external("the time of the pack"))?;
    let option = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated).last_modified_time(time);
    file_list.insert(0, ("pack.yaml".to_string(), manifest));
    for (name, value) in &file_list {
        writer.start_file(name.as_str(), option).map_err(|error| external(format!("the pack could not be written: {error}")))?;
        writer.write_all(yaml_text(value)?.as_bytes()).map_err(|error| external(format!("the pack could not be written: {error}")))?;
    }
    let cursor = writer.finish().map_err(|error| external(format!("the pack could not be written: {error}")))?;
    Ok(cursor.into_inner())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::compile::plan_compile;
    use crate::plan::{plan_file_of_bytes, plan_hash, plan_run_build};

    #[test]
    fn the_pack_is_read_as_a_pack_of_migration_check_input() {
        let file = plan_file_of_bytes("/demo/demo.zip", "demo.zip", pack_bytes(45999).unwrap()).unwrap();
        assert!(file.refused_list.is_empty(), "{:?}", file.refused_list);
        assert!(file.note_list.is_empty(), "{:?}", file.note_list);
        assert_eq!(file.connection_list.len(), 2);
        let (plan_run, note_list) = plan_run_build(&file, "versioned-plan", PLAN_ID, None).unwrap();
        assert!(note_list.is_empty(), "{note_list:?}");
        let compiled = plan_compile(&plan_run);
        assert_eq!(compiled.error_count(), 0, "{:?}", compiled.problem_list);
        assert!(compiled.left_out_list.is_empty(), "{:?}", compiled.left_out_list);
        assert_eq!(compiled.action_list.len(), 5);
        // the plan does not depend on the port: a demonstration goes on with its folder
        let other = plan_file_of_bytes("/demo/demo.zip", "demo.zip", pack_bytes(46000).unwrap()).unwrap();
        assert_eq!(plan_hash(&plan_run), plan_hash(&plan_run_build(&other, "versioned-plan", PLAN_ID, None).unwrap().0));
        // nor on the connections: the pack of the plan alone (a config folder's) holds the same plan, the same bytes every time
        let alone = plan_file_of_bytes("/demo/demo.zip", "demo.zip", plan_pack_bytes().unwrap()).unwrap();
        assert!(alone.connection_list.is_empty() && alone.refused_list.is_empty(), "{:?}", alone.refused_list);
        assert_eq!(plan_hash(&plan_run), plan_hash(&plan_run_build(&alone, "versioned-plan", PLAN_ID, None).unwrap().0));
        assert_eq!(plan_pack_bytes().unwrap(), plan_pack_bytes().unwrap());
    }
}
