//! A plan as one document kept in versions (doc/dmt_core_plan.md#a-document-in-versions), whatever kind of plan
//! it is, as python keeps it (`dmt/plan/plan_document.py`):
//!
//! ```text
//! {id}           {kind}         the plan as saved: one version per save as a new version, the head the
//!                               version checked out
//! {id}.draft     {kind draft}   what is changed and not saved yet: { format, base, time, document, rank? },
//!                               document null when nothing is; written in place, never in versions. rank:
//!                               where the plan stands among the plans of its data folder
//! ```
//!
//! **Every change goes into what is not saved yet**; Save writes it into the version read (refused for a
//! version kept as it was: an execution was made from it), or as a new version, the head from then on;
//! Discard throws it away; Check out makes another version the head. A kind of plan says what is its own
//! (`PlanKind`): its kinds of item, its words, its document.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{text_at, text_of, truthy};

use crate::api::pass_on;
use crate::fileio::hash_data;
use crate::ids::time_now;
use crate::rank::{order_move, order_sorted};
use crate::resource::Store;
use crate::workspace::{Put, PutMode};

pub const LOCK_WHY: &str = "an execution was made from it";

/// what a kind of plan says of itself
pub struct PlanKind {
    pub kind: &'static str,
    pub kind_draft: &'static str,
    pub draft_format: &'static str,
    /// how a message calls it: check plan, migration plan
    pub word: &'static str,
    /// the plan as one document, its parts in their places (what is compared to say whether it changed)
    pub document_of: fn(&Value) -> Value,
    /// the path of the plan, and of a part of it
    pub path_of: fn(&str) -> String,
    /// a document as the plan works on it (a document of a format before, made one of now)
    pub read_of: fn(&Value) -> Result<Value>,
}

pub fn key_draft(pid: &str) -> String {
    format!("{pid}.draft")
}

/// A plan, read as a person works on it: its changes not saved yet (the draft) over the version checked out
/// (the head of its item); with version, that version alone, read and never written
pub struct PlanDocument {
    pub kind: &'static PlanKind,
    pub id: String,
    pub partition: String,
    pub head: Option<String>,
    pub version_view: String,
    pub is_dirty: bool,
    pub rank: String,
    pub data: Value,
}

