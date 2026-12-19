//! The apis of the migration plans (doc/dmt_core_mig_plan.md), by the names and words python gives them
//! (`dmt/api/api_mig.py`). A migration plan is one document kept in versions: every change goes into what is
//! not saved yet (mig-plan/save keeps it).

use serde_json::{Value, json};

use dmt_base::error::Result;
use dmt_base::value::{number_of, text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_list_param, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;

use crate::plan::{plan_compare, plan_create, plan_discard, plan_get, plan_list, plan_move, plan_param_set, plan_remove, plan_save, plan_update, plan_version_alias_set, plan_version_checkout, plan_version_list, plan_version_remove};
use crate::plan_map::{
    plan_choice_copy, plan_choice_propose, plan_choice_remove, plan_choice_set, plan_depend_accept, plan_depend_drop, plan_depend_rebind, plan_localize, plan_map_add, plan_map_column_set, plan_map_get, plan_map_propose,
    plan_map_remove, plan_map_set, plan_table_add, plan_table_column_remove, plan_table_column_set, plan_table_get, plan_table_list, plan_table_remove, plan_table_set, plan_table_use, plan_table_version_add,
};

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("mig-plan/list", "the migration plans of the workspace", [], api_plan_list),
        entry!("mig-plan/get", "a migration plan as written and resolved: its parameters, tables, table maps, option set mappings, manual steps, options; what it compiles to (operator nodes, actions, groups); its problems and what is not found as expected (dependList). version: that version alone, read only", [need("id"), may("version")], api_plan_get),
        entry!("mig-plan/create", "a migration plan made from two databases (the same one may be both, or none yet): a table map for each table of the source named (none named: its tables of concern, else its custom tables found by name in the target), its tables copied into the plan, its columns proposed from the names", [may("source"), may("target"), may("name"), may("description"), may("tableList"), may("paramList"), may("isProposed")], api_plan_create),
        entry!("mig-plan/update", "what a migration plan says of itself: patch { name?, description?, note?, option?, manualList?, mapIdList? (the order of its table maps) }", [need("id"), need("patch")], api_plan_update),
        entry!("mig-plan/move", "a migration plan put in another place among the migration plans of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the plans it passes), kept beside its versions: no version and no change of it", [need("id"), may("before"), may("after")], api_plan_move),
        entry!("mig-plan/remove", "a migration plan taken out with its scopes; the executions made from it keep the plans they froze", [need("id")], api_plan_remove),
        entry!("mig-plan/save", "the changes of a migration plan saved: into the version read (refused when it is kept as it was: an execution was made from it), or as a new version (isNewVersion)", [need("id"), may("isNewVersion"), may("note")], api_plan_save),
        entry!("mig-plan/discard", "the changes of a migration plan not saved thrown away", [need("id")], api_plan_discard),
        entry!("mig-plan/version/list", "the versions of a migration plan, the latest first: each numbered, when saved, its note, whether it is read now, whether it is kept as it was", [need("id")], api_plan_version_list),
        entry!("mig-plan/version/checkout", "another version of a migration plan made the head: read and changed from then on (refused with changes not saved, unless isDiscarded)", [need("id"), need("version"), may("isDiscarded")], api_plan_version_checkout),
        entry!("mig-plan/version/alias/set", "a version of a migration plan given a name for people (alias: 1 to 64 characters, one version each), renamed, or its name taken away (empty); it changes nothing of the version", [need("id"), need("version"), may("alias")], api_plan_version_alias_set),
        entry!("mig-plan/version/remove", "a version of a migration plan removed (never the one read now, never a locked one, never the only one)", [need("id"), need("version")], api_plan_version_remove),
        entry!("mig-plan/version/compare", "two versions of a migration plan compared: as lines of their text (git style), and its table maps matched one to one (the same id, else the same two tables, else alike), each pair compared key by key; a difference of spacing alone said apart. before, after: an id, v{number}, an alias, or unsaved; after not said: the version read, before: the version before it", [need("id"), may("before"), may("after"), may("context")], api_plan_version_compare),
        entry!("mig-plan/param/set", "a parameter of a migration plan (source, target) bound anew: { id, database?, tableScope?, choiceScope? }; its tables stay the plan's, held against the database bound now", [need("id"), need("param")], api_plan_param_set),
        entry!("mig-plan/table/list", "the tables of a migration plan (where each is assumed to be, its versions, the table maps reading it, what it is against its database as read); with param, what is offered of that parameter: its tables and option sets of concern", [need("id"), may("param")], api_plan_table_list),
        entry!("mig-plan/table/get", "a table of a migration plan (a version of it); with param, a table by its logical name among the definitions of that parameter", [need("id"), need("table"), may("param"), may("version")], api_plan_table_get),
        entry!("mig-plan/table/add", "a table taken into a migration plan, assumed to be in a parameter (source, target), copied once from wherever it was: copyFrom { param | database, table } (as read), { table, version? } (another of the plan), { definition } (a file); none: written new (logical)", [need("id"), need("param"), may("copyFrom"), may("logical"), may("name"), may("note")], api_plan_table_add),
        entry!("mig-plan/table/set", "a table of a migration plan changed: patch { param?, note?, logical?, name?, entitySet?, primaryId?, primaryName? } (of its latest version)", [need("id"), need("table"), need("patch")], api_plan_table_set),
        entry!("mig-plan/table/column/set", "a column of the latest version of a table of a migration plan written (column: its logical name before; none: a new column)", [need("id"), need("table"), need("data"), may("column")], api_plan_table_column_set),
        entry!("mig-plan/table/column/remove", "a column taken out of the latest version of a table of a migration plan", [need("id"), need("table"), need("column")], api_plan_table_column_remove),
        entry!("mig-plan/table/version/add", "a new version of a table of a migration plan: the latest copied, or copied again from its database as read (isRead); isMoved: its table maps read it", [need("id"), need("table"), may("note"), may("isRead"), may("isMoved")], api_plan_table_version_add),
        entry!("mig-plan/table/use", "the table maps reading a table of a migration plan (mapList: those alone; side) moved to one of its versions", [need("id"), need("table"), need("version"), may("mapList"), may("side")], api_plan_table_use),
        entry!("mig-plan/table/remove", "a table taken out of a migration plan (refused while a table map reads it)", [need("id"), need("table")], api_plan_table_remove),
        entry!("mig-plan/choice/copy", "option sets copied into a migration plan from the database a parameter is bound to, as read", [need("id"), need("param"), need("choiceList")], api_plan_choice_copy),
        entry!("mig-plan/map/add", "table maps added to a migration plan: { tableList: [logical] } (tables of the source, their targets found by name), { pairList: [{ source, target? }] }, or { map } written whole; isProposed: the columns proposed from the names", [need("id"), need("add")], api_plan_map_add),
        entry!("mig-plan/map/get", "one table map as its form reads it: as written, resolved, its problems, what it expects, its two tables with their option sets", [need("id"), need("map")], api_plan_map_get),
        entry!("mig-plan/map/set", "a table map written whole: { target?, isSkipped?, reason?, match, matchColumnList?, write?, columnList, name?, note? }", [need("id"), need("map"), need("data")], api_plan_map_set),
        entry!("mig-plan/map/column/set", "one entry of the columns of a table map: { source?, target?, process, stepList?, choiceMap?, choiceMapInline?, value?, reason?, note? }", [need("id"), need("map"), need("entry"), may("index")], api_plan_map_column_set),
        entry!("mig-plan/map/propose", "the columns of a table map proposed again from the names of its two tables", [need("id"), need("map")], api_plan_map_propose),
        entry!("mig-plan/map/remove", "a table map taken out of a migration plan (its tables stay the plan's)", [need("id"), need("map")], api_plan_map_remove),
        entry!("mig-plan/choice/propose", "an option set mapping proposed for two option sets (source, target: their names): pairs by value, then by label", [need("id"), need("source"), need("target")], api_plan_choice_propose),
        entry!("mig-plan/choice/set", "an option set mapping of a migration plan made or replaced: { name, source: { choice }, target: { choice }, optionList, onMissing }", [need("id"), need("data"), may("key")], api_plan_choice_set),
        entry!("mig-plan/choice/remove", "an option set mapping no column uses taken out", [need("id"), need("key")], api_plan_choice_remove),
        entry!("mig-plan/localize", "what a migration plan still takes from a database parameter copied into it: the option sets its tables use, the scopes it is narrowed by (isScopeTaken)", [need("id"), need("param"), may("choiceList"), may("isScopeTaken")], api_plan_localize),
        entry!("mig-plan/depend/rebind", "the table maps reading a table of a migration plan pointed at another table (to) or version, or the column they name pointed at another (column, to)", [need("id"), need("table"), may("to"), may("column"), may("side"), may("version")], api_plan_depend_rebind),
        entry!("mig-plan/depend/accept", "what is found taken as expected: of a table map (map), of the maps reading a table, or of all", [need("id"), may("map"), may("table")], api_plan_depend_accept),
        entry!("mig-plan/depend/drop", "the column entries naming a column of a table of a migration plan taken out of every map reading it (not of a match key)", [need("id"), need("table"), need("column"), may("side")], api_plan_depend_drop),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

fn id_of(param: &Value) -> Result<String> {
    text_param(param, "id")
}

/// a yes said, as python reads a flag: what is truthy
fn flag(param: &Value, name: &str) -> bool {
    param_of(param, name).is_some_and(|one| truthy(Some(one)))
}

fn api_plan_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(json!({ "planList": plan_list(&store_of(ctx)?)? }))
}

