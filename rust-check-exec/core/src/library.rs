//! What the folders a config file names hold (doc/chk_impl_exec_tool.md#the-folders): **every YAML file of
//! a folder read, and what it is judged by what it says, never by its name**, so a person names a file as
//! they like and puts it there by hand. A connection file (`dmt.resource/1`, kind `connection`) is a
//! connection; a plan file (`dmt.check-input/1`, a plan kept in versions) is a plan, and so is a migration
//! check plan as the app keeps it (`dmt.resource/1`, kind `check-plan`: check_plan.rs, its `source` saying
//! so); anything else is said with why it is not one, and left where it is.
//!
//! ```text
//! folder_scan(dir, skip)     the files of a folder (its folders too, a few deep), each a view:
//!   { kind: plan,        path, file, hash, source: "" | check-plan, planList: [{ kind, id, name, description, versionList, actionCount }], outputFolder, noteList,
//!                        leftOutList: [{ id, name, kind, why, isDisabled }] }   (of a plan of the app: the actions its file alone cannot say)
//!   { kind: connection,  path, file, name, url, authKind, user, …, secretKept: [password, …], environment }
//!   { kind: unreadable,  path, file, what: plan | connection | "", why }      meant to be one, and cannot be read
//!   { kind: other,       path, file, said, why }                               something else: left where it is
//! environment_key(url)       where a connection reaches: the same for every connection of one environment
//! ```
//!
//! Nothing is kept of a file but what is shown: a plan chosen is read again from its file (`plan/open`),
//! a connection chosen from its own (`connection/add`), so what was changed by hand since is what runs.

use serde_json::{Value, json};
use std::path::{Path, PathBuf};

use crate::driver::connection::connection_file_open;
use crate::check_plan::{SOURCE_CHECK_PLAN, plan_file_open};
use crate::value::{text_at, text_of};

/// how deep the folders of a folder are looked into
const DEPTH_MAX: usize = 4;
/// the most files of a folder read: more is no folder of connections or plans
const FILE_MAX: usize = 2000;
/// a file larger is no connection and no plan
const SIZE_MAX: u64 = 64 * 1024 * 1024;

/// Where a connection reaches, the same for every connection of one environment whatever they sign in
/// by: its url without case and without its last slash; of Dataverse online, the address of its API
/// (`org.api.crm7.dynamics.com`) is the address of its environment (`org.crm7.dynamics.com`)
pub fn environment_key(url: &str) -> String {
    let lowered = url.trim().trim_end_matches('/').to_lowercase();
    let Some((scheme, rest)) = lowered.split_once("://") else { return lowered };
    let (host, path) = rest.split_once('/').map(|(host, path)| (host, format!("/{path}"))).unwrap_or((rest, String::new()));
    let host = if host.ends_with(".dynamics.com") { host.replacen(".api.", ".", 1) } else { host.to_string() };
    format!("{scheme}://{host}{path}")
}

/// the YAML files of a folder, its folders included (a few deep), in the order of their paths; a folder
/// of a run (it holds check-exec.yaml) and the folders said are not looked into
fn file_list(dir: &Path, skip_list: &[PathBuf]) -> Vec<PathBuf> {
    fn walk(dir: &Path, depth: usize, skip_list: &[PathBuf], out: &mut Vec<PathBuf>) {
        let Ok(read) = std::fs::read_dir(dir) else { return };
        let mut entry_list: Vec<PathBuf> = read.filter_map(|entry| entry.ok().map(|entry| entry.path())).collect();
        entry_list.sort();
        for path in entry_list {
            let name = path.file_name().map(|name| name.to_string_lossy().to_string()).unwrap_or_default();
            if name.starts_with('.') || out.len() >= FILE_MAX {
                continue;
            }
            if path.is_dir() {
                let is_run = path.join(crate::output::MANIFEST_NAME).is_file();
                if depth < DEPTH_MAX && !is_run && !skip_list.iter().any(|skip| *skip == path) {
                    walk(&path, depth + 1, skip_list, out);
                }
            } else if path.extension().is_some_and(|ext| ext.eq_ignore_ascii_case("yaml") || ext.eq_ignore_ascii_case("yml")) {
                out.push(path);
            }
        }
    }
    let mut out = Vec::new();
    walk(dir, 0, skip_list, &mut out);
    out
}

/// a file as it is shown: its path inside the folder it was found in, with forward slashes
fn shown_of(dir: &Path, path: &Path) -> String {
    path.strip_prefix(dir).unwrap_or(path).to_string_lossy().replace('\\', "/")
}

