//! The core of the Rust version of db-migration-tool (doc/dmt_impl_rust.md#the-rust-version-of-the-app):
//! what every tool of the app stands on. Its python counterpart is `dmt/core/`, `dmt/api/registry.py`,
//! `dmt/schema/`, `dmt/run/`, `dmt/file/`, `dmt/util/` (doc/dmt_impl_rust.md#where-each-part-goes).
//!
//! ```text
//! api            the registry: every capability an api with a name, one value in, { code, message, data } out
//! api_core       the apis of the core answered here: config/*, ui-state/*, instance/*
//! api_project    home/get, home/workspace, project/init, get, update, recent/list, open, forget; doc/init, doc/server/*
//! api_resource   connection/*, database/* (but what reaches a database or reads one), pool/*
//! api_reach      what reaches a database through a connection: connection/test, a sign-in, the environments of
//!                an account, api/system/list; the message actions of a connection and of a pool
//! message        the log of what was asked and answered: message/list, note, stat, clear, send, action/list
//! hook           what the core does that names the tools above it, given by each tool: renaming its paths,
//!                the message actions it does, an option-set canvas adopted
//! rename         resource/rename: a resource given another name by its path
//! data_folder    the data folders of a workspace and its example instances: data/folder/list, example/list
//! graph          the words every graph of a tool says (the graphs are the tools')
//! app_config     the config layers of a workspace (react-doc's stack): app-config/get, set, layer/create, update
//! fileio         files written whole or not at all, as python writes them (YAML, JSON)
//! process        whether a process lives; one started apart from this one, ended with what it started
//! home           the data folder, the folder of the input workspace
//! config         config.yaml: the settings a person chooses
//! ui_state       ui-state.json: the shape the app was left in
//! app_instance   the windows of a data folder: one writes an area at a time (the lease)
//! ids            ids and times, as python gives them
//! project        a workspace's folder and file, made; the workspaces the data folder knows
//! docpage        the doc page of a workspace through react-doc's command line: made, its server started and stopped
//! tutorial       the tutorial, a doc page outside the tool: found where the configuration says, its static build served
//! workspace      the workspace object on react-doc's core: its data folders, its items read and written
//! isolation      example data relates only to itself: every write checked, a new resource's folder
//! rank           the order a person gives a list
//! resource       connections, pools, databases (what the others need of them), secrets
//! schema         the neutral form of a database schema, indexed; the active reading of a database
//! suggest        names compared, the columns of two tables matched (proposed, never decided)
//! doc_diff       two versions of a document compared: as lines (git style), its items matched one to one
//! file_kind      what each kind of resource puts into its file (FILE_KIND)
//! file_pack      a pack of one resource as a file (dmt.resource/1): one YAML file, or a zip with its run folder;
//!                built from the workspace, read, written over its text before
//! file_import    a pack of one resource written into the workspace: its key kept when free, its data folder
//! pack_entry     the base resources a pack carries: built, read, said against a workspace, taken in
//! pack_yaml      things written as YAML files of their own instead of a pack: their names, the folder written
//! yaml_text      the text of a YAML file a person may edit: react-doc's YAML utilities run, or the tool's dump
//! export_file    files written for a person to download: the export folder, a sidecar of each
//! plan           what every plan shares: its tables in versions, what it depends on, option set mappings
//! run            the engine of runs: an instance's journal, lock and state, steps and tasks, workers, the
//!                log of what the runs did
//! (next)         Excel, the example builder
//! ```

pub mod api;
pub mod api_core;
pub mod app_config;
pub mod api_project;
pub mod api_reach;
pub mod api_resource;
pub mod app_instance;
pub mod config;
pub mod connect;
pub mod data_folder;
pub mod doc_diff;
pub mod docpage;
pub mod export_file;
pub mod file_import;
pub mod file_kind;
pub mod file_pack;
pub mod fileio;
pub mod graph;
pub mod home;
pub mod hook;
pub mod ids;
pub mod isolation;
pub mod kind;
pub mod kind_declare;
pub mod kind_find;
pub mod kind_host;
pub mod kind_resource;
pub mod api_kind;
pub mod message;
pub mod pack_entry;
pub mod pack_yaml;
pub mod plan;
pub mod process;
pub mod project;
pub mod rank;
pub mod rename;
pub mod resource;
pub mod run;
pub mod schema;
pub mod scope;
pub mod suggest;
pub mod tutorial;
pub mod ui_state;
pub mod workspace;
pub mod yaml_text;

/// what a file the tool writes says wrote it (python's `dmt.__version__`)
pub const TOOL_VERSION: &str = "0.1.0";

/// the apis of the core, added to the registry of the backend
pub fn api_register(registry: &mut api::Registry) {
    api_core::api_register(registry);
    api_project::api_register(registry);
    api_resource::api_register(registry);
    api_reach::api_register(registry);
    message::api_register(registry);
    app_config::api_register(registry);
    rename::api_register(registry);
    data_folder::api_register(registry);
    api_kind::api_register(registry);
}
pub use dmt_base::error;
