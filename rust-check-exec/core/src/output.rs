//! The output folder (doc/chk_impl_exec_tool_output.md): everything a run writes, as files a
//! person can open. Its format is `dmt.check-exec-output/1`:
//!
//! ```text
//! {output}/
//!   check-exec.yaml                  the manifest: written once, when the run is made
//!   plan/source.zip|.yaml            the plan file as it was given, byte for byte
//!   plan/plan.json                   the plan as run: what the hash of the plan is the hash of
//!   plan/connection/{side}-{n}.yaml  the connection files as they were given (they hold no secret)
//!   action/{NNN}_{count|data}_{source table}__{target table}/
//!     result.yaml                    the result of the action: the truth of what it found
//!     rows.jsonl                     every source row it read, a line a row (a row comparison)
//!     temp/cut.json                  its batches, as they were cut
//!     temp/b{batch}_t{attempt}_w{worker}.jsonl   what one worker found of one batch in one attempt
//!   log/run.jsonl                    what the runs did, a line a thing
//!   export/                          what Export wrote, when no other place was chosen
//! ```
//!
//! **The results of the actions are the truth**; a file under `temp/` is what they were merged
//! from and may be removed once the result of its action is written. Every level says which plan
//! it came from by the hash of the plan as run (and an action by its own hash), so a result made
//! from another plan is told (examine.rs).

use chrono::Local;
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::action::Batch;
use crate::compile::ActionSpec;
use crate::error::{Error, Result, external, invalid};
use crate::format::yaml_read;
use crate::value::{text_at, text_of};

pub const OUTPUT_FORMAT: &str = "dmt.check-exec-output/1";
pub const OUTPUT_FORMAT_PREFIX: &str = "dmt.check-exec-output/";
pub const OUTPUT_FORMAT_NUMBER: i64 = 1;
pub const ACTION_FORMAT: &str = "dmt.check-exec-action/1";
pub const BATCH_FORMAT: &str = "dmt.check-exec-batch/1";
pub const CUT_FORMAT: &str = "dmt.check-exec-cut/1";
pub const MANIFEST_NAME: &str = "check-exec.yaml";
pub const RESULT_NAME: &str = "result.yaml";
/// the file a run keeps locked for as long as it is open: one run writes a folder at a time
pub const HOLD_NAME: &str = "run.lock";
pub const ROWS_NAME: &str = "rows.jsonl";
pub const TEMP_DIR: &str = "temp";
pub const CUT_NAME: &str = "cut.json";
pub const LOG_FILE: &str = "log/run.jsonl";
pub const TOOL_NAME: &str = "migration-check-exec";
pub const TOOL_VERSION: &str = env!("CARGO_PKG_VERSION");

/// now, with the offset of the zone it is written in, to the millisecond
pub fn time_now() -> String {
    Local::now().format("%Y-%m-%dT%H:%M:%S%.3f%:z").to_string()
}

/// an id of the tool's own: the microseconds since the epoch in base 36, so ids sort by when they were made
pub fn id_new() -> String {
    static LAST: Mutex<u64> = Mutex::new(0);
    let mut number = SystemTime::now().duration_since(UNIX_EPOCH).map(|now| now.as_micros() as u64).unwrap_or(0);
    if let Ok(mut last) = LAST.lock() {
        if number <= *last {
            number = *last + 1;
        }
        *last = number;
    }
    let mut out = Vec::new();
    while number > 0 {
        out.push(b"0123456789abcdefghijklmnopqrstuvwxyz"[(number % 36) as usize]);
        number /= 36;
    }
    out.reverse();
    String::from_utf8(out).unwrap_or_default()
}

fn disk(what: &str, path: &Path, error: std::io::Error) -> Error {
    external(format!("{what} {}: {error}", path.display()))
}

