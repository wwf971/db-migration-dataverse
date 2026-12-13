//! The engine of runs (doc/dmt_impl_execution.md#the-engine), as python's `dmt/run/`: an instance is a
//! folder whose state is its journal; the engine runs its steps, a task at a time on a worker hired for it;
//! what the runs did is told from the journal. The files are python's, event for event, so a run begun by
//! either is gone on with by the other. A check execution (rust-check) and a migration execution run on it.
//!
//! ```text
//! journal    files of JSON lines: the journal appended, the outcomes of a batch written whole
//! instance   the folder: its journal, its lock (run.lock), a request to the run (control.json); the
//!            state played again from the journal
//! engine     the steps and their tasks run side by side, journaled; a task tried again, given back
//! worker     who does the tasks reaching a database: hired, their health asked, asked again
//! run_log    the runs, the log of what they did, every error met, told from the journal
//! report_file  a report of an execution as a file: written as a pack at any moment, read again
//! ```

pub mod engine;
pub mod instance;
pub mod journal;
pub mod report_file;
pub mod run_log;
pub mod worker;
