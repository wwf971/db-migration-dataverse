//! The config file (doc/chk_impl_exec_tool.md#the-config-file; the mechanism, which the other tools of
//! db-migration-tool take later: doc/dmt_impl_config.md#a-config-folder-beside-the-executable): **a file
//! named `config.yaml` beside the executable**, in the format `dmt.check-exec-config/2`, naming the folders
//! the tool works in. Found at launch, the tool lists what those folders hold for a person to choose from;
//! none found, a person chooses each file through the system's dialogs, as ever.
//!
//! ```text
//! {folder of the executable}/
//!   MigrationCheckExec.exe
//!   config.yaml                 format, description?, connectionFolder, planFolder, outputFolder?,
//!                               outputFolderField? (shown | fixed | hidden), excelSameCell? (value | equal),
//!                               autoExcel? (true | false)
//!   01.コネクション/             connectionFolder: the connection files (yaml), under any names
//!   02.検証計画/                 planFolder: the check plan files (yaml), under any names
//!   03.アウトプット/             outputFolder: the results
//!     {plan}/                     a folder a plan: the one the plan file says (outputFolder), else its name
//!       20261222_20152300+09/     a run: a new folder each Start, named by its time
//! ```
//!
//! **Every path is relative to the folder of the config file, or whole** (`path_of`): the folder is copied
//! to another machine as it is. Where the file is looked for, the first found: `--config PATH` of `chkexec
//! serve` (the file, or its folder), the environment (`CHK_CONFIG`), `config.yaml` beside the executable
//! (beside the `.app` on macOS). A config that is wrong is never a crash: what is wrong is said (a problem
//! each, by a code the page words), and nothing runs until it is put right.
//!
//! What the files of the folders hold is read by `library.rs`; what a run is written into by `run_dir_of`.

use chrono::{DateTime, Local, Offset, TimeZone, Timelike};
use serde_json::{Value, json};
use std::path::{Component, Path, PathBuf};

use crate::value::{text_at, text_of};
use dmt_check::sides_excel::SameCell;

/// the config file looked for beside the executable
pub const FILE_NAME: &str = "config.yaml";
pub const FORMAT: &str = "dmt.check-exec-config/2";
pub const FORMAT_PREFIX: &str = "dmt.check-exec-config/";
pub const FORMAT_NUMBER: i64 = 2;
/// the config file (or its folder) said by the environment, before the one beside the executable
pub const ENV_CONFIG: &str = "CHK_CONFIG";
const KEY_LIST: [&str; 8] = ["format", "description", "connectionFolder", "planFolder", "outputFolder", "outputFolderField", "excelSameCell", "autoExcel"];
/// the output folder on the first page: shown (filled in, a person may choose another), fixed (shown,
/// not changed), hidden (not shown at all)
pub const OUTPUT_FIELD_LIST: [&str; 3] = ["shown", "fixed", "hidden"];

// ---------- what is wrong

/// Something wrong with the config file: its code (worded by the page, `view/Config.jsx`), the key of
/// the config file it is about, the value said there, and what a reader of a file said of it
#[derive(Clone, Debug, PartialEq)]
pub struct Problem {
    pub code: &'static str,
    pub key: String,
    pub value: String,
    pub detail: String,
}

impl Problem {
    pub fn new(code: &'static str, key: &str, value: &str) -> Problem {
        Problem { code, key: key.into(), value: value.into(), detail: String::new() }
    }

    pub fn with_detail(mut self, detail: impl Into<String>) -> Problem {
        self.detail = detail.into();
        self
    }

    /// in English, as the command line and the log say it
    pub fn message(&self) -> String {
        let (key, value, detail) = (&self.key, &self.value, &self.detail);
        match self.code {
            "config-missing" => format!("{value} is not there"),
            "config-unreadable" => format!("{FILE_NAME} cannot be read: {detail}"),
            "format-missing" => format!("{FILE_NAME} says no format: it begins with format: {FORMAT}"),
            "format-other" => format!("{FILE_NAME} says the format {value}, not {FORMAT}"),
            "format-before" => format!("{FILE_NAME} is written in the format {value}, of a version of the tool before: a config file of this version names folders (connectionFolder, planFolder, outputFolder). Write it again (Prepare a folder…)"),
            "format-later" => format!("{FILE_NAME} is written in the format {value}, which this version of the tool does not read yet: update the tool"),
            "key-unknown" => format!("{key} is no key of a config file of this tool"),
            "key-missing" => format!("{key} is not said"),
            "path-empty" => format!("{key} names no folder"),
            "folder-absent" => format!("{key} names {value}, which is not there ({detail})"),
            "folder-is-file" => format!("{key} names {value}, which is a file: it names a folder"),
            "field-unknown" => format!("{key} is {}, not {value}", OUTPUT_FIELD_LIST.join(", ")),
            "same-cell-unknown" => format!("{key} is {}, not {value}", SameCell::SAID_LIST.join(" or ")),
            "auto-excel-unknown" => format!("{key} is true or false, not {value}"),
            "output-needed" => format!("outputFolderField is {value}: the output folder is then the one outputFolder names, which is not said"),
            other => format!("{other}: {key} {value} {detail}"),
        }
    }