/// One file read and judged by what it says. `file`: how it is shown (its path inside its folder)
pub fn file_view(path: &Path, file: &str) -> Value {
    let whole = path.to_string_lossy().to_string();
    let unreadable = |what: &str, why: String| json!({ "kind": "unreadable", "path": whole, "file": file, "what": what, "why": why });
    let size = std::fs::metadata(path).map(|meta| meta.len()).unwrap_or(0);
    if size > SIZE_MAX {
        return unreadable("", format!("it is larger than {} MB: no connection and no plan is", SIZE_MAX / 1024 / 1024));
    }
    let plan_view = |whole: &str| match plan_file_open(whole) {
        Ok(plan) => json!({
            // source: what the file is when it is no file of the format itself (check-plan: a plan as the app keeps it)
            "kind": "plan", "path": whole, "file": file, "hash": plan.file_hash, "source": plan.source,
            "planList": plan.plan_describe_list(),
            "outputFolder": plan.output_folder,
            "noteList": plan.note_list,
            "leftOutList": plan.left_out_list,
        }),
        Err(error) => unreadable("plan", error.message),
    };
    let bytes = match std::fs::read(path) {
        Ok(bytes) => bytes,
        Err(error) => return unreadable("", error.to_string()),
    };
    // a pack of Migration check input (a zip), chosen by hand: its plans, as a plan file's (the folders of
    // a config file hold YAML files alone: folder_scan never comes here with one)
    if bytes.starts_with(b"PK\x03\x04") {
        return plan_view(&whole);
    }
    let text = match String::from_utf8(bytes) {
        Ok(text) => text,
        Err(_) => return unreadable("", "it is not a text in UTF-8".to_string()),
    };
    let raw = match dmt_base::yaml::yaml_read(text.strip_prefix('\u{feff}').unwrap_or(&text)) {
        Ok(raw) => raw,
        Err(error) => return unreadable("", error.message),
    };
    let (kind, format) = (text_at(&raw, "kind"), raw.get("format").map(text_of).unwrap_or_default());
    match kind {
        "connection" => match connection_file_open(&whole) {
            Ok((config, secret)) => {
                let mut out = config.describe();
                out["kind"] = json!("connection");
                out["file"] = json!(file);
                // which secrets the file carries (their names alone): nobody types those
                let mut kept: Vec<&String> = secret.keys().collect();
                kept.sort();
                out["secretKept"] = json!(kept);
                out["environment"] = json!(environment_key(&config.url));
                out
            }
            Err(error) => unreadable("connection", error.message),
        },
        // a plan of the format, or a plan as the app keeps it, which is put into the format as it is read
        crate::format::KIND_VERSIONED_PLAN | crate::format::KIND_PLAN | SOURCE_CHECK_PLAN => plan_view(&whole),
        _ if format.starts_with(crate::config::FORMAT_PREFIX) => Value::Null,
        _ => json!({ "kind": "other", "path": whole, "file": file, "said": if kind.is_empty() { format } else { kind.to_string() },
            "why": "it is no connection file and no check plan file" }),
    }
}

/// Every YAML file of a folder, read and judged (a config file of this tool among them is passed over)
pub fn folder_scan(dir: &Path, skip_list: &[PathBuf]) -> Vec<Value> {
    file_list(dir, skip_list).iter().map(|path| file_view(path, &shown_of(dir, path))).filter(|view| !view.is_null()).collect()
}

/// What the two folders of a config file hold: the plans of the plan folder, the connections of the
/// connection folder, and what else lies in either (a file of the other kind is said so: `misplaced`)
pub fn library_scan(connection_dir: &Path, plan_dir: &Path, skip_list: &[PathBuf]) -> Value {
    let (mut plan_list, mut connection_list, mut other_list) = (Vec::new(), Vec::new(), Vec::new());
    let one_folder = connection_dir == plan_dir;
    for (dir, wanted) in [(plan_dir, "plan"), (connection_dir, "connection")] {
        if one_folder && wanted == "connection" {
            break;
        }
        for mut view in folder_scan(dir, skip_list) {
            let kind = text_at(&view, "kind").to_string();
            view["folder"] = json!(wanted);
            match kind.as_str() {
                "plan" if wanted == "plan" || one_folder => plan_list.push(view),
                "connection" if wanted == "connection" || one_folder => connection_list.push(view),
                // a connection in the folder of the plans (or the other way round): listed where it lies, not offered
                "plan" | "connection" => {
                    view["misplaced"] = json!(true);
                    other_list.push(view);
                }
                _ => other_list.push(view),
            }
        }
    }
    json!({ "planList": plan_list, "connectionList": connection_list, "otherList": other_list })
}

