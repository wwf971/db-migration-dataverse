//! Application-wide configuration (`dmt/core/config.py`, doc/dmt_impl_config.md): `config.yaml` of the
//! data folder, checked against what it may hold, declared once in `backend/dmt/core/config_setting.yaml`
//! (sections, their settings, the type and default of each), which python, the build of the app and
//! this module read. Answered with the defaults filled in; nothing is kept read: python reads the same
//! file at each use, so a setting written here is the one it uses.

use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use dmt_base::error::{Result, invalid};

use crate::fileio::{yaml_read, yaml_write_atomic};

const SETTING_TEXT: &str = include_str!("../../backend/dmt/core/config_setting.yaml");
const HEADER: &str = "Application-wide settings (doc/dmt_impl_config.md). Restart the app after changing network trust.";

/// { section: { key: { type, default, description } } }, in the order declared
fn setting_by_section() -> &'static Map<String, Value> {
    static SETTING: OnceLock<Map<String, Value>> = OnceLock::new();
    SETTING.get_or_init(|| match dmt_base::yaml::yaml_read(SETTING_TEXT) {
        Ok(Value::Object(map)) => map,
        _ => panic!("backend/dmt/core/config_setting.yaml is read"),
    })
}

fn is_path_list(value: &Value) -> bool {
    value.as_array().is_some_and(|list| list.iter().all(|one| one.as_str().is_some_and(|text| !text.trim().is_empty())))
}

/// a type of setting: whether a value is one, and what a wrong one is told
fn type_check(kind: &str, value: &Value) -> Option<&'static str> {
    match kind {
        "boolean" => (!value.is_boolean()).then_some("must be a boolean (true or false)"),
        "text" => (!value.is_string()).then_some("must be a text"),
        "path-list" => (!is_path_list(value)).then_some("must be a list of folder paths"),
        "source-list" => (!is_path_list(value)).then_some("must be a list of places: urls, folder or file paths"),
        _ => Some("is of no known type"),
    }
}

pub fn config_file(home: &Path) -> PathBuf {
    home.join("config.yaml")
}

fn validate(data: &Value) -> Result<()> {
    let Some(map) = data.as_object() else { return Err(invalid("config must be a mapping")) };
    let setting = setting_by_section();
    for (section, part) in map {
        let Some(declared) = setting.get(section) else { return Err(invalid(format!("unknown config key: {section}"))) };
        let Some(part) = part.as_object() else { return Err(invalid(format!("config.{section} must be a mapping"))) };
        for (key, value) in part {
            let Some(one) = declared.get(key) else { return Err(invalid(format!("unknown config key: {section}.{key}"))) };
            if let Some(problem) = type_check(one["type"].as_str().unwrap_or(""), value) {
                return Err(invalid(format!("config.{section}.{key} {problem}")));
            }
        }
    }
    Ok(())
}

fn read(home: &Path) -> Result<Map<String, Value>> {
    let data = yaml_read(&config_file(home))?.unwrap_or_else(|| json!({}));
    validate(&data)?;
    Ok(data.as_object().cloned().unwrap_or_default())
}

fn lock() -> std::sync::MutexGuard<'static, ()> {
    static LOCK: Mutex<()> = Mutex::new(());
    LOCK.lock().unwrap_or_else(|poison| poison.into_inner())
}

/// every setting: what the file says, else its default
pub fn config_get(home: &Path) -> Result<Value> {
    let _held = lock();
    effective(&read(home)?)
}

fn effective(data: &Map<String, Value>) -> Result<Value> {
    let mut out = Map::new();
    for (section, declared) in setting_by_section() {
        let mut part = Map::new();
        for (key, one) in declared.as_object().into_iter().flatten() {
            let value = data.get(section).and_then(|part| part.get(key)).cloned().unwrap_or_else(|| one["default"].clone());
            part.insert(key.clone(), value);
        }
        out.insert(section.clone(), Value::Object(part));
    }
    Ok(Value::Object(out))
}

/// the settings named in patch ({ section: { key: value } }) written, the others kept
pub fn config_update(home: &Path, patch: &Value) -> Result<Value> {
    validate(patch)?;
    let _held = lock();
    let mut data = read(home)?;
    for (section, part) in patch.as_object().into_iter().flatten() {
        let mut merged = data.get(section).and_then(Value::as_object).cloned().unwrap_or_default();
        for (key, value) in part.as_object().into_iter().flatten() {
            merged.insert(key.clone(), value.clone());
        }
        data.insert(section.clone(), Value::Object(merged));
    }
    yaml_write_atomic(&config_file(home), &Value::Object(data.clone()), HEADER)?;
    effective(&data)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_setting_written_keeps_the_others_and_a_wrong_one_is_refused() {
        let home = std::env::temp_dir().join(format!("dmt-core-config-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&home);
        let all = config_get(&home).unwrap();
        assert_eq!(all["network"]["trustWindowsCertificates"], json!(false));
        let after = config_update(&home, &json!({ "app": { "modeDefault": "input" } })).unwrap();
        assert_eq!(after["app"]["modeDefault"], json!("input"));
        assert_eq!(std::fs::read_to_string(config_file(&home)).unwrap(), "# Application-wide settings (doc/dmt_impl_config.md). Restart the app after changing network trust.\napp:\n  modeDefault: input\n");
        assert_eq!(config_update(&home, &json!({ "reactDoc": { "pathCandidates": [] } })).unwrap_err().message, "unknown config key: reactDoc.pathCandidates");
        assert_eq!(config_update(&home, &json!({ "reactDoc": { "pathCandidateList": [""] } })).unwrap_err().message, "config.reactDoc.pathCandidateList must be a list of folder paths");
        let _ = std::fs::remove_dir_all(&home);
    }
}
