//! The core of the Migration check execution tool (doc/chk_impl_exec_tool.md): a check plan file
//! read, compiled, run action by action against two databases, and what it found written into an
//! output folder. Every capability is an api of `api::Api`; the window (the Tauri app) and the
//! command line are clients of it and add no logic.
//!
//! ```text
//! format, plan      the plan file (dmt.check-input/1, a pack of it) read; the plan as run and its hash
//! pack_lock         a locked pack checked: the hash of every file it holds (doc/dmt_impl_pack.md)
//! compile           the plan as run compiled: every action into its spec
//! etl, logic        the operators of a value, values compared, row filters, AND / OR / NOT
//! driver            a database reached: connections, how they authenticate, the Dataverse Web API
//! action            the actions run: batches cut, the index of a target, a batch judged row by row
//! output            the output folder: its files, written and read
//! engine            a run: actions one at a time, batches by workers, their rows merged
//! examine, export   an output folder read and held against its plan; what it found as one file
//! throughput        how much a run asks of each database at once: workers, rows a request
//! api               every capability by a name
//! demo              the demonstration: an example plan, databases simulated inside the tool (feature demo)
//! ```

pub mod action;
pub mod api;
pub mod compile;
#[cfg(feature = "demo")]
pub mod demo;
pub mod driver;
pub mod engine;
pub mod error;
pub mod etl;
pub mod examine;
pub mod export;
pub mod format;
pub mod guid;
pub mod logic;
pub mod output;
pub mod pack_lock;
pub mod plan;
pub mod throughput;
pub mod value;
