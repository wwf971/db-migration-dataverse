//! The migration order of tables (`dmt/schema/mig_table_order.py`, doc/dmt_core_database.md#the-migration-order-of-tables):
//! in which order the tables of a database can be migrated, told from what was read of them. A table comes
//! after every table its columns look up; tables reaching each other are a cycle, some lookups of it deferred;
//! the groups with nothing left to wait for stand at level 0.
//!
//! `table_order_compute` is pure; `TableOrderStore` keeps results under their database (`{db}.table-order.{id}`).

use std::collections::{BTreeMap, HashMap, HashSet};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_of, truthy};
use dmt_core::ids::{id_new, time_now};
use dmt_core::resource::{Store, name_default};
use dmt_core::schema::{SYSTEM_COLUMN_REASON, is_lookup_type, reading_active};
use dmt_core::workspace::{Put, PutMode};

use crate::reading::Known;

pub const KIND_TABLE_ORDER: &str = "table-order";
const TABLE_ORDER_FORMAT: &str = "dmt.table-order/1";

type EdgeBy = BTreeMap<(String, String), Vec<Value>>;

fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// the lookups between the tables given, by (table, table looked up), and the tables looked up that are not
/// among them
fn edge_list_of(table_list: &[Value], many_to_many_list: &[Value]) -> (EdgeBy, Vec<(String, Value)>) {
    let table_set: HashSet<String> = table_list.iter().map(|table| text_of(&table["logical"])).collect();
    let mut edge_by: EdgeBy = BTreeMap::new();
    let mut external: Vec<(String, Value)> = Vec::new();
    let mut add = |source: &str, target: &str, column: Value| {
        if table_set.contains(target) {
            edge_by.entry((source.to_string(), target.to_string())).or_default().push(column);
        } else {
            let at = match external.iter().position(|(one, _)| one == target) {
                Some(at) => at,
                None => {
                    external.push((target.to_string(), json!({ "logical": target, "byList": [], "columnList": [] })));
                    external.len() - 1
                }
            };
            let one = &mut external[at].1;
            if !list_at(one, "byList").iter().any(|by| by == source) {
                one["byList"].as_array_mut().map(|list| list.push(json!(source)));
            }
            let mut said = json!({ "table": source });
            for (key, value) in column.as_object().into_iter().flatten() {
                said[key.as_str()] = value.clone();
            }
            one["columnList"].as_array_mut().map(|list| list.push(said));
        }
    };
    let relation_by: Vec<(String, Value)> = many_to_many_list.iter().map(|rel| (rel.get("intersect").map(text_of).unwrap_or_else(|| "None".into()), rel.clone())).collect();
    for table in table_list {
        let logical = text_of(&table["logical"]);
        for column in list_at(table, "columnList") {
            let column_logical = text_of(&column["logical"]);
            if !column.get("type").and_then(Value::as_str).is_some_and(is_lookup_type) || SYSTEM_COLUMN_REASON.iter().any(|(one, _)| *one == column_logical) {
                continue;
            }
            for target in list_at(column, "targetList") {
                add(&logical, &text_of(target), json!({ "logical": column_logical, "name": text_or(column.get("name")), "isRequired": truthy(column.get("isRequired")) }));
            }
        }
        // the table of an N:N relationship holds two ids: it refers to the two tables it joins
        if let Some((_, rel)) = relation_by.iter().rev().find(|(one, _)| *one == logical) {
            for (target, column) in [(rel.get("table1"), rel.get("column1")), (rel.get("table2"), rel.get("column2"))] {
                if let Some(target) = target.filter(|one| truthy(Some(one))) {
                    add(&logical, &text_of(target), json!({ "logical": text_or(column), "name": "", "isRequired": true, "isManyToMany": true }));
                }
            }
        }
    }
    (edge_by, external)
}