#[cfg(test)]
mod tests {
    use super::*;

    const CONNECTION: &str = "format: dmt.resource/1\nkind: connection\nname: Legacy\nkey: c1\nitemList:\n- part: ''\n  kind: connection\n  data:\n    name: 本番 移行元\n    method: webapi\n    url: https://Org1.api.crm7.dynamics.com/\n    auth: { kind: entra-user, user: me@example.com }\nsecret:\n  password: kept-in-the-file\n";
    const PLAN: &str = "format: dmt.check-input/1\nkind: versioned-plan\nid: p1\nname: マスタ比較\noutputFolder: 01.マスタ比較/郵便番号\nversionList:\n- plan:\n    name: マスタ比較\n    source: { name: 旧 }\n    target: { name: 新 }\n    actionList: []\n";

    /// a migration check plan as the app keeps it, as Export… of its page writes it: one action, its two tables
    const APP_PLAN: &str = r#"format: dmt.resource/1
kind: check-plan
name: マスタ比較 (全1テーブル)
key: hp5pmpystx
toolList: [check]
written: { time: '2026-12-22T16:07:14.218+09:00', by: db-migration-tool, version: 0.1.0, folder: real }
needList: []
itemList:
- part: ''
  kind: check-plan
  name: マスタ比較 (全1テーブル)
  lang: json
  pathList: [/check/plan/hp5pmpystx]
  data:
    format: dmt.check-plan/3
    name: マスタ比較 (全1テーブル)
    description: ''
    note: ''
    paramList:
    - { id: source, type: database, database: null }
    - { id: target, type: database, database: null }
    tableList:
    - id: src_area
      param: source
      versionList:
      - { number: 1, definition: { logical: new_area, name: エリア, entitySet: new_areas, primaryId: new_areaid, columnList: [{ logical: new_code, name: コード, type: String }, { logical: new_name, name: 名前, type: String }] } }
    - id: tgt_area
      param: target
      versionList:
      - { number: 1, definition: { logical: new_area, name: エリア, entitySet: new_areas, primaryId: new_areaid, columnList: [{ logical: new_code, name: コード, type: String }, { logical: new_name, name: 名前, type: String }] } }
    choiceList: []
    option: {}
    actionList:
    - kind: row-compare
      name: エリア
      source: { table: src_area, version: 1 }
      target: { table: tgt_area, version: 1 }
      identify: { from: inline, by: key, columnList: [{ source: new_code, target: new_code }] }
      column: { from: inline, columnList: [{ source: new_name, target: new_name, compare: same }] }
      id: act_area
    choiceMapList: []
    timeCreated: '2026-12-17T17:03:45.298+09:00'
"#;

    fn folder() -> PathBuf {
        let dir = std::env::temp_dir().join(format!("chkexec-test-library-{}", crate::output::id_new()));
        std::fs::create_dir_all(dir.join("plans/sub")).unwrap();
        std::fs::create_dir_all(dir.join("connections")).unwrap();
        dir
    }

