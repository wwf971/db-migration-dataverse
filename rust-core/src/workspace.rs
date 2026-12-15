//! The workspace object (`dmt/core/workspace_object.py`, doc/dmt_impl_project.md#the-workspace-object):
//! every resource of a workspace is a data item of one frontend object of type `db-migration.workspace`
//! in its doc page, keyed by its id, read and written **through react-doc's Rust core** (react-doc-core,
//! `@react-doc-apps/react-doc-core-rust/doc/core_embed.md`), never by hand.
//!
//! ```text
//! the data folders    real (your data, the default), example/{instance} (an example instance: a list
//!                     of its own inside the partition example), external/{id} (a file opened as
//!                     External): the folder of the list recording an item is its data folder
//! an item             item/{folder}/{kind}/{itemId}/, as python places it; YAML (or JSON) as python
//!                     writes it (dmt-base yaml_dump), so the text, its hash and its versions are the same
//! a write             a new version when its text changed (mode version), or its head rewritten where it is
//!                     (mode in-place: a new version only when the head is locked); every write passes the
//!                     rule of the data folders first (isolation.rs)
//! ```
//!
//! Nothing is kept read between two calls: every call reads the object as it stands, so what python
//! (or another window) wrote is seen at once. A write into the folder of a file opened as External is
//! counted (write_count), so the call that made it has the file follow its items afterwards (the temp file
//! of the file: rust-check-input `file_external.rs`, by the registry of the apis); what is made from such a
//! resource lies in your data.

use regex::Regex;
use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU64, Ordering};

use dmt_base::error::{Error, Result, conflict, external, invalid, not_found, refused};
use react_doc_core::answer::CoreError;
use react_doc_core::asset::SaveMode;
use react_doc_core::{DocPage, ItemWrite, ObjectCreate, ObjectFrontend, ObjectItemCreate};

use crate::api::pass_on;
use crate::isolation::isolation_check;
use crate::project::Project;

pub const TYPE_WORKSPACE: &str = "db-migration.workspace";
pub const FOLDER_REAL: &str = "real";
pub const PARTITION_EXAMPLE: &str = "example";
pub const PARTITION_EXTERNAL: &str = "external";
/// the types of the tool's react-doc package: the kinds and partitions of the workspace object
const TYPE_TEXT: &str = include_str!("../../react-doc-package/db-migration-tool/type.yaml");

/// a refusal of react-doc's core said with the codes of the tool
pub fn core_error(error: CoreError) -> Error {
    use react_doc_core::answer::{CODE_CHANGED, CODE_INVALID, CODE_NOT_FOUND, CODE_OWNED, CODE_READ_ONLY};
    match error.code {
        CODE_INVALID => invalid(error.message),
        CODE_CHANGED => conflict(error.message),
        CODE_NOT_FOUND => not_found(error.message),
        CODE_READ_ONLY | CODE_OWNED => refused(error.message),
        _ => external(error.message),
    }
}

// ---------- the data folders

fn example_instance_regex() -> &'static Regex {
    static REGEX: OnceLock<Regex> = OnceLock::new();
    REGEX.get_or_init(|| Regex::new(r"^([a-z][a-z0-9]*)-([1-9][0-9]{0,3})$").expect("the form of an example instance"))
}

/// whether a data folder is example data: an instance (example/small-1), or the partition example itself
pub fn folder_is_example(folder: &str) -> bool {
    folder == PARTITION_EXAMPLE || folder.starts_with("example/")
}

/// { instance, type, number } of the id of an example instance (small-1)
pub fn example_instance_parse(instance: &str) -> Option<Value> {
    let found = example_instance_regex().captures(instance)?;
    Some(json!({ "instance": &found[0], "type": &found[1], "number": found[2].parse::<i64>().ok()? }))
}

/// { instance, type, number, folder } of the data folder of an example instance
pub fn example_of_folder(folder: &str) -> Option<Value> {
    let instance = folder.strip_prefix("example/")?;
    let mut found = example_instance_parse(instance)?;
    found["folder"] = json!(folder);
    Some(found)
}

pub fn example_folder(instance: &str) -> String {
    format!("{PARTITION_EXAMPLE}/{instance}")
}

/// whether a data folder is that of a file opened as External (external/{id})
pub fn folder_is_external(folder: &str) -> bool {
    folder.len() > PARTITION_EXTERNAL.len() + 1 && folder.starts_with("external/")
}