    pub fn view(&self) -> Value {
        json!({ "code": self.code, "key": self.key, "value": self.value, "detail": self.detail, "message": self.message() })
    }
}

// ---------- what a config file says

/// a folder a config file names: as it says it, and its whole path
#[derive(Clone, Debug)]
pub struct FolderSaid {
    pub said: String,
    pub path: PathBuf,
}

#[derive(Clone, Debug)]
pub struct Config {
    /// a person's own words of what the folder is for, shown as they are
    pub description: String,
    /// where the connection files are, and where a connection made here is saved
    pub connection: FolderSaid,
    /// where the check plan files are
    pub plan: FolderSaid,
    /// the folder the results are written under: the output folder the first page starts with
    pub output: Option<FolderSaid>,
    /// shown | fixed | hidden
    pub output_field: String,
    /// what a cell with nothing wrong says in a workbook exported, to start with
    pub excel_same_cell: SameCell,
    /// the workbook of a check item written as it ends (autoExcel: on unless said otherwise)
    pub is_auto_excel: bool,
}

/// A config file found at launch: where, how it was found, what it says when that could be read, and
/// every problem of it
#[derive(Clone, Debug)]
pub struct Found {
    pub file: PathBuf,
    /// the folder of the file: what its relative paths are relative to
    pub dir: PathBuf,
    /// option (--config), environment (CHK_CONFIG), beside (the file beside the executable)
    pub from: &'static str,
    pub config: Option<Config>,
    pub problem_list: Vec<Problem>,
}

impl Found {
    pub fn is_sound(&self) -> bool {
        self.config.is_some() && self.problem_list.is_empty()
    }

    /// what the page shows of it (setup/get `config`, config/state)
    pub fn view(&self) -> Value {
        let config = self.config.as_ref();
        let folder = |one: &FolderSaid| json!({ "said": one.said, "path": one.path.to_string_lossy() });
        json!({
            "dir": self.dir.to_string_lossy(),
            "file": self.file.to_string_lossy(),
            "from": self.from,
            // sound: followed; wrong: said, and nothing runs until the file is put right
            "state": if self.is_sound() { "sound" } else { "wrong" },
            "description": config.map(|config| config.description.clone()).unwrap_or_default(),
            "connectionFolder": config.map(|config| folder(&config.connection)),
            "planFolder": config.map(|config| folder(&config.plan)),
            "outputFolder": config.and_then(|config| config.output.as_ref().map(folder)),
            "outputFolderField": config.map(|config| config.output_field.clone()),
            "excelSameCell": config.map(|config| config.excel_same_cell.said()),
            "autoExcel": config.map(|config| config.is_auto_excel),
            "problemList": self.problem_list.iter().map(Problem::view).collect::<Vec<_>>(),
        })
    }
}

// ---------- where it is

/// The folder of the executable; on macOS, the folder beside the `.app` (the executable is inside it)
pub fn exe_dir() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?.to_path_buf();
    // {name}.app/Contents/MacOS/{exe}
    if dir.file_name().is_some_and(|name| name == "MacOS")
        && let Some(bundle) = dir.parent().and_then(Path::parent).filter(|bundle| bundle.extension().is_some_and(|ext| ext == "app"))
    {
        return bundle.parent().map(Path::to_path_buf);
    }
    Some(dir)
}

/// What a relative path a person types is relative to when there is no config file: the folder of the
/// executable (the working folder, where that is not known)
pub fn base_dir() -> PathBuf {
    exe_dir().or_else(|| std::env::current_dir().ok()).unwrap_or_else(|| PathBuf::from("."))
}

