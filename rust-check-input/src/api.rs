//! The apis of Migration check input answered in Rust (`dmt/api/api_check_input.py`, doc/chk_impl_input.md#the-apis),
//! named and described as python names them. Not registered here, so python answers them still: the graph
//! (the core's graph of the base resources, the plugins), the tree of entries (base resources, the plugins),
//! the Excel workbooks.

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{text_of, truthy};
use dmt_check::format::{
    CHECK_LIST, CHOICE_BY_LIST, COLUMN_TYPE_LIST, COMPARE_LIST, FILTER_OP_LIST, FORMAT, IDENTIFY_BY_LIST, KIND_ACTION, KIND_CHOICE_MAP, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN,
    LOOKUP_BY_LIST, ON_MISSING_LIST, PLAN_OPTION_LIMIT, SCOPE_TYPE_LIST, kind_check, kind_label_many, kind_label_of, name_shown, reference_list, version_plan_check,
};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::home::input_project;
use crate::pack::{CONFLICT_LIST, pack_build, pack_build_entries, pack_describe, pack_file_name, pack_import, pack_read, pack_select, summary_text, yaml_build, yaml_build_entries};
use crate::problem::{action_problem_list, problem_count_of, problem_list_of};
use crate::store::{FOLDER, InputStore, text_or, without};
use crate::version::{action_new, latest_view, version_compare};

const EXPORT_FOLDER_PACK: [&str; 2] = ["export", "check-input-pack"];

