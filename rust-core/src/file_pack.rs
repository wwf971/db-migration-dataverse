//! A pack of one resource as a file (doc/dmt_impl_file.md#the-pack), written as python's
//! `dmt/file/file_pack.py` writes it (the part of it a report of an execution needs: written whole, no
//! text before it to keep).
//!
//! ```text
//! format     dmt.resource/1
//! kind       the kind of its main item; name, key: its name and the key it had where it was written
//! toolList   the tools taking it
//! written    { time, by, version, folder }: when and from what it was written (said, never followed)
//! needList   what it names outside itself, by key: [{ key, kind, name }]
//! itemList   its items, the main one first: [{ part, kind, name, lang, pathList, data }]
//! fileList   of a kind whose run folder goes with it: [{ path, size }], only a zip carries them (run/{path})
//! ```
//!
//! **Two containers of one layout**: `yaml`, one file, every item inline; `zip`, resource.yaml (the
//! manifest, each item saying its file instead of its data) and item/{part}.yaml (a reading:
//! item/{part}.json).

use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};
use dmt_base::json_text::json_text;
use dmt_base::yaml_dump::yaml_dump;
use dmt_pack::write::{ZipData, ZipEntry, zip_write};

use crate::ids::time_now;

pub const PACK_FORMAT: &str = "dmt.resource/1";
pub const MANIFEST_FILE: &str = "resource.yaml";
const ITEM_FOLDER: &str = "item";
/// what was read from a database, kept as the tool wrote it inside a zip: large, read by machines
const READING_KIND_LIST: [&str; 3] = ["table-list", "choice-list", "canvas"];
pub const HEADER: &str = "# A resource of db-migration-tool (doc/dmt_impl_file.md), an entry of a pack (doc/dmt_impl_pack.md): open the pack\n# in the app (drop it on the window), or import it: dmt file open | dmt pack import <pack>. What it names outside itself is under needList.\n";
/// the folder of a pack (zip) holding the files of the run folder of its resource
pub const RUN_FILE_FOLDER: &str = "run";
/// what of a run folder never goes into a file: who runs it now, a request to it, and the keys of the
/// target a run reads again (what a run needs, not what it found)
const RUN_FILE_SKIP: [&str; 2] = ["run.lock", "control.json"];
const RUN_FILE_SKIP_FOLDER: [&str; 1] = ["key"];
pub const CONTAINER_LIST: [&str; 2] = ["yaml", "zip"];

/// a file of a run folder going into a pack: its path in the folder (posix), its size, where it lies
pub struct RunFile {
    pub path: String,
    pub size: u64,
    pub source: PathBuf,
}

/// a path of a file carried in a pack: words of letters, digits, '.', '_', '-' joined by '/', none '.' or '..'
fn is_file_path(path: &str) -> bool {
    path.split('/').all(|part| !part.is_empty() && part != "." && part != ".." && part.chars().all(|one| one.is_ascii_alphanumeric() || "_.-".contains(one)))
}

fn run_file_walk(root: &Path, folder: &Path, relative: &str, out: &mut Vec<RunFile>) {
    let Ok(read) = std::fs::read_dir(folder) else { return };
    let (mut file_list, mut dir_list): (Vec<(String, PathBuf)>, Vec<(String, PathBuf)>) = (Vec::new(), Vec::new());
    for entry in read.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        let path = entry.path();
        if path.is_dir() {
            if !(relative.is_empty() && RUN_FILE_SKIP_FOLDER.contains(&name.as_str())) {
                dir_list.push((name, path));
            }
        } else {
            file_list.push((name, path));
        }
    }
    file_list.sort();
    dir_list.sort();
    for (name, source) in file_list {
        if (relative.is_empty() && RUN_FILE_SKIP.contains(&name.as_str())) || name.ends_with(".tmp") {
            continue;
        }
        let path = if relative.is_empty() { name } else { format!("{relative}/{name}") };
        if is_file_path(&path) {
            let size = std::fs::metadata(&source).map(|meta| meta.len()).unwrap_or(0);
            out.push(RunFile { path, size, source });
        }
    }
    for (name, path) in dir_list {
        let inner = if relative.is_empty() { name } else { format!("{relative}/{name}") };
        run_file_walk(root, &path, &inner, out);
    }
}