/// A path as a person writes it, whole: relative to a folder (either slash, `.` and `..` followed), or
/// whole already
pub fn path_of(base: &Path, said: &str) -> PathBuf {
    let said = said.trim();
    let is_windows_whole = said.len() >= 2 && said.as_bytes()[1] == b':' || said.starts_with("\\\\");
    let raw = if Path::new(said).is_absolute() || is_windows_whole { PathBuf::from(said) } else { base.join(said.replace('\\', "/")) };
    // . and .. taken out by their meaning, never by asking the disk (a folder not there yet is a path too)
    let mut out = PathBuf::new();
    for part in raw.components() {
        match part {
            Component::CurDir => {}
            Component::ParentDir => {
                if !out.pop() {
                    out.push("..");
                }
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// Where the config file is, the first found: said (`--config`: the file, or its folder), the
/// environment, beside the executable. One said is taken even if it is not there (that is said); the
/// one beside the executable only when it is there
pub fn file_find(said: Option<&Path>) -> Option<(PathBuf, &'static str)> {
    let of = |path: &Path| {
        let path = path_of(&std::env::current_dir().unwrap_or_default(), &path.to_string_lossy());
        if path.is_dir() { path.join(FILE_NAME) } else { path }
    };
    if let Some(said) = said {
        return Some((of(said), "option"));
    }
    if let Some(said) = std::env::var_os(ENV_CONFIG).filter(|said| !said.is_empty()) {
        return Some((of(Path::new(&said)), "environment"));
    }
    let beside = exe_dir()?.join(FILE_NAME);
    beside.is_file().then_some((beside, "beside"))
}

/// the config file at launch, read: None when there is none
pub fn launch_find(said: Option<&Path>) -> Option<Found> {
    file_find(said).map(|(file, from)| read(&file, from))
}

// ---------- reading it

/// a folder the config file names: its whole path; one that must be there already is looked at
fn folder_read(dir: &Path, raw: &Value, key: &str, is_needed: bool, must_exist: bool, problem_list: &mut Vec<Problem>) -> Option<FolderSaid> {
    let said = match raw.get(key) {
        None | Some(Value::Null) => {
            if is_needed {
                problem_list.push(Problem::new("key-missing", key, ""));
            }
            return None;
        }
        Some(said) => text_of(said).trim().to_string(),
    };
    if said.is_empty() {
        problem_list.push(Problem::new("path-empty", key, ""));
        return None;
    }
    let path = path_of(dir, &said);
    if path.is_file() {
        problem_list.push(Problem::new("folder-is-file", key, &said));
        return None;
    }
    if must_exist && !path.is_dir() {
        problem_list.push(Problem::new("folder-absent", key, &said).with_detail(path.to_string_lossy()));
        return None;
    }
    Some(FolderSaid { said, path })
}

/// The config file read: what it says, and every problem of it (none: it is followed)
pub fn read(file: &Path, from: &'static str) -> Found {
    let dir = file.parent().map(Path::to_path_buf).unwrap_or_default();
    let mut problem_list = Vec::new();
    let config = config_read(file, &dir, &mut problem_list);
    // a file with anything wrong in it is not followed at all: it is wrong, and said so
    let config = if problem_list.is_empty() { config } else { None };
    Found { file: file.to_path_buf(), dir, from, config, problem_list }
}

fn config_read(file: &Path, dir: &Path, problem_list: &mut Vec<Problem>) -> Option<Config> {
    if !file.is_file() {
        problem_list.push(Problem::new("config-missing", "", &file.to_string_lossy()));
        return None;
    }
    let text = match std::fs::read(file).map_err(|error| error.to_string()).and_then(|bytes| String::from_utf8(bytes).map_err(|_| "it is not a text in UTF-8".to_string())) {
        Ok(text) => text.strip_prefix('\u{feff}').map(str::to_string).unwrap_or(text),
        Err(why) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail(why));
            return None;
        }
    };
    let raw = match dmt_base::yaml::yaml_read(&text) {
        Ok(raw) if raw.is_object() => raw,
        // a file with nothing in it yet (one put there to be filled in): says no format
        Ok(Value::Null) => json!({}),
        Ok(_) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail("a config file is a mapping: format, connectionFolder, planFolder, outputFolder"));
            return None;
        }
        Err(error) => {
            problem_list.push(Problem::new("config-unreadable", "", FILE_NAME).with_detail(error.message));
            return None;
        }
    };
    // its format first: one of another number is not read further
    let format = raw.get("format").map(text_of).unwrap_or_default();
    match dmt_base::yaml::format_number_of(raw.get("format"), FORMAT_PREFIX) {
        _ if format.is_empty() => problem_list.push(Problem::new("format-missing", "format", "")),
        None => problem_list.push(Problem::new("format-other", "format", &format)),
        Some(number) if number > FORMAT_NUMBER => {
            problem_list.push(Problem::new("format-later", "format", &format));
            return None;
        }
        Some(number) if number < FORMAT_NUMBER => {
            problem_list.push(Problem::new("format-before", "format", &format));
            return None;
        }
        Some(_) => {}
    }
    for key in raw.as_object().map(|map| map.keys().cloned().collect::<Vec<_>>()).unwrap_or_default() {
        if !KEY_LIST.contains(&key.as_str()) {
            problem_list.push(Problem::new("key-unknown", &key, ""));
        }
    }
    let connection = folder_read(dir, &raw, "connectionFolder", true, true, problem_list);
    let plan = folder_read(dir, &raw, "planFolder", true, true, problem_list);
    // the output folder is made when a run is: it need not be there
    let output = folder_read(dir, &raw, "outputFolder", false, false, problem_list);
    let output_field = match raw.get("outputFolderField") {
        None | Some(Value::Null) => "shown".to_string(),
        Some(said) => {
            let said = text_of(said).trim().to_string();
            if !OUTPUT_FIELD_LIST.contains(&said.as_str()) {
                problem_list.push(Problem::new("field-unknown", "outputFolderField", &said));
            }
            said
        }
    };
    // fixed or hidden: nobody chooses it on the page, so the file says it
    if output_field != "shown" && OUTPUT_FIELD_LIST.contains(&output_field.as_str()) && output.is_none() && raw.get("outputFolder").is_none_or(Value::is_null) {
        problem_list.push(Problem::new("output-needed", "outputFolder", &output_field));
    }
    let excel_same_cell = match SameCell::of(raw.get("excelSameCell")) {
        Ok(said) => said,
        Err(_) => {
            problem_list.push(Problem::new("same-cell-unknown", "excelSameCell", &raw.get("excelSameCell").map(text_of).unwrap_or_default()));
            SameCell::Value
        }
    };
    // the workbook of a check item written as it ends: on unless the file says no
    let is_auto_excel = match raw.get("autoExcel").filter(|said| !said.is_null()) {
        None => true,
        Some(Value::Bool(said)) => *said,
        Some(other) => {
            problem_list.push(Problem::new("auto-excel-unknown", "autoExcel", &text_of(other)));
            true
        }
    };
    Some(Config { description: text_at(&raw, "description").trim().to_string(), connection: connection?, plan: plan?, output, output_field, excel_same_cell, is_auto_excel })
}