/// a data folder an item may be written into: real, the folder of an example instance, or that of a file opened
pub fn folder_check(folder: Option<&str>) -> Result<String> {
    let text = folder.filter(|one| !one.is_empty()).unwrap_or(FOLDER_REAL);
    let is_external_id = |id: &str| !id.is_empty() && id.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit());
    if text == FOLDER_REAL || example_of_folder(text).is_some() || (folder_is_external(text) && is_external_id(&text["external/".len()..])) {
        return Ok(text.to_string());
    }
    Err(invalid(format!("an item lies in the data folder {FOLDER_REAL}, in that of an example instance ({PARTITION_EXAMPLE}/{{type}}-{{n}}) or in that of a file opened ({PARTITION_EXTERNAL}/{{id}}), not in {text}")))
}

/// { partition, isExample, example?, isExternal?, external? }: the data folder of a resource as every answer says it
pub fn folder_describe(folder: &str) -> Map<String, Value> {
    let folder = if folder.is_empty() { FOLDER_REAL } else { folder };
    let mut out = Map::new();
    out.insert("partition".into(), json!(folder));
    out.insert("isExample".into(), json!(folder_is_example(folder)));
    if let Some(found) = example_of_folder(folder) {
        out.insert("example".into(), json!({ "instance": found["instance"], "type": found["type"], "number": found["number"] }));
    }
    if folder_is_external(folder) {
        out.insert("isExternal".into(), json!(true));
        out.insert("external".into(), json!({ "id": &folder["external/".len()..] }));
    }
    out
}

// ---------- the object

/// an item as the lists record it, with its data folder, and where it lies
#[derive(Debug, Clone)]
pub struct Record {
    pub key: String,
    pub kind: String,
    pub item_id: String,
    pub name: String,
    pub path_list: Vec<String>,
    /// real, example/{instance}, external/{id}
    pub folder: String,
    /// its folder and its item.yaml as read with the lists: None when its item is not in the object's folder
    pub item_dir: Option<PathBuf>,
    pub meta: Option<react_doc_core::asset::ItemMeta>,
}

/// how an item is written when it exists: a new version when its text changed, or its head in place
#[derive(Clone, Copy, PartialEq)]
pub enum PutMode {
    Version,
    InPlace,
}

/// what a write is told beside the data
pub struct Put<'a> {
    pub folder: Option<&'a str>,
    pub lang: &'a str,
    pub name: Option<&'a str>,
    pub path_list: Option<&'a [String]>,
    pub note: &'a str,
    pub mode: PutMode,
    /// the note of a version made is the one given, even empty (else a word of the tool: made, changed)
    pub is_note_exact: bool,
    /// the text written, when the data is written otherwise than its language writes it (a large reading as
    /// compact JSON); None: as its language writes the data
    pub text: Option<&'a str>,
}

impl Default for Put<'_> {
    fn default() -> Self {
        Put { folder: None, lang: "yaml", name: None, path_list: None, note: "", mode: PutMode::Version, is_note_exact: false, text: None }
    }
}

/// how many writes this process made of the workspace objects (python's write_count): a call that wrote has the
/// files opened as External follow their items
static WRITE_COUNT: AtomicU64 = AtomicU64::new(0);

pub fn write_count() -> u64 {
    WRITE_COUNT.load(Ordering::SeqCst)
}

fn write_said() {
    WRITE_COUNT.fetch_add(1, Ordering::SeqCst);
}

/// a write of the workspace about to be made by another process for this one (the host of a plugin: python's
/// write_guard of kind_store.py): the lease of this window asked, as every write here asks it, and the write counted
pub fn write_guard() -> Result<()> {
    drop(react_doc_core::lock::write_begin().map_err(core_error)?);
    write_said();
    Ok(())
}

/// the text an item of data is written as: YAML as python dumps it, or JSON as python dumps it
pub fn text_of(data: &Value, lang: &str) -> String {
    if lang == "json" { dmt_base::json_text::json_text(data, Some(1), false) + "\n" } else { dmt_base::yaml_dump::yaml_dump(data) }
}

pub struct Workspace {
    pub root: PathBuf,
    pub doc_dir: PathBuf,
    pub name: String,
    object: Option<ObjectFrontend>,
    records: Vec<Record>,
}

fn page_of(doc_dir: &Path) -> DocPage {
    let mut page = DocPage::at(doc_dir);
    page.type_text_add("db-migration-tool/type.yaml", TYPE_TEXT);
    page
}

