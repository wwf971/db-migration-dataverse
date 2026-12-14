//! The scopes of a resource (doc/dmt_core_scope.md), as python keeps them (`dmt/scope/`): a scope is a set of
//! tables, or of option sets, kept under the resource holding it (a database, a check plan, a migration plan),
//! an item of the workspace object in the data folder of its holder:
//!
//! ```text
//! {holder}.scope.{id}   scope   { format, type: table | choice, name, description, itemList, groupList?,
//!                                 from?, derive?, timeCreated, rank? }
//! ```
//!
//! A scope says what is of concern, never what there is: whoever uses one holds it against a reading
//! (`reading_scoped`). Its items name tables or option sets by logical name, display name or both
//! (`scope_match`); its groups are subsets of its items with a name (`group_*`).
//!
//! A plan holding scopes is read as a person works on it (its draft over its head), whatever kind of plan it
//! is: the parameters it binds to databases and the scopes they take their concern from are all that is read.

use std::collections::HashMap;

use regex::Regex;
use serde_json::{Map, Value, json};

use dmt_base::error::{Error, Result, conflict, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_of, truthy};

use crate::ids::{id_new, time_now};
use crate::rank::{order_move, order_sorted, rank_between, rank_is, rank_list_fill};
use crate::resource::{Store, name_default};
use crate::schema::{reading_active, schema_hash};
use crate::suggest::name_norm;
use crate::workspace::{Put, PutMode, folder_describe};

pub const KIND_SCOPE: &str = "scope";
const SCOPE_FORMAT: &str = "dmt.scope/1";
pub const SCOPE_TYPE_LIST: [&str; 2] = ["table", "choice"];
const ITEM_MAX: usize = 20000;
const GROUP_MAX: usize = 200;
pub const CHOICE_KIND_LIST: [&str; 3] = ["both", "local", "global"];
/// the kinds of resource that may hold scopes, in python's order: (kind, path prefix, label, the tools taking it)
const HOLDER_LIST: [(&str, &str, &str, &[&str]); 3] = [
    ("database", "/database/", "database", &["migration", "check", "check-input"]),
    ("check-plan", "/check/plan/", "migration check plan", &["check"]),
    ("mig-plan", "/mig-plan/", "migration plan", &["migration"]),
];

fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a name when it says one, else what stands in for it
fn name_or(value: Option<&Value>, fallback: impl Into<String>) -> String {
    let said = text_or(value);
    if said.is_empty() { fallback.into() } else { said }
}

fn type_label(scope_type: &str) -> &'static str {
    if scope_type == "table" { "Table scope" } else { "Option set scope" }
}

/// python's TYPE_WORD.get(type, type)
fn type_word(scope_type: Option<&Value>) -> String {
    match scope_type.and_then(Value::as_str) {
        Some("table") => "tables".into(),
        Some("choice") => "option sets".into(),
        _ => scope_type.map(py_str).unwrap_or_else(|| "None".into()),
    }
}

pub fn key_scope(holder_id: &str, scope_id: &str) -> String {
    format!("{holder_id}.scope.{scope_id}")
}

pub fn scope_type_check(scope_type: Option<&Value>) -> Result<String> {
    match scope_type.and_then(Value::as_str) {
        Some(said) if SCOPE_TYPE_LIST.contains(&said) => Ok(said.to_string()),
        _ => Err(invalid("a scope is of one of ['table', 'choice']: tables, or option sets")),
    }
}

// ---------- matching (scope_match.py)

/// an item as a scope keeps it: { logical?, name?, groupList?, rank? }; a text alone is a logical name
pub fn item_check(item: &Value) -> Result<Value> {
    let item = match item {
        Value::String(text) => json!({ "logical": text }),
        Value::Object(_) => item.clone(),
        _ => return Err(invalid("an item of a scope is { logical?, name? }: a logical name, a display name, or both")),
    };
    let logical = text_or(item.get("logical")).trim().to_string();
    let name = text_or(item.get("name")).trim().to_string();
    if logical.is_empty() && name.is_empty() {
        return Err(invalid("an item of a scope says a logical name, a display name, or both"));
    }
    let group_list = match item.get("groupList").filter(|one| truthy(Some(one))) {
        None => Vec::new(),
        Some(Value::Array(list)) if list.iter().all(Value::is_string) => list.iter().map(text_of).collect::<Vec<_>>(),
        Some(_) => return Err(invalid("the groups of an item are a list of the ids of groups of its scope")),
    };
    let mut groups: Vec<String> = Vec::new();
    for one in group_list {
        if !one.is_empty() && !groups.contains(&one) {
            groups.push(one);
        }
    }
    let mut out = Map::new();
    if !logical.is_empty() {
        out.insert("logical".into(), json!(logical));
    }
    if !name.is_empty() {
        out.insert("name".into(), json!(name));
    }
    if !groups.is_empty() {
        out.insert("groupList".into(), json!(groups));
    }
    if let Some(rank) = item.get("rank").and_then(Value::as_str).filter(|rank| rank_is(rank)) {
        out.insert("rank".into(), json!(rank));
    }
    Ok(Value::Object(out))
}

/// the items of a scope in its order, each with its rank
pub fn item_list_ranked(item_list: Vec<Value>) -> Result<Vec<Value>> {
    let mut items = item_list;
    let rank_of = |one: &Value| one.get("rank").and_then(Value::as_str).unwrap_or("").to_string();
    if !items.is_empty() && items.iter().all(|one| rank_is(&rank_of(one))) {
        items.sort_by_key(rank_of);
    }
    let rank_list = rank_list_fill(&items.iter().map(rank_of).collect::<Vec<_>>())?;
    Ok(items
        .into_iter()
        .zip(rank_list)
        .map(|(mut one, rank)| {
            if one.get("rank").and_then(Value::as_str) != Some(rank.as_str()) {
                one["rank"] = json!(rank);
            }
            one
        })
        .collect())
}

/// what makes two items the same item: their names as they are compared
pub fn item_key(item: &Value) -> (String, String) {
    let logical = text_or(item.get("logical"));
    (name_norm(&logical), if logical.is_empty() { name_norm(&text_or(item.get("name"))) } else { String::new() })
}

/// the items of a scope: checked, the same item said twice kept once, in the order given
pub fn item_list_check(item_list: Option<&Value>) -> Result<Vec<Value>> {
    let Some(item_list) = item_list.filter(|one| !one.is_null()) else { return Ok(Vec::new()) };
    let Some(item_list) = item_list.as_array() else { return Err(invalid("the items of a scope are a list")) };
    if item_list.len() > ITEM_MAX {
        return Err(invalid(format!("a scope holds {ITEM_MAX} items at most")));
    }
    let mut out: Vec<((String, String), Value)> = Vec::new();
    for one in item_list {
        let checked = item_check(one)?;
        let key = item_key(&checked);
        let place = out.iter().position(|(said, _)| *said == key);
        let before = place.map(|at| out[at].1.clone()).unwrap_or_else(|| json!({}));
        let mut group_list: Vec<Value> = Vec::new();
        for gid in list_at(&before, "groupList").iter().chain(list_at(&checked, "groupList")) {
            if !group_list.contains(gid) {
                group_list.push(gid.clone());
            }
        }
        let mut merged = before.as_object().cloned().unwrap_or_default();
        for (k, v) in checked.as_object().into_iter().flatten() {
            merged.insert(k.clone(), v.clone());
        }
        if !group_list.is_empty() {
            merged.insert("groupList".into(), Value::Array(group_list));
        }
        if let Some(rank) = before.get("rank").filter(|one| truthy(Some(one))) {
            merged.insert("rank".into(), rank.clone());
        }
        match place {
            Some(at) => out[at].1 = Value::Object(merged),
            None => out.push((key, Value::Object(merged))),
        }
    }
    Ok(out.into_iter().map(|(_, one)| one).collect())
}

/// a table or an option set of a reading under the two names every kind has
pub fn entry_of(scope_type: &str, thing: &Value) -> Value {
    if scope_type == "choice" {
        return json!({ "logical": text_or(thing.get("name")), "name": text_or(thing.get("displayName")) });
    }
    json!({ "logical": text_or(thing.get("logical")), "name": text_or(thing.get("name")) })
}

/// the item naming an entry: its logical name, with its display name beside it
pub fn item_of_entry(entry: &Value) -> Value {
    let mut out = json!({ "logical": entry["logical"] });
    if truthy(entry.get("name")) {
        out["name"] = entry["name"].clone();
    }
    out
}

/// the names of a reading indexed for matching
pub struct EntryIndex {
    by_logical: HashMap<String, Value>,
    by_name: HashMap<String, Vec<Value>>,
}

impl EntryIndex {
    pub fn new(entry_list: &[Value]) -> EntryIndex {
        let mut index = EntryIndex { by_logical: HashMap::new(), by_name: HashMap::new() };
        for entry in entry_list {
            index.by_logical.entry(name_norm(&text_or(entry.get("logical")))).or_insert_with(|| entry.clone());
            if truthy(entry.get("name")) {
                index.by_name.entry(name_norm(&text_of(&entry["name"]))).or_default().push(entry.clone());
            }
        }
        index
    }

    fn find(&self, item: &Value) -> Vec<Value> {
        if truthy(item.get("logical")) {
            if let Some(found) = self.by_logical.get(&name_norm(&text_of(&item["logical"]))) {
                return vec![found.clone()];
            }
        }
        if truthy(item.get("name")) {
            return self.by_name.get(&name_norm(&text_of(&item["name"]))).cloned().unwrap_or_default();
        }
        Vec::new()
    }
}

