//! The readings of a database (`dmt/schema/database_object.py`, doc/dmt_core_database.md#readings): what the
//! tool read from a database, kept as data items of the workspace object under the key of the database
//! (`{db}.table-list`, `{db}.choice-list`, `{db}.canvas.{id}`), in the data folder of the database.
//!
//! ```text
//! table-list    the names of every table; every reading a new version
//! choice-list   the option sets with their options; every reading a new version
//! canvas        tables as they were read, and how they are drawn; made by a scan or by a person
//! ```
//!
//! What is read from the database itself (a scan, a table read now, a canvas read again) is python's: such a
//! call is passed on before anything is written. What was read, its versions and the canvases are Rust's.

use std::path::Path;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_of, truthy};

use dmt_core::ids::{id_new, time_now};
use dmt_core::resource::Store;
use dmt_core::schema::{SCHEMA_FORMAT, TYPE_LABEL_LIST, is_choice_type, is_lookup_type, reading_active, schema_hash};
use dmt_core::workspace::{Put, PutMode};

pub const KIND_TABLE_LIST: &str = "table-list";
pub const KIND_CHOICE_LIST: &str = "choice-list";
pub const KIND_CANVAS: &str = "canvas";
const CANVAS_FORMAT: &str = "dmt.canvas/1";
/// the canvases that hold every option set read, used by a column of theirs or not
pub(crate) const CHOICE_ALL_ACTION_SET: [&str; 2] = ["scan-all", "scan-choice-list"];
pub const SYSTEM_COLUMN_SKIP: [&str; 9] =
    ["versionnumber", "timezoneruleversionnumber", "utcconversiontimezonecode", "createdonbehalfby", "modifiedonbehalfby", "owningbusinessunit", "owninguser", "owningteam", "overriddencreatedon"];

/// what a scan reads, and what it makes (python's SCAN_ACTION_LIST, its order)
pub fn scan_action_list() -> Vec<Value> {
    vec![
        json!({ "id": "scan-table-list", "label": "Scan: table names", "product": KIND_TABLE_LIST,
                "description": "The names of every table, without their columns: one request. What the search of tables reads." }),
        json!({ "id": "scan-choice-list", "label": "Scan: option sets", "product": KIND_CHOICE_LIST, "productAlso": KIND_CANVAS,
                "description": "Option sets with their values and labels. By default the global ones only, in one request; with local ones, or with the table columns using each set, every table is read (may take several minutes).",
                "paramChoiceList": [
                    { "param": { "scope": "global", "columns": false }, "label": "Global only, without table columns" },
                    { "param": { "scope": "global", "columns": true }, "label": "Global only, with table columns" },
                    { "param": { "scope": "all", "columns": false }, "label": "Global and local, without table columns" },
                    { "param": { "scope": "all", "columns": true }, "label": "Global and local, with table columns" },
                ] }),
        json!({ "id": "scan-all", "label": "Scan: every table", "product": KIND_CANVAS,
                "description": "The whole schema: every table with its columns, its local option sets, the global ones, the N:N relationships. Takes long on a real database." }),
        json!({ "id": "scan-custom", "label": "Scan: custom tables", "product": KIND_CANVAS,
                "description": "The tables made for this organization (not the system's, not the intersect tables)." }),
        json!({ "id": "scan-system", "label": "Scan: system tables", "product": KIND_CANVAS,
                "description": "The tables the platform brings (systemuser, team, businessunit ...)." }),
        json!({ "id": "scan-intersect", "label": "Scan: N:N relationship tables", "product": KIND_CANVAS,
                "description": "The intersect tables of the many-to-many relationships." }),
        json!({ "id": "scan-plan", "label": "Scan: tables of the migration plans", "product": KIND_CANVAS,
                "description": "The tables the migration plans of the workspace hold of this database, and those their lookups refer to." }),
    ]
}

pub(crate) fn name_list_label(kind: &str) -> Option<&'static str> {
    match kind {
        KIND_TABLE_LIST => Some("Table names"),
        KIND_CHOICE_LIST => Some("Option sets"),
        _ => None,
    }
}

fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

pub(crate) fn canvas_key(canvas_id: &str) -> String {
    format!("canvas.{canvas_id}")
}

/// a reading as its file holds it: one line when large (many tables or option sets), else a line a key
pub fn json_text(doc: &Value) -> String {
    let schema = doc.get("schema").cloned().unwrap_or_else(|| json!({}));
    let count = |key: &str| {
        let said = list_at(&schema, key);
        if said.is_empty() { list_at(doc, key).len() } else { said.len() }
    };
    if count("tableList").max(count("choiceList")) > 60 {
        dmt_base::json_text::json_line(doc) + "\n"
    } else {
        dmt_base::json_text::json_text(doc, Some(1), false) + "\n"
    }
}

pub fn schema_empty() -> Value {
    json!({ "format": SCHEMA_FORMAT, "tableList": [], "choiceList": [], "relationshipManyToManyList": [] })
}

/// a schema indexed as python's SchemaIndex: its tables, option sets and relationships by name, in the order
/// a dict keeps them (a name twice: its place the first, its value the last)
pub struct Index {
    pub table_list: Vec<(String, Value)>,
    pub choice_list: Vec<(String, Value)>,
    pub many_by_intersect: Vec<(String, Value)>,
    pub many_by_table1: Vec<(String, Vec<Value>)>,
}

fn put_last(list: &mut Vec<(String, Value)>, key: String, value: Value) {
    match list.iter_mut().find(|(one, _)| *one == key) {
        Some(found) => found.1 = value,
        None => list.push((key, value)),
    }
}