impl Workspace {
    /// the workspace object of a project as it stands; one whose project file lost its line (copied by
    /// hand) is found again by python, which writes the line back
    pub fn open(project: &Project) -> Result<Workspace> {
        let doc_dir = project.doc_dir();
        let page = page_of(&doc_dir);
        let reference = dmt_base::value::text_of(project.data.get("workspaceObject").unwrap_or(&Value::Null));
        let object = if reference.is_empty() || reference == "null" {
            None
        } else {
            page.object_open(&reference).ok()
        };
        if object.is_none() {
            let found = page.object_list().map_err(core_error)?.into_iter().any(|one| one.type_id == TYPE_WORKSPACE);
            if found {
                return Err(pass_on("the workspace object is found again by its type, and the project file written"));
            }
        }
        let mut workspace = Workspace { root: project.root.clone(), doc_dir, name: project.name(), object, records: Vec::new() };
        workspace.reread()?;
        Ok(workspace)
    }

    /// the lists and every item.yaml, read in one pass
    fn reread(&mut self) -> Result<()> {
        self.records = match &self.object {
            None => Vec::new(),
            Some(object) => object
                .item_list()
                .map_err(core_error)?
                .into_iter()
                // a record of the entry is the form before item lists: python reads the lists alone
                .filter_map(|place| {
                    let group = place.record.list_group_path.clone()?;
                    let record = place.record;
                    Some(Record {
                        key: record.key,
                        kind: record.kind,
                        item_id: record.item_id,
                        name: record.name,
                        path_list: record.path_list,
                        folder: if group.is_empty() { FOLDER_REAL.to_string() } else { group },
                        item_dir: place.item_dir,
                        meta: place.meta,
                    })
                })
                .collect(),
        };
        Ok(())
    }

    pub fn reference(&self) -> String {
        self.object.as_ref().map(ObjectFrontend::reference).unwrap_or_default()
    }

    pub fn records(&self, kind: Option<&str>) -> Vec<&Record> {
        self.records.iter().filter(|one| kind.is_none_or(|kind| one.kind == kind)).collect()
    }

    pub fn record(&self, key: &str) -> Option<&Record> {
        self.records.iter().find(|one| one.key == key)
    }

    pub fn has(&self, key: &str) -> bool {
        self.record(key).is_some()
    }

    /// the record of the item a path names (its pathList)
    pub fn record_of_path(&self, path: &str) -> Option<&Record> {
        self.records.iter().find(|one| one.path_list.iter().any(|one| one == path))
    }

    /// the head of an item, parsed (JSON for an item in JSON, YAML otherwise; nothing written: {}); None
    /// when absent
    pub fn data(&self, key: &str) -> Result<Option<Value>> {
        let Some(record) = self.record(key) else { return Ok(None) };
        let (Some(item_dir), Some(meta)) = (&record.item_dir, &record.meta) else { return Ok(None) };
        let version = match react_doc_core::asset::item::version_data_read(item_dir, meta, "head") {
            Ok(version) => version,
            Err(error) if error.code == react_doc_core::answer::CODE_NOT_FOUND => return Ok(None),
            Err(error) => return Err(core_error(error)),
        };
        let text = String::from_utf8_lossy(&version.bytes);
        if text.trim().is_empty() {
            return Ok(Some(json!({})));
        }
        if meta.file_ext == "json" || meta.lang == "json" {
            return serde_json::from_str(&text).map(Some).map_err(|error| invalid(format!("the asset {key} cannot be read: {error}")));
        }
        dmt_base::yaml::yaml_read(&text).map(Some).map_err(|error| invalid(format!("the asset {key} cannot be read: {}", error.message)))
    }

    /// the id of the head version of an item
    pub fn version_head(&self, key: &str) -> Option<String> {
        self.record(key)?.meta.as_ref().map(|meta| meta.version_id_head.clone())
    }

    /// where a data folder lies on the disk ('' while the object is not made)
    pub fn folder_dir(&self, folder: &str) -> PathBuf {
        match self.object.as_ref().and_then(|object| object.item_dir().ok()) {
            Some(dir) => folder.split('/').fold(dir, |dir, part| dir.join(part)),
            None => PathBuf::new(),
        }
    }

