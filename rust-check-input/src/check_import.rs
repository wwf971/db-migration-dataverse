//! A pack of Migration check input read by the Migration check (`dmt/check/check_input_import.py`,
//! doc/chk_impl_input.md#read-by-the-migration-check): the resources of its own made of what other people wrote
//! with the input tool. **This is the one place where the fixed format (`dmt.check-input/1`) is translated into what
//! the Migration check keeps today**, as python's module is for python.
//!
//! ```text
//! check/input/inspect   what a pack holds, nothing written: its resources with their problems, its plans, the
//!                       actions no plan of it names, the base resources it carries
//! check/input/import    mode plan: every plan of the pack (or those picked) a new migration check plan (a versioned
//!                       plan in as many versions); mode into: the actions picked added to a plan there is; mode
//!                       base: the base resources it carries alone
//! ```
//!
//! A plan of the pack becomes a migration check plan with its two sides the database parameters source and target,
//! bound to nothing; the tables its actions describe tables of the plan's own; the option set mappings its rules go
//! through mappings of the plan; its scopes scopes of the plan's own. What a pack lacks, or says half, is said and
//! the rest goes on (noteList).
//!
//! `plan_document_of` is that translation of one plan alone, nothing written: the document of the plan it would
//! become, for whoever reads a plan file and shows it as the Migration check shows a plan.

use std::collections::HashMap;

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};
use dmt_check::format::{KIND_ACTION, KIND_CHOICE_MAP, KIND_PLAN as INPUT_KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, name_shown, version_plan_of};
use dmt_check_tool::plan::{KIND_PLAN, OPTION_LIMIT, document_of, param_check, plan_open, plan_path};
use dmt_check_tool::resolve::PlanResolver;
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, param_of, text_param};
use dmt_core::ids::{id_new, time_now};
use dmt_core::pack_entry::{Carried, TYPE_RESOURCE, resource_entry_import};
use dmt_core::plan::table::{table_new, version_latest};
use dmt_core::plan::take::{choice_put, table_put};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_core::workspace::{Put, PutMode};

use crate::pack::{PackRead, pack_describe, pack_read};

const MODE_PLAN: &str = "plan";
const MODE_INTO: &str = "into";
/// nothing made of its plans and actions: the base resources it carries alone
const MODE_BASE: &str = "base";
const MODE_LIST: [&str; 3] = [MODE_PLAN, MODE_INTO, MODE_BASE];
/// the tool taking the pack, as the kinds of resource files name it
const TOOL_ID: &str = "check";
const SIDE_LIST: [&str; 2] = ["source", "target"];
const CHECK_ROW_COMPARE: &str = "row-compare";
const LOGIC_OP_LIST: [&str; 3] = ["and", "or", "not"];
const PLAN_KIND_SET: [&str; 2] = [KIND_VERSIONED_PLAN, INPUT_KIND_PLAN];
/// the keys of a table and of a column the format says, as a table of a plan keeps them
const TABLE_KEY_LIST: [&str; 5] = ["logical", "name", "entitySet", "primaryId", "primaryName"];
const COLUMN_KEY_LIST: [&str; 8] = ["logical", "name", "type", "choice", "targetList", "isRequired", "maxLength", "isValidForRead"];
const REASON_TARGET_NONE: &str = "not complete in the input: no column of the target";
const REASON_RECORD_OPEN: &str = "not complete in the input: the columns of the records referred to are not all named";

fn label(resource: &Value) -> String {
    let shown = name_shown(resource);
    if shown.is_empty() { text_of(&resource["id"]) } else { shown }
}

/// python's `value not in (None, '', [])`: something said
fn is_said(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::String(text)) => !text.is_empty(),
        Some(Value::Array(list)) => !list.is_empty(),
        Some(_) => true,
    }
}

/// a resource of the pack by its kind and id
fn pack_find<'a>(pack: &'a PackRead) -> impl Fn(&str, &str) -> Option<Value> + 'a {
    move |kind: &str, rid: &str| pack.value["resourceList"].as_array().into_iter().flatten().find(|one| one["kind"] == kind && one["id"] == rid).cloned()
}

/// the actions a plan of a pack runs: those a single plan names, those the latest version of a versioned plan holds
fn plan_action_refs(plan: &Value) -> Vec<Value> {
    if plan.get("kind").and_then(Value::as_str) == Some(KIND_VERSIONED_PLAN) {
        return list_at(&version_plan_of(plan, None), "actionList").to_vec();
    }
    list_at(plan, "actionList").to_vec()
}

/// What a pack holds, as a person looks at it before anything is made: what the reader says of it, its plans, the
/// actions no plan of it names, and the base resources it carries, said against the workspace
pub fn input_inspect(store: &Store, data: &[u8], file_name: &str) -> Result<Value> {
    let pack = pack_read(data, file_name)?;
    let mut out = pack_describe(&pack, None, Some(store), Some(&[TOOL_ID.to_string()]), false, "")?;
    let resource_list = pack.value["resourceList"].as_array().cloned().unwrap_or_default();
    let named: Vec<String> = resource_list.iter().filter(|one| one["kind"] == INPUT_KIND_PLAN).flat_map(|one| list_at(one, "actionList").iter().map(|reference| text_of(&reference["id"])).collect::<Vec<_>>()).collect();
    out["planList"] = Value::Array(
        resource_list
            .iter()
            .filter(|one| PLAN_KIND_SET.contains(&text_at(one, "kind")))
            .map(|one| {
                let mut said = json!({ "id": one["id"], "kind": one["kind"], "name": label(one), "actionCount": plan_action_refs(one).len() });
                if one["kind"] == KIND_VERSIONED_PLAN {
                    said["versionCount"] = json!(list_at(one, "versionList").len());
                }
                said
            })
            .collect(),
    );
    out["looseActionList"] = Value::Array(resource_list.iter().filter(|one| one["kind"] == KIND_ACTION && !named.contains(&text_of(&one["id"]))).map(|one| json!({ "id": one["id"], "name": label(one) })).collect());
    out["carriedList"] = Value::Array(out["entryList"].as_array().into_iter().flatten().filter(|one| one["type"] != "input").cloned().collect());
    Ok(out)
}