impl Index {
    pub fn new(schema: &Value) -> Index {
        let mut index = Index { table_list: Vec::new(), choice_list: Vec::new(), many_by_intersect: Vec::new(), many_by_table1: Vec::new() };
        for table in list_at(schema, "tableList") {
            put_last(&mut index.table_list, text_of(&table["logical"]), table.clone());
        }
        for choice in list_at(schema, "choiceList") {
            put_last(&mut index.choice_list, text_of(&choice["name"]), choice.clone());
        }
        for rel in list_at(schema, "relationshipManyToManyList") {
            put_last(&mut index.many_by_intersect, text_of(&rel["intersect"]), rel.clone());
            let table1 = rel.get("table1").map(text_of).unwrap_or_else(|| "None".into());
            match index.many_by_table1.iter_mut().find(|(one, _)| *one == table1) {
                Some(found) => found.1.push(rel.clone()),
                None => index.many_by_table1.push((table1, vec![rel.clone()])),
            }
        }
        index
    }

    pub fn table(&self, logical: &str) -> Option<&Value> {
        self.table_list.iter().find(|(one, _)| one == logical).map(|(_, table)| table)
    }

    pub fn choice(&self, name: &str) -> Option<&Value> {
        self.choice_list.iter().find(|(one, _)| one == name).map(|(_, choice)| choice)
    }
}

fn type_label(kind: &Value) -> Value {
    match kind.as_str().and_then(|kind| TYPE_LABEL_LIST.iter().find(|(one, _)| *one == kind)) {
        Some((_, label)) => json!(label),
        None => kind.clone(),
    }
}

/// a table as read in the shape of a schema-table item (what the views of the migration draw;
/// `dmt/schema/schema_item.py` table_item_build), the option sets its columns use collected into choice_needed
pub fn table_item_build(index: &Index, logical: &str, db: &str, key_by_logical: &[(String, String)], choice_needed: &mut Vec<(String, Value)>, column_skip: &[&str], name_of: &dyn Fn(&str) -> Option<String>) -> Value {
    let table = index.table(logical).cloned().unwrap_or_else(|| json!({}));
    let rel = if truthy(table.get("isIntersect")) { index.many_by_intersect.iter().find(|(one, _)| one == logical).map(|(_, rel)| rel.clone()) } else { None };
    let joined: Vec<(String, Value)> = match &rel {
        Some(rel) => vec![(text_of(&rel["column1"]), rel["table1"].clone()), (text_of(&rel["column2"]), rel["table2"].clone())],
        None => Vec::new(),
    };
    let key_of = |target: &str| key_by_logical.iter().find(|(one, _)| one == target).map(|(_, key)| key.clone());
    let primary = table.get("primaryId").cloned().unwrap_or(Value::Null);
    let mut column_list = Vec::new();
    for column in list_at(&table, "columnList") {
        let column_logical = text_of(&column["logical"]);
        if column_skip.contains(&column_logical.as_str()) {
            continue;
        }
        let mut one = Map::new();
        one.insert("id".into(), json!(column_logical));
        one.insert("name".into(), json!(if truthy(column.get("name")) { text_of(&column["name"]) } else { column_logical.clone() }));
        one.insert("logical".into(), json!(column_logical));
        one.insert("type".into(), type_label(column.get("type").unwrap_or(&Value::Null)));
        let kind = column.get("type").and_then(Value::as_str).unwrap_or("");
        let joined_target = joined.iter().find(|(one, _)| *one == column_logical).map(|(_, table)| table.clone());
        if column["logical"] == primary {
            one.insert("key".into(), json!("PK"));
            one.insert("isRequired".into(), json!(true));
        } else if is_lookup_type(kind) || joined_target.is_some() {
            one.insert("key".into(), json!("FK"));
            if joined_target.is_some() {
                one.insert("isManyToMany".into(), json!(true));
            }
            let target = joined_target.filter(|one| truthy(Some(one))).or_else(|| list_at(column, "targetList").first().cloned()).filter(|one| truthy(Some(one)));
            if let Some(target) = target {
                let target = text_of(&target);
                if let Some(key) = key_of(&target) {
                    one.insert("lookup".into(), json!(key));
                } else {
                    one.insert("lookupTable".into(), json!(target));
                    let name = index.table(&target).map(|table| text_or(table.get("name"))).filter(|name| !name.is_empty()).or_else(|| name_of(&target).filter(|name| !name.is_empty())).unwrap_or_else(|| target.clone());
                    one.insert("lookupTableName".into(), json!(name));
                }
            }
        }
        if truthy(column.get("isRequired")) && column["logical"] != primary {
            one.insert("isRequired".into(), json!(true));
        }
        if truthy(column.get("maxLength")) {
            one.insert("maxLength".into(), column["maxLength"].clone());
        }
        if is_choice_type(kind) {
            let choice_name = text_or(column.get("choice"));
            if let Some(choice) = column.get("choice").filter(|one| !one.is_null()).and(index.choice(&choice_name)) {
                let key = format!("canvas.{db}.choice.{}", text_of(&choice["name"]));
                one.insert("choice".into(), json!(key));
                put_last(choice_needed, key, choice.clone());
            }
        }
        column_list.push(Value::Object(one));
    }
    let mut data = Map::new();
    data.insert("db".into(), json!(db));
    data.insert("logical".into(), json!(logical));
    data.insert("name".into(), json!(if truthy(table.get("name")) { text_of(&table["name"]) } else { logical.to_string() }));
    data.insert("entitySet".into(), table.get("entitySet").cloned().unwrap_or(Value::Null));
    data.insert("primaryId".into(), primary);
    data.insert("isCustom".into(), json!(truthy(table.get("isCustom"))));
    data.insert("columnList".into(), Value::Array(column_list));
    if truthy(table.get("isIntersect")) {
        data.insert("isIntersect".into(), json!(true));
    }
    let mut many_list: Vec<Value> = index
        .many_by_table1
        .iter()
        .find(|(one, _)| one == logical)
        .map(|(_, list)| list.clone())
        .unwrap_or_default()
        .into_iter()
        .filter(|one| truthy(one.get("table2")))
        .map(|one| {
            let intersect = text_of(&one["intersect"]);
            let name = index.table(&intersect).map(|table| text_or(table.get("name"))).filter(|name| !name.is_empty()).or_else(|| name_of(&intersect).filter(|name| !name.is_empty())).unwrap_or_else(|| intersect.clone());
            json!({ "schema": one["schema"], "intersect": one["intersect"], "table": one["table2"], "intersectName": name })
        })
        .collect();
    if !many_list.is_empty() {
        many_list.sort_by_key(|one| text_of(&one["schema"]));
        data.insert("manyToManyList".into(), Value::Array(many_list));
    }
    Value::Object(data)
}

