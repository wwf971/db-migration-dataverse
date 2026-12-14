//! A versioned migration check plan (`dmt/check_input/input_version.py`, doc/chk_impl_input.md#a-versioned-plan):
//! a plan holding its history, its versions kept by the general version system (an item of the workspace
//! object of the input workspace, a version a version, with its note, its alias and its lock).
//!
//! ```text
//! the item       {plan id}, kind input-versioned-plan, path /check-input/versioned-plan/{id}
//! a version      its data { timeCreated, timeUpdated, plan }; of the version system its note, alias, lock
//! ```
//!
//! The history is linear and a version is changed only while it is the latest: every change goes into the
//! latest version (in place while it is open), Save as a new version locks it, the change after makes the
//! next version; a history found otherwise (its head moved by another tool) is refused before anything is
//! written.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{strip, text_of, truthy};
use dmt_check::format::{FORMAT, KIND_ACTION, KIND_VERSIONED_PLAN, id_check, inline_action_check, name_shown, resource_check, version_alias_check, version_plan_check};
use dmt_core::ids::{id_new, time_now};
use dmt_core::workspace::{Put, PutMode, core_error};

use crate::store::{InputStore, text_or};

pub const KIND_ITEM: &str = "input-versioned-plan";
/// the keys of the plan of a version a change may set (a patch of the latest version)
pub const PLAN_KEY_LIST: [&str; 8] = ["name", "description", "note", "source", "target", "option", "actionList", "scope"];

pub fn plan_path(pid: &str) -> String {
    format!("/check-input/{KIND_VERSIONED_PLAN}/{pid}")
}

/// the plan of the first version of a plan just made: its name, its two sides not named yet, no action
pub fn plan_body_new(name: &str) -> Value {
    json!({ "name": name, "source": { "name": "" }, "target": { "name": "" }, "actionList": [] })
}

fn plan_check(plan: &Value) -> Result<Value> {
    version_plan_check(Some(plan))
}

impl InputStore {
    // ---------- what there is
    pub fn versioned_id_list(&self) -> Vec<String> {
        let mut out: Vec<String> = self.workspace.records(Some(KIND_ITEM)).iter().map(|one| one.key.clone()).collect();
        out.sort();
        out
    }

    pub fn versioned_has(&self, pid: &str) -> bool {
        self.workspace.record(pid).is_some_and(|record| record.kind == KIND_ITEM)
    }

    /// its versions as the version system keeps them, the first first: [{ versionId, number, time, note,
    /// isLocked, isHead, isLatest, alias? }]
    pub fn version_record_list(&self, pid: &str) -> Result<Vec<Value>> {
        let meta = self.workspace.record(pid).and_then(|record| record.meta.clone()).ok_or_else(|| not_found(format!("no migration check plan {pid}")))?;
        let count = meta.version_list.len();
        Ok(meta
            .version_list
            .iter()
            .enumerate()
            .map(|(index, one)| {
                let mut out = Map::new();
                out.insert("versionId".into(), json!(one.version_id));
                out.insert("number".into(), json!(index + 1));
                out.insert("time".into(), json!(one.time));
                out.insert("note".into(), json!(one.note));
                out.insert("isLocked".into(), json!(one.is_locked));
                out.insert("isHead".into(), json!(one.version_id == meta.version_id_head));
                out.insert("isLatest".into(), json!(index + 1 == count));
                if let Some(alias) = one.alias.as_ref().filter(|alias| !alias.is_empty()) {
                    out.insert("alias".into(), json!(alias));
                }
                Value::Object(out)
            })
            .collect())
    }

    /// a version named by its number (3, "3", "v3"), its alias or its id; none: the latest
    pub fn version_id_of(&self, pid: &str, said: Option<&Value>) -> Result<String> {
        let record_list = self.version_record_list(pid)?;
        let said_text = match said {
            None | Some(Value::Null) => String::new(),
            Some(one) => text_of(one),
        };
        let text = strip(&said_text).to_string();
        if text.is_empty() || text == "head" || text == "latest" {
            return Ok(text_of(&record_list[record_list.len() - 1]["versionId"]));
        }
        let digits = |part: &str| !part.is_empty() && part.chars().all(|one| one.is_ascii_digit());
        let number: Option<u64> = if text.starts_with('v') && digits(&text[1..]) {
            text[1..].parse().ok()
        } else if digits(&text) {
            text.parse().ok()
        } else {
            None
        };
        let found = record_list.iter().find(|one| (number.is_some() && one["number"].as_u64() == number) || one["versionId"] == text.as_str() || one.get("alias") == Some(&json!(text)));
        match found {
            Some(one) => Ok(text_of(&one["versionId"])),
            None => Err(not_found(format!("the plan has no version {said_text}: it has {}", record_list.len()))),
        }
    }

