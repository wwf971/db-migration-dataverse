//! A pack read, locked and copied unlocked (doc/dmt_impl_pack.md), as python's `dmt/pack/pack_container.py`
//! does it: what any tool reading a pack needs before it knows what an entry holds.
//!
//! ```text
//! zip_file_list(data, what)        [(path, bytes)] of a zip in the order they lie, its folders left out; refused
//!                                  when it is no zip or names a place outside itself
//! is_pack(data)                    whether bytes are a pack: a zip holding pack.yaml
//! format_check(manifest, what)     what pack.yaml says, its format checked: (manifest, isLegacy)
//! manifest_of(data, what)          the manifest of a pack, read and checked
//! integrity_said(data, what)       { isLocked, packHash, … } of a pack (lib.rs, said as the apis say it)
//! pack_lock(data, what, mark)      an unlocked pack locked: lock said in pack.yaml, lock.yaml last
//! pack_unlocked_copy(…)            the same entries, unlocked, saying what it was copied from
//! pack_path_of(path)               the path a pack is written to: a zip, whatever was asked
//! ```

use serde_json::{Map, Value, json};
use std::io::{Cursor, Read};
use std::path::{Path, PathBuf};

use dmt_base::error::{Result, invalid};
use dmt_base::value::{text_of, truthy};
use dmt_base::yaml_dump::yaml_dump;

use crate::write::{EXTENSION, HEADER, PACK_FORMAT, ZipEntry, comment, pack_zip_write, zip_write};
use crate::{FileHash, LOCK_NAME, MANIFEST_NAME, integrity_of};

const ENTRY_COUNT_MAX: usize = 20000;
const MANIFEST_SIZE_MAX: usize = 32 * 1024 * 1024;
pub const PACK_FORMAT_PREFIX: &str = "dmt.pack/";
const PACK_FORMAT_NUMBER: i64 = 1;
/// a pack written before every tool wrote one: the same layout (doc/dmt_impl_pack.md#files-of-earlier-versions)
pub const LEGACY_PREFIX: &str = "dmt.check-input-pack/";

fn no_pack(what: &str) -> dmt_base::error::Error {
    invalid(format!("{what} is no pack: a pack is a zip"))
}

/// the files of a zip ([(path, bytes)], in the order they lie), its folders left out; refused when it is no
/// zip, or names a place outside itself
pub fn zip_file_list(data: &[u8], what: &str) -> Result<Vec<(String, Vec<u8>)>> {
    let mut archive = zip::ZipArchive::new(Cursor::new(data)).map_err(|_| no_pack(what))?;
    if archive.len() > ENTRY_COUNT_MAX {
        return Err(invalid(format!("{what} holds more than {ENTRY_COUNT_MAX} entries")));
    }
    let mut out = Vec::new();
    for index in 0..archive.len() {
        let mut file = archive.by_index(index).map_err(|_| no_pack(what))?;
        let name = file.name().map_err(|_| no_pack(what))?.to_string();
        if name.ends_with('/') {
            continue;
        }
        if name.starts_with('/') || name.split('/').any(|part| part == "..") || name.contains('\\') || name.contains(':') {
            return Err(invalid(format!("{what} names a file outside itself ({name}): it is not read")));
        }
        let mut bytes = Vec::new();
        file.read_to_end(&mut bytes).map_err(|_| no_pack(what))?;
        out.push((name, bytes));
    }
    Ok(out)
}

/// one file of a zip by its path; None when it holds none of that path (or is no zip)
pub fn zip_file_get(data: &[u8], name: &str) -> Option<Vec<u8>> {
    let mut archive = zip::ZipArchive::new(Cursor::new(data)).ok()?;
    let mut file = archive.by_name(name).ok()?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes).ok()?;
    Some(bytes)
}

/// whether bytes are a pack: a zip holding pack.yaml (a resource file in a zip holds resource.yaml)
pub fn is_pack(data: &[u8]) -> bool {
    zip::ZipArchive::new(Cursor::new(data)).is_ok_and(|archive| archive.file_names().any(|name| name.is_ok_and(|name| name == MANIFEST_NAME)))
}

/// python's str(x or ''): '' of what is empty, else the value as text
fn text_or(value: Option<&Value>) -> String {
    value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default()
}