/// a file written whole or not at all: into a file beside it, then put in its place
pub fn file_write(path: &Path, bytes: &[u8]) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|error| disk("the folder could not be made:", parent, error))?;
    }
    let temp = path.with_extension(format!("{}.writing", path.extension().and_then(|said| said.to_str()).unwrap_or("")));
    {
        let mut file = File::create(&temp).map_err(|error| disk("the file could not be written:", &temp, error))?;
        file.write_all(bytes).map_err(|error| disk("the file could not be written:", &temp, error))?;
        file.sync_all().map_err(|error| disk("the file could not be written:", &temp, error))?;
    }
    fs::rename(&temp, path).map_err(|error| disk("the file could not be put in its place:", path, error))
}

/// A time written as a text is quoted: bare, a reader of YAML 1.1 (the python of the other tools)
/// would take `2026-12-11T23:22:02.874+09:00` for a moment of its own kind and not for the text it is
fn yaml_time_quote(text: &str) -> String {
    static REGEX: OnceLock<regex::Regex> = OnceLock::new();
    let regex = REGEX.get_or_init(|| regex::Regex::new(r"(?m)^(\s*(?:- )?[A-Za-z][A-Za-z0-9]*: )([0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9:.]+(?:Z|[+-][0-9]{2}:[0-9]{2})?)?)$").unwrap());
    regex.replace_all(text, "$1'$2'").into_owned()
}

/// a value as YAML, its times quoted
pub fn yaml_text(value: &Value) -> Result<String> {
    let text = serde_yaml::to_string(value).map_err(|error| external(format!("a value could not be written as YAML: {error}")))?;
    Ok(yaml_time_quote(&text))
}

pub fn yaml_write(path: &Path, value: &Value, header: &str) -> Result<()> {
    let text = yaml_text(value).map_err(|error| external(format!("{}: {}", path.display(), error.message)))?;
    let comment: String = header.lines().map(|line| format!("# {line}\n")).collect();
    file_write(path, format!("{comment}{text}").as_bytes())
}

pub fn json_write(path: &Path, value: &Value) -> Result<()> {
    let text = serde_json::to_string_pretty(value).map_err(|error| external(format!("{} could not be written as JSON: {error}", path.display())))?;
    file_write(path, format!("{text}\n").as_bytes())
}

pub fn yaml_file_read(path: &Path) -> Result<Value> {
    let text = fs::read_to_string(path).map_err(|error| disk("the file could not be read:", path, error))?;
    yaml_read(&text).map_err(|error| invalid(format!("{}: {}", path.display(), error.message)))
}

pub fn json_file_read(path: &Path) -> Result<Value> {
    let text = fs::read_to_string(path).map_err(|error| disk("the file could not be read:", path, error))?;
    serde_json::from_str(&text).map_err(|error| invalid(format!("{} is no JSON: {error}", path.display())))
}

pub fn file_hash(path: &Path) -> Result<String> {
    let mut file = File::open(path).map_err(|error| disk("the file could not be read:", path, error))?;
    let mut hasher = Sha256::new();
    let mut buffer = vec![0u8; 1024 * 1024];
    loop {
        let read = file.read(&mut buffer).map_err(|error| disk("the file could not be read:", path, error))?;
        if read == 0 {
            break;
        }
        hasher.update(&buffer[..read]);
    }
    Ok(hex::encode(hasher.finalize()))
}

// ---------- names

/// a logical name as part of a file name: letters, digits and "_" alone, cut at 40
fn name_part(logical: &str) -> String {
    let kept: String = logical.chars().filter(|one| one.is_ascii_alphanumeric() || *one == '_').take(40).collect();
    if kept.is_empty() { "table".into() } else { kept.to_lowercase() }
}

/// what an action is in a file name: `count` (a row count, 件数比較), `data` (a row comparison, データ比較)
pub fn kind_word(kind: &str) -> &'static str {
    if kind == crate::format::CHECK_ROW_COUNT { "count" } else { "data" }
}

/// the folder of an action: its place in the run, what it checks, its two tables
/// (`003_data_new_lease__new_contract`). width: the digits of the place, 3 at least
pub fn action_folder_name(spec: &ActionSpec, action_count: usize) -> String {
    let width = action_count.to_string().len().max(3);
    format!("{:0width$}_{}_{}__{}", spec.order, kind_word(&spec.kind), name_part(&spec.source.logical), name_part(&spec.target.logical))
}

