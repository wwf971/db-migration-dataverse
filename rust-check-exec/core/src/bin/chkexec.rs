//! The command line of the core (doc/chk_impl_exec_tool.md#the-command-line): for tests and for
//! whoever develops the tool. It is a client of the apis like the window, and is not delivered.
//!
//! ```text
//! chkexec call <api> [json]                       one api called, its answer printed
//! chkexec run --plan F --source C --target C --out DIR [--version N] [--plan-id ID] [--workers N]
//!             [--secret-source key=value] [--secret-target key=value] [--export FILE] [--auto-excel] [--language ja]
//!                                                 a plan run whole, action after action
//! chkexec examine DIR                             an output folder read and held against its plan
//! chkexec export DIR [--out FILE | --out-dir DIR --separate] [--format xlsx|json] [--language ja] [--same-cell value|equal]
//!                                                 what a run found, for people; no place said: export/ of the run
//! chkexec pack-check FILE                         a pack held against its lock, as JSON (exit 1: locked and changed since)
//! chkexec folder-new DIR [--connection NAME] [--plan NAME] [--output NAME]
//!                                                 a folder for the tool prepared in DIR: its folders, its config.yaml
//! chkexec folder-sample DIR                       the same with examples in it (a plan file, two connection files)
//! chkexec serve [--port N] [--config PATH]        the apis over http, for the page in a browser (feature dev-server);
//!                                                 a config file: PATH (the file, or its folder), else CHK_CONFIG, else config.yaml beside chkexec
//! ```

use chkexec::api::Api;
use serde_json::{Value, json};
use std::time::Duration;

fn option<'a>(arg_list: &'a [String], name: &str) -> Option<&'a str> {
    arg_list.iter().position(|arg| arg == name).and_then(|position| arg_list.get(position + 1)).map(String::as_str)
}

fn option_all<'a>(arg_list: &'a [String], name: &str) -> Vec<&'a str> {
    arg_list.iter().enumerate().filter(|(_, arg)| *arg == name).filter_map(|(position, _)| arg_list.get(position + 1)).map(String::as_str).collect()
}

/// an api called; its data, or the process ended with what it refused
fn ask(api: &Api, name: &str, param: Value) -> Value {
    let answer = api.call(name, &param);
    if answer["code"] != json!(0) {
        eprintln!("{name}: {}", answer["message"].as_str().unwrap_or(""));
        std::process::exit(2);
    }
    answer["data"].clone()
}

fn absolute(path: &str) -> String {
    let path = std::path::Path::new(path);
    if path.is_absolute() { path.to_string_lossy().to_string() } else { std::env::current_dir().map(|dir| dir.join(path)).unwrap_or_else(|_| path.to_path_buf()).to_string_lossy().to_string() }
}

