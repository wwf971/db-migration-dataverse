//! The Rust version of SQL to FetchXML (the tool `sql2fetchxml`; doc/dmt_impl_rust.md#the-rust-version-of-the-app). It
//! ports `dmt/sql2fetchxml/` (SQL translated to FetchXML, the queries kept, T-SQL texts, tsql2csharp and tsql2javascript),
//! and offers its apis under the names the python tool gives them (`dmt/api/api_sql2fetchxml.py`), so the pages
//! (app/frontend) cannot tell the two apart. Nothing of it is ported yet: every api of the tool is
//! still answered by the python backend, which rust-backend passes what it does not have.

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    let _ = registry;
}
