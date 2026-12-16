//! What the core does that names the tools above it (python: a module of `dmt/core/` importing a tool's
//! modules where it needs them): renaming a resource by its path, the function of a message action, the
//! canvas of a database's option sets made from their list. Each tool gives the core its part when its
//! apis are registered (its `api_register`), so the core names no code of a tool, and a part no tool gave
//! is said so (passed on, or refused, by whoever asks).
//!
//! ```text
//! rename_add(tool, fn)    resource/rename of a path a tool keeps: Ok(true) when the path was the tool's
//! action_bind(kind, ..)   what a message action does (message.rs declares every action, in python's order)
//! adopt_set(fn)           the canvas of a database's option sets, made once from their list (rust-migration)
//! rebuild_set(fn)         what the entry keeps of a database made again from its items, after a file placed them
//! after_write_set(fn)     after a call that wrote: the temp files of the files opened as External
//! plugin_graph_set(fn)    the plugins a tool holds (rust-check-input's mechanism) as nodes of its graph
//! ```

use serde_json::Value;
use std::sync::RwLock;

use dmt_base::error::Result;

use crate::api::ApiContext;
use crate::resource::Store;

/// a resource given another name by its path (split, without empty parts): Ok(false) when the path is not
/// the tool's
pub type RenameFn = fn(&ApiContext, &[String], &str) -> Result<bool>;
/// what a message action does: (target, param) -> { status?, title?, content }
pub type ActionFn = fn(&ApiContext, &str, &Value) -> Result<Value>;
/// whether a message action is done here (Err pass_on when python does it), asked before the request is kept
pub type ActionReadyFn = fn(&ApiContext, &str, &Value) -> Result<()>;
/// the canvas of the option sets of a database made from their list, when the list was read before a scan of
/// them made one
pub type AdoptFn = fn(&mut Store, &str) -> Result<()>;

/// what the entry of the workspace keeps of a database made again from the heads of its items
pub type RebuildFn = fn(&mut Store, &str) -> Result<()>;
/// after a call that wrote, of a workspace (its root)
pub type AfterWriteFn = fn(&std::path::Path);
/// the plugins a tool (a host: its id) holds, as nodes and edges of its graph: (nodeList, edgeList)
pub type PluginGraphFn = fn(&Store, &str) -> Result<(Vec<Value>, Vec<Value>)>;

#[derive(Clone, Copy)]
pub struct ActionBind {
    pub run: ActionFn,
    pub ready: Option<ActionReadyFn>,
}

struct Hook {
    rename: Vec<(&'static str, RenameFn)>,
    action: Vec<(&'static str, ActionBind)>,
    adopt: Option<AdoptFn>,
    rebuild: Option<RebuildFn>,
    after_write: Option<AfterWriteFn>,
    plugin_graph: Option<PluginGraphFn>,
}

static HOOK: RwLock<Hook> = RwLock::new(Hook { rename: Vec::new(), action: Vec::new(), adopt: None, rebuild: None, after_write: None, plugin_graph: None });

fn hook_read() -> std::sync::RwLockReadGuard<'static, Hook> {
    HOOK.read().unwrap_or_else(|poison| poison.into_inner())
}

fn hook_write() -> std::sync::RwLockWriteGuard<'static, Hook> {
    HOOK.write().unwrap_or_else(|poison| poison.into_inner())
}

/// a tool renames the paths it keeps (once per tool: given again, it replaces what it gave)
pub fn rename_add(tool: &'static str, rename: RenameFn) {
    let mut hook = hook_write();
    hook.rename.retain(|(name, _)| *name != tool);
    hook.rename.push((tool, rename));
}

pub fn rename_list() -> Vec<RenameFn> {
    hook_read().rename.iter().map(|(_, one)| *one).collect()
}

/// a tool does a message action
pub fn action_bind(kind: &'static str, run: ActionFn, ready: Option<ActionReadyFn>) {
    let mut hook = hook_write();
    hook.action.retain(|(name, _)| *name != kind);
    hook.action.push((kind, ActionBind { run, ready }));
}

pub fn action_of(kind: &str) -> Option<ActionBind> {
    hook_read().action.iter().find(|(name, _)| *name == kind).map(|(_, one)| *one)
}

pub fn adopt_set(adopt: AdoptFn) {
    hook_write().adopt = Some(adopt);
}

pub fn adopt_of() -> Option<AdoptFn> {
    hook_read().adopt
}

pub fn rebuild_set(rebuild: RebuildFn) {
    hook_write().rebuild = Some(rebuild);
}

pub fn rebuild_of() -> Option<RebuildFn> {
    hook_read().rebuild
}

pub fn after_write_set(after: AfterWriteFn) {
    hook_write().after_write = Some(after);
}

pub fn after_write_of() -> Option<AfterWriteFn> {
    hook_read().after_write
}

pub fn plugin_graph_set(graph: PluginGraphFn) {
    hook_write().plugin_graph = Some(graph);
}

pub fn plugin_graph_of() -> Option<PluginGraphFn> {
    hook_read().plugin_graph
}