fn run(arg_list: &[String]) -> i32 {
    let api = Api::new();
    let need = |name: &str| option(arg_list, name).unwrap_or_else(|| {
        eprintln!("{name} is not said");
        std::process::exit(2)
    });
    let mut setup = ask(&api, "plan/open", json!({ "path": absolute(need("--plan")) }));
    if setup["plan"]["chosen"].is_null() || option(arg_list, "--version").is_some() || option(arg_list, "--plan-id").is_some() {
        let plan_list = setup["plan"]["planList"].as_array().cloned().unwrap_or_default();
        let wanted = option(arg_list, "--plan-id");
        let Some(plan) = plan_list.iter().find(|plan| wanted.is_none_or(|id| plan["id"] == json!(id))) else {
            eprintln!("the file holds no such plan");
            return 2;
        };
        let mut param = json!({ "kind": plan["kind"], "id": plan["id"] });
        if let Some(version) = option(arg_list, "--version").and_then(|said| said.parse::<u64>().ok()) {
            param["version"] = json!(version);
        }
        setup = ask(&api, "plan/choose", param);
    }
    let chosen = &setup["plan"]["chosen"];
    println!("plan      {} · version {} · {}", chosen["name"].as_str().unwrap_or(""), chosen["version"]["number"], &chosen["hash"].as_str().unwrap_or("")[..12]);
    for problem in chosen["problemList"].as_array().into_iter().flatten() {
        println!("{:9} {}: {}", problem["level"].as_str().unwrap_or(""), problem["where"].as_str().unwrap_or(""), problem["message"].as_str().unwrap_or(""));
    }
    for left_out in chosen["leftOutList"].as_array().into_iter().flatten() {
        println!("left out  {}: {}", left_out["name"].as_str().unwrap_or(""), left_out["why"].as_str().unwrap_or(""));
    }
    for side in ["source", "target"] {
        for path in option_all(arg_list, &format!("--{side}")) {
            let before: Vec<String> = setup["connectionList"].as_array().into_iter().flatten().map(|one| one["id"].as_str().unwrap_or("").to_string()).collect();
            setup = ask(&api, "connection/add", json!({ "side": side, "path": absolute(path) }));
            let id = setup["connectionList"].as_array().into_iter().flatten().map(|one| one["id"].as_str().unwrap_or("").to_string()).find(|id| !before.contains(id)).unwrap_or_default();
            let mut secret = serde_json::Map::new();
            for said in option_all(arg_list, &format!("--secret-{side}")) {
                if let Some((key, value)) = said.split_once('=') {
                    secret.insert(key.to_string(), json!(value));
                }
            }
            if !secret.is_empty() {
                setup = ask(&api, "connection/secret/set", json!({ "id": id, "secret": secret }));
            }
        }
    }
    // exactly the folder said: a run of this plan found there is gone on with
    // (the workbook of each action as it ends only when asked for: --auto-excel; --export writes one of them all)
    let mut param = json!({ "runDir": absolute(need("--out")), "autoExcel": arg_list.iter().any(|arg| arg == "--auto-excel"), "language": option(arg_list, "--language").unwrap_or("en") });
    if let Some(count) = option(arg_list, "--workers").and_then(|said| said.parse::<u64>().ok()) {
        param["workerCount"] = json!(count);
    }
    let mut state = ask(&api, "run/start", param);
    println!("run       {} in {}", state["runId"].as_str().unwrap_or(""), state["outDir"].as_str().unwrap_or(""));
    let mut is_failed = false;
    while let Some(order) = state["nextOrder"].as_u64() {
        ask(&api, "run/action/start", json!({ "order": order }));
        loop {
            std::thread::sleep(Duration::from_millis(100));
            state = ask(&api, "run/state", json!({}));
            if state["going"].is_null() {
                break;
            }
        }
        let action = &state["actionList"][order as usize - 1];
        println!(
            "{:>3} {:7} {:9} {}{}",
            order,
            action["state"].as_str().unwrap_or(""),
            match action["isClean"].as_bool() {
                Some(true) => "clean",
                Some(false) => "not clean",
                None => "",
            },
            action["name"].as_str().unwrap_or(""),
            if action["state"] == json!("done") { format!(": {}", action["summary"].as_str().unwrap_or("")) } else { format!(": {}", action["error"].as_str().unwrap_or("")) }
        );
        if action["state"] != json!("done") {
            is_failed = true;
            break;
        }
    }
    if let Some(path) = option(arg_list, "--export") {
        let format = if path.ends_with(".json") { "json" } else { "xlsx" };
        let said = ask(&api, "export", json!({ "from": "run", "format": format, "path": absolute(path), "language": option(arg_list, "--language").unwrap_or("en") }));
        println!("export    {} ({} rows that are not the same)", said["fileList"][0]["path"].as_str().unwrap_or(""), said["rowCount"]);
    }
    if is_failed {
        return 2;
    }
    println!("{}", if state["isClean"] == json!(true) { "clean: every action found its rows the same" } else { "not clean: some rows are missing or not the same" });
    if state["isClean"] == json!(true) { 0 } else { 1 }
}

#[cfg(feature = "dev-server")]
fn serve(arg_list: &[String]) -> i32 {
    let port: u16 = option(arg_list, "--port").and_then(|said| said.parse().ok()).unwrap_or(45410);
    let server = match tiny_http::Server::http(("127.0.0.1", port)) {
        Ok(server) => std::sync::Arc::new(server),
        Err(error) => {
            eprintln!("the port {port} could not be listened on: {error}");
            return 2;
        }
    };
    let api = std::sync::Arc::new(Api::new());
    // the config file, as the window finds it at launch (--config said first): the folders the tool works in
    api.config_load(chkexec::config::launch_find(option(arg_list, "--config").map(std::path::Path::new)));
    let config = api.call("config/state", &json!({}))["data"].clone();
    if !config.is_null() {
        let problem_list = config["problemList"].as_array().cloned().unwrap_or_default();
        println!("config file: {} ({})", config["file"].as_str().unwrap_or(""), if problem_list.is_empty() { "its folders are listed" } else { "wrong: nothing runs" });
        for problem in problem_list {
            println!("  {}", problem["message"].as_str().unwrap_or(""));
        }
    }
    println!("chkexec serve: http://127.0.0.1:{port}/api (POST {{ name, param }})");
    let mut worker_list = Vec::new();
    for _ in 0..4 {
        let (server, api) = (std::sync::Arc::clone(&server), std::sync::Arc::clone(&api));
        worker_list.push(std::thread::spawn(move || {
            let header = |key: &str, value: &str| tiny_http::Header::from_bytes(key.as_bytes(), value.as_bytes()).unwrap();
            loop {
                let Ok(mut request) = server.recv() else { break };
                let mut body = String::new();
                let _ = request.as_reader().read_to_string(&mut body);
                let answer = if request.method() == &tiny_http::Method::Post {
                    let said: Value = serde_json::from_str(&body).unwrap_or(Value::Null);
                    api.call(said["name"].as_str().unwrap_or(""), &said["param"]).to_string()
                } else {
                    "{}".to_string()
                };
                let response = tiny_http::Response::from_string(answer)
                    .with_header(header("Content-Type", "application/json; charset=utf-8"))
                    .with_header(header("Access-Control-Allow-Origin", "*"))
                    .with_header(header("Access-Control-Allow-Headers", "content-type"));
                let _ = request.respond(response);
            }
        }));
    }
    for worker in worker_list {
        let _ = worker.join();
    }
    0
}

