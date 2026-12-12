//! The semantic config of the app (`dmt/core/app_config.py`, doc/dmt_core_config.md): a frontend object of
//! the type `app-config.config` (react-doc's package app-config) in the doc page of the workspace, whose items
//! are config layers, stacked into the final config.
//!
//! ```text
//! config object
//!   item/shared/layer/   layers kept by git          { label, order, isDisabled, value }
//!   item/local/layer/    layers of this checkout (the default partition, kept out of git)
//!   declare.db-migration-tool                         the keys (backend/dmt/core/app_config_declare.yaml)
//! ```
//!
//! The rules of the stack are react-doc's, and they are taken from react-doc's Rust core
//! (`react_doc_core::app_config::data::stack`, held to the cases of the package), so a problem of a layer
//! is said in its words. The items are written as python writes them: their places, their notes, a new
//! version for every change.

use serde_json::{Map, Value, json};
use std::sync::OnceLock;

use dmt_base::error::{Result, invalid, not_found};
use react_doc_core::app_config::data::{self as config_data, ConfigLayer};
use react_doc_core::asset::SaveMode;
use react_doc_core::{DocPage, ItemWrite, ObjectCreate, ObjectFrontend, ObjectItemCreate};

use crate::api::{ApiContext, ApiEntry, Registry, may, need, param_of, pass_on, text_param};
use crate::ids::slug_from;
use crate::project::{Project, project_of};
use crate::workspace::{core_error, text_of};

const DECLARE_TEXT: &str = include_str!("../../backend/dmt/core/app_config_declare.yaml");
const TYPE_CONFIG: &str = "app-config.config";
const KIND_LAYER: &str = "config-layer";
const KIND_DECLARE: &str = "config-declare";
const PARTITION_DECLARED_LIST: [&str; 2] = ["shared", "local"];
const PARTITION_DEFAULT: &str = "local";

/// the declaration of the tool, as its file says it
fn declare() -> &'static Value {
    static DECLARE: OnceLock<Value> = OnceLock::new();
    DECLARE.get_or_init(|| dmt_base::yaml::yaml_read(DECLARE_TEXT).unwrap_or_else(|_| json!({})))
}

fn declare_list() -> Vec<Value> {
    declare().get("keyList").and_then(Value::as_array).cloned().unwrap_or_default()
}

/// a value as python's repr writes it, in a refusal
fn python_repr(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(flag) => if *flag { "True" } else { "False" }.into(),
        Value::Number(number) => match number.as_f64().filter(|_| number.is_f64()) {
            Some(float) => dmt_base::yaml_dump::float_repr_python(float),
            None => number.to_string(),
        },
        Value::String(text) => format!("'{}'", text.replace('\\', "\\\\").replace('\'', "\\'")),
        Value::Array(list) => format!("[{}]", list.iter().map(python_repr).collect::<Vec<_>>().join(", ")),
        Value::Object(map) => format!("{{{}}}", map.iter().map(|(key, one)| format!("'{key}': {}", python_repr(one))).collect::<Vec<_>>().join(", ")),
    }
}

/// a layer as an answer says it: { key, partition, label, order, isDisabled, value }
struct Layer {
    key: String,
    partition: String,
    label: String,
    order: Value,
    is_disabled: bool,
    value: Map<String, Value>,
}

impl Layer {
    fn to_value(&self) -> Value {
        json!({ "key": self.key, "partition": self.partition, "label": self.label, "order": self.order, "isDisabled": self.is_disabled, "value": self.value })
    }

    fn stacked(&self) -> ConfigLayer {
        ConfigLayer { key: self.key.clone(), partition: self.partition.clone(), label: self.label.clone(), order: self.order.as_f64().unwrap_or(0.0), is_disabled: self.is_disabled, value: self.value.clone(), message: String::new() }
    }
}

pub struct AppConfig<'a> {
    project: &'a mut Project,
    object: Option<ObjectFrontend>,
}

fn page_of(project: &Project) -> DocPage {
    let mut page = DocPage::at(project.doc_dir());
    page.type_text_add("the package app-config", config_data::APP_CONFIG_TYPE_TEXT);
    page
}