/// the base resources of a pack picked (their ids as entries) taken into the workspace, each a copy as Import of
/// its file makes one: what the import of the rest of the pack then finds here. A thing of a plugin (a query, a
/// comparison) is taken into the plugin of the Migration check keeping it (plugin.rs HOST_LIST), what it names of
/// the base resources taken in under another key following them (check_input_import.py)
fn carried_import(store: &mut Store, pack: &PackRead, carried_list: &[String], note_list: &mut Vec<String>) -> Result<Vec<Value>> {
    if carried_list.is_empty() {
        return Ok(Vec::new());
    }
    let found: Vec<&Carried> = pack.carried.iter().filter(|one| carried_list.contains(&one.id())).collect();
    let resource_list: Vec<Carried> = found.iter().filter(|one| one.entry_type() == TYPE_RESOURCE).map(|one| (*one).clone()).collect();
    let plugin_list: Vec<Carried> = found.iter().filter(|one| one.entry_type() != TYPE_RESOURCE).map(|one| (*one).clone()).collect();
    let tools = [TOOL_ID.to_string()];
    let (mut out, key_after) = resource_entry_import(store, &resource_list, Some(&tools), "copy", &HashMap::new(), note_list, false, "", "")?;
    out.extend(crate::plugin_entry::plugin_entry_import(&store.project, &plugin_list, Some(&tools), "copy", &HashMap::new(), &key_after, note_list));
    Ok(out)
}

// ---------- the format, as the tool keeps it

/// a table of the format as a table of a plan describes one: its names, its columns
pub fn definition_of(table: &Value) -> Value {
    let mut out = Map::new();
    for key in TABLE_KEY_LIST {
        if table.get(key).is_some_and(|one| !one.is_null() && one.as_str() != Some("")) {
            out.insert(key.into(), table[key].clone());
        }
    }
    let column_list: Vec<Value> = list_at(table, "columnList")
        .iter()
        .map(|column| Value::Object(COLUMN_KEY_LIST.iter().filter(|key| is_said(column.get(**key))).map(|key| (key.to_string(), column[*key].clone())).collect()))
        .collect();
    out.insert("columnList".into(), Value::Array(column_list));
    Value::Object(out)
}

/// what a later description of a table says that the first lacks, added to the first. Whether the two differed
fn definition_merge(first: &mut Value, later: &Value) -> bool {
    let mut is_different = false;
    for key in TABLE_KEY_LIST {
        let (said, before) = (later.get(key).filter(|one| truthy(Some(one))).cloned(), first.get(key).filter(|one| truthy(Some(one))).cloned());
        match (said, before) {
            (Some(said), None) => first[key] = said,
            (Some(said), Some(before)) if said != before => is_different = true,
            _ => {}
        }
    }
    let first_logical: Vec<String> = list_at(first, "columnList").iter().map(|one| text_of(&one["logical"])).collect();
    let later_logical: Vec<String> = list_at(later, "columnList").iter().map(|one| text_of(&one["logical"])).collect();
    let set_of = |list: &[String]| -> std::collections::BTreeSet<String> { list.iter().cloned().collect() };
    if set_of(&first_logical) != set_of(&later_logical) {
        is_different = true;
    }
    for column in list_at(later, "columnList").to_vec() {
        let logical = text_of(&column["logical"]);
        let said = list_at(first, "columnList").iter().find(|one| text_of(&one["logical"]) == logical).cloned();
        match said {
            None => {
                if let Some(list) = first.get_mut("columnList").and_then(Value::as_array_mut) {
                    list.push(column.clone());
                }
            }
            Some(said) => {
                if ["type", "choice", "targetList"].iter().any(|key| said.get(*key) != column.get(*key)) {
                    is_different = true;
                }
            }
        }
    }
    is_different
}

/// the option set a side of a mapping names, as a plan keeps one: its options as the mapping says them, else the
/// values its pairs name (a value its own label)
fn choice_of_side(mapping: &Value, side: &str, name: &str) -> Value {
    let said = mapping.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    let mut option_list: Vec<Value> = list_at(&said, "optionList").iter().map(|one| json!({ "value": one.get("value").cloned().unwrap_or(Value::Null), "label": one.get("label").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default() })).collect();
    if option_list.is_empty() {
        let mut seen: Vec<Value> = Vec::new();
        for pair in list_at(mapping, "optionList") {
            if let Some(value) = pair.get(side).filter(|one| !one.is_null()) {
                if !seen.contains(value) {
                    seen.push(value.clone());
                }
            }
        }
        option_list = seen.into_iter().map(|value| json!({ "value": value, "label": py_str(&value) })).collect();
    }
    let mut out = json!({ "name": name });
    if let Some(display) = said.get("displayName").filter(|one| truthy(Some(one))) {
        out["displayName"] = display.clone();
    }
    out["optionList"] = Value::Array(option_list);
    out
}

/// whether the pairs of columns of the records a lookup refers to are none, or not all named
fn match_is_open(node: Option<&Value>) -> bool {
    fn leaf_list(one: Option<&Value>) -> Vec<Value> {
        let Some(one) = one.filter(|one| truthy(Some(one))) else { return Vec::new() };
        if LOGIC_OP_LIST.contains(&text_at(one, "op")) {
            return list_at(one, "itemList").iter().flat_map(|item| leaf_list(Some(item))).collect();
        }
        vec![one.clone()]
    }
    let found = leaf_list(node);
    found.is_empty() || found.iter().any(|leaf| !truthy(leaf.get("source")) || !truthy(leaf.get("target")))
}

/// The resources of a pack written into one plan: its tables, its option set mappings, its actions. Everything left
/// out or decided on the way is said (note), never raised. Without a plan (an action translated alone), nothing is
/// written and a rule going through a mapping kept as a resource is kept as not compared
struct Translation<'a, 'b> {
    plan: Option<(&'b mut Value, PlanResolver<'a>)>,
    find: Box<dyn Fn(&str, &str) -> Option<Value> + 'b>,
    param_by_side: Vec<(String, String)>,
    note_list: &'b mut Vec<String>,
    from_said: Value,
    table_id: Vec<((String, String), String)>,
    table_reused: Vec<String>,
    map_key_by_id: Vec<(String, Option<String>)>,
    added: Vec<String>,
    /// a versioned plan made version by version: a table keeps the id it had in the version before, an action the id
    /// it has in the input
    table_id_given: Vec<((String, String), String)>,
    is_id_kept: bool,
}

impl<'a, 'b> Translation<'a, 'b> {
    fn param_of(&self, side: &str) -> String {
        self.param_by_side.iter().find(|(one, _)| one == side).map(|(_, param)| param.clone()).unwrap_or_else(|| side.to_string())
    }

    fn note(&mut self, text: String) {
        if !self.note_list.contains(&text) {
            self.note_list.push(text);
        }
    }

    fn table_id_of(&self, param: &str, logical: &str) -> Option<String> {
        self.table_id.iter().find(|((p, l), _)| p == param && l == logical).map(|(_, id)| id.clone())
    }