    /// the object, made by the first write: its entry, its partitions, its line in the project file
    fn object_ensure(&mut self, project: &mut Project) -> Result<ObjectFrontend> {
        if let Some(object) = &self.object {
            return Ok(object.clone());
        }
        let page = page_of(&self.doc_dir);
        let mut metadata = Map::new();
        metadata.insert("format".into(), json!("dmt.workspace/1"));
        let object = page
            .object_create(&ObjectCreate {
                type_id: TYPE_WORKSPACE.into(),
                name: if project.name().is_empty() { "Workspace".into() } else { project.name() },
                description: "The resources of the workspace of db-migration-tool: databases, connections, pools, migration plans, executions, migration check plans, diagrams (doc/dmt_core.md)".into(),
                metadata,
                id: None,
            })
            .map_err(core_error)?;
        for partition in [PARTITION_EXAMPLE, FOLDER_REAL] {
            object.partition_ensure(partition).map_err(core_error)?;
        }
        let mut patch = Map::new();
        patch.insert("workspaceObject".into(), json!(object.reference()));
        project.update(&patch)?;
        self.object = Some(object.clone());
        Ok(object)
    }

    /// An item written: made when absent (in the data folder said, else real), else a new version when
    /// its text changed (mode version) or its head rewritten where it is (mode in-place). Answers
    /// { key, versionId, isChanged }. What it names must lie in its own folder while either is an example
    pub fn put(&mut self, project: &mut Project, kind: &str, key: &str, data: &Value, put: &Put) -> Result<Value> {
        let text = match put.text {
            Some(text) => text.to_string(),
            None => text_of(data, put.lang),
        };
        let before = self.record(key).cloned();
        let mut folder = match &before {
            Some(record) => record.folder.clone(),
            None => folder_check(put.folder)?,
        };
        if before.is_none() && folder_is_external(&folder) && !crate::data_folder::folder_holds(project, &folder, key) {
            // the folder of a file holds its resources alone: what is made from one lies in your data
            folder = FOLDER_REAL.to_string();
        }
        isolation_check(self, kind, key, data, &folder)?;
        let object = self.object_ensure(project)?;
        write_said();
        let Some(record) = before else {
            // a list of its own for the folder of an example instance or of a file opened; the partition's for real
            if folder.contains('/') {
                if folder_is_external(&folder) {
                    object.partition_ensure(PARTITION_EXTERNAL).map_err(core_error)?;
                }
                object.list_ensure(&folder).map_err(core_error)?;
            } else {
                object.partition_ensure(&folder).map_err(core_error)?;
            }
            let (partition, inside) = folder.split_once('/').map(|(one, two)| (one.to_string(), format!("{two}/{kind}"))).unwrap_or_else(|| (folder.clone(), kind.to_string()));
            let mut input = ObjectItemCreate::text(kind, key, put.lang);
            input.name = put.name.unwrap_or("").to_string();
            input.path_list = put.path_list.map(<[String]>::to_vec).unwrap_or_default();
            input.partition = partition;
            input.group_path = Some(inside);
            input.note = if put.is_note_exact { put.note.to_string() } else if put.note.is_empty() { "made".into() } else { put.note.to_string() };
            object.item_create(&input, text.as_bytes()).map_err(core_error)?;
            self.reread()?;
            if put.is_note_exact && input.note.is_empty() {
                // the core words an empty note of a new item; python keeps the note given, even empty
                if let Some(item_dir) = self.record(key).and_then(|record| record.item_dir.clone()) {
                    react_doc_core::asset::item::item_meta_edit(&item_dir, &|meta| {
                        for one in meta.version_list.iter_mut() {
                            one.note = String::new();
                        }
                        Ok(())
                    })
                    .map_err(core_error)?;
                    self.reread()?;
                }
            }
            return Ok(json!({ "key": key, "versionId": self.version_head(key), "isChanged": true }));
        };
        if record.kind != kind {
            return Err(invalid(format!("the item {key} is a {}, not a {kind}", record.kind)));
        }
        let meta = record.meta.clone().ok_or_else(|| not_found(format!("the object {} has no asset {key}", self.name)))?;
        let head_before = meta.version_id_head.clone();
        let head = meta.head().map_err(core_error)?.clone();
        let note = if put.is_note_exact { put.note.to_string() } else if put.note.is_empty() { "changed".into() } else { put.note.to_string() };
        // unchanged text writes nothing
        if head.hash != react_doc_core::asset::item::bytes_hash_get(text.as_bytes()) {
            let mode = if put.mode == PutMode::Version || head.is_locked { SaveMode::NewVersion } else { SaveMode::InPlace };
            // a head rewritten in place keeps its words: the note is a new version's
            let note = (mode == SaveMode::NewVersion).then_some(note);
            object.item_write(key, text.as_bytes(), &ItemWrite { mode: Some(mode), note, ..Default::default() }).map_err(core_error)?;
        }
        let is_name_changed = put.name.is_some_and(|name| name != record.name);
        let is_path_changed = put.path_list.is_some_and(|list| list != record.path_list.as_slice());
        if is_name_changed || is_path_changed {
            object.item_record_set(key, put.name, put.path_list, None).map_err(core_error)?;
        }
        self.reread()?;
        let head_after = self.version_head(key);
        Ok(json!({ "key": key, "versionId": head_after, "isChanged": head_after.as_deref() != Some(head_before.as_str()) }))
    }

