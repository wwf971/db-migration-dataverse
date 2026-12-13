//! The Rust version of SQL to FetchXML (the tool `sql2fetchxml`; doc/dmt_impl_rust.md#the-rust-version-of-the-app):
//! `dmt/sql2fetchxml/` of python (SQL translated to FetchXML, the queries kept, T-SQL texts, tsql2csharp and
//! tsql2javascript), its apis under the names the python tool gives them (`dmt/api/api_sql2fetchxml.py`), so
//! the pages (app/frontend) cannot tell the two apart.
//!
//! ```text
//! node        a node of a statement read as python's dicts are; a text said as python's repr says it
//! parse       a SELECT statement read into a tree (sql_parse.py)
//! translate   the tree written as FetchXML, with the problems of the translation (sql_translate.py)
//! lookup      what was read of a database, for the translation
//! batch       a T-SQL batch resolved down to its statement (tsql_batch.py)
//! plan        the reads and the steps of a program (tsql_plan.py)
//! convert     the pipeline of a conversion to a program; csharp, javascript: the files of the programs
//! example     the examples a text is filled with; runtime: what each conversion runs on
//! resource    the files of python's tool carried in the executable (examples, the templates of programs)
//! store       the queries kept, the T-SQL texts, their groups and trees (query_store.py, tsql_store.py)
//! graph       all of them as a graph of their own root (resource_graph.py)
//! api         every api of the tool
//! ```

pub mod api;
pub mod batch;
pub mod convert;
pub mod csharp;
pub mod example;
pub mod graph;
pub mod javascript;
pub mod lookup;
pub mod node;
pub mod parse;
pub mod plan;
pub mod resource;
pub mod runtime;
pub mod store;
pub mod translate;

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    api::api_register(registry);
}
