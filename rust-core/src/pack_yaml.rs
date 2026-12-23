//! Things written as YAML files of their own instead of a pack (`dmt/pack/pack_yaml.py`,
//! doc/dmt_impl_pack.md#yaml-files-instead-of-a-pack): what an export chose, each thing the very file an entry of a
//! pack is (a resource of the tools: its resource file, every item inline; a resource of the input tool: its file
//! of the fixed format; a thing of a plugin: its file), written into a folder under a file name a person gives.
//! No zip is written, and no pack.yaml: a file is read again by what reads a resource file alone (a pack of one).
//!
//! ```text
//! yaml_file_name(name, fallback)      the name a file gets when none is given, from the name of its thing
//! yaml_name_list(built_list)          the file name of each thing: the one given, checked, else one made of its
//!                                     name; no two alike
//! yaml_refuse_lock(is_locked)         a lock is of a pack: refused, in words
//! yaml_files_write(project, path, built_list, is_overwrite)
//!                                     the files written into the folder, every one or none: a file there already
//!                                     is never written over unless asked
//! ```

use serde_json::{Value, json};

use dmt_base::error::{Result, conflict, invalid};
use dmt_base::value::text_of;

use crate::export_file::{file_name_check, is_forbidden, is_reserved};
use crate::file_pack::file_write_whole;
use crate::fileio::{disk_error, path_real};
use crate::project::Project;

pub const YAML_EXTENSION: &str = ".yaml";
pub const YAML_CONTAINER: &str = "yaml";
const NAME_LENGTH_MAX: usize = 100;
/// how many names a refusal says before it says how many more there are
const NAME_SAID_MAX: usize = 5;

/// a thing built to be written as a file of its own: what it is ({ type, kind, id, name }), the file name asked
/// for it (None: one made of its name), its bytes
pub struct YamlBuilt {
    pub entry_type: String,
    pub kind: String,
    pub id: String,
    pub name: String,
    pub file_name: Option<Value>,
    pub data: Vec<u8>,
}

/// the file name an entry asks for ({ fileName }): None when it says none
pub fn file_name_asked(entry: &Value) -> Option<Value> {
    entry.as_object().and_then(|map| map.get("fileName")).filter(|one| !one.is_null()).cloned()
}

/// a text made the stem of a file name: what a name cannot hold made a dash, nothing left at its ends that a file
/// name does not end with; empty when nothing is left, or the name is one Windows keeps
fn stem_of(text: &str) -> String {
    let mut out = String::new();
    let mut is_run = false;
    for one in text.chars() {
        if is_forbidden(one) {
            if !is_run {
                out.push('-');
            }
            is_run = true;
        } else {
            out.push(one);
            is_run = false;
        }
    }
    let cut: String = out.trim_matches([' ', '.', '-']).chars().take(NAME_LENGTH_MAX).collect();
    let stem = cut.trim_end_matches([' ', '.']).to_string();
    if is_reserved(&stem) { String::new() } else { stem }
}

/// the name a file gets when none is given: the name of its thing made safe as a file name, else the fallback
/// ({kind}-{id}), ending .yaml
pub fn yaml_file_name(name: &str, fallback: &str) -> String {
    let stem = Some(stem_of(name)).filter(|one| !one.is_empty()).or_else(|| Some(stem_of(fallback)).filter(|one| !one.is_empty())).unwrap_or_else(|| "resource".to_string());
    format!("{stem}{YAML_EXTENSION}")
}

/// The file name of each thing, in their order. One given is checked as every file name a person gives (.yaml
/// added when it does not end with it) and kept as it is: two alike are refused, whatever their case. One not
/// given is made of the name of the thing, a number after it when another file has that name
pub fn yaml_name_list(built_list: &[YamlBuilt]) -> Result<Vec<String>> {
    let mut out: Vec<Option<String>> = Vec::new();
    let mut taken: Vec<String> = Vec::new();
    for one in built_list {
        let is_given = match &one.file_name {
            None | Some(Value::Null) => false,
            Some(Value::String(text)) => !dmt_base::value::strip(text).is_empty(),
            Some(_) => true,
        };
        if !is_given {
            out.push(None);
            continue;
        }
        let name = file_name_check(one.file_name.as_ref(), YAML_EXTENSION, &format!("the file name of {}", one.name))?.unwrap_or_default();
        if taken.contains(&name.to_lowercase()) {
            return Err(invalid(format!("two things would be written as {name}: give each file a name of its own")));
        }
        taken.push(name.to_lowercase());
        out.push(Some(name));
    }
    for (index, one) in built_list.iter().enumerate() {
        if out[index].is_some() {
            continue;
        }
        let first = yaml_file_name(&one.name, &format!("{}-{}", one.kind, one.id));
        let stem = first[..first.len() - YAML_EXTENSION.len()].to_string();
        let mut name = first;
        let mut number = 1;
        while taken.contains(&name.to_lowercase()) {
            number += 1;
            name = format!("{stem} ({number}){YAML_EXTENSION}");
        }
        taken.push(name.to_lowercase());
        out[index] = Some(name);
    }
    Ok(out.into_iter().map(Option::unwrap_or_default).collect())
}

