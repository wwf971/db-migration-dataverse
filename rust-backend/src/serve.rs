//! `dmt serve`: the apis over http, as the python tool serves them (`dmt/api/transport.py`), and what the
//! Rust registry does not answer passed to a python `dmt serve` started beside it
//! (doc/dmt_impl_rust.md#passing-on). The pages cannot tell the two apart:
//!
//! ```text
//! POST /api/{name}     the parameters as a JSON object, X-Dmt-Token when there is a token: an api of
//!                      the Rust registry answered here, any other passed to python with its own token and
//!                      its answer given back as it came
//! GET /health          its version, its project
//! GET /tutorial/{path} a file of the static build of the tutorial, without a token (rust-core `tutorial.rs`)
//! OPTIONS              a preflight: no body
//! anything else        refused, in the one shape { code, message, data } (as python refuses it)
//! ```
//!
//! Bound to 127.0.0.1. The python backend is started first; the serve is ready (it listens, and says
//! `{"event": "ready", "port", "url"}` on the command line) once python is.

use serde_json::{Value, json};
use std::io::BufReader;
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use dmt_core::api::{ApiContext, Registry};
use dmt_core::app_instance::{AppInstance, instance_id_new};
use dmt_core::home::home_dir_default;

use crate::http::{RequestRead, answer_write, request_read, request_send};
use crate::python::{PythonBackend, PythonStart, StatusFn, backend_dir_find, python_backend_start, resource_env_list};

/// what a serve is started with
#[derive(Default)]
pub struct ServeOption {
    /// 0: a port the system gives
    pub port: u16,
    /// what it listens on: 127.0.0.1 unless said
    pub host: String,
    /// every call carries it in X-Dmt-Token (None: none is asked, as `dmt serve` without --token)
    pub token: Option<String>,
    /// the project of a call that names none
    pub project_root: Option<PathBuf>,
    /// the data folder (DMT_DATA_DIR, else ~/.config/dmt, as python's `home_dir`)
    pub data_dir: Option<PathBuf>,
    /// the folder of the python package dmt (else found: python::backend_dir_find)
    pub backend_dir: Option<PathBuf>,
    /// more of the environment of python
    pub env_list: Vec<(String, String)>,
    pub status: Option<StatusFn>,
}

/// a serve running: where it is, and the python backend beside it (ended with it)
pub struct Serve {
    pub port: u16,
    pub url: String,
    pub token: Option<String>,
    pub data_dir: PathBuf,
    /// the python it passes to: the program and its version
    pub python: String,
    /// the window it serves, registered in the data folder (`instance/{id}.json`, the lease:
    /// dmt_core::app_instance); python takes its id
    pub instance: Arc<AppInstance>,
    python_backend: Arc<Mutex<PythonBackend>>,
}

impl Serve {
    /// no window any more: the python backend ended, the registration and the leases gone
    pub fn stop(&self) {
        self.python_backend.lock().unwrap_or_else(|poison| poison.into_inner()).stop();
        dmt_core::kind_host::host_stop_all();
        self.instance.stop();
    }
}

