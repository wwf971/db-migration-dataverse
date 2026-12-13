//! The neutral form of a database schema (doc/dmt_impl_schema.md#the-schema-of-a-database), as python keeps it
//! (`dmt/schema/snapshot_format.py`), and what a database was read to be: its active reading, every canvas
//! joined each at its head (`DatabaseObject.reading_active` of `dmt/schema/database_object.py`).
//!
//! ```text
//! { format: dmt.schema/1,
//!   tableList: [{ logical, name, entitySet, primaryId, primaryName, isIntersect, isCustom,
//!                 columnList: [{ logical, name, type, isRequired, maxLength?, isValidForCreate,
//!                                isValidForUpdate, isValidForRead?, targetList?, navigation?, choice? }],
//!                 keyList: [{ logical, columnList }] }],
//!   relationshipManyToManyList: [{ schema, intersect, table1, column1, navigation1, table2, … }],
//!   choiceList: [{ name, isGlobal, optionList: [{ value, label }] }] }
//! ```

use serde_json::{Map, Value, json};
use std::collections::HashMap;

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, text_of};

use crate::fileio::hash_data;
use crate::workspace::Workspace;

pub const SCHEMA_FORMAT: &str = "dmt.schema/1";

/// the attribute types of Dataverse and the labels the maker portal gives them, in python's order
pub const TYPE_LABEL_LIST: [(&str, &str); 22] = [
    ("Uniqueidentifier", "Unique identifier"),
    ("String", "Text"),
    ("Memo", "Multiline text"),
    ("Integer", "Whole number"),
    ("BigInt", "Big integer"),
    ("Decimal", "Decimal number"),
    ("Double", "Float"),
    ("Money", "Currency"),
    ("Boolean", "Yes/No"),
    ("DateTime", "DateTime"),
    ("Picklist", "Choice"),
    ("MultiSelectPicklist", "Choices"),
    ("State", "Status"),
    ("Status", "Status reason"),
    ("Lookup", "Lookup"),
    ("Customer", "Customer"),
    ("Owner", "Owner"),
    ("EntityName", "Entity name"),
    ("Virtual", "Virtual"),
    ("PartyList", "Party list"),
    ("CalendarRules", "Calendar rules"),
    ("ManagedProperty", "Managed property"),
];

pub fn is_lookup_type(kind: &str) -> bool {
    matches!(kind, "Lookup" | "Customer" | "Owner")
}

pub fn is_choice_type(kind: &str) -> bool {
    matches!(kind, "Picklist" | "State" | "Status" | "MultiSelectPicklist")
}

/// the columns the platform writes itself, with why, in python's order
pub const SYSTEM_COLUMN_REASON: [(&str, &str); 13] = [
    ("createdby", "written by the platform: the user creating the record (restored after the migration if needed)"),
    ("modifiedby", "written by the platform"),
    ("modifiedon", "written by the platform"),
    ("versionnumber", "written by the platform"),
    ("createdonbehalfby", "written by the platform"),
    ("modifiedonbehalfby", "written by the platform"),
    ("timezoneruleversionnumber", "written by the platform"),
    ("utcconversiontimezonecode", "written by the platform"),
    ("overriddencreatedon", "the plan writes createdon into it"),
    ("importsequencenumber", "a number of an import of the source"),
    ("owningbusinessunit", "follows the owner"),
    ("owninguser", "follows the owner"),
    ("owningteam", "follows the owner"),
];

pub const REASON_NOT_VALID_FOR_READ: &str = "not valid for read: Dataverse never answers it in a row";

/// why a column cannot be read as a value of its row; '' when it can
pub fn column_unreadable_reason(column: Option<&Value>) -> &'static str {
    let Some(column) = column.filter(|one| one.is_object()) else { return "" };
    match text_at(column, "type") {
        "PartyList" => "a party list: its parties are rows of activityparty, never a value of the row",
        "CalendarRules" => "calendar rules: rows of calendarrule, never a value of the row",
        _ if column.get("isValidForRead") == Some(&Value::Bool(false)) => REASON_NOT_VALID_FOR_READ,
        _ => "",
    }
}