// ---------- writing one

/// What a config file is made of (the folder prepared: api.rs `folder/create`)
pub struct ConfigSaid<'a> {
    pub description: &'a str,
    pub connection_folder: &'a str,
    pub plan_folder: &'a str,
    pub output_folder: &'a str,
    pub output_field: &'a str,
    pub excel_same_cell: SameCell,
    pub is_auto_excel: bool,
}

/// a text of a YAML file between double quotes
fn quoted(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\""))
}

/// The text of a config file: every key with what it means above it, in English and in Japanese, so it
/// is changed by hand
pub fn config_text(said: &ConfigSaid) -> String {
    let mut out = String::new();
    out.push_str("# The config file of the Migration check execution tool (MigrationCheckExec): it stands beside the executable.\n");
    out.push_str("# 移行検証実行ツール（MigrationCheckExec）の設定ファイルです。実行ファイルと同じフォルダーに置きます。\n");
    out.push_str("# A path is relative to this folder (01.xxx, sub/folder, ../shared), or whole (D:\\work\\output).\n");
    out.push_str("# パスは、このフォルダーからの相対パス（01.xxx、sub/folder、../shared）、または絶対パス（D:\\work\\output）で書きます。\n");
    out.push_str(&format!("format: {FORMAT}\n\n"));
    out.push_str("# What this folder is for, shown on the first page (optional).\n# このフォルダーの用途。最初の画面に表示されます（省略可）。\n");
    out.push_str(&format!("description: {}\n\n", quoted(said.description)));
    out.push_str("# The folder of the connection files (yaml). Every connection file in it is listed; a connection made in the tool is saved here.\n");
    out.push_str("# コネクションファイル（yaml）のフォルダー。この中のコネクションファイルが一覧に表示されます。ツールで作成したコネクションもここに保存されます。\n");
    out.push_str(&format!("connectionFolder: {}\n\n", quoted(said.connection_folder)));
    out.push_str("# The folder of the check plan files (yaml). Every plan file in it is listed. A file may have any name.\n");
    out.push_str("# 検証計画ファイル（yaml）のフォルダー。この中の計画ファイルが一覧に表示されます。ファイル名は自由です。\n");
    out.push_str(&format!("planFolder: {}\n\n", quoted(said.plan_folder)));
    out.push_str("# The folder the results are written under: {outputFolder}/{folder of the plan}/{time of the run}.\n");
    out.push_str("# The folder of a plan is its name, unless its plan file says outputFolder (a path relative to this folder).\n");
    out.push_str("# 結果の出力先フォルダー：{outputFolder}/{計画のフォルダー}/{実行日時}。\n");
    out.push_str("# 計画のフォルダーは計画名です。計画ファイルに outputFolder（このフォルダーからの相対パス）があれば、そちらになります。\n");
    out.push_str(&format!("outputFolder: {}\n\n", quoted(said.output_folder)));
    out.push_str("# The output folder on the first page: shown (filled in, another may be chosen), fixed (shown, not changed), hidden (not shown).\n");
    out.push_str("# 最初の画面の出力先フォルダー：shown（入力済みで表示、変更可）、fixed（表示、変更不可）、hidden（表示しない）。\n");
    out.push_str(&format!("outputFolderField: {}\n\n", said.output_field));
    out.push_str("# A cell with nothing wrong in an Excel workbook exported: value (what it holds), equal (＝). Chosen again when exporting.\n");
    out.push_str("# エクスポートする Excel の、問題のないセル：value（値を書く）、equal（＝ と書く）。エクスポート時に変更できます。\n");
    out.push_str(&format!("excelSameCell: {}\n\n", said.excel_same_cell.said()));
    out.push_str("# When a check item ends, an Excel workbook of its rows with problems is written at once: true, false.\n");
    out.push_str("# It goes into the folder the check item names in its plan file (outputFolder, relative to the output folder), else into export/ of the run.\n");
    out.push_str("# 検証項目が終わるたびに、問題のある行の Excel ブックを自動で書き出します：true、false。\n");
    out.push_str("# 保存先は、計画ファイルで検証項目に指定したフォルダー（outputFolder、出力フォルダーからの相対パス）、指定がなければ実行のフォルダーの export/ です。\n");
    out.push_str(&format!("autoExcel: {}\n", said.is_auto_excel));
    out
}

