//! The SQL queries a person keeps, and the T-SQL texts they are written from (doc/s2f_impl_query.md,
//! doc/s2f_impl_tsql.md), as python's `dmt/sql2fetchxml/query_store.py` and `tsql_store.py` keep them: the
//! data items of one frontend object of the doc page of the project, of the type db-migration.sql2fetchxml,
//! written through react-doc's Rust core.
//!
//! ```text
//! a query        a data item of the kind sql-query, key query.{id}: its text is the SQL, every saved change
//!                a version of the item. A query is a conversion: what its text is written as (target)
//! a T-SQL text   a data item of the kind tsql-text, key tsql.{id}: a text with versions numbered 1, 2, 3 ...
//!                A query may take its text from a version of one (source): bound to that version
//! the entry      what is said of each as a whole: queryById, groupById, tsqlById
//! {project}/dmt-project.yaml   sql2fetchxml: { object: frontend:{id} }   made by the first thing kept
//! ```
//!
//! Things stand in a tree a person puts in order, one per place (each conversion, and the T-SQL texts): the
//! groups and the things in no group, the things of a group, each ordered by its rank.

use std::collections::HashMap;
use std::path::PathBuf;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{text_of, truthy};
use dmt_core::ids::{id_new, time_now};
use dmt_core::project::Project;
use dmt_core::rank::{rank_between, rank_list_fill};
use dmt_core::workspace::core_error;
use react_doc_core::asset::SaveMode;
use react_doc_core::{DocPage, ItemWrite, ObjectCreate, ObjectFrontend, ObjectItemCreate};

use crate::runtime::runtime_of;

pub const TYPE_SQL2FETCHXML: &str = "db-migration.sql2fetchxml";
pub const PARTITION: &str = "main";
pub const KIND_QUERY: &str = "sql-query";
pub const KIND_TSQL: &str = "tsql-text";
pub const PROJECT_KEY: &str = "sql2fetchxml";
pub const ROOT_PATH: &str = "/sql2fetchxml";
/// what a query is written as: one FetchXML query, or a program in C# or in JavaScript
pub const TARGET_LIST: [&str; 3] = ["fetchxml", "csharp", "javascript"];
/// the T-SQL texts kept on their own: a place of the tree beside the conversions
pub const TSQL: &str = "tsql";
pub const PLACE_LIST: [&str; 4] = ["fetchxml", "csharp", "javascript", "tsql"];
pub const TSQL_PATH: &str = "/sql2fetchxml/tsql";
/// the conversions, one per target: (target, kind, label, text)
pub const FEATURE_LIST: [(&str, &str, &str, &str); 3] = [
    ("fetchxml", "sql2fetchxml", "SQL to FetchXML", "a FetchXML query"),
    ("csharp", "tsql2csharp", "T-SQL to C#", "a C# program"),
    ("javascript", "tsql2javascript", "T-SQL to JavaScript", "a JavaScript program"),
];
pub const PLAYGROUND_OVERVIEW_PATH: &str = "/sql2fetchxml/playground";
const OBJECT_NAME: &str = "SQL queries";
const NAME_WORD: &str = "T-SQL";
/// the types of the tool's react-doc package: the kinds and partitions of the object
const TYPE_TEXT: &str = include_str!("../../react-doc-package/db-migration-tool/type.yaml");

fn query_key(query_id: &str) -> String {
    format!("query.{query_id}")
}

fn tsql_key(tsql_id: &str) -> String {
    format!("tsql.{tsql_id}")
}

fn option_key(target: &str) -> Option<&'static str> {
    match target {
        "csharp" => Some("csharpOption"),
        "javascript" => Some("javascriptOption"),
        _ => None,
    }
}

pub fn target_check(target: &Value) -> Result<String> {
    match target.as_str().filter(|one| TARGET_LIST.contains(one)) {
        Some(one) => Ok(one.to_string()),
        None => Err(invalid(format!("a query is written as one of {}", TARGET_LIST.join(", ")))),
    }
}

pub fn place_check(place: &Value) -> Result<String> {
    match place.as_str().filter(|one| PLACE_LIST.contains(one)) {
        Some(one) => Ok(one.to_string()),
        None => Err(invalid(format!("a group is of one of {}", PLACE_LIST.join(", ")))),
    }
}

/// the options of the conversion of a query to a program: only what differs from the defaults is kept
pub fn option_kept(option: Option<&Value>, language: &str) -> Result<Value> {
    let checked = crate::convert::option_check(option.filter(|one| !one.is_null()), language)?;
    let default = crate::convert::option_check(None, language)?;
    Ok(Value::Object(checked.into_iter().filter(|(key, value)| default.get(key) != Some(value)).collect()))
}

/// the metadata of a query: any JSON object
pub fn metadata_check(metadata: Option<&Value>) -> Result<Value> {
    let Some(metadata) = metadata.filter(|one| !one.is_null()) else { return Ok(json!({})) };
    match metadata.as_object() {
        Some(map) if map.keys().all(|key| !dmt_base::value::strip(key).is_empty()) => Ok(metadata.clone()),
        _ => Err(invalid("the metadata of a query is a JSON object: names with their values")),
    }
}

/// a version of a T-SQL text as a resource: /sql2fetchxml/tsql/{id}/v{number}
pub fn tsql_version_path(tsql_id: &str, number: i64) -> String {
    format!("{TSQL_PATH}/{tsql_id}/v{number}")
}

fn s<'a>(map: &'a Value, key: &str) -> &'a str {
    map.get(key).and_then(Value::as_str).unwrap_or("")
}

/// python's `value or ''` of a text kept
fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a file of the item read as python's text_read reads it: its line breaks made \n
fn text_read(path: &std::path::Path) -> Option<String> {
    std::fs::read(path).ok().map(|bytes| String::from_utf8_lossy(&bytes).replace("\r\n", "\n").replace('\r', "\n"))
}

/// an item of the object: its folder and what its item.yaml says
struct Item {
    dir: PathBuf,
    meta: react_doc_core::asset::item::ItemMeta,
}

impl Item {
    fn file_ext(&self) -> &str {
        if self.meta.file_ext.is_empty() { "sql" } else { &self.meta.file_ext }
    }

    fn version_text(&self, version: &str) -> Option<String> {
        text_read(&self.dir.join(format!("{version}.{}", self.file_ext())))
    }

    /// the versions, the head first, as python lists them
    fn version_list(&self) -> Vec<Value> {
        self.meta
            .version_list
            .iter()
            .rev()
            .map(|one| {
                let mut out = Map::new();
                out.insert("versionId".into(), json!(one.version_id));
                out.insert("time".into(), json!(one.time));
                out.insert("note".into(), json!(one.note));
                out.insert("size".into(), json!(one.size));
                out.insert("hash".into(), json!(one.hash));
                out.insert("isHead".into(), json!(one.version_id == self.meta.version_id_head));
                out.insert("isLocked".into(), json!(one.is_locked));
                out.insert("versionIdPrevList".into(), json!(one.version_id_prev_list));
                if let Some(alias) = one.alias.as_ref().filter(|alias| !alias.is_empty()) {
                    out.insert("alias".into(), json!(alias));
                }
                Value::Object(out)
            })
            .collect()
    }
}

pub struct QueryStore {
    pub project: Project,
    object: Option<ObjectFrontend>,
}

fn page_of(project: &Project) -> DocPage {
    let mut page = DocPage::at(&project.doc_dir());
    page.type_text_add("db-migration-tool/type.yaml", TYPE_TEXT);
    page
}

impl QueryStore {
    pub fn open(project: Project) -> QueryStore {
        let reference = project.data.get(PROJECT_KEY).and_then(|one| one.get("object")).map(text_of).unwrap_or_default();
        let object = if reference.is_empty() { None } else { page_of(&project).object_open(&reference).ok() };
        QueryStore { project, object }
    }

    pub fn has_object(&self) -> bool {
        self.object.is_some()
    }

