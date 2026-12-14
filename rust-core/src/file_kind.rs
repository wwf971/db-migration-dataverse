//! What each kind of resource puts into its file (`dmt/file/file_kind.py`, doc/dmt_impl_file.md#what-a-file-holds),
//! declared in one place: FILE_KIND.
//!
//! A resource is one item of the workspace object, or a few under its key ({db}.canvas.{id}, {plan}.scope.{id}).
//! Its file holds its main item and the parts its kind declares, each item at its head: never its other
//! versions, never a secret, never run data, never what was made from it.
//!
//! ```text
//! label, path_prefix   what a person calls it; where it stands in the path system (/database/{id})
//! tool_list            the tools taking it (app/frontend/src/tool.js)
//! part_list            the parts under its key that go into its file ('.canvas.*': every key starting so)
//! draft                the part holding what a person changed and did not save yet ({plan}.draft)
//! container, lang      the container a new file is written in; the language of the main item in the workspace
//! secret_key_list      keys never written into a file, wherever they stand in its data
//! is_external          a file of it can be opened as External
//! is_read_only         what a file of it holds is never changed here (a report)
//! is_run_file          the files of its run folder go into its file (a report: every row's outcome)
//! bare_format          a file whose format starts so is read as a resource of the kind, its main item alone
//! held_under           a kind held by another resource (a scope): its key {holder}{held_under}{id}
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid};

pub const TOOL_MIGRATION: &str = "migration";
pub const TOOL_CHECK: &str = "check";
pub const TOOL_SQL2FETCHXML: &str = "sql2fetchxml";
pub const TOOL_CHECK_INPUT: &str = "check-input";
pub const TOOL_LIST: [&str; 4] = [TOOL_MIGRATION, TOOL_CHECK, TOOL_CHECK_INPUT, TOOL_SQL2FETCHXML];
const TOOL_BASE_LIST: &[&str] = &[TOOL_MIGRATION, TOOL_CHECK, TOOL_CHECK_INPUT];
/// the folder of a pack (zip) holding the files of the run folder of its resource
pub const RUN_FILE_FOLDER: &str = "run";

pub fn tool_label(tool: &str) -> &str {
    match tool {
        TOOL_MIGRATION => "Migration",
        TOOL_CHECK => "Migration check",
        TOOL_CHECK_INPUT => "Migration check input",
        TOOL_SQL2FETCHXML => "SQL to FetchXML",
        other => other,
    }
}

pub struct FileKind {
    pub kind: &'static str,
    pub label: &'static str,
    pub path_prefix: Option<&'static str>,
    pub tool_list: &'static [&'static str],
    pub part_list: &'static [&'static str],
    pub draft: &'static str,
    pub container: &'static str,
    pub lang: &'static str,
    pub secret_key_list: &'static [&'static str],
    pub is_external: bool,
    pub is_read_only: bool,
    pub is_run_file: bool,
    pub bare_format: &'static str,
    pub held_under: &'static str,
    pub path_part: &'static str,
    pub holder_kind_list: &'static [&'static str],
}

const BASE: FileKind = FileKind {
    kind: "",
    label: "",
    path_prefix: None,
    tool_list: TOOL_BASE_LIST,
    part_list: &[],
    draft: "",
    container: "yaml",
    lang: "yaml",
    secret_key_list: &[],
    is_external: true,
    is_read_only: false,
    is_run_file: false,
    bare_format: "",
    held_under: "",
    path_part: "",
    holder_kind_list: &[],
};