// ---------- the folders of the runs

/// The name of the folder of a run started at a time: its local time to the hundredth of a second,
/// sortable, with its zone, as every time the tools show carries it (`20261222_20152300+09`; `+0530` of a
/// zone not of whole hours)
pub fn run_folder_name<Tz: TimeZone>(time: &DateTime<Tz>) -> String {
    let offset = time.offset().fix().local_minus_utc();
    let (sign, offset) = if offset < 0 { ('-', -offset) } else { ('+', offset) };
    let (hour, minute) = (offset / 3600, offset % 3600 / 60);
    let zone = if minute == 0 { format!("{sign}{hour:02}") } else { format!("{sign}{hour:02}{minute:02}") };
    let local = time.naive_local();
    format!("{}{:02}{zone}", local.format("%Y%m%d_%H%M%S"), (local.nanosecond() / 10_000_000).min(99))
}

/// The folder a run started now is written into: a new folder of the folder of its plan, named by the
/// time; two started in one hundredth of a second, the second `_2` after it, so a run never meets another
pub fn run_folder_new(dir: &Path) -> PathBuf {
    run_folder_at(dir, &run_folder_name(&Local::now()))
}

/// the same under a name already made (the time a run starts, said once where more than its folder is named by it)
pub fn run_folder_at(dir: &Path, name: &str) -> PathBuf {
    let mut path = dir.join(name);
    let mut count = 2;
    while path.exists() {
        path = dir.join(format!("{name}_{count}"));
        count += 1;
    }
    path
}

/// a name as a folder takes it: what a file system refuses replaced, its ends trimmed, at most 80 characters
pub fn folder_name_safe(name: &str) -> String {
    let cleaned: String = name.chars().map(|one| if one.is_control() || "<>:\"/\\|?*".contains(one) { '_' } else { one }).collect();
    let trimmed = cleaned.trim().trim_matches('.').trim();
    trimmed.chars().take(80).collect::<String>().trim().to_string()
}

// ---------- placeholders of a path

/// what a placeholder of a path stands for: a number (written with digits when asked: `${index:02}`), or a
/// text (made a folder name: what no file system takes written `_`)
#[derive(Debug, Clone, PartialEq)]
pub enum PathValue {
    Number(i64),
    Text(String),
}

/// A folder a plan file says with its placeholders filled in (doc/chk_impl_exec_tool.md#placeholders-of-a-path):
/// `${name}` is what the name stands for; a number takes how many digits it is written with, zeros before it:
/// `${index:02}` (and, read the same: `${index:2}`, `${index:02d}`, `${index%2d}`, `${index%02d}`). The names
/// there are, are those given (of a plan, of a check item). Refused, saying what is wrong and what there is:
/// a name unknown, digits asked of a text, a placeholder not closed
pub fn path_expand(said: &str, var_list: &[(&str, PathValue)]) -> std::result::Result<String, String> {
    let known = || var_list.iter().map(|(name, _)| format!("${{{name}}}")).collect::<Vec<_>>().join(", ");
    let mut out = String::new();
    let mut rest = said;
    while let Some(start) = rest.find("${") {
        out.push_str(&rest[..start]);
        let after = &rest[start + 2..];
        let Some(end) = after.find('}') else {
            return Err(format!("{said}: a placeholder is written ${{name}}, closed by }}"));
        };
        let inner = &after[..end];
        let (name, format) = match inner.find([':', '%']) {
            Some(at) => (inner[..at].trim(), Some(inner[at + 1..].trim())),
            None => (inner.trim(), None),
        };
        let Some((_, value)) = var_list.iter().find(|(one, _)| *one == name) else {
            return Err(format!("{said}: ${{{name}}} is no placeholder here (there are: {})", known()));
        };
        // how many digits: 2, 02, 2d, 02d
        let width = match format {
            None => None,
            Some(format) => {
                let digits = format.strip_suffix('d').unwrap_or(format);
                match digits.parse::<usize>() {
                    Ok(width) if (1..=9).contains(&width) && digits.chars().all(|one| one.is_ascii_digit()) => Some(width),
                    _ => return Err(format!("{said}: ${{{inner}}} does not say a number of digits (written ${{{name}:02}})")),
                }
            }
        };
        match (value, width) {
            (PathValue::Number(number), Some(width)) => out.push_str(&format!("{number:0width$}")),
            (PathValue::Number(number), None) => out.push_str(&number.to_string()),
            (PathValue::Text(_), Some(_)) => return Err(format!("{said}: ${{{inner}}} asks digits of a text: only a number takes them")),
            (PathValue::Text(text), None) => out.push_str(&folder_name_safe(text)),
        }
        rest = &after[end + 1..];
    }
    out.push_str(rest);
    Ok(out)
}

