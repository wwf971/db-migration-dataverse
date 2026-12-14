//! The input workspace (`dmt/check_input/input_home.py`, doc/chk_impl_input.md#the-input-workspace): where
//! Migration check input keeps everything it keeps, a folder of its own apart from every workspace of the
//! tools that run something (`{data folder}-input`, or DMT_INPUT_DATA_DIR).
//!
//! It is made the first time it is asked for.

use serde_json::json;
use std::path::Path;

use dmt_base::error::{Result, refused};
use dmt_core::home::input_dir;
use dmt_core::project::{PROJECT_FILE_NAME, Project, project_init};

pub const INPUT_ROLE: &str = "check-input";
const INPUT_PROJECT_NAME: &str = "Migration check input";

/// the input workspace of a data folder, made the first time it is asked for. A folder there that is a project of
/// another role (or of none) is refused: nothing of another tool is ever taken for the input workspace
pub fn input_project(home: &Path) -> Result<Project> {
    let root = input_dir(home);
    if !root.join(PROJECT_FILE_NAME).is_file() {
        let mut project = project_init(&root, INPUT_PROJECT_NAME, "The resources written with Migration check input: sent as packs, never read where they lie by another tool.")?;
        project.update(&[("role".to_string(), json!(INPUT_ROLE))].into_iter().collect())?;
        return Ok(project);
    }
    let project = Project::open(&root)?;
    if project.role() != INPUT_ROLE {
        return Err(refused(format!(
            "{} holds a workspace that is not of Migration check input: name another folder for it (DMT_INPUT_DATA_DIR)",
            root.display()
        )));
    }
    Ok(project)
}

/// the project an api of the input resources was called on: the input workspace, or refused
pub fn input_project_check(project: Project) -> Result<Project> {
    if project.role() != INPUT_ROLE {
        return Err(refused(
            "the resources of Migration check input are kept in its own workspace alone (check-input/workspace answers it): a workspace of the other tools holds none, and takes them as a pack",
        ));
    }
    Ok(project)
}
