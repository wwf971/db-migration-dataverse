//! The apis of the workspaces the data folder knows, answered in Rust under the names, parameters and
//! answers of python's (`dmt/api/api_project.py`):
//!
//! ```text
//! home/get, home/workspace            the data folder: its workspaces; the one the app opens in (made when none)
//! project/init                        a new workspace in a folder, its doc page made by react-doc
//! project/get, project/update         what a workspace is: its name, its description
//! project/recent/list, project/open, project/forget    the workspaces opened last
//! doc/init, doc/server/status|start|stop   the doc page of a workspace and react-doc's server of it (docpage.rs)
//! tutorial/find                       where the tutorial is (tutorial.rs)
//! ```

use serde_json::{Map, Value, json};
use std::path::Path;

use dmt_base::error::{Result, refused};

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use crate::docpage::{DocServer, doc_page_init};
use crate::fileio::path_absolute;
use crate::project::{Project, home_project_dir, home_project_dir_new, home_project_root_list, project_init, project_of, recent_add, recent_list, recent_remove};

const INPUT_ROLE: &str = "check-input";

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 13] = [
        ApiEntry { name: "project/get", description: "what the project is", is_project: true, param_list: &[], is_open: false, call: api_project_get },
        ApiEntry { name: "project/update", description: "the name and the description of the project", is_project: true, param_list: const { &[may("name"), may("description")] }, is_open: false, call: api_project_update },
        ApiEntry { name: "project/recent/list", description: "the projects opened last", is_project: false, param_list: &[], is_open: false, call: api_project_recent_list },
        ApiEntry { name: "home/get", description: "the data folder: where it is, the projects standing in it and those opened last, the one open last first", is_project: false, param_list: &[], is_open: false, call: api_home_get },
        ApiEntry {
            name: "home/workspace",
            description: "the workspace the app works in when it starts, so nobody starts by choosing one: the one opened last, else the first standing in the data folder, else a new one made there",
            is_project: false,
            param_list: &[],
            is_open: false,
            call: api_home_workspace,
        },
        ApiEntry { name: "project/forget", description: "a project taken off the list of those opened last (its folder is left as it is)", is_project: false, param_list: const { &[need("dir")] }, is_open: false, call: api_project_forget },
        ApiEntry { name: "project/open", description: "a project opened: checked, and put first among the recent ones", is_project: false, param_list: const { &[need("dir")] }, is_open: false, call: api_project_open },
        ApiEntry {
            name: "project/init",
            description: "a new project in a folder: the project file, and its doc page through react-doc",
            is_project: false,
            param_list: const { &[may("dir"), may("name"), may("description"), may("isDocPage")] },
            is_open: false,
            call: api_project_init,
        },
        ApiEntry { name: "doc/init", description: "the doc page of the project, made by react-doc init page", is_project: true, param_list: const { &[may("title")] }, is_open: false, call: api_doc_init },
        ApiEntry { name: "doc/server/status", description: "whether the react-doc server of the doc page runs, and its url", is_project: true, param_list: &[], is_open: false, call: api_doc_server_status },
        ApiEntry { name: "doc/server/start", description: "starts react-doc dev on the doc page of the project (once), answers its url", is_project: true, param_list: const { &[may("port")] }, is_open: false, call: api_doc_server_start },
        ApiEntry { name: "doc/server/stop", description: "stops the react-doc server of the project", is_project: true, param_list: &[], is_open: false, call: api_doc_server_stop },
        ApiEntry {
            name: "tutorial/find",
            description: "where the tutorial (a doc page outside the tool) is: the first place of tutorial.sourceList that answers, the portal to show, and what was tried",
            is_project: false,
            param_list: &[],
            is_open: false,
            call: api_tutorial_find,
        },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_project_get(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    Ok(project_of(ctx.project_root.as_deref())?.describe())
}

fn api_project_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut project = project_of(ctx.project_root.as_deref())?;
    let mut patch = Map::new();
    for key in ["name", "description"] {
        if let Some(value) = param.get(key).filter(|value| !value.is_null()) {
            patch.insert(key.to_string(), value.clone());
        }
    }
    project.update(&patch)?;
    Ok(project.describe())
}

/// the workspace of a folder for a list: None when it is none; one python must adopt first passes the call on
fn listed(root: &Path) -> Result<Option<Project>> {
    match Project::open(root) {
        Ok(project) => Ok(Some(project)),
        Err(error) if crate::project::is_pass(&error) => Err(error),
        Err(_) => Ok(None),
    }
}