    #[test]
    fn a_file_is_what_it_says_whatever_its_name() {
        let dir = folder();
        std::fs::write(dir.join("connections/コネクション-本番.yaml"), CONNECTION).unwrap();
        std::fs::write(dir.join("connections/broken.yml"), "format: dmt.resource/1\nkind: connection\nitemList: []\n").unwrap();
        std::fs::write(dir.join("connections/notes.txt"), "not looked at").unwrap();
        std::fs::write(dir.join("plans/sub/検証計画-マスタ-郵便番号.yaml"), PLAN).unwrap();
        std::fs::write(dir.join("plans/a-connection.yaml"), CONNECTION).unwrap();
        std::fs::write(dir.join("plans/app-plan.yaml"), "format: dmt.resource/1\nkind: check-plan\nitemList: []\n").unwrap();
        std::fs::write(dir.join("plans/app-plan-whole.yaml"), APP_PLAN).unwrap();
        std::fs::write(dir.join("plans/no-yaml.yaml"), "format: [unclosed\n").unwrap();
        std::fs::write(dir.join("plans/config.yaml"), "format: dmt.check-exec-config/2\n").unwrap();
        // a run lying in the folder is not looked into
        std::fs::create_dir_all(dir.join("plans/20261222_20152300+09")).unwrap();
        std::fs::write(dir.join("plans/20261222_20152300+09/check-exec.yaml"), "format: dmt.check-exec-output/1\n").unwrap();
        std::fs::write(dir.join("plans/20261222_20152300+09/inside.yaml"), PLAN).unwrap();
        let said = library_scan(&dir.join("connections"), &dir.join("plans"), &[]);
        let plan = &said["planList"];
        assert_eq!(plan.as_array().map(Vec::len), Some(2), "{plan}");
        // a migration check plan as the app keeps it is a plan too: one plan, one version, said to be one of the app
        assert_eq!((text_at(&plan[0], "file"), text_at(&plan[0], "source"), plan[0]["planList"].as_array().map(Vec::len), &plan[0]["leftOutList"]), ("app-plan-whole.yaml", "check-plan", Some(1), &json!([])));
        let app_plan = &plan[0]["planList"][0];
        assert_eq!((text_at(app_plan, "kind"), text_at(app_plan, "id"), text_at(app_plan, "name"), &app_plan["actionCount"]), ("versioned-plan", "hp5pmpystx", "マスタ比較 (全1テーブル)", &json!(1)));
        assert_eq!(app_plan["versionList"].as_array().map(Vec::len), Some(1));
        assert_eq!((text_at(&app_plan["versionList"][0], "time"), &app_plan["versionList"][0]["isLocked"]), ("2026-12-22T16:07:14.218+09:00", &json!(true)));
        let plan = &json!([plan[1]]);
        assert_eq!((text_at(&plan[0], "file"), text_at(&plan[0], "outputFolder"), text_at(&plan[0], "source")), ("sub/検証計画-マスタ-郵便番号.yaml", "01.マスタ比較/郵便番号", ""));
        assert_eq!((text_at(&plan[0]["planList"][0], "id"), text_at(&plan[0]["planList"][0], "name")), ("p1", "マスタ比較"));
        assert_eq!(plan[0]["noteList"], json!([]));
        let connection = &said["connectionList"];
        assert_eq!(connection.as_array().map(Vec::len), Some(1), "{connection}");
        assert_eq!((text_at(&connection[0], "file"), text_at(&connection[0], "name"), text_at(&connection[0], "authKind")), ("コネクション-本番.yaml", "本番 移行元", "entra-user"));
        // the secrets a file carries are named, never said
        assert_eq!(connection[0]["secretKept"], json!(["password"]));
        assert!(!said.to_string().contains("kept-in-the-file"));
        assert_eq!(text_at(&connection[0], "environment"), "https://org1.crm7.dynamics.com");
        // the rest: what cannot be read, what is something else, what lies in the wrong folder
        let other: Vec<(&str, &str, &str)> = said["otherList"].as_array().unwrap().iter().map(|one| (text_at(one, "file"), text_at(one, "kind"), text_at(one, "what"))).collect();
        assert_eq!(other, [("a-connection.yaml", "connection", ""), ("app-plan.yaml", "unreadable", "plan"), ("no-yaml.yaml", "unreadable", ""), ("broken.yml", "unreadable", "connection")]);
        assert_eq!(said["otherList"][0]["misplaced"], json!(true));
        // a plan of the app of which nothing can be read is meant to be a plan, and says why it is none
        assert_eq!(text_at(&said["otherList"][1], "why"), "app-plan.yaml (a migration check plan of the app) cannot be run: it holds no migration check plan (itemList, its first item with its data)");
        // one folder for both: each file where its kind belongs, nothing misplaced
        let said = library_scan(&dir.join("plans"), &dir.join("plans"), &[]);
        assert_eq!((said["planList"].as_array().map(Vec::len), said["connectionList"].as_array().map(Vec::len)), (Some(2), Some(1)));
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn connections_of_one_environment_have_one_key() {
        assert_eq!(environment_key("https://Org1.crm7.dynamics.com/"), environment_key("https://org1.api.crm7.dynamics.com"));
        assert_ne!(environment_key("https://org1.crm7.dynamics.com"), environment_key("https://org2.crm7.dynamics.com"));
        assert_eq!(environment_key("http://Server/ORG/"), "http://server/org");
        assert_ne!(environment_key("http://server/org"), environment_key("http://server/other"));
    }
}