    /// the writes of the object, which is made by its first one
    fn writer(&mut self) -> Result<ObjectFrontend> {
        if let Some(object) = &self.object {
            return Ok(object.clone());
        }
        let object = page_of(&self.project)
            .object_create(&ObjectCreate {
                type_id: TYPE_SQL2FETCHXML.into(),
                name: OBJECT_NAME.into(),
                description: "The SQL queries kept by the SQL to FetchXML tool, each with the versions of its text, and the T-SQL texts they are written from".into(),
                metadata: Map::new(),
                id: None,
            })
            .map_err(core_error)?;
        object.partition_ensure(PARTITION).map_err(core_error)?;
        let mut patch = Map::new();
        patch.insert(PROJECT_KEY.into(), json!({ "object": object.reference() }));
        self.project.update(&patch)?;
        self.object = Some(object.clone());
        Ok(object)
    }

    fn reference(&self) -> String {
        self.object.as_ref().map(ObjectFrontend::reference).unwrap_or_default()
    }

    fn metadata(&self) -> Map<String, Value> {
        self.object.as_ref().and_then(|object| object.entry().ok()).map(|entry| entry.metadata).unwrap_or_default()
    }

    fn by_id(&self, key: &str) -> Map<String, Value> {
        self.metadata().get(key).and_then(Value::as_object).cloned().unwrap_or_default()
    }

    fn query_by_id(&self) -> Map<String, Value> {
        self.by_id("queryById")
    }

    fn group_by_id(&self) -> Map<String, Value> {
        self.by_id("groupById")
    }

    fn tsql_by_id(&self) -> Map<String, Value> {
        self.by_id("tsqlById")
    }

    fn entry_write(&mut self, query_by_id: Option<Map<String, Value>>, group_by_id: Option<Map<String, Value>>, tsql_by_id: Option<Map<String, Value>>) -> Result<()> {
        let object = self.writer()?;
        let mut patch = Map::new();
        if let Some(one) = query_by_id {
            patch.insert("queryById".into(), Value::Object(one));
        }
        if let Some(one) = group_by_id {
            patch.insert("groupById".into(), Value::Object(one));
        }
        if let Some(one) = tsql_by_id {
            patch.insert("tsqlById".into(), Value::Object(one));
        }
        object.metadata_merge(&patch).map_err(core_error)?;
        Ok(())
    }

    fn item(&self, key: &str) -> Option<Item> {
        let object = self.object.as_ref()?;
        let place = object.item_of(key).ok()?;
        let (dir, meta) = (place.item_dir?, place.meta?);
        if meta.is_deleted {
            return None;
        }
        Some(Item { dir, meta })
    }

    /// the rules of the asset layer for moving the head to a version or removing one, said in python's words
    /// (frontend_object_write.py) before react-doc's core is asked
    fn version_rule_check(&self, key: &str, version_id: &str, is_remove: bool) -> Result<()> {
        let Some(item) = self.item(key) else { return Ok(()) };
        if item.meta.is_locked {
            return Err(invalid("the item is locked"));
        }
        let Some(version) = item.meta.version_list.iter().find(|one| one.version_id == version_id) else {
            return Err(not_found(format!("the item has no version {version_id}")));
        };
        if !is_remove {
            return Ok(());
        }
        if version.is_locked {
            return Err(invalid("the version is locked"));
        }
        if item.meta.version_id_head == version_id {
            return Err(invalid("the head version cannot be deleted: set another head first"));
        }
        if item.meta.version_list.len() == 1 {
            return Err(invalid("the only version of an item cannot be deleted: delete the item"));
        }
        Ok(())
    }

    fn has_record(&self, key: &str) -> bool {
        self.object.as_ref().and_then(|object| object.record_of(key).ok().flatten()).is_some()
    }

    // ---------- the trees: what stands where, in which order
    /// the place each group is of. One made before groups said so is of the conversion its first query is
    /// written as (fetchxml when it holds none)
    fn group_target_by_id(&self) -> HashMap<String, String> {
        let query_by_id = self.query_by_id();
        self.group_by_id()
            .iter()
            .map(|(group_id, info)| {
                let target = s(info, "target");
                let target = if PLACE_LIST.contains(&target) {
                    target.to_string()
                } else {
                    query_by_id
                        .values()
                        .find(|query| s(query, "group") == group_id)
                        .map(|query| Some(s(query, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]).to_string())
                        .unwrap_or_else(|| TARGET_LIST[0].to_string())
                };
                (group_id.clone(), target)
            })
            .collect()
    }

    /// the group a thing stands in: the one it names, when that is a group of its place
    fn group_of(info: &Value, group_target_by_id: &HashMap<String, String>, place: Option<&str>) -> Option<String> {
        let group = s(info, "group");
        if group.is_empty() {
            return None;
        }
        let place = place.map(str::to_string).unwrap_or_else(|| Some(s(info, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]).to_string());
        (group_target_by_id.get(group) == Some(&place)).then(|| group.to_string())
    }

    /// what stands at one place, in its order: [(key, info)]; a thing given no rank yet stands after those
    /// that have one, in the order it was made
    fn sibling_list(&self, place: &str, group: Option<&str>, query_by_id: &Map<String, Value>, group_by_id: &Map<String, Value>, tsql_by_id: &Map<String, Value>) -> Vec<(String, Value)> {
        let group_target_by_id = self.group_target_by_id_of(query_by_id, group_by_id);
        let mut out: Vec<(String, Value)> = if place == TSQL {
            tsql_by_id.iter().filter(|(_, info)| Self::group_of(info, &group_target_by_id, Some(TSQL)).as_deref() == group).map(|(id, info)| (format!("tsql:{id}"), info.clone())).collect()
        } else {
            query_by_id
                .iter()
                .filter(|(_, info)| Some(s(info, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]) == place && Self::group_of(info, &group_target_by_id, None).as_deref() == group)
                .map(|(id, info)| (format!("query:{id}"), info.clone()))
                .collect()
        };
        if group.is_none() {
            out.extend(group_by_id.iter().filter(|(id, _)| group_target_by_id.get(*id).map(String::as_str) == Some(place)).map(|(id, info)| (format!("group:{id}"), info.clone())));
        }
        out.sort_by(|(key_a, a), (key_b, b)| {
            let rank = |one: &Value| Some(s(one, "rank")).filter(|rank| !rank.is_empty()).unwrap_or("~").to_string();
            (rank(a), text_or(a.get("timeCreated")), key_a.clone()).cmp(&(rank(b), text_or(b.get("timeCreated")), key_b.clone()))
        });
        out
    }

    /// group_target_by_id of the groups and queries given (python reads them from the object; a write in
    /// the middle of a change passes what it changed)
    fn group_target_by_id_of(&self, query_by_id: &Map<String, Value>, group_by_id: &Map<String, Value>) -> HashMap<String, String> {
        let _ = (query_by_id, group_by_id);
        self.group_target_by_id()
    }

    /// where each thing of a place stands in its tree read top to bottom, a group opened where it stands
    fn tree_index(&self, place: &str, query_by_id: &Map<String, Value>, group_by_id: &Map<String, Value>, tsql_by_id: &Map<String, Value>) -> HashMap<String, usize> {
        let mut out = HashMap::new();
        for (key, _) in self.sibling_list(place, None, query_by_id, group_by_id, tsql_by_id) {
            out.insert(key.clone(), out.len());
            if let Some(group_id) = key.strip_prefix("group:") {
                for (inside, _) in self.sibling_list(place, Some(group_id), query_by_id, group_by_id, tsql_by_id) {
                    out.insert(inside, out.len());
                }
            }
        }
        out
    }

    /// a rank after everything standing at a place (but the thing itself)
    fn rank_last(&self, place: &str, group: Option<&str>, query_by_id: &Map<String, Value>, group_by_id: &Map<String, Value>, key: &str, tsql_by_id: &Map<String, Value>) -> Result<String> {
        let rank_list: Vec<String> = self.sibling_list(place, group, query_by_id, group_by_id, tsql_by_id).into_iter().filter(|(one, _)| one != key).map(|(_, info)| s(&info, "rank").to_string()).collect();
        let rank_list = rank_list_fill(&rank_list)?;
        rank_between(rank_list.last().map(String::as_str).unwrap_or(""), "")
    }

    // ---------- the T-SQL texts, as a query reads them
    fn tsql_info(&self, tsql_id: &str) -> Result<Value> {
        self.tsql_by_id().get(tsql_id).filter(|one| truthy(Some(one))).cloned().ok_or_else(|| not_found(format!("no T-SQL text {tsql_id}")))
    }

