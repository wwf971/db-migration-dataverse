//! The command line of the Rust version of db-migration-tool (doc/dmt_impl_rust.md#passing-on): a client
//! of the registry like the window.
//!
//! ```text
//! dmt call <api> [json] [--project DIR]     one api called, its answer printed
//! dmt list                                  the apis the Rust version answers itself
//! dmt --dmt-run check-exec run <id> --project DIR
//!                                           a run of an execution in this process (what a detached run is)
//! dmt serve [--port N] [--token T] [--host H] [--project DIR]
//!                                           the apis over http, as the python tool serves them, what is
//!                                           not here passed to a python backend started beside it. Says
//!                                           what the start does ({"event": "status", "step", "text"}),
//!                                           then {"event": "ready", "port", "url", "python"}, one line
//!                                           each; ends with the code 1 and the reason on its error output
//!                                           when it cannot start. The token: --token, else DMT_TOKEN
//! ```

use dmt_core::api::ApiContext;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::Arc;

fn main() {
    let arg_list: Vec<String> = std::env::args().skip(1).collect();
    if let Some(code) = dmt_backend::run_command(&arg_list) {
        std::process::exit(code);
    }
    let option = |name: &str| arg_list.iter().position(|arg| arg == name).and_then(|at| arg_list.get(at + 1)).cloned();
    let registry = dmt_backend::registry();
    let code = match arg_list.first().map(String::as_str) {
        Some("list") => {
            println!("{}", registry.describe());
            0
        }
        Some("call") => match arg_list.get(1) {
            Some(name) => {
                let param: Value = arg_list.get(2).filter(|text| !text.starts_with("--")).map(|text| serde_json::from_str(text).unwrap_or(Value::Null)).unwrap_or_else(|| json!({}));
                let ctx = ApiContext { project_root: option("--project").map(PathBuf::from), caller: "cli".into(), ..Default::default() };
                let answer = registry.call(name, &param, &ctx);
                println!("{answer}");
                if answer["code"] == json!(0) { 0 } else { 2 }
            }
            None => {
                eprintln!("dmt call <api> [json] [--project DIR]");
                2
            }
        },
        Some("serve") => serve(registry, &option),
        _ => {
            eprintln!("dmt <call | list | serve>   (the head of rust-backend/src/bin/dmt.rs says each)");
            2
        }
    };
    std::process::exit(code);
}

fn serve(registry: dmt_core::api::Registry, option: &dyn Fn(&str) -> Option<String>) -> i32 {
    let port = match option("--port").map(|text| text.parse::<u16>()) {
        None => 0,
        Some(Ok(port)) => port,
        Some(Err(_)) => {
            eprintln!("--port is a number");
            return 2;
        }
    };
    let token = option("--token").or_else(|| std::env::var("DMT_TOKEN").ok()).filter(|token| !token.is_empty());
    let status: dmt_backend::python::StatusFn = Arc::new(|step: &str, text: &str| println!("{}", json!({ "event": "status", "step": step, "text": text })));
    let serve_option = dmt_backend::serve::ServeOption {
        port,
        host: option("--host").unwrap_or_default(),
        token,
        project_root: option("--project").map(PathBuf::from),
        status: Some(status),
        ..Default::default()
    };
    match dmt_backend::serve::serve_start(Arc::new(registry), serve_option) {
        Ok(serve) => {
            println!("{}", json!({ "event": "ready", "port": serve.port, "url": serve.url, "python": serve.python }));
            // it serves until it is ended; python goes with it (it watches this process)
            loop {
                std::thread::park();
            }
        }
        Err(error) => {
            eprintln!("{error}");
            1
        }
    }
}
