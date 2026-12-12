//! The core of the Rust version of db-migration-tool (doc/dmt_impl_rust.md#the-rust-version-of-the-app):
//! what every tool of the app stands on. Its python counterpart is `dmt/core/`, `dmt/api/registry.py`,
//! `dmt/schema/`, `dmt/run/`, `dmt/file/`, `dmt/util/` (doc/dmt_impl_rust.md#where-each-part-goes).
//!
//! ```text
//! api       the registry: every capability an api with a name, one value in, { code, message, data } out
//! (next)    project, workspace object, resources, data folders (isolation), app config, the lease of a
//!           data folder, runs of an engine (journal, lock), files and packs, Excel
//! ```

pub mod api;

pub use dmt_base::error;
// react-doc's files: the workspace object, the config object (react-doc-core-rust, doc/core_embed.md there)
use react_doc_core as _;
