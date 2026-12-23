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
//! export_read(project, folder, exportId, extension, name_default, missing)   { fileName, base64, mimeType, meta }
//! ```

use std::io::Write;
use std::path::PathBuf;

use base64::Engine;
use serde_json::{Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::json_text::json_text;

use crate::fileio::{disk_error, text_write_atomic};
use crate::ids::id_new;
use crate::project::Project;

const FILE_NAME_MAX: usize = 150;

pub(crate) fn is_forbidden(one: char) -> bool {
    "<>:\"/\\|?*".contains(one) || (one as u32) < 0x20
}

pub(crate) fn is_reserved(stem: &str) -> bool {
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

fn export_id_check(export_id: &str) -> Result<&str> {
    if export_id.is_empty() || !export_id.chars().all(|one| one.is_ascii_lowercase() || one.is_ascii_digit()) {
        return Err(invalid("Invalid export id"));
    }
    Ok(export_id)
}

/// a file exported before, to download: its name (the sidecar's, else name_default), its type, its bytes as
/// base64, and what its sidecar says (meta). missing: the message when it is gone
pub fn export_read(project: &Project, folder: &[&str], export_id: &str, extension: &str, name_default: &str, missing: &str) -> Result<Value> {
    let export_id = export_id_check(export_id)?;
    let path_folder = project.path(folder);
    let path = path_folder.join(format!("{export_id}{extension}"));
    if !path.is_file() {
        return Err(not_found(missing));
    }
    let data = std::fs::read(&path).map_err(|error| disk_error(&path, error))?;
    // an export from before file names could be chosen has no sidecar
    let meta = crate::fileio::yaml_read(&path_folder.join(format!("{export_id}.json")))?.filter(Value::is_object).unwrap_or_else(|| json!({}));
    let file_name = meta.get("fileName").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or_else(|| json!(name_default));
    let mime = match extension {
        ".xlsx" => "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".html" => "text/html",
        _ => "application/octet-stream",
    };
    Ok(json!({ "fileName": file_name, "base64": base64::engine::general_purpose::STANDARD.encode(data), "mimeType": mime, "meta": meta }))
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
