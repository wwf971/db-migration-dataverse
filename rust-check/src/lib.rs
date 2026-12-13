//! The Rust version of the migration check (the tool `check`; doc/dmt_impl_rust.md#the-rust-version-of-the-app):
//! `dmt/check/` of python, its apis under the names the python tool gives them (`dmt/api/api_check.py`), so
//! the pages (app/frontend) cannot tell the two apart. **What a check action means is rust-common/check's**,
//! the very code the Migration check execution tool runs.
//!
//! ```text
//! spec      an action as its plan froze it, read as rust-common/check runs it
//! exec      the check execution: its state from its journal, its runs on the engine (dmt-core run/), its
//!           receipts and report, run in a process of its own (run_here)
//! receipt   what an action did, as data; the rows of its outcomes listed
//! teller    what the runs did, told from the journal
//! api       check/exec/list, get, update, run, pause, frozen, receipt, outcome/list, report, remove,
//!           check/action/kind/list
//! ```
//!
//! What python still answers (rust-backend passes it on): check plans (made, resolved, changed, frozen into
//! an execution), an execution made or derived, a report exported or read from a file, the graph, the
//! input packs; and a run through a connection whose way Rust has not.

pub mod action;
pub mod api;
pub mod depend;
pub mod exec;
pub mod plan;
pub mod receipt;
pub mod resolve;
pub mod rowset;
pub mod rule;
pub mod spec;
pub mod tables;
pub mod teller;

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    api::api_register(registry);
}

/// a run of an execution in this process, as a detached run does it (`--dmt-run check-exec run {id}
/// --project {root}`): what it does printed. Answers the code the process ends with
pub fn run_here(project_root: &std::path::Path, eid: &str) -> i32 {
    let found = dmt_core::project::Project::open(project_root).and_then(dmt_core::resource::Store::open).and_then(|store| exec::CheckExec::open(store, eid));
    let answer = found.and_then(|one| one.run(Some(dmt_core::run::engine::progress_printer())));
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
