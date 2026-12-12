//! The Rust version of Migration check input (the tool `check-input`; doc/dmt_impl_rust.md#the-rust-version-of-the-app). It
//! ports `dmt/check_input/` (the input workspace: resources of the fixed format `dmt.check-input/1`, versioned plans, packs, its Excel workbooks), its format read by rust-common/check,
//! and offers its apis under the names the python tool gives them (`dmt/api/api_check_input.py`), so the pages
//! (app/frontend) cannot tell the two apart. Nothing of it is ported yet: every api of the tool is
//! still answered by the python backend, which rust-backend passes what it does not have.

use dmt_core::api::Registry;
// what a check action means, shared with the Migration check execution tool (rust-common/check)
use dmt_check as _;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    let _ = registry;
}