    fn tsql_item(&self, tsql_id: &str) -> Result<Item> {
        self.item(&tsql_key(tsql_id)).ok_or_else(|| not_found(format!("the text of the T-SQL {tsql_id} is missing")))
    }

    fn tsql_version_text(&self, tsql_id: &str, version: &str) -> Result<String> {
        let item = self.tsql_item(tsql_id)?;
        let found = item.meta.version_list.iter().any(|one| one.version_id == version);
        match item.version_text(version).filter(|_| found) {
            Some(text) => Ok(text),
            None => {
                let name = self.tsql_info(tsql_id).map(|info| text_or(info.get("name"))).unwrap_or_default();
                Err(not_found(format!("the T-SQL text {} has no version {version}", if name.is_empty() { tsql_id.to_string() } else { name })))
            }
        }
    }

    fn version_number_of(tsql_info: &Value, version: &str) -> i64 {
        tsql_info.get("numberByVersion").and_then(|by| by.get(version)).and_then(Value::as_i64).unwrap_or(0)
    }

    /// what a query is bound to: a version of a T-SQL text there is ({ tsql, version }), or nothing
    fn source_check(&self, source: Option<&Value>) -> Result<Value> {
        let Some(source) = source.filter(|one| truthy(Some(one))) else { return Ok(Value::Null) };
        if !source.is_object() || !truthy(source.get("tsql")) || !truthy(source.get("version")) {
            return Err(invalid("a query takes its text from { tsql, version }: a T-SQL text and one of its versions"));
        }
        self.tsql_version_text(&text_of(&source["tsql"]), &text_of(&source["version"]))?;
        Ok(json!({ "tsql": source["tsql"], "version": source["version"] }))
    }