/// what the placeholders of the folder of a plan stand for: its place in the list of the first page, its
/// name (also `plan`), its id, the number of its version
pub fn plan_var_list(index: i64, name: &str, id: &str, version: i64) -> Vec<(&'static str, PathValue)> {
    vec![
        ("index", PathValue::Number(index)),
        ("name", PathValue::Text(name.to_string())),
        ("plan", PathValue::Text(name.to_string())),
        ("id", PathValue::Text(id.to_string())),
        ("version", PathValue::Number(version)),
    ]
}

/// what a check item is to the placeholders of its folder
pub struct ActionSaid<'a> {
    /// its place among the check items that run, from 1
    pub index: i64,
    pub name: &'a str,
    pub id: &'a str,
    pub kind: &'a str,
    pub source_table: &'a str,
    pub target_table: &'a str,
    pub plan: &'a str,
    pub plan_index: i64,
    pub version: i64,
    /// the name of the folder of the run (its time)
    pub run: &'a str,
}

/// what the placeholders of the folder of a check item stand for
pub fn action_var_list(said: &ActionSaid) -> Vec<(&'static str, PathValue)> {
    vec![
        ("index", PathValue::Number(said.index)),
        ("name", PathValue::Text(said.name.to_string())),
        ("id", PathValue::Text(said.id.to_string())),
        ("kind", PathValue::Text(said.kind.to_string())),
        ("sourceTable", PathValue::Text(said.source_table.to_string())),
        ("targetTable", PathValue::Text(said.target_table.to_string())),
        ("plan", PathValue::Text(said.plan.to_string())),
        ("planIndex", PathValue::Number(said.plan_index)),
        ("version", PathValue::Number(said.version)),
        ("run", PathValue::Text(said.run.to_string())),
    ]
}

