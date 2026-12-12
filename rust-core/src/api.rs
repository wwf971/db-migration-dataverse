//! The api registry (doc/dmt_impl_api.md): every capability of the tool is an api with a name
//! (`execution/run`), one value of parameters and an answer `{ code, message, data }`, and nothing else
//! at the top level. A transport (the command line, http, the window) only carries calls: it adds no
//! logic. Each tool crate adds its apis (`api_register` of rust-migration, rust-check, …); the backend
//! (rust-backend) makes the registry of every tool and carries it.
//!
//! The python registry (`dmt/api/registry.py`) is the model: the same names, the same parameters, the
//! same answers, so the pages (app/frontend) cannot tell the two apart.

use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::PathBuf;

use dmt_base::error::{CODE_OK, Error, Result, invalid, not_found};

/// what a call runs in: the project it names (`project` of its parameters, taken out of them), else
/// the default of the transport; who called (`cli`, `http`, `window`)
#[derive(Debug, Clone, Default)]
pub struct ApiContext {
    pub project_root: Option<PathBuf>,
    pub caller: String,
}

/// an api: what it does with its parameters
pub type ApiFn = fn(&ApiContext, &Value) -> Result<Value>;

#[derive(Clone)]
pub struct ApiEntry {
    pub name: &'static str,
    pub description: &'static str,
    /// it works on a project (`ctx.project_root`), as `is_project` of the python registry
    pub is_project: bool,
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

    /// `{ name, description, isProject }` of every api, as `api/list` of the python tool answers them
    pub fn describe(&self) -> Value {
        Value::Array(self.by_name.values().map(|entry| json!({ "name": entry.name, "description": entry.description, "isProject": entry.is_project })).collect())
    }

    /// an api called by its name: `{ code, message, data }`, whatever happened
    pub fn call(&self, name: &str, param: &Value, ctx: &ApiContext) -> Value {
        let answer = self.dispatch(name, param, ctx);
        match answer {
            Ok(data) => json!({ "code": CODE_OK, "message": "", "data": data }),
            Err(Error { code, message }) => json!({ "code": code, "message": message, "data": null }),
        }
    }

    fn dispatch(&self, name: &str, param: &Value, ctx: &ApiContext) -> Result<Value> {
        let Some(entry) = self.by_name.get(name) else { return Err(not_found(format!("no api {name}"))) };
        let mut param = match param {
            Value::Null => serde_json::Map::new(),
            Value::Object(map) => map.clone(),
            _ => return Err(invalid(format!("the parameters of {name} are a JSON object"))),
        };
        // the project a call names is the context's, never a parameter of the api
        let mut ctx = ctx.clone();
        if let Some(root) = param.remove("project") {
            if let Some(root) = root.as_str().filter(|root| !root.is_empty()) {
                ctx.project_root = Some(PathBuf::from(root));
            }
        }
        (entry.call)(&ctx, &Value::Object(param))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn echo(ctx: &ApiContext, param: &Value) -> Result<Value> {
        Ok(json!({ "param": param, "project": ctx.project_root.as_ref().map(|root| root.to_string_lossy().to_string()) }))
    }

    #[test]
    fn every_answer_is_code_message_data() {
        let mut registry = Registry::new();
        registry.add(ApiEntry { name: "echo", description: "", is_project: false, call: echo });
        let ctx = ApiContext::default();
        let answer = registry.call("echo", &json!({ "a": 1, "project": "/p" }), &ctx);
        assert_eq!(answer, json!({ "code": 0, "message": "", "data": { "param": { "a": 1 }, "project": "/p" } }));
        assert_eq!(registry.call("none", &json!({}), &ctx)["code"], json!(-2));
        assert_eq!(registry.call("echo", &json!([1]), &ctx)["code"], json!(-1));
    }
}