/// the hash of a schema: what it holds, whatever else it says
pub fn schema_hash(schema: &Value) -> String {
    let mut part = Map::new();
    for key in ["tableList", "choiceList", "relationshipManyToManyList"] {
        part.insert(key.into(), schema.get(key).cloned().unwrap_or(Value::Null));
    }
    hash_data(&Value::Object(part))
}

/// a schema indexed: its tables by logical name, their columns, its option sets by name
#[derive(Debug, Clone, Default)]
pub struct SchemaIndex {
    pub table_list: Vec<Value>,
    table_by: HashMap<String, usize>,
    column_by: HashMap<String, HashMap<String, usize>>,
    pub choice_by: HashMap<String, Value>,
}

impl SchemaIndex {
    pub fn new(schema: &Value) -> SchemaIndex {
        let mut index = SchemaIndex::default();
        for table in list_at(schema, "tableList") {
            let logical = text_at(table, "logical").to_string();
            let columns: HashMap<String, usize> = list_at(table, "columnList").iter().enumerate().map(|(place, column)| (text_at(column, "logical").to_string(), place)).collect();
            // a name twice: the last one, as a dict keeps it
            match index.table_by.get(&logical) {
                Some(place) => index.table_list[*place] = table.clone(),
                None => {
                    index.table_by.insert(logical.clone(), index.table_list.len());
                    index.table_list.push(table.clone());
                }
            }
            index.column_by.insert(logical, columns);
        }
        for choice in list_at(schema, "choiceList") {
            index.choice_by.insert(text_at(choice, "name").to_string(), choice.clone());
        }
        index
    }

    pub fn table(&self, logical: &str) -> Option<&Value> {
        self.table_by.get(logical).map(|place| &self.table_list[*place])
    }

    pub fn column(&self, table: &str, column: &str) -> Option<&Value> {
        let place = self.column_by.get(table)?.get(column)?;
        self.table(table).and_then(|one| list_at(one, "columnList").get(*place))
    }
}