/// the files of a run folder that go into a file, by their path in it: the lock, a request and the keys
/// of the target left out
pub fn run_file_list(folder: &Path) -> Vec<RunFile> {
    let mut out = Vec::new();
    if folder.is_dir() {
        run_file_walk(folder, folder, "", &mut out);
    }
    out
}

/// A pack of items made here: what it is, when and from what it was written. file_list: [{ path, size }]
pub fn pack_envelope(kind: &str, name: &str, key: &str, tool_list: &[&str], item_list: Vec<Value>, folder: &str, need_list: Vec<Value>, file_list: &[RunFile]) -> Value {
    let mut out = Map::new();
    out.insert("format".into(), json!(PACK_FORMAT));
    out.insert("kind".into(), json!(kind));
    out.insert("name".into(), json!(if name.is_empty() { key } else { name }));
    out.insert("key".into(), json!(key));
    out.insert("toolList".into(), json!(tool_list));
    out.insert("written".into(), json!({ "time": time_now(), "by": "db-migration-tool", "version": crate::TOOL_VERSION, "folder": if folder.is_empty() { "real" } else { folder } }));
    out.insert("needList".into(), Value::Array(need_list));
    out.insert("itemList".into(), Value::Array(item_list));
    if !file_list.is_empty() {
        out.insert("fileList".into(), Value::Array(file_list.iter().map(|one| json!({ "path": one.path, "size": one.size })).collect()));
    }
    Value::Object(out)
}

/// the container asked for, else what the path says by its extension, else the kind's own
pub fn container_check(container: Option<&str>, path: &str, kind_container: &str) -> Result<String> {
    if let Some(container) = container.filter(|one| !one.is_empty()) {
        if !CONTAINER_LIST.contains(&container) {
            return Err(invalid(format!("a file is one of {}, not {container}", CONTAINER_LIST.join(", "))));
        }
        return Ok(container.to_string());
    }
    let lower = path.to_lowercase();
    if lower.ends_with(".zip") {
        return Ok("zip".into());
    }
    if lower.ends_with(".yaml") || lower.ends_with(".yml") {
        return Ok("yaml".into());
    }
    Ok(if kind_container.is_empty() { "yaml".into() } else { kind_container.into() })
}

pub fn extension_of(container: &str) -> &'static str {
    if container == "zip" { ".zip" } else { ".yaml" }
}

/// where an item lies in a zip: item/{kind}.yaml the main one, item/scope/ab.yaml a part, a reading as json
fn part_file(part: &str, kind: &str) -> String {
    let stem = if part.is_empty() { kind.to_string() } else { part.trim_start_matches('.').replace('.', "/") };
    format!("{ITEM_FOLDER}/{stem}{}", if READING_KIND_LIST.contains(&kind) { ".json" } else { ".yaml" })
}

/// The bytes of a file holding a pack, in a container, written whole (no text before it): `yaml` one file,
/// the header and the pack; `zip` resource.yaml, an entry per item, the files of its run folder (run_file:
/// where each file of its fileList lies)
pub fn pack_bytes_build(pack: &Value, container: &str, run_file: &[RunFile]) -> Result<Vec<u8>> {
    let file_list = pack.get("fileList").and_then(Value::as_array).cloned().unwrap_or_default();
    if container == "yaml" {
        if !file_list.is_empty() {
            let name = pack.get("name").and_then(Value::as_str).filter(|one| !one.is_empty()).unwrap_or("the resource");
            return Err(invalid(format!("{name} carries {} files of its run (every row's outcome): a YAML file holds none, so it is written as a zip", file_list.len())));
        }
        return Ok((HEADER.to_string() + &yaml_dump(pack)).into_bytes());
    }
    // the manifest: the pack but its items, each item saying its file
    let mut manifest: Map<String, Value> = pack.as_object().into_iter().flatten().filter(|(key, _)| *key != "itemList" && !key.starts_with('_')).map(|(key, value)| (key.clone(), value.clone())).collect();
    let mut said_list = Vec::new();
    let mut entry_list: Vec<ZipEntry> = Vec::new();
    for one in pack.get("itemList").and_then(Value::as_array).into_iter().flatten() {
        let name = part_file(one.get("part").and_then(Value::as_str).unwrap_or(""), one.get("kind").and_then(Value::as_str).unwrap_or(""));
        let mut said: Map<String, Value> = one.as_object().into_iter().flatten().filter(|(key, _)| *key != "data").map(|(key, value)| (key.clone(), value.clone())).collect();
        said.insert("file".into(), json!(name));
        said_list.push(Value::Object(said));
        let data = one.get("data").cloned().unwrap_or(Value::Null);
        let text = if name.ends_with(".json") { json_text(&data, Some(1), false) + "\n" } else { yaml_dump(&data) };
        entry_list.push(ZipEntry::bytes(name, text.into_bytes()));
    }
    manifest.insert("itemList".into(), Value::Array(said_list));
    entry_list.insert(0, ZipEntry::bytes(MANIFEST_FILE, (HEADER.to_string() + &yaml_dump(&Value::Object(manifest))).into_bytes()));
    for one in &file_list {
        let path = one.get("path").and_then(Value::as_str).unwrap_or("");
        let source = run_file.iter().find(|each| each.path == path).ok_or_else(|| invalid(format!("the file {path} of the pack is nowhere to read")))?;
        entry_list.push(ZipEntry { name: format!("{RUN_FILE_FOLDER}/{path}"), data: ZipData::File(source.source.clone()) });
    }
    zip_write(&entry_list)
}