macro_rules! entry {
    ($name:expr, $description:expr, $is_project:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: $is_project, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    dmt_core::hook::rename_add("check-input", rename);
    // the plugins the migration check holds too (plugin.rs HOST_LIST), drawn in its graph by rust-check
    dmt_core::hook::plugin_graph_set(crate::plugin::plugin_graph);
    let list = [
        entry!("check-input/workspace", "the input workspace: the folder Migration check input keeps everything in, apart from every other workspace; made the first time it is asked for", false, [], api_workspace),
        entry!("check-input/format", "the format of the resources of the input tool: its name, its kinds, and the values each of its lists holds", false, [], api_format),
        entry!("check-input/resource/list", "the resources of the input workspace, of one kind or of every kind: each with what it holds in short, its problems counted, what names it", true, [may("kind")], api_resource_list),
        entry!("check-input/resource/get", "one resource as its file says it, with what it lacks (problemList), what names it and what it names (found here or not)", true, [need("kind"), need("id")], api_resource_get),
        entry!("check-input/resource/create", "a resource made at once: an id of its own, a name (given, else one of its own; an action may stay without one), what is given of its kind", true, [need("kind"), may("name"), may("data")], api_resource_create),
        entry!("check-input/resource/update", "keys of a resource replaced (null takes one away); what it becomes is put in the form of the format, and refused whole when the format does not say it. A name changed follows where others name it", true, [need("kind"), need("id"), need("patch")], api_resource_update),
        entry!("check-input/resource/duplicate", "a copy of a resource under an id of its own; what it names stays named", true, [need("kind"), need("id"), may("name")], api_resource_duplicate),
        entry!("check-input/resource/remove", "a resource removed: its file gone. What named it says so from then on; answers what named it", true, [need("kind"), need("id")], api_resource_remove),
        entry!("check-input/resource/move", "a resource put in another place among those of its kind: right before one (before), right after one (after), or last; its rank is written beside the files (and, the first time, those of the resources it passes), nothing of any resource", true, [need("kind"), need("id"), may("before"), may("after")], api_resource_move),
        entry!("check-input/versioned-plan/version/list", "the versions of a versioned plan, the first first: each numbered, its alias, when it was made (time) and last written (timeWritten), its note, whether it is kept as it is (every one but the latest is), how many actions it holds", true, [need("id")], api_version_list),
        entry!("check-input/versioned-plan/version/get", "one version of a versioned plan as it was, read only: its plan (its actions whole), and its text as the format writes it. version: its number (3, v3), its alias or its id; none: the latest", true, [need("id"), may("version")], api_version_get),
        entry!("check-input/versioned-plan/version/save", "Save as a new version: the latest version of a versioned plan kept as it is from now on (never changed again), with a note of what it is and an alias; the next change makes the version after it", true, [need("id"), may("note"), may("alias")], api_version_save),
        entry!("check-input/versioned-plan/version/alias/set", "a version of a versioned plan given a name for people (alias: 1 to 64 characters, one version each), renamed, or its name taken away (empty); it changes nothing of the version", true, [need("id"), need("version"), may("alias")], api_version_alias_set),
        entry!("check-input/versioned-plan/version/compare", "two versions of a versioned plan compared: as lines of their text (git style: hunks of lines kept, taken out, put in), and its actions matched one to one (the same id, else the same two tables, else alike), each pair compared key by key; a difference of spacing alone said apart (isSpacing). after: the latest when not said; before: the version before after. context: lines kept around a change (null: every line)", true, [need("id"), may("before"), may("after"), may("context")], api_version_compare),
        entry!("check-input/versioned-plan/action/get", "an action a versioned plan holds (in its latest version), with what it lacks", true, [need("id"), need("action")], api_plan_action_get),
        entry!("check-input/versioned-plan/action/create", "an action made in a versioned plan, at once, after its others (or after the action named by after): an id of its own in the plan, what is given of it", true, [need("id"), may("data"), may("after")], api_plan_action_create),
        entry!("check-input/versioned-plan/action/update", "keys of an action a versioned plan holds replaced (null takes one away); what it becomes is put in the form of the format, refused whole when the format does not say it; written into the latest version of the plan (a new version when the latest is kept as it is)", true, [need("id"), need("action"), need("patch")], api_plan_action_update),
        entry!("check-input/versioned-plan/action/remove", "an action taken out of a versioned plan (of its latest version: the versions before keep it)", true, [need("id"), need("action")], api_plan_action_remove),
        entry!("check-input/versioned-plan/action/order", "the actions of a versioned plan in the order given (idList: their ids, every one once): the order they run in", true, [need("id"), need("idList")], api_plan_action_order),
        entry!("check-input/versioned-plan/action/take", "check actions written as resources of their own copied into a versioned plan, after its others: each a copy following nothing afterwards (actionList: their ids)", true, [need("id"), need("actionList")], api_plan_action_take),
        entry!("check-input/versioned-plan/action/copy-out", "an action a versioned plan holds copied out as a check action of its own (a resource of the tool, following nothing of the plan)", true, [need("id"), need("action"), may("name")], api_plan_action_copy_out),
        entry!("check-input/pack/select", "what a pack of the resources chosen would hold: those chosen, what they name (with isNamedTaken), what is named and not here; each with its problems counted. Nothing written", true, [need("refList"), may("isNamedTaken")], api_pack_select),
        entry!("check-input/pack/export", "what was chosen written as one pack (a zip): to a path, or into the export folder for a browser to download (check-input/pack/download). entryList: exactly these, in this order, each under the name given for the pack ([{ type?, kind, id, name? }]: a resource of the tool, a base resource, a thing of a plugin); or refList: resources of the tool ([{ kind, id }]), with what they name (isNamedTaken). isLocked: the pack locked (doc/dmt_impl_pack.md#a-locked-pack). isYaml: no pack is written; each thing is written as a YAML file of its own (the file an entry of a pack is) into the folder at path, under the file name its entry gives (fileName; one made of its name without); a file there already is refused with its name unless isOverwrite", true, [may("refList"), may("name"), may("description"), may("isNamedTaken"), may("path"), may("fileName"), may("entryList"), may("isLocked"), may("isYaml"), may("isOverwrite")], api_pack_export),
        entry!("check-input/pack/download", "a pack the export wrote, to download: { fileName, mimeType, base64 }", true, [need("exportId")], api_pack_download),
        entry!("check-input/pack/inspect", "what a pack holds, nothing written: each resource with its problems and what it is to the workspace (new, the same, differing), what the format refused, what it names and lacks, and its integrity (a locked pack: whether its files hold)", true, [may("path"), may("content"), may("name")], api_pack_inspect),
        entry!("check-input/pack/import", "what is picked of a pack taken into the input workspace: one whose id is free added, one here holding the same left, one here holding something else taken as chosen (onConflict: copy beside it, replace it, skip it; a base resource is never replaced). pickList: only these of the pack ([{ type?, kind, id }]); nameBy: { entry id: the name it gets here }", true, [may("path"), may("content"), may("name"), may("onConflict"), may("pickList"), may("nameBy")], api_pack_import),
        entry!("check-input/table/search", "the tables of a database of the input workspace whose names hold the words typed, as its names were listed last: what an action offers while a table is typed (nothing kept of it)", true, [need("database"), may("text"), may("limit")], api_table_search),
        entry!("check-input/table/take", "one table of a database with its columns and the option sets they use, as a side of an action keeps it: copied once (read from the database when never read, or with isLive), following nothing afterwards", true, [need("database"), need("table"), may("isLive")], api_table_take),
        entry!("check-input/table/referred", "a table a lookup refers to, in the form of the format: the columns of its records, to pair them", true, [need("database"), need("table")], api_table_referred),
        entry!("check-input/rule/propose", "the rules of a pair of tables proposed from their columns (matched by names and types, each pair compared the way its types call for), in the form of the format", false, [need("source"), need("target"), may("excludeList")], api_rule_propose),
        entry!("check-input/choice/take", "the option set of a column of a table of a database, as a side of an option set mapping keeps it", true, [need("database"), need("table"), need("column")], api_choice_take),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<InputStore> {
    InputStore::open(project_of(ctx.project_root.as_deref())?)
}

/// a path of Migration check input given another name (dmt/core/resource_rename.py): a thing of a plugin (plugin.rs,
/// plugin_rename), an action a versioned plan holds (its name in the latest version of the plan), a resource (its
/// name in its file, and where the others name it). Ok(false) when it is not one
fn rename(ctx: &ApiContext, part: &[String], name: &str) -> Result<bool> {
    match part.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
        // a thing of a plugin, or an instance of one: the plugin's to rename (of either tool holding them)
        ["check-input" | "check", "plugin", _, ..] => {
            let store = dmt_core::resource::Store::open(project_of(ctx.project_root.as_deref())?)?;
            crate::plugin::plugin_rename(&store, &format!("/{}", part.join("/")), name)?;
        }
        ["check-input", "versioned-plan", plan, "action", action] => {
            let mut store = store_of(ctx)?;
            let mut body = store.versioned_latest(plan)?;
            let Some(found) = body.get_mut("actionList").and_then(Value::as_array_mut).and_then(|list| list.iter_mut().find(|one| one.get("id").and_then(Value::as_str) == Some(action))) else {
                return Err(not_found(format!("the plan holds no action {action} in its latest version")));
            };
            found["name"] = json!(name);
            store.versioned_write_latest(plan, &body)?;
        }
        ["check-input", kind, id] => {
            let mut store = store_of(ctx)?;
            let resource = store.update(kind, id, &json!({ "name": name }))?;
            store.name_follow(kind, id, &name_shown(&resource))?;
        }
        _ => return Ok(false),
    }
    Ok(true)
}

fn text_may(param: &Value, name: &str) -> Result<String> {
    text_param(param, name)
}

fn flag(param: &Value, name: &str, default: bool) -> bool {
    match param.get(name) {
        None => default,
        Some(value) => truthy(Some(value)),
    }
}

fn api_workspace(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let project = input_project(&ctx.home)?;
    let mut out = project.describe().as_object().cloned().unwrap_or_default();
    out.insert("role".into(), project.data.get("role").cloned().unwrap_or(Value::Null));
    out.insert("dataDir".into(), json!(dmt_core::home::input_dir(&ctx.home)));
    out.insert("resourceDir".into(), json!(project.path(&[FOLDER])));
    Ok(Value::Object(out))
}

fn api_format(_ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let kind_list: Vec<Value> = KIND_LIST.iter().map(|kind| json!({ "id": kind, "label": kind_label_of(kind), "labelMany": kind_label_many(kind) })).collect();
    let step_op_list: Vec<&str> = dmt_etl::op::STEP_PARAM_BY_OP.iter().map(|(op, _)| *op).collect();
    let mut limit = Map::new();
    for (key, low, high) in PLAN_OPTION_LIMIT {
        limit.insert(key.into(), json!({ "min": low, "max": high }));
    }
    Ok(json!({
        "format": FORMAT, "packFormat": dmt_pack::write::PACK_FORMAT, "kindList": kind_list, "checkList": CHECK_LIST, "identifyByList": IDENTIFY_BY_LIST, "compareList": COMPARE_LIST,
        "lookupByList": LOOKUP_BY_LIST, "choiceByList": CHOICE_BY_LIST, "onMissingList": ON_MISSING_LIST, "filterOpList": FILTER_OP_LIST, "stepOpList": step_op_list,
        "columnTypeList": COLUMN_TYPE_LIST, "scopeTypeList": SCOPE_TYPE_LIST, "planOptionLimit": limit, "conflictList": CONFLICT_LIST,
    }))
}

// ---------- resources

fn table_by_side(holder: &Value) -> Value {
    let side = |side: &str| json!({ "logical": text_or(holder[side]["table"].get("logical")), "name": text_or(holder[side]["table"].get("name")) });
    json!({ "source": side("source"), "target": side("target") })
}

fn compared_count(action: &Value) -> usize {
    action.get("columnList").and_then(Value::as_array).into_iter().flatten().filter(|rule| rule.get("compare").and_then(Value::as_str) != Some("ignore")).count()
}

fn count_of(value: &Value) -> usize {
    value.as_array().map_or(0, Vec::len)
}

fn summary(store: &InputStore, resource: &Value, everything: &Map<String, Value>) -> Result<Value> {
    let find = |kind: &str, rid: &str| store.find(kind, rid).ok().flatten();
    let count = problem_count_of(&problem_list_of(resource, Some(&find)));
    let kind = text_of(&resource["kind"]);
    let rid = text_of(&resource["id"]);
    let mut out = Map::new();
    out.insert("kind".into(), json!(kind));
    out.insert("id".into(), json!(rid));
    out.insert("name".into(), json!(text_or(resource.get("name"))));
    out.insert("nameShown".into(), json!(name_shown(resource)));
    out.insert("description".into(), json!(text_or(resource.get("description"))));
    out.insert("summary".into(), json!(summary_text(resource)));
    out.insert("timeCreated".into(), resource.get("timeCreated").cloned().unwrap_or(Value::Null));
    out.insert("timeUpdated".into(), resource.get("timeUpdated").cloned().unwrap_or(Value::Null));
    out.insert("errorCount".into(), count["error"].clone());
    out.insert("warningCount".into(), count["warning"].clone());
    out.insert("usedByList".into(), json!(store.used_by(&kind, &rid, Some(everything))?));
    if let Some(problem) = resource.get("problem").filter(|one| truthy(Some(one))) {
        out.insert("problem".into(), problem.clone());
    }
    if kind == KIND_ACTION {
        out.insert("check".into(), resource.get("check").cloned().unwrap_or(Value::Null));
        out.insert("tableBySide".into(), table_by_side(resource));
        out.insert("columnCount".into(), json!(count_of(&resource["columnList"])));
        out.insert("comparedCount".into(), json!(compared_count(resource)));
        out.insert("identifyBy".into(), resource["identify"].get("by").cloned().unwrap_or(Value::Null));
        out.insert("isDisabled".into(), json!(truthy(resource.get("isDisabled"))));
    }
    if kind == KIND_PLAN {
        out.insert("actionCount".into(), json!(count_of(&resource["actionList"])));
        out.insert("sideName".into(), json!({ "source": text_or(resource["source"].get("name")), "target": text_or(resource["target"].get("name")) }));
    }
    if kind == KIND_VERSIONED_PLAN && resource.get("problem").is_none() {
        let version_list = resource["versionList"].as_array().cloned().unwrap_or_default();
        let latest = version_list.last().cloned().unwrap_or(Value::Null);
        out.insert("actionCount".into(), json!(count_of(&latest["plan"]["actionList"])));
        out.insert("sideName".into(), json!({ "source": text_or(latest["plan"]["source"].get("name")), "target": text_or(latest["plan"]["target"].get("name")) }));
        out.insert("versionCount".into(), json!(version_list.len()));
        let mut version = json!({ "number": version_list.len(), "isLocked": truthy(latest.get("isLocked")) });
        if truthy(latest.get("alias")) {
            version["alias"] = latest["alias"].clone();
        }
        out.insert("version".into(), version);
        if store.versioned_has(&rid) && store.workspace.record(&rid).is_some_and(|record| dmt_core::workspace::folder_is_example(&record.folder)) {
            out.insert("isExample".into(), json!(true));
        }
    }
    if kind == KIND_SCOPE {
        out.insert("type".into(), resource.get("type").cloned().unwrap_or(Value::Null));
        out.insert("itemCount".into(), json!(count_of(&resource["itemList"])));
        out.insert("groupCount".into(), json!(count_of(&resource["groupList"])));
    }
    if kind == KIND_CHOICE_MAP {
        out.insert("pairCount".into(), json!(count_of(&resource["optionList"])));
        out.insert("choiceBySide".into(), json!({ "source": text_or(resource["source"].get("choice")), "target": text_or(resource["target"].get("choice")) }));
    }
    Ok(Value::Object(out))
}

fn api_resource_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let everything = store.everything()?;
    let kind_list: Vec<String> = match param_of(param, "kind").filter(|one| truthy(Some(one))) {
        Some(kind) => vec![kind_check(Some(kind))?],
        None => KIND_LIST.iter().map(|kind| kind.to_string()).collect(),
    };
    let mut resource_list = Vec::new();
    for kind in &kind_list {
        for one in everything[kind.as_str()].as_array().into_iter().flatten() {
            resource_list.push(summary(&store, one, &everything)?);
        }
    }
    let mut count_by_kind = Map::new();
    for kind in KIND_LIST {
        count_by_kind.insert(kind.into(), json!(count_of(&everything[kind])));
    }
    Ok(json!({ "resourceList": resource_list, "countByKind": count_by_kind }))
}

fn named_of(store: &InputStore, reference: &(String, String, String, String), everything: &Map<String, Value>) -> Result<Value> {
    let (ref_kind, ref_id, ref_name, place) = reference;
    let found = store.find(ref_kind, ref_id)?;
    let name = match &found {
        Some(found) => { let shown = name_shown(found); if shown.is_empty() { ref_id.clone() } else { shown } }
        None => if ref_name.is_empty() { ref_id.clone() } else { ref_name.clone() },
    };
    let mut out = json!({ "kind": ref_kind, "id": ref_id, "name": name, "where": place, "isFound": found.is_some() });
    if let Some(found) = &found {
        out["summary"] = summary(store, found, everything)?;
    }
    Ok(out)
}

fn detail(store: &InputStore, resource: &Value) -> Result<Value> {
    if resource["kind"] == KIND_VERSIONED_PLAN && resource.get("problem").is_none() {
        return versioned_detail(store, resource);
    }
    let ref_list = if resource.get("problem").is_some() { Vec::new() } else { reference_list(resource) };
    let everything = if ref_list.is_empty() { Map::new() } else { store.everything()? };
    let named: Vec<Value> = ref_list.iter().map(|one| named_of(store, one, &everything)).collect::<Result<_>>()?;
    let find = |kind: &str, rid: &str| store.find(kind, rid).ok().flatten();
    Ok(json!({
        "resource": resource, "nameShown": name_shown(resource), "problemList": problem_list_of(resource, Some(&find)),
        "usedByList": store.used_by(&text_of(&resource["kind"]), &text_of(&resource["id"]), None)?, "namedList": named,
    }))
}

/// an action as the list of the actions of a plan says it
fn action_row(store: &InputStore, one: &Value) -> Value {
    let find = |kind: &str, rid: &str| store.find(kind, rid).ok().flatten();
    let count = problem_count_of(&action_problem_list(one, Some(&find)));
    let mut said = one.clone();
    said["kind"] = json!(KIND_ACTION);
    json!({
        "id": one["id"], "name": text_or(one.get("name")), "nameShown": name_shown(&said), "check": one.get("check").cloned().unwrap_or(Value::Null),
        "tableBySide": table_by_side(one), "identifyBy": one["identify"].get("by").cloned().unwrap_or(Value::Null), "comparedCount": compared_count(one),
        "isDisabled": truthy(one.get("isDisabled")), "errorCount": count["error"], "warningCount": count["warning"],
    })
}

fn is_example(store: &InputStore, rid: &str) -> bool {
    store.workspace.record(rid).is_some_and(|record| dmt_core::workspace::folder_is_example(&record.folder))
}

/// a versioned plan as its page shows it: the plan of its latest version, what it lacks, what it names, its
/// history in short
fn versioned_detail(store: &InputStore, resource: &Value) -> Result<Value> {
    let view = latest_view(resource);
    let everything = store.everything()?;
    let ref_list = reference_list(resource);
    let latest_ref: Vec<(String, String)> = ref_list.iter().filter(|one| !one.3.starts_with("version ")).map(|one| (one.0.clone(), one.1.clone())).collect();
    let mut named = Vec::new();
    for one in &ref_list {
        if latest_ref.contains(&(one.0.clone(), one.1.clone())) {
            named.push(named_of(store, one, &everything)?);
        }
    }
    let action_list: Vec<Value> = view.get("actionList").and_then(Value::as_array).into_iter().flatten().map(|one| action_row(store, one)).collect();
    let rid = text_of(&resource["id"]);
    let record_list = store.version_record_list(&rid)?;
    let find = |kind: &str, id: &str| store.find(kind, id).ok().flatten();
    Ok(json!({
        "resource": view, "nameShown": name_shown(resource), "problemList": problem_list_of(resource, Some(&find)), "usedByList": [], "namedList": named,
        "actionList": action_list, "versionList": record_list, "version": record_list.last().cloned().unwrap_or(Value::Null), "isExample": is_example(store, &rid),
    }))
}

fn api_resource_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let resource = store.get(&text_param(param, "kind")?, &text_param(param, "id")?)?;
    detail(&store, &resource)
}