/// what pack.yaml says, its format checked: (manifest, isLegacy). Refused: no manifest, another format, or a
/// later one than this version reads
pub fn format_check(manifest: &Value, what: &str) -> Result<(Value, bool)> {
    if !manifest.is_object() {
        return Err(invalid(format!("{what}: {MANIFEST_NAME} holds no manifest")));
    }
    let said = text_or(manifest.get("format"));
    for prefix in [PACK_FORMAT_PREFIX, LEGACY_PREFIX] {
        let Some(rest) = said.strip_prefix(prefix) else { continue };
        let Ok(number) = rest.parse::<i64>() else { break };
        if prefix == PACK_FORMAT_PREFIX && number > PACK_FORMAT_NUMBER {
            return Err(invalid(format!("{what} is written in the format {said}, which this version of the tool does not read yet (it reads up to {PACK_FORMAT}): update the tool")));
        }
        if prefix != PACK_FORMAT_PREFIX && number > 1 {
            return Err(invalid(format!("{what} is written in the format {said}, which this version of the tool does not read")));
        }
        return Ok((manifest.clone(), prefix != PACK_FORMAT_PREFIX));
    }
    Err(invalid(format!("{what}: {MANIFEST_NAME} says the format {}, not {PACK_FORMAT}", if said.is_empty() { "nothing" } else { &said })))
}

/// a text of bytes, a byte order mark taken away
pub fn utf8_sig(bytes: &[u8]) -> Option<String> {
    let bytes = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(bytes);
    String::from_utf8(bytes.to_vec()).ok()
}

/// what pack.yaml of the files of a pack says (Null: an empty one)
pub fn manifest_read(file_list: &[(String, Vec<u8>)], what: &str) -> Result<Value> {
    let Some((_, data)) = file_list.iter().rev().find(|(name, _)| name == MANIFEST_NAME) else {
        return Err(invalid(format!("{what} is no pack: it holds no {MANIFEST_NAME}")));
    };
    if data.len() > MANIFEST_SIZE_MAX {
        return Err(invalid(format!("{what}: {MANIFEST_NAME} is larger than a manifest may be")));
    }
    let text = utf8_sig(data).ok_or_else(|| invalid(format!("{what}: {MANIFEST_NAME} does not read: it is no UTF-8 text")))?;
    if text.trim().is_empty() {
        return Ok(Value::Null);
    }
    dmt_base::yaml::yaml_read(&text).map_err(|error| invalid(format!("{what}: {MANIFEST_NAME} does not read: {}", error.message)))
}

/// what a pack says of itself, checked: (manifest, isLegacy)
pub fn manifest_of(data: &[u8], what: &str) -> Result<(Value, bool)> {
    format_check(&manifest_read(&zip_file_list(data, what)?, what)?, what)
}

fn hash_list(file_list: &[(String, Vec<u8>)]) -> Vec<FileHash> {
    file_list.iter().filter(|(name, _)| name != LOCK_NAME).map(|(name, data)| FileHash { path: name.clone(), size: data.len() as u64, sha256: crate::sha256_hex(data) }).collect()
}

fn integrity_of_files(file_list: &[(String, Vec<u8>)], manifest: &Value) -> crate::PackIntegrity {
    let lock = file_list.iter().rev().find(|(name, _)| name == LOCK_NAME).map(|(_, data)| data.as_slice());
    integrity_of(&hash_list(file_list), manifest, lock)
}

/// { isLocked, packHash } of an unlocked pack; of a locked one also isIntact, packHashLocked, lockTime and
/// problemList, each failure in words
pub fn integrity_said(data: &[u8], what: &str) -> Result<Value> {
    let file_list = zip_file_list(data, what)?;
    let manifest = manifest_read(&file_list, what).unwrap_or(Value::Null);
    Ok(integrity_of_files(&file_list, &manifest).view())
}

/// lock.yaml of the entries of a pack
fn lock_entry(entry_list: &[(String, Vec<u8>)]) -> (String, Vec<u8>) {
    let mut file_list: Vec<(String, usize, String)> = entry_list.iter().map(|(name, data)| (name.clone(), data.len(), crate::sha256_hex(data))).collect();
    file_list.sort_by(|one, other| one.0.as_bytes().cmp(other.0.as_bytes()));
    let pair_list: Vec<(String, String)> = file_list.iter().map(|(path, _, sha256)| (path.clone(), sha256.clone())).collect();
    let listed: Vec<Value> = file_list.iter().map(|(path, size, sha256)| json!({ "path": path, "size": size, "sha256": sha256 })).collect();
    let text = comment(crate::write::LOCK_HEADER)
        + &yaml_dump(&json!({ "format": crate::LOCK_FORMAT, "algorithm": crate::ALGORITHM, "fileList": listed, "packHash": crate::pack_hash_of(&pair_list) }));
    (LOCK_NAME.to_string(), text.into_bytes())
}