/// the items of a scope held against the names of a reading
pub fn scope_match(item_list: &[Value], index: &EntryIndex) -> Value {
    let mut out_list = Vec::new();
    let mut logical_list: Vec<String> = Vec::new();
    let mut missing: Vec<Value> = Vec::new();
    let mut warning_list: Vec<String> = Vec::new();
    let mut ambiguous_count = 0;
    for item in item_list {
        let found = index.find(item);
        let said = name_or(item.get("logical"), text_or(item.get("name")));
        let state = if found.is_empty() {
            missing.push(item.clone());
            "missing"
        } else if found.len() > 1 {
            ambiguous_count += 1;
            let shown: Vec<String> = found.iter().take(6).map(|one| text_of(&one["logical"])).collect();
            warning_list.push(format!("{} are named {said}: all of them are taken ({})", found.len(), shown.join(", ")));
            "ambiguous"
        } else {
            "matched"
        };
        for entry in &found {
            let logical = text_of(&entry["logical"]);
            if !logical_list.contains(&logical) {
                logical_list.push(logical);
            }
        }
        let mut one = item.clone();
        one["state"] = json!(state);
        one["matchList"] = json!(found.iter().map(|entry| entry["logical"].clone()).collect::<Vec<_>>());
        out_list.push(one);
    }
    if !missing.is_empty() {
        let shown: Vec<String> = missing.iter().take(8).map(|one| name_or(one.get("logical"), text_or(one.get("name")))).collect();
        let more = if missing.len() > 8 { format!(" and {} more", missing.len() - 8) } else { String::new() };
        warning_list.insert(0, format!("{} of its {} items are not found: {}{more}", missing.len(), out_list.len(), shown.join(", ")));
    }
    json!({
        "itemList": out_list, "logicalList": logical_list, "matchedCount": out_list.len() - missing.len(), "missingCount": missing.len(),
        "ambiguousCount": ambiguous_count, "missingList": missing, "warningList": warning_list, "isEmpty": logical_list.is_empty(),
    })
}

// ---------- groups (scope_group.py)

pub fn group_list_of(scope: &Value) -> Vec<Value> {
    list_at(scope, "groupList").iter().filter(|one| one.is_object() && truthy(one.get("id"))).cloned().collect()
}

pub fn group_name_check(name: Option<&Value>, scope: &Value, group_id: &str) -> Result<String> {
    let text = text_or(name).trim().to_string();
    if text.is_empty() {
        return Err(invalid("a group has a name"));
    }
    if text.contains([':', '{', '}', ',']) {
        return Err(invalid("the name of a group holds none of : { } , (they are the marks of a text naming a scope with its groups)"));
    }
    if name_norm(&text) == "all" {
        return Err(invalid("\"all\" names the whole scope: a group has another name"));
    }
    for one in group_list_of(scope) {
        if text_of(&one["id"]) != group_id && name_norm(&text_or(one.get("name"))) == name_norm(&text) {
            return Err(invalid(format!("the scope has a group {} already", one.get("name").map(py_str).unwrap_or_else(|| "None".into()))));
        }
    }
    Ok(text)
}

pub fn group_find(scope: &Value, word: &str) -> Option<Value> {
    let text = word.trim();
    let group_list = group_list_of(scope);
    group_list.iter().find(|one| text_of(&one["id"]) == text).or_else(|| group_list.iter().find(|one| name_norm(&text_or(one.get("name"))) == name_norm(text))).cloned()
}

/// the groups something names, as their ids: [] for the whole scope
pub fn group_id_list_resolve(scope: &Value, said: Option<&Value>) -> Result<Vec<String>> {
    let word_list: Vec<String> = match said {
        None | Some(Value::Null) => return Ok(Vec::new()),
        Some(Value::String(text)) if text.is_empty() => return Ok(Vec::new()),
        Some(Value::Array(list)) if list.is_empty() => return Ok(Vec::new()),
        Some(Value::String(text)) => {
            let text = text.trim();
            if text.starts_with('{') && text.ends_with('}') && text.len() >= 2 { text[1..text.len() - 1].split(',').map(|one| one.trim().to_string()).collect() } else { vec![text.to_string()] }
        }
        Some(Value::Array(list)) => list.iter().map(|one| py_str(one).trim().to_string()).collect(),
        Some(_) => return Err(invalid("the groups of a scope are named by a list of their ids or names, or as a text: group, {group1,group2}, all")),
    };
    let word_list: Vec<String> = word_list.into_iter().filter(|one| !one.is_empty()).collect();
    if word_list.is_empty() || word_list.iter().any(|one| name_norm(one) == "all") {
        return Ok(Vec::new());
    }
    let mut out: Vec<String> = Vec::new();
    for word in word_list {
        let Some(found) = group_find(scope, &word) else {
            return Err(invalid(format!("the scope {} has no group {word}", name_or(scope.get("name"), text_or(scope.get("id"))))));
        };
        let id = text_of(&found["id"]);
        if !out.contains(&id) {
            out.push(id);
        }
    }
    Ok(out)
}

pub fn scope_item_list_of(scope: &Value, group_id_list: &[String]) -> Vec<Value> {
    let item_list = list_at(scope, "itemList").to_vec();
    if group_id_list.is_empty() {
        return item_list;
    }
    item_list.into_iter().filter(|item| list_at(item, "groupList").iter().any(|gid| gid.as_str().is_some_and(|gid| group_id_list.iter().any(|one| one == gid)))).collect()
}

fn group_count_by(scope: &Value) -> Vec<(String, usize)> {
    let mut out: Vec<(String, usize)> = group_list_of(scope).iter().map(|one| (text_of(&one["id"]), 0)).collect();
    for item in list_at(scope, "itemList") {
        for gid in list_at(item, "groupList") {
            if let Some(found) = out.iter_mut().find(|(id, _)| gid == id.as_str()) {
                found.1 += 1;
            }
        }
    }
    out
}

pub fn scope_ref_text(scope_name: &str, group_name_list: &[String]) -> String {
    let names: Vec<&String> = group_name_list.iter().filter(|one| !one.is_empty()).collect();
    match names.len() {
        0 => scope_name.to_string(),
        1 => format!("{scope_name}:{}", names[0]),
        _ => format!("{scope_name}:{{{}}}", names.iter().map(|one| one.as_str()).collect::<Vec<_>>().join(",")),
    }
}

fn scope_ref_text_parse(text: &str) -> Result<(String, String)> {
    let regex = Regex::new(r"^(?P<scope>[^:]+?)\s*(?::\s*(?P<group>\{[^{}]*\}|[^{}:,]+))?$").expect("the form of a text naming a scope");
    let found = regex.captures(text.trim()).ok_or_else(|| invalid("a scope is named scope, scope:group, scope:{group1,group2} or scope:all"))?;
    Ok((found["scope"].trim().to_string(), found.name("group").map(|one| one.as_str().trim().to_string()).unwrap_or_default()))
}

/// the option sets the columns of these tables use, in the order they are met (suggest_choice.py)
pub fn choice_kind_check(kind: Option<&Value>) -> Result<String> {
    let kind = name_or(kind, "both".to_string());
    if !CHOICE_KIND_LIST.contains(&kind.as_str()) {
        return Err(invalid("the option sets derived from tables are one of ['both', 'local', 'global']"));
    }
    Ok(kind)
}

pub fn choice_list_of_tables(table_list: &[Value], choice_by_name: &[(String, Value)], kind: &str) -> Value {
    let mut seen: Vec<(String, Value)> = Vec::new();
    let mut unknown: Vec<Value> = Vec::new();
    let mut unknown_seen: Vec<String> = Vec::new();
    for table in table_list {
        for column in list_at(table, "columnList") {
            let name = text_or(column.get("choice"));
            if name.is_empty() || seen.iter().any(|(one, _)| *one == name) || unknown_seen.contains(&name) {
                continue;
            }
            let Some(choice) = choice_by_name.iter().find(|(one, _)| *one == name).map(|(_, choice)| choice.clone()) else {
                unknown_seen.push(name.clone());
                unknown.push(json!({ "name": name, "table": table["logical"], "column": column["logical"] }));
                continue;
            };
            let is_global = truthy(choice.get("isGlobal"));
            if kind == "both" || (kind == "global") == is_global {
                seen.push((name, choice));
            }
        }
    }
    json!({ "choiceList": seen.into_iter().map(|(_, one)| one).collect::<Vec<_>>(), "unknownList": unknown })
}

fn by_name_of(list: &[Value], key: &str) -> Vec<(String, Value)> {
    let mut out: Vec<(String, Value)> = Vec::new();
    for one in list {
        let name = text_of(&one[key]);
        match out.iter_mut().find(|(said, _)| *said == name) {
            Some(found) => found.1 = one.clone(),
            None => out.push((name, one.clone())),
        }
    }
    out
}

// ---------- holders

/// a plan as a person works on it now (its changes not saved over its head): what it names of scopes
pub fn plan_data_of(store: &Store, pid: &str) -> Value {
    let draft = store.workspace.data(&format!("{pid}.draft")).ok().flatten();
    if let Some(document) = draft.as_ref().and_then(|one| one.get("document")).filter(|one| one.is_object()) {
        return document.clone();
    }
    store.workspace.data(pid).ok().flatten().filter(Value::is_object).unwrap_or_else(|| json!({}))
}

