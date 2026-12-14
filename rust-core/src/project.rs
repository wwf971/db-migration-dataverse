//! A project: the folder of one workspace (`dmt/core/project.py`, doc/dmt_impl_project.md), and the
//! workspaces the data folder knows (`dmt/core/home.py`): those opened last (`recent.yaml`) and those
//! standing in it (`project/{slug}/`).
//!
//! ```text
//! {project}/
//!   dmt-project.yaml        what the project is: name, its doc page, its workspace object
//!   doc/                    its doc page (react-doc): the workspace object, the config object
//!   secret/, run/, message/, export/, plugin/
//! ```
//!
//! A workspace kept in the layout of before (resources as files of their own, readings as folders) is
//! adopted by python when it is first met (`dmt/core/legacy_adopt.py`): a call meeting one here is
//! passed on to python (`pass_on`), which adopts it, and the next is answered here.

use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};

use dmt_base::error::{Error, Result, invalid, not_found};

use crate::api::pass_on;
use crate::fileio::{path_absolute, yaml_read, yaml_write_atomic};
use crate::ids::time_now;

pub const PROJECT_FILE_NAME: &str = "dmt-project.yaml";
const FOLDER_DOC: &str = "doc";
pub const FOLDER_HOME_PROJECT: &str = "project";
/// the layouts of before, adopted by python when met
const FOLDER_LEGACY_LIST: [&str; 7] = ["snapshot", "canvas", "connection", "database", "pool", "plan", "execution"];