/// the kinds, in python's order
pub const FILE_KIND: [FileKind; 9] = [
    FileKind { kind: "connection", label: "Connection", path_prefix: Some("/connection/"), secret_key_list: &crate::resource::SECRET_KEY_LIST, ..BASE },
    FileKind { kind: "pool", label: "Connection pool", path_prefix: Some("/pool/"), ..BASE },
    // a database with its active reading: the heads of its name lists and canvases, its scopes and migration orders
    FileKind {
        kind: "database",
        label: "Database",
        path_prefix: Some("/database/"),
        part_list: &[".table-list", ".choice-list", ".canvas.*", ".scope.*", ".table-order.*"],
        container: "zip",
        ..BASE
    },
    FileKind { kind: "mig-plan", label: "Migration plan", path_prefix: Some("/mig-plan/"), tool_list: &[TOOL_MIGRATION], part_list: &[".scope.*"], draft: ".draft", lang: "json", ..BASE },
    FileKind { kind: "check-plan", label: "Migration check plan", path_prefix: Some("/check/plan/"), tool_list: &[TOOL_CHECK], part_list: &[".scope.*"], draft: ".draft", lang: "json", ..BASE },
    FileKind { kind: "diagram", label: "Diagram", path_prefix: Some("/diagram/"), tool_list: &[TOOL_MIGRATION], ..BASE },
    FileKind {
        kind: "mig-report",
        label: "Migration execution report",
        path_prefix: Some("/mig-report/"),
        tool_list: &[TOOL_MIGRATION],
        part_list: &[".plan", ".exec"],
        container: "zip",
        lang: "json",
        is_read_only: true,
        is_run_file: true,
        bare_format: "dmt.mig-report/",
        ..BASE
    },
    // a scope of a database or of a plan: a part of what holds it, written alone and imported into a holder a person chooses
    FileKind {
        kind: "scope",
        label: "Scope",
        path_prefix: None,
        held_under: ".scope.",
        path_part: "/scope/",
        holder_kind_list: &["database", "check-plan", "mig-plan"],
        is_external: false,
        ..BASE
    },
    FileKind {
        kind: "check-report",
        label: "Migration check execution report",
        path_prefix: Some("/check/report/"),
        tool_list: &[TOOL_CHECK],
        part_list: &[".plan", ".exec"],
        container: "zip",
        lang: "json",
        is_read_only: true,
        is_run_file: true,
        bare_format: "dmt.check-report/",
        ..BASE
    },
];

pub fn file_kind(kind: &str) -> Option<&'static FileKind> {
    FILE_KIND.iter().find(|one| one.kind == kind)
}

pub fn kind_declared(kind: &str) -> Result<&'static FileKind> {
    file_kind(kind).ok_or_else(|| {
        let said = if kind.is_empty() { "thing" } else { kind };
        invalid(format!("a {said} is not written as a file: a file holds one of {}", FILE_KIND.iter().map(|one| one.kind).collect::<Vec<_>>().join(", ")))
    })
}

/// the kinds a file may hold, as the app asks for them
pub fn kind_list() -> Vec<Value> {
    FILE_KIND
        .iter()
        .map(|one| {
            let mut out = Map::new();
            out.insert("kind".into(), json!(one.kind));
            out.insert("label".into(), json!(one.label));
            out.insert("pathPrefix".into(), json!(one.path_prefix));
            out.insert("toolList".into(), json!(one.tool_list));
            out.insert("container".into(), json!(one.container));
            out.insert("isExternal".into(), json!(one.is_external));
            out.insert("isReadOnly".into(), json!(one.is_read_only));
            out.insert("isRunFile".into(), json!(one.is_run_file));
            out.insert("partList".into(), json!(one.part_list));
            if !one.held_under.is_empty() {
                out.insert("heldUnder".into(), json!(one.held_under));
                out.insert("pathPart".into(), json!(one.path_part));
                out.insert("holderKindList".into(), json!(one.holder_kind_list));
            }
            Value::Object(out)
        })
        .collect()
}

/// the kind a file holding a main item alone is of (its format starts with the kind's bare format)
pub fn kind_of_bare(value: &Value) -> Option<&'static str> {
    let said = value.get("format").filter(|one| dmt_base::value::truthy(Some(one))).map(dmt_base::value::text_of).unwrap_or_default();
    if !value.is_object() {
        return None;
    }
    FILE_KIND.iter().find(|one| !one.bare_format.is_empty() && said.starts_with(one.bare_format)).map(|one| one.kind)
}

fn part_match(pattern: &str, suffix: &str) -> bool {
    match pattern.strip_suffix('*') {
        Some(head) => suffix.starts_with(head) && suffix.len() > head.len(),
        None => suffix == pattern,
    }
}

/// the part a key is of a resource: Some("") its main item, its suffix ('.scope.ab') when its kind puts it into
/// its file (or its draft, when taken); None when it is no part of it
pub fn part_of(kind: &str, main_key: &str, key: &str, is_draft_taken: bool) -> Option<String> {
    if key == main_key {
        return Some(String::new());
    }
    let suffix = key.strip_prefix(main_key).filter(|rest| rest.starts_with('.'))?;
    let declared = file_kind(kind)?;
    if is_draft_taken && !declared.draft.is_empty() && suffix == declared.draft {
        return Some(suffix.to_string());
    }
    declared.part_list.iter().any(|pattern| part_match(pattern, suffix)).then(|| suffix.to_string())
}

