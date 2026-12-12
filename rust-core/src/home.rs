//! The data folder of the tool (`dmt/core/home.py`, doc/dmt_impl_project.md#the-data-folder): what it
//! keeps for whoever uses it on this machine, outside any workspace.
//!
//! ```text
//! {data}/
//!   recent.yaml       the workspaces opened last
//!   config.yaml       application-wide settings (config.rs)
//!   ui-state.json     the shape the app was left in (ui_state.rs)
//!   instance/         the windows working on it, the lease (app_instance.rs)
//!   project/{slug}/   the workspaces made without naming a folder
//!   app-state.json    what the app keeps for itself (the python it found)
//! {data}-input/       the workspace of Migration check input (DMT_INPUT_DATA_DIR)
//! ```
//!
//! Which folder it is: DMT_DATA_DIR, else ~/.config/dmt. A transport says it once (`ApiContext.home`).

use std::path::{Path, PathBuf};

use crate::fileio::path_absolute;

/// DMT_DATA_DIR, else ~/.config/dmt (python's `home_dir`)
pub fn home_dir_default() -> PathBuf {
    match std::env::var("DMT_DATA_DIR").ok().filter(|dir| !dir.is_empty()) {
        Some(dir) => path_absolute(&dir),
        None => path_absolute("~/.config/dmt"),
    }
}

/// the workspace of Migration check input: DMT_INPUT_DATA_DIR, else beside the data folder with "-input"
/// after its name (`dmt/check_input/input_home.py` `input_dir`)
pub fn input_dir(home: &Path) -> PathBuf {
    if let Some(named) = std::env::var("DMT_INPUT_DATA_DIR").ok().filter(|dir| !dir.is_empty()) {
        return path_absolute(&named);
    }
    let text = home.to_string_lossy();
    PathBuf::from(format!("{}-input", text.trim_end_matches(['/', '\\'])))
}

/// two paths of one folder, as python compares them (normcase of abspath, no trailing separator)
pub fn path_same(one: &Path, two: &Path) -> bool {
    let text = |path: &Path| {
        let text = path_absolute(&path.to_string_lossy()).to_string_lossy().trim_end_matches(['/', '\\']).to_string();
        if cfg!(windows) { text.to_lowercase().replace('/', "\\") } else { text }
    };
    text(one) == text(two)
}