/// python started, then the apis served; an error says why it could not start
pub fn serve_start(registry: Arc<Registry>, option: ServeOption) -> Result<Serve, String> {
    let data_dir = option.data_dir.clone().unwrap_or_else(home_dir_default);
    std::fs::create_dir_all(&data_dir).map_err(|error| format!("the data folder cannot be made: {} ({error})", data_dir.display()))?;
    let backend_dir = match option.backend_dir.clone() {
        Some(dir) => dir,
        None => backend_dir_find()?,
    };
    let instance_id = instance_id_new();
    let mut env_list = resource_env_list(&backend_dir);
    env_list.extend(option.env_list.iter().cloned());
    let python_backend = python_backend_start(&PythonStart {
        data_dir: data_dir.clone(),
        backend_dir: backend_dir.clone(),
        project_root: option.project_root.clone(),
        instance_id: instance_id.clone(),
        env_list: env_list.clone(),
        status: option.status.clone(),
    })?;
    // the hosts of the plugins (dmt_core::kind_host): the same python, in the same environment as the backend
    let mut host_env_list = vec![
        ("DMT_DATA_DIR".to_string(), data_dir.to_string_lossy().into_owned()),
        ("DMT_INSTANCE_ID".to_string(), instance_id.clone()),
        ("DMT_INSTANCE_PID".to_string(), std::process::id().to_string()),
    ];
    host_env_list.extend(env_list);
    dmt_core::kind_host::host_start_set(dmt_core::kind_host::HostStart { command: python_backend.python.command.clone(), arg_list: python_backend.python.args.clone(), backend_dir, env_list: host_env_list });
    let host = if option.host.is_empty() { "127.0.0.1".to_string() } else { option.host.clone() };
    let listener = TcpListener::bind((host.as_str(), option.port)).map_err(|error| format!("{host}:{} cannot be listened on: {error}", option.port))?;
    let port = listener.local_addr().map_err(|error| error.to_string())?.port();
    let python = python_backend.python.describe();
    let python_backend = Arc::new(Mutex::new(python_backend));
    // the window it serves: registered and beaten here, python asking the same files under the same id
    let instance = AppInstance::start(&data_dir, &instance_id);
    dmt_core::app_instance::write_guard_install(Arc::clone(&instance));
    let shared = Arc::new(Shared {
        registry,
        token: option.token.clone(),
        ctx: ApiContext { project_root: option.project_root.clone(), caller: "http".into(), home: data_dir.clone(), instance: Some(Arc::clone(&instance)) },
        python_backend: Arc::clone(&python_backend),
    });
    std::thread::Builder::new()
        .name("dmt-serve".into())
        .spawn(move || {
            for stream in listener.incoming() {
                let Ok(stream) = stream else { continue };
                let shared = Arc::clone(&shared);
                let _ = std::thread::Builder::new().name("dmt-serve-connection".into()).spawn(move || connection_serve(&shared, stream));
            }
        })
        .map_err(|error| error.to_string())?;
    Ok(Serve { port, url: format!("http://{host}:{port}"), token: option.token, data_dir, python, instance, python_backend })
}

struct Shared {
    registry: Arc<Registry>,
    token: Option<String>,
    /// what every call answered here runs in: the project of the serve, the data folder, the window
    ctx: ApiContext,
    python_backend: Arc<Mutex<PythonBackend>>,
}

impl Shared {
    /// where python listens and its token, None when it is no longer there
    fn python_at(&self) -> Option<(u16, String)> {
        let mut backend = self.python_backend.lock().unwrap_or_else(|poison| poison.into_inner());
        backend.is_running().then(|| (backend.port, backend.token.clone()))
    }
}

fn envelope(code: i64, message: impl Into<String>) -> Vec<u8> {
    serde_json::to_vec(&json!({ "code": code, "data": null, "message": message.into() })).unwrap_or_default()
}

const JSON_TYPE: &str = "application/json; charset=utf-8";

/// one connection: its requests one after the other, while the client keeps it
fn connection_serve(shared: &Shared, stream: TcpStream) {
    let _ = stream.set_nodelay(true);
    let Ok(read_half) = stream.try_clone() else { return };
    let mut reader = BufReader::new(read_half);
    let mut stream = stream;
    loop {
        let request = match request_read(&mut reader) {
            RequestRead::Request(request) => request,
            RequestRead::Closed => return,
            RequestRead::Bad(status, message) => {
                let _ = answer_write(&mut stream, status, &[("Content-Type".into(), JSON_TYPE.into())], &envelope(-1, message), false, false);
                return;
            }
        };
        let is_head = request.method == "HEAD";
        let (status, header_list, body) = request_answer(shared, &request);
        if answer_write(&mut stream, status, &header_list, &body, is_head, request.is_kept).is_err() || !request.is_kept {
            return;
        }
    }
}

type Answered = (u16, Vec<(String, String)>, Vec<u8>);

fn json_answer(status: u16, body: Vec<u8>) -> Answered {
    (status, vec![("Content-Type".into(), JSON_TYPE.into())], body)
}