pub fn draft_of(kind: &str) -> &'static str {
    file_kind(kind).map(|one| one.draft).unwrap_or("")
}

/// (the key of its holder, its own id) of a key of a held kind
pub fn held_key_split(kind: &str, key: &str) -> Result<(String, String)> {
    let declared = kind_declared(kind)?;
    let under = declared.held_under;
    match key.rfind(under).filter(|_| !under.is_empty()) {
        Some(at) => Ok((key[..at].to_string(), key[at + under.len()..].to_string())),
        None => Err(invalid(format!("{key} is no key of a {}: it is {{holder}}{under}{{id}}", declared.label.to_lowercase()))),
    }
}

/// the path of a resource of the app; of a held kind, given the kind of its holder
pub fn path_of(kind: &str, key: &str, holder_kind: &str) -> Result<String> {
    let declared = kind_declared(kind)?;
    if !declared.held_under.is_empty() {
        let (holder_key, own) = held_key_split(kind, key)?;
        if !declared.holder_kind_list.contains(&holder_kind) {
            return Err(invalid(format!(
                "a {} is held by one of {}, not by {}",
                declared.label.to_lowercase(),
                declared.holder_kind_list.join(", "),
                if holder_kind.is_empty() { "nothing" } else { holder_kind }
            )));
        }
        return Ok(format!("{}{}{own}", path_of(holder_kind, &holder_key, "")?, declared.path_part));
    }
    Ok(format!("{}{key}", declared.path_prefix.unwrap_or("")))
}

pub fn tool_takes(kind: &str, tool: &str) -> bool {
    file_kind(kind).is_some_and(|one| one.tool_list.contains(&tool))
}

/// the data of an item with every key naming a secret cut, wherever it stands
pub fn secret_cut(kind: &str, data: &Value) -> Value {
    let key_list = file_kind(kind).map(|one| one.secret_key_list).unwrap_or(&[]);
    if key_list.is_empty() {
        return data.clone();
    }
    fn cut(value: &Value, key_list: &[&str]) -> Value {
        match value {
            Value::Object(map) => Value::Object(map.iter().filter(|(key, _)| !key_list.contains(&key.as_str())).map(|(key, one)| (key.clone(), cut(one, key_list))).collect()),
            Value::Array(list) => Value::Array(list.iter().map(|one| cut(one, key_list)).collect()),
            other => other.clone(),
        }
    }
    cut(data, key_list)
}

/// the container a new file of a kind is written in
pub fn resource_file_container(kind: &str) -> &'static str {
    file_kind(kind).map(|one| one.container).unwrap_or("yaml")
}

/// (kind, key) of the resource a path of the app names, the path of its page or of what it holds
/// (/database/{id}/canvas/{c}: the database); a held one standing under it (/database/{id}/scope/{s}: the scope
/// {id}.scope.{s}) before its holder. None when it names no resource written as a file
pub fn kind_of_path(path: &str) -> Option<(String, String)> {
    let mut prefixed: Vec<&FileKind> = FILE_KIND.iter().filter(|one| one.path_prefix.is_some()).collect();
    prefixed.sort_by_key(|one| std::cmp::Reverse(one.path_prefix.map(str::len).unwrap_or(0)));
    for one in prefixed {
        let prefix = one.path_prefix.unwrap_or("");
        let Some(rest) = path.strip_prefix(prefix) else { continue };
        let (key, rest) = rest.split_once('/').unwrap_or((rest, ""));
        if key.is_empty() {
            continue;
        }
        let rest = format!("/{rest}");
        for held in FILE_KIND.iter().filter(|held| !held.held_under.is_empty() && held.holder_kind_list.contains(&one.kind)) {
            if let Some(own) = rest.strip_prefix(held.path_part) {
                let own = own.split('/').next().unwrap_or("");
                if !own.is_empty() {
                    return Some((held.kind.to_string(), format!("{key}{}{own}", held.held_under)));
                }
            }
        }
        return Some((one.kind.to_string(), key.to_string()));
    }
    None
}