/// a resource holding scopes: { kind, id, name, path, partition, label }
pub fn holder_of(store: &Store, holder_id: &str) -> Result<Value> {
    let record = store.workspace.record(holder_id).cloned();
    let declared = record.as_ref().and_then(|record| HOLDER_LIST.iter().find(|(kind, ..)| *kind == record.kind));
    let (Some(record), Some((kind, prefix, label, _))) = (record, declared) else {
        return Err(not_found(format!("nothing holding scopes at {holder_id}: a scope is held by one of ['check-plan', 'database', 'mig-plan']")));
    };
    let data = store.workspace.data(&record.key)?.unwrap_or_else(|| json!({}));
    let name = { let said = text_or(data.get("name")); if !said.is_empty() { said } else if !record.name.is_empty() { record.name.clone() } else { record.key.clone() } };
    Ok(json!({ "kind": kind, "id": record.key, "name": name, "path": format!("{prefix}{}", record.key), "partition": if record.folder.is_empty() { "real".to_string() } else { record.folder.clone() }, "label": label }))
}

/// the databases the scopes of a holder are held against: [{ id, name, param? }]
pub fn holder_database_list(store: &Store, holder: &Value) -> Result<Vec<Value>> {
    let holder_id = text_of(&holder["id"]);
    if holder["kind"] == "database" {
        let one = store.database_get(&holder_id)?;
        let name = name_or(one.get("name"), text_of(&one["id"]));
        return Ok(vec![json!({ "id": one["id"], "name": name })]);
    }
    let data = plan_data_of(store, &holder_id);
    let mut out = Vec::new();
    for param in list_at(&data, "paramList") {
        if param.get("type").and_then(Value::as_str) != Some("database") {
            continue;
        }
        if let Some(found) = store.find("database", &text_or(param.get("database"))) {
            let id = found.get("id").map(text_of).unwrap_or_default();
            let name = name_or(found.get("name"), id.clone());
            out.push(json!({ "id": id, "name": name, "param": param["id"] }));
        }
    }
    Ok(out)
}

fn scope_path(holder: &Value, scope_id: &str) -> String {
    format!("{}/scope/{scope_id}", text_of(&holder["path"]))
}

/// The names a scope of a database is held against: tables (the name list and the active reading) or option sets
pub fn entry_list_of_database(store: &Store, database_id: &str, scope_type: &str) -> Result<Vec<Value>> {
    let database = store.database_get(database_id)?;
    let id = text_of(&database["id"]);
    let reading = reading_active(&store.workspace, &id)?;
    if scope_type == "choice" {
        return Ok(list_at(&reading["schema"], "choiceList")
            .iter()
            .map(|choice| {
                let mut entry = entry_of("choice", choice);
                entry["isGlobal"] = json!(truthy(choice.get("isGlobal")));
                entry["optionCount"] = json!(list_at(choice, "optionList").len());
                entry
            })
            .collect());
    }
    let mut out: Vec<(String, Value)> = Vec::new();
    let name_list = store.workspace.data(&format!("{id}.table-list"))?.unwrap_or_else(|| json!({}));
    for one in list_at(&name_list, "itemList") {
        let logical = text_of(&one["logical"]);
        let entry = json!({ "logical": logical, "name": text_or(one.get("name")), "isRead": false, "isCustom": truthy(one.get("isCustom")), "isIntersect": truthy(one.get("isIntersect")) });
        match out.iter_mut().find(|(said, _)| *said == logical) {
            Some(found) => found.1 = entry,
            None => out.push((logical, entry)),
        }
    }
    for table in list_at(&reading["schema"], "tableList") {
        let logical = text_of(&table["logical"]);
        let before = out.iter().find(|(said, _)| *said == logical).map(|(_, one)| one.clone()).unwrap_or_else(|| json!({}));
        let mut entry = before.as_object().cloned().unwrap_or_default();
        entry.insert("logical".into(), json!(logical));
        let name = name_or(table.get("name"), text_or(before.get("name")));
        entry.insert("name".into(), json!(name));
        entry.insert("isRead".into(), json!(true));
        entry.insert("isCustom".into(), json!(truthy(table.get("isCustom"))));
        entry.insert("isIntersect".into(), json!(truthy(table.get("isIntersect"))));
        entry.insert("columnCount".into(), json!(list_at(table, "columnList").len()));
        match out.iter_mut().find(|(said, _)| *said == logical) {
            Some(found) => found.1 = Value::Object(entry),
            None => out.push((logical, Value::Object(entry))),
        }
    }
    out.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(out.into_iter().map(|(_, one)| one).collect())
}

// ---------- the scopes of one holder

pub struct ScopeStore {
    pub holder: Value,
}

impl ScopeStore {
    pub fn open(store: &Store, holder_id: &str) -> Result<ScopeStore> {
        Ok(ScopeStore { holder: holder_of(store, holder_id)? })
    }

    fn holder_id(&self) -> String {
        text_of(&self.holder["id"])
    }

    fn holder_name(&self) -> String {
        text_of(&self.holder["name"])
    }

    pub fn id_list(&self, store: &Store) -> Vec<String> {
        let prefix = format!("{}.scope.", self.holder_id());
        store.workspace.records(Some(KIND_SCOPE)).iter().filter(|one| one.key.starts_with(&prefix)).map(|one| one.key[prefix.len()..].to_string()).collect()
    }

    /// a scope, its items in its order with their ranks
    pub fn find(&self, store: &Store, scope_id: &str) -> Result<Option<Value>> {
        let Some(data) = store.workspace.data(&key_scope(&self.holder_id(), scope_id))?.filter(Value::is_object) else { return Ok(None) };
        let mut out = Map::new();
        out.insert("id".into(), json!(scope_id));
        for (key, value) in data.as_object().into_iter().flatten() {
            out.insert(key.clone(), value.clone());
        }
        out.insert("itemList".into(), Value::Array(item_list_ranked(list_at(&data, "itemList").to_vec())?));
        Ok(Some(Value::Object(out)))
    }

    pub fn get(&self, store: &Store, scope_id: &str, scope_type: Option<&str>) -> Result<Value> {
        let Some(found) = self.find(store, scope_id)? else { return Err(not_found(format!("{} has no scope {scope_id}", self.holder_name()))) };
        if let Some(scope_type) = scope_type {
            if found.get("type").and_then(Value::as_str) != Some(scope_type) {
                let name = name_or(found.get("name"), scope_id.to_string());
                return Err(invalid(format!("{name} is a scope of {}, not of {}", type_word(found.get("type")), type_word(Some(&json!(scope_type))))));
            }
        }
        Ok(found)
    }

    /// the scopes by type (those of tables, then those of option sets), of a type in the order a person gave
    pub fn list(&self, store: &Store, scope_type: Option<&str>) -> Result<Vec<Value>> {
        let mut out = Vec::new();
        for scope_id in self.id_list(store) {
            if let Some(one) = self.find(store, &scope_id)? {
                if scope_type.is_none_or(|said| one.get("type").and_then(Value::as_str) == Some(said)) {
                    out.push(one);
                }
            }
        }
        out.sort_by(|a, b| {
            let key = |one: &Value| (one.get("type").and_then(Value::as_str).and_then(|kind| SCOPE_TYPE_LIST.iter().position(|said| *said == kind)).unwrap_or(9), text_or(one.get("timeCreated")), text_of(&one["id"]));
            key(a).cmp(&key(b))
        });
        let thing_list: Vec<Value> = out.iter().enumerate().map(|(index, one)| json!({ "id": one["id"], "rank": text_or(one.get("rank")), "partition": text_or(one.get("type")), "index": index })).collect();
        Ok(order_sorted(thing_list).iter().map(|one| out[one["index"].as_u64().unwrap_or(0) as usize].clone()).collect())
    }

    /// a scope as a list shows it; with an index of the names it is held against, what it matches there
    pub fn describe(&self, scope: &Value, index: Option<&EntryIndex>, is_detailed: bool) -> Value {
        let item_list = list_at(scope, "itemList").to_vec();
        let count_by = group_count_by(scope);
        let mut out = Map::new();
        let scope_id = text_of(&scope["id"]);
        out.insert("id".into(), json!(scope_id));
        out.insert("holder".into(), self.holder["id"].clone());
        out.insert("holderKind".into(), self.holder["kind"].clone());
        out.insert("path".into(), json!(scope_path(&self.holder, &scope_id)));
        out.insert("type".into(), scope.get("type").cloned().unwrap_or(Value::Null));
        out.insert("name".into(), json!(name_or(scope.get("name"), scope_id.clone())));
        out.insert("description".into(), json!(text_or(scope.get("description"))));
        out.insert("itemCount".into(), json!(item_list.len()));
        out.insert("timeCreated".into(), scope.get("timeCreated").cloned().unwrap_or(Value::Null));
        out.insert("rank".into(), json!(text_or(scope.get("rank"))));
        let group_list: Vec<Value> = group_list_of(scope)
            .into_iter()
            .map(|mut one| {
                let count = count_by.iter().find(|(id, _)| one["id"] == id.as_str()).map(|(_, count)| *count).unwrap_or(0);
                one["itemCount"] = json!(count);
                one
            })
            .collect();
        out.insert("groupList".into(), Value::Array(group_list));
        out.insert("ungroupedCount".into(), json!(item_list.iter().filter(|item| !truthy(item.get("groupList"))).count()));
        for (key, value) in folder_describe(&text_of(&self.holder["partition"])) {
            out.insert(key, value);
        }
        if let Some(from) = scope.get("from").filter(|one| truthy(Some(one))) {
            out.insert("from".into(), from.clone());
        }
        if let Some(derive) = scope.get("derive").filter(|one| truthy(Some(one))) {
            out.insert("derive".into(), derive.clone());
        }
        if let Some(index) = index {
            let found = scope_match(&item_list, index);
            for key in ["matchedCount", "missingCount", "ambiguousCount", "warningList", "isEmpty"] {
                out.insert(key.into(), found[key].clone());
            }
            out.insert("matchCount".into(), json!(list_at(&found, "logicalList").len()));
            if is_detailed {
                out.insert("itemList".into(), found["itemList"].clone());
                out.insert("logicalList".into(), found["logicalList"].clone());
            }
        } else if is_detailed {
            out.insert("itemList".into(), Value::Array(item_list));
        }
        Value::Object(out)
    }

