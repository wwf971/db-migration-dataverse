//! An action of a check execution as its plan froze it (the spec: doc/chk_impl_action.md#the-spec, written by
//! the Migration check when the execution was made: check_plan.py plan_freeze), read as what
//! rust-common/check runs: its two tables, how a row finds its row, every column rule a pipeline, what is
//! read of each side. Nothing is resolved here: the spec says every name already.
//!
//! ```text
//! spec      { id, kind, name, source: { param, database, table: { logical, entitySet, primaryId, … } },
//!             target, filter, filterTypeByColumn, targetFilter, targetFilterTypeByColumn, rowSet?,
//!             identify: { by: guid | key | expression, columnList?, expression? }, columnList: [rule],
//!             readSource, readTarget, batchSize, leftOutList, noteList }
//! rule      { id, source, target, sourceName, targetName, compare, judge, stepList, targetStepList, kind,
//!             lookup?: { by: id | name | record, isNameChecked, match?, sourceTable?, targetTable?,
//!             sourceRead?, targetRead? }, match?, recordRead? (compared through steps: pipeline.rs), label, reason? }
//! ```

use serde_json::Value;
use std::collections::HashMap;

use dmt_base::value::{list_at, text_at, text_of, truthy};
use dmt_check::action::TableSet;
use dmt_check::compile::{ActionSpec, ColumnRule, ExprNode, Identify, IdentifyPair, LookupSpec, RecordSpec, TableDef};
use dmt_check::pipeline::{record_key, record_read_of};
use dmt_driver::ReadColumn;
use dmt_driver::webapi::TableRef;
use dmt_logic as logic;

pub const KIND_ROW_COMPARE: &str = "row-compare";
pub const KIND_ROW_COUNT: &str = "row-count";

fn read_list_of(list: &[Value]) -> Vec<ReadColumn> {
    list.iter()
        .map(|one| ReadColumn { logical: text_at(one, "logical").to_string(), is_lookup: truthy(one.get("isLookup")), is_name_wanted: truthy(one.get("isNameWanted")) })
        .collect()
}

fn pair_of(one: &Value) -> IdentifyPair {
    IdentifyPair {
        source: text_at(one, "source").to_string(),
        target: text_at(one, "target").to_string(),
        step_list: list_at(one, "stepList").to_vec(),
        is_source_lookup: truthy(one.get("isSourceLookup")),
        is_target_lookup: truthy(one.get("isTargetLookup")),
    }
}

/// the tree of an expression, its leaves places in the list of its pairs (in the order of its leaves)
fn expression_of(node: &Value, pair_list: &mut Vec<IdentifyPair>) -> ExprNode {
    if logic::is_empty(node) {
        return ExprNode::Nothing;
    }
    if !logic::is_group(node) {
        pair_list.push(pair_of(node));
        return ExprNode::Leaf(pair_list.len() - 1);
    }
    let mut item_list: Vec<ExprNode> = list_at(node, "itemList").iter().map(|item| expression_of(item, pair_list)).collect();
    match logic::op_of(node) {
        "and" => ExprNode::And(item_list),
        "or" => ExprNode::Or(item_list),
        _ => ExprNode::Not(Box::new(item_list.pop().unwrap_or(ExprNode::Nothing))),
    }
}

fn identify_of(identify: &Value) -> Identify {
    match text_at(identify, "by") {
        "key" => Identify::Key(list_at(identify, "columnList").iter().map(pair_of).collect()),
        "expression" => {
            let mut pair_list = Vec::new();
            let tree = expression_of(identify.get("expression").unwrap_or(&Value::Null), &mut pair_list);
            Identify::Expression { tree, pair_list }
        }
        _ => Identify::Guid,
    }
}

fn type_by_of(value: Option<&Value>) -> HashMap<String, String> {
    value.and_then(Value::as_object).map(|map| map.iter().map(|(key, value)| (key.clone(), text_of(value))).collect()).unwrap_or_default()
}

fn option_text(value: Option<&Value>) -> Option<String> {
    value.filter(|one| !one.is_null()).map(text_of).filter(|one| !one.is_empty())
}

