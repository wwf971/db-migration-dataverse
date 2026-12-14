//! An instance of an example (`example-data/python/dmt_example/build.py`, doc/dmt_impl_example.md): made, removed, made again.
//!
//! ```text
//! a data folder of the workspace object   example/{instance} in its partition example: every resource of the
//!                                         instance, whatever is made from them later too
//! a folder of files of the workspace      example/{instance}/: its local databases, its documents, example.yaml (its
//!                                         type, when it was made, how, whether it was finished)
//! run data                                run/example/{instance}/: the runs of its executions
//! ```
//!
//! An instance is isolated (rust-core `isolation.rs`): its resources relate only to one another, so it is removed whole
//! at any time, whatever was changed, made or removed in it since.

use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};

use dmt_base::error::{Result, conflict, invalid, not_found};
use dmt_base::value::{py_repr, text_at, text_of, truthy};
use dmt_core::data_folder::{EXAMPLE_FILE, EXAMPLE_FOLDER, EXAMPLE_TYPE_LIST, example_dir, example_list};
use dmt_core::fileio::{yaml_read, yaml_write_atomic};
use dmt_core::ids::time_now;
use dmt_core::project::Project;
use dmt_core::resource::Store;
use dmt_core::workspace::{example_folder, example_instance_parse};

const EXAMPLE_FORMAT: &str = "dmt.example/2";
/// the ports the mock Web API of an instance is served on: a pair per instance, the first pair free
const WEBAPI_PORT_FIRST: u16 = 45201;

/// what a type makes an instance with: where its resources and its files go, how they are named. Every resource is
/// made into the data folder of the instance, or follows from what it is made from, which lies there
pub struct ExampleBuild {
    pub root: PathBuf,
    pub instance: String,
    pub type_id: String,
    pub number: i64,
    pub folder: String,
    pub short: String,
    pub label: String,
    pub is_webapi: bool,
    pub step_list: Vec<String>,
    pub out: Map<String, Value>,
    port: Option<(u16, u16)>,
}

pub fn example_type_get(type_id: &str) -> Result<&'static (&'static str, &'static str, &'static str, &'static str)> {
    EXAMPLE_TYPE_LIST.iter().find(|one| one.0 == type_id).ok_or_else(|| {
        let id_list: Vec<Value> = EXAMPLE_TYPE_LIST.iter().map(|one| json!(one.0)).collect();
        invalid(format!("no type of example {type_id}: {}", py_repr(&Value::Array(id_list))))
    })
}

impl ExampleBuild {
    fn new(project: &Project, instance: &str, type_id: &str, is_webapi: bool) -> Result<ExampleBuild> {
        let kind = example_type_get(type_id)?;
        let number = example_instance_parse(instance).and_then(|parsed| parsed["number"].as_i64()).unwrap_or(0);
        Ok(ExampleBuild {
            root: project.root.clone(),
            instance: instance.to_string(),
            type_id: type_id.to_string(),
            number,
            folder: example_folder(instance),
            short: format!("{}{number}", kind.2),
            label: format!("{} {number}", kind.1),
            is_webapi,
            step_list: Vec::new(),
            out: Map::new(),
            port: None,
        })
    }

    /// the project as it stands now (its file says its workspace object once the first resource made it)
    pub fn project(&self) -> Result<Project> {
        Project::open(&self.root)
    }

    /// the store of the workspace read now: every step reads what the steps before it wrote
    pub fn store(&self) -> Result<Store> {
        Store::open(self.project()?)
    }

    /// the name of a resource of the instance: its short label first (S1 Legacy)
    pub fn name(&self, base: &str) -> String {
        format!("{} {base}", self.short)
    }

    pub fn dir(&self, part: &[&str]) -> PathBuf {
        let mut all = vec![EXAMPLE_FOLDER, self.instance.as_str()];
        all.extend_from_slice(part);
        all.iter().fold(self.root.clone(), |path, one| path.join(one))
    }

