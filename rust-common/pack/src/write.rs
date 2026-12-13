//! A pack written (doc/dmt_impl_pack.md#the-layout), as python's `dmt/pack/pack_container.py`
//! `pack_zip_write` writes it: a zip holding pack.yaml (its manifest, after the lines of its header) and
//! an entry per thing, and, locked, lock.yaml last: the hash of every other file
//! (doc/dmt_impl_pack.md#a-locked-pack). Nothing here knows what an entry holds.
//!
//! ```text
//! pack_zip_write(manifest, file_list, lock_mark, header)   the bytes of a pack (lock_mark: locked, the
//!                                                         mark said in pack.yaml)
//! zip_write(entry_list)                                    the bytes of a zip of entries (deflated), a
//!                                                         file of the disk read into it as it is written
//! comment(text)                                            the lines of a text as YAML comments
//! ```

use std::io::{Cursor, Write};
use std::path::PathBuf;

use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};

use dmt_base::error::{Result, external};
use dmt_base::yaml_dump::yaml_dump;

use crate::{ALGORITHM, LOCK_FORMAT, LOCK_NAME, MANIFEST_NAME, pack_hash_of};

pub const PACK_FORMAT: &str = "dmt.pack/1";
pub const EXTENSION: &str = ".zip";
pub const HEADER: &str = "A pack of db-migration-tool (doc/dmt_impl_pack.md): what was chosen, each thing a file beside this one,\nlisted under entryList in the order it was put. Import it, or open it, in the app.";
pub const LOCK_HEADER: &str = "The hash of every file of this pack, written when it was locked: a tool reading the pack checks them,\nand says when one does not hold. packHash is sha-256 of the lines \"{sha256}  {path}\" of fileList.";

/// what an entry of a zip holds: bytes, or a file of the disk read as it is written
pub enum ZipData {
    Bytes(Vec<u8>),
    File(PathBuf),
}

pub struct ZipEntry {
    pub name: String,
    pub data: ZipData,
}

impl ZipEntry {
    pub fn bytes(name: impl Into<String>, data: Vec<u8>) -> ZipEntry {
        ZipEntry { name: name.into(), data: ZipData::Bytes(data) }
    }
}

/// python's _comment: each line of a text after "# "
pub fn comment(text: &str) -> String {
    text.lines().map(|line| format!("# {line}\n")).collect()
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

/// the moment an entry is written, as python's zipfile says it (local time)
fn zip_time_now() -> zip::DateTime {
    use chrono::{Datelike, Timelike};
    let now = chrono::Local::now();
    zip::DateTime::from_date_and_time(now.year().clamp(1980, 2107) as u16, now.month() as u8, now.day() as u8, now.hour() as u8, now.minute() as u8, now.second() as u8).unwrap_or_default()
}

/// The bytes of a zip of entries, deflated, in the order given
pub fn zip_write(entry_list: &[ZipEntry]) -> Result<Vec<u8>> {
    let failed = |error: &dyn std::fmt::Display| external(format!("the zip cannot be written: {error}"));
    let mut writer = zip::ZipWriter::new(Cursor::new(Vec::new()));
    let option = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated).last_modified_time(zip_time_now()).unix_permissions(0o600);
    for entry in entry_list {
        writer.start_file(entry.name.as_str(), option).map_err(|error| failed(&error))?;
        match &entry.data {
            ZipData::Bytes(data) => writer.write_all(data).map_err(|error| failed(&error))?,
            ZipData::File(path) => {
                let mut file = std::fs::File::open(path).map_err(|error| external(format!("{} cannot be read: {error}", path.display())))?;
                std::io::copy(&mut file, &mut writer).map_err(|error| failed(&error))?;
            }
        }
    }
    Ok(writer.finish().map_err(|error| failed(&error))?.into_inner())
}