/// the strongly connected components of a graph (Tarjan, without recursion), each coming out after every
/// component it reaches
fn component_list(node_list: &[String], next_by: &HashMap<String, Vec<String>>) -> Vec<Vec<String>> {
    let mut index_of: HashMap<String, usize> = HashMap::new();
    let mut low: HashMap<String, usize> = HashMap::new();
    let mut on_stack: HashSet<String> = HashSet::new();
    let mut stack: Vec<String> = Vec::new();
    let mut out: Vec<Vec<String>> = Vec::new();
    let mut counter = 0;
    let empty = Vec::new();
    for root in node_list {
        if index_of.contains_key(root) {
            continue;
        }
        let mut work: Vec<(String, usize)> = vec![(root.clone(), 0)];
        while let Some((node, mut at)) = work.pop() {
            if at == 0 {
                index_of.insert(node.clone(), counter);
                low.insert(node.clone(), counter);
                counter += 1;
                stack.push(node.clone());
                on_stack.insert(node.clone());
            }
            let following = next_by.get(&node).unwrap_or(&empty);
            let mut descended = false;
            while at < following.len() {
                let other = following[at].clone();
                at += 1;
                if !index_of.contains_key(&other) {
                    work.push((node.clone(), at));
                    work.push((other, 0));
                    descended = true;
                    break;
                }
                if on_stack.contains(&other) {
                    let value = low[&node].min(index_of[&other]);
                    low.insert(node.clone(), value);
                }
            }
            if descended {
                continue;
            }
            if low[&node] == index_of[&node] {
                let mut component = Vec::new();
                loop {
                    let top = stack.pop().unwrap_or_default();
                    on_stack.remove(&top);
                    let is_node = top == node;
                    component.push(top);
                    if is_node {
                        break;
                    }
                }
                out.push(component);
            }
            if let Some((parent, _)) = work.last() {
                let value = low[parent].min(low[&node]);
                low.insert(parent.clone(), value);
            }
        }
    }
    out
}

/// the tables of a cycle in an order they can be written in, and the lookups deferred for it
fn cycle_order(member_list: &[String], edge_by: &EdgeBy) -> (Vec<String>, Vec<(String, String)>) {
    let mut sorted_member = member_list.to_vec();
    sorted_member.sort();
    let mut placed: Vec<String> = Vec::new();
    let mut deferred: Vec<(String, String)> = Vec::new();
    let mut rest = sorted_member.clone();
    while !rest.is_empty() {
        let cost = |table: &String| {
            let waiting: Vec<(String, String)> = sorted_member.iter().filter(|other| *other != table && !placed.contains(other) && edge_by.contains_key(&(table.clone(), (*other).clone()))).map(|other| (table.clone(), other.clone())).collect();
            let required = waiting.iter().filter(|key| edge_by[key].iter().any(|column| truthy(column.get("isRequired")))).count();
            (required, waiting.len(), table.clone())
        };
        let chosen = rest.iter().min_by_key(|table| cost(table)).cloned().unwrap_or_default();
        for other in &sorted_member {
            if *other != chosen && !placed.contains(other) && edge_by.contains_key(&(chosen.clone(), other.clone())) {
                deferred.push((chosen.clone(), other.clone()));
            }
        }
        placed.push(chosen.clone());
        rest.retain(|one| *one != chosen);
    }
    (placed, deferred)
}