    pub fn write(&self, store: &mut Store, scope_id: &str, data: &Value, note: &str, mode: PutMode) -> Result<()> {
        let mut body: Map<String, Value> = data.as_object().into_iter().flatten().filter(|(key, value)| *key != "id" && !value.is_null()).map(|(key, value)| (key.clone(), value.clone())).collect();
        let known: Vec<Value> = group_list_of(&Value::Object(body.clone())).iter().map(|one| one["id"].clone()).collect();
        let item_list: Vec<Value> = list_at(&Value::Object(body.clone()), "itemList")
            .iter()
            .map(|item| {
                let kept: Vec<Value> = list_at(item, "groupList").iter().filter(|gid| known.contains(gid)).cloned().collect();
                let mut one: Map<String, Value> = item.as_object().into_iter().flatten().filter(|(key, _)| *key != "groupList").map(|(key, value)| (key.clone(), value.clone())).collect();
                if !kept.is_empty() {
                    one.insert("groupList".into(), Value::Array(kept));
                }
                Value::Object(one)
            })
            .collect();
        body.insert("itemList".into(), Value::Array(item_list_ranked(item_list)?));
        if !truthy(body.get("groupList")) {
            body.shift_remove("groupList");
        }
        let name = name_or(body.get("name"), scope_id.to_string());
        let path_list = vec![scope_path(&self.holder, scope_id)];
        let partition = text_of(&self.holder["partition"]);
        let put = Put { folder: Some(&partition), lang: "yaml", name: Some(&name), path_list: Some(&path_list), note, mode, is_note_exact: false, text: None };
        store.workspace.put(&mut store.project, KIND_SCOPE, &key_scope(&self.holder_id(), scope_id), &Value::Object(body), &put)?;
        Ok(())
    }

    fn name_default(&self, store: &Store, scope_type: &str) -> Result<String> {
        let taken: Vec<String> = self.list(store, None)?.iter().map(|one| one.get("name").map(text_of).unwrap_or_else(|| "None".into())).collect();
        Ok(name_default(type_label(scope_type), &taken))
    }
}

// ---------- the calls of the apis

fn database_of(store: &Store, scopes: &ScopeStore, database: &str) -> Result<Option<Value>> {
    let offered = holder_database_list(store, &scopes.holder)?;
    if !database.is_empty() {
        let found = offered.iter().find(|one| one["id"] == database || one.get("param").and_then(Value::as_str) == Some(database)).cloned();
        return match found {
            Some(found) => Ok(Some(found)),
            None => {
                let said: Vec<String> = offered.iter().map(|one| name_or(one.get("param"), text_of(&one["id"]))).collect();
                Err(invalid(format!("{} has no database {database}: {}", scopes.holder_name(), if said.is_empty() { "none".to_string() } else { said.join(", ") })))
            }
        };
    }
    Ok(offered.into_iter().next())
}

pub fn scope_list(store: &Store, holder_id: &str, database: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let offered = holder_database_list(store, &scopes.holder)?;
    let against = database_of(store, &scopes, database)?;
    let mut index_by: Vec<(String, EntryIndex)> = Vec::new();
    let mut out = Vec::new();
    for scope in scopes.list(store, None)? {
        let scope_type = text_or(scope.get("type"));
        if let Some(against) = &against {
            if SCOPE_TYPE_LIST.contains(&scope_type.as_str()) && !index_by.iter().any(|(one, _)| *one == scope_type) {
                index_by.push((scope_type.clone(), EntryIndex::new(&entry_list_of_database(store, &text_of(&against["id"]), &scope_type)?)));
            }
        }
        let index = index_by.iter().find(|(one, _)| *one == scope_type).map(|(_, index)| index);
        out.push(scopes.describe(&scope, index, false));
    }
    Ok(json!({ "holder": scopes.holder, "databaseList": offered, "database": against, "scopeList": out }))
}

/// what names a scope: the parameters of plans it gives their concern, the option set scopes derived from it
pub fn scope_use_list(store: &Store, scopes: &ScopeStore, scope_id: &str) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for (kind, prefix, ..) in HOLDER_LIST.iter().filter(|(kind, ..)| *kind != "database") {
        for record in store.workspace.records(Some(kind)).iter() {
            let data = plan_data_of(store, &record.key);
            for param in list_at(&data, "paramList") {
                for (key, word) in [("tableScope", "tables of concern"), ("choiceScope", "option sets of concern")] {
                    let said = param.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
                    if said.get("scope").and_then(Value::as_str) != Some(scope_id) {
                        continue;
                    }
                    if said.get("holder") == Some(&scopes.holder["id"]) {
                        out.push(json!({
                            "kind": kind, "path": format!("{prefix}{}", record.key), "name": name_or(data.get("name"), record.key.clone()),
                            "how": format!("{word} of {}", param.get("id").map(py_str).unwrap_or_else(|| "None".into())), "groupList": list_at(&said, "groupList").to_vec(),
                        }));
                    }
                }
            }
        }
    }
    for other in scopes.list(store, Some("choice"))? {
        if other["derive"].get("scope").and_then(Value::as_str) == Some(scope_id) {
            let other_id = text_of(&other["id"]);
            out.push(json!({
                "kind": "scope", "path": scope_path(&scopes.holder, &other_id), "name": name_or(other.get("name"), other_id.clone()),
                "how": "derived from it", "groupList": list_at(&other["derive"], "groupList").to_vec(),
            }));
        }
    }
    Ok(out)
}

pub fn scope_get(store: &Store, holder_id: &str, scope_id: &str, database: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope = scopes.get(store, scope_id, None)?;
    let against = database_of(store, &scopes, database)?;
    let scope_type = text_or(scope.get("type"));
    let entry_list = match &against {
        Some(against) => entry_list_of_database(store, &text_of(&against["id"]), &scope_type)?,
        None => Vec::new(),
    };
    let index = against.as_ref().map(|_| EntryIndex::new(&entry_list));
    let mut described = scopes.describe(&scope, index.as_ref(), true);
    let found: Vec<String> = list_at(&described, "logicalList").iter().map(text_of).collect();
    if truthy(scope.get("from")) && !truthy(scope["from"].get("file")) {
        let info = (|| -> Result<Value> {
            let other = ScopeStore::open(store, &text_or(scope["from"].get("holder")))?;
            let source = other.find(store, &text_or(scope["from"].get("scope")))?;
            Ok(json!({ "holderPath": other.holder["path"], "holderName": other.holder["name"], "path": source.map(|one| scope_path(&other.holder, &text_of(&one["id"]))).unwrap_or_default() }))
        })();
        described["fromInfo"] = match info {
            Ok(info) => info,
            Err(error) if crate::project::is_pass(&error) => return Err(error),
            Err(_) => Value::Null,
        };
    }
    let mut entry_by = Map::new();
    for entry in &entry_list {
        let logical = text_of(&entry["logical"]);
        if found.contains(&logical) {
            entry_by.insert(logical, entry.clone());
        }
    }
    let scope_brief: Vec<Value> = scopes.list(store, None)?.iter().map(|one| json!({ "id": one["id"], "name": name_or(one.get("name"), text_of(&one["id"])), "type": one.get("type").cloned().unwrap_or(Value::Null) })).collect();
    Ok(json!({
        "holder": scopes.holder, "databaseList": holder_database_list(store, &scopes.holder)?, "database": against, "scope": described, "entryCount": entry_list.len(),
        "entryByLogical": entry_by, "scopeList": scope_brief, "useList": scope_use_list(store, &scopes, scope_id)?,
    }))
}

pub fn scope_candidate_list(store: &Store, holder_id: &str, scope_type: Option<&Value>, database: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let Some(against) = database_of(store, &scopes, database)? else { return Ok(json!({ "database": null, "entryList": [] })) };
    let scope_type = scope_type_check(scope_type)?;
    Ok(json!({ "database": against, "entryList": entry_list_of_database(store, &text_of(&against["id"]), &scope_type)? }))
}

pub fn scope_create(store: &mut Store, holder_id: &str, scope_type: Option<&Value>, name: &str, item_list: Option<&Value>, description: &str, extra: &[(&str, Value)]) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope_type = scope_type_check(scope_type)?;
    let scope_id = id_new();
    let name = if name.trim().is_empty() { scopes.name_default(store, &scope_type)? } else { name.trim().to_string() };
    let mut data = json!({ "format": SCOPE_FORMAT, "type": scope_type, "name": name, "description": description, "itemList": item_list_check(item_list)?, "timeCreated": time_now() });
    for (key, value) in extra {
        data[*key] = value.clone();
    }
    scopes.write(store, &scope_id, &data, "made", PutMode::Version)?;
    let made = scopes.get(store, &scope_id, None)?;
    Ok(scopes.describe(&made, None, true))
}

