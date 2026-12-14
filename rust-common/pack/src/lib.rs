//! A locked pack checked (doc/dmt_impl_pack.md#a-locked-pack): a pack written locked holds
//! lock.yaml, the hash of every other file of it, and is never changed again. Every tool reading a
//! pack checks it, this one the check plan file. The same rules and the same words as the Migration
//! check (backend/dmt/pack/pack_container.py: `pack_hash_of`, `_integrity_of`, `pack_integrity`);
//! tests/format_test.py holds the two against each other on the same packs.
//!
//! ```text
//! pack_integrity(bytes)        { isLocked, packHash } of an unlocked pack; of a locked one also
//!                              isIntact, packHashLocked, lockTime, problemList (each failure in words)
//! pack_hash_of(file_list)      the hash of a pack: sha-256 of the lines "{sha256}  {path}\n" of its
//!                              files (lock.yaml left out), ordered by path
//! pack_file_check(path)        the same of a file (the api pack/check, chkexec pack-check)
//! write::pack_zip_write(…)     a pack written: pack.yaml, its entries, and locked, lock.yaml
//! read::…                      a pack read, its format checked, locked, copied unlocked
//! ```
//!
//! A pack is locked when pack.yaml says `lock` or the zip holds lock.yaml. What the hashes prove is
//! that the files are those that were locked, nothing of who locked them (there is no signature).
//! Nothing is refused here: a pack locked and changed is still read, the warning beside it.

pub mod read;
pub mod write;

use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::io::{Cursor, Read};

use dmt_base::error::{Result, external, invalid, not_found};
use dmt_base::yaml::yaml_read;
use dmt_base::value::{text_of, truthy};

pub const MANIFEST_NAME: &str = "pack.yaml";
pub const LOCK_NAME: &str = "lock.yaml";
pub const LOCK_FORMAT: &str = "dmt.pack-lock/1";
pub const ALGORITHM: &str = "sha-256";
const ENTRY_COUNT_MAX: usize = 20000;
const MANIFEST_SIZE_MAX: usize = 32 * 1024 * 1024;
/// as a plan file (plan.rs)
const FILE_SIZE_MAX: u64 = 512 * 1024 * 1024;

/// a file of a pack as hashed: its path in the zip, its size, its sha-256 (hex)
#[derive(Debug, Clone, PartialEq)]
pub struct FileHash {
    pub path: String,
    pub size: u64,
    pub sha256: String,
}

/// What the check found of a pack. Unlocked: is_locked false and pack_hash alone mean anything
#[derive(Debug, Clone, PartialEq)]
pub struct PackIntegrity {
    pub is_locked: bool,
    pub is_intact: bool,
    /// the hash of the pack as its files are now
    pub pack_hash: String,
    /// what lock.yaml says the hash of the pack is (None: lock.yaml is gone, or does not read)
    pub pack_hash_locked: Option<String>,
    /// when it was locked, as pack.yaml says it (Null: it says nothing)
    pub lock_time: Value,
    /// each way the pack does not hold to its lock, in words
    pub problem_list: Vec<String>,
}

impl PackIntegrity {
    /// as the apis answer it, and the manifest of a run keeps it: { isLocked, packHash } of an
    /// unlocked pack; { isLocked: true, isIntact, packHash, packHashLocked, lockTime, problemList }
    pub fn view(&self) -> Value {
        if !self.is_locked {
            return json!({ "isLocked": false, "packHash": self.pack_hash });
        }
        json!({
            "isLocked": true, "isIntact": self.is_intact, "packHash": self.pack_hash, "packHashLocked": self.pack_hash_locked,
            "lockTime": self.lock_time, "problemList": self.problem_list,
        })
    }

    pub fn is_broken(&self) -> bool {
        self.is_locked && !self.is_intact
    }