const PROJECT_HEADER: &str = "The project file of db-migration-tool (doc/dmt_impl_project.md).\ndocPage: the folder of its doc page; workspaceObject: the frontend object holding every resource\n(doc/dmt_core.md#where-it-is-kept); configObject: the frontend object of the config layers.";
const RECENT_HEADER: &str = "the projects db-migration-tool opened last";
const GITIGNORE_TEXT: &str = "# what a project of db-migration-tool keeps out of git (doc/dmt_impl_project.md#what-git-keeps)
# the secrets of the connections, always
secret/
# what the tool writes while it runs
*.tmp
*.lock
# the partition real of the frontend objects: what a person made (the example stays)
**/.doc-page/object-frontend/*/item/real/
**/.doc-page/object-frontend/*/item/local/
# the files opened as External: their items while they are open, and which are (the files are the truth)
**/.doc-page/object-frontend/*/item/external/
external/
# the runs of real executions, and what was moved aside when the layout changed
run/real/
.legacy/
export/
# what the plugins keep: a person's queries, comparisons and what they answered
plugin/
";

#[derive(Debug, Clone)]
pub struct Project {
    pub root: PathBuf,
    pub file: PathBuf,
    pub data: Map<String, Value>,
}

impl Project {
    /// the project of a folder; one in a layout of before is python's to adopt first
    pub fn open(root: &Path) -> Result<Project> {
        let project = Project::read(root)?;
        if FOLDER_LEGACY_LIST.iter().any(|name| project.root.join(name).is_dir()) {
            return Err(pass_on("a workspace in a layout of before: python adopts it"));
        }
        Ok(project)
    }

    /// what its file says, without looking at its layout
    pub fn read(root: &Path) -> Result<Project> {
        let root = path_absolute(&root.to_string_lossy());
        let file = root.join(PROJECT_FILE_NAME);
        if !file.is_file() {
            return Err(not_found(format!("no project at {}: {PROJECT_FILE_NAME} is missing", root.display())));
        }
        let data = match yaml_read(&file)? {
            None => Map::new(),
            Some(Value::Object(map)) => map,
            Some(_) => return Err(invalid(format!("{} is not a mapping", file.display()))),
        };
        Ok(Project { root, file, data })
    }

    fn text(&self, key: &str) -> String {
        match self.data.get(key) {
            None | Some(Value::Null) => String::new(),
            Some(value) if !dmt_base::value::truthy(Some(value)) => String::new(),
            Some(value) => dmt_base::value::text_of(value),
        }
    }

    pub fn id(&self) -> String {
        self.text("id")
    }

    pub fn name(&self) -> String {
        let name = self.text("name");
        if name.is_empty() { self.root.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default() } else { name }
    }

    pub fn doc_dir(&self) -> PathBuf {
        let said = self.text("docPage");
        let joined = self.root.join(if said.is_empty() { FOLDER_DOC.to_string() } else { said });
        path_absolute(&joined.to_string_lossy())
    }

    pub fn role(&self) -> String {
        self.text("role")
    }

    pub fn path(&self, part_list: &[&str]) -> PathBuf {
        part_list.iter().fold(self.root.clone(), |path, part| path.join(part))
    }

    /// what the file says changed: a value null removes its key, the others are written as they come
    pub fn update(&mut self, patch: &Map<String, Value>) -> Result<()> {
        let mut data = self.data.clone();
        for (key, value) in patch {
            if value.is_null() {
                data.remove(key);
            } else {
                data.insert(key.clone(), value.clone());
            }
        }
        yaml_write_atomic(&self.file, &Value::Object(data.clone()), PROJECT_HEADER)?;
        self.data = data;
        Ok(())
    }

    pub fn describe(&self) -> Value {
        let said = |key: &str| self.data.get(key).filter(|value| dmt_base::value::truthy(Some(value))).cloned().unwrap_or_else(|| json!(""));
        json!({
            "id": self.id(), "name": self.name(), "root": self.root, "docPage": self.doc_dir(),
            "workspaceObject": said("workspaceObject"), "configObject": said("configObject"),
            "description": said("description"), "timeCreated": self.data.get("timeCreated").cloned().unwrap_or(Value::Null),
        })
    }
}

/// the project of a call: the one it names, else the one holding the current folder
/// a new project: its file and its .gitignore; the doc page is made by the doc page layer (docpage.rs)
pub fn project_init(root: &Path, name: &str, description: &str) -> Result<Project> {
    let root = path_absolute(&root.to_string_lossy());
    let file = root.join(PROJECT_FILE_NAME);
    if file.exists() {
        return Err(invalid(format!("{} is a project already", root.display())));
    }
    std::fs::create_dir_all(&root).map_err(|error| crate::fileio::disk_error(&root, error))?;
    let name = if name.is_empty() { root.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default() } else { name.to_string() };
    let data = json!({ "id": crate::ids::id_new(), "name": name, "description": description, "docPage": format!("./{FOLDER_DOC}"), "timeCreated": time_now() });
    yaml_write_atomic(&file, &data, PROJECT_HEADER)?;
    let gitignore = root.join(".gitignore");
    if !gitignore.exists() {
        crate::fileio::text_write_atomic(&gitignore, GITIGNORE_TEXT)?;
    }
    Project::read(&root)
}

/// a folder of the data folder for a new project of this name: its slug, which must be free
pub fn home_project_dir_new(home: &Path, name: &str) -> Result<PathBuf> {
    let path = home_project_dir(home).join(crate::ids::slug_from(name, "project"));
    if path.exists() {
        return Err(dmt_base::error::conflict(format!(
            "the data folder has a project folder {} already: give another name, or a folder",
            path.file_name().map(|one| one.to_string_lossy().into_owned()).unwrap_or_default()
        )));
    }
    Ok(path)
}

pub fn project_of(root: Option<&Path>) -> Result<Project> {
    let root = match root {
        Some(root) => root.to_path_buf(),
        None => project_find(&std::env::current_dir().unwrap_or_default()).ok_or_else(|| not_found("no project: name one (project) or call from inside its folder"))?,
    };
    Project::open(&root)
}

/// the project holding a folder: the folder itself or the nearest one above with a project file
pub fn project_find(start: &Path) -> Option<PathBuf> {
    path_absolute(&start.to_string_lossy()).ancestors().find(|dir| dir.join(PROJECT_FILE_NAME).is_file()).map(Path::to_path_buf)
}

// ---------- the data folder: the workspaces it knows

pub fn home_project_dir(home: &Path) -> PathBuf {
    home.join(FOLDER_HOME_PROJECT)
}

fn recent_file(home: &Path) -> PathBuf {
    home.join("recent.yaml")
}

/// the workspaces opened last, the first being the one open when the app closed: those still there
pub fn recent_list(home: &Path) -> Result<Vec<Map<String, Value>>> {
    let data = yaml_read(&recent_file(home))?.unwrap_or_else(|| json!({}));
    let list = data.get("projectList").and_then(Value::as_array).cloned().unwrap_or_default();
    Ok(list
        .into_iter()
        .filter_map(|one| one.as_object().cloned())
        .filter(|one| Path::new(one.get("root").and_then(Value::as_str).unwrap_or("")).join(PROJECT_FILE_NAME).is_file())
        .collect())
}

/// a workspace put first among those opened last (twenty are kept)
pub fn recent_add(home: &Path, root: &Path) -> Result<()> {
    let root = path_absolute(&root.to_string_lossy()).to_string_lossy().into_owned();
    let mut list: Vec<Value> = recent_list(home)?.into_iter().filter(|one| one.get("root").and_then(Value::as_str) != Some(root.as_str())).map(Value::Object).collect();
    list.insert(0, json!({ "root": root, "time": time_now() }));
    list.truncate(20);
    yaml_write_atomic(&recent_file(home), &json!({ "projectList": list }), RECENT_HEADER)
}

pub fn recent_remove(home: &Path, root: &Path) -> Result<()> {
    let root = path_absolute(&root.to_string_lossy()).to_string_lossy().into_owned();
    let list: Vec<Value> = recent_list(home)?.into_iter().filter(|one| one.get("root").and_then(Value::as_str) != Some(root.as_str())).map(Value::Object).collect();
    yaml_write_atomic(&recent_file(home), &json!({ "projectList": list }), RECENT_HEADER)
}

/// the workspaces standing in the data folder, whether opened before or not, by the names of their folders
pub fn home_project_root_list(home: &Path) -> Vec<PathBuf> {
    let folder = home_project_dir(home);
    let Ok(read) = std::fs::read_dir(&folder) else { return Vec::new() };
    let mut name_list: Vec<String> = read.flatten().map(|entry| entry.file_name().to_string_lossy().into_owned()).collect();
    name_list.sort();
    name_list.into_iter().map(|name| folder.join(name)).filter(|dir| dir.join(PROJECT_FILE_NAME).is_file()).collect()
}

/// whether an error is the one saying the call is python's
pub fn is_pass(error: &Error) -> bool {
    error.code == crate::api::CODE_PASS
}