pub fn yaml_refuse_lock(is_locked: bool) -> Result<()> {
    if is_locked {
        return Err(invalid("YAML files are not locked: a lock is the hash of every file kept in a pack. Export a pack to lock it"));
    }
    Ok(())
}

fn names_said(name_list: &[String]) -> String {
    let said = name_list.iter().take(NAME_SAID_MAX).cloned().collect::<Vec<_>>().join(", ");
    if name_list.len() > NAME_SAID_MAX { format!("{said} and {} more", name_list.len() - NAME_SAID_MAX) } else { said }
}

/// The things built written into the folder at path, each a file of its own: { path, fileList: [{ type, kind, id,
/// name, fileName, path, size }], overwrittenList }. The folder is made when it is not there. Everything is checked
/// before anything is written, so the folder gets every file or none: no folder named, a file open here as
/// External, a folder of that name are refused; a file of that name there already is refused with the names unless
/// is_overwrite (written over then, overwrittenList saying which, nothing kept beside it)
pub fn yaml_files_write(project: &Project, path: Option<&Value>, built_list: &[YamlBuilt], is_overwrite: bool) -> Result<Value> {
    let said = path.filter(|one| !one.is_null()).map(text_of).unwrap_or_default();
    if dmt_base::value::strip(&said).is_empty() {
        return Err(invalid("YAML files are written into a folder: say which (path). A browser has none: export a pack there"));
    }
    let folder = path_real(&said);
    if folder.exists() && !folder.is_dir() {
        return Err(invalid(format!("{} is a file: YAML files are written into a folder", folder.display())));
    }
    let name_list = yaml_name_list(built_list)?;
    let target_list: Vec<std::path::PathBuf> = name_list.iter().map(|name| folder.join(name)).collect();
    let open_set: Vec<std::path::PathBuf> = crate::data_folder::registry_list(project).iter().map(|one| path_real(&text_of(&one["path"]))).collect();
    let named = |keep: &dyn Fn(&std::path::PathBuf) -> bool| -> Vec<String> { name_list.iter().zip(&target_list).filter(|(_, target)| keep(target)).map(|(name, _)| name.clone()).collect() };
    let open_list = named(&|target| open_set.contains(&path_real(&target.to_string_lossy())));
    if !open_list.is_empty() {
        let one = open_list.len() == 1;
        return Err(conflict(format!("{} of {} {} open here: close {} first, or give other file names", names_said(&open_list), folder.display(), if one { "is" } else { "are" }, if one { "it" } else { "them" })));
    }
    let folder_list = named(&|target| target.is_dir());
    if !folder_list.is_empty() {
        return Err(invalid(format!("{} of {} {}: give other file names", names_said(&folder_list), folder.display(), if folder_list.len() == 1 { "is a folder" } else { "are folders" })));
    }
    let existing_list = named(&|target| std::fs::symlink_metadata(target).is_ok());
    if !existing_list.is_empty() && !is_overwrite {
        return Err(conflict(format!(
            "{} holds {} already: nothing was written. Give other file names, choose another folder, or say to write over them",
            folder.display(),
            names_said(&existing_list)
        )));
    }
    std::fs::create_dir_all(&folder).map_err(|error| disk_error(&folder, error))?;
    let mut file_list: Vec<Value> = Vec::new();
    for ((one, name), target) in built_list.iter().zip(&name_list).zip(&target_list) {
        file_write_whole(target, &one.data)?;
        file_list.push(json!({ "type": one.entry_type, "kind": one.kind, "id": one.id, "name": one.name, "fileName": name, "path": target, "size": one.data.len() }));
    }
    Ok(json!({ "path": folder, "fileList": file_list, "overwrittenList": existing_list }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn built(name: &str, kind: &str, id: &str, file_name: Option<&str>) -> YamlBuilt {
        YamlBuilt { entry_type: "resource".into(), kind: kind.into(), id: id.into(), name: name.into(), file_name: file_name.map(|one| json!(one)), data: Vec::new() }
    }

    #[test]
    fn a_file_is_named_after_its_thing() {
        assert_eq!(yaml_file_name("Legacy: as read", "database-d1"), "Legacy- as read.yaml");
        assert_eq!(yaml_file_name(" .. ", "database-d1"), "database-d1.yaml");
        assert_eq!(yaml_file_name("CON", "connection-c1"), "connection-c1.yaml");
        assert_eq!(yaml_file_name("", ""), "resource.yaml");
    }

    #[test]
    fn names_given_are_kept_and_the_others_made_apart() {
        let list = [built("Legacy", "database", "d1", None), built("Legacy", "database", "d2", None), built("Cloud", "database", "d3", Some("legacy")), built("Other", "database", "d4", Some("  "))];
        assert_eq!(yaml_name_list(&list).unwrap(), ["Legacy (2).yaml", "Legacy (3).yaml", "legacy.yaml", "Other.yaml"]);
        let twice = [built("One", "database", "d1", Some("Same.yaml")), built("Two", "database", "d2", Some("same"))];
        assert!(yaml_name_list(&twice).unwrap_err().message.contains("two things would be written as same.yaml"));
        assert!(yaml_name_list(&[built("One", "database", "d1", Some("a/b"))]).unwrap_err().message.contains("the file name of One cannot contain"));
    }
}