    /// a path of the files of the instance as a resource names it: relative to the workspace
    pub fn rel(&self, part: &[&str]) -> String {
        let mut all = vec![EXAMPLE_FOLDER, self.instance.as_str()];
        all.extend_from_slice(part);
        format!("./{}", all.join("/"))
    }

    pub fn step(&mut self, what: &str, text: &str) {
        self.step_list.push(format!("{what:<13} {text}"));
    }

    /// the ports of the mock Web API of its two databases: the first pair no connection of the workspace names
    pub fn port(&mut self) -> Result<(u16, u16)> {
        if let Some(found) = self.port {
            return Ok(found);
        }
        let used = self.store()?.connection_list()?.iter().map(|one| one.get("url").filter(|said| truthy(Some(said))).map(text_of).unwrap_or_default()).collect::<Vec<_>>().join(" ");
        let mut port = WEBAPI_PORT_FIRST;
        while used.contains(&format!(":{port}")) || used.contains(&format!(":{}", port + 1)) {
            port += 2;
        }
        self.port = Some((port, port + 1));
        Ok((port, port + 1))
    }

    fn port_of(&mut self, side: &str) -> Result<u16> {
        let (source, target) = self.port()?;
        Ok(if side == "source" { source } else { target })
    }

    /// a local database of a side, its rows put in table after table
    pub fn local_database(&self, side: &str, schema: &Value, row_by_table: &[(String, Vec<Map<String, Value>>)]) -> Result<()> {
        let failed = |error: dmt_driver::DriverError| dmt_base::error::Error::new(-1, error.message);
        let store = dmt_driver::local::local_database_create(&self.dir(&["local-db", side]), schema, &Map::new()).map_err(failed)?;
        for (table, row_list) in row_by_table {
            store.bulk_insert(table, row_list).map_err(failed)?;
        }
        Ok(())
    }

    /// a connection to the local database of a side: read directly, or through the mock Web API
    pub fn connection(&mut self, side: &str, name: &str, more: &Map<String, Value>) -> Result<String> {
        let mut data = Map::new();
        data.insert("name".into(), json!(name));
        if self.is_webapi {
            let port = self.port_of(side)?;
            data.insert("method".into(), json!("webapi"));
            data.insert("url".into(), json!(format!("http://127.0.0.1:{port}")));
            data.insert("auth".into(), json!({ "kind": "none" }));
            data.insert("description".into(), json!(format!("dmt local serve {EXAMPLE_FOLDER}/{}/local-db/{side} --port {port}", self.instance)));
        } else {
            data.insert("method".into(), json!("local"));
            data.insert("url".into(), json!(self.rel(&["local-db", side])));
        }
        data.extend(more.clone());
        data.insert("partition".into(), json!(self.folder));
        let made = self.store()?.connection_create(&data)?;
        Ok(text_of(&made["id"]))
    }

    pub fn database(&self, name: &str, description: &str, connection_list: &[String]) -> Result<String> {
        let mut data = Map::new();
        data.insert("name".into(), json!(name));
        data.insert("description".into(), json!(description));
        data.insert("api".into(), json!(if self.is_webapi { "webapi" } else { "local" }));
        data.insert("connectionList".into(), json!(connection_list));
        data.insert("partition".into(), json!(self.folder));
        let made = self.store()?.database_create(&data)?;
        Ok(text_of(&made["id"]))
    }
}

fn manifest_file(project: &Project, instance: &str) -> PathBuf {
    example_dir(project, instance, &[EXAMPLE_FILE])
}

fn instance_list(project: &Project) -> Result<Vec<Value>> {
    let store = Store::open(project.clone())?;
    Ok(example_list(&store)?["instanceList"].as_array().cloned().unwrap_or_default())
}

fn instance_next(project: &Project, type_id: &str) -> Result<String> {
    let present: Vec<String> = instance_list(project)?.iter().map(|one| text_at(one, "instance").to_string()).collect();
    let mut number = 1;
    while present.contains(&format!("{type_id}-{number}")) {
        number += 1;
    }
    Ok(format!("{type_id}-{number}"))
}

