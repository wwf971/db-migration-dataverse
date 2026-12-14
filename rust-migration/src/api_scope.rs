//! The apis of the scopes (`dmt/api/api_scope.py`, doc/dmt_core_scope.md), on the scopes of rust-core
//! (`scope.rs`). A scope is named by its holder (a database, a check plan, a migration plan) and its id. A
//! scope imported from a file (a pack) is python's while packs of resource files are.

use serde_json::{Value, json};

use dmt_base::error::Result;
use dmt_base::value::{py_str, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, text_param};
use dmt_core::project::project_of;
use dmt_core::resource::Store;
use dmt_core::scope;

macro_rules! entry {
    ($name:expr, $description:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: true, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!("scope/list", "the scopes of a holder (a database, a plan of a check or of a migration), each with what it matches of the database they are held against (database: one of the holder, by its id or its parameter; else its first)", [need("holder"), may("database")], api_list),
        entry!("scope/get", "one scope: every item with what it finds in the database it is held against (matched, ambiguous, missing), and what uses it", [need("holder"), need("id"), may("database")], api_get),
        entry!("scope/candidate/list", "the names a scope of a holder may take: the tables (type table) or the option sets (type choice) of the database it is held against", [need("holder"), need("type"), may("database")], api_candidate_list),
        entry!("scope/create", "a scope made at once under a holder: type table or choice, empty or with items [{ logical?, name? }]; without a name it is given one", [need("holder"), need("type"), may("name"), may("itemList"), may("description")], api_create),
        entry!("scope/update", "a scope changed: its name, its description, its items (replaced whole)", [need("holder"), need("id"), may("name"), may("description"), may("itemList")], api_update),
        entry!("scope/item/add", "items added to a scope: [{ logical?, name? }], or texts taken as logical names; one it holds already is kept once. groupList: the groups of the scope (ids or names) they are put into", [need("holder"), need("id"), need("itemList"), may("groupList")], api_item_add),
        entry!("scope/item/remove", "items taken out of a scope, named as it keeps them", [need("holder"), need("id"), need("itemList")], api_item_remove),
        entry!("scope/move", "a scope put in another place among the scopes of its holder of its type (tables, or option sets): right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the scopes it passes), in place: no version of it", [need("holder"), need("id"), may("before"), may("after")], api_move),
        entry!("scope/item/move", "an item of a scope put in another place of its order: right before another (before), right after one (after), or last with neither; its rank changes, nothing else. The order is the scope's, one for all its groups", [need("holder"), need("id"), need("item"), may("before"), may("after")], api_item_move),
        entry!("scope/missing/remove", "the items of a scope that find nothing in the database it is held against, taken out", [need("holder"), need("id"), may("database")], api_missing_remove),
        entry!("scope/duplicate", "a copy of a scope under the same holder", [need("holder"), need("id"), may("name")], api_duplicate),
        entry!("scope/import", "a scope copied into this holder, saying where it came from: of another holder (source: { holder, scope }: a database's into a plan given it, a plan's into a database), or of a pack holding scopes (source: { path } | { content (base64), name }, and entry: the scope of several it holds; whatever held it where it was written)", [need("holder"), need("source"), may("name")], api_import),
        entry!("scope/holder/list", "every resource that may hold a scope (a database, a plan of a check or of a migration), of the tool named: where a scope file is imported into", [may("tool")], api_holder_list),
        entry!("scope/import/candidate/list", "the scopes a holder may import: those of the databases of a plan, those of the plans given a database", [need("holder")], api_import_candidate_list),
        entry!("scope/derive", "an option set scope derived from a table scope of the same holder (groupList: of those groups of it alone): the option sets the columns of its tables use (kind: both, local, global), as the database was read; into: an existing scope derived again", [need("holder"), need("id"), may("kind"), may("database"), may("name"), may("into"), may("groupList")], api_derive),
        entry!("scope/group/create", "a group made at once in a scope: a subset of its items with a name (given one when none is said), empty or holding the items given", [need("holder"), need("id"), may("name"), may("description"), may("itemList")], api_group_create),
        entry!("scope/group/update", "a group of a scope renamed or described (group: its id or its name): what names it keeps naming it", [need("holder"), need("id"), need("group"), may("name"), may("description")], api_group_update),
        entry!("scope/group/item/set", "items put into a group of a scope (isIn, the default; added to the scope when it lacks them) or taken out of it (they stay in the scope and in their other groups)", [need("holder"), need("id"), need("group"), need("itemList"), may("isIn")], api_group_item_set),
        entry!("scope/group/remove", "a group of a scope removed: its items stay in the scope; a group something names (the tables of concern of a plan) is not removed", [need("holder"), need("id"), need("group")], api_group_remove),
        entry!("scope/ref/resolve", "a scope named as a text resolved: scope, scope:group, scope:{group1,group2}, scope:all (names or ids): the reference as it is kept, and what it selects of the database it is held against", [need("holder"), need("text"), may("database")], api_ref_resolve),
        entry!("scope/select", "what a scope named by its reference ({ holder, scope, groupList? }) selects of the database it is held against (database: one of the holder, by its id or its parameter; else its first): the logical names it finds, how many of its items find nothing, its text; what a view narrows its drawing by", [need("ref"), may("database")], api_select),
        entry!("scope/remove", "a scope removed; one a plan (of a check, of a migration) takes its tables or option sets of concern from is not", [need("holder"), need("id")], api_remove),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn store_of(ctx: &ApiContext) -> Result<Store> {
    Store::open(project_of(ctx.project_root.as_deref())?)
}

/// a parameter of text, as python's str() makes one of a value given ('' when left out or null)
fn text_of_param(param: &Value, name: &str) -> String {
    match param.get(name) {
        None | Some(Value::Null) => String::new(),
        Some(value) => py_str(value),
    }
}

fn scope_answer(scope: Value) -> Value {
    json!({ "scope": scope })
}

fn api_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_list(&store_of(ctx)?, &text_param(param, "holder")?, &text_param(param, "database")?)
}

fn api_get(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_get(&store_of(ctx)?, &text_param(param, "holder")?, &text_param(param, "id")?, &text_param(param, "database")?)
}

fn api_candidate_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_candidate_list(&store_of(ctx)?, &text_param(param, "holder")?, param.get("type"), &text_param(param, "database")?)
}

