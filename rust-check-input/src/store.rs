//! The resources of the input workspace (`dmt/check_input/input_store.py`, doc/chk_impl_input.md#the-resources):
//! made, read, changed, copied, removed. A resource is one YAML file of the fixed format, the file the truth:
//!
//! ```text
//! {input workspace}/input/{kind}/{id}.yaml     the very text a pack carries
//! {input workspace}/input/rank.yaml            the order a person gave the resources of each kind
//! ```
//!
//! A versioned plan is the one kind kept otherwise: an item of the workspace object, a version a version
//! (version.rs); the store answers it as a file of the format says it and writes it from one.
//!
//! A file that does not read as YAML is python's to say (the words of its YAML reader): such a call is
//! passed on, nothing written before.

use std::path::PathBuf;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{strip, text_of, truthy};
use dmt_check::format::{
    FORMAT, KIND_ACTION, KIND_CHOICE_MAP, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, id_check, kind_check, kind_label_of, name_shown, reference_list, resource_check,
};
use dmt_core::api::pass_on;
use dmt_core::fileio::text_write_atomic;
use dmt_core::ids::{id_new, time_now};
use dmt_core::project::Project;
use dmt_core::rank::{order_move, order_sorted};
use dmt_core::workspace::{Workspace, core_error};

use crate::home::input_project_check;

pub const FOLDER: &str = "input";
const FILE_HEADER: &str = "A resource of Migration check input (doc/chk_impl_input_format.md): {label}.\nWritten by the tool; a change made by hand is read as it is, and refused where the format does not say it.";
const RANK_FILE: &str = "rank.yaml";
const RANK_FORMAT: &str = "dmt.check-input-rank/1";
const RANK_HEADER: &str = "The order a person gave the resources of Migration check input, a kind at a time (doc/chk_impl_input.md#the-resources).\nWritten by the tool when a resource is dragged to another place; removing this file puts every kind back in the order its resources were made.";
/// the keys of a resource a change may not set: who it is, and when it was made
pub const KEY_KEPT_LIST: [&str; 4] = ["format", "kind", "id", "timeCreated"];

/// the word a resource made without a name is named by, and a number
fn name_word(kind: &str) -> &'static str {
    match kind {
        KIND_VERSIONED_PLAN | KIND_PLAN => "Migration check plan",
        KIND_ACTION => "Check action",
        KIND_SCOPE => "Scope",
        _ => "Option set mapping",
    }
}

/// "# {line}\n" of every line of a text
pub fn comment(text: &str) -> String {
    text.lines().map(|line| format!("# {line}\n")).collect()
}

/// a resource as the text of its file: a comment saying what it is, then its YAML
pub fn resource_text(resource: &Value) -> String {
    let label = kind_label_of(resource["kind"].as_str().unwrap_or("")).to_lowercase();
    comment(&FILE_HEADER.replace("{label}", &label)) + &dmt_base::yaml_dump::yaml_dump(resource)
}

/// a file read as YAML; one that does not read is python's to say in its words
pub fn yaml_text_read(text: &str) -> Result<Value> {
    dmt_base::yaml::yaml_read(text).map_err(|_| pass_on("a file of the input workspace that does not read as YAML: python says why in its words"))
}