/// An instance of a type of example made: every resource in its data folder, its files in example/{instance}/.
/// Answers { instance, folder, label, type, project, ... what the type made, stepList }. Made half and failing, it is
/// taken away again
pub fn example_add(project: &Project, type_id: &str, is_webapi: bool, instance: Option<&str>) -> Result<Value> {
    example_type_get(type_id)?;
    let instance = match instance.filter(|one| !one.is_empty()) {
        Some(one) => one.to_string(),
        None => instance_next(project, type_id)?,
    };
    if example_instance_parse(&instance).is_none_or(|parsed| text_at(&parsed, "type") != type_id) {
        return Err(invalid(format!("an instance of the type {type_id} is named {type_id}-{{n}}, not {instance}")));
    }
    if instance_list(project)?.iter().any(|one| text_at(one, "instance") == instance) {
        return Err(conflict(format!("the workspace holds the example {instance} already")));
    }
    let mut build = ExampleBuild::new(project, &instance, type_id, is_webapi)?;
    let dir = build.dir(&[]);
    std::fs::create_dir_all(&dir).map_err(|error| dmt_core::fileio::disk_error(&dir, error))?;
    let file = manifest_file(project, &instance);
    yaml_write_atomic(
        &file,
        &json!({ "format": EXAMPLE_FORMAT, "type": type_id, "instance": instance, "label": build.label, "timeMade": time_now(), "isWebApi": build.is_webapi, "isComplete": false }),
        "",
    )?;
    let made = (|| -> Result<()> {
        match type_id {
            "small" => crate::migration_small::build(&mut build)?,
            _ => crate::migration_medium::build(&mut build)?,
        }
        if project.role() == "check-input" {
            // in the input workspace, what Migration check input writes too: a versioned check plan of the instance's tables
            crate::check_input::input_example_build(&mut build)?;
        }
        Ok(())
    })();
    if let Err(error) = made {
        let _ = example_remove(&build.project()?, &instance);
        return Err(error);
    }
    let mut manifest = yaml_read(&file)?.and_then(|one| one.as_object().cloned()).unwrap_or_default();
    manifest.insert("isComplete".into(), json!(true));
    manifest.insert("timeComplete".into(), json!(time_now()));
    yaml_write_atomic(&file, &Value::Object(manifest), "")?;
    let mut out = Map::new();
    out.insert("instance".into(), json!(instance));
    out.insert("folder".into(), json!(build.folder));
    out.insert("label".into(), json!(build.label));
    out.insert("type".into(), json!(type_id));
    out.insert("project".into(), build.project()?.describe());
    out.extend(build.out.clone());
    out.insert("stepList".into(), json!(build.step_list));
    Ok(Value::Object(out))
}

fn example_get(project: &Project, instance: &str) -> Result<Value> {
    instance_list(project)?.into_iter().find(|one| text_at(one, "instance") == instance).ok_or_else(|| not_found(format!("the workspace holds no example {instance}")))
}

/// the executions of an instance a run goes on: what it writes would be lost
fn running_list(project: &Project, folder: &str) -> Result<Vec<String>> {
    let store = Store::open(project.clone())?;
    let mut all = dmt_migration::exec::exec_list(&store);
    all.extend(dmt_check_tool::exec::exec_list(project)?);
    Ok(all
        .iter()
        .filter(|one| truthy(one.get("isExample")) && one.get("state").and_then(Value::as_str) == Some("ongoing") && one.get("partition").and_then(Value::as_str) == Some(folder))
        .map(|one| one.get("name").filter(|said| truthy(Some(said))).or(one.get("id")).map(text_of).unwrap_or_default())
        .collect())
}