#[cfg(not(feature = "dev-server"))]
fn serve(_arg_list: &[String]) -> i32 {
    eprintln!("chkexec serve is of the feature dev-server: cargo run --features dev-server --bin chkexec -- serve");
    2
}

fn main() {
    let arg_list: Vec<String> = std::env::args().skip(1).collect();
    let rest = arg_list.get(1..).unwrap_or(&[]);
    let code = match arg_list.first().map(String::as_str) {
        Some("call") => {
            let Some(name) = rest.first() else {
                eprintln!("chkexec call <api> [json]");
                std::process::exit(2)
            };
            let param: Value = rest.get(1).map(|text| serde_json::from_str(text).unwrap_or(Value::Null)).unwrap_or_else(|| json!({}));
            let answer = Api::new().call(name, &param);
            println!("{}", serde_json::to_string_pretty(&answer).unwrap_or_default());
            if answer["code"] == json!(0) { 0 } else { 2 }
        }
        Some("run") => run(rest),
        Some("examine") => {
            let Some(dir) = rest.first() else {
                eprintln!("chkexec examine DIR");
                std::process::exit(2)
            };
            let api = Api::new();
            let view = ask(&api, "examine/open", json!({ "path": absolute(dir) }));
            println!("{}", serde_json::to_string_pretty(&json!({ "plan": view["plan"], "isComplete": view["isComplete"], "isClean": view["isClean"], "count": view["count"], "integrity": view["integrity"] })).unwrap_or_default());
            if view["integrity"]["isSound"] == json!(true) { 0 } else { 1 }
        }
        Some("export") => {
            let Some(dir) = rest.first() else {
                eprintln!("chkexec export DIR [--out FILE | --out-dir DIR --separate] [--format xlsx|json] [--language ja] [--same-cell value|equal]");
                std::process::exit(2)
            };
            let api = Api::new();
            ask(&api, "examine/open", json!({ "path": absolute(dir) }));
            let is_separate = rest.iter().any(|arg| arg == "--separate");
            let out = option(rest, if is_separate { "--out-dir" } else { "--out" }).map(absolute);
            let format = option(rest, "--format").unwrap_or(if out.as_deref().is_some_and(|out| out.ends_with(".json")) { "json" } else { "xlsx" });
            let mut param = json!({ "from": "examine", "format": format, "mode": if is_separate { "separate" } else { "combined" }, "language": option(rest, "--language").unwrap_or("en") });
            if let Some(out) = out {
                param["path"] = json!(out);
            }
            if let Some(same_cell) = option(rest, "--same-cell") {
                param["sameCell"] = json!(same_cell);
            }
            let said = ask(&api, "export", param);
            println!("{}", serde_json::to_string_pretty(&said).unwrap_or_default());
            0
        }
        Some("pack-check") => {
            let Some(file) = rest.first() else {
                eprintln!("chkexec pack-check FILE");
                std::process::exit(2)
            };
            let said = ask(&Api::new(), "pack/check", json!({ "path": absolute(file) }));
            println!("{}", serde_json::to_string_pretty(&said).unwrap_or_default());
            if said["isLocked"] == json!(true) && said["isIntact"] != json!(true) { 1 } else { 0 }
        }
        Some(command @ ("folder-new" | "folder-sample")) => {
            let Some(dir) = rest.first() else {
                eprintln!("chkexec {command} DIR");
                std::process::exit(2)
            };
            let said = if command == "folder-sample" {
                ask(&Api::new(), "demo/folder-sample", json!({ "path": absolute(dir) }))
            } else {
                let mut param = json!({ "dir": absolute(dir) });
                for (name, key) in [("--connection", "connectionFolder"), ("--plan", "planFolder"), ("--output", "outputFolder")] {
                    if let Some(said) = option(rest, name) {
                        param[key] = json!(said);
                    }
                }
                ask(&Api::new(), "folder/create", param)
            };
            println!("{}", serde_json::to_string_pretty(&said).unwrap_or_default());
            println!("put MigrationCheckExec beside its config.yaml (or give the folder to chkexec serve --config): the tool lists what its folders hold");
            0
        }
        Some("serve") => serve(rest),
        _ => {
            eprintln!("chkexec call | run | examine | export | pack-check | folder-new | folder-sample | serve (doc/chk_impl_exec_tool.md#the-command-line)");
            2
        }
    };
    std::process::exit(code);
}