/// the name of the file of a resource in a pack: resource/{kind}/{key}.zip | .yaml
pub fn resource_file_name(kind: &str, key: &str, container: &str) -> String {
    format!("resource/{kind}/{key}{}", extension_of(container))
}

/// a file written whole: to a file beside it ({path}.tmp), flushed, renamed over it
pub fn file_write_whole(path: &Path, data: &[u8]) -> Result<()> {
    use std::io::Write;
    let disk = |error: std::io::Error| crate::fileio::disk_error(path, error);
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(disk)?;
    }
    let temporary = PathBuf::from(format!("{}.tmp", path.display()));
    let written = (|| {
        let mut file = std::fs::File::create(&temporary)?;
        file.write_all(data)?;
        file.flush()?;
        file.sync_all()?;
        std::fs::rename(&temporary, path)
    })();
    if temporary.exists() {
        let _ = std::fs::remove_file(&temporary);
    }
    written.map_err(disk)
}

/// python's os.path.splitext: (stem, extension), the extension from the last dot of the name on, never a
/// dot the name begins with
pub fn splitext(text: &str) -> (&str, &str) {
    let name_start = text.rfind(['/', '\\']).map(|at| at + 1).unwrap_or(0);
    let name = &text[name_start..];
    match name.rfind('.').filter(|at| *at > 0 && !name[..*at].chars().all(|one| one == '.')) {
        Some(at) => text.split_at(name_start + at),
        None => (text, ""),
    }
}

/// the file beside another: plan.zip -> plan-back.zip
pub fn side_path(path: &Path, word: &str) -> PathBuf {
    let text = path.to_string_lossy();
    let (stem, extension) = splitext(&text);
    PathBuf::from(format!("{stem}{word}{extension}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_path_beside_another_is_named_as_python_names_it() {
        assert_eq!(side_path(Path::new("/a/plan.zip"), "-back"), PathBuf::from("/a/plan-back.zip"));
        assert_eq!(side_path(Path::new("/a.b/plan"), "-back"), PathBuf::from("/a.b/plan-back"));
        assert_eq!(side_path(Path::new("/a/.zip"), "-back"), PathBuf::from("/a/.zip-back"));
        assert_eq!(side_path(Path::new("/a/x.tar.zip"), "-back"), PathBuf::from("/a/x.tar-back.zip"));
        assert!(is_file_path("journal.jsonl") && is_file_path("outcome/a-1/b_2.json"));
        assert!(!is_file_path("../x") && !is_file_path("a/./b") && !is_file_path("a b") && !is_file_path("a//b"));
        assert_eq!(part_file("", "check-report"), "item/check-report.yaml");
        assert_eq!(part_file(".plan", "check-report-plan"), "item/plan.yaml");
        assert_eq!(part_file(".scope.ab", "scope"), "item/scope/ab.yaml");
        assert_eq!(part_file(".canvas.x", "canvas"), "item/canvas/x.json");
    }
}