    /// the versions of an item, the head first, as python lists them: [{ versionId, time, note, size, hash,
    /// isHead, isLocked, versionIdPrevList, alias? }]
    pub fn version_list(&self, key: &str) -> Vec<Value> {
        let Some(meta) = self.record(key).and_then(|record| record.meta.as_ref()) else { return Vec::new() };
        meta.version_list
            .iter()
            .rev()
            .map(|one| {
                let mut out = Map::new();
                out.insert("versionId".into(), json!(one.version_id));
                out.insert("time".into(), json!(one.time));
                out.insert("note".into(), json!(one.note));
                out.insert("size".into(), json!(one.size));
                out.insert("hash".into(), json!(one.hash));
                out.insert("isHead".into(), json!(one.version_id == meta.version_id_head));
                out.insert("isLocked".into(), json!(one.is_locked));
                out.insert("versionIdPrevList".into(), json!(one.version_id_prev_list));
                if let Some(alias) = one.alias.as_ref().filter(|alias| !alias.is_empty()) {
                    out.insert("alias".into(), json!(alias));
                }
                Value::Object(out)
            })
            .collect()
    }

    /// the data of one version of an item (the head without one)
    pub fn data_of_version(&self, key: &str, version_id: Option<&str>) -> Result<Value> {
        let record = self.record(key).ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        let (Some(item_dir), Some(meta)) = (&record.item_dir, &record.meta) else { return Err(not_found(format!("the workspace has no item {key}"))) };
        let chosen = version_id.filter(|one| !one.is_empty()).unwrap_or(&meta.version_id_head).to_string();
        let file = item_dir.join(format!("{chosen}.{}", if meta.file_ext.is_empty() { "yaml" } else { &meta.file_ext }));
        let text = std::fs::read_to_string(&file).map_err(|_| not_found(format!("the item {key} has no version {chosen}")))?;
        if text.trim().is_empty() {
            return Ok(json!({}));
        }
        if file.extension().is_some_and(|ext| ext == "json") {
            return serde_json::from_str(&text).map_err(|error| invalid(format!("the asset {key} cannot be read: {error}")));
        }
        dmt_base::yaml::yaml_read(&text).map_err(|error| invalid(format!("the asset {key} cannot be read: {}", error.message)))
    }

    fn object_of_write(&self, key: &str) -> Result<ObjectFrontend> {
        self.record(key).ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        write_said();
        self.object.clone().ok_or_else(|| not_found(format!("the workspace has no item {key}")))
    }

    /// the data folder of a file opened as External made (its list, under the partition external), empty
    pub fn folder_ensure(&mut self, project: &mut Project, folder: &str) -> Result<()> {
        let object = self.object_ensure(project)?;
        write_said();
        object.partition_ensure(PARTITION_EXTERNAL).map_err(core_error)?;
        object.list_ensure(folder).map_err(core_error)?;
        self.reread()
    }

    /// The data folder of an example instance, or of a file opened as External, taken away whole: its items and
    /// their versions gone from the disk, whatever was changed, made or removed in it since. How many it held
    pub fn folder_clear(&mut self, folder: &str) -> Result<usize> {
        if example_of_folder(folder).is_none() && !folder_is_external(folder) {
            return Err(invalid(format!("only the data folder of an example instance, or of a file opened as External, is taken away whole, not {folder}")));
        }
        if self.object.is_none() {
            return Ok(0);
        }
        drop(react_doc_core::lock::write_begin().map_err(core_error)?);
        write_said();
        let count = self.records.iter().filter(|one| one.folder == folder).count();
        let path = self.folder_dir(folder);
        if path.is_dir() {
            std::fs::remove_dir_all(&path).map_err(|error| crate::fileio::disk_error(&path, error))?;
        }
        self.reread()?;
        Ok(count)
    }