    /// The warning of a locked pack that does not hold (None of any other): what the page says in red,
    /// and a run made of it keeps among the problems of its manifest
    pub fn warning(&self) -> Option<String> {
        if !self.is_broken() {
            return None;
        }
        let problems = self.problem_list.join("; ");
        Some(match self.lock_time.as_str().filter(|time| !time.is_empty()) {
            Some(time) => format!("This pack was locked {time} and has been changed since: {problems}. What it holds is not what was locked."),
            None => format!("This pack was locked and has been changed since: {problems}. What it holds is not what was locked."),
        })
    }
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

/// the hash of a pack from its files ([(path, sha256)]), whatever order they come in: sha-256 of the
/// lines "{sha256}  {path}\n" ordered by the bytes of the path (what `sha256sum` prints of them)
pub fn pack_hash_of(file_list: &[(String, String)]) -> String {
    let mut ordered: Vec<&(String, String)> = file_list.iter().collect();
    // a stable sort, by the UTF-8 bytes of the path (the order of a Rust string)
    ordered.sort_by(|one, other| one.0.as_bytes().cmp(other.0.as_bytes()));
    let lines: String = ordered.iter().map(|(path, sha256)| format!("{sha256}  {path}\n")).collect();
    sha256_hex(lines.as_bytes())
}

/// python's str(value or ''): '' of what is empty, else the value as text
fn text_or_empty(value: Option<&Value>) -> String {
    match value {
        Some(said) if truthy(Some(said)) => text_of(said),
        _ => String::new(),
    }
}

fn utf8_text(bytes: &[u8]) -> Option<String> {
    let text = std::str::from_utf8(bytes).ok()?;
    Some(text.strip_prefix('\u{feff}').unwrap_or(text).to_string())
}

/// a YAML text read, Null when it does not read
fn yaml_or_null(bytes: &[u8]) -> Value {
    utf8_text(bytes).and_then(|text| yaml_read(&text).ok()).unwrap_or(Value::Null)
}

/// Every file of a zip hashed, in the order they lie (folders, whose names end with '/', are no
/// files), with the bytes of pack.yaml and lock.yaml (the last of each name). Refused: no zip, more
/// entries than a pack holds, a name of a place outside itself
fn zip_hash_list(bytes: &[u8]) -> Result<(Vec<FileHash>, Option<Vec<u8>>, Option<Vec<u8>>)> {
    let no_pack = || invalid("the file is no pack: a pack is a zip");
    let mut archive = zip::ZipArchive::new(Cursor::new(bytes)).map_err(|_| no_pack())?;
    if archive.len() > ENTRY_COUNT_MAX {
        return Err(invalid(format!("the pack holds more than {ENTRY_COUNT_MAX} entries")));
    }
    let (mut out, mut manifest, mut lock) = (Vec::new(), None, None);
    for index in 0..archive.len() {
        let mut entry = archive.by_index(index).map_err(|_| no_pack())?;
        let Ok(name) = entry.name().map(|name| name.to_string()) else { return Err(no_pack()) };
        if name.ends_with('/') {
            continue;
        }
        if name.starts_with('/') || name.split('/').any(|part| part == "..") || name.contains('\\') || name.contains(':') {
            return Err(invalid(format!("the pack names a file outside itself ({name}): it is not read")));
        }
        let is_kept = name == MANIFEST_NAME || name == LOCK_NAME;
        let mut kept = Vec::new();
        let mut hasher = Sha256::new();
        let mut size = 0u64;
        let mut buffer = vec![0u8; 64 * 1024];
        loop {
            let count = entry.read(&mut buffer).map_err(|error| invalid(format!("{name} of the pack cannot be read: {error}")))?;
            if count == 0 {
                break;
            }
            hasher.update(&buffer[..count]);
            size += count as u64;
            if is_kept && kept.len() <= MANIFEST_SIZE_MAX {
                kept.extend_from_slice(&buffer[..count]);
            }
        }
        if name == MANIFEST_NAME {
            manifest = Some(kept);
        } else if name == LOCK_NAME {
            lock = Some(kept);
        }
        out.push(FileHash { path: name, size, sha256: hex::encode(hasher.finalize()) });
    }
    Ok((out, manifest, lock))
}

/// The check itself, of the files of a pack hashed, what pack.yaml says (Null: it does not read) and
/// the bytes of lock.yaml (None: the zip holds none)
pub fn integrity_of(file_list: &[FileHash], manifest: &Value, lock_bytes: Option<&[u8]>) -> PackIntegrity {
    // every file but lock.yaml, ordered by path
    let mut hashed: Vec<&FileHash> = file_list.iter().filter(|one| one.path != LOCK_NAME).collect();
    hashed.sort_by(|one, other| one.path.as_bytes().cmp(other.path.as_bytes()));
    let pack_hash = pack_hash_of(&hashed.iter().map(|one| (one.path.clone(), one.sha256.clone())).collect::<Vec<_>>());
    let said_lock = manifest.get("lock");
    let is_lock_said = said_lock.is_some_and(Value::is_object);
    let is_locked = is_lock_said || truthy(said_lock) || lock_bytes.is_some();
    if !is_locked {
        return PackIntegrity { is_locked: false, is_intact: true, pack_hash, pack_hash_locked: None, lock_time: Value::Null, problem_list: Vec::new() };
    }
    let mut problem_list: Vec<String> = Vec::new();
    let mut lock: Option<Value> = None;
    match lock_bytes {
        None => problem_list.push(format!("its list of hashes ({LOCK_NAME}) is gone")),
        Some(bytes) => {
            let read = yaml_or_null(bytes);
            let is_read = read.is_object() && read.get("format") == Some(&json!(LOCK_FORMAT)) && read.get("algorithm") == Some(&json!(ALGORITHM)) && read.get("fileList").is_some_and(Value::is_array);
            if is_read {
                lock = Some(read);
            } else {
                problem_list.push(format!("its list of hashes ({LOCK_NAME}) does not read as {LOCK_FORMAT} of {ALGORITHM}"));
            }
        }
    }
    if !is_lock_said {
        problem_list.push(format!("{MANIFEST_NAME} no longer says it is locked"));
    }
    if let Some(lock) = &lock {
        // the files as they are now, by path (of two of one path, the later)
        let now_by: std::collections::HashMap<&str, &FileHash> = hashed.iter().map(|one| (one.path.as_str(), *one)).collect();
        let mut listed: Vec<(String, String)> = Vec::new();
        for one in lock["fileList"].as_array().into_iter().flatten() {
            let path = if one.is_object() { text_or_empty(one.get("path")) } else { String::new() };
            if path.is_empty() {
                problem_list.push(format!("{LOCK_NAME} lists a file without its path"));
                continue;
            }
            let sha256 = text_or_empty(one.get("sha256"));
            listed.push((path.clone(), sha256.clone()));
            match now_by.get(path.as_str()) {
                None => problem_list.push(format!("{path} was taken out")),
                Some(now) => {
                    let is_same_size = one.get("size").and_then(Value::as_f64).is_some_and(|size| size == now.size as f64);
                    if now.sha256 != sha256 || !is_same_size {
                        problem_list.push(format!("{path} was changed"));
                    }
                }
            }
        }
        for one in &hashed {
            if !listed.iter().any(|(path, _)| *path == one.path) {
                problem_list.push(format!("{} was added", one.path));
            }
        }
        if pack_hash_of(&listed) != text_or_empty(lock.get("packHash")) {
            problem_list.push(format!("the hash of the pack in {LOCK_NAME} is not that of its list"));
        }
    }
    let pack_hash_locked = lock.as_ref().map(|lock| text_or_empty(lock.get("packHash"))).filter(|said| !said.is_empty());
    let lock_time = if is_lock_said { said_lock.and_then(|said| said.get("time")).cloned().unwrap_or(Value::Null) } else { Value::Null };
    PackIntegrity { is_locked: true, is_intact: problem_list.is_empty(), pack_hash, pack_hash_locked, lock_time, problem_list }
}

/// A pack checked, from its bytes: { isLocked, packHash } of an unlocked one, of a locked one also
/// whether it holds to its lock and, where it does not, each way in words. Refused only what is no
/// pack's zip (no zip, a name of a place outside it); a pack.yaml that does not read is no lock said
pub fn pack_integrity(bytes: &[u8]) -> Result<PackIntegrity> {
    let (file_list, manifest_bytes, lock_bytes) = zip_hash_list(bytes)?;
    let manifest = manifest_bytes.filter(|said| said.len() <= MANIFEST_SIZE_MAX).map(|said| yaml_or_null(&said)).unwrap_or(Value::Null);
    Ok(integrity_of(&file_list, &manifest, lock_bytes.as_deref()))
}

/// A pack checked from its file (the api pack/check): refused what is no file, larger than a plan
/// file may be, or no pack's zip
pub fn pack_file_check(path: &str) -> Result<PackIntegrity> {
    let meta = std::fs::metadata(path).map_err(|error| not_found(format!("{path} cannot be read: {error}")))?;
    if !meta.is_file() {
        return Err(invalid(format!("{path} is no file")));
    }
    if meta.len() > FILE_SIZE_MAX {
        return Err(invalid(format!("{path} is larger than {} MB: it is not read", FILE_SIZE_MAX / 1024 / 1024)));
    }
    let bytes = std::fs::read(path).map_err(|error| external(format!("{path} cannot be read: {error}")))?;
    pack_integrity(&bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    const LOCK_TIME: &str = "2026-12-13T10:02:11.000+09:00";

    fn zip_of(entry_list: &[(&str, Vec<u8>)]) -> Vec<u8> {
        let mut writer = zip::ZipWriter::new(Cursor::new(Vec::new()));
        for (name, bytes) in entry_list {
            if name.ends_with('/') {
                writer.add_directory(name.to_string(), zip::write::SimpleFileOptions::default()).unwrap();
                continue;
            }
            writer.start_file(*name, zip::write::SimpleFileOptions::default()).unwrap();
            writer.write_all(bytes).unwrap();
        }
        writer.finish().unwrap().into_inner()
    }

    fn manifest_text(is_locked: bool) -> String {
        let lock = if is_locked { format!("lock: {{ time: '{LOCK_TIME}', by: db-migration-tool, version: 0.1.0 }}\n") } else { String::new() };
        format!("# a pack\nformat: dmt.pack/1\nname: test\nentryList:\n  - {{ type: input, kind: versioned-plan, id: p1, name: P, file: versioned-plan/p1.yaml }}\n{lock}")
    }

    /// what pack_zip_write of the Migration check writes locked: lock in pack.yaml, every file hashed
    /// into lock.yaml, written last
    fn lock_text(entry_list: &[(&str, Vec<u8>)]) -> String {
        let mut file_list: Vec<Value> = entry_list
            .iter()
            .filter(|(name, _)| !name.ends_with('/'))
            .map(|(name, bytes)| json!({ "path": name, "size": bytes.len(), "sha256": sha256_hex(bytes) }))
            .collect();
        file_list.sort_by(|one, other| one["path"].as_str().unwrap().as_bytes().cmp(other["path"].as_str().unwrap().as_bytes()));
        let pair_list: Vec<(String, String)> = file_list.iter().map(|one| (one["path"].as_str().unwrap().to_string(), one["sha256"].as_str().unwrap().to_string())).collect();
        let lock = json!({ "format": LOCK_FORMAT, "algorithm": ALGORITHM, "fileList": file_list, "packHash": pack_hash_of(&pair_list) });
        format!("# the hash of every file\n{}", serde_yaml::to_string(&lock).unwrap())
    }

    fn entry_list(is_locked: bool) -> Vec<(&'static str, Vec<u8>)> {
        vec![
            ("pack.yaml", manifest_text(is_locked).into_bytes()),
            ("versioned-plan/", Vec::new()),
            ("versioned-plan/p1.yaml", b"kind: versioned-plan\nid: p1\n".to_vec()),
            ("resource/connection/c1.yaml", b"format: dmt.resource/1\nkind: connection\n".to_vec()),
        ]
    }

    fn locked_list() -> Vec<(&'static str, Vec<u8>)> {
        let mut list = entry_list(true);
        let lock = lock_text(&list).into_bytes();
        list.push(("lock.yaml", lock));
        list
    }

    fn check(list: &[(&str, Vec<u8>)]) -> PackIntegrity {
        pack_integrity(&zip_of(list)).unwrap()
    }

    #[test]
    fn the_hash_of_a_pack_is_of_its_lines_ordered_by_path() {
        // "B" < "a/z" < "b" by their bytes; the lines as sha256sum prints them, two spaces
        let list = vec![("b".to_string(), "22".to_string()), ("a/z".to_string(), "11".to_string()), ("B".to_string(), "00".to_string())];
        assert_eq!(pack_hash_of(&list), sha256_hex(b"00  B\n11  a/z\n22  b\n"));
    }

    #[test]
    fn an_unlocked_pack_says_its_hash_alone() {
        let list = entry_list(false);
        let said = check(&list);
        assert!(!said.is_locked);
        let mut expected: Vec<(String, String)> = list.iter().filter(|(name, _)| !name.ends_with('/')).map(|(name, bytes)| (name.to_string(), sha256_hex(bytes))).collect();
        expected.sort();
        assert_eq!(said.pack_hash, pack_hash_of(&expected));
        assert_eq!(said.view(), json!({ "isLocked": false, "packHash": said.pack_hash }));
        assert!(said.warning().is_none());
    }

    #[test]
    fn a_locked_pack_untouched_is_intact() {
        let said = check(&locked_list());
        assert!(said.is_locked && said.is_intact, "{:?}", said.problem_list);
        assert_eq!(said.pack_hash_locked.as_deref(), Some(said.pack_hash.as_str()));
        assert_eq!(said.lock_time, json!(LOCK_TIME));
        let view = said.view();
        assert_eq!(view["isIntact"], true);
        assert_eq!(view["problemList"], json!([]));
        assert!(said.warning().is_none());
    }

    #[test]
    fn a_file_changed_is_said() {
        let mut list = locked_list();
        list[3].1 = b"format: dmt.resource/1\nkind: connection\nname: other\n".to_vec();
        let said = check(&list);
        assert!(said.is_locked && !said.is_intact);
        assert_eq!(said.problem_list, vec!["resource/connection/c1.yaml was changed"]);
        assert_ne!(said.pack_hash_locked.as_deref(), Some(said.pack_hash.as_str()));
        let warning = said.warning().unwrap();
        assert!(warning.starts_with(&format!("This pack was locked {LOCK_TIME} and has been changed since: resource/connection/c1.yaml was changed.")), "{warning}");
    }

    #[test]
    fn a_file_added_is_said() {
        let mut list = locked_list();
        list.push(("x.yaml", b"a: 1\n".to_vec()));
        assert_eq!(check(&list).problem_list, vec!["x.yaml was added"]);
    }

    #[test]
    fn a_file_taken_out_is_said() {
        let list: Vec<_> = locked_list().into_iter().filter(|(name, _)| *name != "versioned-plan/p1.yaml").collect();
        assert_eq!(check(&list).problem_list, vec!["versioned-plan/p1.yaml was taken out"]);
    }

    #[test]
    fn its_lock_gone_is_said() {
        let list: Vec<_> = locked_list().into_iter().filter(|(name, _)| *name != "lock.yaml").collect();
        let said = check(&list);
        assert!(said.is_locked && !said.is_intact);
        assert_eq!(said.problem_list, vec!["its list of hashes (lock.yaml) is gone"]);
        assert_eq!(said.pack_hash_locked, None);
        assert_eq!(said.view()["packHashLocked"], Value::Null);
    }

    #[test]
    fn its_lock_line_taken_out_of_pack_yaml_is_said() {
        let mut list = locked_list();
        list[0].1 = manifest_text(false).into_bytes();
        let said = check(&list);
        assert!(said.is_locked && !said.is_intact);
        assert_eq!(said.problem_list, vec!["pack.yaml no longer says it is locked", "pack.yaml was changed"]);
        assert_eq!(said.lock_time, Value::Null);
        assert!(said.warning().unwrap().starts_with("This pack was locked and has been changed since: pack.yaml no longer says it is locked; pack.yaml was changed."));
    }

    #[test]
    fn its_hash_edited_in_lock_yaml_is_said() {
        let mut list = locked_list();
        let text = String::from_utf8(list[4].1.clone()).unwrap();
        let said_hash = yaml_or_null(text.as_bytes())["packHash"].as_str().unwrap().to_string();
        let edited = format!("{}b", "a".repeat(63));
        list[4].1 = text.replace(&said_hash, &edited).into_bytes();
        let said = check(&list);
        assert_eq!(said.problem_list, vec!["the hash of the pack in lock.yaml is not that of its list"]);
        assert_eq!(said.pack_hash_locked.as_deref(), Some(edited.as_str()));
    }

    #[test]
    fn a_lock_that_does_not_read_is_said() {
        let mut list = locked_list();
        list[4].1 = b"format: dmt.pack-lock/9\n".to_vec();
        let said = check(&list);
        assert_eq!(said.problem_list, vec!["its list of hashes (lock.yaml) does not read as dmt.pack-lock/1 of sha-256"]);
        assert_eq!(said.pack_hash_locked, None);
    }

    #[test]
    fn what_is_no_pack_is_refused() {
        assert!(pack_integrity(b"no zip").is_err());
        assert!(pack_integrity(&zip_of(&[("pack.yaml", b"format: dmt.pack/1\n".to_vec()), ("../x.yaml", b"a: 1\n".to_vec())])).is_err());
    }
}