/// The order the tables of a schema can be migrated in
pub fn table_order_compute(schema: &Value) -> Value {
    let table_list: Vec<Value> = list_at(schema, "tableList").to_vec();
    let mut table_by: BTreeMap<String, Value> = BTreeMap::new();
    for table in &table_list {
        table_by.insert(text_of(&table["logical"]), table.clone());
    }
    let (edge_by, external) = edge_list_of(&table_list, list_at(schema, "relationshipManyToManyList"));
    let node_list: Vec<String> = table_by.keys().cloned().collect();
    let mut next_by: HashMap<String, Vec<String>> = node_list.iter().map(|one| (one.clone(), Vec::new())).collect();
    for (source, target) in edge_by.keys() {
        if source != target {
            next_by.entry(source.clone()).or_default().push(target.clone());
        }
    }
    let components = component_list(&node_list, &next_by);
    let mut group_of: HashMap<String, usize> = HashMap::new();
    for (number, component) in components.iter().enumerate() {
        for logical in component {
            group_of.insert(logical.clone(), number);
        }
    }
    let mut level_of: Vec<i64> = Vec::new();
    for (number, component) in components.iter().enumerate() {
        let waited: HashSet<usize> = component.iter().flat_map(|logical| next_by.get(logical).cloned().unwrap_or_default()).map(|target| group_of[&target]).filter(|group| *group != number).collect();
        level_of.push(waited.iter().map(|other| level_of[*other]).max().unwrap_or(-1) + 1);
    }
    let mut order: Vec<usize> = (0..components.len()).collect();
    order.sort_by(|a, b| (level_of[*a], components[*a].iter().min()).cmp(&(level_of[*b], components[*b].iter().min())));
    let mut group_list: Vec<Value> = Vec::new();
    let mut deferred_set: HashSet<(String, String)> = HashSet::new();
    let mut table_out: Vec<Value> = Vec::new();
    for (index, number) in order.iter().enumerate() {
        let member_list = &components[*number];
        let is_cycle = member_list.len() > 1;
        let (placed, deferred) = if is_cycle { cycle_order(member_list, &edge_by) } else { (member_list.clone(), Vec::new()) };
        let mut defer_key_list = deferred.clone();
        defer_key_list.extend(placed.iter().filter(|logical| edge_by.contains_key(&((*logical).clone(), (*logical).clone()))).map(|logical| (logical.clone(), logical.clone())));
        deferred_set.extend(defer_key_list.iter().cloned());
        let group_id = format!("g{}", index + 1);
        let defer_list: Vec<Value> = defer_key_list
            .iter()
            .flat_map(|(source, target)| {
                edge_by[&(source.clone(), target.clone())].iter().map(move |column| json!({ "table": source, "column": column["logical"], "columnName": text_or(column.get("name")), "target": target, "isRequired": truthy(column.get("isRequired")) }))
            })
            .collect();
        group_list.push(json!({
            "id": group_id, "index": index, "level": level_of[*number], "tableList": placed, "isCycle": is_cycle,
            "isSelf": placed.iter().any(|logical| edge_by.contains_key(&(logical.clone(), logical.clone()))), "deferList": defer_list,
        }));
        for logical in &placed {
            let table = &table_by[logical];
            table_out.push(json!({
                "logical": logical, "name": text_or(table.get("name")), "order": table_out.len() + 1, "group": group_id, "level": level_of[*number],
                "isSelf": edge_by.contains_key(&(logical.clone(), logical.clone())), "isInCycle": is_cycle, "isIntersect": truthy(table.get("isIntersect")),
                "lookupCount": edge_by.keys().filter(|(source, target)| source == logical && target != logical).count(),
                "lookedUpCount": edge_by.keys().filter(|(source, target)| target == logical && source != logical).count(),
            }));
        }
    }
    let group_id_of: HashMap<String, String> = table_out.iter().map(|one| (text_of(&one["logical"]), text_of(&one["group"]))).collect();
    let edge_list: Vec<Value> = edge_by
        .iter()
        .map(|((source, target), column_list)| {
            json!({ "source": source, "target": target, "columnList": column_list, "isSelf": source == target,
                    "isInGroup": group_id_of.get(source) == group_id_of.get(target), "isDeferred": deferred_set.contains(&(source.clone(), target.clone())) })
        })
        .collect();
    let level_count = level_of.iter().max().copied().unwrap_or(-1) + 1;
    let level_list: Vec<Value> = (0..level_count)
        .map(|level| {
            let groups: Vec<&Value> = group_list.iter().filter(|one| one["level"] == level).collect();
            json!({ "level": level, "groupList": groups.iter().map(|one| one["id"].clone()).collect::<Vec<_>>(), "tableCount": groups.iter().map(|one| list_at(one, "tableList").len()).sum::<usize>() })
        })
        .collect();
    let cycle_list: Vec<&Value> = group_list.iter().filter(|one| one["isCycle"] == true).collect();
    let mut external = external;
    external.sort_by(|a, b| a.0.cmp(&b.0));
    let count = json!({
        "table": table_out.len(), "group": group_list.len(), "level": level_count, "cycle": cycle_list.len(), "cycleTable": cycle_list.iter().map(|one| list_at(one, "tableList").len()).sum::<usize>(),
        "self": table_out.iter().filter(|one| one["isSelf"] == true).count(), "edge": edge_list.len(), "deferred": group_list.iter().map(|one| list_at(one, "deferList").len()).sum::<usize>(),
        "external": external.len(),
    });
    let is_ordered = cycle_list.is_empty();
    json!({
        "tableList": table_out, "groupList": group_list, "levelList": level_list, "edgeList": edge_list,
        "externalList": external.into_iter().map(|(_, one)| one).collect::<Vec<_>>(), "count": count, "isOrdered": is_ordered,
    })
}