pub fn batch_file_name(index: usize, attempt: u32, worker: usize) -> String {
    format!("b{index:05}_t{attempt:02}_w{worker:02}.jsonl")
}

/// (batch, attempt, worker) of the name of a batch file
pub fn batch_file_parse(name: &str) -> Option<(usize, u32, usize)> {
    let stem = name.strip_suffix(".jsonl")?;
    let mut part = stem.split('_');
    let batch = part.next()?.strip_prefix('b')?.parse().ok()?;
    let attempt = part.next()?.strip_prefix('t')?.parse().ok()?;
    let worker = part.next()?.strip_prefix('w')?.parse().ok()?;
    if part.next().is_some() {
        return None;
    }
    Some((batch, attempt, worker))
}

// ---------- the folder chosen for a run

/// what a folder is to a run that would be written into it:
/// `new` (not there: made), `empty`, `run` (it holds a run: its manifest), `taken` (it holds something else)
pub fn folder_state(path: &Path) -> Result<(&'static str, Option<Value>)> {
    if !path.exists() {
        return Ok(("new", None));
    }
    if !path.is_dir() {
        return Err(invalid(format!("{} is a file, not a folder", path.display())));
    }
    let manifest_path = path.join(MANIFEST_NAME);
    if manifest_path.is_file() {
        let manifest = manifest_read(path)?;
        return Ok(("run", Some(manifest)));
    }
    let mut entry_list = fs::read_dir(path).map_err(|error| disk("the folder could not be read:", path, error))?;
    // what a file manager leaves in a folder it showed does not make it taken; nor the file a run
    // that could not be made left there (its hold)
    let is_taken = entry_list.any(|entry| entry.map(|entry| !matches!(entry.file_name().to_string_lossy().as_ref(), ".DS_Store" | "Thumbs.db" | "desktop.ini" | HOLD_NAME)).unwrap_or(true));
    Ok((if is_taken { "taken" } else { "empty" }, None))
}

/// What a run holds its folder with.
pub struct FolderHold {
    /// kept open: the system lets the lock go when it is closed, and when the process ends however it ends
    _file: Option<fs::File>,
    /// why the folder is not held, where the file system cannot lock a file (said in the log of the run)
    pub lack: Option<String>,
}

/// **One run writes an output folder at a time.** A run opened (made, or gone on with) locks the file
/// `run.lock` of its folder and keeps it so until it is closed: a second window of the tool, or a
/// command line, asked for the same folder is refused in words instead of writing the same batch
/// files beside the first. The lock is the system's (never a file that says "taken" and stays after a
/// crash): a process that ends, however it ends, lets it go. On a file system that cannot lock, the
/// run goes on unheld and says so.
pub fn folder_hold(out_dir: &Path) -> Result<FolderHold> {
    let path = out_dir.join(HOLD_NAME);
    let file = fs::OpenOptions::new().create(true).write(true).truncate(false).open(&path).map_err(|error| disk("the folder could not be written to:", &path, error))?;
    match file.try_lock() {
        Ok(()) => Ok(FolderHold { _file: Some(file), lack: None }),
        Err(fs::TryLockError::WouldBlock) => Err(crate::error::conflict(format!(
            "{} is open in another window of the tool (or in a run of its command line), on this machine or another: a folder is written by one run at a time. Close it there first",
            out_dir.display()
        ))),
        Err(fs::TryLockError::Error(error)) => Ok(FolderHold { _file: None, lack: Some(format!("the folder could not be held for this run alone ({error}): make sure no other window of the tool has it open")) }),
    }
}