/// an unlocked pack locked: lock said in pack.yaml (its text kept above it), every file hashed into lock.yaml.
/// mark: { time, by, version }
pub fn pack_lock(data: &[u8], what: &str, mark: &Value) -> Result<Vec<u8>> {
    let file_list = zip_file_list(data, what)?;
    let (manifest, _) = format_check(&manifest_read(&file_list, what)?, what)?;
    if truthy(manifest.get("lock")) || file_list.iter().any(|(name, _)| name == LOCK_NAME) {
        return Err(invalid(format!("{what} is locked already: a locked pack is never changed, and never locked again")));
    }
    let head = file_list.iter().find(|(name, _)| name == MANIFEST_NAME).and_then(|(_, data)| utf8_sig(data)).unwrap_or_default();
    let text = format!("{}\n{}", head.trim_end_matches('\n'), yaml_dump(&json!({ "lock": mark })));
    let mut entry_list: Vec<(String, Vec<u8>)> = vec![(MANIFEST_NAME.to_string(), text.into_bytes())];
    entry_list.extend(file_list.into_iter().filter(|(name, _)| name != MANIFEST_NAME));
    let lock = lock_entry(&entry_list);
    entry_list.push(lock);
    zip_write(&entry_list.into_iter().map(|(name, data)| ZipEntry::bytes(name, data)).collect::<Vec<_>>())
}

/// an unlocked copy of a locked pack: its entries byte for byte, pack.yaml without lock and saying what it was
/// copied from (copiedFrom: { packHash, name, lockTime, isIntact? }), no lock.yaml. written: { time, by,
/// version } of the copy. (bytes, integrity of the pack copied)
pub fn pack_unlocked_copy(data: &[u8], what: &str, written: &Value) -> Result<(Vec<u8>, Value)> {
    let file_list = zip_file_list(data, what)?;
    let (manifest, _) = format_check(&manifest_read(&file_list, what)?, what)?;
    let integrity = integrity_of_files(&file_list, &manifest);
    if !integrity.is_locked {
        return Err(invalid(format!("{what} is not locked: it is changed where it lies, and needs no unlocked copy")));
    }
    let mut said: Map<String, Value> = manifest.as_object().into_iter().flatten().filter(|(key, _)| *key != "lock" && *key != "copiedFrom").map(|(key, value)| (key.clone(), value.clone())).collect();
    said.insert("written".into(), written.clone());
    let mut copied = json!({ "packHash": integrity.pack_hash_locked.clone().unwrap_or_else(|| integrity.pack_hash.clone()), "name": text_or(manifest.get("name")), "lockTime": integrity.lock_time });
    if !integrity.is_intact {
        copied["isIntact"] = json!(false);
    }
    said.insert("copiedFrom".into(), copied);
    let kept: Vec<(String, Vec<u8>)> = file_list.into_iter().filter(|(name, _)| name != MANIFEST_NAME && name != LOCK_NAME).collect();
    Ok((pack_zip_write(&Value::Object(said), &kept, None, HEADER)?, integrity.view()))
}

/// the path a pack is written to (of a path made real already): a zip, whatever was asked (plan.yaml -> plan.zip,
/// plan -> plan.zip)
pub fn pack_path_of(target: &Path) -> PathBuf {
    let text = target.to_string_lossy().into_owned();
    let name_start = text.rfind(['/', '\\']).map(|at| at + 1).unwrap_or(0);
    let extension = text[name_start..].rfind('.').filter(|at| *at > 0).map(|at| text[name_start + at..].to_lowercase()).unwrap_or_default();
    if extension == EXTENSION {
        return target.to_path_buf();
    }
    let stem = if [".yaml", ".yml", ".json"].contains(&extension.as_str()) { &text[..text.len() - extension.len()] } else { &text };
    PathBuf::from(format!("{stem}{EXTENSION}"))
}
