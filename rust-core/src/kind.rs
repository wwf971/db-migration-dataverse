//! The plugins of the framework as the Rust side holds them today (doc/dmt_core_resource.md; python's
//! `dmt/kind/kind_declare.py`, `kind_graph.py`, `kind_before.py`): their declarations read from their folders, and
//! what their instances hold read from the files of each instance (the framework's formats, the same whichever
//! program wrote them). What a plugin does (its actions, its special exports, an item loaded or removed) is python's:
//! the one api is passed on whole (doc/dmt_impl_rust.md#passing-on).
//!
//! ```text
//! plugin_list()                         the plugins there are, by id: plugins/ beside the backend, or DMT_PLUGIN_DIR
//! kind_graph(project, root, has_list)   the plugins of a workspace as nodes of the graph of a tool:
//!                                         {root}/plugin                      plugin-list (when has_list)
//!                                         {root}/plugin/{plugin}             plugin.{plugin}
//!                                         {root}/plugin/{plugin}/{node}/{id} plugin.{plugin}.{node}: an item of a held
//!                                                                            type that says its word in paths
//! kind_path_parse(path)                 { plugin, node, item, rest } of such a path, else None
//! kind_rename(project, path, name)      an item of a plugin given another name, by its path: its record written
//! before_of(file kind, part)            the plugin keeping a part of a file written before it was made, else None
//! ```

use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use dmt_base::error::{Result, invalid, not_found};
use dmt_base::value::{list_at, text_at, text_of, truthy};

use crate::fileio::{yaml_read, yaml_write_atomic};
use crate::graph::count_said;
use crate::project::Project;

pub const SEGMENT: &str = "plugin";
pub const KIND_LIST: &str = "plugin-list";
pub const KIND_PLUGIN: &str = "plugin";
const KIND_FORMAT: &str = "dmt.kind/1";
const KIND_FILE: &str = "plugin.yaml";
/// the roots of the tools showing the plugins of a workspace (those working on databases), the longest first
const ROOT_LIST: [&str; 3] = ["/check-input", "/check", "/"];

/// a type a plugin holds: label, how many are named (labelMany), its word in paths (node: '' when it has no page)
#[derive(Clone, Debug)]
pub struct Hold {
    pub type_ref: String,
    pub label: String,
    pub label_many: String,
    pub node: String,
}

/// a part of a file of another kind, written before the plugin was made, that the plugin keeps now
#[derive(Clone, Debug)]
pub struct Before {
    pub of: String,
    pub part: String,
    pub type_ref: String,
}

#[derive(Clone, Debug)]
pub struct Plugin {
    pub id: String,
    pub label: String,
    pub icon: String,
    pub dir: PathBuf,
    pub hold_list: Vec<Hold>,
    pub before_list: Vec<Before>,
    /// what is said in place of what it holds when its code is not there (python: not of this build, not read)
    pub code_problem: Option<(String, String)>,
}

/// the folders plugins are found in: those DMT_PLUGIN_DIR names (by the separator of paths), else plugins/ of the
/// folder of the tool (the checkout, or resources/ of a build)
pub fn plugin_dir_list() -> Vec<PathBuf> {
    if let Some(said) = std::env::var_os("DMT_PLUGIN_DIR").filter(|one| !one.is_empty()) {
        return std::env::split_paths(&said).filter(|one| !one.as_os_str().is_empty()).collect();
    }
    crate::docpage::tool_main_dir().map(|main| vec![main.join("plugins")]).unwrap_or_default()
}