pub fn manifest_read(out_dir: &Path) -> Result<Value> {
    let path = out_dir.join(MANIFEST_NAME);
    if !path.is_file() {
        return Err(invalid(format!("{} holds no run of the Migration check execution tool (no {MANIFEST_NAME})", out_dir.display())));
    }
    let manifest = yaml_file_read(&path)?;
    let said = manifest.get("format").map(text_of).unwrap_or_default();
    match crate::format::format_number_of(manifest.get("format"), OUTPUT_FORMAT_PREFIX) {
        None => Err(invalid(format!("{} says the format {}, not {OUTPUT_FORMAT}", path.display(), if said.is_empty() { "(none)" } else { &said }))),
        Some(number) if number > OUTPUT_FORMAT_NUMBER => Err(invalid(format!("the folder is written in the format {said}, which this version of the tool does not read yet (it reads up to {OUTPUT_FORMAT}): update the tool"))),
        Some(_) => Ok(manifest),
    }
}

// ---------- a batch file

/// A batch file written as its batch runs: a line saying what it is, a line a row, a last line
/// saying how it ended. A file without its last line is an attempt that was cut off (the tool
/// closed, the machine stopped): never read as done
pub struct BatchWriter {
    path: PathBuf,
    writer: BufWriter<File>,
    pub line_count: u64,
}

impl BatchWriter {
    pub fn create(path: &Path, header: &Value) -> Result<BatchWriter> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).map_err(|error| disk("the folder could not be made:", parent, error))?;
        }
        let file = File::create(path).map_err(|error| disk("the batch file could not be written:", path, error))?;
        let mut writer = BatchWriter { path: path.to_path_buf(), writer: BufWriter::with_capacity(256 * 1024, file), line_count: 0 };
        writer.line(header)?;
        writer.line_count = 0;
        // what the file is stands on the disk at once: an attempt cut off still says what it was of
        writer.writer.flush().map_err(|error| disk("the batch file could not be written:", path, error))?;
        Ok(writer)
    }

    fn line(&mut self, value: &Value) -> Result<()> {
        serde_json::to_writer(&mut self.writer, value).map_err(|error| external(format!("the batch file {} could not be written: {error}", self.path.display())))?;
        self.writer.write_all(b"\n").map_err(|error| disk("the batch file could not be written:", &self.path, error))?;
        self.line_count += 1;
        Ok(())
    }

    /// the outcome of one row
    pub fn row(&mut self, row: &Map<String, Value>) -> Result<()> {
        serde_json::to_writer(&mut self.writer, row).map_err(|error| external(format!("the batch file {} could not be written: {error}", self.path.display())))?;
        self.writer.write_all(b"\n").map_err(|error| disk("the batch file could not be written:", &self.path, error))?;
        self.line_count += 1;
        Ok(())
    }

    /// its last line, and the file on the disk
    pub fn finish(mut self, footer: &Value) -> Result<()> {
        let rows = self.line_count;
        let mut footer = footer.clone();
        footer["rowLineCount"] = json!(rows);
        self.line(&footer)?;
        self.writer.flush().map_err(|error| disk("the batch file could not be written:", &self.path, error))?;
        self.writer.get_ref().sync_all().map_err(|error| disk("the batch file could not be written:", &self.path, error))
    }
}

/// a batch file as it says itself: its first line, its last line when it has one, how many rows it holds
#[derive(Debug, Clone)]
pub struct BatchFile {
    pub path: PathBuf,
    pub name: String,
    pub batch: usize,
    pub attempt: u32,
    pub worker: usize,
    pub header: Value,
    /// None: cut off before it ended
    pub footer: Option<Value>,
    pub row_line_count: u64,
}

impl BatchFile {
    /// done | failed | stopped | cut-off
    pub fn state(&self) -> &str {
        match &self.footer {
            Some(footer) => Some(text_at(footer, "state")).filter(|state| !state.is_empty()).unwrap_or("cut-off"),
            None => "cut-off",
        }
    }

    pub fn is_done(&self) -> bool {
        self.state() == "done" && self.footer.as_ref().and_then(|footer| footer.get("rowLineCount")).and_then(Value::as_u64) == Some(self.row_line_count)
    }
}