    /// the tables the actions describe taken into the plan, one per parameter and logical name: the descriptions
    /// merged; a table the plan holds already in the parameter is reused as it is
    fn tables_take(&mut self, action_list: &[Value]) {
        let mut merged: Vec<((String, String), Value, String)> = Vec::new();
        let mut choice_by: Vec<((String, String), Value)> = Vec::new();
        for action in action_list {
            for side in SIDE_LIST {
                let said = action.get(side).filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
                let param = self.param_of(side);
                let mut table_list: Vec<Value> = vec![said.get("table").cloned().unwrap_or(Value::Null)];
                table_list.extend(list_at(&said, "referredList").iter().cloned());
                for table in table_list.iter().filter(|one| truthy(Some(one))) {
                    let key = (param.clone(), text_of(&table["logical"]));
                    let definition = definition_of(table);
                    match merged.iter_mut().find(|(one, _, _)| *one == key) {
                        None => merged.push((key, definition, label(action))),
                        Some((_, first, said_by)) => {
                            let said_by = said_by.clone();
                            if definition_merge(first, &definition) {
                                self.note(format!(
                                    "{} ({param}) is described differently by {said_by} and {}: one table of the plan, holding the columns of both (a column both name, as the first says it)",
                                    text_of(&table["logical"]),
                                    label(action)
                                ));
                            }
                        }
                    }
                }
                for choice in list_at(&said, "choiceList") {
                    let key = (param.clone(), text_of(&choice["name"]));
                    if !choice_by.iter().any(|(one, _)| *one == key) {
                        choice_by.push((key, choice.clone()));
                    }
                }
            }
        }
        let Some((data, resolver)) = self.plan.as_mut() else { return };
        let mut note_list: Vec<String> = Vec::new();
        for ((param, logical), definition, _) in merged {
            if let Some(found) = resolver.base.tables.find(&param, &logical).cloned() {
                self.table_id.push(((param.clone(), logical.clone()), text_of(&found["id"])));
                self.table_reused.push(logical.clone());
                let have: Vec<String> = list_at(&version_latest(&found)["definition"], "columnList").iter().map(|one| text_of(&one["logical"])).collect();
                let lacking = list_at(&definition, "columnList").iter().filter(|one| !have.contains(&text_of(&one["logical"]))).count();
                let more = if lacking > 0 { format!(" ({lacking} column{} the pack names and it lacks: said by what the plan depends on)", if lacking == 1 { "" } else { "s" }) } else { String::new() };
                note_list.push(format!("the plan holds {logical} in {param} already: reused as it is{more}"));
                continue;
            }
            let given = self.table_id_given.iter().find(|((p, l), _)| *p == param && *l == logical).map(|(_, id)| id.clone()).unwrap_or_default();
            let made = table_new(&param, &definition, Some(&self.from_said), "", &given).and_then(|table| table_put(data, &mut resolver.base, table, "", ""));
            match made {
                Ok(table) => self.table_id.push(((param.clone(), logical.clone()), text_of(&table["id"]))),
                Err(error) => note_list.push(format!("the table {logical} ({param}) was not taken: {}", error.message)),
            }
        }
        for ((param, _), choice) in choice_by {
            choice_put(data, &mut resolver.base, &param, &choice, &self.from_said);
        }
        for text in note_list {
            self.note(text);
        }
    }