fn api_resource_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let resource = store.create(&text_param(param, "kind")?, param_of(param, "data"), &text_may(param, "name")?)?;
    detail(&store, &resource)
}

fn api_resource_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let (kind, rid) = (text_param(param, "kind")?, text_param(param, "id")?);
    let before = name_shown(&store.get(&kind, &rid)?);
    let resource = store.update(&kind, &rid, param.get("patch").unwrap_or(&Value::Null))?;
    let now = name_shown(&resource);
    if now != before {
        store.name_follow(&kind, &rid, &now)?;
    }
    detail(&store, &resource)
}

fn api_resource_duplicate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let resource = store.duplicate(&text_param(param, "kind")?, &text_param(param, "id")?, &text_may(param, "name")?)?;
    detail(&store, &resource)
}

fn api_resource_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.remove(&text_param(param, "kind")?, &text_param(param, "id")?)
}

fn api_resource_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    store_of(ctx)?.move_to(&text_param(param, "kind")?, &text_param(param, "id")?, &text_may(param, "before")?, &text_may(param, "after")?)
}

// ---------- a versioned plan

/// the store and the versioned plan id names (refused when there is none)
fn versioned(ctx: &ApiContext, rid: &str) -> Result<InputStore> {
    let store = store_of(ctx)?;
    if !store.versioned_has(rid) {
        return Err(not_found(format!("no migration check plan {rid}")));
    }
    Ok(store)
}

