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

/// A run of an execution in this process, when the program was started to do it: `--dmt-run check-exec run
/// {id} --project {root}` (or mig-exec), what a detached run starts (this executable, the command line `dmt` or the
/// window). None when it was not started so. Answers the code the process ends with
pub fn run_command(arg_list: &[String]) -> Option<i32> {
    if arg_list.first().map(String::as_str) != Some("--dmt-run") {
        return None;
    }
    let option = |name: &str| arg_list.iter().position(|arg| arg == name).and_then(|at| arg_list.get(at + 1)).cloned();
    let root = option("--project").map(std::path::PathBuf::from).unwrap_or_else(|| std::env::current_dir().unwrap_or_default());
    Some(match (arg_list.get(1).map(String::as_str), arg_list.get(2).map(String::as_str), arg_list.get(3)) {
        (Some("check-exec"), Some("run"), Some(id)) => dmt_check_tool::run_here(&root, id),
        (Some("mig-exec"), Some("run"), Some(id)) => {
            let limit = option("--action-limit").and_then(|one| one.parse::<i64>().ok());
            dmt_migration::run_here(&root, id, option("--until-action").as_deref(), limit)
        }
        _ => {
            eprintln!("--dmt-run check-exec | mig-exec run <id> --project <root>");
            2
        }
    })
}

/// the registry of every tool of the app
pub fn registry() -> Registry {
    let mut registry = Registry::new();
    dmt_core::api_register(&mut registry);
    dmt_migration::api_register(&mut registry);
    dmt_check_tool::api_register(&mut registry);
    dmt_check_input::api_register(&mut registry);
    dmt_sql2fetchxml::api_register(&mut registry);
    dmt_example::api_register(&mut registry);
    registry
}
