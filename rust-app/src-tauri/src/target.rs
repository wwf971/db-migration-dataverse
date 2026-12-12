//! What the executable is, and where it keeps its data (doc/dmt_impl_build.md#build-targets,
//! doc/dmt_impl_ui.md#the-data-folder): the build targets as app/app-target.yaml declares them (read into
//! the executable when it is built), the one this process is, found as the Electron app finds it
//! (app/electron/app-target.js), and the data folder, found as it finds it (app/electron/data-dir.js), so
//! the two windows of one machine share it.

use serde::Deserialize;
use std::path::{Path, PathBuf};

const TARGET_FILE_TEXT: &str = include_str!("../../../app/app-target.yaml");

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Target {
    pub id: String,
    pub name: String,
    pub exe_name: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct TargetFile {
    target_list: Vec<Target>,
}

pub fn target_list() -> Vec<Target> {
    serde_yaml::from_str::<TargetFile>(TARGET_FILE_TEXT).map(|file| file.target_list).unwrap_or_default()
}

/// which target this process is:
///
/// ```text
/// --target={id}, or DMT_TARGET     said outright: a run from the source
/// the name of the executable       Sql2FetchXml.exe is the target whose exeName is Sql2FetchXml
/// else                             the first target declared
/// ```
pub fn target_find(target_list: &[Target], arg_list: &[String], target_env: Option<String>, exe: &Path) -> Target {
    let asked = arg_list.iter().find_map(|arg| arg.strip_prefix("--target=").map(str::to_string)).filter(|id| !id.is_empty()).or(target_env.filter(|id| !id.is_empty()));
    if let Some(found) = asked.and_then(|id| target_list.iter().find(|target| target.id == id)) {
        return found.clone();
    }
    // the last part of the path, whichever system wrote it, without .exe
    let exe_text = exe.to_string_lossy().to_lowercase();
    let exe_name = exe_text.rsplit(['/', '\\']).next().unwrap_or("").trim_end_matches(".exe").to_string();
    target_list.iter().find(|target| target.exe_name.to_lowercase() == exe_name).or(target_list.first()).cloned().expect("app/app-target.yaml declares at least one target")
}

/// the data folder: DMT_DATA_DIR; else {checkout}/data when the executable lies in a checkout (a build of
/// it, or a run from the source); else, delivered, {folder of the executable}/../data on Windows (beside
/// the builds: multi/, single/, rust/ share it) and the folder of the app's data elsewhere (the place the
/// Electron app of the first target keeps it)
pub fn data_dir_resolve(exe_dir: &Path, first: &Target) -> PathBuf {
    if let Some(dir) = std::env::var_os("DMT_DATA_DIR").filter(|value| !value.is_empty()) {
        let dir = PathBuf::from(dir);
        return if dir.is_absolute() { dir } else { std::env::current_dir().unwrap_or_default().join(dir) };
    }
    if let Some(root) = dmt_backend::python::repository_root_find(exe_dir) {
        return root.join("data");
    }
    if cfg!(windows) {
        return exe_dir.parent().unwrap_or(exe_dir).join("data");
    }
    let home = std::env::var_os("HOME").map(PathBuf::from).unwrap_or_default();
    let app_data = if cfg!(target_os = "macos") { home.join("Library").join("Application Support") } else { std::env::var_os("XDG_CONFIG_HOME").map(PathBuf::from).unwrap_or_else(|| home.join(".config")) };
    app_data.join(&first.exe_name).join("data")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_target_is_found_by_the_name_of_its_executable() {
        let list = target_list();
        assert!(list.len() >= 2, "app-target.yaml is read");
        let second = &list[1];
        let exe = PathBuf::from(format!("C:\\x\\{}.exe", second.exe_name.to_uppercase()));
        assert_eq!(target_find(&list, &[], None, &exe).id, second.id);
        assert_eq!(target_find(&list, &[format!("--target={}", list[0].id)], None, &exe).id, list[0].id);
        assert_eq!(target_find(&list, &[], Some(second.id.clone()), Path::new("/x/other")).id, second.id);
        assert_eq!(target_find(&list, &[], None, Path::new("/x/other")).id, list[0].id);
    }
}
