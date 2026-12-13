//! Files the tool writes for a person to download (doc/dmt_impl_export_file.md), as python's
//! `dmt/util/export_file.py` writes them: each export is a file of the export folder of the workspace,
//! beside a sidecar holding the name a person gave it.
//!
//! ```text
//! {project}/export/{folder}/{exportId}{extension}     the file, written whole (by rename)
//! {project}/export/{folder}/{exportId}.json           { fileName, ...what the export says of itself }
//!
//! file_name_check(name, extension, what)    the name a person chose, its extension added; None: none
//! export_write(project, folder, data, extension, meta)  -> exportId
//! ```

use std::io::Write;
use std::path::PathBuf;

use serde_json::Value;

use dmt_base::error::{Result, invalid};
use dmt_base::json_text::json_text;

use crate::fileio::{disk_error, text_write_atomic};
use crate::ids::id_new;
use crate::project::Project;

const FILE_NAME_MAX: usize = 150;

fn is_forbidden(one: char) -> bool {
    "<>:\"/\\|?*".contains(one) || (one as u32) < 0x20
}

fn is_reserved(stem: &str) -> bool {
    let word = stem.split('.').next().unwrap_or("").trim().to_uppercase();
    matches!(word.as_str(), "CON" | "PRN" | "AUX" | "NUL") || ((word.starts_with("COM") || word.starts_with("LPT")) && word.len() == 4 && ('1'..='9').contains(&word.chars().nth(3).unwrap_or('0')))
}

/// The download name a person chose, with its extension; None keeps the default. what: how the name is
/// said in the message refusing it
pub fn file_name_check(name: Option<&Value>, extension: &str, what: &str) -> Result<Option<String>> {
    let Some(name) = name.filter(|one| !one.is_null()) else { return Ok(None) };
    let Some(text) = name.as_str().filter(|one| !one.trim().is_empty()) else {
        return Err(invalid(format!("{what} must be nonempty text")));
    };
    let mut name = dmt_base::value::strip(text).to_string();
    if !name.to_lowercase().ends_with(extension) {
        name.push_str(extension);
    }
    let stem: String = name.chars().take(name.chars().count() - extension.chars().count()).collect();
    if name.chars().any(is_forbidden) || stem.is_empty() || stem.trim_end_matches([' ', '.']) != stem || is_reserved(&stem) || name.chars().count() > FILE_NAME_MAX {
        return Err(invalid(format!(
            "{what} cannot contain < > : \" / \\ | ? * or control characters, end with a dot or space, be a reserved Windows name, or exceed {FILE_NAME_MAX} characters"
        )));
    }
    Ok(Some(name))
}

/// The file of an export and its sidecar, in the export folder; the file is written whole: to a temporary
/// file, flushed to the disk, then renamed, so a file of the folder is always complete. Answers its id
pub fn export_write(project: &Project, folder: &[&str], data: &[u8], extension: &str, meta: &Value) -> Result<String> {
    let export_id = id_new();
    let path_folder = project.path(folder);
    std::fs::create_dir_all(&path_folder).map_err(|error| disk_error(&path_folder, error))?;
    text_write_atomic(&path_folder.join(format!("{export_id}.json")), &json_text(meta, Some(1), false))?;
    let path = path_folder.join(format!("{export_id}{extension}"));
    let temporary = PathBuf::from(format!("{}.tmp", path.display()));
    let written = (|| {
        let mut file = std::fs::OpenOptions::new().write(true).create_new(true).open(&temporary)?;
        file.write_all(data)?;
        file.flush()?;
        file.sync_all()?;
        std::fs::rename(&temporary, &path)
    })();
    if temporary.exists() {
        let _ = std::fs::remove_file(&temporary);
    }
    written.map_err(|error| disk_error(&path, error))?;
    Ok(export_id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_name_is_checked_as_python_checks_it() {
        assert_eq!(file_name_check(None, ".zip", "the file name").unwrap(), None);
        assert_eq!(file_name_check(Some(&json!(" one ")), ".zip", "the file name").unwrap(), Some("one.zip".into()));
        assert_eq!(file_name_check(Some(&json!("one.ZIP")), ".zip", "the file name").unwrap(), Some("one.ZIP".into()));
        assert_eq!(file_name_check(Some(&json!("a ")), ".zip", "the file name").unwrap(), Some("a.zip".into()));
        assert_eq!(file_name_check(Some(&json!("one.zip")), ".zip", "the file name").unwrap(), Some("one.zip".into()));
        for bad in ["", "  ", "a/b", "con", "COM1.x", "a.", ".zip", "b .zip"] {
            assert!(file_name_check(Some(&json!(bad)), ".zip", "the file name").is_err(), "{bad}");
        }
        assert!(file_name_check(Some(&json!(1)), ".zip", "the file name").is_err());
        assert!(file_name_check(Some(&json!("com10")), ".zip", "the file name").is_ok());
    }
}
