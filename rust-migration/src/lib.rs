//! The Rust version of the migration (the tool `migration`; doc/dmt_impl_rust.md#the-rust-version-of-the-app): what
//! python's `dmt/mig/`, `dmt/plan/`, `dmt/scope/`, `dmt/suggest/` and `dmt/schema/` do, on the engine of runs of
//! rust-core, under the names the python tool gives its apis (`dmt/api/api_mig.py`, `api_scope.py`,
//! `api_canvas.py`), so the pages (app/frontend) cannot tell the two apart.
//!
//! ```text
//! reading      what was read of a database: its name lists, their versions, its canvases (database_object.py)
//! scan         a database read now: its scans, a canvas given tables or read again, a table read live
//! plan         a migration plan as a document in versions, resolved, described, made, frozen
//! plan_map     its tables (rust-core plan/tables.rs), table maps, option set mappings, what it depends on
//! map          a table map: what it is, what it names, what the names tell (mig_map.py)
//! resolve      MapResolver: a plan held against what it reads
//! compile      the plan compiled into operator nodes, actions and groups (mig_compile.py)
//! exec         a migration execution: frozen, bound, run on the engine, ended (mig_exec.py)
//! handler      the ten kinds of action as steps of the engine (mig_exec_handler.py)
//! report       what an execution did, as a report and as a file (mig_report.py)
//! diagram      diagrams held and imported, their sources (diagram.py)
//! graph        the resources as a graph: what every tool on databases stands on, and the migration's (graph.py)
//! api_*        the apis: canvas, scope, suggest, plan, exec, diagram; graph (with what the migration gives the
//!              core: its paths renamed, the message actions of a database, an option-set canvas adopted)
//! ```
//!
//! What python still answers (rust-backend passes it on): a scope imported from a file, a doc page offering its
//! frontend objects to a diagram source, a plan kept in a file opened as External, a connection of another method.

pub mod api_canvas;
pub mod api_diagram;
pub mod api_exec;
pub mod api_graph;
pub mod api_plan;
pub mod api_scope;
pub mod api_suggest;
pub mod compile;
pub mod diagram;
pub mod exec;
pub mod graph;
pub mod kind_database;
pub mod handler;
pub mod map;
pub mod plan;
pub mod plan_map;
pub mod reading;
pub mod report;
pub mod resolve;
pub mod scan;

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    // the database as a kind of resource of the framework (kind_database.rs)
    kind_database::kind_register();
    api_canvas::api_register(registry);
    api_diagram::api_register(registry);
    api_exec::api_register(registry);
    api_graph::api_register(registry);
    api_plan::api_register(registry);
    api_scope::api_register(registry);
    api_suggest::api_register(registry);
}

/// A run of a migration execution in this process, when the program was started to do it: `--dmt-run mig-exec
/// run {id} --project {root} [--until-action {action}] [--action-limit {n}]`. Answers the code the process ends with
pub fn run_here(project_root: &std::path::Path, eid: &str, until_action: Option<&str>, action_limit: Option<i64>) -> i32 {
    let mut scope = serde_json::Map::new();
    if let Some(until) = until_action {
        scope.insert("untilStep".into(), serde_json::json!(until));
    }
    if let Some(limit) = action_limit {
        scope.insert("stepLimit".into(), serde_json::json!(limit));
    }
    let found = dmt_core::project::Project::open(project_root).and_then(dmt_core::resource::Store::open).and_then(|store| exec::MigExec::open(store, eid));
    let answer = found.and_then(|one| one.run(serde_json::Value::Object(scope), Some(dmt_core::run::engine::progress_printer())));
    match answer {
        Ok(result) => {
            let reason = dmt_base::value::text_at(&result, "reason").to_string();
            let error = result.get("error").filter(|one| one.is_string()).map(|one| format!("\n{}", dmt_base::value::text_of(one))).unwrap_or_default();
            println!("run {} ended: {reason}{error}", dmt_base::value::text_at(&result, "runId"));
            if ["completed", "paused", "stopped"].contains(&reason.as_str()) { 0 } else { 2 }
        }
        Err(error) => {
            eprintln!("{}", error.message);
            2
        }
    }
}