pub fn scope_update(store: &mut Store, holder_id: &str, scope_id: &str, name: Option<&Value>, description: Option<&Value>, item_list: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    for (key, value) in [("name", name), ("description", description)] {
        if let Some(value) = value.filter(|one| !one.is_null()) {
            scope[key] = json!(py_str(value));
        }
    }
    if text_or(scope.get("name")).trim().is_empty() {
        return Err(invalid("a scope has a name"));
    }
    if let Some(item_list) = item_list.filter(|one| !one.is_null()) {
        let items: Vec<Value> = item_list_check(Some(item_list))?
            .into_iter()
            .map(|one| Value::Object(one.as_object().into_iter().flatten().filter(|(key, _)| *key != "rank").map(|(key, value)| (key.clone(), value.clone())).collect()))
            .collect();
        scope["itemList"] = Value::Array(items);
    }
    scopes.write(store, scope_id, &scope, "changed", PutMode::Version)?;
    Ok(scopes.describe(&scopes.get(store, scope_id, None)?, None, true))
}

fn with(mut value: Value, key: &str, said: Value) -> Value {
    value[key] = said;
    value
}

pub fn scope_item_add(store: &mut Store, holder_id: &str, scope_id: &str, item_list: Option<&Value>, group_list: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let before = list_at(&scope, "itemList").len();
    let group_id_list = group_id_list_resolve(&scope, group_list)?;
    let mut added = Vec::new();
    for one in item_list.and_then(Value::as_array).cloned().unwrap_or_default() {
        let one = if let Value::String(text) = &one { json!({ "logical": text }) } else { one };
        if group_id_list.is_empty() {
            added.push(one);
        } else {
            let mut groups: Vec<Value> = if one.is_object() { list_at(&one, "groupList").to_vec() } else { Vec::new() };
            groups.extend(group_id_list.iter().map(|gid| json!(gid)));
            added.push(with(one, "groupList", Value::Array(groups)));
        }
    }
    let mut all = list_at(&scope, "itemList").to_vec();
    all.extend(added);
    scope["itemList"] = Value::Array(item_list_check(Some(&Value::Array(all)))?);
    let count = list_at(&scope, "itemList").len() - before;
    scopes.write(store, scope_id, &scope, "items added", PutMode::Version)?;
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "addedCount", json!(count)))
}

pub fn scope_item_remove(store: &mut Store, holder_id: &str, scope_id: &str, item_list: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let gone: Vec<(String, String)> = item_list_check(item_list)?.iter().map(item_key).collect();
    let before = list_at(&scope, "itemList").to_vec();
    let kept: Vec<Value> = before.iter().filter(|item| !gone.contains(&item_key(item))).cloned().collect();
    let removed = before.len() - kept.len();
    scope["itemList"] = Value::Array(kept);
    scopes.write(store, scope_id, &scope, "items removed", PutMode::Version)?;
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "removedCount", json!(removed)))
}

pub fn scope_item_move(store: &mut Store, holder_id: &str, scope_id: &str, item: &Value, before: Option<&Value>, after: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let item_list = list_at(&scope, "itemList").to_vec();
    let key_list: Vec<(String, String)> = item_list.iter().map(item_key).collect();
    let scope_name = name_or(scope.get("name"), scope_id.to_string());
    let index_of = |said: &Value, what: &str| -> Result<usize> {
        let key = item_key(&item_check(said)?);
        key_list.iter().position(|one| *one == key).ok_or_else(|| {
            let shown = if said.is_object() { name_or(said.get("logical"), said.get("name").map(py_str).unwrap_or_else(|| "None".into())) } else { py_str(said) };
            not_found(format!("the scope {scope_name} has no item {shown} ({what})"))
        })
    };
    let (before, after) = (before.filter(|one| !one.is_null()), after.filter(|one| !one.is_null()));
    if before.is_some() && after.is_some() {
        return Err(invalid("an item is moved before one item, or after one, not both"));
    }
    let moved_at = index_of(item, "to move")?;
    let moved = item_list[moved_at].clone();
    let others: Vec<Value> = item_list.iter().enumerate().filter(|(index, _)| *index != moved_at).map(|(_, one)| one.clone()).collect();
    let at = match before.or(after) {
        Some(near) => {
            let index = index_of(near, "to move it beside")?;
            if index == moved_at {
                return Err(invalid("an item is moved beside another item, not beside itself"));
            }
            let place = if index > moved_at { index - 1 } else { index };
            place + usize::from(after.is_some())
        }
        None => others.len(),
    };
    let rank_at = |index: usize| text_or(others[index].get("rank"));
    let rank = rank_between(&if at > 0 { rank_at(at - 1) } else { String::new() }, &if at < others.len() { rank_at(at) } else { String::new() })?;
    let mut list = others[..at].to_vec();
    list.push(with(moved.clone(), "rank", json!(rank)));
    list.extend(others[at..].iter().cloned());
    scope["itemList"] = Value::Array(list);
    scopes.write(store, scope_id, &scope, "item moved", PutMode::Version)?;
    let key = item_key(&moved);
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "moved", json!({ "item": [key.0, key.1], "rank": rank, "index": at })))
}

pub fn scope_move(store: &mut Store, holder_id: &str, scope_id: &str, before: &str, after: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope_list = scopes.list(store, None)?;
    let by_id = |id: &str| scope_list.iter().find(|one| one["id"] == id).cloned();
    for said in [scope_id, before, after] {
        if !said.is_empty() && by_id(said).is_none() {
            return Err(not_found(format!("{} has no scope {said}", scopes.holder_name())));
        }
    }
    let moved = by_id(scope_id).unwrap_or(Value::Null);
    if let Some(beside) = by_id(if before.is_empty() { after } else { before }) {
        if beside.get("type") != moved.get("type") {
            let name_of = |one: &Value| name_or(one.get("name"), text_of(&one["id"]));
            return Err(invalid(format!(
                "{} is a scope of {} and {} one of {}: a scope is put in order among the scopes of its own type",
                name_of(&beside),
                type_word(beside.get("type")),
                name_or(moved.get("name"), scope_id.to_string()),
                type_word(moved.get("type"))
            )));
        }
    }
    let thing_list: Vec<Value> = scope_list.iter().map(|one| json!({ "id": one["id"], "rank": text_or(one.get("rank")), "partition": text_or(one.get("type")), "name": one.get("name").cloned().unwrap_or(Value::Null) })).collect();
    let written = order_move(&thing_list, scope_id, before, after, "scope")?;
    let mut rank_by_id = Map::new();
    for (one, rank) in &written {
        let data = with(by_id(one).unwrap_or(Value::Null), "rank", json!(rank));
        scopes.write(store, one, &data, "put in order", PutMode::InPlace)?;
        rank_by_id.insert(one.clone(), json!(rank));
    }
    let rank = scopes.find(store, scope_id)?.map(|one| text_or(one.get("rank"))).unwrap_or_default();
    Ok(json!({ "id": scope_id, "rank": rank, "rankById": rank_by_id }))
}

pub fn scope_missing_remove(store: &mut Store, holder_id: &str, scope_id: &str, database: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope = scopes.get(store, scope_id, None)?;
    let Some(against) = database_of(store, &scopes, database)? else { return Err(invalid(format!("{} has no database to hold the scope against", scopes.holder_name()))) };
    let index = EntryIndex::new(&entry_list_of_database(store, &text_of(&against["id"]), &text_or(scope.get("type")))?);
    let found = scope_match(list_at(&scope, "itemList"), &index);
    if list_at(&found, "missingList").is_empty() {
        return Ok(with(scopes.describe(&scope, None, true), "removedCount", json!(0)));
    }
    scope_item_remove(store, holder_id, scope_id, Some(&found["missingList"]))
}

pub fn scope_duplicate(store: &mut Store, holder_id: &str, scope_id: &str, name: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope = scopes.get(store, scope_id, None)?;
    let name = if name.trim().is_empty() { format!("{} (copy)", name_or(scope.get("name"), scope_id.to_string())) } else { name.trim().to_string() };
    scope_create(store, holder_id, scope.get("type"), &name, scope.get("itemList"), &text_or(scope.get("description")), &[("groupList", Value::Array(group_list_of(&scope)))])
}

/// a scope of another holder copied into this one, saying where it came from
pub fn scope_import(store: &mut Store, holder_id: &str, from_holder: &str, from_scope: &str, name: &str) -> Result<Value> {
    let source_store = ScopeStore::open(store, from_holder)?;
    let source = source_store.get(store, from_scope, None)?;
    if source_store.holder_id() == holder_id {
        return Err(invalid("a scope is imported from another holder: duplicate it to copy it where it is"));
    }
    let name = if name.trim().is_empty() { name_or(source.get("name"), from_scope.to_string()) } else { name.trim().to_string() };
    let from = json!({ "holder": source_store.holder_id(), "scope": from_scope, "time": time_now() });
    scope_create(store, holder_id, source.get("type"), &name, source.get("itemList"), &text_or(source.get("description")), &[("groupList", Value::Array(group_list_of(&source))), ("from", from)])
}