    pub fn version_data(&self, pid: &str, version_id: &str) -> Result<Value> {
        let data = self.workspace.data_of_version(pid, Some(version_id))?;
        Ok(if data.is_object() { data } else { json!({}) })
    }

    /// the plan as a file of the format says it; None when there is none; a history that is not read is
    /// answered with why (problem)
    pub fn versioned_find(&self, pid: &str) -> Result<Option<Value>> {
        if !self.versioned_has(pid) {
            return Ok(None);
        }
        let read = || -> Result<Value> {
            let mut version_list = Vec::new();
            let mut created = String::new();
            for one in self.version_record_list(pid)? {
                let data = self.version_data(pid, &text_of(&one["versionId"]))?;
                if created.is_empty() {
                    created = text_or(data.get("timeCreated"));
                }
                let mut version = Map::new();
                if truthy(data.get("timeUpdated")) {
                    version.insert("time".into(), data["timeUpdated"].clone());
                }
                if let Some(alias) = one.get("alias") {
                    version.insert("alias".into(), alias.clone());
                }
                if truthy(one.get("note")) {
                    version.insert("note".into(), one["note"].clone());
                }
                if truthy(one.get("isLocked")) {
                    version.insert("isLocked".into(), json!(true));
                }
                version.insert("plan".into(), data.get("plan").filter(|plan| truthy(Some(plan))).cloned().unwrap_or_else(|| json!({})));
                version_list.push(Value::Object(version));
            }
            let latest = version_list.last().map(|one| text_or(one.get("time"))).unwrap_or_default();
            let mut said = Map::new();
            said.insert("format".into(), json!(FORMAT));
            said.insert("kind".into(), json!(KIND_VERSIONED_PLAN));
            said.insert("id".into(), json!(pid));
            said.insert("name".into(), json!(""));
            if !created.is_empty() {
                said.insert("timeCreated".into(), json!(created));
            }
            if !latest.is_empty() {
                said.insert("timeUpdated".into(), json!(latest));
            }
            said.insert("versionList".into(), Value::Array(version_list));
            resource_check(&Value::Object(said), KIND_VERSIONED_PLAN)
        };
        Ok(Some(match read() {
            Ok(resource) => resource,
            Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
            Err(error) => {
                let name = self.workspace.record(pid).map(|record| record.name.clone()).filter(|name| !name.is_empty()).unwrap_or_else(|| pid.to_string());
                json!({ "format": FORMAT, "kind": KIND_VERSIONED_PLAN, "id": pid, "name": name, "problem": format!("its history is not read: {}", error.message) })
            }
        }))
    }

    // ---------- the constraints over the version system
    /// the history as this tool keeps it: its head the latest version. Refused otherwise, with why; a version
    /// before the latest found open is locked again (it is never changed)
    fn linear_check(&mut self, pid: &str) -> Result<Vec<Value>> {
        let record_list = self.version_record_list(pid)?;
        if !truthy(record_list[record_list.len() - 1].get("isHead")) {
            let head = record_list.iter().find(|one| truthy(one.get("isHead"))).map(|one| text_of(&one["number"])).unwrap_or_else(|| "?".into());
            return Err(conflict(format!(
                "the history of this plan was changed outside Migration check input: version {head} was made the one read, and only the latest ({}) is ever changed here. Make the latest the head again (react-doc: check it out), then change the plan",
                record_list.len()
            )));
        }
        for one in &record_list[..record_list.len() - 1] {
            if !truthy(one.get("isLocked")) {
                self.workspace.version_lock_set(pid, &text_of(&one["versionId"]), true)?;
            }
        }
        Ok(record_list)
    }

    fn put(&mut self, pid: &str, data: &Value, partition: Option<&str>) -> Result<()> {
        let name = text_or(data["plan"].get("name"));
        let path_list = vec![plan_path(pid)];
        let put = Put { folder: partition, lang: "yaml", name: Some(&name), path_list: Some(&path_list), note: "", mode: PutMode::InPlace, is_note_exact: true, text: None };
        self.workspace.put(&mut self.project, KIND_ITEM, pid, data, &put)?;
        Ok(())
    }