fn rule_of(column: &Value) -> ColumnRule {
    let lookup = column.get("lookup").filter(|one| one.is_object()).map(|lookup| {
        let by = text_at(lookup, "by").to_string();
        let record = (by == "record").then(|| RecordSpec {
            match_tree: lookup.get("match").cloned().unwrap_or(Value::Null),
            match_text: text_at(lookup, "matchText").to_string(),
            source_table: TableDef::of_value(lookup.get("sourceTable").unwrap_or(&Value::Null)),
            target_table: TableDef::of_value(lookup.get("targetTable").unwrap_or(&Value::Null)),
            source_read: read_list_of(list_at(lookup, "sourceRead")),
            target_read: read_list_of(list_at(lookup, "targetRead")),
        });
        LookupSpec { by, is_name_checked: truthy(lookup.get("isNameChecked")), record }
    });
    ColumnRule {
        id: text_at(column, "id").to_string(),
        source: option_text(column.get("source")),
        target: option_text(column.get("target")),
        source_name: column.get("sourceName").filter(|one| !one.is_null()).map(text_of).unwrap_or_default(),
        target_name: column.get("targetName").filter(|one| !one.is_null()).map(text_of).unwrap_or_default(),
        compare: text_at(column, "compare").to_string(),
        is_judged: text_at(column, "judge") != "ignore",
        step_list: list_at(column, "stepList").to_vec(),
        target_step_list: list_at(column, "targetStepList").to_vec(),
        kind: text_at(column, "kind").to_string(),
        lookup,
        match_tree: column.get("match").cloned().unwrap_or(Value::Null),
        record_read: record_read_of(list_at(column, "recordRead")),
        label: text_at(column, "label").to_string(),
        reason: text_at(column, "reason").to_string(),
    }
}

/// a table of a side as its rows are asked
pub fn table_ref_of(table: &Value) -> TableRef {
    let logical = text_at(table, "logical").to_string();
    TableRef {
        entity_set: text_at(table, "entitySet").to_string(),
        primary_id: Some(text_at(table, "primaryId")).filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| format!("{logical}id")),
        logical,
    }
}

/// a spec as rust-common/check runs it (order: its place among the actions, from 1)
pub fn action_spec_of(spec: &Value, order: usize) -> ActionSpec {
    let side_table = |side: &str| spec.get(side).and_then(|one| one.get("table")).cloned().unwrap_or(Value::Null);
    let row_set = spec.get("rowSet").filter(|one| truthy(Some(one))).map(|one| list_at(one, "idList").iter().map(text_of).collect());
    ActionSpec {
        order,
        id: text_at(spec, "id").to_string(),
        name: text_at(spec, "name").to_string(),
        kind: text_at(spec, "kind").to_string(),
        hash: String::new(),
        source: TableDef::of_value(&side_table("source")),
        target: TableDef::of_value(&side_table("target")),
        row_set,
        filter: spec.get("filter").cloned().unwrap_or(Value::Null),
        filter_text: text_at(spec, "filterText").to_string(),
        filter_type_by: type_by_of(spec.get("filterTypeByColumn")),
        target_filter: spec.get("targetFilter").cloned().unwrap_or(Value::Null),
        target_filter_text: text_at(spec, "targetFilterText").to_string(),
        target_filter_type_by: type_by_of(spec.get("targetFilterTypeByColumn")),
        identify: identify_of(spec.get("identify").unwrap_or(&Value::Null)),
        identify_said: spec.get("identify").cloned().unwrap_or(Value::Null),
        column_list: list_at(spec, "columnList").iter().map(rule_of).collect(),
        read_source: read_list_of(list_at(spec, "readSource")),
        read_target: read_list_of(list_at(spec, "readTarget")),
        left_out_list: list_at(spec, "leftOutList").to_vec(),
        batch_size: spec.get("batchSize").and_then(Value::as_u64).filter(|one| *one > 0).unwrap_or(1000) as usize,
        note: String::new(),
    }
}

/// the tables of a spec as their rows are asked: its two, and those its lookups compared by their records
/// refer to (by the id of the rule and the side)
pub fn table_set_of(spec: &Value) -> TableSet {
    let side_table = |side: &str| table_ref_of(spec.get(side).and_then(|one| one.get("table")).unwrap_or(&Value::Null));
    let mut referred = HashMap::new();
    for column in list_at(spec, "columnList") {
        // the tables the steps of a column compared through them read records of
        for read in list_at(column, "recordRead") {
            let side = if text_at(read, "side") == "source" { "source" } else { "target" };
            referred.insert((record_key(text_at(column, "id"), text_at(read, "key")), side), table_ref_of(read.get("table").unwrap_or(&Value::Null)));
        }
        let Some(lookup) = column.get("lookup").filter(|lookup| text_at(lookup, "by") == "record") else { continue };
        for (side, key) in [("source", "sourceTable"), ("target", "targetTable")] {
            referred.insert((text_at(column, "id").to_string(), side), table_ref_of(lookup.get(key).unwrap_or(&Value::Null)));
        }
    }
    TableSet { source: side_table("source"), target: side_table("target"), referred }
}