fn api_version_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let store = versioned(ctx, &rid)?;
    let mut out = Vec::new();
    for one in store.version_record_list(&rid)? {
        let data = store.version_data(&rid, &text_of(&one["versionId"]))?;
        let plan = data.get("plan").cloned().unwrap_or_else(|| json!({}));
        let mut said = one.clone();
        said["timeWritten"] = data.get("timeUpdated").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| one.get("time").cloned().unwrap_or(Value::Null));
        said["actionCount"] = json!(count_of(&plan["actionList"]));
        said["name"] = json!(text_or(plan.get("name")));
        out.push(said);
    }
    let latest = out.last().cloned().unwrap_or(Value::Null);
    Ok(json!({ "versionList": out, "latest": latest }))
}

fn api_version_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let store = versioned(ctx, &rid)?;
    let version_id = store.version_id_of(&rid, param.get("version"))?;
    let record = store.version_record_list(&rid)?.into_iter().find(|one| one["versionId"] == version_id.as_str()).unwrap_or(Value::Null);
    let data = store.version_data(&rid, &version_id)?;
    let plan = version_plan_check(Some(data.get("plan").filter(|plan| truthy(Some(plan))).unwrap_or(&json!({}))))?;
    let text = dmt_core::plan::compare::dump_text(&plan);
    Ok(json!({ "version": record, "plan": plan, "text": text }))
}