    /// a version locked (or opened) with the words said of it: python's version_lock_set with a note
    fn lock_with_note(&mut self, pid: &str, version_id: &str, is_locked: bool, note: &str) -> Result<()> {
        self.workspace.version_lock_set(pid, version_id, is_locked)?;
        let record = self.workspace.record(pid).cloned().ok_or_else(|| not_found(format!("the workspace has no item {pid}")))?;
        let Some(item_dir) = record.item_dir else { return Ok(()) };
        let note = note.to_string();
        let version_id = version_id.to_string();
        react_doc_core::asset::item::item_meta_edit(&item_dir, &|meta| {
            for one in meta.version_list.iter_mut() {
                if one.version_id == version_id {
                    one.note = note.clone();
                }
            }
            Ok(())
        })
        .map_err(core_error)?;
        self.workspace = dmt_core::workspace::Workspace::open(&self.project)?;
        Ok(())
    }

    // ---------- writes
    /// a plan made: its first version, open (changed by every change until it is kept)
    pub fn versioned_create(&mut self, name: &str, plan: Option<&Value>, partition: Option<&str>, pid: &str) -> Result<Value> {
        let pid = id_check(Some(&json!(if pid.is_empty() { id_new() } else { pid.to_string() })), "the id of a plan")?;
        if self.versioned_has(&pid) {
            return Err(conflict(format!("the input workspace has a plan {pid} already")));
        }
        let mut body = plan.cloned().unwrap_or_else(|| plan_body_new(name));
        let said = if name.is_empty() { plan.map(|plan| text_or(plan.get("name"))).unwrap_or_default() } else { name.to_string() };
        if let Some(map) = body.as_object_mut() {
            map.insert("name".into(), json!(said));
        }
        let body = plan_check(&body)?;
        let now = time_now();
        self.put(&pid, &json!({ "timeCreated": now, "timeUpdated": now, "plan": body }), partition)?;
        self.versioned_find(&pid)?.ok_or_else(|| not_found(format!("no migration check plan {pid}")))
    }

    /// the plan as its latest version holds it
    pub fn versioned_latest(&self, pid: &str) -> Result<Value> {
        let record_list = self.version_record_list(pid)?;
        let data = self.version_data(pid, &text_of(&record_list[record_list.len() - 1]["versionId"]))?;
        Ok(data.get("plan").filter(|plan| truthy(Some(plan))).cloned().unwrap_or_else(|| json!({})))
    }