impl PlanDocument {
    pub fn open(store: &Store, kind: &'static PlanKind, pid: &str, version: &str) -> Result<PlanDocument> {
        let workspace = &store.workspace;
        let record = workspace.record(pid).filter(|one| one.kind == kind.kind).ok_or_else(|| not_found(format!("no {} {pid}", kind.word)))?;
        let partition = if record.folder.is_empty() { "real".to_string() } else { record.folder.clone() };
        let mut plan = PlanDocument { kind, id: pid.to_string(), partition, head: workspace.version_head(pid), version_view: String::new(), is_dirty: false, rank: String::new(), data: json!({}) };
        if !version.is_empty() {
            plan.version_view = plan.version_id_of(store, version)?;
            plan.data = (kind.read_of)(&workspace.data_of_version(pid, Some(&plan.version_view))?)?;
            return Ok(plan);
        }
        let draft = if workspace.has(&key_draft(pid)) { workspace.data(&key_draft(pid))? } else { None };
        // its place among the plans (rank_set): kept beside what is not saved, never in a version
        plan.rank = draft.as_ref().filter(|one| one.is_object()).and_then(|one| one.get("rank")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        match draft.as_ref().and_then(|one| one.get("document")).filter(|one| one.is_object()) {
            Some(document) => {
                plan.data = (kind.read_of)(document)?;
                plan.is_dirty = true;
            }
            None => plan.data = (kind.read_of)(&workspace.data(pid)?.unwrap_or_else(|| json!({})))?,
        }
        Ok(plan)
    }

    fn name(&self) -> String {
        Some(text_at(&self.data, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id).to_string()
    }

    // ----- its versions

    /// its versions, the first first, each numbered: [{ versionId, number, time, note, isHead, isLocked, alias? }]
    pub fn version_list(&self, store: &Store) -> Vec<Value> {
        store
            .workspace
            .version_list(&self.id)
            .into_iter()
            .rev()
            .enumerate()
            .map(|(index, one)| {
                let mut out = Map::new();
                out.insert("versionId".into(), one["versionId"].clone());
                out.insert("number".into(), json!(index + 1));
                out.insert("time".into(), one.get("time").cloned().unwrap_or(Value::Null));
                out.insert("note".into(), json!(text_at(&one, "note")));
                out.insert("isHead".into(), json!(truthy(one.get("isHead"))));
                out.insert("isLocked".into(), json!(truthy(one.get("isLocked"))));
                if let Some(alias) = one.get("alias").filter(|alias| truthy(Some(alias))) {
                    out.insert("alias".into(), alias.clone());
                }
                Value::Object(out)
            })
            .collect()
    }

    /// a version by its id, by v{number}, or by its alias
    pub fn version_id_of(&self, store: &Store, said: &str) -> Result<String> {
        let found = self.version_list(store);
        let number = said.strip_prefix('v').filter(|rest| !rest.is_empty() && rest.chars().all(|one| one.is_ascii_digit())).and_then(|rest| rest.parse::<u64>().ok());
        let one = found
            .iter()
            .find(|one| text_at(one, "versionId") == said || number.is_some_and(|number| one["number"].as_u64() == Some(number)))
            .or_else(|| found.iter().find(|one| truthy(one.get("alias")) && text_at(one, "alias") == said));
        match one {
            Some(one) => Ok(text_at(one, "versionId").to_string()),
            None => {
                let name = if self.data.is_object() && self.data.as_object().is_some_and(|map| !map.is_empty()) { text_of(self.data.get("name").unwrap_or(&Value::Null)) } else { self.id.clone() };
                Err(not_found(format!("the {} {name} has no version {said}", self.kind.word)))
            }
        }
    }

    /// the version read: { id, number, count, time, note, isLocked, isHead, isDirty, isView, alias? }
    pub fn version_info(&self, store: &Store) -> Value {
        let found = self.version_list(store);
        let chosen = if self.version_view.is_empty() { self.head.clone().unwrap_or_default() } else { self.version_view.clone() };
        let one = found.iter().find(|one| text_at(one, "versionId") == chosen).or_else(|| found.last()).cloned().unwrap_or_else(|| json!({}));
        let mut out = Map::new();
        out.insert("id".into(), one.get("versionId").cloned().unwrap_or(Value::Null));
        out.insert("number".into(), one.get("number").cloned().filter(|one| truthy(Some(one))).unwrap_or(json!(0)));
        out.insert("count".into(), json!(found.len()));
        out.insert("time".into(), one.get("time").cloned().unwrap_or(Value::Null));
        out.insert("note".into(), json!(text_at(&one, "note")));
        out.insert("isLocked".into(), json!(truthy(one.get("isLocked"))));
        out.insert("isHead".into(), json!(Some(chosen.as_str()) == self.head.as_deref()));
        out.insert("isDirty".into(), json!(self.is_dirty));
        out.insert("isView".into(), json!(!self.version_view.is_empty()));
        if let Some(alias) = one.get("alias").filter(|alias| truthy(Some(alias))) {
            out.insert("alias".into(), alias.clone());
        }
        Value::Object(out)
    }

    // ----- writes

    fn writable(&self) -> Result<()> {
        if !self.version_view.is_empty() {
            return Err(invalid(format!("a version of a {} is read, never changed: check it out to change it", self.kind.word)));
        }
        if !self.partition.is_empty() && crate::workspace::folder_is_external(&self.partition) {
            return Err(pass_on("a plan kept in a file opened as External"));
        }
        Ok(())
    }

    /// what the draft holds beside what is not saved, kept whatever is saved or discarded: the rank
    fn draft_kept(&self, store: &Store) -> Result<Map<String, Value>> {
        let draft = if store.workspace.has(&key_draft(&self.id)) { store.workspace.data(&key_draft(&self.id))? } else { None };
        let mut out = Map::new();
        if let Some(rank) = draft.as_ref().filter(|one| one.is_object()).and_then(|one| one.get("rank")).filter(|one| truthy(Some(one))) {
            out.insert("rank".into(), rank.clone());
        }
        Ok(out)
    }

    fn draft_put(&self, store: &mut Store, body: Value, name: Option<&str>, note: &str) -> Result<()> {
        let path_list: Vec<String> = Vec::new();
        let partition = self.partition.clone();
        let Store { project, workspace } = store;
        workspace.put(project, self.kind.kind_draft, &key_draft(&self.id), &body, &Put { folder: Some(&partition), lang: "json", name, path_list: Some(&path_list), note, mode: PutMode::InPlace, ..Default::default() })?;
        Ok(())
    }

    /// the plan as it is now kept as its changes not saved yet (the draft); none when it is as saved
    pub fn write(&mut self, store: &mut Store, note: &str) -> Result<()> {
        self.writable()?;
        let document = (self.kind.document_of)(&self.data);
        let saved = store.workspace.data(&self.id)?.unwrap_or_else(|| json!({}));
        let is_same = hash_data(&document) == hash_data(&(self.kind.document_of)(&saved));
        let draft_key = key_draft(&self.id);
        let draft_has_document = store.workspace.has(&draft_key) && store.workspace.data(&draft_key)?.is_some_and(|draft| draft.get("document").is_some_and(|one| !one.is_null()));
        if is_same && !draft_has_document {
            self.is_dirty = false;
            return Ok(());
        }
        let mut body = Map::new();
        body.insert("format".into(), json!(self.kind.draft_format));
        body.insert("base".into(), json!(self.head));
        body.insert("time".into(), json!(time_now()));
        body.insert("document".into(), if is_same { Value::Null } else { document.clone() });
        body.extend(self.draft_kept(store)?);
        let name = format!("{}: changes not saved", Some(text_at(&document, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id));
        self.draft_put(store, Value::Object(body), Some(&name), note)?;
        self.is_dirty = !is_same;
        Ok(())
    }

    fn draft_clear(&mut self, store: &mut Store) -> Result<()> {
        let draft_key = key_draft(&self.id);
        if store.workspace.has(&draft_key) && store.workspace.data(&draft_key)?.is_some_and(|draft| draft.get("document").is_some_and(|one| !one.is_null())) {
            let mut body = Map::new();
            body.insert("format".into(), json!(self.kind.draft_format));
            body.insert("base".into(), json!(self.head));
            body.insert("time".into(), json!(time_now()));
            body.insert("document".into(), Value::Null);
            body.extend(self.draft_kept(store)?);
            self.draft_put(store, Value::Object(body), None, "saved")?;
        }
        self.is_dirty = false;
        Ok(())
    }

    /// the plan's place among the plans of its data folder: kept in its draft, in place; nothing is changed by it
    pub fn rank_set(&mut self, store: &mut Store, rank: &str) -> Result<()> {
        let draft_key = key_draft(&self.id);
        let draft = if store.workspace.has(&draft_key) { store.workspace.data(&draft_key)? } else { None };
        let mut body = match draft.filter(Value::is_object) {
            Some(Value::Object(map)) => map,
            _ => {
                let mut map = Map::new();
                map.insert("format".into(), json!(self.kind.draft_format));
                map.insert("base".into(), json!(self.head));
                map.insert("time".into(), json!(time_now()));
                map.insert("document".into(), Value::Null);
                map
            }
        };
        body.insert("rank".into(), json!(rank));
        let name = format!("{}: changes not saved", self.name());
        self.draft_put(store, Value::Object(body), Some(&name), "put in order")?;
        self.rank = rank.to_string();
        Ok(())
    }

    /// the changes saved: into the version checked out (unless it is locked), or as a new version, the
    /// head from then on
    pub fn save(&mut self, store: &mut Store, is_new_version: bool, note: &str) -> Result<()> {
        self.writable()?;
        let info = self.version_info(store);
        let document = (self.kind.document_of)(&self.data);
        let name = Some(text_at(&document, "name")).filter(|one| !one.is_empty()).unwrap_or(&self.id).to_string();
        if store.workspace.is_external(&self.id) {
            return Err(pass_on("a plan kept in a file opened as External"));
        }
        let path_list = vec![(self.kind.path_of)(&self.id)];
        let partition = self.partition.clone();
        if !is_new_version {
            if !self.is_dirty {
                return Ok(());
            }
            if truthy(info.get("isLocked")) {
                return Err(conflict(format!("version {} of {name} is kept as it was, {LOCK_WHY}: save the changes as a new version", text_of(&info["number"]))));
            }
            let note = if note.is_empty() { "saved" } else { note };
            let Store { project, workspace } = store;
            workspace.put(project, self.kind.kind, &self.id, &document, &Put { folder: Some(&partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note, mode: PutMode::InPlace, ..Default::default() })?;
        } else {
            if !self.is_dirty {
                return Err(invalid(format!("nothing changed since version {}: there is nothing to save as a new version", text_of(&info["number"]))));
            }
            let note = if note.is_empty() { "saved as a new version" } else { note };
            let Store { project, workspace } = store;
            workspace.put(project, self.kind.kind, &self.id, &document, &Put { folder: Some(&partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note, mode: PutMode::Version, ..Default::default() })?;
        }
        self.head = store.workspace.version_head(&self.id);
        self.draft_clear(store)
    }

    pub fn discard(&mut self, store: &mut Store) -> Result<()> {
        self.writable()?;
        self.draft_clear(store)?;
        self.data = (self.kind.read_of)(&store.workspace.data(&self.id)?.unwrap_or_else(|| json!({})))?;
        Ok(())
    }

    /// another version made the head: what is read and changed from now on
    pub fn checkout(&mut self, store: &mut Store, version: &str, is_discarded: bool) -> Result<()> {
        self.writable()?;
        if self.is_dirty && !is_discarded {
            return Err(conflict(format!("the {} has changes not saved: save them, or discard them, before checking out another version", self.kind.word)));
        }
        let chosen = self.version_id_of(store, version)?;
        if Some(chosen.as_str()) != self.head.as_deref() {
            store.workspace.head_set(&self.id, &chosen)?;
            self.head = Some(chosen);
        }
        self.draft_clear(store)?;
        self.data = (self.kind.read_of)(&store.workspace.data(&self.id)?.unwrap_or_else(|| json!({})))?;
        let name = self.name();
        store.workspace.meta_set(&self.id, Some(&name), None)
    }

    /// a version named for people (alias), renamed, or its name taken away: it changes nothing of the version
    pub fn version_alias_set(&self, store: &mut Store, version: &str, alias: Option<&str>) -> Result<Value> {
        if store.workspace.is_external(&self.id) {
            return Err(invalid(format!("{} is kept in a file, which holds one version: import it into the workspace to name its versions", self.name())));
        }
        let version_id = self.version_id_of(store, version)?;
        store.workspace.version_alias_set(&self.id, &version_id, alias.filter(|one| !one.is_empty()))?;
        self.version_list(store).into_iter().find(|one| text_at(one, "versionId") == version_id).ok_or_else(|| not_found(format!("no version {version_id}")))
    }

    /// a version removed for good (never the one read now, never a locked one, never the only one): its id
    pub fn version_remove(&self, store: &mut Store, version: &str) -> Result<String> {
        let name = self.name();
        if store.workspace.is_external(&self.id) {
            return Err(invalid(format!("{name} is kept in a file, which holds one version")));
        }
        let version_id = self.version_id_of(store, version)?;
        let found = self.version_list(store);
        if found.len() <= 1 {
            return Err(invalid(format!("the only version of {name} cannot be removed")));
        }
        let one = found.iter().find(|one| text_at(one, "versionId") == version_id).ok_or_else(|| not_found(format!("no version {version_id}")))?;
        if truthy(one.get("isHead")) {
            return Err(conflict("the version read now cannot be removed: check out another version first"));
        }
        if truthy(one.get("isLocked")) {
            return Err(conflict(format!("version {} of {name} is kept as it was, {LOCK_WHY}", text_of(&one["number"]))));
        }
        store.workspace.version_remove(&self.id, &version_id)?;
        Ok(version_id)
    }

    /// a version kept as it was from now on: an execution was made from it
    pub fn version_lock(&self, store: &mut Store, version_id: &str) -> Result<()> {
        if store.workspace.is_external(&self.id) {
            return Ok(());
        }
        store.workspace.version_lock_set(&self.id, version_id, true)
    }

    /// where something made from the plan as it is read now came from, said and never followed
    pub fn from_said(&self, store: &Store) -> Value {
        let version = self.version_info(store);
        json!({ "plan": self.id, "planName": self.name(), "versionId": version["id"], "versionNumber": version["number"], "versionCount": version["count"],
                "isUnsaved": self.is_dirty, "timeSaved": version["time"] })
    }
}

/// the records of the plans of a kind in the order a person gave them, each with its rank
pub fn plan_record_sorted(store: &Store, kind: &str) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for record in store.workspace.records(Some(kind)) {
        let draft_key = key_draft(&record.key);
        let draft = if store.workspace.has(&draft_key) { store.workspace.data(&draft_key)? } else { None };
        let rank = draft.as_ref().filter(|one| one.is_object()).and_then(|one| one.get("rank")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        out.push(json!({ "key": record.key, "kind": record.kind, "name": record.name, "partition": record.folder, "id": record.key, "rank": rank }));
    }
    Ok(order_sorted(out))
}

/// a plan put right before one, right after one, or last, among the plans of its kind and data folder:
/// its rank changes (and, the first time, those of the plans it passes). -> { id, rank, rankById }
pub fn plan_move(store: &mut Store, kind: &'static PlanKind, pid: &str, before: &str, after: &str) -> Result<Value> {
    let written = order_move(&plan_record_sorted(store, kind.kind)?, pid, before, after, kind.word)?;
    for (one, rank) in &written {
        PlanDocument::open(store, kind, one, "")?.rank_set(store, rank)?;
    }
    let rank = PlanDocument::open(store, kind, pid, "")?.rank;
    let rank_by: Map<String, Value> = written.into_iter().map(|(id, rank)| (id, json!(rank))).collect();
    Ok(json!({ "id": pid, "rank": rank, "rankById": rank_by }))
}