    /// another version made the head of an item
    pub fn head_set(&mut self, key: &str, version_id: &str) -> Result<()> {
        self.object_of_write(key)?.version_head_set(key, version_id).map_err(core_error)?;
        self.reread()
    }

    /// a version of an item removed for good (never its head, never its only one)
    pub fn version_remove(&mut self, key: &str, version_id: &str) -> Result<()> {
        self.object_of_write(key)?.version_remove(key, version_id).map_err(core_error)?;
        self.reread()
    }

    /// the name of the workspace object as its entry says it (the name of the project when it was made)
    pub fn object_name(&self) -> String {
        self.object.as_ref().and_then(|object| object.entry().ok()).map(|entry| entry.name).unwrap_or_else(|| self.name.clone())
    }

    /// a version of an item kept as it was (locked: never rewritten in place, never removed), or no longer
    pub fn version_lock_set(&mut self, key: &str, version_id: &str, is_locked: bool) -> Result<()> {
        self.object_of_write(key)?.version_lock_set(key, version_id, is_locked).map_err(core_error)?;
        self.reread()
    }

    /// the alias of a version of an item given ('' or None: taken away), changing nothing of the version
    pub fn version_alias_set(&mut self, key: &str, version_id: &str, alias: Option<&str>) -> Result<()> {
        self.object_of_write(key)?.version_alias_set(key, version_id, alias.unwrap_or("")).map_err(core_error)?;
        self.reread()
    }

    /// whether a key lies in a file opened as External: the resource of the file, or a part of it (a key
    /// not written yet is of the file of the resource it is under)
    pub fn is_external(&self, key: &str) -> bool {
        let record = self.record(key).or_else(|| self.record(key.split('.').next().unwrap_or("")));
        record.is_some_and(|record| folder_is_external(&record.folder))
    }

    /// the metadata of the entry of the object (what the tool keeps beside the items: the summaries of
    /// the readings of each database); empty while the object is not made
    pub fn metadata(&self) -> Result<Map<String, Value>> {
        match &self.object {
            None => Ok(Map::new()),
            Some(object) => Ok(object.entry().map_err(core_error)?.metadata),
        }
    }

    /// keys of the metadata written (a value null removes one), the entry rewritten in place
    pub fn metadata_set(&mut self, project: &mut Project, patch: &Map<String, Value>) -> Result<()> {
        let object = self.object_ensure(project)?;
        write_said();
        object.metadata_merge(patch).map_err(core_error)?;
        Ok(())
    }

    /// the versions of an item, in the order they were made
    pub fn version_count(&self, key: &str) -> usize {
        self.record(key).and_then(|one| one.meta.as_ref()).map(|meta| meta.version_list.len()).unwrap_or(0)
    }

    /// every item under a key (a database and its readings): the keys removed
    pub fn remove_prefix(&mut self, prefix: &str) -> Result<Vec<String>> {
        let key_list: Vec<String> = self.records.iter().filter(|one| one.key.starts_with(prefix)).map(|one| one.key.clone()).collect();
        if let Some(object) = self.object.clone() {
            write_said();
            for key in &key_list {
                object.item_remove(key).map_err(core_error)?;
            }
            self.reread()?;
        }
        Ok(key_list)
    }

    /// what the list says of an item (its name, its paths), its versions left as they are
    pub fn meta_set(&mut self, key: &str, name: Option<&str>, path_list: Option<&[String]>) -> Result<()> {
        let record = self.record(key).cloned().ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        if name.is_none_or(|name| name == record.name) && path_list.is_none_or(|list| list == record.path_list.as_slice()) {
            return Ok(());
        }
        let object = self.object.clone().ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        write_said();
        object.item_record_set(key, name, path_list, None).map_err(core_error)?;
        self.reread()
    }

    /// off its list, marked deleted: its files stay, as the asset layer deletes
    pub fn remove(&mut self, key: &str) -> Result<()> {
        self.record(key).ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        let object = self.object.clone().ok_or_else(|| not_found(format!("the workspace has no item {key}")))?;
        write_said();
        object.item_remove(key).map_err(core_error)?;
        self.reread()
    }
}