/// The active reading of a database (doc/dmt_core_database.md#the-active-reading): every canvas joined, each
/// at its head, a table as it was read last; the option sets likewise, with those of the head of the
/// option-set list.
///
/// ```text
/// { schema, tableTime: { logical: time }, tableFrom: { logical: { item, versionId, timeRead } },
///   choiceFrom: { name: { item, versionId, timeRead } }, meta: { hash, time, tableCount, choiceCount, canvasCount } }
/// ```
pub fn reading_active(workspace: &Workspace, database_id: &str) -> Result<Value> {
    let metadata = workspace.metadata()?;
    let mine = metadata.get("databaseById").and_then(|by| by.get(database_id)).cloned().unwrap_or_else(|| json!({}));
    // the canvases as a list shows them: those of an action first, each in the order it was made
    let mut summary_list: Vec<(String, Value)> = mine.get("canvasById").and_then(Value::as_object).map(|by| by.iter().map(|(id, summary)| (id.clone(), summary.clone())).collect()).unwrap_or_default();
    summary_list.sort_by(|(_, one), (_, two)| {
        let key = |summary: &Value| (text_at(summary, "origin") != "action", text_at(summary, "timeCreated").to_string());
        key(one).cmp(&key(two))
    });
    let mut table_by: Map<String, Value> = Map::new();
    let mut time_by: Map<String, Value> = Map::new();
    let mut table_from: Map<String, Value> = Map::new();
    let mut choice_by: HashMap<String, (String, Value)> = HashMap::new();
    let mut choice_from: Map<String, Value> = Map::new();
    let mut many_by: Map<String, Value> = Map::new();
    let mut canvas_count = 0;
    for (canvas_id, _) in &summary_list {
        let item = format!("{database_id}.canvas.{canvas_id}");
        let doc = workspace.data(&item)?.filter(|one| dmt_base::value::truthy(Some(one))).ok_or_else(|| dmt_base::error::not_found(format!("the database {database_id} has no canvas {canvas_id}")))?;
        let schema = doc.get("schema").cloned().unwrap_or_else(|| json!({}));
        if list_at(&schema, "tableList").is_empty() {
            continue;
        }
        canvas_count += 1;
        let version = workspace.version_head(&item);
        let doc_time = text_at(&doc, "time").to_string();
        for table in list_at(&schema, "tableList") {
            let logical = text_at(table, "logical").to_string();
            let read = doc.get("tableTime").and_then(|by| by.get(&logical)).filter(|one| dmt_base::value::truthy(Some(one))).map(text_of).unwrap_or_else(|| doc_time.clone());
            let is_newer = match time_by.get(&logical) {
                None => true,
                Some(before) => read.as_str() > text_of(before).as_str(),
            };
            if !table_by.contains_key(&logical) || is_newer {
                table_by.insert(logical.clone(), table.clone());
                time_by.insert(logical.clone(), json!(read));
                table_from.insert(logical, json!({ "item": item, "versionId": version, "timeRead": read }));
            }
        }
        for choice in list_at(&schema, "choiceList") {
            let name = text_at(choice, "name").to_string();
            if choice_by.get(&name).is_none_or(|(time, _)| doc_time.as_str() > time.as_str()) {
                choice_by.insert(name.clone(), (doc_time.clone(), choice.clone()));
                choice_from.insert(name, json!({ "item": item, "versionId": version, "timeRead": doc.get("time") }));
            }
        }
        for relation in list_at(&schema, "relationshipManyToManyList") {
            many_by.insert(text_at(relation, "schema").to_string(), relation.clone());
        }
    }
    // the option sets of the head of the option-set list
    let list_key = format!("{database_id}.choice-list");
    if let Some(listed) = workspace.data(&list_key)?.filter(|one| dmt_base::value::truthy(Some(one))) {
        let version = workspace.version_head(&list_key);
        let time = text_at(&listed, "time").to_string();
        for choice in list_at(&listed, "itemList") {
            let name = text_at(choice, "name").to_string();
            if choice_by.get(&name).is_none_or(|(before, _)| time.as_str() >= before.as_str()) {
                choice_by.insert(name.clone(), (time.clone(), choice.clone()));
                choice_from.insert(name, json!({ "item": list_key, "versionId": version, "timeRead": listed.get("time") }));
            }
        }
    }
    let mut table_list: Vec<Value> = table_by.values().cloned().collect();
    table_list.sort_by(|one, two| text_at(one, "logical").cmp(text_at(two, "logical")));
    let mut choice_list: Vec<Value> = choice_by.values().map(|(_, choice)| choice.clone()).collect();
    choice_list.sort_by(|one, two| text_at(one, "name").cmp(text_at(two, "name")));
    let mut many_list: Vec<Value> = many_by.values().cloned().collect();
    many_list.sort_by(|one, two| text_at(one, "schema").cmp(text_at(two, "schema")));
    let schema = json!({ "format": SCHEMA_FORMAT, "tableList": table_list, "choiceList": choice_list, "relationshipManyToManyList": many_list });
    let time = time_by.values().map(text_of).max();
    let meta = json!({ "hash": schema_hash(&schema), "time": time, "tableCount": table_by.len(), "choiceCount": choice_by.len(), "canvasCount": canvas_count });
    Ok(json!({ "schema": schema, "tableTime": time_by, "tableFrom": table_from, "choiceFrom": choice_from, "meta": meta }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_schema_is_indexed_and_hashed() {
        let schema = json!({ "tableList": [{ "logical": "a", "columnList": [{ "logical": "x", "type": "PartyList" }, { "logical": "y", "isValidForRead": false }] }], "choiceList": [{ "name": "c" }] });
        let index = SchemaIndex::new(&schema);
        assert!(index.table("a").is_some());
        assert_eq!(column_unreadable_reason(index.column("a", "y")), REASON_NOT_VALID_FOR_READ);
        assert!(column_unreadable_reason(index.column("a", "x")).starts_with("a party list"));
        assert!(index.choice_by.contains_key("c"));
        assert_eq!(schema_hash(&json!({ "tableList": [], "choiceList": [], "relationshipManyToManyList": [] })).len(), 40);
    }
}