fn key_table_order(database_id: &str, order_id: &str) -> String {
    format!("{database_id}.table-order.{order_id}")
}

fn table_order_path(database_id: &str, order_id: &str) -> String {
    format!("/database/{database_id}/order/{order_id}")
}

/// the migration orders computed for one database
pub struct TableOrderStore {
    pub known: Known,
}

impl TableOrderStore {
    pub fn open(store: &Store, database_id: &str) -> Result<TableOrderStore> {
        Ok(TableOrderStore { known: Known::open(store, database_id)? })
    }

    fn id_list(&self, store: &Store) -> Vec<String> {
        let prefix = format!("{}.table-order.", self.known.id);
        store.workspace.records(Some(KIND_TABLE_ORDER)).iter().filter(|one| one.key.starts_with(&prefix)).map(|one| one.key[prefix.len()..].to_string()).collect()
    }

    pub fn get(&self, store: &Store, order_id: &str) -> Result<Value> {
        let Some(data) = store.workspace.data(&key_table_order(&self.known.id, order_id))?.filter(Value::is_object) else {
            return Err(not_found(format!("the database {} has no migration order {order_id}", self.known.label())));
        };
        let mut out = Map::new();
        out.insert("id".into(), json!(order_id));
        out.insert("database".into(), json!(self.known.id));
        for (key, value) in data.as_object().into_iter().flatten() {
            out.insert(key.clone(), value.clone());
        }
        Ok(Value::Object(out))
    }

    pub fn summary_of(one: &Value) -> Value {
        let mut out = Map::new();
        for key in ["id", "database", "name", "time", "from", "scope", "count", "isOrdered"] {
            out.insert(key.into(), one.get(key).cloned().unwrap_or(Value::Null));
        }
        Value::Object(out)
    }

    pub fn list(&self, store: &Store) -> Result<Vec<Value>> {
        let mut out = Vec::new();
        for order_id in self.id_list(store) {
            let one = self.get(store, &order_id)?;
            let mut said = one.clone();
            said["count"] = one["result"].get("count").cloned().unwrap_or(Value::Null);
            said["isOrdered"] = one["result"].get("isOrdered").cloned().unwrap_or(Value::Null);
            let mut summary = TableOrderStore::summary_of(&said);
            summary["isExample"] = json!(self.known.is_example);
            summary["path"] = json!(table_order_path(&self.known.id, &order_id));
            out.push(summary);
        }
        out.sort_by(|a, b| text_or(b.get("time")).cmp(&text_or(a.get("time"))));
        Ok(out)
    }