/// An instance taken away whole: its data folder (whatever was changed, made or removed in it), the folder of its
/// files, its run data, the secrets of its connections, what the entry of the object says of its databases. Refused
/// while an execution of it runs
pub fn example_remove(project: &Project, instance: &str) -> Result<Value> {
    if example_instance_parse(instance).is_none() {
        return Err(invalid(format!("an example instance is named {{type}}-{{n}} (small-1), not {instance}")));
    }
    example_get(project, instance)?;
    let folder = example_folder(instance);
    let running = running_list(project, &folder)?;
    if !running.is_empty() {
        return Err(conflict(format!("an execution of the example {instance} runs ({}): pause it first", running.join(", "))));
    }
    let mut store = Store::open(project.clone())?;
    let record_list: Vec<(String, String)> = store.workspace.records(None).iter().filter(|one| one.folder == folder).map(|one| (one.kind.clone(), one.key.clone())).collect();
    let connection_list: Vec<&String> = record_list.iter().filter(|(kind, _)| kind == "connection").map(|(_, key)| key).collect();
    let database_list: Vec<&String> = record_list.iter().filter(|(kind, _)| kind == "database").map(|(_, key)| key).collect();
    let removed = if store.workspace.reference().is_empty() { 0 } else { store.workspace.folder_clear(&folder)? };
    for rid in &connection_list {
        let file = store.secret_file(rid);
        if file.is_file() {
            std::fs::remove_file(&file).map_err(|error| dmt_core::fileio::disk_error(&file, error))?;
        }
    }
    let by_id = store.workspace.metadata()?.get("databaseById").and_then(Value::as_object).cloned().unwrap_or_default();
    let kept: Map<String, Value> = by_id.iter().filter(|(key, _)| !database_list.contains(key)).map(|(key, value)| (key.clone(), value.clone())).collect();
    if kept != by_id {
        let mut project_now = Project::open(&project.root)?;
        let mut patch = Map::new();
        patch.insert("databaseById".into(), Value::Object(kept));
        store.workspace.metadata_set(&mut project_now, &patch)?;
    }
    for side in ["source", "target"] {
        dmt_driver::local::local_store_forget(&example_dir(project, instance, &["local-db", side]));
    }
    let run_dir = project.path(&["run", EXAMPLE_FOLDER, instance]);
    for path in [&run_dir, &example_dir(project, instance, &[])] {
        if path.is_dir() {
            let _ = std::fs::remove_dir_all(path);
        }
    }
    for path in [project.path(&["run", EXAMPLE_FOLDER]), project.path(&[EXAMPLE_FOLDER])] {
        if path.is_dir() && std::fs::read_dir(&path).is_ok_and(|mut read| read.next().is_none()) {
            let _ = std::fs::remove_dir(&path);
        }
    }
    Ok(json!({ "instance": instance, "removedCount": removed }))
}

/// an instance removed and made again as it was made (its type, its API system)
pub fn example_reset(project: &Project, instance: &str) -> Result<Value> {
    let before = example_get(project, instance)?;
    if !truthy(before.get("isTypeKnown")) {
        return Err(invalid(format!("the type {} of the example {instance} is not one this version makes: remove it", text_at(&before, "type"))));
    }
    example_remove(project, instance)?;
    example_add(&Project::open(&project.root)?, text_at(&before, "type"), truthy(before.get("isWebApi")), Some(instance))
}

/// a new workspace in a folder, holding an instance of an example (the command line: dmt example create DIR)
pub fn example_create(home: &Path, folder: &Path, type_id: &str, is_webapi: bool) -> Result<Value> {
    example_type_get(type_id)?;
    let project = dmt_core::project::project_init(
        folder,
        "Example",
        "A workspace holding example data: local databases of example rows, a migration plan, an execution, a migration check plan",
    )?;
    let mut step_list = vec![format!("workspace     {}", project.root.display())];
    match dmt_core::docpage::doc_page_init(home, &project, "db-migration example") {
        Ok(_) => step_list.push(format!("doc page      {} (react-doc init page)", project.doc_dir().display())),
        // no react-doc here: the doc page is a folder the objects lie in
        Err(error) => step_list.push(format!("doc page      {} (no react-doc: {})", project.doc_dir().display(), error.message)),
    }
    let mut out = example_add(&Project::open(&project.root)?, type_id, is_webapi, None)?;
    step_list.extend(out["stepList"].as_array().into_iter().flatten().map(text_of));
    out["stepList"] = json!(step_list);
    Ok(out)
}