fn api_version_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let version = store.versioned_keep(&rid, &text_may(param, "note")?, param_of(param, "alias"))?;
    Ok(json!({ "version": version, "versionList": store.version_record_list(&rid)? }))
}

fn api_version_alias_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let version = store.versioned_alias_set(&rid, param.get("version"), &text_may(param, "alias")?)?;
    Ok(json!({ "version": version, "versionList": store.version_record_list(&rid)? }))
}

fn api_version_compare(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let store = versioned(ctx, &rid)?;
    // context left out: 3; null or below 0: every line
    let context = match param.get("context") {
        None => Some(3),
        Some(Value::Null) => None,
        Some(value) => match value.as_f64() {
            Some(number) if number < 0.0 => None,
            Some(number) => Some(number as usize),
            None => return Err(invalid("context is a whole number")),
        },
    };
    let said = |name: &str| param.get(name).filter(|one| truthy(Some(one))).cloned();
    version_compare(&store, &rid, said("before").as_ref(), said("after").as_ref(), context)
}

fn plan_action_detail(store: &InputStore, rid: &str, action_id: &str) -> Result<Value> {
    let plan = store.versioned_latest(rid)?;
    let action_list = plan.get("actionList").and_then(Value::as_array).cloned().unwrap_or_default();
    let Some(index) = action_list.iter().position(|one| one["id"] == action_id) else {
        let name = { let name = text_or(plan.get("name")); if name.is_empty() { rid.to_string() } else { name } };
        return Err(not_found(format!("the plan {name} holds no action {action_id} in its latest version")));
    };
    let action = &action_list[index];
    let record_list = store.version_record_list(rid)?;
    let mut said = action.clone();
    said["kind"] = json!(KIND_ACTION);
    let find = |kind: &str, id: &str| store.find(kind, id).ok().flatten();
    Ok(json!({
        "action": action, "nameShown": name_shown(&said), "problemList": action_problem_list(action, Some(&find)),
        "plan": { "id": rid, "name": text_or(plan.get("name")), "actionCount": action_list.len() }, "version": record_list.last().cloned().unwrap_or(Value::Null), "index": index,
    }))
}