pub fn choice_item_build(choice: &Value, db: &str) -> Value {
    let mut data = Map::new();
    data.insert("db".into(), json!(db));
    data.insert("logical".into(), choice["name"].clone());
    data.insert("name".into(), if truthy(choice.get("displayName")) { choice["displayName"].clone() } else { choice["name"].clone() });
    data.insert(
        "optionList".into(),
        Value::Array(list_at(choice, "optionList").iter().map(|option| json!({ "value": option.get("value").cloned().unwrap_or(Value::Null), "label": option.get("label").cloned().unwrap_or(Value::Null) })).collect()),
    );
    if !truthy(choice.get("isGlobal")) {
        data.insert("isGlobal".into(), json!(false));
    }
    if truthy(choice.get("usageList")) {
        data.insert(
            "usageList".into(),
            Value::Array(list_at(choice, "usageList").iter().map(|use_one| json!({ "table": use_one.get("table").cloned().unwrap_or(Value::Null), "tableDisplayName": use_one.get("tableDisplayName").cloned().unwrap_or(Value::Null), "column": use_one.get("column").cloned().unwrap_or(Value::Null), "columnDisplayName": use_one.get("columnDisplayName").cloned().unwrap_or(Value::Null) })).collect()),
        );
    }
    Value::Object(data)
}

/// a table of a schema, as a list shows it (schema_check.table_view)
pub fn table_view(table: &Value) -> Value {
    json!({
        "logical": table["logical"], "name": text_or(table.get("name")), "entitySet": table.get("entitySet").cloned().unwrap_or(Value::Null),
        "primaryId": table.get("primaryId").cloned().unwrap_or(Value::Null), "isIntersect": table.get("isIntersect").cloned().unwrap_or(json!(false)),
        "isCustom": table.get("isCustom").cloned().unwrap_or(json!(false)), "columnCount": list_at(table, "columnList").len(),
    })
}

/// the rules of the asset layer for moving the head to a version or removing one, in python's words
fn version_rule_check(store: &Store, key: &str, version_id: &str, is_remove: bool) -> Result<()> {
    let Some(meta) = store.workspace.record(key).and_then(|record| record.meta.clone()) else { return Ok(()) };
    if meta.is_locked {
        return Err(invalid("the item is locked"));
    }
    let Some(version) = meta.version_list.iter().find(|one| one.version_id == version_id) else {
        return Err(not_found(format!("the item has no version {version_id}")));
    };
    if !is_remove {
        return Ok(());
    }
    if version.is_locked {
        return Err(invalid("the version is locked"));
    }
    if meta.version_id_head == version_id {
        return Err(invalid("the head version cannot be deleted: set another head first"));
    }
    if meta.version_list.len() == 1 {
        return Err(invalid("the only version of an item cannot be deleted: delete the item"));
    }
    Ok(())
}

/// a database of the workspace with what was read of it
pub struct Known {
    pub id: String,
    pub database: Value,
    pub partition: String,
    pub is_example: bool,
}

impl Known {
    pub fn open(store: &Store, database_id: &str) -> Result<Known> {
        let database = store.database_get(database_id)?;
        let id = text_of(&database["id"]);
        let partition = { let said = text_or(database.get("partition")); if said.is_empty() { "real".to_string() } else { said } };
        let is_example = truthy(database.get("isExample"));
        Ok(Known { id, database, partition, is_example })
    }

    pub fn label(&self) -> String {
        let name = text_or(self.database.get("name"));
        if name.is_empty() { self.id.clone() } else { name }
    }

    pub(crate) fn k(&self, key: &str) -> String {
        format!("{}.{key}", self.id)
    }

    /// what the entry of the workspace object keeps of this database (summaries of its readings)
    pub fn metadata(&self, store: &Store) -> Result<Map<String, Value>> {
        Ok(store.workspace.metadata()?.get("databaseById").and_then(|by| by.get(&self.id)).and_then(Value::as_object).cloned().unwrap_or_default())
    }

    pub(crate) fn meta_set(&self, store: &mut Store, patch: &[(&str, Value)]) -> Result<()> {
        let mut mine = self.metadata(store)?;
        for (key, value) in patch {
            if value.is_null() {
                mine.shift_remove(*key);
            } else {
                mine.insert((*key).into(), value.clone());
            }
        }
        let mut by_id = store.workspace.metadata()?.get("databaseById").and_then(Value::as_object).cloned().unwrap_or_default();
        by_id.insert(self.id.clone(), Value::Object(mine));
        let mut out = Map::new();
        out.insert("databaseById".into(), Value::Object(by_id));
        store.workspace.metadata_set(&mut store.project, &out)
    }

    // ---------- the name lists
    pub fn name_list_get(&self, store: &Store, kind: &str) -> Result<Option<Value>> {
        if name_list_label(kind).is_none() {
            return Err(invalid(format!("unknown name-list kind: {kind}")));
        }
        Ok(store.workspace.data(&self.k(kind))?.filter(|one| truthy(Some(one))))
    }