fn plugin_read(dir: &Path) -> Option<Plugin> {
    let data = yaml_read(&dir.join(KIND_FILE)).ok()??;
    if text_at(&data, "format") != KIND_FORMAT || !truthy(data.get("isPlugin")) {
        return None;
    }
    let id = text_at(&data, "id").to_string();
    if id.is_empty() {
        return None;
    }
    let hold_list = list_at(&data, "holdList")
        .iter()
        .filter(|one| one.is_object())
        .map(|one| {
            let type_ref = text_at(one, "type").to_string();
            let label = Some(text_at(one, "label")).filter(|said| !said.is_empty()).unwrap_or(&type_ref).to_string();
            let label_many = Some(text_at(one, "labelMany")).filter(|said| !said.is_empty()).map(str::to_string).unwrap_or_else(|| format!("{label}s"));
            Hold { type_ref, label, label_many, node: text_at(one, "node").to_string() }
        })
        .collect();
    let before_list = list_at(&data, "beforeList")
        .iter()
        .filter(|one| one.is_object())
        .map(|one| Before { of: text_at(one, "of").to_string(), part: text_at(one, "part").to_string(), type_ref: text_at(one, "type").to_string() })
        .collect();
    // its code (python's resource_class_of): a module of python, or a host of another language
    let implement = data.get("implement").cloned().unwrap_or(Value::Null);
    let python = implement.get("python").filter(|one| truthy(one.get("module")));
    let has_host = implement.as_object().into_iter().flatten().any(|(language, how)| language != "python" && truthy(how.get("host")));
    let code_problem = match python {
        Some(said) => {
            let module = text_at(said, "module");
            let folder = dir.join(Some(text_at(said, "path")).filter(|path| !path.is_empty()).unwrap_or("python"));
            (!folder.join(format!("{module}.py")).is_file() && !folder.join(module).join("__init__.py").is_file())
                .then(|| (format!("not read: No module named '{module}'"), "warning".to_string()))
        }
        None if has_host => None,
        None => Some(("not of this build".to_string(), "warning".to_string())),
    };
    Some(Plugin {
        id,
        label: Some(text_at(&data, "label")).filter(|said| !said.is_empty()).unwrap_or(text_at(&data, "id")).to_string(),
        icon: text_at(&data, "icon").to_string(),
        dir: dir.to_path_buf(),
        hold_list,
        before_list,
        code_problem,
    })
}