/// A scope read from a file (a pack of kind scope) copied into a holder a person chose, whatever held it where the
/// file was written: its items in their order, its groups, its description, and where it came from (the file, and
/// what held it there). { key, kind, name, path, folder, holder, scope }
pub fn scope_import_pack(store: &mut Store, holder_id: &str, pack: &crate::file_pack::Pack, file_name: &str, name: &str) -> Result<Value> {
    let what = if file_name.is_empty() { "the file" } else { file_name };
    if pack.kind() != KIND_SCOPE {
        return Err(invalid(format!("{what} holds a {}, not a scope", if pack.kind().is_empty() { "thing".to_string() } else { pack.kind() })));
    }
    let main = pack.item_list().first().and_then(|one| one.get("data")).cloned().unwrap_or(Value::Null);
    if !main.is_object() {
        return Err(invalid(format!("{what}: its scope is {{ type, name, itemList, groupList? }}")));
    }
    let scope_type = scope_type_check(main.get("type"))?;
    let mut group_list: Vec<Value> = Vec::new();
    for one in group_list_of(&main) {
        let said = json!({ "groupList": group_list });
        let mut group = json!({ "id": text_of(&one["id"]), "name": group_name_check(one.get("name"), &said, "")? });
        if truthy(one.get("description")) {
            group["description"] = json!(text_of(&one["description"]));
        }
        group_list.push(group);
    }
    let held = pack.value.get("heldBy").cloned().unwrap_or_else(|| json!({}));
    let file = if !file_name.is_empty() { file_name.to_string() } else if !pack.name().is_empty() { pack.name() } else { "a file".into() };
    let mut origin = Map::new();
    for (key, value) in [("file", json!(file)), ("holderName", held.get("name").cloned().unwrap_or(Value::Null)), ("holderKind", held.get("kind").cloned().unwrap_or(Value::Null)), ("time", json!(time_now()))] {
        if truthy(Some(&value)) {
            origin.insert(key.into(), value);
        }
    }
    let name = if !name.trim().is_empty() { name.trim().to_string() } else { [main.get("name"), pack.value.get("name")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default() };
    let made = scope_create(store, holder_id, Some(&json!(scope_type)), &name, main.get("itemList"), &text_or(main.get("description")), &[("groupList", Value::Array(group_list)), ("from", Value::Object(origin))])?;
    let scopes = ScopeStore::open(store, holder_id)?;
    Ok(json!({
        "key": key_scope(&scopes.holder_id(), &text_of(&made["id"])), "kind": KIND_SCOPE, "name": made["name"], "path": made["path"], "folder": scopes.holder["partition"],
        "holder": scopes.holder_id(), "scope": made,
    }))
}

/// every resource that may hold a scope, of the tool named
pub fn holder_list(store: &Store, tool: &str) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for (kind, _, _, tool_list) in HOLDER_LIST {
        if !tool.is_empty() && !tool_list.contains(&tool) {
            continue;
        }
        for record in store.workspace.records(Some(kind)) {
            if record.key.contains('.') {
                continue;
            }
            let Ok(mut one) = holder_of(store, &record.key) else { continue };
            for (key, value) in folder_describe(&text_of(&one["partition"])) {
                one[key.as_str()] = value;
            }
            out.push(one);
        }
    }
    out.sort_by(|a, b| {
        let key = |one: &Value| (HOLDER_LIST.iter().position(|(kind, ..)| one["kind"] == *kind).unwrap_or(9), text_of(&one["name"]).to_lowercase());
        key(a).cmp(&key(b))
    });
    Ok(out)
}

pub fn scope_import_candidate_list(store: &Store, holder_id: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut related: Vec<String> = Vec::new();
    if scopes.holder["kind"] == "database" {
        for (kind, ..) in HOLDER_LIST.iter().filter(|(kind, ..)| *kind != "database") {
            for record in store.workspace.records(Some(kind)) {
                let data = plan_data_of(store, &record.key);
                if list_at(&data, "paramList").iter().any(|param| param.get("type").and_then(Value::as_str) == Some("database") && param.get("database") == Some(&scopes.holder["id"])) {
                    related.push(record.key.clone());
                }
            }
        }
    } else {
        related = holder_database_list(store, &scopes.holder)?.iter().map(|one| text_of(&one["id"])).collect();
    }
    let mut seen: Vec<String> = Vec::new();
    let mut out = Vec::new();
    for other in related {
        if seen.contains(&other) {
            continue;
        }
        seen.push(other.clone());
        let other_store = ScopeStore::open(store, &other)?;
        for scope in other_store.list(store, None)? {
            let mut one = other_store.describe(&scope, None, false);
            one["holderName"] = other_store.holder["name"].clone();
            one["holderPath"] = other_store.holder["path"].clone();
            out.push(one);
        }
    }
    Ok(json!({ "scopeList": out }))
}

#[allow(clippy::too_many_arguments)]
pub fn scope_derive(store: &mut Store, holder_id: &str, scope_id: &str, kind: Option<&Value>, database: &str, name: &str, into: &str, group_list: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let table_scope = scopes.get(store, scope_id, Some("table"))?;
    let kind = choice_kind_check(kind)?;
    let group_id_list = group_id_list_resolve(&table_scope, group_list)?;
    let Some(against) = database_of(store, &scopes, database)? else {
        return Err(invalid(format!("{} has no database to read the option sets of its tables from", scopes.holder_name())));
    };
    let reading = reading_active(&store.workspace, &text_of(&against["id"]))?;
    let schema = reading["schema"].clone();
    let entries: Vec<Value> = list_at(&schema, "tableList").iter().map(|table| entry_of("table", table)).collect();
    let found = scope_match(&scope_item_list_of(&table_scope, &group_id_list), &EntryIndex::new(&entries));
    if truthy(found.get("isEmpty")) {
        return Err(invalid(format!(
            "none of the tables of {} was read with its columns in {}: scan its tables first",
            name_or(table_scope.get("name"), scope_id.to_string()),
            text_of(&against["name"])
        )));
    }
    let wanted: Vec<String> = list_at(&found, "logicalList").iter().map(text_of).collect();
    let tables: Vec<Value> = list_at(&schema, "tableList").iter().filter(|table| wanted.contains(&text_of(&table["logical"]))).cloned().collect();
    let derived = choice_list_of_tables(&tables, &by_name_of(list_at(&schema, "choiceList"), "name"), &kind);
    let item_list: Vec<Value> = list_at(&derived, "choiceList").iter().map(|choice| item_of_entry(&entry_of("choice", choice))).collect();
    let mut derive = json!({ "scope": scope_id, "kind": kind, "database": against["id"], "time": time_now() });
    if !group_id_list.is_empty() {
        derive["groupList"] = json!(group_id_list);
    }
    let out = if !into.is_empty() {
        let mut scope = scopes.get(store, into, Some("choice"))?;
        scope["itemList"] = Value::Array(item_list_check(Some(&Value::Array(item_list)))?);
        scope["derive"] = derive;
        scopes.write(store, into, &scope, "derived again", PutMode::Version)?;
        scopes.describe(&scopes.get(store, into, None)?, None, true)
    } else {
        let label = match kind.as_str() {
            "both" => "option sets",
            "local" => "local option sets",
            _ => "global option sets",
        };
        let group_names: Vec<String> = group_id_list
            .iter()
            .map(|gid| group_list_of(&table_scope).iter().find(|one| one["id"] == gid.as_str()).map(|one| name_or(one.get("name"), gid.clone())).unwrap_or_default())
            .collect();
        let said = scope_ref_text(&name_or(table_scope.get("name"), scope_id.to_string()), &group_names);
        let name = if name.trim().is_empty() { format!("{said}: {label}") } else { name.trim().to_string() };
        scope_create(store, holder_id, Some(&json!("choice")), &name, Some(&Value::Array(item_list)), "", &[("derive", derive)])?
    };
    let mut out = out;
    out["tableCount"] = json!(wanted.len());
    out["tableMissingCount"] = found["missingCount"].clone();
    out["unknownList"] = derived["unknownList"].clone();
    Ok(out)
}

// ---------- the groups of a scope

pub fn scope_group_create(store: &mut Store, holder_id: &str, scope_id: &str, name: &str, description: &str, item_list: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let mut group_list = group_list_of(&scope);
    if group_list.len() >= GROUP_MAX {
        return Err(invalid(format!("a scope holds {GROUP_MAX} groups at most")));
    }
    let said = if name.trim().is_empty() {
        let taken: Vec<String> = group_list.iter().map(|one| one.get("name").map(text_of).unwrap_or_else(|| "None".into())).collect();
        name_default("Group", &taken)
    } else {
        name.trim().to_string()
    };
    let said = group_name_check(Some(&json!(said)), &scope, "")?;
    let mut group = json!({ "id": id_new(), "name": said });
    if !description.is_empty() {
        group["description"] = json!(description);
    }
    group_list.push(group.clone());
    scope["groupList"] = Value::Array(group_list);
    if let Some(item_list) = item_list.and_then(Value::as_array).filter(|list| !list.is_empty()) {
        let mut all = list_at(&scope, "itemList").to_vec();
        for one in item_list {
            let checked = item_list_check(Some(&json!([one])))?.remove(0);
            all.push(with(checked, "groupList", json!([group["id"]])));
        }
        scope["itemList"] = Value::Array(item_list_check(Some(&Value::Array(all)))?);
    }
    scopes.write(store, scope_id, &scope, &format!("group {}", text_of(&group["name"])), PutMode::Version)?;
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "group", group))
}

fn group_required(scope: &Value, scope_id: &str, group: &str) -> Result<Value> {
    group_find(scope, group).ok_or_else(|| not_found(format!("{} has no group {group}", name_or(scope.get("name"), scope_id.to_string()))))
}

