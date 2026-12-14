//! The api registry (doc/dmt_impl_api.md): every capability of the tool is an api with a name
//! (`execution/run`), one value of parameters and an answer `{ code, message, data }`, and nothing else
//! at the top level. A transport (the command line, http, the window) only carries calls: it adds no
//! logic. Each tool crate adds its apis (`api_register` of rust-migration, rust-check, …), the core its
//! own (`crate::api_register`); the backend (rust-backend) makes the registry of every tool and carries it.
//!
//! The python registry (`dmt/api/registry.py`) is the model: the same names, the same parameters, the
//! same answers and refusals (an unknown parameter, one missing, a project that is no path), so the pages
//! (app/frontend) cannot tell the two apart.

use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::Arc;

use dmt_base::error::{CODE_OK, Error, Result, invalid, not_found};

use crate::app_instance::AppInstance;
use crate::fileio::path_absolute;
use crate::home::home_dir_default;

/// what a call runs in: the project it names (`project` of its parameters, taken out of them), else the
/// default of the transport; who called (`cli`, `http`, `window`); the data folder of the tool; the
/// window it serves, when a transport serves one (`dmt serve`)
#[derive(Clone)]
pub struct ApiContext {
    pub project_root: Option<PathBuf>,
    pub caller: String,
    pub home: PathBuf,
    pub instance: Option<Arc<AppInstance>>,
}

impl Default for ApiContext {
    fn default() -> Self {
        ApiContext { project_root: None, caller: String::new(), home: home_dir_default(), instance: None }
    }
}

/// an api: what it does with its parameters
pub type ApiFn = fn(&ApiContext, &Value) -> Result<Value>;

/// a parameter an api takes, by its name; one without a default must be given
#[derive(Clone, Copy)]
pub struct Param {
    pub name: &'static str,
    pub is_required: bool,
}

/// a parameter that must be given
pub const fn need(name: &'static str) -> Param {
    Param { name, is_required: true }
}

/// a parameter that may be left out
pub const fn may(name: &'static str) -> Param {
    Param { name, is_required: false }
}

#[derive(Clone)]
pub struct ApiEntry {
    pub name: &'static str,
    pub description: &'static str,
    /// it works on a project (`ctx.project_root`), as `is_project` of the python registry
    pub is_project: bool,
    /// the parameters it takes, as the python function of the api names them
    pub param_list: &'static [Param],
    /// it takes any other parameter too (python's `**param`)
    pub is_open: bool,
    pub call: ApiFn,
}

#[derive(Clone, Default)]
pub struct Registry {
    by_name: BTreeMap<&'static str, ApiEntry>,
}

impl Registry {
    pub fn new() -> Registry {
        Registry::default()
    }

    /// an api added; a name added twice is a mistake of the code, said at once
    pub fn add(&mut self, entry: ApiEntry) {
        if let Some(before) = self.by_name.insert(entry.name, entry) {
            panic!("the api {} is registered twice", before.name);
        }
    }

    pub fn has(&self, name: &str) -> bool {
        self.by_name.contains_key(name)
    }