    /// the version a query is bound to, as the app shows it
    fn source_view(&self, source: Option<&Value>, tsql_by_id: &Map<String, Value>) -> Value {
        let Some(source) = source.filter(|one| truthy(Some(one))) else { return Value::Null };
        let (tsql, version) = (text_of(&source["tsql"]), text_of(&source["version"]));
        let info = tsql_by_id.get(&tsql).cloned().unwrap_or_else(|| json!({}));
        let number = Self::version_number_of(&info, &version);
        let head = s(&info, "versionHead").to_string();
        let head_number = Self::version_number_of(&info, &head);
        let is_missing = !truthy(Some(&info));
        json!({
            "tsql": tsql, "version": version, "number": number, "name": Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql.clone()), "isMissing": is_missing,
            "path": format!("{TSQL_PATH}/{tsql}"), "versionPath": if number != 0 { tsql_version_path(&tsql, number) } else { String::new() }, "isHead": version == head,
            "headNumber": head_number, "headVersion": head,
        })
    }

    /// the queries bound to a version of a T-SQL text: [{ query, name, target, path, tsql, version }]
    pub fn binding_list(&self) -> Vec<Value> {
        self.query_by_id()
            .iter()
            .filter(|(_, info)| info.get("source").is_some_and(|source| truthy(source.get("tsql"))))
            .map(|(query_id, info)| {
                json!({
                    "query": query_id, "name": Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| query_id.clone()),
                    "target": Some(s(info, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]), "path": format!("{ROOT_PATH}/query/{query_id}"),
                    "tsql": info["source"]["tsql"], "version": info["source"]["version"],
                })
            })
            .collect()
    }

    // ---------- queries
    /// the queries, in the order of the trees: of each conversion, as its tree reads top to bottom
    pub fn query_list(&self) -> Vec<Value> {
        let group_target_by_id = self.group_target_by_id();
        let (query_by_id, group_by_id, tsql_by_id) = (self.query_by_id(), self.group_by_id(), self.tsql_by_id());
        let index_by: HashMap<&str, HashMap<String, usize>> = TARGET_LIST.iter().map(|place| (*place, self.tree_index(place, &query_by_id, &group_by_id, &tsql_by_id))).collect();
        let mut view_list: Vec<Value> = query_by_id.iter().map(|(query_id, info)| self.query_view(query_id, info, &group_target_by_id, &tsql_by_id)).collect();
        let count = view_list.len();
        view_list.sort_by_key(|one| {
            let target = s(one, "target");
            (
                TARGET_LIST.iter().position(|place| *place == target).unwrap_or(0),
                index_by.get(target).and_then(|index| index.get(&format!("query:{}", s(one, "id")))).copied().unwrap_or(count),
                s(one, "id").to_string(),
            )
        });
        view_list
    }

    fn query_view(&self, query_id: &str, info: &Value, group_target_by_id: &HashMap<String, String>, tsql_by_id: &Map<String, Value>) -> Value {
        let target = Some(s(info, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]).to_string();
        let option = option_key(&target).map(|key| info.get(key).cloned().unwrap_or(Value::Null));
        let or_empty = |key: &str| info.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        json!({
            "id": query_id, "name": Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| query_id.to_string()), "description": text_or(info.get("description")),
            "metadata": or_empty("metadata"), "group": Self::group_of(info, group_target_by_id, None), "database": info.get("database").filter(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null),
            "target": target, "csharpOption": or_empty("csharpOption"), "javascriptOption": or_empty("javascriptOption"),
            "runtime": runtime_of(&target, option.as_ref().filter(|one| truthy(Some(one)))),
            "source": self.source_view(info.get("source"), tsql_by_id), "timeCreated": info.get("timeCreated").cloned().unwrap_or(Value::Null), "time": info.get("time").cloned().unwrap_or(Value::Null),
            "rank": text_or(info.get("rank")), "versionCount": info.get("versionCount").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(1)), "path": format!("{ROOT_PATH}/query/{query_id}"),
        })
    }

    fn query_info(&self, query_id: &str) -> Result<Value> {
        self.query_by_id().get(query_id).filter(|one| truthy(Some(one))).cloned().ok_or_else(|| not_found(format!("no query {query_id}")))
    }

    fn query_item(&self, query_id: &str) -> Result<Item> {
        self.item(&query_key(query_id)).ok_or_else(|| not_found(format!("the text of the query {query_id} is missing")))
    }

    /// a query with its text: of its head (or the version of a T-SQL text it is bound to), or of the version
    /// of its own text named
    pub fn query_get(&self, query_id: &str, version: Option<&str>) -> Result<Value> {
        let info = self.query_info(query_id)?;
        let view = self.query_view(query_id, &info, &self.group_target_by_id(), &self.tsql_by_id());
        let item = self.query_item(query_id)?;
        let head = item.meta.version_id_head.clone();
        let chosen = version.filter(|one| !one.is_empty()).map(str::to_string).unwrap_or_else(|| head.clone());
        let Some(mut sql) = item.version_text(&chosen) else {
            return Err(not_found(format!("the query {} has no version {chosen}", s(&view, "name"))));
        };
        let source = view["source"].clone();
        let is_own = version.is_none_or(str::is_empty);
        if !source.is_null() && is_own && !truthy(source.get("isMissing")) {
            sql = self.tsql_version_text(s(&source, "tsql"), s(&source, "version"))?;
        }
        let mut out = view.as_object().cloned().unwrap_or_default();
        out.insert("sql".into(), json!(sql));
        out.insert("isFrozen".into(), json!(!source.is_null() && is_own));
        out.insert("version".into(), json!(chosen));
        out.insert("versionIdHead".into(), json!(head));
        out.insert("versionList".into(), Value::Array(item.version_list()));
        let relative = pathdiff(&item.dir, &self.project.root);
        out.insert("dir".into(), json!(relative));
        out.insert("object".into(), json!(self.reference()));
        Ok(Value::Object(out))
    }

    fn refer_check(&self, group: Option<&str>, database: Option<&str>, target: Option<&str>) -> Result<()> {
        if let Some(group) = group.filter(|one| !one.is_empty()) {
            let group_by_id = self.group_by_id();
            let Some(info) = group_by_id.get(group) else { return Err(not_found(format!("no group {group}"))) };
            if let Some(target) = target {
                let held = self.group_target_by_id().get(group).cloned().unwrap_or_default();
                if held != target {
                    let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| group.to_string());
                    return Err(invalid(format!("the group {name} holds things of {held}: a query written as {target} stands in a group of its own conversion")));
                }
            }
        }
        if let Some(database) = database.filter(|one| !one.is_empty()) {
            dmt_core::resource::Store::open(dmt_core::project::Project::open(&self.project.root)?)?.database_get(database)?;
        }
        Ok(())
    }

    /// a query kept. Without a text it starts with the first example of its target, without a name it has
    /// the next free one. source: a version of a T-SQL text it is bound to
    #[allow(clippy::too_many_arguments)]
    pub fn query_create(&mut self, sql: Option<&Value>, name: &str, description: &str, metadata: Option<&Value>, group: Option<&str>, database: Option<&str>, target: &Value, csharp_option: Option<&Value>, javascript_option: Option<&Value>, source: Option<&Value>) -> Result<Value> {
        let target = target_check(target)?;
        let source = self.source_check(source)?;
        let mut sql = sql.cloned().filter(|one| !one.is_null());
        if !source.is_null() {
            sql = Some(json!(self.tsql_version_text(s(&source, "tsql"), s(&source, "version"))?));
        }
        let sql = match sql {
            Some(sql) => sql,
            None => json!(crate::example::example_list(Some(&target)).first().map(|one| s(one, "sql").to_string()).unwrap_or_default()),
        };
        let Some(sql) = sql.as_str().map(str::to_string) else { return Err(invalid("the text of a query is SQL")) };
        let metadata = metadata_check(metadata)?;
        let csharp = option_kept(csharp_option, "csharp")?;
        let javascript = option_kept(javascript_option, "javascript")?;
        self.refer_check(group, database, Some(&target))?;
        let object = self.writer()?;
        let mut query_by_id = self.query_by_id();
        let name = Some(dmt_base::value::strip(name).to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| {
            let taken: Vec<String> = query_by_id.values().map(|one| one.get("name").map(crate::plan::py_str).unwrap_or_else(|| "None".into())).collect();
            dmt_core::resource::name_default("Query", &taken)
        });
        let query_id = id_new();
        let mut input = ObjectItemCreate::text(KIND_QUERY, &query_key(&query_id), "sql");
        input.name = name.clone();
        input.path_list = vec![format!("/query/{query_id}")];
        input.partition = PARTITION.into();
        input.group_path = Some("query".into());
        input.note = "made".into();
        object.item_create(&input, sql.as_bytes()).map_err(core_error)?;
        let now = time_now();
        let group = group.filter(|one| !one.is_empty()).map(str::to_string);
        let rank = self.rank_last(&target, group.as_deref(), &query_by_id, &self.group_by_id(), "", &self.tsql_by_id())?;
        query_by_id.insert(
            query_id.clone(),
            json!({
                "name": name, "description": description, "metadata": metadata, "group": group, "database": database.filter(|one| !one.is_empty()),
                "target": target, "csharpOption": csharp, "javascriptOption": javascript, "source": source, "timeCreated": now, "time": now, "versionCount": 1, "rank": rank,
            }),
        );
        self.entry_write(Some(query_by_id), None, None)?;
        self.query_get(&query_id, None)
    }

    /// what is said of a query changed, and with sql its own text: a new version when the text differs from
    /// the head, with the note given
    pub fn query_update(&mut self, query_id: &str, patch: &Map<String, Value>) -> Result<Value> {
        let mut info = self.query_info(query_id)?.as_object().cloned().unwrap_or_default();
        let known = ["sql", "note", "name", "description", "metadata", "group", "database", "target", "csharpOption", "javascriptOption", "source"];
        let mut unknown: Vec<&String> = patch.keys().filter(|key| !known.contains(&key.as_str())).collect();
        if !unknown.is_empty() {
            unknown.sort();
            return Err(invalid(format!("a query has no {}", unknown.iter().map(|one| one.as_str()).collect::<Vec<_>>().join(", "))));
        }
        let object = self.writer()?;
        let source_before = info.get("source").filter(|one| truthy(Some(one))).cloned();
        if patch.contains_key("source") {
            let checked = self.source_check(patch.get("source"))?;
            info.insert("source".into(), checked);
        }
        let source_now = info.get("source").filter(|one| truthy(Some(one))).cloned();
        if patch.contains_key("sql") {
            if let Some(source) = &source_now {
                let tsql_info = self.tsql_info(s(source, "tsql"))?;
                let name = Some(text_or(tsql_info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| s(source, "tsql").to_string());
                return Err(invalid(format!(
                    "the text of the query is version {} of the T-SQL text {name}: it is frozen. Let it go first to change the text here, or change the T-SQL text as a new version",
                    Self::version_number_of(&tsql_info, s(source, "version"))
                )));
            }
        }
        if patch.contains_key("name") {
            let name = dmt_base::value::strip(&text_or(patch.get("name"))).to_string();
            if name.is_empty() {
                return Err(invalid("a name is not empty"));
            }
            info.insert("name".into(), json!(name));
            object.item_record_set(&query_key(query_id), Some(&name), None, None).map_err(core_error)?;
        }
        if patch.contains_key("description") {
            info.insert("description".into(), json!(text_or(patch.get("description"))));
        }
        if patch.contains_key("metadata") {
            info.insert("metadata".into(), metadata_check(patch.get("metadata"))?);
        }
        let group_target_by_id = self.group_target_by_id();
        let info_value = Value::Object(info.clone());
        let place_before = (Some(s(&info_value, "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]).to_string(), Self::group_of(&info_value, &group_target_by_id, None));
        if patch.contains_key("target") {
            info.insert("target".into(), json!(target_check(patch.get("target").unwrap_or(&Value::Null))?));
        }
        for (language, key) in [("csharp", "csharpOption"), ("javascript", "javascriptOption")] {
            if patch.contains_key(key) {
                info.insert(key.into(), option_kept(patch.get(key), language)?);
            }
        }
        if patch.contains_key("group") || patch.contains_key("database") {
            let target_now = Some(s(&Value::Object(info.clone()), "target").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| TARGET_LIST[0].to_string());
            let group = patch.get("group").filter(|one| truthy(Some(one))).map(text_of);
            let database = patch.get("database").filter(|one| truthy(Some(one))).map(text_of);
            self.refer_check(group.as_deref(), database.as_deref(), group.as_ref().map(|_| target_now.as_str()))?;
            for key in ["group", "database"] {
                if patch.contains_key(key) {
                    info.insert(key.into(), patch.get(key).filter(|one| truthy(Some(one))).cloned().unwrap_or(Value::Null));
                }
            }
        }
        // written as something else, a query leaves the group it was in; standing at another place, it is the last there
        let group_now = Self::group_of(&Value::Object(info.clone()), &group_target_by_id, None);
        info.insert("group".into(), group_now.clone().map(Value::from).unwrap_or(Value::Null));
        let target_now = Some(s(&Value::Object(info.clone()), "target").to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| TARGET_LIST[0].to_string());
        if (target_now.clone(), group_now.clone()) != place_before {
            let rank = self.rank_last(&target_now, group_now.as_deref(), &self.query_by_id(), &self.group_by_id(), &format!("query:{query_id}"), &self.tsql_by_id())?;
            info.insert("rank".into(), json!(rank));
        }
        let mut sql = patch.get("sql").filter(|one| !one.is_null()).cloned();
        let mut note = text_or(patch.get("note"));
        if source_before.is_some() && source_now.is_none() && sql.is_none() {
            // let go: the text of the version it was bound to becomes its own
            let before = source_before.clone().unwrap_or_default();
            let tsql_info = self.tsql_by_id().get(s(&before, "tsql")).cloned().unwrap_or_else(|| json!({}));
            match self.tsql_version_text(s(&before, "tsql"), s(&before, "version")) {
                Ok(text) => {
                    sql = Some(json!(text));
                    if note.is_empty() {
                        let name = Some(text_or(tsql_info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| s(&before, "tsql").to_string());
                        note = format!("taken from the T-SQL text {name}, version {}", Self::version_number_of(&tsql_info, s(&before, "version")));
                    }
                }
                Err(_) => sql = None,
            }
        } else if let Some(source) = source_now.as_ref().filter(|source| Some(*source) != source_before.as_ref()) {
            // bound to another version: its own text follows, so that letting it go later keeps what is seen
            sql = Some(json!(self.tsql_version_text(s(source, "tsql"), s(source, "version"))?));
        }
        if let Some(sql) = sql {
            let Some(text) = sql.as_str() else { return Err(invalid("the text of a query is SQL")) };
            let key = query_key(query_id);
            let item = self.query_item(query_id)?;
            let head = item.meta.head().map_err(core_error)?.clone();
            if head.hash != react_doc_core::asset::item::bytes_hash_get(text.as_bytes()) {
                object.item_write(&key, text.as_bytes(), &ItemWrite { mode: Some(SaveMode::NewVersion), note: Some(note.clone()), ..Default::default() }).map_err(core_error)?;
            }
            info.insert("time".into(), json!(time_now()));
            info.insert("versionCount".into(), json!(self.query_item(query_id)?.meta.version_list.len()));
        }
        let mut query_by_id = self.query_by_id();
        query_by_id.insert(query_id.into(), Value::Object(info));
        self.entry_write(Some(query_by_id), None, None)?;
        self.query_get(query_id, None)
    }

    pub fn query_remove(&mut self, query_id: &str) -> Result<()> {
        self.query_info(query_id)?;
        let object = self.writer()?;
        if self.has_record(&query_key(query_id)) {
            object.item_remove(&query_key(query_id)).map_err(core_error)?;
        }
        let mut query_by_id = self.query_by_id();
        query_by_id.remove(query_id);
        self.entry_write(Some(query_by_id), None, None)
    }

    // ---------- the versions of the own text of a query
    pub fn version_list(&self, query_id: &str) -> Result<Vec<Value>> {
        self.query_info(query_id)?;
        Ok(self.item(&query_key(query_id)).map(|item| item.version_list()).unwrap_or_default())
    }

    fn version_count_refresh(&mut self, query_id: &str) -> Result<()> {
        let count = self.item(&query_key(query_id)).map(|item| item.meta.version_list.len()).unwrap_or(0);
        let mut query_by_id = self.query_by_id();
        if let Some(info) = query_by_id.get_mut(query_id) {
            info["versionCount"] = json!(count);
        }
        self.entry_write(Some(query_by_id), None, None)
    }

    /// the head moved to one of the versions: the text of the query from now on
    pub fn head_set(&mut self, query_id: &str, version: &str) -> Result<Value> {
        if truthy(self.query_info(query_id)?.get("source")) {
            return Err(invalid("the query takes its text from a T-SQL text: let it go first to make one of its own versions its text"));
        }
        let object = self.writer()?;
        self.version_rule_check(&query_key(query_id), version, false)?;
        object.version_head_set(&query_key(query_id), version).map_err(core_error)?;
        self.version_count_refresh(query_id)?;
        self.query_get(query_id, None)
    }

    /// a version removed for good: never the head, never the only one
    pub fn version_remove(&mut self, query_id: &str, version: &str) -> Result<Value> {
        self.query_info(query_id)?;
        let object = self.writer()?;
        self.version_rule_check(&query_key(query_id), version, true)?;
        object.version_remove(&query_key(query_id), version).map_err(core_error)?;
        self.version_count_refresh(query_id)?;
        self.query_get(query_id, None)
    }

    // ---------- groups
    /// the groups, in the order of the trees; count: how many things it holds
    pub fn group_list(&self) -> Vec<Value> {
        let group_target_by_id = self.group_target_by_id();
        let mut count_by: HashMap<String, usize> = HashMap::new();
        for info in self.query_by_id().values() {
            if let Some(group) = Self::group_of(info, &group_target_by_id, None) {
                *count_by.entry(group).or_insert(0) += 1;
            }
        }
        for info in self.tsql_by_id().values() {
            if let Some(group) = Self::group_of(info, &group_target_by_id, Some(TSQL)) {
                *count_by.entry(group).or_insert(0) += 1;
            }
        }
        let mut view_list: Vec<Value> = self
            .group_by_id()
            .iter()
            .map(|(group_id, info)| {
                let count = count_by.get(group_id).copied().unwrap_or(0);
                json!({
                    "id": group_id, "name": Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| group_id.clone()), "description": text_or(info.get("description")),
                    "timeCreated": info.get("timeCreated").cloned().unwrap_or(Value::Null), "target": group_target_by_id.get(group_id), "rank": text_or(info.get("rank")),
                    "queryCount": count, "count": count, "path": format!("{ROOT_PATH}/group/{group_id}"),
                })
            })
            .collect();
        view_list.sort_by_key(|one| {
            (
                PLACE_LIST.iter().position(|place| *place == s(one, "target")).unwrap_or(0),
                Some(s(one, "rank")).filter(|rank| !rank.is_empty()).unwrap_or("~").to_string(),
                text_or(one.get("timeCreated")),
                s(one, "id").to_string(),
            )
        });
        view_list
    }

    pub fn group_get(&self, group_id: &str) -> Result<Value> {
        self.group_list().into_iter().find(|one| s(one, "id") == group_id).ok_or_else(|| not_found(format!("no group {group_id}")))
    }

    /// a group of one place: the queries written as a conversion, or the T-SQL texts. The last of its place
    pub fn group_create(&mut self, name: &str, description: &str, target: &Value) -> Result<Value> {
        let place = place_check(target)?;
        self.writer()?;
        let mut group_by_id = self.group_by_id();
        let name = Some(dmt_base::value::strip(name).to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| {
            let taken: Vec<String> = group_by_id.values().map(|one| one.get("name").map(crate::plan::py_str).unwrap_or_else(|| "None".into())).collect();
            dmt_core::resource::name_default("Group", &taken)
        });
        let group_id = id_new();
        let rank = self.rank_last(&place, None, &self.query_by_id(), &group_by_id, "", &self.tsql_by_id())?;
        group_by_id.insert(group_id.clone(), json!({ "name": name, "description": description, "timeCreated": time_now(), "target": place, "rank": rank }));
        self.entry_write(None, Some(group_by_id), None)?;
        self.group_get(&group_id)
    }

    pub fn group_update(&mut self, group_id: &str, patch: &Map<String, Value>) -> Result<Value> {
        self.group_get(group_id)?;
        let mut unknown: Vec<&String> = patch.keys().filter(|key| *key != "name" && *key != "description").collect();
        if !unknown.is_empty() {
            unknown.sort();
            return Err(invalid(format!("a group has no {}", unknown.iter().map(|one| one.as_str()).collect::<Vec<_>>().join(", "))));
        }
        let mut group_by_id = self.group_by_id();
        let mut info = group_by_id.get(group_id).cloned().unwrap_or_else(|| json!({}));
        if patch.contains_key("name") {
            let name = dmt_base::value::strip(&text_or(patch.get("name"))).to_string();
            if name.is_empty() {
                return Err(invalid("a name is not empty"));
            }
            info["name"] = json!(name);
        }
        if patch.contains_key("description") {
            info["description"] = json!(text_or(patch.get("description")));
        }
        group_by_id.insert(group_id.into(), info);
        self.entry_write(None, Some(group_by_id), None)?;
        self.group_get(group_id)
    }

    /// a group removed: what it holds stays, in no group, the last of its place in the order it had
    pub fn group_remove(&mut self, group_id: &str) -> Result<()> {
        let group = self.group_get(group_id)?;
        let place = s(&group, "target").to_string();
        let (mut group_by_id, mut query_by_id, mut tsql_by_id) = (self.group_by_id(), self.query_by_id(), self.tsql_by_id());
        let inside_list: Vec<String> = self.sibling_list(&place, Some(group_id), &query_by_id, &group_by_id, &tsql_by_id).into_iter().map(|(key, _)| key).collect();
        group_by_id.remove(group_id);
        for key in &inside_list {
            let (kind, item_id) = key.split_once(':').unwrap_or(("", ""));
            let holder = if kind == "tsql" { &mut tsql_by_id } else { &mut query_by_id };
            if let Some(info) = holder.get_mut(item_id) {
                info["group"] = Value::Null;
                info["rank"] = json!("");
            }
        }
        // the ranks after everything standing among the groups, as python reads them: the groups of the object as they are
        let mut rank = self.rank_last_with(&place, &query_by_id, &group_by_id, &tsql_by_id)?;
        for key in &inside_list {
            let (kind, item_id) = key.split_once(':').unwrap_or(("", ""));
            let holder = if kind == "tsql" { &mut tsql_by_id } else { &mut query_by_id };
            if let Some(info) = holder.get_mut(item_id) {
                info["rank"] = json!(rank);
            }
            rank = rank_between(&rank, "")?;
        }
        self.entry_write(Some(query_by_id), Some(group_by_id), Some(tsql_by_id))
    }

    /// a rank after everything standing among the groups and the things in no group of a place, of the maps given
    fn rank_last_with(&self, place: &str, query_by_id: &Map<String, Value>, group_by_id: &Map<String, Value>, tsql_by_id: &Map<String, Value>) -> Result<String> {
        self.rank_last(place, None, query_by_id, group_by_id, "", tsql_by_id)
    }

    // ---------- the order of a tree
    /// a query, a T-SQL text or a group put at a place of its tree; only its own rank changes (and, of a query
    /// or a text, its group)
    pub fn tree_move(&mut self, key: &str, parent: Option<&str>, before: Option<&str>, after: Option<&str>) -> Result<Value> {
        let (kind, item_id) = key.split_once(':').map(|(one, two)| (one.to_string(), two.to_string())).unwrap_or_else(|| (key.to_string(), String::new()));
        let (mut query_by_id, mut group_by_id, mut tsql_by_id) = (self.query_by_id(), self.group_by_id(), self.tsql_by_id());
        let group_target_by_id = self.group_target_by_id();
        let place = if kind == "query" && query_by_id.contains_key(&item_id) {
            Some(s(&query_by_id[&item_id], "target")).filter(|one| !one.is_empty()).unwrap_or(TARGET_LIST[0]).to_string()
        } else if kind == "tsql" && tsql_by_id.contains_key(&item_id) {
            TSQL.to_string()
        } else if kind == "group" && group_by_id.contains_key(&item_id) {
            group_target_by_id.get(&item_id).cloned().unwrap_or_default()
        } else {
            return Err(not_found(format!("nothing in the tree is called {key}")));
        };
        let mut group: Option<String> = None;
        if let Some(parent) = parent.filter(|one| !one.is_empty()) {
            let (parent_kind, found) = parent.split_once(':').unwrap_or((parent, ""));
            if parent_kind != "group" || !group_by_id.contains_key(found) {
                return Err(not_found(format!("no group {parent}")));
            }
            if kind == "group" {
                return Err(invalid("a group stands among the groups of its place, not in another group"));
            }
            let held = group_target_by_id.get(found).cloned().unwrap_or_default();
            if held != place {
                let what = if held == TSQL { "the T-SQL texts".to_string() } else { format!("queries written as {held}") };
                let own = if kind == "tsql" { "a T-SQL text stands in a group of the T-SQL texts" } else { "a query stands in a group of its own conversion" };
                let name = Some(text_or(group_by_id[found].get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| found.to_string());
                return Err(invalid(format!("the group {name} holds {what}: {own}")));
            }
            group = Some(found.to_string());
        }
        // the things at that place without the one moved, each with a rank: those that had none are given theirs now
        let sibling_list: Vec<(String, Value)> = self.sibling_list(&place, group.as_deref(), &query_by_id, &group_by_id, &tsql_by_id).into_iter().filter(|(one, _)| one != key).collect();
        let rank_list = rank_list_fill(&sibling_list.iter().map(|(_, info)| s(info, "rank").to_string()).collect::<Vec<_>>())?;
        let key_list: Vec<String> = sibling_list.iter().map(|(one, _)| one.clone()).collect();
        for (one, rank) in key_list.iter().zip(rank_list.iter()) {
            let (one_kind, one_id) = one.split_once(':').unwrap_or(("", ""));
            let holder = match one_kind {
                "query" => &mut query_by_id,
                "group" => &mut group_by_id,
                _ => &mut tsql_by_id,
            };
            if let Some(info) = holder.get_mut(one_id) {
                if s(info, "rank") != rank || info.get("rank").is_none() {
                    info["rank"] = json!(rank);
                }
            }
        }
        let at = if let Some(before) = before.filter(|one| !one.is_empty()) {
            key_list.iter().position(|one| one == before).ok_or_else(|| invalid(format!("{before} does not stand at that place")))?
        } else if let Some(after) = after.filter(|one| !one.is_empty()) {
            key_list.iter().position(|one| one == after).ok_or_else(|| invalid(format!("{after} does not stand at that place")))? + 1
        } else {
            key_list.len()
        };
        let low = if at > 0 { rank_list[at - 1].clone() } else { String::new() };
        let high = rank_list.get(at).cloned().unwrap_or_default();
        let rank = rank_between(&low, &high)?;
        if kind == "group" {
            if let Some(info) = group_by_id.get_mut(&item_id) {
                info["target"] = json!(place);
                info["rank"] = json!(rank);
            }
        } else {
            let holder = if kind == "query" { &mut query_by_id } else { &mut tsql_by_id };
            if let Some(info) = holder.get_mut(&item_id) {
                info["group"] = group.clone().map(Value::from).unwrap_or(Value::Null);
                info["rank"] = json!(rank);
            }
        }
        self.entry_write(Some(query_by_id), Some(group_by_id), Some(tsql_by_id))?;
        Ok(json!({ "key": key, "parent": group.map(|one| format!("group:{one}")), "rank": rank }))
    }

    // ---------- the T-SQL texts (tsql_store.py)
    /// the queries bound to each version: (tsql, version) -> [binding]
    fn use_by_version(&self) -> Vec<((String, String), Vec<Value>)> {
        let mut out: Vec<((String, String), Vec<Value>)> = Vec::new();
        for one in self.binding_list() {
            let key = (text_of(&one["tsql"]), text_of(&one["version"]));
            match out.iter_mut().find(|(found, _)| *found == key) {
                Some(found) => found.1.push(one),
                None => out.push((key, vec![one])),
            }
        }
        out
    }

    fn use_of(use_by_version: &[((String, String), Vec<Value>)], tsql_id: &str, version: &str) -> Vec<Value> {
        use_by_version.iter().find(|((one, two), _)| one == tsql_id && two == version).map(|(_, list)| list.clone()).unwrap_or_default()
    }

    /// the T-SQL texts, in the order of their tree read top to bottom
    pub fn tsql_list(&self) -> Vec<Value> {
        let use_by_version = self.use_by_version();
        let group_target_by_id = self.group_target_by_id();
        let (query_by_id, group_by_id, tsql_by_id) = (self.query_by_id(), self.group_by_id(), self.tsql_by_id());
        let index = self.tree_index(TSQL, &query_by_id, &group_by_id, &tsql_by_id);
        let mut out: Vec<Value> = tsql_by_id.iter().map(|(tsql_id, info)| self.tsql_view(tsql_id, info, &use_by_version, &group_target_by_id)).collect();
        let count = out.len();
        out.sort_by_key(|one| (index.get(&format!("tsql:{}", s(one, "id"))).copied().unwrap_or(count), s(one, "id").to_string()));
        out
    }

    fn tsql_view(&self, tsql_id: &str, info: &Value, use_by_version: &[((String, String), Vec<Value>)], group_target_by_id: &HashMap<String, String>) -> Value {
        let number_by_version = info.get("numberByVersion").and_then(Value::as_object).cloned().unwrap_or_default();
        let head = text_or(info.get("versionHead"));
        let use_count: usize = use_by_version.iter().filter(|((one, _), _)| one == tsql_id).map(|(_, list)| list.len()).sum();
        json!({
            "id": tsql_id, "name": Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string()), "description": text_or(info.get("description")),
            "group": Self::group_of(info, group_target_by_id, Some(TSQL)), "rank": text_or(info.get("rank")), "timeCreated": info.get("timeCreated").cloned().unwrap_or(Value::Null),
            "time": info.get("time").cloned().unwrap_or(Value::Null), "versionCount": number_by_version.len(), "versionHead": head,
            "headNumber": number_by_version.get(&head).and_then(Value::as_i64).unwrap_or(0), "useCount": use_count, "path": format!("{TSQL_PATH}/{tsql_id}"),
        })
    }

    /// the versions of a text, the latest first: [{ versionId, number, time, note, isHead, path, useList }]
    pub fn version_view_list(&self, tsql_id: &str) -> Result<Vec<Value>> {
        let info = self.tsql_info(tsql_id)?;
        let use_by_version = self.use_by_version();
        let version_list = self.item(&tsql_key(tsql_id)).map(|item| item.version_list()).unwrap_or_default();
        let mut out: Vec<Value> = version_list
            .into_iter()
            .map(|one| {
                let number = Self::version_number_of(&info, s(&one, "versionId"));
                let use_list = Self::use_of(&use_by_version, tsql_id, s(&one, "versionId"));
                let mut view = one.as_object().cloned().unwrap_or_default();
                view.insert("number".into(), json!(number));
                view.insert("path".into(), json!(tsql_version_path(tsql_id, number)));
                view.insert("isFrozen".into(), json!(!use_list.is_empty()));
                view.insert("useList".into(), Value::Array(use_list));
                Value::Object(view)
            })
            .collect();
        // python's key: (-number); a stable sort
        out.sort_by_key(|one| std::cmp::Reverse(one["number"].as_i64().unwrap_or(0)));
        // python inserts useList before isFrozen
        Ok(out.into_iter().map(|one| reorder_use(one)).collect())
    }

    /// a text with the text of its head, or of the version named (by its id, or v{number})
    pub fn tsql_get(&self, tsql_id: &str, version: Option<&str>) -> Result<Value> {
        let info = self.tsql_info(tsql_id)?;
        let version_list = self.version_view_list(tsql_id)?;
        let head = text_or(info.get("versionHead"));
        let chosen = match version.filter(|one| !one.is_empty()) {
            Some(version) => self.version_find(tsql_id, version)?,
            None => head,
        };
        let Some(found) = version_list.iter().find(|one| s(one, "versionId") == chosen) else {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string());
            return Err(not_found(format!("the T-SQL text {name} has no version {}", version.map(str::to_string).unwrap_or_else(|| "None".into()))));
        };
        let mut out = self.tsql_view(tsql_id, &info, &self.use_by_version(), &self.group_target_by_id()).as_object().cloned().unwrap_or_default();
        out.insert("sql".into(), json!(self.tsql_version_text(tsql_id, &chosen)?));
        out.insert("version".into(), json!(chosen));
        out.insert("number".into(), found["number"].clone());
        out.insert("isFrozen".into(), found["isFrozen"].clone());
        out.insert("versionList".into(), Value::Array(version_list.clone()));
        out.insert("object".into(), json!(self.reference()));
        Ok(Value::Object(out))
    }

    /// a version by its id, or by v{number}
    fn version_find(&self, tsql_id: &str, version: &str) -> Result<String> {
        let info = self.tsql_info(tsql_id)?;
        let number_by_version = info.get("numberByVersion").and_then(Value::as_object).cloned().unwrap_or_default();
        if number_by_version.contains_key(version) {
            return Ok(version.to_string());
        }
        let number = version.strip_prefix('v').filter(|rest| crate::node::is_digit(rest)).and_then(|rest| rest.parse::<i64>().ok());
        let found = number.and_then(|number| number_by_version.iter().find(|(_, value)| value.as_i64() == Some(number)).map(|(key, _)| key.clone()));
        found.ok_or_else(|| {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string());
            not_found(format!("the T-SQL text {name} has no version {version}"))
        })
    }

    fn users_said(use_list: &[Value]) -> String {
        let name_list: Vec<String> = use_list.iter().map(|one| text_of(&one["name"])).collect();
        let head = name_list.iter().take(3).cloned().collect::<Vec<_>>().join(", ");
        if name_list.len() > 3 { format!("{head} and {} more", name_list.len() - 3) } else { head }
    }

    fn group_check(&self, group: Option<&str>) -> Result<()> {
        let Some(group) = group.filter(|one| !one.is_empty()) else { return Ok(()) };
        let group_by_id = self.group_by_id();
        let Some(info) = group_by_id.get(group) else { return Err(not_found(format!("no group {group}"))) };
        if self.group_target_by_id().get(group).map(String::as_str) != Some(TSQL) {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| group.to_string());
            return Err(invalid(format!("the group {name} holds queries: a T-SQL text stands in a group of the T-SQL texts")));
        }
        Ok(())
    }

    /// a T-SQL text, made at once: without a text the first example of a program, without a name the next
    /// free one (T-SQL 1, T-SQL 2 ...). Its first version is version 1, its head
    pub fn tsql_create(&mut self, sql: Option<&Value>, name: &str, description: &str, group: Option<&str>) -> Result<Value> {
        let sql = match sql.filter(|one| !one.is_null()) {
            Some(sql) => sql.clone(),
            None => json!(crate::example::example_list(Some("csharp")).first().map(|one| s(one, "sql").to_string()).unwrap_or_default()),
        };
        let Some(sql) = sql.as_str().map(str::to_string) else { return Err(invalid("a T-SQL text is a text")) };
        self.group_check(group)?;
        let object = self.writer()?;
        let mut tsql_by_id = self.tsql_by_id();
        let name = Some(dmt_base::value::strip(name).to_string()).filter(|one| !one.is_empty()).unwrap_or_else(|| {
            let taken: Vec<String> = tsql_by_id.values().map(|one| one.get("name").map(crate::plan::py_str).unwrap_or_else(|| "None".into())).collect();
            dmt_core::resource::name_default(NAME_WORD, &taken)
        });
        let tsql_id = id_new();
        let mut input = ObjectItemCreate::text(KIND_TSQL, &tsql_key(&tsql_id), "sql");
        input.name = name.clone();
        input.path_list = vec![format!("/tsql/{tsql_id}")];
        input.partition = PARTITION.into();
        input.group_path = Some("tsql".into());
        input.note = "made".into();
        object.item_create(&input, sql.as_bytes()).map_err(core_error)?;
        let head = self.tsql_item(&tsql_id)?.meta.version_id_head.clone();
        let now = time_now();
        let group = group.filter(|one| !one.is_empty()).map(str::to_string);
        let rank = self.rank_last(TSQL, group.as_deref(), &self.query_by_id(), &self.group_by_id(), "", &tsql_by_id)?;
        let mut number_by_version = Map::new();
        number_by_version.insert(head.clone(), json!(1));
        tsql_by_id.insert(
            tsql_id.clone(),
            json!({
                "name": name, "description": description, "group": group, "timeCreated": now, "time": now,
                "numberByVersion": number_by_version, "numberNext": 2, "versionHead": head, "rank": rank,
            }),
        );
        self.entry_write(None, None, Some(tsql_by_id))?;
        self.tsql_get(&tsql_id, None)
    }

    /// what is said of a text as a whole: name, description, group. Its text is saved with tsql_save
    pub fn tsql_update(&mut self, tsql_id: &str, patch: &Map<String, Value>) -> Result<Value> {
        let mut info = self.tsql_info(tsql_id)?;
        let mut unknown: Vec<&String> = patch.keys().filter(|key| !matches!(key.as_str(), "name" | "description" | "group")).collect();
        if !unknown.is_empty() {
            unknown.sort();
            let more = if unknown.iter().any(|one| *one == "sql") { ": its text is saved as a version (tsql/save)" } else { "" };
            return Err(invalid(format!("a T-SQL text has no {}{more}", unknown.iter().map(|one| one.as_str()).collect::<Vec<_>>().join(", "))));
        }
        let object = self.writer()?;
        if patch.contains_key("name") {
            let name = dmt_base::value::strip(&text_or(patch.get("name"))).to_string();
            if name.is_empty() {
                return Err(invalid("a name is not empty"));
            }
            info["name"] = json!(name);
            object.item_record_set(&tsql_key(tsql_id), Some(&name), None, None).map_err(core_error)?;
        }
        if patch.contains_key("description") {
            info["description"] = json!(text_or(patch.get("description")));
        }
        if patch.contains_key("group") {
            let group = patch.get("group").filter(|one| truthy(Some(one))).map(text_of);
            self.group_check(group.as_deref())?;
            if group != Self::group_of(&info, &self.group_target_by_id(), Some(TSQL)) {
                info["group"] = group.clone().map(Value::from).unwrap_or(Value::Null);
                let rank = self.rank_last(TSQL, group.as_deref(), &self.query_by_id(), &self.group_by_id(), &format!("tsql:{tsql_id}"), &self.tsql_by_id())?;
                info["rank"] = json!(rank);
            }
        }
        let mut tsql_by_id = self.tsql_by_id();
        tsql_by_id.insert(tsql_id.into(), info);
        self.entry_write(None, None, Some(tsql_by_id))?;
        self.tsql_get(tsql_id, None)
    }

    /// the text saved: in place, on the head, while no query is bound to it; as a new version (the next
    /// number, the head from then on) when one asks for it, and only so once the head is frozen
    pub fn tsql_save(&mut self, tsql_id: &str, sql: &Value, is_new_version: bool, note: &str) -> Result<Value> {
        let Some(sql) = sql.as_str() else { return Err(invalid("a T-SQL text is a text")) };
        let mut info = self.tsql_info(tsql_id)?;
        let head = text_or(info.get("versionHead"));
        let use_list = Self::use_of(&self.use_by_version(), tsql_id, &head);
        if !is_new_version && !use_list.is_empty() {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string());
            let next = info.get("numberNext").filter(|one| truthy(Some(one))).and_then(Value::as_i64).unwrap_or(2);
            return Err(invalid(format!(
                "version {} of {name} is used by {}: it is frozen. Save the text as version {next}",
                Self::version_number_of(&info, &head),
                Self::users_said(&use_list)
            )));
        }
        let object = self.writer()?;
        if sql == self.tsql_version_text(tsql_id, &head)? {
            let mut out = self.tsql_get(tsql_id, None)?.as_object().cloned().unwrap_or_default();
            out.insert("saved".into(), json!("unchanged"));
            return Ok(Value::Object(out));
        }
        let key = tsql_key(tsql_id);
        let saved = if is_new_version {
            let written = object.item_write(&key, sql.as_bytes(), &ItemWrite { mode: Some(SaveMode::NewVersion), note: Some(note.to_string()), ..Default::default() }).map_err(core_error)?;
            let number = info.get("numberNext").filter(|one| truthy(Some(one))).and_then(Value::as_i64).unwrap_or(2);
            let mut number_by_version = info.get("numberByVersion").and_then(Value::as_object).cloned().unwrap_or_default();
            number_by_version.insert(written.version.version_id.clone(), json!(number));
            info["numberByVersion"] = Value::Object(number_by_version);
            info["numberNext"] = json!(number + 1);
            info["versionHead"] = json!(written.version.version_id);
            "version"
        } else {
            self.head_write_in_place(tsql_id, sql, note)?;
            "in-place"
        };
        info["time"] = json!(time_now());
        let mut tsql_by_id = self.tsql_by_id();
        tsql_by_id.insert(tsql_id.into(), info);
        self.entry_write(None, None, Some(tsql_by_id))?;
        let mut out = self.tsql_get(tsql_id, None)?.as_object().cloned().unwrap_or_default();
        out.insert("saved".into(), json!(saved));
        Ok(Value::Object(out))
    }

    /// the head rewritten where it is, as the asset layer rewrites an item in place: its hash, size and time
    /// follow; a note given replaces its note
    fn head_write_in_place(&mut self, tsql_id: &str, sql: &str, note: &str) -> Result<()> {
        let object = self.writer()?;
        let key = tsql_key(tsql_id);
        let note = (!note.is_empty()).then(|| note.to_string());
        object.item_write(&key, sql.as_bytes(), &ItemWrite { mode: Some(SaveMode::InPlace), note, ..Default::default() }).map_err(core_error)?;
        // the head's time follows, as python's in-place write says it
        if let Some(item) = self.item(&key) {
            let time = react_doc_core::time::time_text_get();
            let head = item.meta.version_id_head.clone();
            react_doc_core::asset::item::item_meta_edit(&item.dir, &|meta| {
                for version in meta.version_list.iter_mut() {
                    if version.version_id == head {
                        version.time = time.clone();
                    }
                }
                Ok(())
            })
            .map_err(core_error)?;
        }
        Ok(())
    }

    /// the head moved to one of the versions: the text a new save starts from
    pub fn tsql_head_set(&mut self, tsql_id: &str, version: &str) -> Result<Value> {
        let mut info = self.tsql_info(tsql_id)?;
        let chosen = self.version_find(tsql_id, version)?;
        let object = self.writer()?;
        self.version_rule_check(&tsql_key(tsql_id), &chosen, false)?;
        object.version_head_set(&tsql_key(tsql_id), &chosen).map_err(core_error)?;
        info["versionHead"] = json!(chosen);
        let mut tsql_by_id = self.tsql_by_id();
        tsql_by_id.insert(tsql_id.into(), info);
        self.entry_write(None, None, Some(tsql_by_id))?;
        self.tsql_get(tsql_id, None)
    }

    /// a version removed for good, only when no query is bound to it; never the head, never the only one
    pub fn tsql_version_remove(&mut self, tsql_id: &str, version: &str) -> Result<Value> {
        let mut info = self.tsql_info(tsql_id)?;
        let chosen = self.version_find(tsql_id, version)?;
        let use_list = Self::use_of(&self.use_by_version(), tsql_id, &chosen);
        if !use_list.is_empty() {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string());
            return Err(invalid(format!(
                "version {} of {name} is used by {}: a version is removed only when no conversion is bound to it",
                Self::version_number_of(&info, &chosen),
                Self::users_said(&use_list)
            )));
        }
        let object = self.writer()?;
        self.version_rule_check(&tsql_key(tsql_id), &chosen, true)?;
        object.version_remove(&tsql_key(tsql_id), &chosen).map_err(core_error)?;
        let number_by_version: Map<String, Value> = info.get("numberByVersion").and_then(Value::as_object).cloned().unwrap_or_default().into_iter().filter(|(key, _)| *key != chosen).collect();
        info["numberByVersion"] = Value::Object(number_by_version);
        let mut tsql_by_id = self.tsql_by_id();
        tsql_by_id.insert(tsql_id.into(), info);
        self.entry_write(None, None, Some(tsql_by_id))?;
        self.tsql_get(tsql_id, None)
    }

    /// a text removed, only when no query is bound to any of its versions
    pub fn tsql_remove(&mut self, tsql_id: &str) -> Result<()> {
        let info = self.tsql_info(tsql_id)?;
        let use_list: Vec<Value> = self.binding_list().into_iter().filter(|one| text_of(&one["tsql"]) == tsql_id).collect();
        if !use_list.is_empty() {
            let name = Some(text_or(info.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| tsql_id.to_string());
            return Err(invalid(format!(
                "{name} is used by {}: a T-SQL text is removed only when no conversion is bound to any of its versions",
                Self::users_said(&use_list)
            )));
        }
        let object = self.writer()?;
        if self.has_record(&tsql_key(tsql_id)) {
            object.item_remove(&tsql_key(tsql_id)).map_err(core_error)?;
        }
        let mut tsql_by_id = self.tsql_by_id();
        tsql_by_id.remove(tsql_id);
        self.entry_write(None, None, Some(tsql_by_id))
    }

    /// the text of a query kept as a T-SQL text of its own (version 1), the query bound to it: made at once
    pub fn tsql_from_query(&mut self, query_id: &str, name: &str) -> Result<Value> {
        let query = self.query_get(query_id, None)?;
        if truthy(query.get("source")) {
            return Err(invalid(format!("the query {} takes its text from {} already", s(&query, "name"), s(&query["source"], "name"))));
        }
        let made = self.tsql_create(Some(&query["sql"]), name, "", None)?;
        let mut patch = Map::new();
        patch.insert("source".into(), json!({ "tsql": made["id"], "version": made["versionHead"] }));
        self.query_update(query_id, &patch)?;
        self.tsql_get(s(&made, "id"), None)
    }
}

/// a version view with its keys in python's order: useList before isFrozen
fn reorder_use(one: Value) -> Value {
    let Value::Object(map) = one else { return one };
    let mut out = Map::new();
    let (use_list, is_frozen) = (map.get("useList").cloned(), map.get("isFrozen").cloned());
    for (key, value) in map {
        if key == "useList" || key == "isFrozen" {
            continue;
        }
        out.insert(key, value);
    }
    out.insert("useList".into(), use_list.unwrap_or(json!([])));
    out.insert("isFrozen".into(), is_frozen.unwrap_or(json!(false)));
    Value::Object(out)
}

/// a path as python's os.path.relpath of it to a root says it
fn pathdiff(path: &std::path::Path, root: &std::path::Path) -> String {
    match path.strip_prefix(root) {
        Ok(rest) => rest.to_string_lossy().into_owned(),
        Err(_) => path.to_string_lossy().into_owned(),
    }
}