    /// the key a mapping of the pack takes in the plan, and whether a mapping holding the same is there under it already
    fn map_key(data: &Value, mapping: &Value, body: &Value) -> (String, bool) {
        let lower = text_or_empty(mapping.get("name")).to_lowercase();
        let mut slug = String::new();
        let mut is_run = false;
        for one in lower.chars() {
            if one.is_ascii_lowercase() || one.is_ascii_digit() {
                slug.push(one);
                is_run = false;
            } else if !is_run {
                slug.push('-');
                is_run = true;
            }
        }
        let slug: String = slug.trim_matches('-').chars().take(48).collect();
        let is_slug = !slug.is_empty() && slug.chars().next().is_some_and(|one| one.is_ascii_lowercase() || one.is_ascii_digit()) && slug.chars().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit() || one == '-');
        let base = if is_slug { slug } else { text_of(&mapping["id"]) };
        let by: Vec<Value> = list_at(data, "choiceMapList").to_vec();
        let (mut key, mut count) = (base.clone(), 2);
        while let Some(there) = by.iter().find(|one| text_at(one, "key") == key) {
            if ["source", "target", "optionList", "onMissing"].iter().all(|part| there.get(*part) == body.get(*part)) {
                return (key, true);
            }
            key = format!("{base}-{count}");
            count += 1;
        }
        (key, false)
    }

    /// a mapping of the pack made a mapping of the plan (once): its key there, None when the pack lacks it
    fn map_take(&mut self, map_id: &str) -> Option<String> {
        if let Some((_, key)) = self.map_key_by_id.iter().find(|(id, _)| id == map_id) {
            return key.clone();
        }
        let mapping = (self.find)(KIND_CHOICE_MAP, map_id);
        let mut key = None;
        if let (Some(mapping), true) = (mapping, self.plan.is_some()) {
            let param_by_side = self.param_by_side.clone();
            let from_said = self.from_said.clone();
            let (data, resolver) = self.plan.as_mut().expect("a plan");
            let made = (|| -> Result<String> {
                let mut side_said = Map::new();
                for side in SIDE_LIST {
                    let param = param_by_side.iter().find(|(one, _)| one == side).map(|(_, param)| param.clone()).unwrap_or_else(|| side.to_string());
                    // a mapping naming no option set of a side is given one of its own, of the values it maps
                    let name = mapping.get(side).and_then(|one| one.get("choice")).filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| format!("{}_{side}", text_of(&mapping["id"])));
                    if !resolver.base.choice_by(&param).contains_key(&name) {
                        choice_put(data, &mut resolver.base, &param, &choice_of_side(&mapping, side, &name), &from_said);
                    }
                    side_said.insert(side.into(), json!({ "param": param, "choice": name }));
                }
                let option_list: Vec<Value> = list_at(&mapping, "optionList").iter().map(|pair| json!({ "source": pair.get("source").cloned().unwrap_or(Value::Null), "target": pair.get("target").cloned().unwrap_or(Value::Null) })).collect();
                let on_missing = mapping.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail"));
                let body = json!({ "name": label(&mapping), "source": side_said["source"], "target": side_said["target"], "optionList": option_list, "onMissing": on_missing });
                let compared = json!({
                    "source": { "choice": side_said["source"]["choice"], "param": side_said["source"]["param"] }, "target": { "choice": side_said["target"]["choice"], "param": side_said["target"]["param"] },
                    "optionList": body["optionList"], "onMissing": body["onMissing"],
                });
                let (key, is_there) = Self::map_key(data, &mapping, &compared);
                if !is_there {
                    let made = dmt_check_tool::tables::choice_put(data, resolver, &body, &key)?;
                    resolver.choice_map_by_key.insert(key.clone(), Value::Object(made.as_object().into_iter().flatten().filter(|(part, _)| *part != "key").map(|(part, value)| (part.clone(), value.clone())).collect()));
                }
                Ok(key)
            })();
            match made {
                Ok(made) => key = Some(made),
                Err(error) => self.note(format!("the option set mapping {} was not taken: {}", label(&mapping), error.message)),
            }
        }
        self.map_key_by_id.push((map_id.to_string(), key.clone()));
        key
    }

    /// a rule of the format as an action of the tool writes one; what it lacks before it can be compared kept as not
    /// compared, with why, and said
    fn rule_of(&mut self, rule: &Value, action_label: &str) -> Value {
        let mut out = rule.clone();
        let column = [rule.get("source"), rule.get("target")].into_iter().flatten().find(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
        let compare = rule.get("compare").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| "same".into());
        let ignored = |this: &mut Self, reason: String, said: String| -> Value {
            this.note(format!("{action_label}: the rule of {column} {said}"));
            let mut kept = Map::new();
            for key in ["source", "target", "note"] {
                if truthy(rule.get(key)) {
                    kept.insert(key.into(), rule[key].clone());
                }
            }
            kept.insert("compare".into(), json!("ignore"));
            kept.insert("reason".into(), json!(reason));
            Value::Object(kept)
        };
        if compare != "ignore" && !truthy(rule.get("target")) {
            return ignored(self, REASON_TARGET_NONE.into(), "names no column of the target: kept as not compared".into());
        }
        let lookup = rule.get("lookup").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        if compare == "lookup" && text_at(&lookup, "by") == "record" && match_is_open(lookup.get("match")) {
            return ignored(self, REASON_RECORD_OPEN.into(), "compares the records its lookup refers to without naming their columns: kept as not compared".into());
        }
        let choice = rule.get("choice").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
        if compare == "choice" && text_at(&choice, "by") == "map" {
            let said = choice.get("map").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
            if truthy(said.get("ref")) {
                let reference = text_of(&said["ref"]);
                let Some(key) = self.map_take(&reference) else {
                    let name = said.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or(reference);
                    return ignored(
                        self,
                        format!("not compared: the option set mapping {name} it went through was not in the pack"),
                        format!("goes through the option set mapping {name}, which the pack does not hold: kept as not compared"),
                    );
                };
                out["choice"] = json!({ "by": "map", "map": { "from": "plan", "key": key } });
            } else {
                out["choice"] = json!({ "by": "map", "map": { "from": "inline", "optionList": list_at(&said, "optionList"), "onMissing": said.get("onMissing").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("fail")) } });
            }
        }
        out
    }

    /// an action of the format as the tool writes one, its sides tables of the plan; None (said) when a side has no
    /// table of the plan to read
    fn action_of(&mut self, resource: &Value) -> Option<Value> {
        let action_label = label(resource);
        let kind = resource.get("check").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(CHECK_ROW_COMPARE));
        let mut out = json!({ "kind": kind, "name": resource.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")) });
        for side in SIDE_LIST {
            let table = resource.get(side).and_then(|one| one.get("table")).filter(|one| truthy(Some(one)));
            let table_id = table.and_then(|table| self.table_id_of(&self.param_of(side), &text_of(&table["logical"])));
            let Some(table_id) = table_id else {
                self.note(format!("the action {action_label} was left out: its {side} table {}", if table.is_some() { "was not taken into the plan" } else { "is not chosen" }));
                return None;
            };
            out[side] = json!({ "table": table_id });
        }
        for key in ["filter", "targetFilter", "rowSet", "batchSize"] {
            let said = resource.get(key);
            if !matches!(said, None | Some(Value::Null)) && said != Some(&json!({})) && said != Some(&json!("")) {
                out[key] = said.cloned().unwrap_or(Value::Null);
            }
        }
        if out["kind"] == CHECK_ROW_COMPARE {
            let mut identify = json!({ "from": "inline" });
            for (key, value) in resource.get("identify").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({ "by": "guid" })).as_object().into_iter().flatten() {
                identify[key.as_str()] = value.clone();
            }
            out["identify"] = identify;
            let rule_list: Vec<Value> = list_at(resource, "columnList").to_vec().iter().map(|rule| self.rule_of(rule, &action_label)).collect();
            out["column"] = json!({ "from": "inline", "columnList": rule_list });
        }
        if truthy(resource.get("isDisabled")) {
            out["isDisabled"] = json!(true);
        }
        // what the input says of an action beside its name: the tool keeps one note
        let note = [resource.get("description"), resource.get("note")].into_iter().flatten().filter(|one| truthy(Some(one))).map(text_of).collect::<Vec<_>>().join("\n");
        if !note.is_empty() {
            out["note"] = json!(note);
        }
        Some(out)
    }

    /// the actions written into the plan, in the order given; one the tool refuses is said and the rest go on
    fn actions_write(&mut self, action_list: &[Value]) {
        self.tables_take(action_list);
        for resource in action_list {
            let Some(action) = self.action_of(resource) else { continue };
            let is_id_kept = self.is_id_kept;
            let Some((data, resolver)) = self.plan.as_mut() else { continue };
            let taken: Vec<String> = list_at(data, "actionList").iter().map(|one| text_of(one.get("id").unwrap_or(&Value::Null))).collect();
            let own = resource.get("id").filter(|one| truthy(Some(one))).map(text_of);
            let aid = match own.filter(|one| is_id_kept && !taken.contains(one)) {
                Some(own) => own,
                None => id_new(),
            };
            let written = dmt_check_tool::action::action_check(&action).and_then(|checked| dmt_check_tool::action::action_write(data, resolver, &aid, &checked, false));
            match written {
                Ok(_) => self.added.push(aid),
                Err(error) => self.note(format!("the action {} was left out: {}", label(resource), error.message)),
            }
        }
    }
}

