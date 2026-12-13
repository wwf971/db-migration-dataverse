//! The input workspace (`dmt/check_input/input_home.py`, doc/chk_impl_input.md#the-input-workspace): where
//! Migration check input keeps everything it keeps, a folder of its own apart from every workspace of the
//! tools that run something (`{data folder}-input`, or DMT_INPUT_DATA_DIR).
//!
//! The first time it is asked for, the folder is made with a doc page of react-doc: python makes it (the
//! call is passed on), Rust opens it from then on.

use std::path::Path;

use dmt_base::error::{Result, refused};
use dmt_core::api::pass_on;
use dmt_core::home::input_dir;
use dmt_core::project::{PROJECT_FILE_NAME, Project};

pub const INPUT_ROLE: &str = "check-input";

/// the input workspace of a data folder; not made yet: python makes it
pub fn input_project(home: &Path) -> Result<Project> {
    let root = input_dir(home);
    if !root.join(PROJECT_FILE_NAME).is_file() {
        return Err(pass_on("the input workspace made the first time it is asked for (a doc page of react-doc)"));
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