fn api_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let made = scope::scope_create(&mut store, &text_param(param, "holder")?, param.get("type"), &text_param(param, "name")?, param.get("itemList"), &text_param(param, "description")?, &[])?;
    Ok(scope_answer(made))
}

fn api_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_update(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, param.get("name"), param.get("description"), param.get("itemList"))?))
}

fn api_item_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_item_add(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, param.get("itemList"), param.get("groupList"))?))
}

fn api_item_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_item_remove(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, param.get("itemList"))?))
}

fn api_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    scope::scope_move(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_param(param, "before")?, &text_param(param, "after")?)
}

fn api_item_move(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let item = param.get("item").cloned().unwrap_or(Value::Null);
    Ok(scope_answer(scope::scope_item_move(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &item, param.get("before"), param.get("after"))?))
}

fn api_missing_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_missing_remove(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_param(param, "database")?)?))
}

fn api_duplicate(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_duplicate(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_param(param, "name")?)?))
}

fn api_import(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let source = param.get("source").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!({}));
    if truthy(source.get("path")) || source.get("content").is_some_and(|one| !one.is_null()) {
        return import_file(ctx, param, &source);
    }
    let mut store = store_of(ctx)?;
    let made = scope::scope_import(&mut store, &text_param(param, "holder")?, &text_of_param(&source, "holder"), &text_of_param(&source, "scope"), &text_param(param, "name")?)?;
    Ok(scope_answer(made))
}

/// a scope of a pack imported into a holder: the one it holds, or of several the entry named (resource:scope:{key})
fn import_file(ctx: &ApiContext, param: &Value, source: &Value) -> Result<Value> {
    let (data, said_name, _real) = dmt_core::file_pack::source_bytes(source.get("path"), source.get("content"), source.get("name"))?;
    let entry = source.get("entry").filter(|one| truthy(Some(one))).map(py_str).unwrap_or_default();
    let what = if said_name.is_empty() { "the file".to_string() } else { said_name.clone() };
    let mut scope_list: Vec<_> = dmt_core::pack_entry::pack_carried_read(&data, &said_name)?.into_iter().filter(|one| one.entry_type() == "resource" && one.kind() == "scope").collect();
    if !entry.is_empty() {
        scope_list.retain(|one| one.id() == entry);
    }
    if scope_list.is_empty() {
        return Err(dmt_base::error::invalid(format!("{what} holds no scope{}", if entry.is_empty() { String::new() } else { format!(" {entry}") })));
    }
    if scope_list.len() > 1 {
        return Err(dmt_base::error::invalid(format!("{what} holds {} scopes: name the one taken in (entry), or import the pack (Import…)", scope_list.len())));
    }
    let mut store = store_of(ctx)?;
    let pack = scope_list.remove(0).pack.expect("a scope entry holds its pack");
    let made = scope::scope_import_pack(&mut store, &text_param(param, "holder")?, &pack, &said_name, &text_param(param, "name")?)?;
    Ok(json!({ "scope": made["scope"] }))
}

fn api_holder_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    Ok(json!({ "holderList": scope::holder_list(&store_of(ctx)?, &text_param(param, "tool")?)? }))
}

fn api_import_candidate_list(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_import_candidate_list(&store_of(ctx)?, &text_param(param, "holder")?)
}

fn api_derive(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let made = scope::scope_derive(
        &mut store,
        &text_param(param, "holder")?,
        &text_param(param, "id")?,
        param.get("kind"),
        &text_param(param, "database")?,
        &text_param(param, "name")?,
        &text_param(param, "into")?,
        param.get("groupList"),
    )?;
    Ok(scope_answer(made))
}

fn api_group_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_group_create(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_param(param, "name")?, &text_param(param, "description")?, param.get("itemList"))?))
}

fn api_group_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_group_update(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_of_param(param, "group"), param.get("name"), param.get("description"))?))
}

fn api_group_item_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    let is_in = match param.get("isIn") {
        None => true,
        Some(value) => truthy(Some(value)),
    };
    Ok(scope_answer(scope::scope_group_item_set(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_of_param(param, "group"), param.get("itemList"), is_in)?))
}

fn api_group_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    Ok(scope_answer(scope::scope_group_remove(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?, &text_of_param(param, "group"))?))
}

fn api_ref_resolve(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_ref_resolve(&store_of(ctx)?, &text_param(param, "holder")?, &text_of_param(param, "text"), &text_param(param, "database")?)
}

fn api_select(ctx: &ApiContext, param: &Value) -> Result<Value> {
    scope::scope_ref_select(&store_of(ctx)?, param.get("ref").unwrap_or(&Value::Null), &text_param(param, "database")?)
}

fn api_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut store = store_of(ctx)?;
    scope::scope_remove(&mut store, &text_param(param, "holder")?, &text_param(param, "id")?)
}
