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
//! report    a report as a file: exported as a pack at any moment, read again (dmt-core run/report_file)
//! plan      the check plan: one document in versions, resolved, described, frozen into an execution
//! plan_input  a plan written in the format of the input, as the Migration check execution tool reads it: of a
//!           plan resolved, or of a resource file alone
//! resolve   a plan against what it depends on (dmt-core plan/resolve)
//! rule      the rules of an action compiled, proposed from the names
//! action    the actions of a plan: added, read, written again, taken out
//! tables    the tables of a plan's own; depend: what it expects of them; rowset: the rows an action reads
//! run       an action run as the function it is, nothing kept
//! derive    an execution derived from the outcomes of another
//! row       one row of an action whole: of an execution read again now, of a report as its file holds it
//! graph     the resources of the tool as a graph of its root /check
//! api       the apis of the tool (check/*, etl/*), named as python names them; its paths renamed
//! ```
//!
//! What python still answers (rust-backend passes it on): a plan of the format before it held its tables, or kept
//! in a file opened as External; the input packs; and a run through a connection whose way Rust has not.

pub mod action;
pub mod api;
pub mod depend;
pub mod derive;
pub mod excel_export;
pub mod exec;
pub mod graph;
pub mod plan;
pub mod plan_input;
pub mod receipt;
pub mod report;
pub mod resolve;
pub mod row;
pub mod rowset;
pub mod rule;
pub mod run;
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
