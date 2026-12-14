//! The doc page of a project, through react-doc (`dmt/docpage/bridge.py`, doc/dmt_impl_doc_page.md): made by
//! react-doc's own command line, and its development server started, found again and stopped. The tool writes the
//! objects of the doc page itself (react-doc-core); react-doc makes the page and serves it.
//!
//! ```text
//! doc_page_init(project, title)   react-doc init page {project}/doc, the packages of the objects named in its entry
//! DocServer                       react-doc dev {project}/doc, a process of its own on a port of 127.0.0.1, found
//!                                 again by doc-server.lock (status, start, stop)
//! ```
//!
//! Where react-doc is: DMT_REACT_DOC (a checkout, or the folder of an installed copy), else the first of the app's
//! configuration reactDoc.pathCandidateList (doc/dmt_impl_config.md, relative ones from the folder of the tool)
//! holding its command line, else `react-doc` on the PATH. It runs on node.

use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use dmt_base::error::{Result, external, invalid, not_found};

use crate::fileio::{json_read, json_write_atomic, path_absolute, text_write_atomic};
use crate::process::{detached_child, pid_alive, process_tree_end, process_tree_kill, windowless};
use crate::project::Project;

const DOC_ALIAS: &str = "migration";
const SERVER_LOCK: &str = "doc-server.lock";
const SERVER_LOG: &str = "doc-server.log";
const STOP_WAIT_SEC: f64 = 5.0;
const PACKAGE_LIST_TEXT: &str = "
# the packages of the objects of the workspace (db-migration-tool doc/dmt_impl_doc_page.md): the type
# db-migration.workspace of db-migration-tool (served with --package-dir naming its folder), the config
# layers of app-config, the card diagrams of cloud-dev-vis
packageList:
  - name: cloud-dev-vis
  - name: app-config
  - name: db-migration-tool
";

/// the folder of the tool: what holds its backend and its react-doc package (the checkout, or resources/ of a
/// delivered build)
pub fn tool_main_dir() -> Option<PathBuf> {
    if let Some(backend) = std::env::var_os("DMT_BACKEND_DIR").filter(|one| !one.is_empty()) {
        return PathBuf::from(backend).parent().map(Path::to_path_buf);
    }
    let exe_dir = std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_path_buf));
    if let Some(found) = exe_dir.as_ref().map(|dir| dir.join("resources")).filter(|dir| dir.join("react-doc-package").is_dir() || dir.join("backend").is_dir()) {
        return Some(found);
    }
    exe_dir
        .into_iter()
        .chain(std::env::current_dir().ok())
        .find_map(|start| start.ancestors().find(|dir| dir.join("backend").join("dmt").join("__init__.py").is_file() && dir.join("react-doc-package").is_dir()).map(Path::to_path_buf))
}

/// where react-doc may be, in order: DMT_REACT_DOC, then reactDoc.pathCandidateList of the configuration
fn react_doc_folder_list(home: &Path) -> Result<Vec<PathBuf>> {
    let mut out: Vec<PathBuf> = std::env::var_os("DMT_REACT_DOC").filter(|one| !one.is_empty()).map(|one| path_absolute(&one.to_string_lossy())).into_iter().collect();
    let config = crate::config::config_get(home)?;
    let main = tool_main_dir().unwrap_or_default();
    for one in config["reactDoc"]["pathCandidateList"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        let expanded = if one == "~" || one.starts_with("~/") || one.starts_with("~\\") { path_absolute(one) } else { PathBuf::from(one) };
        out.push(path_absolute(&main.join(expanded).to_string_lossy()));
    }
    Ok(out)
}

/// a program found on the path
fn which(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    let suffix_list: &[&str] = if cfg!(windows) { &[".exe", ".cmd", ".bat", ""] } else { &[""] };
    std::env::split_paths(&path).flat_map(|dir| suffix_list.iter().map(move |suffix| dir.join(format!("{name}{suffix}")))).find(|path| path.is_file())
}