fn text_or_empty(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// **One action of the format as the action the Migration check runs, for no plan** (a table comparison run as a
/// function): its rules, its key, its conditions translated as those of a pack are, here and nowhere else.
/// table_id: { (side, logical name): the id of the table the caller made for it }. A rule going through a mapping
/// kept as a resource is kept as not compared. What was left out or decided is added to note_list; None: the action
/// has no table
pub fn action_translate(action: &Value, table_id: Vec<((String, String), String)>, note_list: &mut Vec<String>) -> Option<Value> {
    let mut translation = Translation {
        plan: None,
        find: Box::new(|_: &str, _: &str| None),
        param_by_side: SIDE_LIST.iter().map(|side| (side.to_string(), side.to_string())).collect(),
        note_list,
        from_said: Value::Null,
        table_id,
        table_reused: Vec::new(),
        map_key_by_id: Vec::new(),
        added: Vec::new(),
        table_id_given: Vec::new(),
        is_id_kept: false,
    };
    translation.action_of(action)
}

/// the options of a plan of the format as the tool takes them: one beyond what the tool allows brought to its bound, said
fn option_of(option: Option<&Value>, note_list: &mut Vec<String>, plan_label: &str) -> Value {
    let mut out = Map::new();
    for (key, value) in option.and_then(Value::as_object).into_iter().flatten() {
        let limit = OPTION_LIMIT.iter().find(|(name, ..)| name == key);
        let number = value.as_i64().filter(|_| value.is_i64() || value.is_u64());
        let (Some((_, low, high)), Some(number)) = (limit, number) else {
            note_list.push(format!("{plan_label}: the option {key} is not one the Migration check has: left out"));
            continue;
        };
        let kept = number.clamp(*low, *high);
        if kept != number {
            note_list.push(format!("{plan_label}: the option {key} ({number}) is beyond what the Migration check takes: {kept}"));
        }
        out.insert(key.clone(), json!(kept));
    }
    Value::Object(out)
}

/// the two database parameters of a plan made of a plan of the pack, bound to nothing; its description and note
fn plan_said(store: &Store, body: &Value, file_name: &str) -> Result<(Vec<Value>, String, String)> {
    let side_name: Vec<(String, String)> = SIDE_LIST.iter().map(|side| (side.to_string(), body.get(*side).map(|one| text_or_empty(one.get("name"))).unwrap_or_default())).collect();
    let mut param_list: Vec<Value> = Vec::new();
    for (side, name) in &side_name {
        let mut param = json!({ "id": side, "type": "database", "database": null });
        if !name.is_empty() {
            param["label"] = json!(name);
        }
        let taken: Vec<String> = param_list.iter().map(|one| text_of(&one["id"])).collect();
        param_list.push(param_check(store, &param, &taken, "")?);
    }
    // what the input called its two sides: said, since nothing here is bound to a database yet
    let side_text = side_name
        .iter()
        .filter(|(_, name)| !name.is_empty())
        .map(|(side, name)| {
            let note = body.get(side.as_str()).map(|one| text_or_empty(one.get("note"))).unwrap_or_default();
            format!("{side}: {name}{}", if note.is_empty() { String::new() } else { format!(" ({note})") })
        })
        .collect::<Vec<_>>()
        .join(" · ");
    let as_said = if side_text.is_empty() { String::new() } else { format!("As the input names its databases: {side_text}") };
    let description = [text_or_empty(body.get("description")), as_said].into_iter().filter(|one| !one.is_empty()).collect::<Vec<_>>().join("\n");
    let imported = format!("Imported from {} (Migration check input).", if file_name.is_empty() { "a pack" } else { file_name });
    let note = [text_or_empty(body.get("note")), imported].into_iter().filter(|one| !one.is_empty()).collect::<Vec<_>>().join("\n");
    Ok((param_list, description, note))
}

fn from_file(file_name: &str, pack: &PackRead) -> String {
    if !file_name.is_empty() {
        return file_name.to_string();
    }
    Some(text_or_empty(pack.value.get("fileName"))).filter(|one| !one.is_empty()).unwrap_or_else(|| "a pack".into())
}

/// what a plan made of a pack is, once written
fn made_said(store: &Store, pid: &str, scope_count: usize, version_count: bool) -> Result<Value> {
    let made = plan_open(store, pid, "")?;
    let mut out = json!({
        "id": pid, "name": made.data.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!(pid)), "path": plan_path(pid),
        "actionCount": list_at(&made.data, "actionList").len(), "tableCount": list_at(&made.data, "tableList").len(),
        "choiceMapCount": list_at(&made.data, "choiceMapList").len(), "scopeCount": scope_count,
    });
    if version_count {
        out["versionCount"] = json!(store.workspace.version_count(pid));
    }
    Ok(out)
}

/// the scopes a plan of the pack names made scopes of the new plan's own, named by its parameters; saved into the
/// version just made. A scope the pack lacks: said, nothing narrowed. Answers how many were made
fn scopes_make(store: &mut Store, pid: &str, pack: &PackRead, resource: &Value, file_name: &str, note_list: &mut Vec<String>, made_by_id: &mut Vec<(String, String)>) -> Result<usize> {
    let find = pack_find(pack);
    let plan_label = label(resource);
    let mut patch_by_side: Vec<(String, Map<String, Value>)> = Vec::new();
    for (side, said) in resource.get("scope").and_then(Value::as_object).into_iter().flatten() {
        for (scope_type, reference) in said.as_object().into_iter().flatten() {
            let scope_id = text_of(&reference["id"]);
            let Some(scope) = find(KIND_SCOPE, &scope_id) else {
                let name = reference.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or(scope_id);
                note_list.push(format!("{plan_label}: the scope {name} of the {side} is not in the pack: it narrows nothing"));
                continue;
            };
            if text_at(&scope, "type") != scope_type {
                note_list.push(format!("{plan_label}: the scope {} is not a scope of {}: it narrows nothing", label(&scope), if scope_type == "table" { "tables" } else { "option sets" }));
                continue;
            }
            if !made_by_id.iter().any(|(id, _)| *id == scope_id) {
                let extra = [("groupList", json!(list_at(&scope, "groupList"))), ("from", json!({ "file": if file_name.is_empty() { "a pack" } else { file_name }, "time": time_now() }))];
                match dmt_core::scope::scope_create(store, pid, Some(&json!(scope_type)), &label(&scope), scope.get("itemList"), &text_or_empty(scope.get("description")), &extra) {
                    Ok(made) => made_by_id.push((scope_id.clone(), text_of(&made["id"]))),
                    Err(error) if dmt_core::project::is_pass(&error) => return Err(error),
                    Err(error) => {
                        note_list.push(format!("{plan_label}: the scope {} was not taken: {}", label(&scope), error.message));
                        continue;
                    }
                }
            }
            let made_id = made_by_id.iter().find(|(id, _)| *id == scope_id).map(|(_, made)| made.clone()).unwrap_or_default();
            let key = if scope_type == "table" { "tableScope" } else { "choiceScope" };
            let at = match patch_by_side.iter().position(|(one, _)| one == side) {
                Some(at) => at,
                None => {
                    patch_by_side.push((side.clone(), Map::new()));
                    patch_by_side.len() - 1
                }
            };
            patch_by_side[at].1.insert(key.into(), json!({ "holder": pid, "scope": made_id }));
        }
    }
    if patch_by_side.is_empty() {
        return Ok(0);
    }
    for (side, patch) in patch_by_side {
        let plan = plan_open(store, pid, "")?;
        let mut param = list_at(&plan.data, "paramList").iter().find(|one| text_at(one, "id") == side).cloned().unwrap_or_else(|| json!({}));
        for (key, value) in patch {
            param[key.as_str()] = value;
        }
        dmt_check_tool::plan::plan_param_set(store, pid, &param)?;
    }
    // the parameters naming them go into the version just made: nothing is left as changes not saved
    dmt_check_tool::plan::plan_save(store, pid, false, "imported")?;
    Ok(made_by_id.len())
}

