//! What was read of a database of the project, for the translation (python's `DatabaseLookup` of
//! `dmt/api/api_sql2fetchxml.py`): the primary key of a table from the list of its names, its columns from
//! the canvases that read it. Nothing is read from the database itself.

use std::collections::{BTreeSet, HashMap};

use serde_json::Value;

use dmt_base::error::Result;
use dmt_base::value::{list_at, text_at, truthy};
use dmt_core::resource::Store;

use crate::translate::{KnownTable, TableLookup};

pub struct DatabaseLookup {
    label: String,
    name_by_logical: HashMap<String, Value>,
    table_by_logical: HashMap<String, Value>,
}

impl DatabaseLookup {
    pub fn new(store: &Store, database_id: &str) -> Result<DatabaseLookup> {
        let database = store.database_get(database_id)?;
        let id = text_at(&database, "id").to_string();
        let name = Some(text_at(&database, "name")).filter(|one| !one.is_empty()).unwrap_or(database_id).to_string();
        let by_logical = |list: &[Value]| list.iter().map(|one| (text_at(one, "logical").to_string(), one.clone())).collect::<HashMap<_, _>>();
        let name_list = store.workspace.data(&format!("{id}.table-list"))?.unwrap_or(Value::Null);
        let reading = dmt_core::schema::reading_active(&store.workspace, &id)?;
        let table_list = reading.get("schema").map(|schema| list_at(schema, "tableList").to_vec()).unwrap_or_default();
        Ok(DatabaseLookup { label: format!("the database {name}"), name_by_logical: by_logical(list_at(&name_list, "itemList")), table_by_logical: by_logical(&table_list) })
    }
}

impl TableLookup for DatabaseLookup {
    fn label(&self) -> String {
        self.label.clone()
    }

    fn is_known(&self) -> bool {
        !self.name_by_logical.is_empty()
    }

    fn table(&self, logical: &str) -> Option<KnownTable> {
        let (name, table) = (self.name_by_logical.get(logical), self.table_by_logical.get(logical));
        if name.is_none() && table.is_none() {
            return None;
        }
        let column_list = table.map(|table| list_at(table, "columnList")).unwrap_or(&[]);
        let primary_id = table.and_then(|table| table.get("primaryId")).filter(|one| truthy(Some(one))).or_else(|| name.and_then(|name| name.get("primaryId")).filter(|one| truthy(Some(one))));
        Some(KnownTable {
            primary_id: primary_id.map(dmt_base::value::text_of).unwrap_or_default(),
            column_set: if column_list.is_empty() { None } else { Some(column_list.iter().map(|one| text_at(one, "logical").to_string()).collect::<BTreeSet<_>>()) },
        })
    }
}