impl<'a> AppConfig<'a> {
    /// the config object of a workspace, as it stands; one whose line the project file lost is found
    /// again by python, which writes the line back
    pub fn open(project: &'a mut Project) -> Result<AppConfig<'a>> {
        let page = page_of(project);
        let reference = project.data.get("configObject").and_then(Value::as_str).unwrap_or("").to_string();
        let object = if reference.is_empty() { None } else { page.object_open(&reference).ok() };
        if object.is_none() && page.object_list().map_err(core_error)?.iter().any(|one| one.type_id == TYPE_CONFIG) {
            return Err(pass_on("the config object is found again by its type, and the project file written"));
        }
        Ok(AppConfig { project, object })
    }

    fn layer_list(&self) -> Result<Vec<Layer>> {
        let Some(object) = &self.object else { return Ok(Vec::new()) };
        let mut out = Vec::new();
        for place in object.item_list().map_err(core_error)? {
            if place.record.kind != KIND_LAYER || place.record.list_group_path.is_none() {
                continue;
            }
            let data = object.item_data_read(&place.record.key).ok().filter(Value::is_object).unwrap_or_else(|| json!({}));
            let partition = place.record.list_group_path.clone().unwrap_or_default().split('/').next().unwrap_or("").to_string();
            let label = data.get("label").filter(|one| dmt_base::value::truthy(Some(one))).map(dmt_base::value::text_of).unwrap_or_else(|| place.record.key.clone());
            out.push(Layer {
                key: place.record.key.clone(),
                partition,
                label,
                order: data.get("order").filter(|one| dmt_base::value::truthy(Some(one))).cloned().unwrap_or(json!(0)),
                is_disabled: dmt_base::value::truthy(data.get("isDisabled")),
                value: data.get("value").and_then(Value::as_object).cloned().unwrap_or_default(),
            });
        }
        Ok(out)
    }

    /// the final value of every key, where it came from, the layers in the order of the stack, their problems
    pub fn get(&self) -> Result<Value> {
        let layer_list = self.layer_list()?;
        let partition_order: Option<Vec<String>> = match &self.object {
            Some(object) => object.entry().map_err(core_error)?.metadata.get("partitionOrder").and_then(Value::as_array).map(|list| list.iter().filter_map(Value::as_str).map(str::to_string).collect()).filter(|list: &Vec<String>| !list.is_empty()),
            None => None,
        };
        let declared: Vec<String> = PARTITION_DECLARED_LIST.iter().map(|one| one.to_string()).collect();
        let stack = config_data::stack(&declare_list(), &layer_list.iter().map(Layer::stacked).collect::<Vec<_>>(), partition_order.as_deref(), &declared);
        let ordered: Vec<Value> = stack.layer_order.iter().filter_map(|key| layer_list.iter().find(|one| one.key == *key)).map(Layer::to_value).collect();
        let problem_list: Vec<Value> = stack.problem_list.iter().map(|one| json!({ "layer": one.layer, "partition": one.partition, "key": one.key, "kind": one.kind, "message": one.message })).collect();
        Ok(json!({
            "value": stack.value, "sourceByKey": stack.source_by_key, "layerOrder": stack.layer_order, "problemList": problem_list,
            "layerList": ordered, "declareList": declare_list(), "object": self.object.as_ref().map(ObjectFrontend::reference).unwrap_or_default(),
            "partitionList": PARTITION_DECLARED_LIST, "partitionDefault": PARTITION_DEFAULT,
        }))
    }

    /// the object, made by the first write: its local partition, its line in the project file
    fn object_ensure(&mut self) -> Result<ObjectFrontend> {
        if let Some(object) = &self.object {
            return Ok(object.clone());
        }
        let page = page_of(self.project);
        let object = page
            .object_create(&ObjectCreate { type_id: TYPE_CONFIG.into(), name: "Config".into(), description: "The config layers of db-migration-tool (doc/dmt_core_config.md)".into(), metadata: Map::new(), id: None })
            .map_err(core_error)?;
        object.partition_ensure(PARTITION_DEFAULT).map_err(core_error)?;
        let mut patch = Map::new();
        patch.insert("configObject".into(), json!(object.reference()));
        self.project.update(&patch)?;
        self.object = Some(object.clone());
        Ok(object)
    }

    /// an item of the object written: a new version when its text changed, else made in its partition
    fn item_put(&mut self, kind: &str, key: &str, data: &Value, partition: &str, name: &str, path: &str, note_made: &str, note_changed: &str) -> Result<()> {
        let object = self.object_ensure()?;
        let text = text_of(data, "yaml");
        match object.item_of(key) {
            Ok(place) => {
                let meta = place.meta.ok_or_else(|| not_found(format!("the object Config has no asset {key}")))?;
                if meta.head().map_err(core_error)?.hash != react_doc_core::asset::item::bytes_hash_get(text.as_bytes()) {
                    object.item_write(key, text.as_bytes(), &ItemWrite { mode: Some(SaveMode::NewVersion), note: Some(note_changed.into()), ..Default::default() }).map_err(core_error)?;
                }
            }
            Err(_) => {
                object.partition_ensure(partition).map_err(core_error)?;
                let mut input = ObjectItemCreate::text(kind, key, "yaml");
                input.name = name.into();
                input.path_list = vec![path.into()];
                input.partition = partition.into();
                input.group_path = Some(if kind == KIND_LAYER { "layer".into() } else { "declare".into() });
                input.note = note_made.into();
                object.item_create(&input, text.as_bytes()).map_err(core_error)?;
            }
        }
        Ok(())
    }

    fn layer_write(&mut self, key: &str, partition: &str, data: &Value) -> Result<()> {
        let name = key.split_once('.').map(|(_, rest)| rest).unwrap_or(key).to_string();
        let label = data.get("label").filter(|one| dmt_base::value::truthy(Some(one))).map(dmt_base::value::text_of).unwrap_or_else(|| name.clone());
        self.item_put(KIND_LAYER, key, data, partition, &label, &format!("/layer/{partition}/{name}"), "made", "changed")
    }

    /// the declaration of the tool written into the object, when it changed
    fn declare_write(&mut self) -> Result<()> {
        let app = declare().get("app").and_then(Value::as_str).unwrap_or("app").to_string();
        let key = format!("declare.{app}");
        self.item_put(KIND_DECLARE, &key, &declare().clone(), "shared", &format!("Keys of {app}"), &format!("/declare/{app}"), "declared by the tool", "declared by the tool")
    }

    /// a value of the config set in a layer (the top layer of the partition local by default, made when
    /// there is none); null removes it from that layer
    pub fn set(&mut self, key: &str, value: &Value, layer: &str) -> Result<Value> {
        let declare_list = declare_list();
        let declared = declare_list.iter().find(|one| one["key"].as_str() == Some(key)).ok_or_else(|| invalid(format!("{key} is not a key of the config")))?;
        if !value.is_null() {
            let kind = config_data::value_check(declared, value);
            if !kind.is_empty() {
                let range = if kind == "range" { format!(" from {} to {}", python_repr(&declared["min"]), python_repr(&declared["max"])) } else { String::new() };
                return Err(invalid(format!("{key} is a {}{range}: {} is not one", declared["type"].as_str().unwrap_or(""), python_repr(value))));
            }
        }
        let stack = self.get()?;
        let layer_list: Vec<Value> = stack["layerList"].as_array().cloned().unwrap_or_default();
        let target = if !layer.is_empty() {
            layer_list.iter().find(|one| one["key"].as_str() == Some(layer)).cloned().ok_or_else(|| not_found(format!("no config layer {layer}")))?
        } else {
            match layer_list.iter().rev().find(|one| one["partition"].as_str() == Some(PARTITION_DEFAULT) && one["isDisabled"] != json!(true)).cloned() {
                Some(found) => found,
                None => {
                    let made = json!({ "label": "Local", "order": 0, "value": {} });
                    self.layer_write(&format!("{PARTITION_DEFAULT}.main"), PARTITION_DEFAULT, &made)?;
                    self.declare_write()?;
                    json!({ "key": format!("{PARTITION_DEFAULT}.main"), "partition": PARTITION_DEFAULT, "label": "Local", "order": 0, "isDisabled": false, "value": {} })
                }
            }
        };
        let value_before = target["value"].as_object().cloned().unwrap_or_default();
        let mut data = json!({ "label": target["label"], "order": target["order"], "value": config_data::value_set(&value_before, key, value) });
        if target["isDisabled"] == json!(true) {
            data["isDisabled"] = json!(true);
        }
        self.layer_write(target["key"].as_str().unwrap_or(""), target["partition"].as_str().unwrap_or(""), &data)?;
        self.get()
    }

    /// a config layer in a partition (shared: kept by git; local: this checkout's)
    pub fn layer_create(&mut self, partition: &str, label: &str, order: &Value, name: &str) -> Result<Value> {
        if !PARTITION_DECLARED_LIST.contains(&partition) {
            return Err(invalid("a config layer lies in one of the partitions ['shared', 'local']"));
        }
        let name = slug_from(if !name.is_empty() { name } else if !label.is_empty() { label } else { "main" }, "main");
        let key = format!("{partition}.{name}");
        if self.object.as_ref().is_some_and(|object| object.record_of(&key).ok().flatten().is_some()) {
            return Err(invalid(format!("the layer {key} exists already")));
        }
        let label = if label.is_empty() {
            let mut chars = name.chars();
            chars.next().map(|first| first.to_uppercase().collect::<String>() + &chars.as_str().to_lowercase()).unwrap_or_default()
        } else {
            label.to_string()
        };
        self.layer_write(&key, partition, &json!({ "label": label, "order": order, "value": {} }))?;
        self.declare_write()?;
        self.get()
    }

    /// a config layer renamed, put elsewhere in its partition, disabled or enabled
    pub fn layer_update(&mut self, layer: &str, label: Option<&Value>, order: Option<&Value>, is_disabled: Option<bool>) -> Result<Value> {
        let found = self.layer_list()?.into_iter().find(|one| one.key == layer).ok_or_else(|| not_found(format!("no config layer {layer}")))?;
        let is_disabled = is_disabled.unwrap_or(found.is_disabled);
        let mut data = json!({ "label": label.cloned().unwrap_or(json!(found.label)), "order": order.cloned().unwrap_or(found.order.clone()), "isDisabled": is_disabled, "value": found.value });
        if !is_disabled {
            data.as_object_mut().map(|map| map.shift_remove("isDisabled"));
        }
        self.layer_write(layer, &found.partition, &data)?;
        self.get()
    }
}

pub fn api_register(registry: &mut Registry) {
    let list: [ApiEntry; 4] = [
        ApiEntry { name: "app-config/get", description: "the config of the workspace: the final value of every key, where it came from, the layers in the order of the stack, their problems", is_project: true, param_list: &[], is_open: false, call: api_app_config_get },
        ApiEntry {
            name: "app-config/set",
            description: "a value of the config set in a layer (the top layer of the partition local by default, made when there is none); null removes it from that layer",
            is_project: true,
            param_list: const { &[need("key"), may("value"), may("layer")] },
            is_open: false,
            call: api_app_config_set,
        },
        ApiEntry { name: "app-config/layer/create", description: "a config layer in a partition (shared: kept by git; local: this checkout's)", is_project: true, param_list: const { &[need("partition"), may("label"), may("order"), may("name")] }, is_open: false, call: api_app_config_layer_create },
        ApiEntry { name: "app-config/layer/update", description: "a config layer renamed, put elsewhere in its partition, disabled or enabled", is_project: true, param_list: const { &[need("layer"), may("label"), may("order"), may("isDisabled")] }, is_open: false, call: api_app_config_layer_update },
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn api_app_config_get(ctx: &ApiContext, _param: &Value) -> Result<Value> {
    let mut project = project_of(ctx.project_root.as_deref())?;
    AppConfig::open(&mut project)?.get()
}

fn api_app_config_set(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut project = project_of(ctx.project_root.as_deref())?;
    let value = param.get("value").cloned().unwrap_or(Value::Null);
    AppConfig::open(&mut project)?.set(&text_param(param, "key")?, &value, &text_param(param, "layer")?)
}

fn api_app_config_layer_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut project = project_of(ctx.project_root.as_deref())?;
    let order = param.get("order").cloned().unwrap_or(json!(0));
    AppConfig::open(&mut project)?.layer_create(&text_param(param, "partition")?, &text_param(param, "label")?, &order, &text_param(param, "name")?)
}

fn api_app_config_layer_update(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut project = project_of(ctx.project_root.as_deref())?;
    let is_disabled = param_of(param, "isDisabled").map(|one| dmt_base::value::truthy(Some(one)));
    AppConfig::open(&mut project)?.layer_update(&text_param(param, "layer")?, param_of(param, "label"), param_of(param, "order"), is_disabled)
}