    /// the plan changed: written into its latest version while it is open, else as the next version made
    /// from it. What it becomes is put in its form first, and refused whole when the format does not say it
    pub fn versioned_write_latest(&mut self, pid: &str, plan: &Value) -> Result<Value> {
        if !self.versioned_has(pid) {
            return Err(not_found(format!("no migration check plan {pid}")));
        }
        let record_list = self.linear_check(pid)?;
        let body = plan_check(plan)?;
        let data = self.version_data(pid, &text_of(&record_list[record_list.len() - 1]["versionId"]))?;
        if body != plan_check(data.get("plan").filter(|plan| truthy(Some(plan))).unwrap_or(&json!({})))? {
            let created = data.get("timeCreated").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(time_now()));
            self.put(pid, &json!({ "timeCreated": created, "timeUpdated": time_now(), "plan": body }), None)?;
        }
        self.versioned_find(pid)?.ok_or_else(|| not_found(format!("no migration check plan {pid}")))
    }

    fn record_of(&self, pid: &str, version_id: &str) -> Result<Value> {
        self.version_record_list(pid)?.into_iter().find(|one| one["versionId"] == version_id).ok_or_else(|| not_found(format!("the plan has no version {version_id}")))
    }

    /// Save as a new version: the latest version kept as it is from now on, with what a person says of it
    /// (note) and a name for it (alias). Answers its record
    pub fn versioned_keep(&mut self, pid: &str, note: &str, alias: Option<&Value>) -> Result<Value> {
        let record_list = self.linear_check(pid)?;
        let latest = record_list[record_list.len() - 1].clone();
        let version_id = text_of(&latest["versionId"]);
        if truthy(latest.get("isLocked")) {
            let number = latest["number"].as_u64().unwrap_or(0);
            return Err(invalid(format!("version {number} is kept as it is already: the next change makes version {}", number + 1)));
        }
        if let Some(alias) = alias {
            let checked = version_alias_check(Some(alias), "the alias of a version")?;
            self.workspace.version_alias_set(pid, &version_id, Some(&checked).filter(|one| !one.is_empty()).map(String::as_str))?;
        }
        self.lock_with_note(pid, &version_id, true, strip(note))?;
        self.record_of(pid, &version_id)
    }

    /// the alias of a version given, changed or taken away ('' or None): it names, it changes nothing of the
    /// version, so a version kept as it is takes one too
    pub fn versioned_alias_set(&mut self, pid: &str, version: Option<&Value>, alias: &str) -> Result<Value> {
        let version_id = self.version_id_of(pid, version)?;
        let checked = if alias.is_empty() { String::new() } else { version_alias_check(Some(&json!(alias)), "the alias of a version")? };
        self.workspace.version_alias_set(pid, &version_id, Some(checked.as_str()).filter(|one| !one.is_empty()))?;
        self.record_of(pid, &version_id)
    }

    /// a versioned plan as a file of the format says it written here (taken from a pack, copied): a new item
    /// of its versions; one here whose history the file goes on from takes the versions it lacks; any other
    /// is made anew of the file's
    pub fn versioned_write_whole(&mut self, resource: &Value, partition: Option<&str>) -> Result<Value> {
        let checked = resource_check(resource, KIND_VERSIONED_PLAN)?;
        let pid = text_of(&checked["id"]);
        let version_list = checked["versionList"].as_array().cloned().unwrap_or_default();
        let mut start = 0;
        let mut partition = partition.map(str::to_string);
        if self.versioned_has(&pid) {
            let here = self.versioned_find(&pid)?;
            let relation = match &here {
                Some(here) if here.get("problem").is_none() => history_relation(here, &checked),
                _ => "differs",
            };
            let here_count = here.as_ref().and_then(|one| one["versionList"].as_array().map(Vec::len)).unwrap_or(0);
            if relation == "same" || relation == "earlier" {
                self.names_set(&pid, &version_list[..here_count.min(version_list.len())])?;
                return self.versioned_find(&pid)?.ok_or_else(|| not_found(format!("no migration check plan {pid}")));
            }
            if relation == "continues" {
                start = here_count;
            } else {
                if partition.is_none() {
                    partition = self.workspace.record(&pid).map(|record| record.folder.clone());
                }
                self.workspace.remove(&pid)?;
            }
        }
        let created = checked.get("timeCreated").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(time_now);
        for index in start..version_list.len() {
            let one = &version_list[index];
            if index > 0 {
                let record_list = self.linear_check(&pid)?;
                let before = &version_list[index - 1];
                let last = &record_list[record_list.len() - 1];
                if !truthy(last.get("isLocked")) {
                    self.lock_with_note(&pid, &text_of(&last["versionId"]), true, &text_or(before.get("note")))?;
                }
            }
            let time = one.get("time").filter(|time| truthy(Some(time))).cloned().unwrap_or_else(|| json!(time_now()));
            self.put(&pid, &json!({ "timeCreated": created, "timeUpdated": time, "plan": one["plan"] }), if index == 0 { partition.as_deref() } else { None })?;
        }
        let record_list = self.version_record_list(&pid)?;
        let last = &record_list[record_list.len() - 1];
        let said = &version_list[version_list.len() - 1];
        if truthy(said.get("isLocked")) || truthy(said.get("note")) {
            self.lock_with_note(&pid, &text_of(&last["versionId"]), truthy(said.get("isLocked")), &text_or(said.get("note")))?;
        }
        self.names_set(&pid, &version_list)?;
        self.versioned_find(&pid)?.ok_or_else(|| not_found(format!("no migration check plan {pid}")))
    }

    /// the aliases a file gives its versions, each on its version (one another version had first given way)
    fn names_set(&mut self, pid: &str, version_list: &[Value]) -> Result<()> {
        let record_list = self.version_record_list(pid)?;
        let wanted: Vec<(String, String)> =
            record_list.iter().enumerate().filter(|(index, _)| *index < version_list.len()).map(|(index, one)| (text_of(&one["versionId"]), text_or(version_list[index].get("alias")))).collect();
        for one in &record_list {
            let version_id = text_of(&one["versionId"]);
            if let Some(alias) = one.get("alias").filter(|one| truthy(Some(one))) {
                if let Some((_, want)) = wanted.iter().find(|(id, _)| *id == version_id) {
                    if want != &text_of(alias) {
                        self.workspace.version_alias_set(pid, &version_id, None)?;
                    }
                }
            }
        }
        for (version_id, alias) in wanted {
            if !alias.is_empty() {
                self.workspace.version_alias_set(pid, &version_id, Some(&alias))?;
            }
        }
        Ok(())
    }

    /// the plan taken out with its history (the item marked deleted: its files stay)
    pub fn versioned_remove(&mut self, pid: &str) -> Result<()> {
        if !self.versioned_has(pid) {
            return Err(not_found(format!("no migration check plan {pid}")));
        }
        self.workspace.remove(pid)
    }
}

