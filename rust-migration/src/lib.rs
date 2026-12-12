//! The Rust version of the migration (the tool `migration`; doc/dmt_impl_rust.md#the-rust-version-of-the-app). It
//! ports `dmt/mig/`, `dmt/plan/`, `dmt/scope/`, `dmt/suggest/` and the base resources it shows (API systems, connections, pools, databases: `dmt/core/resource.py`, `dmt/schema/`), with what the migration runs on (`dmt/run/`),
//! and offers its apis under the names the python tool gives them (`dmt/api/api_mig.py`, `api_resource.py`, `api_scope.py`, `api_canvas.py`, `api_pool.py`), so the pages
//! (app/frontend) cannot tell the two apart. Nothing of it is ported yet: every api of the tool is
//! still answered by the python backend, which rust-backend passes what it does not have.

use dmt_core::api::Registry;

/// the apis of the tool, added to the registry of the backend
pub fn api_register(registry: &mut Registry) {
    let _ = registry;
}