    /// the tables to order and where they came from: a canvas at a version, or the active reading
    fn reading(&self, store: &Store, canvas: &str, version: &str) -> Result<(Value, Value)> {
        if !canvas.is_empty() {
            let key = format!("canvas.{canvas}");
            let doc = self.known.item_data_of(store, &key, Some(version).filter(|one| !one.is_empty()))?;
            let item = format!("{}.{key}", self.known.id);
            let chosen = if version.is_empty() { store.workspace.version_head(&item).map(Value::String).unwrap_or(Value::Null) } else { json!(version) };
            let name = { let said = text_or(doc.get("name")); if said.is_empty() { canvas.to_string() } else { said } };
            return Ok((
                doc.get("schema").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({})),
                json!({ "kind": "canvas", "canvas": canvas, "item": item, "versionId": chosen, "name": name, "timeRead": doc.get("time").cloned().unwrap_or(Value::Null) }),
            ));
        }
        let reading = reading_active(&store.workspace, &self.known.id)?;
        let meta = reading["meta"].clone();
        Ok((
            reading["schema"].clone(),
            json!({ "kind": "active", "hash": meta.get("hash").cloned().unwrap_or(Value::Null), "timeRead": meta.get("time").cloned().unwrap_or(Value::Null), "canvasCount": meta.get("canvasCount").cloned().unwrap_or(Value::Null) }),
        ))
    }

    /// a migration order computed and kept
    pub fn run(&self, store: &mut Store, canvas: &str, version: &str, scope: Option<&Value>, name: &str) -> Result<Value> {
        let (mut schema, source) = self.reading(store, canvas, version)?;
        if list_at(&schema, "tableList").is_empty() {
            return Err(invalid("nothing was read of the tables of this database with their columns: run a scan of tables first"));
        }
        let mut scope_said = Value::Null;
        let mut warning_list: Vec<Value> = Vec::new();
        if let Some(mut reference) = dmt_core::scope::scope_ref_check(scope, "table")? {
            if !truthy(reference.get("holder")) {
                reference["holder"] = json!(self.known.id);
            }
            let scoped = dmt_core::scope::reading_scoped(store, &json!({ "schema": schema }), Some(&reference), None)?;
            if let Some(error) = list_at(&scoped, "problemList").iter().find(|one| one["level"] == "error") {
                return Err(invalid(text_of(&error["message"])));
            }
            warning_list = list_at(&scoped, "problemList").iter().map(|one| one["message"].clone()).collect();
            schema = scoped["schema"].clone();
            let mut said = Map::new();
            for key in ["holder", "scope", "groupList", "groupNameList", "name", "text", "path", "itemCount", "matchCount", "missingCount", "missingList"] {
                said.insert(key.into(), scoped["concern"]["tableScope"].get(key).cloned().unwrap_or(Value::Null));
            }
            scope_said = Value::Object(said);
        }
        let mut result = table_order_compute(&schema);
        let name_by = self.known.table_name_by_logical(store)?;
        for one in result["externalList"].as_array_mut().into_iter().flatten() {
            let logical = text_of(&one["logical"]);
            one["name"] = json!(name_by.iter().find(|(said, _)| *said == logical).map(|(_, name)| name.clone()).unwrap_or_default());
        }
        let order_id = id_new();
        let name = if name.trim().is_empty() {
            let taken: Vec<String> = self.list(store)?.iter().map(|one| one.get("name").map(text_of).unwrap_or_else(|| "None".into())).collect();
            name_default("Migration order", &taken)
        } else {
            name.trim().to_string()
        };
        let note = format!("{} tables in {} levels", text_of(&result["count"]["table"]), text_of(&result["count"]["level"]));
        let data = json!({ "format": TABLE_ORDER_FORMAT, "name": name, "time": time_now(), "from": source, "scope": scope_said, "warningList": warning_list, "result": result });
        let path_list = vec![table_order_path(&self.known.id, &order_id)];
        let put = Put { folder: Some(&self.known.partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note: &note, mode: PutMode::Version, is_note_exact: false, text: None };
        store.workspace.put(&mut store.project, KIND_TABLE_ORDER, &key_table_order(&self.known.id, &order_id), &data, &put)?;
        self.get(store, &order_id)
    }

    /// a migration order given another name
    pub fn rename(&self, store: &mut Store, order_id: &str, name: &str) -> Result<Value> {
        let one = self.get(store, order_id)?;
        let mut body: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| !["id", "database"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        body.insert("name".into(), json!(name));
        let path_list = vec![table_order_path(&self.known.id, order_id)];
        let put = Put { folder: Some(&self.known.partition), lang: "json", name: Some(name), path_list: Some(&path_list), note: "named", mode: PutMode::Version, is_note_exact: false, text: None };
        store.workspace.put(&mut store.project, KIND_TABLE_ORDER, &key_table_order(&self.known.id, order_id), &Value::Object(body), &put)?;
        self.get(store, order_id)
    }

    pub fn remove(&self, store: &mut Store, order_id: &str) -> Result<()> {
        self.get(store, order_id)?;
        store.workspace.remove(&key_table_order(&self.known.id, order_id))
    }
}