fn api_plan_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_get(&store_of(ctx)?, &id_of(param)?, &text_param(param, "version")?)
}

fn api_plan_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_proposed = param_of(param, "isProposed") != Some(&Value::Bool(false));
    plan_create(
        &mut store_of(ctx)?,
        &text_param(param, "source")?,
        &text_param(param, "target")?,
        &text_param(param, "name")?,
        &text_param(param, "description")?,
        param_of(param, "tableList"),
        param_of(param, "paramList"),
        is_proposed,
    )
}

fn api_plan_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let patch = param_of(param, "patch").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    plan_update(&mut store_of(ctx)?, &id_of(param)?, &patch)
}

fn api_plan_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_move(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_plan_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_remove(&mut store_of(ctx)?, &id_of(param)?)
}

fn api_plan_save(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_save(&mut store_of(ctx)?, &id_of(param)?, flag(param, "isNewVersion"), &text_param(param, "note")?)
}

fn api_plan_discard(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_discard(&mut store_of(ctx)?, &id_of(param)?)
}

fn api_plan_version_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_list(&store_of(ctx)?, &id_of(param)?)
}

fn api_plan_version_checkout(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_checkout(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "version")?, flag(param, "isDiscarded"))
}

fn api_plan_version_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_remove(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "version")?)
}

