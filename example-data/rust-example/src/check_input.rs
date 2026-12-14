//! The example of Migration check input (`example-data/python/dmt_example/check_input.py`, doc/dmt_impl_example.md#in-the-input-workspace):
//! what an instance of an example added to the input workspace writes there beside its databases, a versioned
//! migration check plan in three versions, so a comparison of any two shows each way two versions differ.
//!
//! ```text
//! version 1   alias "first draft", kept: a row count of the first pair of tables, a row comparison of the second
//! version 2   alias "after review", kept: a column compared through steps, a note one space wider, the rows of the
//!             count narrowed, a third pair compared
//! version 3   the latest, being written: the comparison made again under another id, the third moved first, an empty
//!             line in the description
//! ```

use serde_json::{Value, json};

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check_input::store::InputStore;
use dmt_check_input::version::action_new;

use crate::instance::ExampleBuild;

const PLAN_DESCRIPTION: &str = "What the migration of the example should have made in Cloud: rows counted, rows compared column by column.";
const NOTE_COMPARE: &str = "Compared once the migration is done";

/// the pairs of tables (source, target logical names) the migration plan of the instance maps, in its order
fn table_pair_list(b: &ExampleBuild, mig_plan_id: &str) -> Result<Vec<(String, String)>> {
    let store = b.store()?;
    let plan = dmt_migration::plan::plan_open(&store, mig_plan_id, "")?;
    let logical_of = |table_id: &str| -> String {
        list_at(&plan.data, "tableList")
            .iter()
            .find(|one| text_at(one, "id") == table_id)
            .and_then(|one| list_at(one, "versionList").last().cloned())
            .map(|version| text_at(&version["definition"], "logical").to_string())
            .unwrap_or_default()
    };
    let mut out: Vec<(String, String)> = Vec::new();
    for one in list_at(&plan.data, "tableMapList") {
        let source = logical_of(text_at(&one["source"], "table"));
        let target = logical_of(text_at(&one["target"], "table"));
        if !source.is_empty() && !target.is_empty() && !out.contains(&(source.clone(), target.clone())) {
            out.push((source, target));
        }
    }
    Ok(out)
}

fn side_of(b: &ExampleBuild, database: &str, logical: &str) -> Option<Value> {
    let store = b.store().ok()?;
    dmt_check_input::table::side_take(&store, database, logical, false).ok().map(|one| one["side"].clone())
}

fn rule_list_of(source: &Value, target: &Value) -> Result<Vec<Value>> {
    Ok(list_at(&dmt_check_input::table::rule_propose(&source["table"], &target["table"], None)?, "ruleList").to_vec())
}

fn column_count(side: &Value) -> usize {
    list_at(&side["table"], "columnList").len()
}

/// the place of the first rule comparing a column as the same value (of a text column, string_only)
fn first_compared(rule_list: &[Value], string_only: bool, source: &Value) -> Option<usize> {
    let type_of = |logical: &str| list_at(&source["table"], "columnList").iter().find(|one| text_at(one, "logical") == logical).map(|one| text_at(one, "type").to_string()).unwrap_or_default();
    rule_list.iter().position(|rule| {
        text_at(rule, "compare") == "same" && !text_at(rule, "source").is_empty() && (!string_only || ["String", "Memo"].contains(&type_of(text_at(rule, "source")).as_str()))
    })
}

fn action_of(plan: &Value, aid: &str) -> Value {
    list_at(plan, "actionList").iter().find(|one| text_at(one, "id") == aid).cloned().unwrap_or(Value::Null)
}