fn request_answer(shared: &Shared, request: &crate::http::Request) -> Answered {
    let path = request.path();
    match request.method.as_str() {
        "OPTIONS" => (204, vec![], vec![]),
        "GET" if path == "/health" => {
            let project = shared.ctx.project_root.as_ref().map(|root| json!(root.to_string_lossy())).unwrap_or(Value::Null);
            json_answer(200, serde_json::to_vec(&json!({ "code": 0, "data": { "version": env!("CARGO_PKG_VERSION"), "project": project }, "message": "" })).unwrap_or_default())
        }
        "GET" if path.starts_with("/tutorial/") => tutorial_answer(shared, &path["/tutorial/".len()..]),
        "GET" => json_answer(404, envelope(-2, "POST /api/{name}")),
        "POST" => api_answer(shared, request),
        "PUT" | "DELETE" | "PATCH" | "HEAD" => json_answer(405, envelope(-1, format!("{} is not taken: POST /api/{{name}}, GET /health, GET /tutorial/{{path}}", request.method))),
        other => json_answer(501, envelope(-1, format!("Unsupported method ('{other}')"))),
    }
}

/// a file of the static build of the tutorial, without a token: the file itself, or this shape when there is none
fn tutorial_answer(shared: &Shared, sub_path: &str) -> Answered {
    let decoded = percent_encoding::percent_decode_str(sub_path).decode_utf8_lossy().into_owned();
    match dmt_core::tutorial::tutorial_static_get(&shared.ctx.home, &decoded) {
        Some((data, media)) => (200, vec![("Content-Type".into(), media), ("Cache-Control".into(), "no-cache".into())], data),
        None => json_answer(
            404,
            envelope(-2, format!("the tutorial has no static build holding {} (tutorial.sourceList, doc/dmt_impl_tutorial.md)", if sub_path.is_empty() { "index.html" } else { sub_path })),
        ),
    }
}

/// POST /api/{name}: checked as python checks it, then answered here or passed on
fn api_answer(shared: &Shared, request: &crate::http::Request) -> Answered {
    let path = request.path();
    let Some(name) = path.strip_prefix("/api/") else { return json_answer(404, envelope(-2, "POST /api/{name}")) };
    if let Some(token) = &shared.token {
        if request.header("X-Dmt-Token") != Some(token.as_str()) {
            return json_answer(401, envelope(-4, "the token is missing or wrong"));
        }
    }
    let param: Value = if request.body.is_empty() {
        json!({})
    } else {
        match serde_json::from_slice(&request.body) {
            Ok(value) => value,
            Err(_) => return json_answer(400, envelope(-1, "the body is not JSON")),
        }
    };
    if !param.is_object() {
        return json_answer(400, envelope(-1, "the parameters are a JSON object"));
    }
    if shared.registry.has(name) {
        let answer = shared.registry.call(name, &param, &shared.ctx);
        // a case the Rust api has not: python answers the call as it came
        if answer["code"] == json!(dmt_core::api::CODE_PASS) {
            return python_pass(shared, request, &[("Content-Type", "application/json")]);
        }
        return match serde_json::to_vec(&answer) {
            Ok(body) => json_answer(200, body),
            Err(error) => json_answer(500, envelope(-1, format!("the answer could not be written as JSON: {error}"))),
        };
    }
    python_pass(shared, request, &[("Content-Type", "application/json")])
}

/// a request passed to python as it came, with python's token; its answer given back as it came
fn python_pass(shared: &Shared, request: &crate::http::Request, header_list: &[(&str, &str)]) -> Answered {
    let Some((port, token)) = shared.python_at() else { return json_answer(502, envelope(-5, "the python backend is no longer running: start the app again")) };
    let mut header_all: Vec<(&str, &str)> = header_list.to_vec();
    header_all.push(("X-Dmt-Token", token.as_str()));
    match request_send(port, &request.method, &request.target, &header_all, &request.body) {
        Ok(answer) => {
            let kept: Vec<(String, String)> = ["Content-Type", "Cache-Control"].iter().filter_map(|key| answer.header(key).map(|value| (key.to_string(), value.to_string()))).collect();
            (answer.status, kept, answer.body)
        }
        Err(error) => json_answer(502, envelope(-5, format!("the python backend does not answer: {error}"))),
    }
}