/// whether the rows of an action are found through an index of the target, read when its table is about to
/// be checked (by key, by an expression), rather than by their ids
pub fn identify_reads_target(spec: &Value) -> bool {
    matches!(spec.get("identify").map(|identify| text_at(identify, "by")), Some("key" | "expression"))
}

/// the sides of an action a task of it reads, each a worker of its parameter to hire: a batch reads both
/// tables; cutting the batches reads the ids of the source, and the keys of the target when its rows are
/// found by key or by an expression
pub fn worker_need(spec: &Value, purpose: &str) -> Vec<&'static str> {
    if purpose == "batch" {
        return vec!["source", "target"];
    }
    if text_at(spec, "kind") != KIND_ROW_COMPARE {
        return Vec::new();
    }
    if identify_reads_target(spec) { vec!["source", "target"] } else { vec!["source"] }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_spec_frozen_is_read_as_rust_runs_it() {
        let spec = json!({
            "id": "a1", "kind": "row-compare", "name": "A → B",
            "source": { "param": "source", "table": { "logical": "new_a", "entitySet": "new_as", "primaryId": "new_aid" } },
            "target": { "param": "target", "table": { "logical": "new_b", "entitySet": "new_bs", "primaryId": "new_bid" } },
            "filter": null, "filterTypeByColumn": { "new_n": "Integer" },
            "identify": { "by": "expression", "expression": { "op": "or", "itemList": [
                { "source": "new_code", "target": "new_code", "stepList": [] },
                { "op": "not", "itemList": [{ "source": "new_name", "target": "new_title", "stepList": [{ "op": "trim" }], "isTargetLookup": false }] } ] } },
            "columnList": [
                { "id": "c0", "source": "new_x", "target": "new_x", "judge": "equal", "compare": "same", "stepList": [], "targetStepList": [], "kind": "String" },
                { "id": "c1", "source": "new_r", "target": "new_r", "judge": "equal", "compare": "lookup", "kind": "Lookup",
                  "lookup": { "by": "record", "match": { "op": "and", "itemList": [] }, "sourceTable": { "logical": "new_s" }, "targetTable": { "logical": "new_t", "primaryId": "new_tkey" },
                              "sourceRead": [{ "logical": "new_k", "isLookup": false }], "targetRead": [] } },
                { "id": "c2", "source": "createdby", "target": null, "judge": "ignore", "compare": "ignore" } ],
            "readSource": [{ "logical": "new_r", "isLookup": true, "isNameWanted": true }], "readTarget": [], "batchSize": 50 });
        let action = action_spec_of(&spec, 3);
        assert_eq!((action.order, action.batch_size, action.read_source[0].is_name_wanted), (3, 50, true));
        let Identify::Expression { tree, pair_list } = &action.identify else { panic!("an expression") };
        assert_eq!(pair_list.iter().map(|pair| pair.target.as_str()).collect::<Vec<_>>(), vec!["new_code", "new_title"]);
        assert!(matches!(tree, ExprNode::Or(items) if matches!(items[1], ExprNode::Not(_))));
        assert!(!action.column_list[2].is_judged);
        assert_eq!(action.column_list[2].target, None);
        assert_eq!(action.column_list[1].lookup.as_ref().unwrap().record.as_ref().unwrap().source_read.len(), 1);
        let table = table_set_of(&spec);
        assert_eq!(table.referred[&("c1".to_string(), "target")].primary_id, "new_tkey");
        assert_eq!(table.referred[&("c1".to_string(), "source")].primary_id, "new_sid");
        assert_eq!(worker_need(&spec, "prepare"), vec!["source", "target"]);
        assert_eq!(worker_need(&json!({ "kind": "row-count" }), "prepare"), Vec::<&str>::new());
    }
}
