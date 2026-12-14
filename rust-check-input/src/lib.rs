//! The Rust version of Migration check input (the tool `check-input`; doc/dmt_impl_rust.md#the-rust-version-of-the-app):
//! `dmt/check_input/` of python, its apis under the names the python tool gives them (`dmt/api/api_check_input.py`),
//! so the pages (app/frontend) cannot tell the two apart. Its format is read and put in its form by
//! rust-common/check (`format.rs`), shared with the Migration check execution tool.
//!
//! ```text
//! home      the input workspace: found beside the data folder, its role checked (made by python the first time)
//! store     the resources of the input workspace: a file each (input/{kind}/{id}.yaml), their order (rank.yaml)
//! version   a plan kept in versions: an item of the workspace object, its history linear; two versions compared
//! problem   what keeps a resource from being used: said, never refused
//! pack      resources chosen written as one pack, read, taken into the workspace; the base resources it carries
//! pack_main the packs of the main mode (pack/*): the same container, the resources of the tools alone
//! check_import  a pack of the tool read by the Migration check (check/input/*): its plans and actions made the
//!           check's own
//! file_external a pack opened as External (file/*): its resources worked on where the file is
//! table     tables found and copied from the databases of the input workspace as they were read; rules proposed
//! graph     the resources of the tool as a graph of /check-input, and as the tree of entries a pack is made from
//! plugin    the plugins the tool holds (plugin/*): instances, things kept as files, the resources they name, results
//! plugin_compare  the plugin Table comparison (plugin/table-compare/*): comparisons, run, their results and rows
//! plugin_query    the plugin Query (plugin/query/*): queries, run on their database as FetchXML, their results
//! plugin_entry    a thing of a plugin in a pack: written, said against the workspace, taken in
//! api       the apis
//! ```
//!
//! What python still answers (rust-backend passes it on): the Excel workbooks, the input workspace made the first
//! time, a table read from the database itself.

pub mod api;
pub mod check_import;
pub mod file_external;
pub mod graph;
pub mod home;
pub mod pack;
pub mod pack_main;
pub mod plugin;
pub mod plugin_compare;
pub mod plugin_entry;
pub mod plugin_query;
pub mod problem;
pub mod store;
pub mod table;
pub mod version;

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    api::api_register(registry);
    pack_main::api_register(registry);
    check_import::api_register(registry);
    file_external::api_register(registry);
    graph::api_register(registry);
    plugin::api_register(registry);
    plugin_compare::api_register(registry);
    plugin_query::api_register(registry);
}
