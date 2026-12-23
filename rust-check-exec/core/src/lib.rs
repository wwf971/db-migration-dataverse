//! The core of the Migration check execution tool (doc/chk_impl_exec_tool.md): a check plan file
//! read, compiled, run action by action against two databases, and what it found written into an
//! output folder. Every capability is an api of `api::Api`; the window (the Tauri app) and the
//! command line are clients of it and add no logic.
//!
//! What a check action means is not here: it is shared with every Rust program of the repository
//! (rust-common/, doc/dmt_impl_rust.md#rust-common), and named here under the names it always had, so
//! the tool, its window and its tests speak of `chkexec::compile` as before:
//!
//! ```text
//! error, value, guid    dmt-base         errors and their codes, values, GUIDs
//! format, plan          dmt-check        the plan file (dmt.check-input/1, a pack of it) read; the plan as run
//! compile, action       dmt-check        the plan compiled into actions; an action run, a batch judged row by row
//! pack_lock             dmt-pack         a locked pack checked: the hash of every file it holds
//! etl, logic            dmt-etl, -logic  the operators of a value, values compared, row filters, AND / OR / NOT
//! driver, throughput    dmt-driver       a database reached; how much a run asks of each database at once
//! ```
//!
//! Its own:
//!
//! ```text
//! output            the output folder: its files, written and read
//! engine            a run: actions one at a time, batches by workers, their rows merged
//! examine, export   an output folder read and held against its plan; what it found as one file
//! api               every capability by a name
//! config            the config file beside the executable: found at launch, the folders the tool works in
//! library           what those folders hold: every YAML file read, a connection or a plan by what it says
//! check_plan        a migration check plan as the app keeps it (a resource file), read as a plan file
//! plan_view         a plan read as the Migration check shows a plan: what its document and its scenes draw
//! connection_new    a connection made in the tool: tried, written as a connection file
//! demo              the demonstration: an example plan, databases simulated inside the tool (feature demo)
//! ```

// shared (rust-common/), under the names the tool always used
pub use dmt_base::{error, guid, value};
pub use dmt_check::{action, compile, format, plan, row};
pub use dmt_driver as driver;
pub use dmt_driver::throughput;
pub use dmt_etl as etl;
pub use dmt_logic as logic;
pub use dmt_pack as pack_lock;

// its own
pub mod api;
pub mod check_plan;
pub mod config;
pub mod connection_new;
#[cfg(feature = "demo")]
pub mod demo;
pub mod engine;
pub mod examine;
pub mod export;
pub mod library;
pub mod output;
pub mod plan_view;
