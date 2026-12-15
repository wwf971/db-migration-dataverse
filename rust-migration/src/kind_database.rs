//! The database as a resource of the framework (doc/dmt_core_resource.md#one-api; python's `dmt/kind/core_database.py`,
//! answer for answer): what was read of it answered as items, each of a type, so whatever takes a table scan result, an
//! option set scan result or a scope finds it by type. It keeps its data its own way (reading.rs, the scopes of
//! dmt_core): this is what it answers. What was done on it (its scans) is what Activity keeps of it.
//!
//! ```text
//! item id                    type
//! canvas.{id}                dmt.table-scan/1 (the canvas of a scan of tables) | dmt.canvas/1 (any other canvas)
//! table-list                 dmt.table-name-list/1
//! choice-list                dmt.option-set-scan/1
//! scope.{id}                 dmt.table-scope/1 | dmt.option-set-scope/1
//! ```

use std::cell::RefCell;

use serde_json::{Value, json};

use dmt_base::error::{Result, not_found};
use dmt_base::value::{text_at, truthy};
use dmt_core::kind_resource::{Resource, activity_execution_list, activity_made_by, activity_remove_refused, kind_implement};
use dmt_core::resource::Store;
use dmt_core::scope::ScopeStore;

use crate::reading::{Known, scan_action_list};

const TABLE_SCAN_ACTION_LIST: [&str; 5] = ["scan-all", "scan-custom", "scan-system", "scan-intersect", "scan-plan"];
const TYPE_TABLE_SCAN: &str = "dmt.table-scan/1";
const TYPE_CANVAS: &str = "dmt.canvas/1";
const TYPE_TABLE_NAME_LIST: &str = "dmt.table-name-list/1";
const TYPE_OPTION_SET_SCAN: &str = "dmt.option-set-scan/1";
const TYPE_TABLE_SCOPE: &str = "dmt.table-scope/1";
const TYPE_OPTION_SET_SCOPE: &str = "dmt.option-set-scope/1";

struct DatabaseResource {
    known: Known,
    kind_id: String,
    made: RefCell<Option<Vec<(String, String)>>>,
}