/// the plugins there are, by id (a folder holding a plugin.yaml is one; one that does not read is left out)
pub fn plugin_list() -> Vec<Plugin> {
    let mut out: Vec<Plugin> = Vec::new();
    for folder in plugin_dir_list() {
        let Ok(read) = std::fs::read_dir(&folder) else { continue };
        let mut name_list: Vec<PathBuf> = read.flatten().map(|one| one.path()).filter(|one| one.join(KIND_FILE).is_file()).collect();
        name_list.sort();
        for dir in name_list {
            if let Some(plugin) = plugin_read(&dir) {
                if !out.iter().any(|one| one.id == plugin.id) {
                    out.push(plugin);
                }
            }
        }
    }
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

pub fn plugin_find(id: &str) -> Option<Plugin> {
    plugin_list().into_iter().find(|one| one.id == id)
}

fn item_dir(project: &Project, plugin: &str) -> PathBuf {
    project.path(&[SEGMENT, plugin, "item"])
}

/// the records of the items an instance holds, of a type, the latest first (python's ItemFolder.list)
pub fn item_list(project: &Project, plugin: &str, type_ref: &str) -> Result<Vec<Value>> {
    let dir = item_dir(project, plugin);
    let Ok(read) = std::fs::read_dir(&dir) else { return Ok(Vec::new()) };
    let mut id_list: Vec<String> = read.flatten().filter(|one| one.path().join("item.yaml").is_file()).map(|one| one.file_name().to_string_lossy().to_string()).collect();
    id_list.sort();
    let mut out = Vec::new();
    for id in id_list {
        if let Some(record) = yaml_read(&dir.join(&id).join("item.yaml"))? {
            if type_ref.is_empty() || text_at(&record, "type") == type_ref {
                out.push(record);
            }
        }
    }
    out.sort_by(|a, b| (text_at(b, "time"), text_at(b, "id")).cmp(&(text_at(a, "time"), text_at(a, "id"))));
    Ok(out)
}

fn node(path: &str, parent: &str, kind: &str, label: &str, text: &str, more: Map<String, Value>) -> Value {
    crate::graph::node_of(path, json!(parent), kind, label, text, more)
}

/// the plugins of a workspace as nodes of the graph of a tool under root; has_list: the node Plugins is given here
pub fn kind_graph(project: &Project, root: &str, has_list: bool) -> Vec<Value> {
    let base = format!("{}/{SEGMENT}", root.trim_end_matches('/'));
    let found = plugin_list();
    let mut node_list = Vec::new();
    if has_list {
        node_list.push(node(&base, root, KIND_LIST, "Plugins", &count_said(found.len(), "plugin", "plugins"), [("isCollection".to_string(), json!(true))].into_iter().collect()));
    }
    for plugin in &found {
        let path = format!("{base}/{}", plugin.id);
        let mut held_list = Vec::new();
        let (text, status) = match &plugin.code_problem {
            Some((text, status)) => (text.clone(), status.clone()),
            None => {
                let mut said = Vec::new();
                let mut problem = None;
                for hold in plugin.hold_list.iter().filter(|hold| !hold.node.is_empty()) {
                    match item_list(project, &plugin.id, &hold.type_ref) {
                        Ok(record_list) => {
                            said.push(count_said(record_list.len(), &hold.label.to_lowercase(), &hold.label_many.to_lowercase()));
                            for record in record_list {
                                let id = text_at(&record, "id");
                                let label = Some(text_at(&record, "name")).filter(|name| !name.is_empty()).unwrap_or(id);
                                let more: Map<String, Value> = Some(text_at(&record, "status")).filter(|status| !status.is_empty()).map(|status| ("status".to_string(), json!(status))).into_iter().collect();
                                held_list.push(node(&format!("{path}/{}/{id}", hold.node), &path, &format!("{KIND_PLUGIN}.{}.{}", plugin.id, hold.node), label, text_at(&record, "text"), more));
                            }
                        }
                        // what a plugin says of itself never keeps the rest of the tool from being drawn
                        Err(error) => {
                            problem = Some(format!("not read: {}", error.message));
                            break;
                        }
                    }
                }
                match problem {
                    Some(text) => {
                        held_list.clear();
                        (text, "warning".to_string())
                    }
                    None => (said.join(" · "), String::new()),
                }
            }
        };
        let mut more = Map::new();
        more.insert("plugin".into(), json!(plugin.id));
        more.insert("instance".into(), json!(plugin.id));
        if !plugin.icon.is_empty() {
            more.insert("icon".into(), json!(plugin.icon));
        }
        if !status.is_empty() {
            more.insert("status".into(), json!(status));
        }
        node_list.push(node(&path, &base, &format!("{KIND_PLUGIN}.{}", plugin.id), &plugin.label, &text, more));
        node_list.extend(held_list);
    }
    node_list
}

/// a path of an item of a plugin of the framework: (plugin, node, item, the rest); None for any other path
pub fn kind_path_parse(path: &str) -> Option<(Plugin, String, String, Vec<String>)> {
    let part: Vec<&str> = path.split('/').filter(|one| !one.is_empty()).collect();
    for root in ROOT_LIST {
        let head: Vec<&str> = root.split('/').filter(|one| !one.is_empty()).collect();
        if part.len() <= head.len() + 1 || part[..head.len()] != head[..] || part[head.len()] != SEGMENT {
            continue;
        }
        let plugin = plugin_find(part[head.len() + 1])?;
        let rest: Vec<String> = part[head.len() + 2..].iter().map(|one| one.to_string()).collect();
        let node = rest.first().cloned().unwrap_or_default();
        let item = rest.get(1).cloned().unwrap_or_default();
        return Some((plugin, node, item, rest.into_iter().skip(2).collect()));
    }
    None
}

/// an item of a plugin given another name, by its path (python's kind_rename): the name of its record
pub fn kind_rename(project: &Project, path: &str, name: &str) -> Result<()> {
    let found = kind_path_parse(path).filter(|(plugin, node, item, rest)| !item.is_empty() && rest.is_empty() && plugin.hold_list.iter().any(|hold| hold.node == *node));
    let Some((plugin, _, item, _)) = found else {
        return Err(invalid(format!("nothing at {path} can be renamed")));
    };
    let item = crate::ids::slug_check(&item, "the id of an item")?;
    let file = item_dir(project, &plugin.id).join(&item).join("item.yaml");
    let Some(mut record) = yaml_read(&file)? else {
        return Err(not_found(format!("no item {item} here")));
    };
    crate::workspace::write_guard()?;
    record["name"] = json!(name.trim());
    yaml_write_atomic(&file, &record, "")
}

/// the plugin keeping a part of a file of a kind, written before the plugin was made (beforeList); None: no plugin does
pub fn before_of(file_kind: &str, part: &str) -> Option<(Plugin, Before)> {
    plugin_list().into_iter().find_map(|plugin| {
        let found = plugin.before_list.iter().find(|one| one.of == file_kind && part_match(&one.part, part)).cloned();
        found.map(|one| (plugin, one))
    })
}

fn part_match(pattern: &str, part: &str) -> bool {
    match pattern.strip_suffix('*') {
        Some(head) => part.starts_with(head),
        None => part == pattern,
    }
}

/// the parts of the items of a pack of a kind that a plugin keeps now: loading them is python's (the plugin's code
/// brings each to what its type says now)
pub fn before_part_list(file_kind: &str, item_list: &[Value]) -> Vec<String> {
    item_list.iter().map(|one| one.get("part").map(text_of).unwrap_or_default()).filter(|part| !part.is_empty() && before_of(file_kind, part).is_some()).collect()
}