/// a new plan's data written as its first version (or as the next version of it)
fn plan_put(store: &mut Store, pid: &str, data: &Value, partition: &str, note: &str) -> Result<()> {
    let name = text_or_empty(data.get("name"));
    let path_list = vec![plan_path(pid)];
    let put = Put { folder: Some(partition), lang: "json", name: Some(&name), path_list: Some(&path_list), note, mode: PutMode::Version, is_note_exact: false, text: None };
    let Store { project, workspace } = store;
    workspace.put(project, KIND_PLAN, pid, &document_of(data), &put)?;
    Ok(())
}

fn partition_of(store: &Store, param_list: &[Value], plan_label: &str) -> Result<String> {
    let reference_list = dmt_core::isolation::references_of(KIND_PLAN, &json!({ "paramList": param_list }))?;
    dmt_core::isolation::folder_for(&store.workspace, &reference_list, &format!("the check plan {plan_label}"))
}

/// a plan of the pack written as a plan of the Migration check: (its data, the actions added)
fn plan_translate(store: &Store, pack: &PackRead, data: &mut Value, action_list: &[Value], file_name: &str, note_list: &mut Vec<String>, table_id_given: Vec<((String, String), String)>, is_id_kept: bool) -> Result<Vec<((String, String), String)>> {
    let from_said = json!({ "kind": "file", "file": from_file(file_name, pack), "time": time_now() });
    actions_translate(store, Box::new(pack_find(pack)), from_said, data, action_list, note_list, table_id_given, is_id_kept)
}

/// actions of the format written into a plan of the Migration check (its data): the tables they describe, the
/// option set mappings their rules go through, the actions. find: a resource kept beside them (a mapping), by its
/// kind and id; from_said: where the tables say they were copied from
#[allow(clippy::too_many_arguments)]
fn actions_translate<'b>(store: &Store, find: Box<dyn Fn(&str, &str) -> Option<Value> + 'b>, from_said: Value, data: &mut Value, action_list: &[Value], note_list: &'b mut Vec<String>, table_id_given: Vec<((String, String), String)>, is_id_kept: bool) -> Result<Vec<((String, String), String)>> {
    let resolver = dmt_check_tool::action::resolver_of(store, data)?;
    let mut working = data.clone();
    let table_id = {
        let mut translation = Translation {
            plan: Some((&mut working, resolver)),
            find,
            param_by_side: SIDE_LIST.iter().map(|side| (side.to_string(), side.to_string())).collect(),
            note_list,
            from_said,
            table_id: Vec::new(),
            table_reused: Vec::new(),
            map_key_by_id: Vec::new(),
            added: Vec::new(),
            table_id_given,
            is_id_kept,
        };
        translation.actions_write(action_list);
        translation.table_id
    };
    *data = working;
    Ok(table_id)
}

/// **A plan of the format as the document of a migration check plan, nothing written** (`dmt.check-plan/3`): what
/// whoever reads a plan file shows of it as the Migration check shows a plan of its own (the Migration check
/// execution tool: its plan read). body: the plan as the format says it (its name, description and note, its two
/// sides, its options, its actions whole); find: a resource kept beside it (an option set mapping), by its kind and
/// id; from_said: where its tables say they were copied from. Its two sides are the database parameters source and
/// target, bound to nothing and called as the plan calls them; an action keeps the id it has in the format. What is
/// left out or decided on the way is added to note_list
pub fn plan_document_of(store: &Store, body: &Value, find: &dyn Fn(&str, &str) -> Option<Value>, from_said: Value, note_list: &mut Vec<String>) -> Result<Value> {
    let plan_label = Some(text_or_empty(body.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| text_or_empty(body.get("id")));
    let (param_list, _, _) = plan_said(store, body, "")?;
    let mut data = document_of(&json!({
        "name": plan_label, "description": text_or_empty(body.get("description")), "note": text_or_empty(body.get("note")), "paramList": param_list,
        "option": option_of(body.get("option"), note_list, &plan_label), "timeCreated": body.get("timeCreated").cloned().unwrap_or(Value::Null),
    }));
    actions_translate(store, Box::new(|kind: &str, rid: &str| find(kind, rid)), from_said, &mut data, list_at(body, "actionList"), note_list, Vec::new(), true)?;
    Ok(data)
}

fn plan_make(store: &mut Store, pack: &PackRead, resource: &Value, file_name: &str, note_list: &mut Vec<String>) -> Result<Value> {
    let find = pack_find(pack);
    let plan_label = label(resource);
    let (param_list, description, note) = plan_said(store, resource, file_name)?;
    let pid = id_new();
    let partition = partition_of(store, &param_list, &plan_label)?;
    let mut data = document_of(&json!({ "name": plan_label, "description": description, "note": note, "paramList": param_list, "option": option_of(resource.get("option"), note_list, &plan_label), "timeCreated": time_now() }));
    let mut action_list = Vec::new();
    for reference in list_at(resource, "actionList") {
        match find(KIND_ACTION, &text_of(&reference["id"])) {
            Some(action) => action_list.push(action),
            None => note_list.push(format!("{plan_label}: the action {} is not in the pack: left out", reference.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| text_of(&reference["id"])))),
        }
    }
    plan_translate(store, pack, &mut data, &action_list, file_name, note_list, Vec::new(), false)?;
    plan_put(store, &pid, &data, &partition, &format!("imported from {}", if file_name.is_empty() { "a pack" } else { file_name }))?;
    let mut made_by_id = Vec::new();
    let scope_count = scopes_make(store, &pid, pack, resource, file_name, note_list, &mut made_by_id)?;
    made_said(store, &pid, scope_count, false)
}