pub fn scope_group_update(store: &mut Store, holder_id: &str, scope_id: &str, group: &str, name: Option<&Value>, description: Option<&Value>) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let mut found = group_required(&scope, scope_id, group)?;
    let gid = text_of(&found["id"]);
    if let Some(name) = name.filter(|one| !one.is_null()) {
        found["name"] = json!(group_name_check(Some(name), &scope, &gid)?);
    }
    if let Some(description) = description.filter(|one| !one.is_null()) {
        found["description"] = json!(py_str(description));
    }
    scope["groupList"] = Value::Array(group_list_of(&scope).into_iter().map(|one| if one["id"] == gid.as_str() { found.clone() } else { one }).collect());
    scopes.write(store, scope_id, &scope, &format!("group {}", text_of(&found["name"])), PutMode::Version)?;
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "group", found))
}

pub fn scope_group_item_set(store: &mut Store, holder_id: &str, scope_id: &str, group: &str, item_list: Option<&Value>, is_in: bool) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let found = group_required(&scope, scope_id, group)?;
    let wanted = item_list_check(item_list)?;
    let changed;
    if is_in {
        let mut all = list_at(&scope, "itemList").to_vec();
        all.extend(wanted.iter().map(|one| with(one.clone(), "groupList", json!([found["id"]]))));
        scope["itemList"] = Value::Array(item_list_check(Some(&Value::Array(all)))?);
        changed = wanted.len();
    } else {
        let gone: Vec<(String, String)> = wanted.iter().map(item_key).collect();
        let mut count = 0;
        let kept: Vec<Value> = list_at(&scope, "itemList")
            .iter()
            .map(|item| {
                if gone.contains(&item_key(item)) && list_at(item, "groupList").contains(&found["id"]) {
                    count += 1;
                    with(item.clone(), "groupList", Value::Array(list_at(item, "groupList").iter().filter(|gid| **gid != found["id"]).cloned().collect()))
                } else {
                    item.clone()
                }
            })
            .collect();
        scope["itemList"] = Value::Array(kept);
        changed = count;
    }
    let note = format!("group {}: items {}", text_of(&found["name"]), if is_in { "added" } else { "taken out" });
    scopes.write(store, scope_id, &scope, &note, PutMode::Version)?;
    let mut out = with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "group", found);
    out["changedCount"] = json!(changed);
    Ok(out)
}

pub fn scope_group_remove(store: &mut Store, holder_id: &str, scope_id: &str, group: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let mut scope = scopes.get(store, scope_id, None)?;
    let found = group_required(&scope, scope_id, group)?;
    let used: Vec<Value> = scope_use_list(store, &scopes, scope_id)?.into_iter().filter(|one| list_at(one, "groupList").contains(&found["id"])).collect();
    if !used.is_empty() {
        let said: Vec<String> = used.iter().take(4).map(|one| format!("{} ({})", text_of(&one["name"]), text_of(&one["how"]))).collect();
        return Err(conflict(format!("the group {} is named by {}: choose another there first", text_of(&found["name"]), said.join(", "))));
    }
    scope["groupList"] = Value::Array(group_list_of(&scope).into_iter().filter(|one| one["id"] != found["id"]).collect());
    scopes.write(store, scope_id, &scope, &format!("group {} removed", text_of(&found["name"])), PutMode::Version)?;
    Ok(with(scopes.describe(&scopes.get(store, scope_id, None)?, None, true), "removed", found["id"].clone()))
}

fn ref_said(store: &Store, scopes: &ScopeStore, scope: &Value, group_id_list: &[String], database: &str, is_select: bool) -> Result<Value> {
    let item_list = scope_item_list_of(scope, group_id_list);
    let group_names: Vec<String> = group_id_list
        .iter()
        .map(|gid| group_list_of(scope).iter().find(|one| one["id"] == gid.as_str()).map(|one| name_or(one.get("name"), gid.clone())).unwrap_or_default())
        .collect();
    let mut reference = json!({ "holder": scopes.holder["id"], "scope": scope["id"] });
    if !group_id_list.is_empty() {
        reference["groupList"] = json!(group_id_list);
    }
    let scope_name = name_or(scope.get("name"), text_of(&scope["id"]));
    let mut out = json!({ "ref": reference, "text": scope_ref_text(&scope_name, &group_names), "type": scope.get("type").cloned().unwrap_or(Value::Null), "itemCount": item_list.len() });
    if is_select {
        out["logicalList"] = json!([]);
        out["missingCount"] = json!(0);
        out["warningList"] = json!([]);
    }
    if let Some(against) = database_of(store, scopes, database)? {
        let index = EntryIndex::new(&entry_list_of_database(store, &text_of(&against["id"]), &text_or(scope.get("type")))?);
        let found = scope_match(&item_list, &index);
        out["database"] = against;
        out["logicalList"] = found["logicalList"].clone();
        out["missingCount"] = found["missingCount"].clone();
        out["warningList"] = found["warningList"].clone();
    }
    Ok(out)
}

pub fn scope_ref_resolve(store: &Store, holder_id: &str, text: &str, database: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let (scope_word, group_word) = scope_ref_text_parse(text)?;
    let scope = match scopes.find(store, &scope_word)? {
        Some(scope) => scope,
        None => scopes.list(store, None)?.into_iter().find(|one| text_or(one.get("name")).trim().to_lowercase() == scope_word.to_lowercase()).ok_or_else(|| not_found(format!("{} has no scope {scope_word}", scopes.holder_name())))?,
    };
    let group_id_list = group_id_list_resolve(&scope, Some(&json!(group_word)))?;
    ref_said(store, &scopes, &scope, &group_id_list, database, false)
}

pub fn scope_ref_select(store: &Store, reference: &Value, database: &str) -> Result<Value> {
    if !reference.is_object() || !truthy(reference.get("holder")) || !truthy(reference.get("scope")) {
        return Err(invalid("a scope is named { holder, scope, groupList? }"));
    }
    let scopes = ScopeStore::open(store, &text_of(&reference["holder"]))?;
    let scope = scopes.get(store, &text_of(&reference["scope"]), None)?;
    let said: Vec<Value> = list_at(reference, "groupList").iter().map(|one| json!(text_of(one))).collect();
    let said = Value::Array(said);
    let group_id_list = group_id_list_resolve(&scope, if list_at(&said, "").is_empty() && said.as_array().is_some_and(Vec::is_empty) { None } else { Some(&said) })?;
    ref_said(store, &scopes, &scope, &group_id_list, database, true)
}

pub fn scope_remove(store: &mut Store, holder_id: &str, scope_id: &str) -> Result<Value> {
    let scopes = ScopeStore::open(store, holder_id)?;
    let scope = scopes.get(store, scope_id, None)?;
    let used: Vec<Value> = scope_use_list(store, &scopes, scope_id)?.into_iter().filter(|one| one["kind"] == "check-plan" || one["kind"] == "mig-plan").collect();
    if !used.is_empty() {
        let said: Vec<String> = used.iter().take(4).map(|one| format!("{} its {}", text_of(&one["name"]), text_of(&one["how"]))).collect();
        return Err(conflict(format!("{} gives {}: choose another scope there first", name_or(scope.get("name"), scope_id.to_string()), said.join(", "))));
    }
    store.workspace.remove(&key_scope(&scopes.holder_id(), scope_id))?;
    Ok(json!({ "removed": scope_id, "holder": scopes.holder["id"] }))
}

// ---------- a reading narrowed by scopes (scope_set.py)

/// a scope named by something using it: { holder?, scope, groupList? }, or for option sets { from: tables, kind }
pub fn scope_ref_check(reference: Option<&Value>, scope_type: &str) -> Result<Option<Value>> {
    let Some(reference) = reference.filter(|one| truthy(Some(one))) else { return Ok(None) };
    if !reference.is_object() {
        return Err(invalid("a scope is named { holder, scope }"));
    }
    if reference.get("from").and_then(Value::as_str) == Some("tables") {
        if scope_type != "choice" {
            return Err(invalid("only the option sets of concern are derived from the tables of concern"));
        }
        let kind = name_or(reference.get("kind"), "both".to_string());
        if !CHOICE_KIND_LIST.contains(&kind.as_str()) {
            return Err(invalid("the option sets derived from the tables of concern are one of ['both', 'local', 'global']"));
        }
        return Ok(Some(json!({ "from": "tables", "kind": kind })));
    }
    if !truthy(reference.get("scope")) {
        return Err(invalid("a scope is named by its id: { holder, scope }"));
    }
    let group_list = match reference.get("groupList").filter(|one| truthy(Some(one))) {
        None => Vec::new(),
        Some(Value::Array(list)) if list.iter().all(Value::is_string) => list.iter().map(text_of).collect::<Vec<_>>(),
        Some(_) => return Err(invalid("the groups of a scope are named by a list of their ids: { holder, scope, groupList }")),
    };
    let mut groups: Vec<String> = Vec::new();
    for one in group_list {
        if !one.is_empty() && one != "all" && !groups.contains(&one) {
            groups.push(one);
        }
    }
    let mut out = Map::new();
    if truthy(reference.get("holder")) {
        out.insert("holder".into(), json!(py_str(&reference["holder"])));
    }
    out.insert("scope".into(), json!(py_str(&reference["scope"])));
    if !groups.is_empty() {
        out.insert("groupList".into(), json!(groups));
    }
    Ok(Some(Value::Object(out)))
}