fn api_plan_version_alias_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_version_alias_set(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "version")?, &text_param(param, "alias")?)
}

fn api_plan_version_compare(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let context = match param.get("context") {
        None => Some(3),
        Some(Value::Null) => None,
        Some(one) => number_of(one).filter(|number| *number >= 0.0).map(|number| number as usize),
    };
    let version_of = |name: &str| param_of(param, name).filter(|one| !one.is_null()).map(text_of).unwrap_or_default();
    plan_compare(&store_of(ctx)?, &id_of(param)?, &version_of("before"), &version_of("after"), context)
}

fn api_plan_param_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_param_set(&mut store_of(ctx)?, &id_of(param)?, param_of(param, "param").unwrap_or(&Value::Null))
}

fn api_plan_table_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_list(&store_of(ctx)?, &id_of(param)?, &text_param(param, "param")?)
}

fn api_plan_table_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_get(&store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &text_param(param, "param")?, param_of(param, "version"))
}

fn api_plan_table_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_add(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "param")?, param_of(param, "copyFrom"), &text_param(param, "logical")?, &text_param(param, "name")?, &text_param(param, "note")?)
}

fn api_plan_table_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let patch = param_of(param, "patch").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    plan_table_set(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &patch)
}

fn api_plan_table_column_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_column_set(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, param_of(param, "data").unwrap_or(&Value::Null), &text_param(param, "column")?)
}

fn api_plan_table_column_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_column_remove(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &text_param(param, "column")?)
}

fn api_plan_table_version_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_version_add(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &text_param(param, "note")?, flag(param, "isRead"), flag(param, "isMoved"))
}

fn api_plan_table_use(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let version = param_of(param, "version").cloned().unwrap_or(Value::Null);
    plan_table_use(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &version, text_list_param(param, "mapList")?, &text_param(param, "side")?)
}

fn api_plan_table_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_table_remove(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?)
}

fn api_plan_choice_copy(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let name_list = text_list_param(param, "choiceList")?.unwrap_or_default();
    plan_choice_copy(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "param")?, &name_list)
}

fn api_plan_map_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let add = param_of(param, "add").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    plan_map_add(&mut store_of(ctx)?, &id_of(param)?, &add)
}

fn api_plan_map_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_map_get(&store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?)
}

fn api_plan_map_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let data = param_of(param, "data").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    plan_map_set(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?, &data)
}

fn api_plan_map_column_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_map_column_set(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?, param_of(param, "entry").unwrap_or(&Value::Null), param_of(param, "index").filter(|one| !one.is_null()))
}

fn api_plan_map_propose(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_map_propose(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?)
}

fn api_plan_map_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_map_remove(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?)
}

fn api_plan_choice_propose(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_choice_propose(&store_of(ctx)?, &id_of(param)?, &text_param(param, "source")?, &text_param(param, "target")?)
}

fn api_plan_choice_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_choice_set(&mut store_of(ctx)?, &id_of(param)?, param_of(param, "data").unwrap_or(&Value::Null), &text_param(param, "key")?)
}

fn api_plan_choice_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_choice_remove(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "key")?)
}

fn api_plan_localize(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let is_scope_taken = param_of(param, "isScopeTaken").is_none_or(|one| truthy(Some(one)));
    let choice_list = text_list_param(param, "choiceList")?;
    plan_localize(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "param")?, choice_list.as_deref(), is_scope_taken)
}

fn api_plan_depend_rebind(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_depend_rebind(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &text_param(param, "to")?, &text_param(param, "column")?, &text_param(param, "side")?, param_of(param, "version"))
}

fn api_plan_depend_accept(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_depend_accept(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "map")?, &text_param(param, "table")?)
}

fn api_plan_depend_drop(ctx: &ApiContext, param: &Value) -> Result<Value> {
    plan_depend_drop(&mut store_of(ctx)?, &id_of(param)?, &text_param(param, "table")?, &text_param(param, "column")?, &text_param(param, "side")?)
}
