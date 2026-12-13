//! Files of JSON lines, as python writes and reads them (`dmt/util/fileio.py`): a journal appended a line
//! at a time and never rewritten (a last line a process did not finish is cut when it is opened again),
//! and a file of lines written whole (the outcomes of a batch).

use serde_json::Value;
use std::fs::{File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use dmt_base::error::Result;
use dmt_base::json_text::json_line;

use crate::fileio::{disk_error, text_write_atomic};

/// An append-only file of JSON lines. Shared by the threads of one run; one process writes a journal at a
/// time (the lock of the instance says which)
pub struct Journal {
    pub path: PathBuf,
    file: Mutex<Option<File>>,
}

impl Journal {
    pub fn new(path: &Path) -> Journal {
        Journal { path: path.to_path_buf(), file: Mutex::new(None) }
    }

    pub fn open_for_append(&self) -> Result<()> {
        let mut file = self.file.lock().unwrap_or_else(|poison| poison.into_inner());
        if file.is_some() {
            return Ok(());
        }
        if let Some(parent) = self.path.parent() {
            std::fs::create_dir_all(parent).map_err(|error| disk_error(parent, error))?;
        }
        if self.path.exists() {
            tail_cut(&self.path)?;
        }
        *file = Some(OpenOptions::new().create(true).append(true).open(&self.path).map_err(|error| disk_error(&self.path, error))?);
        Ok(())
    }

    /// a line written, flushed, and synced unless it is one a run may lose (a task started, a checkpoint)
    pub fn append(&self, event: &Value, is_synced: bool) -> Result<()> {
        let line = json_line(event) + "\n";
        let mut file = self.file.lock().unwrap_or_else(|poison| poison.into_inner());
        let Some(handle) = file.as_mut() else {
            return Err(dmt_base::error::external(format!("journal {} is not open for append", self.path.display())));
        };
        handle.write_all(line.as_bytes()).map_err(|error| disk_error(&self.path, error))?;
        handle.flush().map_err(|error| disk_error(&self.path, error))?;
        if is_synced {
            handle.sync_data().map_err(|error| disk_error(&self.path, error))?;
        }
        Ok(())
    }

    pub fn close(&self) {
        let mut file = self.file.lock().unwrap_or_else(|poison| poison.into_inner());
        if let Some(handle) = file.take() {
            let _ = handle.sync_all();
        }
    }
}

/// a last line that has no line break cut (a write the process did not finish); answers the bytes cut
pub fn tail_cut(path: &Path) -> Result<u64> {
    let mut file = OpenOptions::new().read(true).write(true).open(path).map_err(|error| disk_error(path, error))?;
    let size = file.metadata().map_err(|error| disk_error(path, error))?.len();
    if size == 0 {
        return Ok(0);
    }
    let mut last = [0u8; 1];
    file.seek(SeekFrom::End(-1)).and_then(|_| file.read_exact(&mut last)).map_err(|error| disk_error(path, error))?;
    if last[0] == b'\n' {
        return Ok(0);
    }
    // back to the last line break
    let mut position = size - 1;
    const CHUNK: u64 = 4096;
    while position > 0 {
        let start = position.saturating_sub(CHUNK);
        let mut data = vec![0u8; (position - start) as usize];
        file.seek(SeekFrom::Start(start)).and_then(|_| file.read_exact(&mut data)).map_err(|error| disk_error(path, error))?;
        if let Some(index) = data.iter().rposition(|byte| *byte == b'\n') {
            let cut_at = start + index as u64 + 1;
            file.set_len(cut_at).map_err(|error| disk_error(path, error))?;
            return Ok(size - cut_at);
        }
        position = start;
    }
    file.set_len(0).map_err(|error| disk_error(path, error))?;
    Ok(size)
}

/// the lines of a file read as values: a line not ended (a write not finished) ends the reading; a line
/// that is not JSON is skipped. Answers them and how many lines could not be read
pub fn jsonl_read(path: &Path) -> (Vec<Value>, usize) {
    let Ok(text) = std::fs::read(path) else { return (Vec::new(), 0) };
    let text = String::from_utf8_lossy(&text);
    let mut out = Vec::new();
    let mut bad = 0;
    let mut rest: &str = &text;
    while !rest.is_empty() {
        let Some(end) = rest.find('\n') else {
            bad += 1;
            break;
        };
        let line = rest[..end].trim();
        rest = &rest[end + 1..];
        if line.is_empty() {
            continue;
        }
        match serde_json::from_str::<Value>(line) {
            Ok(value) => out.push(value),
            Err(_) => bad += 1,
        }
    }
    (out, bad)
}

/// the lines of a file as values (what jsonl_read reads, without the count)
pub fn jsonl_iter(path: &Path) -> Vec<Value> {
    jsonl_read(path).0
}

/// rows written whole as a file of JSON lines
pub fn jsonl_write_atomic<'a>(path: &Path, row_list: impl IntoIterator<Item = &'a Value>) -> Result<()> {
    let mut text = String::new();
    for row in row_list {
        text.push_str(&json_line(row));
        text.push('\n');
    }
    text_write_atomic(path, &text)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_line_not_finished_is_cut_and_the_rest_read() {
        let folder = std::env::temp_dir().join(format!("dmt-journal-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&folder);
        let path = folder.join("journal.jsonl");
        let journal = Journal::new(&path);
        journal.open_for_append().unwrap();
        journal.append(&json!({ "type": "a", "n": 1 }), true).unwrap();
        journal.close();
        std::fs::OpenOptions::new().append(true).open(&path).unwrap().write_all(b"{\"type\":\"b\"").unwrap();
        assert_eq!(jsonl_read(&path).1, 1);
        journal.open_for_append().unwrap();
        journal.append(&json!({ "type": "c", "name": "日" }), false).unwrap();
        journal.close();
        assert_eq!(std::fs::read_to_string(&path).unwrap(), "{\"type\":\"a\",\"n\":1}\n{\"type\":\"c\",\"name\":\"日\"}\n");
        let (list, bad) = jsonl_read(&path);
        assert_eq!((list.len(), bad), (2, 0));
        let _ = std::fs::remove_dir_all(&folder);
    }
}