fn scope_read(store: &Store, reference: &Value, scope_type: &str) -> Result<std::result::Result<Value, String>> {
    let scopes = match ScopeStore::open(store, &text_or(reference.get("holder"))) {
        Ok(scopes) => scopes,
        Err(error) if crate::project::is_pass(&error) => return Err(error),
        Err(_) => return Ok(Err(format!("the scope {} is of a resource that is gone", reference.get("scope").map(py_str).unwrap_or_else(|| "None".into())))),
    };
    let scope_id = text_of(&reference["scope"]);
    let Some(found) = scopes.find(store, &scope_id)? else { return Ok(Err(format!("{} has no scope {scope_id} (any more)", scopes.holder_name()))) };
    let name = name_or(found.get("name"), scope_id.clone());
    if found.get("type").and_then(Value::as_str) != Some(scope_type) {
        return Ok(Err(format!("{name} is a scope of {}, not of {}", type_word(found.get("type")), type_word(Some(&json!(scope_type))))));
    }
    let name_by: Vec<(String, String)> = group_list_of(&found).iter().map(|one| (text_of(&one["id"]), name_or(one.get("name"), text_of(&one["id"])))).collect();
    let said_groups: Vec<String> = list_at(reference, "groupList").iter().map(text_of).collect();
    let gone: Vec<String> = said_groups.iter().filter(|one| !name_by.iter().any(|(id, _)| id == *one)).cloned().collect();
    if !gone.is_empty() {
        return Ok(Err(format!("the scope {name} has no group {} (any more)", gone.join(", "))));
    }
    let group_name_list: Vec<String> = said_groups.iter().map(|one| name_by.iter().find(|(id, _)| id == one).map(|(_, name)| name.clone()).unwrap_or_default()).collect();
    let mut out = found.clone();
    out["itemList"] = Value::Array(scope_item_list_of(&found, &said_groups));
    out["holderName"] = scopes.holder["name"].clone();
    out["holderKind"] = scopes.holder["kind"].clone();
    out["path"] = json!(format!("{}/scope/{}", text_of(&scopes.holder["path"]), text_of(&found["id"])));
    out["groupNameList"] = json!(group_name_list);
    out["text"] = json!(scope_ref_text(&name, &group_name_list));
    Ok(Ok(out))
}

/// a reading with what is of concern alone: { ...reading narrowed, concern, problemList }
pub fn reading_scoped(store: &Store, reading: &Value, table_ref: Option<&Value>, choice_ref: Option<&Value>) -> Result<Value> {
    let schema = reading.get("schema").cloned().unwrap_or_else(|| json!({}));
    let table_all = list_at(&schema, "tableList").to_vec();
    let choice_all = list_at(&schema, "choiceList").to_vec();
    let mut problem_list: Vec<Value> = Vec::new();
    let mut concern = Map::new();
    concern.insert("tableTotal".into(), json!(table_all.len()));
    concern.insert("choiceTotal".into(), json!(choice_all.len()));
    let narrow = |reference: &Value, scope_type: &str, thing_list: &[Value], key: &str, problem_list: &mut Vec<Value>, concern: &mut Map<String, Value>| -> Result<Vec<Value>> {
        let word = if scope_type == "table" { "tables" } else { "option sets" };
        let scope = match scope_read(store, reference, scope_type)? {
            Ok(scope) => scope,
            Err(why) => {
                problem_list.push(json!({ "level": "error", "message": format!("its {word} of concern: {why}") }));
                concern.insert(key.into(), with(reference.clone(), "isMissing", json!(true)));
                return Ok(Vec::new());
            }
        };
        let entries: Vec<Value> = thing_list.iter().map(|thing| entry_of(scope_type, thing)).collect();
        let found = scope_match(list_at(&scope, "itemList"), &EntryIndex::new(&entries));
        let mut said = reference.as_object().cloned().unwrap_or_default();
        said.insert("name".into(), json!(name_or(scope.get("name"), text_of(&scope["id"]))));
        said.insert("text".into(), scope["text"].clone());
        said.insert("groupNameList".into(), scope["groupNameList"].clone());
        said.insert("holderName".into(), scope["holderName"].clone());
        said.insert("holderKind".into(), scope["holderKind"].clone());
        said.insert("path".into(), scope["path"].clone());
        said.insert("itemCount".into(), json!(list_at(&scope, "itemList").len()));
        said.insert("matchCount".into(), json!(list_at(&found, "logicalList").len()));
        said.insert("missingCount".into(), found["missingCount"].clone());
        said.insert("missingList".into(), json!(list_at(&found, "missingList").iter().take(50).map(|one| name_or(one.get("logical"), text_or(one.get("name")))).collect::<Vec<_>>()));
        concern.insert(key.into(), Value::Object(said));
        let name = text_of(&scope["text"]);
        if truthy(found.get("isEmpty")) {
            let message = if truthy(scope.get("itemList")) { format!("none of the {word} of the scope {name} was read: nothing is of concern") } else { format!("the scope {name} is empty: nothing is of concern") };
            problem_list.push(json!({ "level": "error", "message": message }));
            return Ok(Vec::new());
        }
        for text in list_at(&found, "warningList") {
            problem_list.push(json!({ "level": "warning", "message": format!("the scope {name}: {}", text_of(text)) }));
        }
        let wanted: Vec<String> = list_at(&found, "logicalList").iter().map(text_of).collect();
        let name_key = if scope_type == "table" { "logical" } else { "name" };
        Ok(thing_list.iter().filter(|thing| wanted.contains(&text_of(&thing[name_key]))).cloned().collect())
    };
    let table_list = match table_ref {
        Some(reference) => narrow(reference, "table", &table_all, "tableScope", &mut problem_list, &mut concern)?,
        None => table_all.clone(),
    };
    let choice_list = match choice_ref {
        Some(reference) if reference.get("from").and_then(Value::as_str) == Some("tables") => {
            let kind = name_or(reference.get("kind"), "both".to_string());
            let derived = choice_list_of_tables(&table_list, &by_name_of(&choice_all, "name"), &kind);
            let unknown = list_at(&derived, "unknownList").to_vec();
            concern.insert("choiceScope".into(), with(reference.clone(), "unknownCount", json!(unknown.len())));
            if !unknown.is_empty() {
                let shown: Vec<String> = unknown.iter().take(6).map(|one| text_of(&one["name"])).collect();
                problem_list.push(json!({ "level": "warning", "message": format!("{} option sets its tables of concern use were not read: {}", unknown.len(), shown.join(", ")) }));
            }
            list_at(&derived, "choiceList").to_vec()
        }
        Some(reference) => narrow(reference, "choice", &choice_all, "choiceScope", &mut problem_list, &mut concern)?,
        None => choice_all.clone(),
    };
    let mut out = reading.as_object().cloned().unwrap_or_default();
    if table_ref.is_none() && choice_ref.is_none() {
        concern.insert("tableCount".into(), json!(table_all.len()));
        concern.insert("choiceCount".into(), json!(choice_all.len()));
        out.insert("concern".into(), Value::Object(concern));
        out.insert("problemList".into(), json!([]));
        return Ok(Value::Object(out));
    }
    let table_set: Vec<String> = table_list.iter().map(|table| text_of(&table["logical"])).collect();
    let choice_set: Vec<String> = choice_list.iter().map(|choice| text_of(&choice["name"])).collect();
    let mut tables = table_list.clone();
    tables.sort_by_key(|one| text_of(&one["logical"]));
    let mut choices = choice_list.clone();
    choices.sort_by_key(|one| text_of(&one["name"]));
    let many: Vec<Value> = list_at(&schema, "relationshipManyToManyList")
        .iter()
        .filter(|rel| {
            let in_set = |key: &str| rel.get(key).and_then(Value::as_str).is_some_and(|one| table_set.iter().any(|logical| logical == one));
            in_set("intersect") || (in_set("table1") && in_set("table2"))
        })
        .cloned()
        .collect();
    let mut narrowed = schema.as_object().cloned().unwrap_or_default();
    narrowed.insert("tableList".into(), Value::Array(tables));
    narrowed.insert("choiceList".into(), Value::Array(choices));
    narrowed.insert("relationshipManyToManyList".into(), Value::Array(many));
    let narrowed = Value::Object(narrowed);
    let keep = |key: &str, set: &[String]| -> Value { Value::Object(reading.get(key).and_then(Value::as_object).into_iter().flatten().filter(|(name, _)| set.contains(name)).map(|(name, value)| (name.clone(), value.clone())).collect()) };
    let table_time = keep("tableTime", &table_set);
    let time = table_time.as_object().and_then(|map| map.values().map(text_of).max()).map(Value::String).unwrap_or_else(|| reading["meta"].get("time").cloned().unwrap_or(Value::Null));
    let mut meta = reading.get("meta").and_then(Value::as_object).cloned().unwrap_or_default();
    meta.insert("hash".into(), json!(schema_hash(&narrowed)));
    meta.insert("tableCount".into(), json!(table_list.len()));
    meta.insert("choiceCount".into(), json!(choice_list.len()));
    meta.insert("time".into(), time);
    concern.insert("tableCount".into(), json!(table_list.len()));
    concern.insert("choiceCount".into(), json!(choice_list.len()));
    out.insert("schema".into(), narrowed);
    out.insert("tableTime".into(), table_time);
    out.insert("tableFrom".into(), keep("tableFrom", &table_set));
    out.insert("choiceFrom".into(), keep("choiceFrom", &choice_set));
    out.insert("meta".into(), Value::Object(meta));
    out.insert("concern".into(), Value::Object(concern));
    out.insert("problemList".into(), Value::Array(problem_list));
    Ok(Value::Object(out))
}

pub fn is_pass(error: &Error) -> bool {
    crate::project::is_pass(error)
}