    pub fn name_list(&self) -> Vec<&'static str> {
        self.by_name.keys().copied().collect()
    }

    /// `{ name, description, isProject, paramList }` of every api, as `api/list` of the python tool answers them
    pub fn describe(&self) -> Value {
        Value::Array(
            self.by_name
                .values()
                .map(|entry| {
                    let param_list: Vec<Value> = entry.param_list.iter().map(|param| json!({ "name": param.name, "isRequired": param.is_required })).collect();
                    json!({ "name": entry.name, "description": entry.description, "isProject": entry.is_project, "paramList": param_list })
                })
                .collect(),
        )
    }

    /// an api called by its name: `{ code, message, data }`, whatever happened
    pub fn call(&self, name: &str, param: &Value, ctx: &ApiContext) -> Value {
        match self.dispatch(name, param, ctx) {
            Ok(data) => json!({ "code": CODE_OK, "message": "", "data": data }),
            Err(Error { code, message, data }) => json!({ "code": code, "message": message, "data": data }),
        }
    }

    fn dispatch(&self, name: &str, param: &Value, ctx: &ApiContext) -> Result<Value> {
        let Some(entry) = self.by_name.get(name) else { return Err(not_found(format!("no api {name}"))) };
        let mut param = match param {
            Value::Null => serde_json::Map::new(),
            Value::Object(map) => map.clone(),
            _ => return Err(invalid(format!("the parameters of {name} are a JSON object"))),
        };
        // the project a call names is the context's, never a parameter of the api: a path made absolute
        let mut ctx = ctx.clone();
        if let Some(root) = param.remove("project") {
            if dmt_base::value::truthy(Some(&root)) {
                let Some(root) = root.as_str() else { return Err(invalid("the parameter project is the path of a folder")) };
                ctx.project_root = Some(path_absolute(root));
            }
        }
        if !entry.is_open {
            let unknown: Vec<&str> = param.keys().map(String::as_str).filter(|key| !entry.param_list.iter().any(|one| one.name == *key)).collect();
            if !unknown.is_empty() {
                let mut accepted: Vec<&str> = entry.param_list.iter().map(|one| one.name).collect();
                accepted.sort_unstable();
                let accepted = if accepted.is_empty() { "nothing".to_string() } else { accepted.join(", ") };
                return Err(invalid(format!("{name} takes no {}: it takes {accepted}", unknown.join(", "))));
            }
        }
        let missing: Vec<&str> = entry.param_list.iter().filter(|one| one.is_required && !param.contains_key(one.name)).map(|one| one.name).collect();
        if !missing.is_empty() {
            return Err(invalid(format!("{name} needs {}", missing.join(", "))));
        }
        // a write asks the lease of the area of the workspace of this call (app_instance.rs)
        let before = crate::app_instance::write_root_set(ctx.project_root.clone());
        let count_before = crate::workspace::write_count();
        let answer = (entry.call)(&ctx, &Value::Object(param));
        // after a call that wrote: the files opened as External follow their items (never a failure of the call)
        if answer.is_ok() && crate::workspace::write_count() != count_before {
            if let (Some(after), Some(root)) = (crate::hook::after_write_of(), ctx.project_root.as_deref()) {
                after(root);
            }
        }
        crate::app_instance::write_root_set(before);
        answer
    }
}

/// the code of an answer saying the call is python's after all (`pass_on`): never answered to a page, the
/// serve passes the call on (doc/dmt_impl_rust.md#passing-on). An api answers what it has written in Rust
/// and passes on a case it has not (a workspace in a layout of before, a doc page to make with react-doc)
pub const CODE_PASS: i32 = -1000;

/// the call passed on to python, saying why
pub fn pass_on(why: impl Into<String>) -> Error {
    Error::new(CODE_PASS, format!("passed on to python: {}", why.into()))
}

/// a parameter given: its value, None when left out or null
pub fn param_of<'a>(param: &'a Value, name: &str) -> Option<&'a Value> {
    param.get(name).filter(|value| !value.is_null())
}

/// a parameter of text, '' when left out
pub fn text_param(param: &Value, name: &str) -> Result<String> {
    match param_of(param, name) {
        None => Ok(String::new()),
        Some(Value::String(text)) => Ok(text.clone()),
        Some(_) => Err(invalid(format!("{name} is a text"))),
    }
}

/// a parameter of a list of texts, None when left out
pub fn text_list_param(param: &Value, name: &str) -> Result<Option<Vec<String>>> {
    match param_of(param, name) {
        None => Ok(None),
        Some(Value::Array(list)) => list.iter().map(|one| one.as_str().map(str::to_string).ok_or_else(|| invalid(format!("{name} is a list of texts")))).collect::<Result<Vec<_>>>().map(Some),
        Some(_) => Err(invalid(format!("{name} is a list of texts"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn echo(ctx: &ApiContext, param: &Value) -> Result<Value> {
        Ok(json!({ "param": param, "project": ctx.project_root.as_ref().map(|root| root.to_string_lossy().to_string()) }))
    }

    #[test]
    fn every_answer_is_code_message_data_and_parameters_are_checked_as_python_checks_them() {
        let mut registry = Registry::new();
        registry.add(ApiEntry { name: "echo", description: "", is_project: false, param_list: const { &[need("a"), may("b")] }, is_open: false, call: echo });
        let ctx = ApiContext::default();
        let answer = registry.call("echo", &json!({ "a": 1, "project": "/p" }), &ctx);
        assert_eq!(answer, json!({ "code": 0, "message": "", "data": { "param": { "a": 1 }, "project": "/p" } }));
        assert_eq!(registry.call("none", &json!({}), &ctx)["code"], json!(-2));
        assert_eq!(registry.call("echo", &json!([1]), &ctx)["code"], json!(-1));
        assert_eq!(registry.call("echo", &json!({ "a": 1, "z": 2, "c": 3 }), &ctx)["message"], json!("echo takes no z, c: it takes a, b"));
        assert_eq!(registry.call("echo", &json!({ "b": 1 }), &ctx)["message"], json!("echo needs a"));
        assert_eq!(registry.call("echo", &json!({ "a": 1, "project": 7 }), &ctx)["message"], json!("the parameter project is the path of a folder"));
    }
}