/// a batch file read for what it says of itself (its rows are only counted)
pub fn batch_file_read(path: &Path) -> Result<BatchFile> {
    let name = path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default();
    let Some((batch, attempt, worker)) = batch_file_parse(&name) else {
        return Err(invalid(format!("{name} is not named as a batch file is")));
    };
    let file = File::open(path).map_err(|error| disk("the batch file could not be read:", path, error))?;
    let mut reader = BufReader::with_capacity(256 * 1024, file);
    let mut first = String::new();
    reader.read_line(&mut first).map_err(|error| disk("the batch file could not be read:", path, error))?;
    let header: Value = serde_json::from_str(first.trim_end()).map_err(|_| invalid(format!("{name} does not start with what it is")))?;
    if text_at(&header, "format") != BATCH_FORMAT {
        return Err(invalid(format!("{name} says the format {}, not {BATCH_FORMAT}", text_at(&header, "format"))));
    }
    let mut row_line_count = 0u64;
    let mut last = String::new();
    let mut line = String::new();
    loop {
        line.clear();
        let read = reader.read_line(&mut line).map_err(|error| disk("the batch file could not be read:", path, error))?;
        if read == 0 {
            break;
        }
        if !last.is_empty() {
            row_line_count += 1;
        }
        std::mem::swap(&mut last, &mut line);
    }
    // its last line says how it ended, when it was written whole (it ends with a line break)
    let footer = if last.ends_with('\n') { serde_json::from_str::<Value>(last.trim_end()).ok().filter(|said| said.get("end") == Some(&Value::Bool(true))) } else { None };
    if footer.is_none() && !last.is_empty() {
        row_line_count += 1;
    }
    Ok(BatchFile { path: path.to_path_buf(), name, batch, attempt, worker, header, footer, row_line_count })
}

/// the batch files of an action, by batch then attempt
pub fn batch_file_list(temp_dir: &Path) -> Result<Vec<BatchFile>> {
    let mut out = Vec::new();
    if !temp_dir.is_dir() {
        return Ok(out);
    }
    for entry in fs::read_dir(temp_dir).map_err(|error| disk("the folder could not be read:", temp_dir, error))? {
        let entry = entry.map_err(|error| disk("the folder could not be read:", temp_dir, error))?;
        let name = entry.file_name().to_string_lossy().to_string();
        if batch_file_parse(&name).is_none() {
            continue;
        }
        // a file that cannot be read as a batch file is an attempt that says nothing: left where it is
        if let Ok(file) = batch_file_read(&entry.path()) {
            out.push(file);
        }
    }
    out.sort_by_key(|file| (file.batch, file.attempt, file.worker));
    Ok(out)
}

/// The rows of the batches of an action written as one file, in the order of the batches: the lines
/// of each batch file between its first and its last. Answers (how many lines, the sha-256 of the file)
pub fn rows_merge(rows_path: &Path, file_list: &[&BatchFile]) -> Result<(u64, String)> {
    let temp = rows_path.with_extension("jsonl.writing");
    let mut hasher = Sha256::new();
    let mut line_count = 0u64;
    {
        let out = File::create(&temp).map_err(|error| disk("the rows could not be written:", &temp, error))?;
        let mut writer = BufWriter::with_capacity(1024 * 1024, out);
        for file in file_list {
            let reader = BufReader::with_capacity(1024 * 1024, File::open(&file.path).map_err(|error| disk("the batch file could not be read:", &file.path, error))?);
            let mut written = 0u64;
            for (index, line) in reader.split(b'\n').enumerate() {
                let line = line.map_err(|error| disk("the batch file could not be read:", &file.path, error))?;
                if index == 0 || written >= file.row_line_count {
                    continue;
                }
                writer.write_all(&line).and_then(|_| writer.write_all(b"\n")).map_err(|error| disk("the rows could not be written:", &temp, error))?;
                hasher.update(&line);
                hasher.update(b"\n");
                written += 1;
            }
            if written != file.row_line_count {
                return Err(external(format!("the batch file {} holds {written} rows, not the {} it said: the rows were not merged", file.name, file.row_line_count)));
            }
            line_count += written;
        }
        writer.flush().map_err(|error| disk("the rows could not be written:", &temp, error))?;
        writer.get_ref().sync_all().map_err(|error| disk("the rows could not be written:", &temp, error))?;
    }
    fs::rename(&temp, rows_path).map_err(|error| disk("the rows could not be put in their place:", rows_path, error))?;
    Ok((line_count, hex::encode(hasher.finalize())))
}