    /// { time, count, versionCount } of a name list; time None when it was never read
    pub fn name_list_summary(&self, store: &Store, kind: &str) -> Result<Value> {
        let meta = self.metadata(store)?.get(kind).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        let version_count = if truthy(Some(&meta)) { store.workspace.version_count(&self.k(kind)) } else { 0 };
        Ok(json!({ "time": meta.get("time").cloned().unwrap_or(Value::Null), "count": meta.get("count").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(0)), "versionCount": version_count }))
    }

    pub fn table_name_by_logical(&self, store: &Store) -> Result<Vec<(String, String)>> {
        let doc = self.name_list_get(store, KIND_TABLE_LIST)?.unwrap_or_else(|| json!({}));
        let mut out: Vec<(String, String)> = Vec::new();
        for one in list_at(&doc, "itemList") {
            let logical = text_of(&one["logical"]);
            let name = text_or(one.get("name"));
            match out.iter_mut().find(|(key, _)| *key == logical) {
                Some(found) => found.1 = name,
                None => out.push((logical, name)),
            }
        }
        Ok(out)
    }

    // ---------- canvases
    /// the canvases as a list shows them, without reading what they hold
    pub fn canvas_summary_list(&self, store: &Store) -> Result<Vec<Value>> {
        let by_id = self.metadata(store)?.get("canvasById").and_then(Value::as_object).cloned().unwrap_or_default();
        let mut out: Vec<Value> = by_id
            .iter()
            .map(|(canvas_id, summary)| {
                let mut one = Map::new();
                one.insert("id".into(), json!(canvas_id));
                one.insert("database".into(), json!(self.id));
                for (key, value) in summary.as_object().into_iter().flatten() {
                    one.insert(key.clone(), value.clone());
                }
                one.insert("isExample".into(), json!(self.is_example));
                Value::Object(one)
            })
            .collect();
        out.sort_by(|a, b| {
            let key = |one: &Value| (one.get("origin").and_then(Value::as_str) != Some("action"), text_or(one.get("timeCreated")));
            key(a).cmp(&key(b))
        });
        Ok(out)
    }

    pub fn canvas_doc(&self, store: &Store, canvas_id: &str) -> Result<Value> {
        match store.workspace.data(&self.k(&canvas_key(canvas_id)))?.filter(|one| truthy(Some(one))) {
            Some(doc) => Ok(doc),
            None => Err(not_found(format!("the database {} has no canvas {canvas_id}", self.label()))),
        }
    }

    fn canvas_summary(doc: &Value, version_count: usize) -> Value {
        let schema = doc.get("schema").cloned().unwrap_or_else(|| json!({}));
        json!({
            "name": doc["name"], "description": text_or(doc.get("description")), "origin": doc["origin"], "action": doc.get("action").cloned().unwrap_or(Value::Null),
            "time": doc.get("time").cloned().unwrap_or(Value::Null), "timeCreated": doc.get("timeCreated").cloned().unwrap_or(Value::Null),
            "tableCount": list_at(&schema, "tableList").len(), "choiceCount": list_at(&schema, "choiceList").len(), "versionCount": version_count,
        })
    }

    /// a canvas written: a new version of its item (the item, for a new one), its line in the entry
    pub fn canvas_write(&self, store: &mut Store, doc: &Value, note: &str) -> Result<Value> {
        let mut doc = doc.clone();
        doc["format"] = json!(CANVAS_FORMAT);
        let canvas_id = text_of(&doc["id"]);
        let key = self.k(&canvas_key(&canvas_id));
        let text = json_text(&doc);
        let name = text_of(&doc["name"]);
        let path_list = vec![format!("/database/{}/canvas/{canvas_id}", self.id)];
        let put = Put { folder: Some(&self.partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note, mode: PutMode::Version, is_note_exact: false, text: Some(&text) };
        if store.workspace.has(&key) {
            // python's update keeps the paths of the item, and names it anew only when its name changed
            let put = Put { path_list: None, ..put };
            store.workspace.put(&mut store.project, KIND_CANVAS, &key, &doc, &put)?;
        } else {
            store.workspace.put(&mut store.project, KIND_CANVAS, &key, &doc, &put)?;
        }
        let mut by_id = self.metadata(store)?.get("canvasById").and_then(Value::as_object).cloned().unwrap_or_default();
        by_id.insert(canvas_id, Known::canvas_summary(&doc, store.workspace.version_count(&key)));
        self.meta_set(store, &[("canvasById", Value::Object(by_id))])?;
        Ok(doc)
    }

    // ---------- the versions of a data item
    fn item_key(&self, store: &Store, key: &str) -> Result<String> {
        if !store.workspace.has(&self.k(key)) {
            return Err(not_found(format!("the database {} has no data item {key}", self.label())));
        }
        Ok(key.to_string())
    }

    pub fn item_version_list(&self, store: &Store, key: &str) -> Result<Vec<Value>> {
        let key = self.item_key(store, key)?;
        Ok(store.workspace.version_list(&self.k(&key)))
    }

    /// a data item as the asset layer keeps it, and the start of the data of one version
    pub fn item_detail(&self, store: &Store, key: &str, version_id: Option<&str>) -> Result<Value> {
        let key = self.item_key(store, key)?;
        let record = store.workspace.record(&self.k(&key)).cloned().ok_or_else(|| not_found(format!("the database {} has no data item {key}", self.label())))?;
        let folder = record.item_dir.clone().ok_or_else(|| not_found(format!("the database {} has no data item {key}", self.label())))?;
        let meta = dmt_core::fileio::yaml_read(&folder.join("item.yaml"))?.filter(Value::is_object).unwrap_or_else(|| json!({}));
        let chosen = version_id.filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| text_or(meta.get("versionIdHead")));
        let ext = { let said = text_or(meta.get("fileExt")); if said.is_empty() { "yaml".to_string() } else { said } };
        let file = folder.join(format!("{chosen}.{ext}"));
        if !file.is_file() {
            return Err(not_found(format!("the data item {key} has no version {chosen}")));
        }
        let size = std::fs::metadata(&file).map(|one| one.len()).unwrap_or(0);
        let text = std::fs::read_to_string(&file).map_err(|error| dmt_core::fileio::disk_error(&file, error))?;
        let preview: String = text.chars().take(6000).collect();
        let mut event_list: Vec<Value> = list_at(&meta, "eventList").to_vec();
        event_list.reverse();
        event_list.truncate(30);
        Ok(json!({
            "key": key, "kind": record.kind, "name": record.name, "pathList": record.path_list, "itemId": record.item_id,
            "object": store.workspace.reference(), "objectName": store.workspace.object_name(), "partition": record.folder,
            "dir": relpath(&folder, &store.project.root), "lang": meta.get("lang").cloned().unwrap_or(Value::Null), "timeCreated": meta.get("timeCreated").cloned().unwrap_or(Value::Null),
            "versionIdHead": meta.get("versionIdHead").cloned().unwrap_or(Value::Null), "isLocked": truthy(meta.get("isLocked")),
            "versionList": store.workspace.version_list(&self.k(&key)), "eventList": event_list, "version": chosen, "dataSize": size, "dataPreview": preview,
            "isDataCut": size > preview.len() as u64,
        }))
    }

    pub fn item_data_of(&self, store: &Store, key: &str, version_id: Option<&str>) -> Result<Value> {
        let key = self.item_key(store, key)?;
        store.workspace.data_of_version(&self.k(&key), version_id)
    }

    /// what the entry keeps of an item, read again from its head: after the head moved or a version left
    fn item_summary_refresh(&self, store: &mut Store, key: &str) -> Result<()> {
        let doc = store.workspace.data(&self.k(key))?.unwrap_or_else(|| json!({}));
        let count = store.workspace.version_count(&self.k(key));
        if name_list_label(key).is_some() {
            return self.meta_set(store, &[(key, json!({ "time": doc.get("time").cloned().unwrap_or(Value::Null), "count": list_at(&doc, "itemList").len() }))]);
        }
        let mut by_id = self.metadata(store)?.get("canvasById").and_then(Value::as_object).cloned().unwrap_or_default();
        by_id.insert(text_of(&doc["id"]), Known::canvas_summary(&doc, count));
        let name = text_of(&doc["name"]);
        if store.workspace.record(&self.k(key)).is_some_and(|record| record.name != name) {
            store.workspace.meta_set(&self.k(key), Some(&name), None)?;
        }
        self.meta_set(store, &[("canvasById", Value::Object(by_id))])
    }

    /// what the entry keeps of this database (its name lists, its canvases) made again from the heads of its items:
    /// after its items were written by something else than a reading (a file imported or opened as External)
    pub fn summary_rebuild(&self, store: &mut Store) -> Result<()> {
        self.meta_set(store, &[(KIND_TABLE_LIST, Value::Null), (KIND_CHOICE_LIST, Value::Null), ("canvasById", Value::Null)])?;
        for kind in [KIND_TABLE_LIST, KIND_CHOICE_LIST] {
            if store.workspace.has(&self.k(kind)) {
                self.item_summary_refresh(store, kind)?;
            }
        }
        let prefix = self.k("canvas.");
        let key_list: Vec<String> = store.workspace.records(Some(KIND_CANVAS)).iter().filter(|one| one.key.starts_with(&prefix)).map(|one| one.key[self.id.len() + 1..].to_string()).collect();
        for key in key_list {
            self.item_summary_refresh(store, &key)?;
        }
        Ok(())
    }

    pub fn item_head_set(&self, store: &mut Store, key: &str, version_id: &str) -> Result<Vec<Value>> {
        let key = self.item_key(store, key)?;
        version_rule_check(store, &self.k(&key), version_id, false)?;
        store.workspace.head_set(&self.k(&key), version_id)?;
        self.item_summary_refresh(store, &key)?;
        self.item_version_list(store, &key)
    }

    pub fn item_version_remove(&self, store: &mut Store, key: &str, version_id: &str) -> Result<Vec<Value>> {
        let key = self.item_key(store, key)?;
        version_rule_check(store, &self.k(&key), version_id, true)?;
        store.workspace.version_remove(&self.k(&key), version_id)?;
        self.item_summary_refresh(store, &key)?;
        self.item_version_list(store, &key)
    }

    /// a canvas of a person: empty, or with tables read from the database now
    pub fn canvas_create(&self, store: &mut Store, name: &str, description: &str, table_list: &[String]) -> Result<Value> {
        let name = if name.trim().is_empty() {
            let taken: Vec<String> = self.canvas_summary_list(store)?.iter().map(|one| text_or(one.get("name"))).collect();
            dmt_core::resource::name_default("Canvas", &taken)
        } else {
            name.trim().to_string()
        };
        let doc = json!({
            "id": id_new(), "name": name, "description": description, "origin": "user", "action": null, "time": null, "timeCreated": time_now(), "source": null,
            "schema": schema_empty(), "tableTime": {}, "diagram": null, "isSystemColumnShown": false, "changeList": [],
        });
        let mut wanted: Vec<String> = Vec::new();
        for one in table_list {
            if !wanted.contains(one) {
                wanted.push(one.clone());
            }
        }
        let doc = self.table_merge(store, &doc, &wanted)?;
        self.canvas_write(store, &doc, "made")
    }

    pub fn canvas_update(&self, store: &mut Store, canvas_id: &str, patch: &[(&str, Option<Value>)]) -> Result<Value> {
        let mut doc = self.canvas_doc(store, canvas_id)?;
        for (key, value) in patch {
            if let Some(value) = value.as_ref().filter(|one| !one.is_null()) {
                doc[*key] = value.clone();
            }
        }
        if text_or(doc.get("name")).trim().is_empty() {
            return Err(invalid("a canvas has a name"));
        }
        self.canvas_write(store, &doc, "named")
    }

    pub fn canvas_remove(&self, store: &mut Store, canvas_id: &str) -> Result<()> {
        self.canvas_doc(store, canvas_id)?;
        store.workspace.remove(&self.k(&canvas_key(canvas_id)))?;
        let mut by_id = self.metadata(store)?.get("canvasById").and_then(Value::as_object).cloned().unwrap_or_default();
        by_id.shift_remove(canvas_id);
        self.meta_set(store, &[("canvasById", Value::Object(by_id))])
    }

    /// a copy a person may change: of a canvas of their own, or of what a scan made
    pub fn canvas_duplicate(&self, store: &mut Store, canvas_id: &str, name: &str) -> Result<Value> {
        let doc = self.canvas_doc(store, canvas_id)?;
        let shown = { let said = text_or(doc.get("name")); if said.is_empty() { canvas_id.to_string() } else { said } };
        let name = if name.trim().is_empty() { format!("{shown} (copy)") } else { name.trim().to_string() };
        let mut copy = doc.as_object().cloned().unwrap_or_default();
        copy.insert("id".into(), json!(id_new()));
        copy.insert("name".into(), json!(name));
        copy.insert("origin".into(), json!("user"));
        copy.insert("action".into(), Value::Null);
        copy.insert("timeCreated".into(), json!(time_now()));
        copy.insert("changeList".into(), json!([]));
        copy.shift_remove("isExample");
        self.canvas_write(store, &Value::Object(copy), &format!("copied from {shown}"))
    }

    pub fn canvas_user_require(&self, store: &Store, canvas_id: &str) -> Result<Value> {
        let doc = self.canvas_doc(store, canvas_id)?;
        if doc.get("origin").and_then(Value::as_str) != Some("user") {
            return Err(invalid(format!(
                "{} was made by the action {} and is not changed by hand: run the action again, or duplicate it",
                doc.get("name").map(dmt_base::value::py_str).unwrap_or_else(|| "None".into()),
                doc.get("action").map(dmt_base::value::py_str).unwrap_or_else(|| "None".into())
            )));
        }
        Ok(doc)
    }

    pub(crate) fn table_keep(doc: &Value, keep_list: &[String]) -> Value {
        let schema = doc.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(schema_empty);
        let table_list: Vec<Value> = list_at(&schema, "tableList").iter().filter(|table| keep_list.contains(&text_of(&table["logical"]))).cloned().collect();
        let choice_by = by_name(list_at(&schema, "choiceList"), "name");
        let many_by = by_name(list_at(&schema, "relationshipManyToManyList"), "schema");
        let mut out = doc.clone();
        out["schema"] = schema_tidy(&table_list, &choice_by, &many_by, false);
        out["tableTime"] = Value::Object(doc.get("tableTime").and_then(Value::as_object).into_iter().flatten().filter(|(logical, _)| keep_list.contains(logical)).map(|(key, value)| (key.clone(), value.clone())).collect());
        out
    }

    pub fn canvas_table_remove(&self, store: &mut Store, canvas_id: &str, logical_list: &[String]) -> Result<Value> {
        let doc = self.canvas_user_require(store, canvas_id)?;
        let keep: Vec<String> = list_at(&doc["schema"], "tableList").iter().map(|table| text_of(&table["logical"])).filter(|logical| !logical_list.contains(logical)).collect();
        self.canvas_write(store, &Known::table_keep(&doc, &keep), &format!("took off {}", logical_list.join(", ")))
    }

    /// how a canvas of a person is drawn, and with table_list the tables it still holds
    pub fn canvas_save(&self, store: &mut Store, canvas_id: &str, diagram: Option<&Value>, table_list: Option<&[String]>) -> Result<Value> {
        let mut doc = self.canvas_user_require(store, canvas_id)?;
        if diagram.is_some_and(|one| !one.is_object() && !one.is_null()) {
            return Err(invalid("the drawing of a canvas is a diagram: { nodes, connections }"));
        }
        if let Some(table_list) = table_list {
            doc = Known::table_keep(&doc, table_list);
        }
        doc["diagram"] = diagram.cloned().unwrap_or(Value::Null);
        self.canvas_write(store, &doc, "drawing saved")
    }

    // ---------- scans
    /// the scans, each with what it made last
    pub fn action_list(&self, store: &Store) -> Result<Vec<Value>> {
        let summary_list = self.canvas_summary_list(store)?;
        let mut canvas_by_action: Vec<(String, Value)> = Vec::new();
        for one in summary_list.iter().filter(|one| one.get("origin").and_then(Value::as_str) == Some("action")) {
            put_last(&mut canvas_by_action, one.get("action").map(text_of).unwrap_or_else(|| "None".into()), one.clone());
        }
        let found_of = |action_id: &str| canvas_by_action.iter().find(|(one, _)| one == action_id).map(|(_, canvas)| canvas.clone());
        let mut out = Vec::new();
        for action in scan_action_list() {
            let action_id = text_of(&action["id"]);
            let product_kind = text_of(&action["product"]);
            let mut product = Value::Null;
            if product_kind == KIND_CANVAS {
                if let Some(found) = found_of(&action_id) {
                    product = json!({ "kind": KIND_CANVAS, "id": found["id"], "name": found["name"], "time": found.get("time").cloned().unwrap_or(Value::Null),
                                      "count": found.get("tableCount").cloned().unwrap_or(Value::Null), "versionCount": found.get("versionCount").cloned().unwrap_or(Value::Null) });
                }
            } else {
                let summary = self.name_list_summary(store, &product_kind)?;
                if truthy(summary.get("time")) {
                    let mut said = json!({ "kind": product_kind, "name": action["label"] });
                    for (key, value) in summary.as_object().into_iter().flatten() {
                        said[key.as_str()] = value.clone();
                    }
                    product = said;
                }
            }
            let mut one = action.as_object().cloned().unwrap_or_default();
            one.insert("productKind".into(), json!(product_kind));
            one.insert("product".into(), product);
            if product_kind != KIND_CANVAS {
                if let Some(found) = found_of(&action_id) {
                    one.insert("canvas".into(), json!({ "id": found["id"], "name": found["name"], "time": found.get("time").cloned().unwrap_or(Value::Null), "versionCount": found.get("versionCount").cloned().unwrap_or(Value::Null) }));
                }
            }
            out.push(Value::Object(one));
        }
        Ok(out)
    }

    /// one table with its columns, its option sets and its relationships: as it was read last, or, when it never
    /// was (or is_live), read from the database now and kept nowhere
    pub fn table_read(&self, store: &Store, logical: &str, is_live: bool) -> Result<Value> {
        let known = if is_live { None } else { Some(reading_active(&store.workspace, &self.id)?) };
        let found = known.as_ref().and_then(|known| Index::new(&known["schema"]).table(logical).cloned());
        let (schema, table, time_read, is_live) = match (found, &known) {
            (Some(table), Some(known)) => (known["schema"].clone(), table, known["tableTime"].get(logical).cloned().unwrap_or(Value::Null), false),
            _ => {
                let wanted = vec![logical.to_string()];
                let (schema, _) = self.live(store, &|driver, progress| driver.schema_read(Some(&wanted), progress), &mut |_| {})?;
                let Some(table) = Index::new(&schema).table(logical).cloned() else {
                    return Err(not_found(format!("the database has no table {logical} (any more): read the table names again")));
                };
                (schema, table, json!(time_now()), true)
            }
        };
        let index = Index::new(&schema);
        let mut name_list: Vec<Value> = Vec::new();
        for column in list_at(&table, "columnList") {
            let name = column.get("choice").cloned().unwrap_or(Value::Null);
            if !name_list.contains(&name) {
                name_list.push(name);
            }
        }
        let choice_list: Vec<Value> = name_list.iter().filter_map(|name| name.as_str().and_then(|name| index.choice(name)).cloned()).collect();
        let relationship_list: Vec<Value> = list_at(&schema, "relationshipManyToManyList")
            .iter()
            .filter(|rel| ["table1", "table2", "intersect"].iter().any(|key| rel.get(*key).and_then(Value::as_str) == Some(logical)))
            .cloned()
            .collect();
        Ok(json!({ "table": table, "choiceList": choice_list, "relationshipList": relationship_list, "timeRead": time_read, "isLive": is_live }))
    }

    /// a canvas with what it draws (canvas_view); table_scope, choice_scope: scopes narrowing it to what is of
    /// concern
    pub fn canvas_view(&self, store: &Store, canvas_id: &str, schema_table_set: &[String], version: Option<&str>, table_scope: Option<&Value>, choice_scope: Option<&Value>) -> Result<Value> {
        let key = self.k(&canvas_key(canvas_id));
        let version_list = store.workspace.version_list(&key);
        if let Some(version) = version {
            if !version_list.iter().any(|one| one["versionId"] == version) {
                return Err(not_found(format!("the canvas {canvas_id} has no version {version}")));
            }
        }
        let doc = match version {
            Some(version) => self.item_data_of(store, &canvas_key(canvas_id), Some(version))?,
            None => self.canvas_doc(store, canvas_id)?,
        };
        let mut doc = doc;
        let mut concern = Value::Null;
        let mut problem_list = json!([]);
        let (table_scope, choice_scope) = (table_scope.filter(|one| truthy(Some(one))), choice_scope.filter(|one| truthy(Some(one))));
        if table_scope.is_some() || choice_scope.is_some() {
            let held = |reference: Option<Value>| -> Option<Value> {
                reference.map(|mut one| {
                    if truthy(one.get("scope")) && !truthy(one.get("holder")) {
                        one["holder"] = json!(self.id);
                    }
                    one
                })
            };
            let table_ref = held(dmt_core::scope::scope_ref_check(table_scope, "table")?);
            let choice_ref = held(dmt_core::scope::scope_ref_check(choice_scope, "choice")?);
            let reading = json!({ "schema": doc.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(schema_empty), "tableTime": doc.get("tableTime").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})) });
            let scoped = dmt_core::scope::reading_scoped(store, &reading, table_ref.as_ref(), choice_ref.as_ref())?;
            doc["schema"] = scoped["schema"].clone();
            doc["tableTime"] = scoped["tableTime"].clone();
            concern = scoped["concern"].clone();
            problem_list = scoped["problemList"].clone();
        }
        let head = version_list.iter().find(|one| truthy(one.get("isHead"))).cloned();
        let shown = match version {
            Some(version) => version_list.iter().find(|one| one["versionId"] == version).cloned(),
            None => head,
        };
        let is_choice_all = doc.get("action").and_then(Value::as_str).is_some_and(|action| CHOICE_ALL_ACTION_SET.contains(&action)) && (table_scope.is_none() || choice_scope.is_some());
        let db = self.id.clone();
        let index = Index::new(doc.get("schema").unwrap_or(&Value::Null));
        let name_by = self.table_name_by_logical(store)?;
        let name_of = |logical: &str| name_by.iter().find(|(one, _)| one == logical).map(|(_, name)| name.clone());
        let present: Vec<String> = index.table_list.iter().map(|(logical, _)| logical.clone()).collect();
        let key_by_logical: Vec<(String, String)> = present.iter().map(|logical| (logical.clone(), format!("canvas.{db}.table.{logical}"))).collect();
        let mut choice_needed: Vec<(String, Value)> = Vec::new();
        let skip: &[&str] = if truthy(doc.get("isSystemColumnShown")) { &[] } else { &SYSTEM_COLUMN_SKIP };
        let table_time = doc.get("tableTime").cloned().unwrap_or_else(|| json!({}));
        let (mut item_list, mut table_list) = (Vec::new(), Vec::new());
        let mut external: Vec<(String, Value)> = Vec::new();
        for (logical, key) in &key_by_logical {
            let data = table_item_build(&index, logical, &db, &key_by_logical, &mut choice_needed, skip, &name_of);
            item_list.push(json!({ "key": key, "kind": "schema-table", "name": data["name"], "path": format!("/canvas/schema/{db}/table/{logical}"), "data": data }));
            table_list.push(json!({
                "logical": logical, "name": data["name"], "columnCount": list_at(&data, "columnList").len(), "timeRead": table_time.get(logical).cloned().unwrap_or(Value::Null),
                "isInPlan": schema_table_set.contains(logical),
            }));
            for column in list_at(&data, "columnList") {
                if let Some(lookup) = column.get("lookupTable").filter(|one| truthy(Some(one))) {
                    let lookup = text_of(lookup);
                    if !external.iter().any(|(one, _)| *one == lookup) {
                        let name = column.get("lookupTableName").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| lookup.clone());
                        let is_in = if name_by.is_empty() { true } else { name_by.iter().any(|(one, _)| *one == lookup) };
                        external.push((lookup.clone(), json!({ "logical": lookup, "name": name, "isInDatabase": is_in })));
                    }
                }
            }
        }
        // a whole scan, or a scan of option sets, holds option sets no column of its tables uses: drawn too
        if is_choice_all {
            for (name, choice) in &index.choice_list {
                let key = format!("canvas.{db}.choice.{name}");
                if !choice_needed.iter().any(|(one, _)| *one == key) {
                    choice_needed.push((key, choice.clone()));
                }
            }
        }
        for (key, choice) in &choice_needed {
            let name = if truthy(choice.get("displayName")) { choice["displayName"].clone() } else { choice["name"].clone() };
            item_list.push(json!({ "key": key, "kind": "schema-choice", "name": name, "path": format!("/canvas/schema/{db}/choice/{}", text_of(&choice["name"])), "data": choice_item_build(choice, &db) }));
        }
        let mut meta = Map::new();
        for key in ["id", "name", "description", "origin", "action", "time", "timeCreated", "source", "isSystemColumnShown"] {
            meta.insert(key.into(), doc.get(key).cloned().unwrap_or(Value::Null));
        }
        meta.insert("isExample".into(), json!(self.is_example));
        meta.insert("database".into(), json!(self.id));
        meta.insert("tableCount".into(), json!(present.len()));
        meta.insert("choiceCount".into(), json!(choice_needed.len()));
        let shown = shown.unwrap_or(Value::Null);
        let reading = json!({
            "versionId": shown.get("versionId").cloned().unwrap_or(Value::Null), "isHead": version.is_none() || truthy(shown.get("isHead")), "time": doc.get("time").cloned().unwrap_or(Value::Null),
            "versionTime": shown.get("time").cloned().unwrap_or(Value::Null), "note": text_or(shown.get("note")),
        });
        external.sort_by(|a, b| a.0.cmp(&b.0));
        let mut out = json!({
            "canvas": meta, "database": self.database, "itemList": item_list, "tableList": table_list, "externalList": external.into_iter().map(|(_, one)| one).collect::<Vec<_>>(),
            "diagram": doc.get("diagram").cloned().unwrap_or(Value::Null), "changeList": doc.get("changeList").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!([])),
            "versionList": version_list, "reading": reading,
        });
        if truthy(Some(&concern)) {
            out["concern"] = concern;
        }
        out["problemList"] = problem_list;
        Ok(out)
    }
}