/// the command starting react-doc's command line
fn react_doc_cli(home: &Path) -> Result<Vec<String>> {
    for one in react_doc_folder_list(home)? {
        let cli = one.join("main").join("frontend").join("cli").join("doc-cli.js");
        if cli.is_file() {
            let node = which("node").ok_or_else(|| external("react-doc needs node, which is not on the PATH"))?;
            return Ok(vec![node.to_string_lossy().into_owned(), cli.to_string_lossy().into_owned()]);
        }
    }
    if let Some(found) = which("react-doc") {
        return Ok(vec![found.to_string_lossy().into_owned()]);
    }
    Err(external("react-doc is not found: set DMT_REACT_DOC to its folder, or reactDoc.pathCandidateList in the configuration (doc/dmt_impl_config.md)"))
}

fn command_of(argv: &[String]) -> Command {
    let mut command = Command::new(&argv[0]);
    command.args(&argv[1..]);
    command
}

/// the doc page of a project: react-doc's own scaffold, then the packages in its entry
pub fn doc_page_init(home: &Path, project: &Project, title: &str) -> Result<Value> {
    let folder = project.doc_dir();
    let entry = folder.join(".doc-page").join("entry.yaml");
    // the object of a database may lie there already (the tool writes it itself): a folder is a doc page once it
    // has its entry
    if entry.is_file() {
        return Err(invalid(format!("{} is a doc page already", folder.display())));
    }
    let mut argv = react_doc_cli(home)?;
    let title = if title.is_empty() { project.name() } else { title.to_string() };
    argv.extend(["init".into(), "page".into(), folder.to_string_lossy().into_owned(), "--alias".into(), DOC_ALIAS.into(), "--title".into(), title]);
    let mut command = command_of(&argv);
    command.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    windowless(&mut command);
    let mut child = command.spawn().map_err(|error| external(format!("react-doc init failed: {error}")))?;
    // what it says read beside it, so that nothing it writes waits for a reader
    let reader = |stream: Option<Box<dyn std::io::Read + Send>>| {
        std::thread::spawn(move || {
            let mut text = String::new();
            if let Some(mut stream) = stream {
                let _ = stream.read_to_string(&mut text);
            }
            text
        })
    };
    let stdout = reader(child.stdout.take().map(|one| Box::new(one) as Box<dyn std::io::Read + Send>));
    let stderr = reader(child.stderr.take().map(|one| Box::new(one) as Box<dyn std::io::Read + Send>));
    let deadline = Instant::now() + Duration::from_secs(120);
    let status = loop {
        if let Some(status) = child.try_wait().map_err(|error| external(format!("react-doc init failed: {error}")))? {
            break status;
        }
        if Instant::now() > deadline {
            let _ = child.kill();
            return Err(external(format!("react-doc init failed: it did not end within 120 seconds: {}", argv.join(" "))));
        }
        std::thread::sleep(Duration::from_millis(50));
    };
    let stdout = stdout.join().unwrap_or_default();
    let stderr = stderr.join().unwrap_or_default();
    if !status.success() {
        let said = if stderr.trim().is_empty() { stdout.trim() } else { stderr.trim() };
        return Err(external(format!("react-doc init failed: {said}")));
    }
    let text = std::fs::read_to_string(&entry).map_err(|error| crate::fileio::disk_error(&entry, error))?;
    text_write_atomic(&entry, &format!("{}\n{PACKAGE_LIST_TEXT}", text.trim_end_matches('\n')))?;
    Ok(json!({ "dir": folder, "output": stdout }))
}

fn port_free() -> Result<u16> {
    std::net::TcpListener::bind(("127.0.0.1", 0)).and_then(|listener| listener.local_addr()).map(|address| address.port()).map_err(|error| external(format!("no port is free: {error}")))
}

/// the development server of react-doc on the doc page of a project
pub struct DocServer<'a> {
    home: &'a Path,
    project: &'a Project,
    lock_file: PathBuf,
}