/// the versioned plan of an instance added to the input workspace. Needs the migration plan of the instance and its
/// databases as read: an instance not read yet gets none, said in its steps
pub fn input_example_build(b: &mut ExampleBuild) -> Result<()> {
    let database = b.out.get("database").cloned().unwrap_or_else(|| json!({}));
    let (source_db, target_db) = (text_at(&database, "source").to_string(), text_at(&database, "target").to_string());
    if !truthy(b.out.get("plan")) || source_db.is_empty() || target_db.is_empty() {
        b.step("input", "no versioned check plan: the databases of the instance are not read yet");
        return Ok(());
    }
    let plan_id = text_of(&b.out["plan"]);
    let mut pair_list: Vec<(String, String, Value, Value)> = Vec::new();
    for (source, target) in table_pair_list(b, &plan_id)? {
        if let (Some(source_side), Some(target_side)) = (side_of(b, &source_db, &source), side_of(b, &target_db, &target)) {
            pair_list.push((source, target, source_side, target_side));
        }
    }
    if pair_list.len() < 3 {
        b.step("input", "no versioned check plan: the migration plan of the instance maps fewer than three pairs of tables found in its databases");
        return Ok(());
    }
    // the two tables of most columns compared (a table renamed in the target first), the one of fewest counted
    let width = |one: &(String, String, Value, Value)| (one.0 != one.1, column_count(&one.2));
    let mut ranked = pair_list.clone();
    ranked.sort_by(|one, two| width(two).cmp(&width(one)));
    let (compare_pair, third_pair) = (ranked[0].clone(), ranked[1].clone());
    // counted: the table of fewest columns that has a time of creation (so its rows can be narrowed by it)
    let has_created = |one: &(String, String, Value, Value)| list_at(&one.3["table"], "columnList").iter().any(|column| text_at(column, "logical") == "createdon");
    let count_key = |one: &(String, String, Value, Value)| (!has_created(one), column_count(&one.2));
    let mut count_pair = ranked[2].clone();
    for one in &ranked[3..] {
        if count_key(one) < count_key(&count_pair) {
            count_pair = one.clone();
        }
    }
    let name = b.name("migration check (versioned)");
    // version 1: a row count, and a row comparison its rules proposed from its columns
    let count_action = action_new(Some(&json!({ "name": format!("{}: rows counted", count_pair.0), "check": "row-count", "source": count_pair.2, "target": count_pair.3 })), &[])?;
    let rule_list = rule_list_of(&compare_pair.2, &compare_pair.3)?;
    let compare_action = action_new(
        Some(&json!({ "check": "row-compare", "source": compare_pair.2, "target": compare_pair.3, "identify": { "by": "guid" }, "columnList": rule_list, "note": NOTE_COMPARE })),
        &[],
    )?;
    let plan = json!({
        "name": name, "description": PLAN_DESCRIPTION, "source": { "name": "Legacy" }, "target": { "name": "Cloud" }, "option": { "batchSize": 100 },
        "actionList": [count_action, compare_action],
    });
    let mut store = InputStore::open(b.project()?)?;
    let made = store.versioned_create(&name, Some(&plan), Some(&b.folder), "")?;
    let pid = text_of(&made["id"]);
    let mut store = InputStore::open(b.project()?)?;
    store.versioned_keep(&pid, "The first actions: what is counted, what is compared", Some(&json!("first draft")))?;
    // version 2: reviewed. A text column compared through steps, the note one space wider, the count narrowed to rows
    // that have a creation time, a third pair compared
    let mut store = InputStore::open(b.project()?)?;
    let mut plan = store.versioned_latest(&pid)?;
    let (count_id, compare_id) = (text_of(&count_action["id"]), text_of(&compare_action["id"]));
    if let Some(list) = plan.get_mut("actionList").and_then(Value::as_array_mut) {
        for one in list.iter_mut() {
            if text_at(one, "id") == compare_id {
                let rule_list = list_at(one, "columnList").to_vec();
                if let Some(at) = first_compared(&rule_list, true, &compare_pair.2) {
                    let mut rule = rule_list[at].clone();
                    rule["compare"] = json!("pipeline");
                    rule["stepList"] = json!([{ "op": "trim" }, { "op": "collapse-space" }]);
                    rule["targetStepList"] = json!([{ "op": "trim" }]);
                    one["columnList"][at] = rule;
                }
                one["note"] = json!(NOTE_COMPARE.replace("once the", "once  the"));
            }
            if text_at(one, "id") == count_id && list_at(&one["target"]["table"], "columnList").iter().any(|column| text_at(column, "logical") == "createdon") {
                one["targetFilter"] = json!({ "op": "and", "itemList": [{ "column": "createdon", "op": "is-not-empty" }] });
            }
        }
    }
    let taken: Vec<String> = list_at(&plan, "actionList").iter().map(|one| text_of(&one["id"])).collect();
    let third_action = action_new(
        Some(&json!({ "check": "row-compare", "source": third_pair.2, "target": third_pair.3, "identify": { "by": "guid" }, "columnList": rule_list_of(&third_pair.2, &third_pair.3)? })),
        &taken,
    )?;
    if let Some(list) = plan.get_mut("actionList").and_then(Value::as_array_mut) {
        list.push(third_action.clone());
    }
    store.versioned_write_latest(&pid, &plan)?;
    let mut store = InputStore::open(b.project()?)?;
    store.versioned_keep(&pid, "After the review: a text compared without its spaces, the count narrowed, a third pair compared", Some(&json!("after review")))?;
    // version 3, being written: the comparison made again (another id, the same tables), the third run first, an empty
    // line in the description
    let mut store = InputStore::open(b.project()?)?;
    let mut plan = store.versioned_latest(&pid)?;
    let mut again = action_of(&plan, &compare_id);
    again["id"] = json!(dmt_core::ids::id_new());
    again["batchSize"] = json!(500);
    let rule_list = list_at(&again, "columnList").to_vec();
    if let Some(at) = first_compared(&rule_list, false, &compare_pair.2) {
        again["columnList"][at]["note"] = json!("checked again by hand");
    }
    plan["actionList"] = json!([action_of(&plan, &text_of(&third_action["id"])), action_of(&plan, &count_id), again]);
    plan["description"] = json!(PLAN_DESCRIPTION.replace(": rows counted", ":\n\nrows counted"));
    store.versioned_write_latest(&pid, &plan)?;
    b.out.insert("inputPlan".into(), json!(pid));
    let said = format!(
        "{pid}: a versioned check plan in 3 versions (\"first draft\", \"after review\", the latest being written), {} → {} compared, {} counted, {} → {} added",
        compare_pair.0, compare_pair.1, count_pair.0, third_pair.0, third_pair.1
    );
    b.step("input", &said);
    Ok(())
}