fn relpath(path: &Path, root: &Path) -> String {
    match path.strip_prefix(root) {
        Ok(rest) => rest.to_string_lossy().into_owned(),
        Err(_) => path.to_string_lossy().into_owned(),
    }
}

fn by_name(list: &[Value], key: &str) -> Vec<(String, Value)> {
    let mut out: Vec<(String, Value)> = Vec::new();
    for one in list {
        put_last(&mut out, text_of(&one[key]), one.clone());
    }
    out
}

/// a schema of these tables: the option sets they use (every one given, for a whole scan), the relationships
/// between them
pub fn schema_tidy(table_list: &[Value], choice_by: &[(String, Value)], many_by: &[(String, Value)], is_choice_all: bool) -> Value {
    let used: Vec<String> = table_list.iter().flat_map(|table| list_at(table, "columnList").iter().filter(|column| truthy(column.get("choice"))).map(|column| text_of(&column["choice"]))).collect();
    let logical_set: Vec<String> = table_list.iter().map(|table| text_of(&table["logical"])).collect();
    let mut tables = table_list.to_vec();
    tables.sort_by_key(|one| text_of(&one["logical"]));
    let mut choices: Vec<Value> = choice_by.iter().filter(|(name, _)| is_choice_all || used.contains(name)).map(|(_, choice)| choice.clone()).collect();
    choices.sort_by_key(|one| text_of(&one["name"]));
    let mut many: Vec<Value> = many_by
        .iter()
        .filter(|(_, rel)| {
            let in_set = |key: &str| rel.get(key).and_then(Value::as_str).is_some_and(|one| logical_set.iter().any(|logical| logical == one));
            in_set("intersect") || (in_set("table1") && in_set("table2"))
        })
        .map(|(_, rel)| rel.clone())
        .collect();
    many.sort_by_key(|one| text_of(&one["schema"]));
    json!({ "format": SCHEMA_FORMAT, "tableList": tables, "choiceList": choices, "relationshipManyToManyList": many })
}

/// the canvases of every database of a project
pub fn canvas_list_all(store: &Store) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for database in store.database_list()? {
        out.extend(Known::open(store, &text_of(&database["id"]))?.canvas_summary_list(store)?);
    }
    Ok(out)
}

pub fn hash_of(schema: &Value) -> String {
    schema_hash(schema)
}
