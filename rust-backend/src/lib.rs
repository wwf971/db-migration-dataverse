//! The backend of the Rust version of db-migration-tool (doc/dmt_impl_rust.md#passing-on): the registry
//! of every tool, and the transports carrying it. The command line (`dmt call`, `dmt list`) calls the
//! registry in its own process; http (`dmt serve`, the same as the python tool's: POST /api/{name},
//! X-Dmt-Token, GET /health, GET /tutorial/{path}) carries it for the window (rust-app, which runs the
//! serve in its own process), the Electron app (DMT_BACKEND=rust), a browser and the python tests
//! (DMT_TEST_BACKEND=rust).
//!
//! **What no tool here answers yet is passed to the python backend** the serve starts beside itself:
//! the app works whole at every step of the port, and an api moves from python to Rust by being
//! registered here.
//!
//! ```text
//! http     HTTP/1.1 as the backend speaks it: a request read, an answer written, a request sent
//! python   the python of the machine found (and remembered as the Electron app remembers it), the
//!          python backend started beside this one, one window with it to the lease of the data folder
//! serve    dmt serve: the apis answered here or passed on
//! ```

use dmt_core::api::Registry;

pub mod http;
pub mod python;
pub mod serve;

/// the registry of every tool of the app
pub fn registry() -> Registry {
    let mut registry = Registry::new();
    dmt_core::api_register(&mut registry);
    dmt_migration::api_register(&mut registry);
    dmt_check_tool::api_register(&mut registry);
    dmt_check_input::api_register(&mut registry);
    dmt_sql2fetchxml::api_register(&mut registry);
    registry
}
