//! Files that survive a process killed at any instant, written as the python backend writes them
//! (`dmt/util/fileio.py`): a whole file is written to a temporary file beside it, flushed, synced,
//! then renamed over the old one, so a reader sees the old file or the new one, never half of one; a
//! YAML file and a JSON file have the very text python gives them (dmt-base `yaml_dump`, `json_text`).

use serde_json::Value;
use std::io::Write;
use std::path::Path;

use dmt_base::error::{Error, Result, invalid};
use dmt_base::json_text::json_text;
use dmt_base::yaml_dump::yaml_dump;

/// a disk that refused, said with the file
pub fn disk_error(path: &Path, error: std::io::Error) -> Error {
    dmt_base::error::external(format!("{}: {error}", path.display()))
}

/// a text written whole or not at all
pub fn text_write_atomic(path: &Path, text: &str) -> Result<()> {
    bytes_write_atomic_mode(path, text.as_bytes(), None)
}

pub fn bytes_write_atomic(path: &Path, data: &[u8]) -> Result<()> {
    bytes_write_atomic_mode(path, data, None)
}

/// mode: the permissions of the file where a system has them (0o600: its owner alone reads it)
pub fn bytes_write_atomic_mode(path: &Path, data: &[u8], mode: Option<u32>) -> Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|error| disk_error(parent, error))?;
    }
    let thread = format!("{:?}", std::thread::current().id()).chars().filter(char::is_ascii_digit).collect::<String>();
    let temp = path.with_file_name(format!("{}.{}.{thread}.tmp", path.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default(), std::process::id()));
    let written = (|| {
        let mut file = std::fs::File::create(&temp)?;
        file.write_all(data)?;
        file.flush()?;
        file.sync_all()?;
        #[cfg(unix)]
        if let Some(mode) = mode {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&temp, std::fs::Permissions::from_mode(mode))?;
        }
        #[cfg(not(unix))]
        let _ = mode;
        Ok(())
    })();
    if let Err(error) = written {
        let _ = std::fs::remove_file(&temp);
        return Err(disk_error(path, error));
    }
    std::fs::rename(&temp, path).map_err(|error| {
        let _ = std::fs::remove_file(&temp);
        disk_error(path, error)
    })
}

/// json.dumps(data, ensure_ascii=False, indent=1) and a line break, as `json_write_atomic` writes it
pub fn json_write_atomic(path: &Path, data: &Value) -> Result<()> {
    text_write_atomic(path, &(json_text(data, Some(1), false) + "\n"))
}

/// the JSON of a file, None when there is none; a file that is not JSON is an error
pub fn json_read(path: &Path) -> Result<Option<Value>> {
    match std::fs::read_to_string(path) {
        Ok(text) => serde_json::from_str(&text).map(Some).map_err(|error| invalid(format!("{}: not JSON: {error}", path.display()))),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(disk_error(path, error)),
    }
}

/// a YAML file as python writes it: the lines of `header` as comments, then the data
pub fn yaml_write_atomic(path: &Path, data: &Value, header: &str) -> Result<()> {
    yaml_write_atomic_mode(path, data, header, None)
}

pub fn yaml_write_atomic_mode(path: &Path, data: &Value, header: &str, mode: Option<u32>) -> Result<()> {
    let head: String = if header.is_empty() { String::new() } else { header.lines().map(|line| if line.is_empty() { "#\n".to_string() } else { format!("# {line}\n") }).collect() };
    bytes_write_atomic_mode(path, (head + &yaml_dump(data)).as_bytes(), mode)
}

/// the data of a YAML file, None when there is none or it holds nothing
pub fn yaml_read(path: &Path) -> Result<Option<Value>> {
    match std::fs::read_to_string(path) {
        Ok(text) => {
            let value = dmt_base::yaml::yaml_read(&text).map_err(|error| invalid(format!("{}: invalid YAML: {}", path.display(), error.message.trim_start_matches("not YAML: "))))?;
            Ok(if value.is_null() { None } else { Some(value) })
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(disk_error(path, error)),
    }
}

/// the hash of a text: SHA-1 of its UTF-8, in hexadecimal (python's hash_text)
pub fn hash_text(text: &str) -> String {
    use sha1::{Digest, Sha1};
    Sha1::digest(text.as_bytes()).iter().map(|byte| format!("{byte:02x}")).collect()
}

/// a value with the keys of every mapping in it sorted, as python's sort_keys writes it
fn keys_sorted(value: &Value) -> Value {
    match value {
        Value::Object(map) => {
            let mut key_list: Vec<&String> = map.keys().collect();
            key_list.sort();
            Value::Object(key_list.into_iter().map(|key| (key.clone(), keys_sorted(&map[key]))).collect())
        }
        Value::Array(list) => Value::Array(list.iter().map(keys_sorted).collect()),
        other => other.clone(),
    }
}

/// the hash of a value as canonical JSON, as python's hash_data takes it: json.dumps(data,
/// ensure_ascii=False, sort_keys=True, separators=(',', ':')) hashed. The same data, the same hash,
/// whatever its key order, and the same hash python gives it
pub fn hash_data(data: &Value) -> String {
    hash_text(&dmt_base::json_text::json_line(&keys_sorted(data)))
}

/// an absolute path, `~` read as the home folder, the dots gone: python's abspath(expanduser(path))
pub fn path_absolute(text: &str) -> std::path::PathBuf {
    let expanded = match text.strip_prefix('~') {
        Some(rest) if rest.is_empty() || rest.starts_with('/') || rest.starts_with('\\') => {
            let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(std::path::PathBuf::from).unwrap_or_default();
            home.join(rest.trim_start_matches(['/', '\\']))
        }
        _ => std::path::PathBuf::from(text),
    };
    let joined = if expanded.is_absolute() { expanded } else { std::env::current_dir().unwrap_or_default().join(expanded) };
    let mut out = std::path::PathBuf::new();
    for part in joined.components() {
        match part {
            std::path::Component::ParentDir => {
                out.pop();
            }
            std::path::Component::CurDir => {}
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// python's realpath(expanduser(path)): absolute, and where it exists, its links followed (on Windows the
/// absolute path alone: a canonical path there begins with \\?\)
pub fn path_real(text: &str) -> std::path::PathBuf {
    let absolute = path_absolute(text);
    if cfg!(windows) {
        return absolute;
    }
    let mut rest: Vec<std::ffi::OsString> = Vec::new();
    let mut base = absolute.clone();
    loop {
        if let Ok(found) = std::fs::canonicalize(&base) {
            return rest.iter().rev().fold(found, |path, part| path.join(part));
        }
        match (base.file_name().map(|name| name.to_os_string()), base.parent().map(std::path::Path::to_path_buf)) {
            (Some(name), Some(parent)) => {
                rest.push(name);
                base = parent;
            }
            _ => return absolute,
        }
    }
}

#[cfg(test)]
mod hash_tests {
    use super::*;
    use serde_json::json;

    // python: hash_data({'b': [1, 2.5, 1e16, '日'], 'a': {'z': None, 'y': True}})
    #[test]
    fn a_value_is_hashed_as_python_hashes_it() {
        assert_eq!(hash_data(&json!({ "b": [1, 2.5, 1e16, "日"], "a": { "z": null, "y": true } })), "84d3b4ae87ae19fdbbe30c1b30ae552e98a51fdc");
    }
}