// ---------- the rows of an action, read

/// the outcome of a line of rows.jsonl, read without reading the line whole
fn outcome_of_line(line: &str) -> &str {
    const KEY: &str = "\"outcome\":\"";
    let Some(start) = line.find(KEY) else { return "" };
    let rest = &line[start + KEY.len()..];
    &rest[..rest.find('"').unwrap_or(0)]
}

/// Where the rows of some outcomes lie in a rows.jsonl: made once a file, by reading it through.
/// The rows that are the same are never listed (they are counted): a file of millions of rows is
/// listed by the few that are not
#[derive(Debug, Clone, Default)]
pub struct RowsIndex {
    pub len: u64,
    /// (where the line starts, its outcome as a place in OUTCOME_INDEXED)
    pub place_list: Vec<(u64, u8)>,
    pub line_count: u64,
}

pub const OUTCOME_INDEXED: [&str; 4] = ["different", "missing", "ambiguous", "failed"];

pub fn rows_index_build(rows_path: &Path) -> Result<RowsIndex> {
    let file = File::open(rows_path).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
    let len = file.metadata().map(|meta| meta.len()).unwrap_or(0);
    let mut reader = BufReader::with_capacity(1024 * 1024, file);
    let mut index = RowsIndex { len, ..RowsIndex::default() };
    let mut offset = 0u64;
    let mut line = String::new();
    loop {
        line.clear();
        let read = reader.read_line(&mut line).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
        if read == 0 {
            break;
        }
        index.line_count += 1;
        if let Some(place) = OUTCOME_INDEXED.iter().position(|outcome| *outcome == outcome_of_line(&line)) {
            index.place_list.push((offset, place as u8));
        }
        offset += read as u64;
    }
    Ok(index)
}

/// rows of some outcomes, a page of them: (the rows, how many there are of those outcomes)
pub fn rows_page(rows_path: &Path, index: &RowsIndex, outcome_list: &[String], offset: usize, limit: usize) -> Result<(Vec<Value>, usize)> {
    let wanted: Vec<u8> = OUTCOME_INDEXED.iter().enumerate().filter(|(_, outcome)| outcome_list.is_empty() || outcome_list.iter().any(|one| one == *outcome)).map(|(place, _)| place as u8).collect();
    let place_list: Vec<u64> = index.place_list.iter().filter(|(_, place)| wanted.contains(place)).map(|(offset, _)| *offset).collect();
    let total = place_list.len();
    let mut out = Vec::new();
    if offset >= total || limit == 0 {
        return Ok((out, total));
    }
    use std::io::{Seek, SeekFrom};
    let mut file = File::open(rows_path).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
    for start in &place_list[offset..(offset + limit).min(total)] {
        file.seek(SeekFrom::Start(*start)).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
        let mut reader = BufReader::new(&mut file);
        let mut line = String::new();
        reader.read_line(&mut line).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
        if let Ok(row) = serde_json::from_str::<Value>(line.trim_end()) {
            out.push(row);
        }
    }
    Ok((out, total))
}

/// the line of a row of an action (rows.jsonl), by the id of its row of the source; None when the action has none
/// of it (not run yet, or no such row)
pub fn row_find(rows_path: &Path, row_id: &str) -> Result<Option<Value>> {
    if !rows_path.is_file() {
        return Ok(None);
    }
    let wanted = row_id.to_lowercase();
    let file = File::open(rows_path).map_err(|error| disk("the rows could not be read:", rows_path, error))?;
    let mut reader = BufReader::with_capacity(1024 * 1024, file);
    let mut line = String::new();
    loop {
        line.clear();
        if reader.read_line(&mut line).map_err(|error| disk("the rows could not be read:", rows_path, error))? == 0 {
            return Ok(None);
        }
        // a line naming the id at all, then read whole
        if !line.to_lowercase().contains(&wanted) {
            continue;
        }
        if let Ok(row) = serde_json::from_str::<Value>(line.trim_end()) {
            if row.get("id").and_then(Value::as_str).is_some_and(|id| id.to_lowercase() == wanted) {
                return Ok(Some(row));
            }
        }
    }
}