fn api_project_recent_list(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let mut out = Vec::new();
    for one in recent_list(&ctx.home)? {
        let root = one.get("root").and_then(Value::as_str).unwrap_or("");
        if let Some(project) = listed(Path::new(root))? {
            let mut described = project.describe();
            described["timeOpened"] = one.get("time").cloned().unwrap_or(Value::Null);
            out.push(described);
        }
    }
    Ok(json!({ "projectList": out }))
}

fn api_home_get(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let recent = recent_list(&ctx.home)?;
    let mut root_list: Vec<String> = recent.iter().filter_map(|one| one.get("root").and_then(Value::as_str).map(str::to_string)).collect();
    root_list.extend(home_project_root_list(&ctx.home).into_iter().map(|root| root.to_string_lossy().into_owned()));
    let project_dir = home_project_dir(&ctx.home);
    let (mut seen, mut out) = (Vec::<String>::new(), Vec::new());
    for root in root_list {
        let root = path_absolute(&root).to_string_lossy().into_owned();
        if seen.contains(&root) {
            continue;
        }
        seen.push(root.clone());
        if let Some(project) = listed(Path::new(&root))? {
            let time_opened = recent.iter().find(|one| one.get("root").and_then(Value::as_str) == Some(root.as_str())).and_then(|one| one.get("time").cloned()).unwrap_or(Value::Null);
            let mut described = project.describe();
            described["timeOpened"] = time_opened;
            described["isInDataDir"] = json!(project.root.parent() == Some(project_dir.as_path()));
            out.push(described);
        }
    }
    Ok(json!({ "dataDir": ctx.home, "projectDir": project_dir, "projectList": out }))
}

fn api_home_workspace(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let mut root_list: Vec<String> = recent_list(&ctx.home)?.iter().filter_map(|one| one.get("root").and_then(Value::as_str).map(str::to_string)).collect();
    root_list.extend(home_project_root_list(&ctx.home).into_iter().map(|root| root.to_string_lossy().into_owned()));
    for root in root_list {
        let Some(project) = listed(Path::new(&root))? else { continue };
        // the workspace of Migration check input is that tool's alone (check-input/workspace), never this one
        if !project.role().is_empty() {
            continue;
        }
        recent_add(&ctx.home, &project.root)?;
        return Ok(project.describe());
    }
    let project = project_init(&home_project_dir_new(&ctx.home, "workspace")?, "Workspace", "")?;
    // without react-doc here there is no doc page yet: everything else works (doc/init makes it later)
    let _ = doc_page_init(&ctx.home, &project, &project.name());
    recent_add(&ctx.home, &project.root)?;
    Ok(project.describe())
}

fn api_project_init(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let dir = text_param(param, "dir")?;
    let name = text_param(param, "name")?;
    if dir.is_empty() && name.is_empty() {
        return Err(dmt_base::error::invalid("a new project needs a name, or a folder"));
    }
    let root = if dir.is_empty() { home_project_dir_new(&ctx.home, &name)? } else { path_absolute(&dir) };
    let project = project_init(&root, &name, &text_param(param, "description")?)?;
    let mut out = json!({ "project": project.describe() });
    if param_of(param, "isDocPage").is_none_or(|said| dmt_base::value::truthy(Some(said))) {
        out["docPage"] = doc_page_init(&ctx.home, &project, &name)?;
    }
    recent_add(&ctx.home, &project.root)?;
    Ok(out)
}

fn api_doc_init(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    doc_page_init(&ctx.home, &project, &text_param(param, "title")?)
}

fn api_doc_server_status(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    Ok(DocServer::new(&ctx.home, &project).status())
}

fn api_doc_server_start(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    let port = param_of(param, "port").and_then(Value::as_u64).and_then(|one| u16::try_from(one).ok());
    DocServer::new(&ctx.home, &project).start(port)
}

fn api_doc_server_stop(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    DocServer::new(&ctx.home, &project).stop()
}

fn api_project_forget(ctx: &ApiContext, param: &Value) -> Result<Value> {
    recent_remove(&ctx.home, &path_absolute(&text_param(param, "dir")?))?;
    Ok(json!({}))
}

fn api_project_open(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = Project::open(&path_absolute(&text_param(param, "dir")?))?;
    if project.role() == INPUT_ROLE {
        return Err(refused("that folder is the workspace of Migration check input: it is opened by that tool alone, and gives what it holds as a pack"));
    }
    recent_add(&ctx.home, &project.root)?;
    Ok(project.describe())
}

fn api_tutorial_find(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    crate::tutorial::tutorial_find(&ctx.home)
}