/// the actions of the latest version of a plan changed, written (a new version when the latest is kept)
fn plan_action_list_set(store: &mut InputStore, rid: &str, change: &mut dyn FnMut(Vec<Value>) -> Result<Vec<Value>>) -> Result<()> {
    let mut plan = store.versioned_latest(rid)?;
    let action_list = plan.get("actionList").and_then(Value::as_array).cloned().unwrap_or_default();
    plan["actionList"] = Value::Array(change(action_list)?);
    store.versioned_write_latest(rid, &plan)?;
    Ok(())
}

fn api_plan_action_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let store = versioned(ctx, &rid)?;
    plan_action_detail(&store, &rid, &text_param(param, "action")?)
}

fn api_plan_action_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let after = text_may(param, "after")?;
    let data = param_of(param, "data").cloned();
    let mut made = String::new();
    plan_action_list_set(&mut store, &rid, &mut |action_list| {
        let taken: Vec<String> = action_list.iter().map(|one| text_of(&one["id"])).collect();
        let action = action_new(data.as_ref(), &taken)?;
        made = text_of(&action["id"]);
        let at = action_list.iter().position(|one| one["id"] == after.as_str()).map(|index| index + 1).unwrap_or(action_list.len());
        let mut out = action_list;
        out.insert(at, action);
        Ok(out)
    })?;
    plan_action_detail(&store, &rid, &made)
}

fn api_plan_action_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let action = text_param(param, "action")?;
    let Some(patch) = param.get("patch").and_then(Value::as_object).cloned() else { return Err(invalid("a change of an action is a mapping of its keys")) };
    plan_action_list_set(&mut store, &rid, &mut |action_list| {
        let mut found = false;
        let mut out = Vec::new();
        for mut one in action_list {
            if one["id"] == action.as_str() {
                found = true;
                for (key, value) in &patch {
                    if key == "id" {
                        continue;
                    }
                    if value.is_null() {
                        one.as_object_mut().map(|map| map.shift_remove(key));
                    } else {
                        one[key.as_str()] = value.clone();
                    }
                }
            }
            out.push(one);
        }
        if !found {
            return Err(not_found(format!("the plan holds no action {action} in its latest version")));
        }
        Ok(out)
    })?;
    plan_action_detail(&store, &rid, &action)
}