impl<'a> DocServer<'a> {
    pub fn new(home: &'a Path, project: &'a Project) -> DocServer<'a> {
        DocServer { home, project, lock_file: project.path(&[SERVER_LOCK]) }
    }

    fn lock(&self) -> Option<serde_json::Map<String, Value>> {
        json_read(&self.lock_file).ok().flatten().and_then(|one| one.as_object().cloned())
    }

    fn is_alive(lock: &serde_json::Map<String, Value>) -> bool {
        lock.get("pid").and_then(Value::as_u64).is_some_and(|pid| pid_alive(pid as u32))
    }

    /// whether it runs, and whether it answers: { isRunning, isReady?, pid?, port?, url?, time? }
    pub fn status(&self) -> Value {
        let Some(lock) = self.lock().filter(Self::is_alive) else { return json!({ "isRunning": false }) };
        let url = lock.get("url").and_then(Value::as_str).unwrap_or("").to_string();
        let is_ready = reqwest::blocking::Client::builder()
            .no_proxy()
            .timeout(Duration::from_secs(2))
            .build()
            .ok()
            .and_then(|client| client.get(format!("{url}/__doc-asset/status")).send().ok())
            .is_some_and(|answer| answer.status().as_u16() == 200);
        let mut out = serde_json::Map::new();
        out.insert("isRunning".into(), json!(true));
        out.insert("isReady".into(), json!(is_ready));
        out.extend(lock);
        Value::Object(out)
    }

    /// started (once), answered when it answers
    pub fn start(&self, port: Option<u16>) -> Result<Value> {
        let found = self.status();
        if found["isRunning"] == json!(true) {
            return Ok(found);
        }
        let doc_dir = self.project.doc_dir();
        if !doc_dir.join(".doc-page").is_dir() {
            return Err(not_found(format!("the project has no doc page at {} (doc/init)", doc_dir.display())));
        }
        let port = match port.filter(|one| *one != 0) {
            Some(one) => one,
            None => port_free()?,
        };
        let package_dir = tool_main_dir().unwrap_or_default().join("react-doc-package");
        let mut argv = react_doc_cli(self.home)?;
        argv.extend([
            "dev".into(),
            doc_dir.to_string_lossy().into_owned(),
            "--alias".into(),
            DOC_ALIAS.into(),
            "--port".into(),
            port.to_string(),
            "--package-dir".into(),
            package_dir.to_string_lossy().into_owned(),
            "--no-backend".into(),
        ]);
        let log_path = self.project.path(&[SERVER_LOG]);
        let log = std::fs::OpenOptions::new().create(true).append(true).open(&log_path).map_err(|error| crate::fileio::disk_error(&log_path, error))?;
        let log_err = log.try_clone().map_err(|error| crate::fileio::disk_error(&log_path, error))?;
        let mut command = command_of(&argv);
        command.stdin(Stdio::null()).stdout(log).stderr(log_err).current_dir(&doc_dir);
        let mut child = detached_child(&mut command).map_err(|error| external(format!("react-doc dev could not be started: {error}")))?;
        // react-doc listens on localhost only (its --host would open every address)
        let time = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|one| one.as_secs_f64()).unwrap_or(0.0);
        json_write_atomic(&self.lock_file, &json!({ "pid": child.id(), "port": port, "url": format!("http://localhost:{port}"), "time": time }))?;
        let deadline = Instant::now() + Duration::from_secs(90);
        while Instant::now() < deadline {
            if let Ok(Some(status)) = child.try_wait() {
                let code = status.code().map(|one| one.to_string()).unwrap_or_else(|| "None".into());
                return Err(external(format!("react-doc dev ended at once (code {code}): see doc-server.log")));
            }
            let status = self.status();
            if status["isReady"] == json!(true) {
                return Ok(status);
            }
            std::thread::sleep(Duration::from_millis(500));
        }
        Err(external("react-doc dev did not answer within 90s: see doc-server.log"))
    }

    pub fn stop(&self) -> Result<Value> {
        if let Some(lock) = self.lock().filter(Self::is_alive) {
            if let Some(pid) = lock.get("pid").and_then(Value::as_u64).map(|pid| pid as u32) {
                process_tree_end(pid);
                // react-doc closes its server on TERM, which may never end (vite busy): ended for good after a while
                let deadline = Instant::now() + Duration::from_secs_f64(STOP_WAIT_SEC);
                while pid_alive(pid) && Instant::now() < deadline {
                    std::thread::sleep(Duration::from_millis(100));
                }
                if pid_alive(pid) {
                    process_tree_kill(pid);
                }
            }
        }
        if self.lock_file.exists() {
            std::fs::remove_file(&self.lock_file).map_err(|error| crate::fileio::disk_error(&self.lock_file, error))?;
        }
        Ok(json!({ "isRunning": false }))
    }
}