/// lock.yaml of the entries of a pack: their hashes, ordered by path, and the hash of the pack
fn lock_text(entry_list: &[(String, Vec<u8>)]) -> String {
    let mut file_list: Vec<(String, usize, String)> = entry_list.iter().map(|(name, data)| (name.clone(), data.len(), sha256_hex(data))).collect();
    file_list.sort_by(|one, other| one.0.as_bytes().cmp(other.0.as_bytes()));
    let pair_list: Vec<(String, String)> = file_list.iter().map(|(path, _, sha256)| (path.clone(), sha256.clone())).collect();
    let listed: Vec<Value> = file_list.iter().map(|(path, size, sha256)| json!({ "path": path, "size": size, "sha256": sha256 })).collect();
    comment(LOCK_HEADER) + &yaml_dump(&json!({ "format": LOCK_FORMAT, "algorithm": ALGORITHM, "fileList": listed, "packHash": pack_hash_of(&pair_list) }))
}

/// The bytes of a pack: its manifest as pack.yaml (format, name, description, written, entryList, …) after
/// the lines of header, then its files as given ([(path in the zip, bytes)]). lock_mark: locked, the mark
/// said in pack.yaml ({ time, by, version }), then every file hashed into lock.yaml, written last
pub fn pack_zip_write(manifest: &Value, file_list: &[(String, Vec<u8>)], lock_mark: Option<&Value>, header: &str) -> Result<Vec<u8>> {
    let mut said: Map<String, Value> = manifest.as_object().into_iter().flatten().filter(|(key, _)| *key != "lock").map(|(key, value)| (key.clone(), value.clone())).collect();
    let format = said.get("format").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or_else(|| json!(PACK_FORMAT));
    said.insert("format".into(), format);
    if let Some(mark) = lock_mark {
        said.insert("lock".into(), mark.clone());
    }
    let mut entry_list: Vec<(String, Vec<u8>)> = vec![(MANIFEST_NAME.to_string(), (comment(header) + &yaml_dump(&Value::Object(said))).into_bytes())];
    entry_list.extend(file_list.iter().filter(|(name, _)| name != MANIFEST_NAME && name != LOCK_NAME).cloned());
    if lock_mark.is_some() {
        let text = lock_text(&entry_list);
        entry_list.push((LOCK_NAME.to_string(), text.into_bytes()));
    }
    zip_write(&entry_list.into_iter().map(|(name, data)| ZipEntry::bytes(name, data)).collect::<Vec<_>>())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_pack_written_reads_back_and_its_lock_holds() {
        let manifest = json!({ "name": "one", "description": "", "entryList": [{ "type": "resource", "file": "resource/a.yaml" }] });
        let file_list = vec![("resource/a.yaml".to_string(), b"a: 1\n".to_vec())];
        let unlocked = pack_zip_write(&manifest, &file_list, None, HEADER).expect("a pack");
        let found = crate::pack_integrity(&unlocked).expect("read");
        assert!(!found.is_locked);
        let locked = pack_zip_write(&manifest, &file_list, Some(&json!({ "time": "2026-12-14T00:00:00+09:00", "by": "db-migration-tool", "version": "0.1.0" })), HEADER).expect("a pack");
        let found = crate::pack_integrity(&locked).expect("read");
        assert!(found.is_locked && found.is_intact, "{:?}", found.problem_list);
        let mut archive = zip::ZipArchive::new(Cursor::new(locked)).expect("a zip");
        let names: Vec<String> = (0..archive.len()).map(|index| archive.by_index(index).expect("an entry").name().expect("a name").to_string()).collect();
        assert_eq!(names, vec!["pack.yaml", "resource/a.yaml", "lock.yaml"]);
        let mut text = String::new();
        std::io::Read::read_to_string(&mut archive.by_name("pack.yaml").expect("pack.yaml"), &mut text).expect("text");
        assert!(text.starts_with("# A pack of db-migration-tool"));
        assert!(text.contains("\nformat: dmt.pack/1\nlock:\n"), "{text}");
    }
}