/// what a history is to another of the same plan: same, continues (there holds the versions here, then
/// more), earlier (here holds there's, then more), differs. Versions are alike when the plans they hold are
pub fn history_relation(here: &Value, there: &Value) -> &'static str {
    let plans = |resource: &Value| -> Vec<Value> { resource.get("versionList").and_then(Value::as_array).into_iter().flatten().map(|one| one.get("plan").cloned().unwrap_or(Value::Null)).collect() };
    let (a, b) = (plans(here), plans(there));
    let common = a.len().min(b.len());
    if a[..common] != b[..common] {
        return "differs";
    }
    if a.len() == b.len() {
        "same"
    } else if b.len() > a.len() {
        "continues"
    } else {
        "earlier"
    }
}

/// a versioned plan as its page shows it: the envelope, then the plan of its latest version
pub fn latest_view(resource: &Value) -> Value {
    let body = resource.get("versionList").and_then(Value::as_array).and_then(|list| list.last()).map(|one| one["plan"].clone()).unwrap_or_else(|| json!({}));
    let mut out = Map::new();
    for key in ["format", "kind", "id", "name", "description", "note", "timeCreated", "timeUpdated", "problem"] {
        if let Some(value) = resource.get(key) {
            out.insert(key.into(), value.clone());
        }
    }
    for (key, value) in body.as_object().into_iter().flatten() {
        if !["name", "description", "note"].contains(&key.as_str()) {
            out.insert(key.clone(), value.clone());
        }
    }
    Value::Object(out)
}

/// an action a plan holds, made: an id of its own in the plan (the one given while it is free), what is given
pub fn action_new(data: Option<&Value>, taken: &[String]) -> Result<Value> {
    let mut body = crate::store::without(data.unwrap_or(&Value::Null), &["format", "kind", "timeCreated", "timeUpdated"]);
    let mut said = text_or(body.get("id"));
    if said.is_empty() || taken.contains(&said) {
        said = id_new();
    }
    let name = text_or(body.get("name"));
    body.insert("id".into(), json!(said));
    body.insert("name".into(), json!(name));
    inline_action_check(&Value::Object(body))
}

// ---------- two versions compared

fn action_key(_document: &Value, action: &Value) -> Value {
    let logical = |side: &str| text_or(action[side]["table"].get("logical"));
    json!([logical("source"), logical("target")])
}

fn action_label(_document: &Value, action: &Value) -> String {
    let mut said = action.clone();
    if let Some(map) = said.as_object_mut() {
        map.insert("kind".into(), json!(KIND_ACTION));
    }
    let shown = name_shown(&said);
    if shown.is_empty() { text_or(action.get("id")) } else { shown }
}

fn version_said(record: &Value) -> Value {
    let mut out = Map::new();
    for key in ["versionId", "number", "time", "note", "alias", "isLocked", "isLatest"] {
        if let Some(value) = record.get(key) {
            out.insert(key.into(), value.clone());
        }
    }
    Value::Object(out)
}

/// two versions of a versioned plan compared: as lines of their text, and its actions matched one to one;
/// after not said: the latest; before: the version before it
pub fn version_compare(store: &InputStore, pid: &str, before: Option<&Value>, after: Option<&Value>, context: Option<usize>) -> Result<Value> {
    let record_list = store.version_record_list(pid)?;
    let after_id = store.version_id_of(pid, after)?;
    let after_record = record_list.iter().find(|one| one["versionId"] == after_id.as_str()).cloned().unwrap_or(Value::Null);
    let before_record = match before.filter(|one| !one.is_null() && *one != &json!("")) {
        None => {
            let number = after_record["number"].as_u64().unwrap_or(1) as usize;
            record_list[number.saturating_sub(2)].clone()
        }
        Some(_) => {
            let before_id = store.version_id_of(pid, before)?;
            record_list.iter().find(|one| one["versionId"] == before_id.as_str()).cloned().unwrap_or(Value::Null)
        }
    };
    let document = |record: &Value| -> Result<Value> {
        let data = store.version_data(pid, &text_of(&record["versionId"]))?;
        plan_check(data.get("plan").filter(|plan| truthy(Some(plan))).unwrap_or(&json!({})))
    };
    let answer = dmt_core::plan::compare::document_versions_compare(&document(&before_record)?, &document(&after_record)?, "actionList", action_key, action_label, context);
    let mut out = Map::new();
    out.insert("before".into(), version_said(&before_record));
    out.insert("after".into(), version_said(&after_record));
    out.insert("itemKey".into(), json!("actionList"));
    for (key, value) in answer.as_object().into_iter().flatten() {
        out.insert(key.clone(), value.clone());
    }
    Ok(Value::Object(out))
}