fn database_list(store: &Store, kind: &Value) -> Result<Vec<Value>> {
    Ok(store
        .database_list()?
        .iter()
        .map(|one| json!({ "kind": kind["id"], "id": one["id"], "name": Some(text_at(one, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(one, "id")) }))
        .collect())
}

fn database_open(store: &Store, kind: &Value, id: &str) -> Result<Box<dyn Resource>> {
    Ok(Box::new(DatabaseResource { known: Known::open(store, id)?, kind_id: text_at(kind, "id").to_string(), made: RefCell::new(None) }))
}

/// the parameters a version of the option sets was scanned with, at the end of its note (-all-cols); None: none said
fn choice_scan_param_of_note(note: &str) -> Option<Value> {
    let note = note.trim();
    for scope in ["global", "all"] {
        for (column, is_column) in [("cols", true), ("nocols", false)] {
            if note.ends_with(&format!("-{scope}-{column}")) {
                return Some(json!({ "scope": scope, "columns": is_column }));
            }
        }
    }
    None
}

/// the item a scan gave: the canvas its reply links to, else the name list of its action
fn item_made(request: &Value, reply: &Value) -> Vec<String> {
    let mut out = Vec::new();
    for block in reply["content"].as_array().into_iter().flatten() {
        if text_at(block, "name") != "resource-link" {
            continue;
        }
        let path = block.get("data").map(|data| text_at(data, "path")).unwrap_or("");
        let part: Vec<&str> = path.split('/').collect();
        if part.len() == 5 && part[1] == "database" && part[3] == "canvas" {
            out.push(format!("canvas.{}", part[4]));
        }
    }
    let action = request.get("param").map(|param| text_at(param, "action")).unwrap_or("");
    if out.is_empty() && text_at(request, "kind") == "database.scan" && (action == "scan-table-list" || action == "scan-choice-list") {
        out.push(if action == "scan-table-list" { "table-list".into() } else { "choice-list".into() });
    }
    out
}

/// a scan is named as its own menu names it (Scan: every table)
fn label_of(request: &Value) -> String {
    if text_at(request, "kind") != "database.scan" {
        return String::new();
    }
    let action = request.get("param").map(|param| text_at(param, "action")).unwrap_or("");
    scan_action_list().into_iter().find(|one| text_at(one, "id") == action).map(|one| text_at(&one, "label").to_string()).unwrap_or_default()
}

impl DatabaseResource {
    fn path(&self) -> String {
        format!("/database/{}", self.known.id)
    }

    fn hash_of(&self, store: &Store, key: &str) -> String {
        self.known.item_version_list(store, key).ok().into_iter().flatten().find(|one| truthy(one.get("isHead"))).map(|one| text_at(&one, "hash").to_string()).unwrap_or_default()
    }

    fn made_by(&self, store: &Store, item_id: &str) -> Option<String> {
        if self.made.borrow().is_none() {
            let found = activity_made_by(store, &self.path(), item_made).unwrap_or_default();
            *self.made.borrow_mut() = Some(found);
        }
        self.made.borrow().as_ref().and_then(|list| list.iter().find(|(id, _)| id == item_id).map(|(_, execution)| execution.clone()))
    }

    /// what a scan made says the run that last made it (as long as Activity keeps it); a canvas of a person, a person
    fn origin_of(&self, store: &Store, item_id: &str, is_scan: bool) -> Value {
        match self.made_by(store, item_id).filter(|_| is_scan) {
            Some(made) => json!({ "by": "execution", "execution": made, "output": "result" }),
            None if is_scan => json!({ "by": "before" }),
            None => json!({ "by": "person" }),
        }
    }

    fn scope_list(&self, store: &Store) -> Vec<Value> {
        ScopeStore::open(store, &self.known.id).and_then(|scopes| scopes.list(store, None)).unwrap_or_default()
    }
}

impl Resource for DatabaseResource {
    fn reference(&self) -> Value {
        json!({ "kind": self.kind_id, "id": self.known.id, "name": self.known.label() })
    }

    fn item_list(&self, store: &Store, type_ref: Option<&str>) -> Result<Vec<Value>> {
        let mut out = Vec::new();
        let asked = |said: &str| type_ref.is_none_or(|type_ref| type_ref == said);
        if type_ref.is_none_or(|type_ref| type_ref == TYPE_TABLE_SCAN || type_ref == TYPE_CANVAS) {
            for one in self.known.canvas_summary_list(store)? {
                let is_action = text_at(&one, "origin") == "action";
                let is_scan = is_action && TABLE_SCAN_ACTION_LIST.contains(&text_at(&one, "action"));
                let said = if is_scan { TYPE_TABLE_SCAN } else { TYPE_CANVAS };
                if !asked(said) {
                    continue;
                }
                let key = format!("canvas.{}", text_at(&one, "id"));
                let time = [text_at(&one, "time"), text_at(&one, "timeCreated")].into_iter().find(|time| !time.is_empty()).unwrap_or("");
                out.push(json!({
                    "id": key, "type": said, "name": Some(text_at(&one, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(&one, "id")), "time": time,
                    "origin": self.origin_of(store, &key, is_action), "hash": self.hash_of(store, &key),
                    "summary": { "tableCount": one.get("tableCount").cloned().unwrap_or(Value::Null), "choiceCount": one.get("choiceCount").cloned().unwrap_or(Value::Null) },
                }));
            }
        }
        for (kind, said, label) in [("table-list", TYPE_TABLE_NAME_LIST, "Table names"), ("choice-list", TYPE_OPTION_SET_SCAN, "Option sets")] {
            if !asked(said) {
                continue;
            }
            let summary = self.known.name_list_summary(store, kind)?;
            if truthy(summary.get("time")) {
                let mut kept = json!({ "count": summary.get("count").cloned().unwrap_or(Value::Null) });
                if kind == "choice-list" {
                    // of the option sets, what the head was scanned with (global only or with the local ones, with their columns or not)
                    if let Some(scan) = self.item_version_list(store, kind).into_iter().find(|one| truthy(one.get("isHead"))).and_then(|one| one.get("scan").cloned()) {
                        kept["scan"] = scan;
                    }
                }
                out.push(json!({ "id": kind, "type": said, "name": label, "time": summary["time"], "origin": self.origin_of(store, kind, true), "hash": self.hash_of(store, kind), "summary": kept }));
            }
        }
        if type_ref.is_none_or(|type_ref| type_ref == TYPE_TABLE_SCOPE || type_ref == TYPE_OPTION_SET_SCOPE) {
            for one in self.scope_list(store) {
                let said = if text_at(&one, "type") == "table" { TYPE_TABLE_SCOPE } else { TYPE_OPTION_SET_SCOPE };
                if !asked(said) {
                    continue;
                }
                let from = one.get("from").filter(|from| from.is_object() && truthy(from.get("holder")));
                let origin = match from {
                    Some(from) => json!({ "by": "copy", "from": from }),
                    None => json!({ "by": "person" }),
                };
                out.push(json!({
                    "id": format!("scope.{}", text_at(&one, "id")), "type": said, "name": Some(text_at(&one, "name")).filter(|name| !name.is_empty()).unwrap_or(text_at(&one, "id")),
                    "time": text_at(&one, "timeCreated"), "origin": origin, "summary": { "itemCount": one.get("itemCount").cloned().unwrap_or(Value::Null) },
                }));
            }
        }
        Ok(out)
    }

    fn item_find(&self, store: &Store, item_id: &str) -> Result<Option<Value>> {
        let Some(mut found) = self.item_list(store, None)?.into_iter().find(|one| text_at(one, "id") == item_id) else { return Ok(None) };
        if !truthy(found.get("hash")) {
            // an item without versions of its own: its content says whether it changed
            found["hash"] = json!(dmt_core::fileio::hash_data(&self.item_read(store, item_id, "")?));
        }
        Ok(Some(found))
    }

    fn item_read(&self, store: &Store, item_id: &str, version: &str) -> Result<Value> {
        if let Some(scope_id) = item_id.strip_prefix("scope.") {
            return ScopeStore::open(store, &self.known.id)?.get(store, scope_id, None);
        }
        if item_id.starts_with("canvas.") || item_id == "table-list" || item_id == "choice-list" {
            // a scan result is still a version of the canvas of its scan: a reference may name one
            if !version.is_empty() && !self.item_version_has(store, item_id, version) {
                return Err(not_found(format!("{} keeps no version {version} of {item_id} any more", self.known.label())));
            }
            let data = self.known.item_data_of(store, item_id, Some(version).filter(|said| !said.is_empty()))?;
            if data.is_null() {
                return Err(not_found(format!("{} holds no {item_id}", self.known.label())));
            }
            return Ok(data);
        }
        Err(not_found(format!("{} holds no item {item_id}", self.known.label())))
    }

    /// a scan result is still a version of the item of its scan: each version, the newest first; of the option sets,
    /// with what each was scanned with (scan: { scope, columns })
    fn item_version_list(&self, store: &Store, item_id: &str) -> Vec<Value> {
        if !(item_id.starts_with("canvas.") || item_id == "table-list" || item_id == "choice-list") {
            return Vec::new();
        }
        let Ok(found) = self.known.item_version_list(store, item_id) else { return Vec::new() };
        let mut out: Vec<Value> = found
            .iter()
            .map(|one| {
                let mut said = json!({ "version": text_at(one, "versionId"), "time": text_at(one, "time"), "isHead": truthy(one.get("isHead")) });
                if item_id == "choice-list" {
                    // a version saved before a scan said its parameters: the global sets, without their columns
                    said["scan"] = choice_scan_param_of_note(text_at(one, "note")).unwrap_or_else(|| json!({ "scope": "global", "columns": false }));
                }
                said
            })
            .collect();
        out.sort_by(|a, b| (text_at(b, "time"), text_at(b, "version")).cmp(&(text_at(a, "time"), text_at(a, "version"))));
        out
    }

    fn execution_list(&self, store: &Store) -> Result<Vec<Value>> {
        activity_execution_list(store, self, &self.path(), Some(item_made), Some(label_of))
    }

    fn execution_remove(&self, _store: &Store, _execution_id: &str) -> Result<String> {
        Err(activity_remove_refused("database"))
    }
}

pub fn kind_register() {
    kind_implement("database", database_list, database_open);
}