// ---------- the log of the runs

/// what the runs did, a line a thing, added to and never rewritten
pub struct RunLog {
    file: Mutex<Option<File>>,
}

impl RunLog {
    pub fn open(out_dir: &Path) -> RunLog {
        let path = out_dir.join(LOG_FILE);
        let file = path.parent().and_then(|parent| fs::create_dir_all(parent).ok()).and_then(|_| OpenOptions::new().create(true).append(true).open(&path).ok());
        RunLog { file: Mutex::new(file) }
    }

    /// a line: { time, kind, …what it is about }. The log is said, never needed: a line that
    /// cannot be written stops nothing
    pub fn add(&self, kind: &str, more: Value) {
        let mut line = Map::new();
        line.insert("time".into(), json!(time_now()));
        line.insert("kind".into(), json!(kind));
        if let Value::Object(more) = more {
            line.extend(more);
        }
        if let Ok(mut file) = self.file.lock() {
            if let Some(file) = file.as_mut() {
                let _ = writeln!(file, "{}", Value::Object(line));
                let _ = file.flush();
            }
        }
    }
}

/// the batches of an action as they were cut, kept beside its batch files so an action run again
/// (after a failure, a stop, the tool closed) runs the same batches
pub fn cut_write(temp_dir: &Path, run_id: &str, plan_hash: &str, spec: &ActionSpec, row_count: u64, batch_list: &[Batch]) -> Result<()> {
    json_write(
        &temp_dir.join(CUT_NAME),
        &json!({ "format": CUT_FORMAT, "run": run_id, "planHash": plan_hash, "actionId": spec.id, "actionHash": spec.hash, "batchSize": spec.batch_size, "time": time_now(), "rowCount": row_count, "batchList": batch_list }),
    )
}