/// A versioned plan of the pack made a migration check plan in as many versions: each the translation of one of its
/// own, in their order, with its alias and its note. A table keeps its id from version to version, an action the id
/// it has in the input, a scope is made once
fn versioned_plan_make(store: &mut Store, pack: &PackRead, resource: &Value, file_name: &str, note_list: &mut Vec<String>) -> Result<Value> {
    let plan_label = label(resource);
    let pid = id_new();
    let mut table_id_kept: Vec<((String, String), String)> = Vec::new();
    let mut scope_made: Vec<(String, String)> = Vec::new();
    let mut partition = String::new();
    for (index, version) in list_at(resource, "versionList").to_vec().iter().enumerate() {
        let number = index + 1;
        let body = version.get("plan").cloned().unwrap_or_else(|| json!({}));
        let mut flat = body.clone();
        flat["kind"] = json!(INPUT_KIND_PLAN);
        flat["id"] = resource["id"].clone();
        flat["name"] = json!(Some(text_or_empty(body.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| plan_label.clone()));
        let (param_list, description, note) = plan_said(store, &body, file_name)?;
        if partition.is_empty() {
            partition = partition_of(store, &param_list, &plan_label)?;
        }
        let mut data = document_of(&json!({ "name": flat["name"], "description": description, "note": note, "paramList": param_list, "option": option_of(body.get("option"), note_list, &plan_label), "timeCreated": time_now() }));
        let table_id = plan_translate(store, pack, &mut data, list_at(&body, "actionList"), file_name, note_list, table_id_kept.clone(), true)?;
        for (key, id) in table_id {
            match table_id_kept.iter_mut().find(|(one, _)| *one == key) {
                Some(found) => found.1 = id,
                None => table_id_kept.push((key, id)),
            }
        }
        let said_note = Some(text_or_empty(version.get("note"))).filter(|one| !one.is_empty()).unwrap_or_else(|| if number == 1 { format!("imported from {}", if file_name.is_empty() { "a pack" } else { file_name }) } else { String::new() });
        let said_note = if said_note.is_empty() { format!("version {number} of the input") } else { said_note };
        plan_put(store, &pid, &data, &partition, &said_note)?;
        scopes_make(store, &pid, pack, &flat, file_name, note_list, &mut scope_made)?;
        if let Some(alias) = version.get("alias").filter(|one| truthy(Some(one))).map(text_of) {
            let head = store.workspace.version_head(&pid).unwrap_or_default();
            if let Err(error) = store.workspace.version_alias_set(&pid, &head, Some(&alias)) {
                if dmt_core::project::is_pass(&error) {
                    return Err(error);
                }
                note_list.push(format!("{plan_label}: the alias {alias} of version {number} was not given: {}", error.message));
            }
        }
    }
    let scope_count = scope_made.len();
    made_said(store, &pid, scope_count, true)
}

/// which database parameter of the plan each side of the actions is assumed to be in: as said, else source and
/// target when it has them, else its first two
fn param_by_side(plan_name: &str, param_list: &[Value], said: Option<&Value>) -> Result<Vec<(String, String)>> {
    let database_list: Vec<String> = param_list.iter().filter(|one| text_at(one, "type") == "database").map(|one| text_of(&one["id"])).collect();
    let said = said.filter(|one| one.is_object()).cloned().unwrap_or_else(|| json!({}));
    let mut out = Vec::new();
    for (index, side) in SIDE_LIST.iter().enumerate() {
        let named = text_or_empty(said.get(*side));
        if !named.is_empty() {
            if !database_list.contains(&named) {
                return Err(invalid(format!("{plan_name} has no database parameter {named} for the {side} tables: it has {}", if database_list.is_empty() { "none".to_string() } else { database_list.join(", ") })));
            }
            out.push((side.to_string(), named));
        } else if database_list.contains(&side.to_string()) && SIDE_LIST.iter().all(|one| database_list.contains(&one.to_string())) {
            out.push((side.to_string(), side.to_string()));
        } else if database_list.len() >= SIDE_LIST.len() {
            out.push((side.to_string(), database_list[index].clone()));
        } else {
            return Err(invalid(format!(
                "{plan_name} has {} database parameter{}: the actions of a pack read a source and a target, so it needs two (or say which parameter each side is: paramBySide)",
                database_list.len(),
                if database_list.len() == 1 { "" } else { "s" }
            )));
        }
    }
    Ok(out)
}

fn into_add(store: &mut Store, pack: &PackRead, into: &str, picked: Option<&[(String, String)]>, said_by_side: Option<&Value>, file_name: &str, note_list: &mut Vec<String>) -> Result<Value> {
    let mut plan = plan_open(store, into, "")?;
    let plan_name = Some(text_or_empty(plan.data.get("name"))).filter(|one| !one.is_empty()).unwrap_or_else(|| into.to_string());
    let sides = param_by_side(&plan_name, list_at(&plan.data, "paramList"), said_by_side)?;
    let find = pack_find(pack);
    // the actions picked, a plan picked standing for its actions in its order; none picked: every action of the pack
    let mut action_list: Vec<Value> = Vec::new();
    let mut seen: Vec<String> = Vec::new();
    let mut take = |action: Option<Value>, action_list: &mut Vec<Value>| {
        if let Some(action) = action {
            let id = text_of(&action["id"]);
            if !seen.contains(&id) {
                seen.push(id);
                action_list.push(action);
            }
        }
    };
    for one in pack.value["resourceList"].as_array().into_iter().flatten() {
        let key = (text_of(&one["kind"]), text_of(&one["id"]));
        if picked.is_some_and(|picked| !picked.contains(&key)) {
            continue;
        }
        if one["kind"] == KIND_VERSIONED_PLAN && picked.is_some() {
            // the actions its latest version holds
            for action in list_at(&version_plan_of(one, None), "actionList") {
                let mut action = action.clone();
                action["kind"] = json!(KIND_ACTION);
                take(Some(action), &mut action_list);
            }
        } else if one["kind"] == INPUT_KIND_PLAN && picked.is_some() {
            for reference in list_at(one, "actionList") {
                let found = find(KIND_ACTION, &text_of(&reference["id"]));
                if found.is_none() {
                    note_list.push(format!("{}: the action {} is not in the pack: left out", label(one), reference.get("name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| text_of(&reference["id"]))));
                }
                take(found, &mut action_list);
            }
        } else if one["kind"] == KIND_ACTION {
            take(Some(one.clone()), &mut action_list);
        }
    }
    if action_list.is_empty() {
        return Err(invalid("the pack holds no action to add: choose actions of it, or make plans of it instead"));
    }
    let (added, table_reused) = {
        let resolver = dmt_check_tool::action::resolver_of(store, &plan.data)?;
        let mut working = plan.data.clone();
        let mut translation = Translation {
            plan: Some((&mut working, resolver)),
            find: Box::new(pack_find(pack)),
            param_by_side: sides.clone(),
            note_list,
            from_said: json!({ "kind": "file", "file": from_file(file_name, pack), "time": time_now() }),
            table_id: Vec::new(),
            table_reused: Vec::new(),
            map_key_by_id: Vec::new(),
            added: Vec::new(),
            table_id_given: Vec::new(),
            is_id_kept: false,
        };
        translation.actions_write(&action_list);
        let said = (translation.added.clone(), translation.table_reused.clone());
        drop(translation);
        plan.data = working;
        said
    };
    plan.write(store, &format!("actions imported from {}", if file_name.is_empty() { "a pack" } else { file_name }))?;
    let side_map: Map<String, Value> = sides.into_iter().map(|(side, param)| (side, json!(param))).collect();
    Ok(json!({ "id": into, "name": plan_name, "path": plan_path(into), "addedList": added, "tableReusedList": table_reused, "paramBySide": side_map }))
}

/// The resources of a pack made resources of the Migration check: { planList, into?, carriedList, noteList }
#[allow(clippy::too_many_arguments)]
pub fn input_import(store: &mut Store, data: &[u8], file_name: &str, mode: &str, into: &str, pick_list: Option<&Value>, said_by_side: Option<&Value>, carried_list: Option<&Value>) -> Result<Value> {
    if !MODE_LIST.contains(&mode) {
        return Err(invalid(format!("a pack is imported as one of {}: new plans of its plans, its actions into a plan there is, or the base resources it carries alone", MODE_LIST.join(", "))));
    }
    let pack = pack_read(data, file_name)?;
    let picked: Option<Vec<(String, String)>> = match pick_list.filter(|one| !one.is_null()) {
        None => None,
        Some(Value::Array(list)) if list.iter().all(|one| one.is_object() && truthy(one.get("kind")) && truthy(one.get("id"))) => {
            Some(list.iter().map(|one| (text_of(&one["kind"]), text_of(&one["id"]))).collect())
        }
        Some(_) => return Err(invalid("what is picked of a pack is a list of { kind, id }")),
    };
    let carried_said: Vec<String> = carried_list.and_then(Value::as_array).into_iter().flatten().map(py_str).collect();
    let mut note_list: Vec<String> = pack.value["refusedList"].as_array().into_iter().flatten().map(|one| format!("{} was not read: {}", text_of(&one["file"]), text_of(&one["why"]))).collect();
    note_list.extend(pack.value["noteList"].as_array().into_iter().flatten().map(text_of));
    if mode == MODE_BASE && carried_said.is_empty() {
        return Err(invalid("nothing of the pack was chosen"));
    }
    if mode == MODE_INTO && into.is_empty() {
        return Err(invalid("the actions of a pack are added to a migration check plan: name it (into)"));
    }
    let plan_list: Vec<Value> = pack.value["resourceList"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|one| PLAN_KIND_SET.contains(&text_at(one, "kind")) && picked.as_ref().is_none_or(|picked| picked.contains(&(text_of(&one["kind"]), text_of(&one["id"])))))
        .cloned()
        .collect();
    if mode == MODE_PLAN && plan_list.is_empty() {
        return Err(invalid("the pack holds no plan to make a migration check plan of: add its actions to a plan there is instead (mode: into)"));
    }
    if mode == MODE_INTO && store.workspace.has(into) {
        // a plan python keeps (opened as External) is python's: passed on before anything is taken in
        dmt_check_tool::plan::here_check(store, into, &json!({}))?;
    }
    let carried = carried_import(store, &pack, &carried_said, &mut note_list)?;
    if mode == MODE_BASE {
        return Ok(json!({ "planList": [], "carriedList": carried, "noteList": note_list }));
    }
    if mode == MODE_INTO {
        let into_said = into_add(store, &pack, into, picked.as_deref(), said_by_side, file_name, &mut note_list)?;
        return Ok(json!({ "planList": [], "into": into_said, "carriedList": carried, "noteList": note_list }));
    }
    let mut made_list = Vec::new();
    for one in &plan_list {
        made_list.push(if one["kind"] == KIND_VERSIONED_PLAN { versioned_plan_make(store, &pack, one, file_name, &mut note_list)? } else { plan_make(store, &pack, one, file_name, &mut note_list)? });
    }
    Ok(json!({ "planList": made_list, "carriedList": carried, "noteList": note_list }))
}

/// (bytes, file name) of a pack named by its path, or given as its bytes
fn pack_source_read(param: &Value) -> Result<(Vec<u8>, String)> {
    use base64::Engine;
    if let Some(path) = param_of(param, "path").filter(|one| truthy(Some(one))) {
        let real = dmt_core::fileio::path_real(&text_of(path));
        if !real.is_file() {
            return Err(not_found(format!("no file {}", real.display())));
        }
        let data = std::fs::read(&real).map_err(|error| dmt_core::fileio::disk_error(&real, error))?;
        return Ok((data, real.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default()));
    }
    let Some(content) = param_of(param, "content").filter(|one| !one.is_null()) else { return Err(invalid("a pack is named by its path, or given as its content (base64)")) };
    let data = base64::engine::general_purpose::STANDARD.decode(text_of(content).as_bytes()).map_err(|_| invalid("the content of a pack is given as base64"))?;
    Ok((data, param_of(param, "name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()))
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 2] = [
        ApiEntry {
            name: "check/input/inspect",
            description: "what a pack of Migration check input holds, nothing written: its resources with their problems counted, what its format refused, what it names and lacks, its plans, the actions no plan of it names, and the base resources it carries (a connection, a pool, a database: entryList, each with what it is to this workspace)",
            is_project: true,
            param_list: const { &[may("path"), may("content"), may("name")] },
            is_open: false,
            call: api_inspect,
        },
        ApiEntry {
            name: "check/input/import",
            description: "a pack of Migration check input made resources of the Migration check: mode plan, a new migration check plan per plan of the pack (its two databases bound to nothing yet); mode into, its actions added to the plan named (into), with the option set mappings they go through; mode base, the base resources it carries alone. pickList: only these of the pack ([{ kind, id }]: plans, or actions); paramBySide: the database parameter of the plan each side of the actions is assumed to be in. carriedList: the base resources of the pack taken into this workspace first (their ids as entries, [resource:{kind}:{key}]: a connection, a pool, a database with what was read of it), each a copy as Import of its file makes one",
            is_project: true,
            param_list: const { &[may("path"), may("content"), may("name"), may("mode"), may("into"), may("pickList"), may("paramBySide"), may("carriedList")] },
            is_open: false,
            call: api_import,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn api_inspect(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (data, file_name) = pack_source_read(param)?;
    input_inspect(&store_of(ctx)?, &data, &file_name)
}

fn api_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (data, file_name) = pack_source_read(param)?;
    let mode = param_of(param, "mode").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_else(|| MODE_PLAN.into());
    input_import(&mut store_of(ctx)?, &data, &file_name, &mode, &text_param(param, "into")?, param_of(param, "pickList"), param_of(param, "paramBySide"), param_of(param, "carriedList"))
}
