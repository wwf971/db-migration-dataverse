//! The Rust version of the migration check (the tool `check`; doc/dmt_impl_rust.md#the-rust-version-of-the-app). It
//! ports `dmt/check/` (check plans in the workspace, their executions, reports), running what a check action means from rust-common/check, the very code the Migration check execution tool runs,
//! and offers its apis under the names the python tool gives them (`dmt/api/api_check.py`), so the pages
//! (app/frontend) cannot tell the two apart. Nothing of it is ported yet: every api of the tool is
//! still answered by the python backend, which rust-backend passes what it does not have.

use dmt_core::api::Registry;
// what a check action means, shared with the Migration check execution tool (rust-common/check)
use dmt_check as _;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    let _ = registry;
}