fn api_plan_action_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let action = text_param(param, "action")?;
    plan_action_list_set(&mut store, &rid, &mut |action_list| Ok(action_list.into_iter().filter(|one| one["id"] != action.as_str()).collect()))?;
    Ok(json!({ "id": rid, "action": action }))
}

fn api_plan_action_order(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let id_list = param.get("idList").cloned().unwrap_or(Value::Null);
    let said: Vec<String> = id_list.as_array().into_iter().flatten().map(text_of).collect();
    plan_action_list_set(&mut store, &rid, &mut |action_list| {
        let mut have: Vec<String> = action_list.iter().map(|one| text_of(&one["id"])).collect();
        have.sort();
        have.dedup();
        let mut wanted = said.clone();
        wanted.sort();
        wanted.dedup();
        if have != wanted || said.len() != have.len() {
            return Err(invalid("an order names every action of the plan once"));
        }
        Ok(said.iter().filter_map(|one| action_list.iter().find(|action| action["id"] == one.as_str()).cloned()).collect())
    })?;
    Ok(json!({ "id": rid, "idList": id_list }))
}

fn api_plan_action_take(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let mut source_list = Vec::new();
    for one in param.get("actionList").and_then(Value::as_array).into_iter().flatten() {
        source_list.push(store.get(KIND_ACTION, &text_of(one))?);
    }
    for one in &source_list {
        if let Some(problem) = one.get("problem") {
            return Err(invalid(format!("{}: {}", text_of(&one["id"]), text_of(problem))));
        }
    }
    let mut taken: Vec<String> = Vec::new();
    plan_action_list_set(&mut store, &rid, &mut |mut action_list| {
        let mut ids: Vec<String> = action_list.iter().map(|one| text_of(&one["id"])).collect();
        for one in &source_list {
            let body = Value::Object(without(one, &["format", "kind", "timeCreated", "timeUpdated"]));
            let made = action_new(Some(&body), &ids)?;
            ids.push(text_of(&made["id"]));
            taken.push(text_of(&made["id"]));
            action_list.push(made);
        }
        Ok(action_list)
    })?;
    Ok(json!({ "id": rid, "takenList": taken }))
}

fn api_plan_action_copy_out(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let rid = text_param(param, "id")?;
    let mut store = versioned(ctx, &rid)?;
    let action = text_param(param, "action")?;
    let plan = store.versioned_latest(&rid)?;
    let Some(found) = plan.get("actionList").and_then(Value::as_array).into_iter().flatten().find(|one| one["id"] == action.as_str()).cloned() else {
        return Err(not_found(format!("the plan holds no action {action} in its latest version")));
    };
    let body = Value::Object(without(&found, &["id"]));
    let name = { let name = text_may(param, "name")?; if name.is_empty() { text_or(found.get("name")) } else { name } };
    let resource = store.create(KIND_ACTION, Some(&body), &name)?;
    detail(&store, &resource)
}

// ---------- packs

/// (bytes, file name) of a file named by its path, or given as its bytes (base64: a browser has no path)
fn bytes_of(param: &Value) -> Result<(Vec<u8>, String)> {
    use base64::Engine;
    if let Some(path) = param_of(param, "path").filter(|one| truthy(Some(one))) {
        let real = dmt_core::fileio::path_real(&text_of(path));
        if !real.is_file() {
            return Err(not_found(format!("no file {}", real.display())));
        }
        let data = std::fs::read(&real).map_err(|error| dmt_core::fileio::disk_error(&real, error))?;
        return Ok((data, real.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default()));
    }
    let Some(content) = param_of(param, "content") else { return Err(invalid("a file is named by its path, or given as its content (base64)")) };
    let data = base64::engine::general_purpose::STANDARD.decode(text_of(content).as_bytes()).map_err(|_| invalid("the content of a file is given as base64"))?;
    Ok((data, param_of(param, "name").filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()))
}

fn api_pack_select(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let ref_list = param.get("refList").and_then(Value::as_array).cloned().unwrap_or_default();
    let selected = pack_select(&store, &ref_list, flag(param, "isNamedTaken", true))?;
    let everything = store.everything()?;
    let resource_list: Vec<Value> = selected["resourceList"].as_array().into_iter().flatten().map(|one| summary(&store, one, &everything)).collect::<Result<_>>()?;
    Ok(json!({ "resourceList": resource_list, "addedList": selected["addedList"], "missingList": selected["missingList"] }))
}