/// the batches cut before, when they are of this action of this plan; None: cut anew
pub fn cut_read(temp_dir: &Path, plan_hash: &str, spec: &ActionSpec) -> Option<(u64, Vec<Batch>)> {
    let said = json_file_read(&temp_dir.join(CUT_NAME)).ok()?;
    if text_at(&said, "format") != CUT_FORMAT || text_at(&said, "planHash") != plan_hash || text_at(&said, "actionHash") != spec.hash {
        return None;
    }
    let batch_list: Vec<Batch> = serde_json::from_value(said.get("batchList")?.clone()).ok()?;
    Some((said.get("rowCount").and_then(Value::as_u64).unwrap_or(0), batch_list))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("chkexec-test-{name}-{}", id_new()));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn a_folder_is_held_by_one_run_at_a_time() {
        let dir = scratch("hold");
        assert_eq!(folder_state(&dir).unwrap().0, "empty");
        let first = folder_hold(&dir).unwrap();
        assert!(first.lack.is_none());
        // the file of the hold does not make an empty folder taken
        assert_eq!(folder_state(&dir).unwrap().0, "empty");
        let refused = folder_hold(&dir).err().expect("a second hold of the folder is refused");
        assert!(refused.message.contains("one run at a time"), "{}", refused.message);
        // let go, the folder is held again
        drop(first);
        assert!(folder_hold(&dir).unwrap().lack.is_none());
        fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn a_batch_file_says_how_it_ended() {
        let dir = scratch("batch");
        let path = dir.join(batch_file_name(3, 1, 2));
        let mut writer = BatchWriter::create(&path, &json!({ "format": BATCH_FORMAT, "batch": { "index": 3 } })).unwrap();
        for id in ["a", "b", "c"] {
            writer.row(json!({ "id": id, "outcome": "same" }).as_object().unwrap()).unwrap();
        }
        writer.finish(&json!({ "end": true, "state": "done" })).unwrap();
        let file = batch_file_read(&path).unwrap();
        assert_eq!((file.batch, file.attempt, file.worker), (3, 1, 2));
        assert_eq!(file.row_line_count, 3);
        assert!(file.is_done());
        // an attempt cut off: its rows are there, its last line is not
        let cut_off = dir.join(batch_file_name(4, 1, 1));
        fs::write(&cut_off, "{\"format\":\"dmt.check-exec-batch/1\"}\n{\"id\":\"a\",\"outcome\":\"same\"}\n{\"id\":\"b\",\"outc").unwrap();
        let file = batch_file_read(&cut_off).unwrap();
        assert_eq!(file.state(), "cut-off");
        assert!(!file.is_done());
        assert_eq!(batch_file_list(&dir).unwrap().len(), 2);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn rows_are_merged_and_listed_by_what_is_not_the_same() {
        let dir = scratch("rows");
        let mut file_list = Vec::new();
        for (index, outcome_list) in [vec!["same", "different"], vec!["missing", "same", "same"]].iter().enumerate() {
            let path = dir.join(batch_file_name(index, 1, 1));
            let mut writer = BatchWriter::create(&path, &json!({ "format": BATCH_FORMAT })).unwrap();
            for (row, outcome) in outcome_list.iter().enumerate() {
                writer.row(json!({ "id": format!("{index}-{row}"), "outcome": outcome }).as_object().unwrap()).unwrap();
            }
            writer.finish(&json!({ "end": true, "state": "done" })).unwrap();
            file_list.push(batch_file_read(&path).unwrap());
        }
        let rows_path = dir.join(ROWS_NAME);
        let (line_count, hash) = rows_merge(&rows_path, &file_list.iter().collect::<Vec<_>>()).unwrap();
        assert_eq!(line_count, 5);
        assert_eq!(hash, file_hash(&rows_path).unwrap());
        let index = rows_index_build(&rows_path).unwrap();
        assert_eq!(index.line_count, 5);
        let (row_list, total) = rows_page(&rows_path, &index, &[], 0, 10).unwrap();
        assert_eq!(total, 2);
        assert_eq!(row_list[0]["id"], "0-1");
        assert_eq!(row_list[1]["outcome"], "missing");
        let (row_list, total) = rows_page(&rows_path, &index, &["missing".to_string()], 0, 10).unwrap();
        assert_eq!((row_list.len(), total), (1, 1));
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_time_is_written_as_a_text() {
        let dir = scratch("time");
        let path = dir.join("x.yaml");
        yaml_write(&path, &json!({ "timeCreated": "2026-12-11T23:22:02.874+09:00", "list": [{ "timeEnd": "2026-12-11T23:22:02.874Z", "day": "2026-12-11", "name": "2026 plan" }] }), "").unwrap();
        let text = fs::read_to_string(&path).unwrap();
        assert!(text.contains("timeCreated: '2026-12-11T23:22:02.874+09:00'"), "{text}");
        assert!(text.contains("- timeEnd: '2026-12-11T23:22:02.874Z'"), "{text}");
        assert!(text.contains("day: '2026-12-11'"), "{text}");
        assert!(text.contains("name: 2026 plan"), "{text}");
        assert_eq!(yaml_file_read(&path).unwrap()["list"][0]["day"], "2026-12-11");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_folder_is_new_empty_taken_or_a_run() {
        let dir = scratch("folder");
        assert_eq!(folder_state(&dir.join("not-there")).unwrap().0, "new");
        assert_eq!(folder_state(&dir).unwrap().0, "empty");
        fs::write(dir.join("something.txt"), "x").unwrap();
        assert_eq!(folder_state(&dir).unwrap().0, "taken");
        yaml_write(&dir.join(MANIFEST_NAME), &json!({ "format": OUTPUT_FORMAT, "id": "x" }), "a run").unwrap();
        assert_eq!(folder_state(&dir).unwrap().0, "run");
        assert_eq!(batch_file_parse("b00012_t03_w04.jsonl"), Some((12, 3, 4)));
        assert_eq!(batch_file_parse("cut.json"), None);
        fs::remove_dir_all(dir).unwrap();
    }
}