/// The placeholders there are, by what a folder is of, and which stand for a number: what the app holds its
/// own list against before it writes a plan file (tests/format_test.py)
pub fn placeholder_list() -> Value {
    let plan = plan_var_list(0, "", "", 0);
    let action = action_var_list(&ActionSaid { index: 0, name: "", id: "", kind: "", source_table: "", target_table: "", plan: "", plan_index: 0, version: 0, run: "" });
    let name_list = |list: &[(&'static str, PathValue)]| list.iter().map(|(name, _)| *name).collect::<Vec<_>>();
    let mut number_list: Vec<&str> = plan.iter().chain(action.iter()).filter(|(_, value)| matches!(value, PathValue::Number(_))).map(|(name, _)| *name).collect();
    number_list.sort();
    number_list.dedup();
    json!({ "plan": name_list(&plan), "action": name_list(&action), "number": number_list })
}

/// The folder of a plan under the output folder: the one its plan file says (`outputFolder`: relative to
/// the output folder, or whole), else its name made a folder name (its id, when it has no name)
pub fn plan_dir_of(output_dir: &Path, plan_output_folder: &str, plan_name: &str, plan_id: &str) -> PathBuf {
    if !plan_output_folder.trim().is_empty() {
        return path_of(output_dir, plan_output_folder);
    }
    let name = Some(folder_name_safe(plan_name)).filter(|name| !name.is_empty()).or_else(|| Some(folder_name_safe(plan_id)).filter(|name| !name.is_empty())).unwrap_or_else(|| "plan".to_string());
    output_dir.join(name)
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::FixedOffset;

    fn folder(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("chkexec-test-config-{name}-{}", crate::output::id_new()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn code_list(found: &Found) -> Vec<(&str, &str)> {
        found.problem_list.iter().map(|one| (one.code, one.key.as_str())).collect()
    }

    const GOOD: &str = "format: dmt.check-exec-config/2\ndescription: rehearsal 2\nconnectionFolder: 01.コネクション\nplanFolder: plans\\2026\noutputFolder: ../out\noutputFolderField: fixed\nexcelSameCell: equal\n";

    fn good_folder() -> PathBuf {
        let dir = folder("good");
        for sub in ["01.コネクション", "plans/2026"] {
            std::fs::create_dir_all(dir.join(sub)).unwrap();
        }
        std::fs::write(dir.join(FILE_NAME), GOOD).unwrap();
        dir
    }

    #[test]
    fn a_path_takes_what_its_placeholders_stand_for() {
        let var_list = [("index", PathValue::Number(3)), ("name", PathValue::Text("郵便番号: A/B".into())), ("version", PathValue::Number(12))];
        let expand = |said: &str| path_expand(said, &var_list);
        assert_eq!(expand("01.マスタ比較/郵便番号").unwrap(), "01.マスタ比較/郵便番号");
        // a number written with digits, however it is asked; a name made a folder name (its slash is no folder)
        for said in ["${index:02}.${name}", "${index:2}.${name}", "${index:02d}.${name}", "${index%2d}.${name}", "${index%02d}.${name}", "${ index : 02 }.${name}"] {
            assert_eq!(expand(said).unwrap(), "03.郵便番号_ A_B", "{said}");
        }
        assert_eq!(expand("v${version}/${index:04}/${index}").unwrap(), "v12/0003/3");
        // what is wrong is said with what there is
        assert!(expand("${order:02}").unwrap_err().contains("${order} is no placeholder here (there are: ${index}, ${name}, ${version})"));
        assert!(expand("${name:02}").unwrap_err().contains("asks digits of a text"));
        assert!(expand("${index:x}").unwrap_err().contains("does not say a number of digits"));
        assert!(expand("${index:0}").unwrap_err().contains("does not say a number of digits"));
        assert!(expand("a/${index").unwrap_err().contains("closed by }"));
    }

    #[test]
    fn a_config_file_is_read() {
        let dir = good_folder();
        let found = read(&dir.join(FILE_NAME), "option");
        assert!(found.is_sound(), "{:?}", found.problem_list);
        let config = found.config.as_ref().unwrap();
        assert_eq!(config.description, "rehearsal 2");
        // the workbook of a check item written as it ends: on unless the file says no; a word that is neither is said
        assert!(config.is_auto_excel);
        std::fs::write(dir.join(FILE_NAME), format!("{GOOD}autoExcel: false\n")).unwrap();
        assert!(!read(&dir.join(FILE_NAME), "option").config.unwrap().is_auto_excel);
        std::fs::write(dir.join(FILE_NAME), format!("{GOOD}autoExcel: sometimes\n")).unwrap();
        assert_eq!(read(&dir.join(FILE_NAME), "option").problem_list.iter().map(|one| one.code).collect::<Vec<_>>(), ["auto-excel-unknown"]);
        std::fs::write(dir.join(FILE_NAME), GOOD).unwrap();
        // relative to the folder of the file, either slash, .. followed; the output folder need not be there
        assert_eq!(config.connection.path, dir.join("01.コネクション"));
        assert_eq!(config.plan.path, dir.join("plans").join("2026"));
        assert_eq!(config.output.as_ref().unwrap().path, dir.parent().unwrap().join("out"));
        assert_eq!((config.output_field.as_str(), config.excel_same_cell), ("fixed", SameCell::Equal));
        let view = found.view();
        assert_eq!((text_at(&view, "state"), text_at(&view, "outputFolderField"), text_at(&view, "excelSameCell")), ("sound", "fixed", "equal"));
        assert_eq!(text_at(&view["planFolder"], "said"), "plans\\2026");
        // a file said is the one taken (its folder said: the file in it), before the environment and the one beside the executable
        assert_eq!(file_find(Some(&dir)), Some((dir.join(FILE_NAME), "option")));
        assert_eq!(file_find(Some(&dir.join(FILE_NAME))), Some((dir.join(FILE_NAME), "option")));
        // what is not said: shown, its value, no output folder
        std::fs::write(dir.join(FILE_NAME), "format: dmt.check-exec-config/2\nconnectionFolder: 01.コネクション\nplanFolder: plans/2026\n").unwrap();
        let found = read(&dir.join(FILE_NAME), "beside");
        let config = found.config.as_ref().unwrap();
        assert!(config.output.is_none());
        assert_eq!((config.output_field.as_str(), config.excel_same_cell), ("shown", SameCell::Value));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn what_is_wrong_is_said_never_a_crash() {
        // no file, no YAML, not a mapping, an empty file
        assert_eq!(code_list(&read(Path::new("/no/such/chkexec/config.yaml"), "option")), [("config-missing", "")]);
        let dir = folder("wrong");
        let file = dir.join(FILE_NAME);
        std::fs::write(&file, "format: [unclosed\n").unwrap();
        assert_eq!(code_list(&read(&file, "beside")), [("config-unreadable", "")]);
        std::fs::write(&file, "- a list\n").unwrap();
        assert_eq!(code_list(&read(&file, "beside")), [("config-unreadable", "")]);
        std::fs::write(&file, "").unwrap();
        assert_eq!(code_list(&read(&file, "beside")), [("format-missing", "format"), ("key-missing", "connectionFolder"), ("key-missing", "planFolder")]);
        // a format of another number is not read further: a later one, and the one of the config folder before
        std::fs::write(&file, "format: dmt.check-exec-config/3\nmode: x\n").unwrap();
        assert_eq!(code_list(&read(&file, "beside")), [("format-later", "format")]);
        std::fs::write(&file, "format: dmt.check-exec-config/1\nmode: fixed-run\n").unwrap();
        let found = read(&file, "beside");
        assert_eq!(code_list(&found), [("format-before", "format")]);
        assert!(found.problem_list[0].message().contains("Prepare a folder"));
        // every key wrong, each said
        std::fs::write(dir.join("a-file"), b"x").unwrap();
        std::fs::write(&file, "format: dmt.resource/1\ncolour: red\nconnectionFolder: missing\nplanFolder: a-file\noutputFolder: ''\noutputFolderField: locked\nexcelSameCell: both\n").unwrap();
        let found = read(&file, "beside");
        assert!(found.config.is_none());
        assert_eq!(
            code_list(&found),
            [
                ("format-other", "format"),
                ("key-unknown", "colour"),
                ("folder-absent", "connectionFolder"),
                ("folder-is-file", "planFolder"),
                ("path-empty", "outputFolder"),
                ("field-unknown", "outputFolderField"),
                ("same-cell-unknown", "excelSameCell"),
            ]
        );
        assert!(found.problem_list[2].message().contains("missing"));
        let view = found.view();
        assert_eq!(text_at(&view, "state"), "wrong");
        assert_eq!(view["problemList"].as_array().map(Vec::len), Some(7));
        // fixed or hidden: the file names the output folder
        std::fs::create_dir_all(dir.join("c")).unwrap();
        std::fs::write(&file, "format: dmt.check-exec-config/2\nconnectionFolder: c\nplanFolder: c\noutputFolderField: hidden\n").unwrap();
        assert_eq!(code_list(&read(&file, "beside")), [("output-needed", "outputFolder")]);
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn a_config_file_written_is_read_back() {
        let dir = folder("written");
        for sub in ["01.コネクション", "02.検証計画"] {
            std::fs::create_dir_all(dir.join(sub)).unwrap();
        }
        let text = config_text(&ConfigSaid { description: "本番 \"リハーサル\"", connection_folder: "01.コネクション", plan_folder: "02.検証計画", output_folder: "03.アウトプット", output_field: "hidden", excel_same_cell: SameCell::Equal, is_auto_excel: true });
        std::fs::write(dir.join(FILE_NAME), &text).unwrap();
        let found = read(&dir.join(FILE_NAME), "beside");
        assert!(found.is_sound(), "{:?}\n{text}", found.problem_list);
        let config = found.config.unwrap();
        assert_eq!((config.description.as_str(), config.output_field.as_str(), config.excel_same_cell), ("本番 \"リハーサル\"", "hidden", SameCell::Equal));
        assert_eq!(config.output.unwrap().path, dir.join("03.アウトプット"));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn a_path_is_relative_to_a_folder_or_whole() {
        let base = Path::new("/tool/folder");
        assert_eq!(path_of(base, "01.x"), PathBuf::from("/tool/folder/01.x"));
        assert_eq!(path_of(base, "sub\\deep/./x"), PathBuf::from("/tool/folder/sub/deep/x"));
        assert_eq!(path_of(base, "../shared/out"), PathBuf::from("/tool/shared/out"));
        assert_eq!(path_of(base, " /abs/path "), PathBuf::from("/abs/path"));
        assert_eq!(path_of(base, "D:\\work\\out"), PathBuf::from("D:\\work\\out"));
    }

    #[test]
    fn a_run_folder_is_named_by_its_local_time_with_its_zone() {
        let at = |offset: i32| FixedOffset::east_opt(offset).unwrap().with_ymd_and_hms(2026, 12, 22, 20, 15, 23).unwrap();
        assert_eq!(run_folder_name(&at(9 * 3600)), "20261222_20152300+09");
        assert_eq!(run_folder_name(&(at(9 * 3600) + chrono::TimeDelta::milliseconds(470))), "20261222_20152347+09");
        assert_eq!(run_folder_name(&at(5 * 3600 + 1800)), "20261222_20152300+0530");
        assert_eq!(run_folder_name(&at(-3 * 3600)), "20261222_20152300-03");
        assert_eq!(run_folder_name(&at(0)), "20261222_20152300+00");
        // sortable: a later time a later name
        assert!(run_folder_name(&at(9 * 3600)) < run_folder_name(&(at(9 * 3600) + chrono::TimeDelta::seconds(60))));
        // two at one time never meet
        let dir = folder("runs");
        let first = run_folder_new(&dir);
        std::fs::create_dir_all(&first).unwrap();
        let second = run_folder_new(&dir);
        assert_ne!(first, second);
        assert_eq!(second.parent(), Some(dir.as_path()));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn the_folder_of_a_plan_is_the_one_it_says_else_its_name() {
        let out = Path::new("/out");
        assert_eq!(plan_dir_of(out, "", "マスタ比較: 郵便番号/駅", "p1"), PathBuf::from("/out/マスタ比較_ 郵便番号_駅"));
        assert_eq!(plan_dir_of(out, "", " .. ", "p1"), PathBuf::from("/out/p1"));
        assert_eq!(plan_dir_of(out, "01.マスタ比較/郵便番号", "x", "p1"), PathBuf::from("/out/01.マスタ比較/郵便番号"));
        assert_eq!(plan_dir_of(out, "..\\elsewhere", "x", "p1"), PathBuf::from("/elsewhere"));
        assert_eq!(plan_dir_of(out, "/whole/place", "x", "p1"), PathBuf::from("/whole/place"));
    }
}