fn api_pack_export(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let name = text_may(param, "name")?;
    let description = text_may(param, "description")?;
    let is_locked = flag(param, "isLocked", false);
    if flag(param, "isYaml", false) {
        dmt_core::pack_yaml::yaml_refuse_lock(is_locked)?;
        let (built_list, built) = match param_of(param, "entryList") {
            Some(entry_list) => yaml_build_entries(&store, entry_list.as_array().map(Vec::as_slice).unwrap_or(&[]))?,
            None => {
                let ref_list = param_of(param, "refList").and_then(Value::as_array).cloned().unwrap_or_default();
                yaml_build(&store, &ref_list, flag(param, "isNamedTaken", true))?
            }
        };
        let mut said = dmt_core::pack_yaml::yaml_files_write(&store.project, param_of(param, "path"), &built_list, flag(param, "isOverwrite", false))?;
        said["isYaml"] = json!(true);
        for key in ["addedList", "missingList", "problemList"] {
            said[key] = built[key].clone();
        }
        said["resourceCount"] = json!(built_list.len());
        return Ok(said);
    }
    let (data, built) = match param_of(param, "entryList") {
        Some(entry_list) => pack_build_entries(&store, entry_list.as_array().map(Vec::as_slice).unwrap_or(&[]), &name, &description, is_locked)?,
        None => {
            let ref_list = param_of(param, "refList").and_then(Value::as_array).cloned().unwrap_or_default();
            pack_build(&store, &ref_list, &name, &description, flag(param, "isNamedTaken", true), is_locked)?
        }
    };
    let listed = built["manifest"].get("entryList").and_then(Value::as_array).cloned().unwrap_or_default();
    let integrity = dmt_pack::pack_integrity(&data)?.view();
    let mut said = json!({
        "manifest": built["manifest"], "addedList": built["addedList"], "missingList": built["missingList"], "problemList": built["problemList"],
        "resourceCount": listed.len(), "integrity": integrity,
    });
    if let Some(path) = param_of(param, "path").filter(|one| truthy(Some(one))) {
        let mut target = dmt_core::fileio::path_real(&text_of(path));
        if dmt_core::file_pack::splitext(&target.to_string_lossy()).1.is_empty() {
            target = std::path::PathBuf::from(format!("{}{}", target.display(), dmt_pack::write::EXTENSION));
        }
        dmt_core::file_pack::file_write_whole(&target, &data)?;
        said["path"] = json!(target);
        said["fileName"] = json!(target.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default());
        return Ok(said);
    }
    let file_name = match dmt_core::export_file::file_name_check(param_of(param, "fileName"), dmt_pack::write::EXTENSION, "the file name")? {
        Some(name) => name,
        None => pack_file_name(&name, &listed),
    };
    let export_id = dmt_core::export_file::export_write(&store.project, &EXPORT_FOLDER_PACK, &data, dmt_pack::write::EXTENSION, &json!({ "fileName": file_name, "name": name, "resourceCount": listed.len() }))?;
    said["exportId"] = json!(export_id);
    said["fileName"] = json!(file_name);
    Ok(said)
}

fn api_pack_download(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let store = store_of(ctx)?;
    let mut out = dmt_core::export_file::export_read(
        &store.project,
        &EXPORT_FOLDER_PACK,
        &text_param(param, "exportId")?,
        dmt_pack::write::EXTENSION,
        "migration-check-input.zip",
        "the file of that export is gone: export it again",
    )?;
    out["mimeType"] = json!("application/zip");
    Ok(out)
}

fn api_pack_inspect(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (data, file_name) = bytes_of(param)?;
    let pack = pack_read(&data, &file_name)?;
    let store = store_of(ctx)?;
    let core = if pack.carried.is_empty() { None } else { Some(Store::open(store.project.clone())?) };
    pack_describe(&pack, Some(&store), core.as_ref(), Some(&[crate::pack::TOOL_ID.to_string()]), false, "")
}

fn api_pack_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let (data, file_name) = bytes_of(param)?;
    let pack = pack_read(&data, &file_name)?;
    let mut store = store_of(ctx)?;
    let on_conflict = param_of(param, "onConflict").map(text_of).unwrap_or_else(|| "copy".into());
    let pick_list = param_of(param, "pickList").and_then(Value::as_array).cloned();
    let name_by = param_of(param, "nameBy").and_then(Value::as_object).cloned();
    let mut out = pack_import(&mut store, &pack, &on_conflict, pick_list.as_deref(), name_by.as_ref())?;
    out["fileName"] = json!(file_name);
    Ok(out)
}

// ---------- tables from a database

fn table_store(ctx: &ApiContext) -> Result<Store> {
    let store = store_of(ctx)?;
    Store::open(store.project)
}

fn api_table_search(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::table_search(&table_store(ctx)?, &text_param(param, "database")?, &text_may(param, "text")?, param.get("limit"))
}

fn api_table_take(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::side_take(&table_store(ctx)?, &text_param(param, "database")?, &text_of(&param["table"]), flag(param, "isLive", false))
}

fn api_table_referred(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::table_referred(&table_store(ctx)?, &text_param(param, "database")?, &text_of(&param["table"]))
}

fn api_rule_propose(_ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::rule_propose(&param["source"], &param["target"], param.get("excludeList"))
}

fn api_choice_take(ctx: &ApiContext, param: &Value) -> Result<Value> {
    crate::table::choice_take(&table_store(ctx)?, &text_param(param, "database")?, &text_of(&param["table"]), &text_of(&param["column"]))
}