/// a value as python's `str(x or '')` makes a text of it
pub fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// a resource with keys of another taken out
pub fn without(resource: &Value, key_list: &[&str]) -> Map<String, Value> {
    resource.as_object().map(|map| map.iter().filter(|(key, _)| !key_list.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect()).unwrap_or_default()
}

pub struct InputStore {
    pub project: Project,
    pub workspace: Workspace,
    pub root: PathBuf,
}

/// the resources that name a resource: { kind, id, name }
pub type Holder = Value;

impl InputStore {
    pub fn open(project: Project) -> Result<InputStore> {
        let project = input_project_check(project)?;
        let workspace = Workspace::open(&project)?;
        let root = project.path(&[FOLDER]);
        Ok(InputStore { project, workspace, root })
    }

    /// what every write of a file asks first: the lease of the area written (python's write_guard)
    pub fn write_guard(&self) -> Result<()> {
        drop(react_doc_core::lock::write_begin().map_err(core_error)?);
        Ok(())
    }

    // ---------- files
    pub fn dir(&self, kind: &str) -> Result<PathBuf> {
        Ok(self.root.join(kind_check(Some(&json!(kind)))?))
    }

    pub fn file(&self, kind: &str, rid: &str) -> Result<PathBuf> {
        Ok(self.dir(kind)?.join(format!("{}.yaml", id_check(Some(&json!(rid)), "an id")?)))
    }

    pub fn id_list(&self, kind: &str) -> Result<Vec<String>> {
        if kind_check(Some(&json!(kind)))? == KIND_VERSIONED_PLAN {
            return Ok(self.versioned_id_list());
        }
        let folder = self.dir(kind)?;
        let Ok(read) = std::fs::read_dir(&folder) else { return Ok(Vec::new()) };
        let mut out: Vec<String> = read
            .filter_map(|one| one.ok())
            .filter(|one| one.file_type().is_ok_and(|kind| !kind.is_dir()))
            .map(|one| one.file_name().to_string_lossy().into_owned())
            .filter(|name| name.ends_with(".yaml") && !name.starts_with('.'))
            .map(|name| name[..name.len() - 5].to_string())
            .collect();
        out.sort();
        Ok(out)
    }

    // ---------- read
    /// a resource as its file says it, in its form; None when there is none. A file the format refuses is
    /// answered as it can be: its id, its kind, and why it is not read (problem)
    pub fn find(&self, kind: &str, rid: &str) -> Result<Option<Value>> {
        if kind == KIND_VERSIONED_PLAN {
            if id_check(Some(&json!(rid)), "an id").is_err() {
                return Ok(None);
            }
            return self.versioned_find(rid);
        }
        let Ok(path) = self.file(kind, rid) else { return Ok(None) };
        if !path.is_file() {
            return Ok(None);
        }
        let text = std::fs::read_to_string(&path).map_err(|_| pass_on("a file of the input workspace that does not read as UTF-8"))?;
        let data = if text.trim().is_empty() { json!({}) } else { yaml_text_read(&text)? };
        let data = match data {
            Value::Null => json!({}),
            Value::Object(map) => Value::Object(map),
            _ => return Err(pass_on("a file of the input workspace that is no mapping: python says why in its words")),
        };
        let mut said = data.as_object().cloned().unwrap_or_default();
        said.insert("id".into(), if truthy(data.get("id")) { data["id"].clone() } else { json!(rid) });
        said.insert("kind".into(), if truthy(data.get("kind")) { data["kind"].clone() } else { json!(kind) });
        Ok(Some(match resource_check(&Value::Object(said), kind) {
            Ok(resource) => resource,
            Err(error) => json!({ "format": FORMAT, "kind": kind, "id": rid, "name": rid, "problem": format!("its file is not read: {}", error.message) }),
        }))
    }

    pub fn get(&self, kind: &str, rid: &str) -> Result<Value> {
        match self.find(kind, rid)? {
            Some(found) => Ok(found),
            None => Err(not_found(format!("no {} {rid}", kind_label_of(&kind_check(Some(&json!(kind)))?).to_lowercase()))),
        }
    }

    /// the resources of a kind, in the order a person gave them: the ranked by rank, the others after them
    /// in the order they were made
    pub fn all(&self, kind: &str) -> Result<Vec<Value>> {
        let mut found = Vec::new();
        for rid in self.id_list(kind)? {
            if let Some(one) = self.find(kind, &rid)? {
                found.push(one);
            }
        }
        found.sort_by(|a, b| (text_or(a.get("timeCreated")), text_of(&a["id"])).cmp(&(text_or(b.get("timeCreated")), text_of(&b["id"]))));
        let rank = self.rank_map(Some(kind))?;
        let rank = rank.as_object().cloned().unwrap_or_default();
        if rank.is_empty() {
            return Ok(found);
        }
        let thing_list: Vec<Value> = found.iter().enumerate().map(|(index, one)| json!({ "id": one["id"], "rank": rank.get(&text_of(&one["id"])).cloned().unwrap_or(json!("")), "index": index })).collect();
        Ok(order_sorted(thing_list).iter().map(|one| found[one["index"].as_u64().unwrap_or(0) as usize].clone()).collect())
    }

    pub fn everything(&self) -> Result<Map<String, Value>> {
        let mut out = Map::new();
        for kind in KIND_LIST {
            out.insert(kind.into(), Value::Array(self.all(kind)?));
        }
        Ok(out)
    }

    // ---------- the order of a kind
    /// { id: rank } of a kind (None: of every kind, { kind: { id: rank } }), as the rank file says it
    pub fn rank_map(&self, kind: Option<&str>) -> Result<Value> {
        let path = self.root.join(RANK_FILE);
        let data = match std::fs::read_to_string(&path) {
            Ok(text) if !text.trim().is_empty() => yaml_text_read(&text)?,
            _ => Value::Null,
        };
        let by_kind = data.get("rankByKind").and_then(Value::as_object).cloned().unwrap_or_default();
        let mut clean = Map::new();
        for one in KIND_LIST {
            let mut rank = Map::new();
            if let Some(said) = by_kind.get(one).and_then(Value::as_object) {
                for (rid, value) in said {
                    rank.insert(rid.clone(), json!(text_of(value)));
                }
            }
            clean.insert(one.into(), Value::Object(rank));
        }
        Ok(match kind {
            None => Value::Object(clean),
            Some(kind) => clean[kind_check(Some(&json!(kind)))?.as_str()].clone(),
        })
    }

    fn rank_write(&self, by_kind: &Map<String, Value>) -> Result<()> {
        std::fs::create_dir_all(&self.root).map_err(|error| dmt_core::fileio::disk_error(&self.root, error))?;
        let mut kept = Map::new();
        for kind in KIND_LIST {
            if let Some(rank) = by_kind.get(kind).filter(|one| truthy(Some(one))) {
                kept.insert(kind.into(), rank.clone());
            }
        }
        let text = comment(RANK_HEADER) + &dmt_base::yaml_dump::yaml_dump(&json!({ "format": RANK_FORMAT, "rankByKind": kept }));
        text_write_atomic(&self.root.join(RANK_FILE), &text)
    }

    /// a resource put in another place among those of its kind: right before one, right after one, or the
    /// last. Its rank is written (and, the first time, those of the resources it passes), nothing of any
    /// resource: { kind, id, rankById }
    pub fn move_to(&self, kind: &str, rid: &str, before: &str, after: &str) -> Result<Value> {
        self.write_guard()?;
        let kind = kind_check(Some(&json!(kind)))?;
        let mut by_kind = self.rank_map(None)?.as_object().cloned().unwrap_or_default();
        let rank = by_kind[kind.as_str()].as_object().cloned().unwrap_or_default();
        let mut made = Vec::new();
        for one_id in self.id_list(&kind)? {
            if let Some(one) = self.find(&kind, &one_id)? {
                made.push(one);
            }
        }
        made.sort_by(|a, b| (text_or(a.get("timeCreated")), text_of(&a["id"])).cmp(&(text_or(b.get("timeCreated")), text_of(&b["id"]))));
        let moved = id_check(Some(&json!(rid)), "an id")?;
        let thing_list: Vec<Value> = made.iter().map(|one| json!({ "id": one["id"], "name": one.get("name").cloned().unwrap_or(json!("")), "rank": rank.get(&text_of(&one["id"])).cloned().unwrap_or(json!("")) })).collect();
        let changed = order_move(&thing_list, &moved, before, after, &kind_label_of(&kind).to_lowercase())?;
        let here: Vec<String> = made.iter().map(|one| text_of(&one["id"])).collect();
        let mut merged = rank.clone();
        for (one_id, value) in &changed {
            merged.insert(one_id.clone(), json!(value));
        }
        let kept: Map<String, Value> = merged.into_iter().filter(|(one_id, _)| here.contains(one_id)).collect();
        by_kind.insert(kind.clone(), Value::Object(kept));
        self.rank_write(&by_kind)?;
        let rank_by_id: Map<String, Value> = changed.into_iter().map(|(one_id, value)| (one_id, json!(value))).collect();
        Ok(json!({ "kind": kind, "id": rid, "rankById": rank_by_id }))
    }

    // ---------- write
    /// a resource written whole: put in its form first (refused otherwise), its file replaced at once. A
    /// versioned plan: its history written (new, or its later versions added)
    pub fn write(&mut self, resource: &Value) -> Result<Value> {
        self.write_guard()?;
        let checked = resource_check(resource, "")?;
        let kind = text_of(&checked["kind"]);
        if kind == KIND_VERSIONED_PLAN {
            return self.versioned_write_whole(&checked, None);
        }
        let dir = self.dir(&kind)?;
        std::fs::create_dir_all(&dir).map_err(|error| dmt_core::fileio::disk_error(&dir, error))?;
        text_write_atomic(&self.file(&kind, &text_of(&checked["id"]))?, &resource_text(&checked))?;
        Ok(checked)
    }

    /// a resource made at once: an id of its own, the name given (a plan, a scope and a mapping are named
    /// when made; an action may stay without one), what is given of its kind
    pub fn create(&mut self, kind: &str, data: Option<&Value>, name: &str) -> Result<Value> {
        let kind = kind_check(Some(&json!(kind)))?;
        let now = time_now();
        let body = without(data.unwrap_or(&Value::Null), &KEY_KEPT_LIST);
        let given = if name.is_empty() { text_or(body.get("name")) } else { name.to_string() };
        let mut said = strip(&given).to_string();
        if said.is_empty() && kind != KIND_ACTION {
            said = self.name_free(&kind, name_word(&kind))?;
        }
        if kind == KIND_VERSIONED_PLAN {
            let plan: Map<String, Value> = body.iter().filter(|(key, _)| crate::version::PLAN_KEY_LIST.contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
            let plan = if plan.is_empty() {
                None
            } else {
                let mut plan = plan;
                plan.insert("name".into(), json!(said));
                Some(Value::Object(plan))
            };
            return self.versioned_create(&said, plan.as_ref(), None, "");
        }
        let mut out = body;
        out.insert("format".into(), json!(FORMAT));
        out.insert("kind".into(), json!(kind));
        out.insert("id".into(), json!(id_new()));
        out.insert("name".into(), json!(said));
        out.insert("timeCreated".into(), json!(now));
        out.insert("timeUpdated".into(), json!(now));
        self.write(&Value::Object(out))
    }

    /// a name no resource of the kind has (a plan: no plan of either kind): the word given and a number
    pub fn name_free(&self, kind: &str, word: &str) -> Result<String> {
        let kind_list: Vec<&str> = if kind == KIND_VERSIONED_PLAN || kind == KIND_PLAN { vec![KIND_VERSIONED_PLAN, KIND_PLAN] } else { vec![kind] };
        let mut taken: Vec<Value> = Vec::new();
        for one_kind in kind_list {
            for one in self.all(one_kind)? {
                let name = one.get("name").cloned().unwrap_or(Value::Null);
                if !taken.contains(&name) {
                    taken.push(name);
                }
            }
        }
        let mut count = taken.len() + 1;
        while taken.contains(&json!(format!("{word} {count}"))) {
            count += 1;
        }
        Ok(format!("{word} {count}"))
    }

    /// keys of a resource replaced (a key given as null is taken away); who it is and when it was made
    /// stay. What it becomes is put in its form, and refused whole when the format does not say it
    pub fn update(&mut self, kind: &str, rid: &str, patch: &Value) -> Result<Value> {
        let current = self.get(kind, rid)?;
        if let Some(problem) = current.get("problem") {
            return Err(invalid(format!("{}: put its file right, or remove it", text_of(problem))));
        }
        let Some(patch) = patch.as_object() else { return Err(invalid("a change of a resource is a mapping of its keys")) };
        if kind == KIND_VERSIONED_PLAN {
            let mut plan = self.versioned_latest(rid)?;
            for (key, value) in patch {
                if !crate::version::PLAN_KEY_LIST.contains(&key.as_str()) {
                    continue;
                }
                if value.is_null() {
                    plan.as_object_mut().map(|map| map.shift_remove(key));
                } else if let Some(map) = plan.as_object_mut() {
                    map.insert(key.clone(), value.clone());
                }
            }
            return self.versioned_write_latest(rid, &plan);
        }
        let mut body = current.as_object().cloned().unwrap_or_default();
        for (key, value) in patch {
            if KEY_KEPT_LIST.contains(&key.as_str()) {
                continue;
            }
            if value.is_null() {
                body.shift_remove(key);
            } else {
                body.insert(key.clone(), value.clone());
            }
        }
        body.insert("timeUpdated".into(), json!(time_now()));
        self.write(&Value::Object(body))
    }

    /// a copy under an id of its own: what it names stays named
    pub fn duplicate(&mut self, kind: &str, rid: &str, name: &str) -> Result<Value> {
        let current = self.get(kind, rid)?;
        if let Some(problem) = current.get("problem") {
            return Err(invalid(format!("{}: put its file right first", text_of(problem))));
        }
        let mut key_list = KEY_KEPT_LIST.to_vec();
        key_list.push("timeUpdated");
        let body = without(&current, &key_list);
        let base = if !name.is_empty() {
            name.to_string()
        } else if truthy(current.get("name")) {
            format!("{} (copy)", text_of(&current["name"]))
        } else {
            String::new()
        };
        let taken: Vec<Value> = self.all(kind)?.iter().map(|one| one.get("name").cloned().unwrap_or(Value::Null)).collect();
        let (mut said, mut count) = (base.clone(), 2);
        while !said.is_empty() && taken.contains(&json!(said)) {
            said = format!("{base} {count}");
            count += 1;
        }
        if kind == KIND_VERSIONED_PLAN {
            let mut version_list = current["versionList"].clone();
            if let Some(last) = version_list.as_array_mut().and_then(|list| list.last_mut()) {
                last["plan"]["name"] = json!(said);
            }
            let now = time_now();
            let copied = json!({ "format": FORMAT, "kind": kind, "id": id_new(), "name": said, "timeCreated": now, "timeUpdated": now, "versionList": version_list });
            return self.versioned_write_whole(&copied, None);
        }
        self.create(kind, Some(&Value::Object(body)), &said)
    }

    /// a resource removed: its file gone. What named it says so from then on (never refused for it)
    pub fn remove(&mut self, kind: &str, rid: &str) -> Result<Value> {
        self.write_guard()?;
        if kind == KIND_VERSIONED_PLAN {
            self.versioned_remove(&id_check(Some(&json!(rid)), "an id")?)?;
            return Ok(json!({ "kind": kind, "id": rid, "usedByList": [] }));
        }
        let path = self.file(kind, rid)?;
        if !path.is_file() {
            return Err(not_found(format!("no {} {rid}", kind_label_of(&kind_check(Some(&json!(kind)))?).to_lowercase())));
        }
        let used = self.used_by(kind, rid, None)?;
        std::fs::remove_file(&path).map_err(|error| dmt_core::fileio::disk_error(&path, error))?;
        Ok(json!({ "kind": kind, "id": rid, "usedByList": used }))
    }

    // ---------- what names what
    /// the resources naming one: [{ kind, id, name }]
    pub fn used_by(&self, kind: &str, rid: &str, everything: Option<&Map<String, Value>>) -> Result<Vec<Holder>> {
        let holder_kind_list: &[&str] = match kind {
            KIND_ACTION => &[KIND_PLAN],
            KIND_SCOPE => &[KIND_VERSIONED_PLAN, KIND_PLAN],
            KIND_CHOICE_MAP => &[KIND_VERSIONED_PLAN, KIND_ACTION],
            _ => &[],
        };
        let mut out = Vec::new();
        for holder_kind in holder_kind_list {
            let list = match everything {
                Some(everything) => everything.get(*holder_kind).and_then(Value::as_array).cloned().unwrap_or_default(),
                None => self.all(holder_kind)?,
            };
            for one in list {
                if reference_list(&one).iter().any(|reference| reference.0 == kind && reference.1 == rid) {
                    let shown = name_shown(&one);
                    out.push(json!({ "kind": holder_kind, "id": one["id"], "name": if shown.is_empty() { text_of(&one["id"]) } else { shown } }));
                }
            }
        }
        Ok(out)
    }

    /// the name a resource has now written where others name it ({ id, name }). Answers how many resources
    /// were written
    pub fn name_follow(&mut self, kind: &str, rid: &str, name: &str) -> Result<usize> {
        let mut count = 0;
        for holder in self.used_by(kind, rid, None)? {
            let holder_kind = text_of(&holder["kind"]);
            let holder_id = text_of(&holder["id"]);
            let mut resource = self.get(&holder_kind, &holder_id)?;
            if holder_kind == KIND_VERSIONED_PLAN {
                // in its latest version while it is open; a version kept as it is keeps the name it said
                let latest = resource["versionList"].as_array().and_then(|list| list.last()).cloned().unwrap_or(Value::Null);
                if truthy(latest.get("isLocked")) {
                    continue;
                }
                let mut plan = latest["plan"].clone();
                if plan_ref_name_set(&mut plan, kind, rid, name) {
                    self.versioned_write_latest(&holder_id, &plan)?;
                    count += 1;
                }
                continue;
            }
            if ref_name_set(&mut resource, kind, rid, name) {
                if !truthy(resource.get("timeUpdated")) {
                    resource["timeUpdated"] = json!(time_now());
                }
                self.write(&resource)?;
                count += 1;
            }
        }
        Ok(count)
    }
}

fn scope_ref_name_set(holder: &mut Value, rid: &str, name: &str) -> bool {
    let mut changed = false;
    for said in holder.get_mut("scope").and_then(Value::as_object_mut).into_iter().flat_map(|map| map.values_mut()) {
        for reference in said.as_object_mut().into_iter().flat_map(|map| map.values_mut()) {
            if reference["id"] == rid && reference.get("name") != Some(&json!(name)) {
                reference["name"] = json!(name);
                changed = true;
            }
        }
    }
    changed
}

fn rule_map_name_set(action: &mut Value, rid: &str, name: &str) -> bool {
    let mut changed = false;
    for rule in action.get_mut("columnList").and_then(Value::as_array_mut).into_iter().flatten() {
        let Some(map) = rule.get_mut("choice").and_then(|choice| choice.get_mut("map")).filter(|map| map.is_object()) else { continue };
        if map.get("ref") == Some(&json!(rid)) && map.get("name") != Some(&json!(name)) {
            map["name"] = json!(name);
            changed = true;
        }
    }
    changed
}

/// the name the plan of a version (of a versioned plan) names a resource by, made the one given
pub fn plan_ref_name_set(plan: &mut Value, kind: &str, rid: &str, name: &str) -> bool {
    let mut changed = false;
    if kind == KIND_SCOPE {
        changed = scope_ref_name_set(plan, rid, name);
    }
    if kind == KIND_CHOICE_MAP {
        for action in plan.get_mut("actionList").and_then(Value::as_array_mut).into_iter().flatten() {
            changed = rule_map_name_set(action, rid, name) || changed;
        }
    }
    changed
}

/// the name a resource names another by, made the one given. A versioned plan: in every version
pub fn ref_name_set(resource: &mut Value, kind: &str, rid: &str, name: &str) -> bool {
    let holder_kind = text_of(&resource["kind"]);
    if holder_kind == KIND_VERSIONED_PLAN {
        let mut changed = false;
        for version in resource.get_mut("versionList").and_then(Value::as_array_mut).into_iter().flatten() {
            if let Some(plan) = version.get_mut("plan") {
                changed = plan_ref_name_set(plan, kind, rid, name) || changed;
            }
        }
        return changed;
    }
    let mut changed = false;
    if holder_kind == KIND_PLAN && kind == KIND_ACTION {
        for one in resource.get_mut("actionList").and_then(Value::as_array_mut).into_iter().flatten() {
            if one["id"] == rid && one.get("name") != Some(&json!(name)) {
                one["name"] = json!(name);
                changed = true;
            }
        }
    }
    if holder_kind == KIND_PLAN && kind == KIND_SCOPE {
        changed = scope_ref_name_set(resource, rid, name) || changed;
    }
    if holder_kind == KIND_ACTION && kind == KIND_CHOICE_MAP {
        changed = rule_map_name_set(resource, rid, name) || changed;
    }
    changed
}

/// what a resource says of its kind: without who it is and when it was written (what two copies of one
/// resource are compared by)
pub fn resource_body(resource: &Value) -> Value {
    let envelope = dmt_check::format::ENVELOPE_KEY_LIST;
    Value::Object(
        resource
            .as_object()
            .map(|map| map.iter().filter(|(key, _)| !envelope.contains(&key.as_str()) || ["name", "description", "note"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect())
            .unwrap_or_default(),
    )
}
