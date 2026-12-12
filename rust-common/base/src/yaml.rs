//! YAML read as values (keys as texts, in the order they are written), and the number of a format
//! said as a text (`dmt.resource/1`): what every file of the tools is read with.

use serde_json::{Map, Value};

use crate::error::{Result, invalid};
use crate::value::{text_of, truthy};

/// a YAML text as a value: mappings with their keys as texts, in the order they are written
pub fn yaml_read(text: &str) -> Result<Value> {
    let parsed: serde_yaml::Value = serde_yaml::from_str(text).map_err(|error| invalid(format!("not YAML: {error}")))?;
    Ok(yaml_value(parsed))
}

pub fn yaml_value(value: serde_yaml::Value) -> Value {
    match value {
        serde_yaml::Value::Null => Value::Null,
        serde_yaml::Value::Bool(flag) => Value::Bool(flag),
        serde_yaml::Value::Number(number) => {
            if let Some(whole) = number.as_i64() {
                Value::from(whole)
            } else if let Some(whole) = number.as_u64() {
                Value::from(whole)
            } else {
                number.as_f64().and_then(serde_json::Number::from_f64).map(Value::Number).unwrap_or(Value::Null)
            }
        }
        serde_yaml::Value::String(text) => Value::String(text),
        serde_yaml::Value::Sequence(list) => Value::Array(list.into_iter().map(yaml_value).collect()),
        serde_yaml::Value::Mapping(map) => {
            let mut out = Map::new();
            for (key, one) in map {
                let key = match yaml_value(key) {
                    Value::String(text) => text,
                    other => text_of(&other),
                };
                out.insert(key, yaml_value(one));
            }
            Value::Object(out)
        }
        serde_yaml::Value::Tagged(tagged) => yaml_value(tagged.value),
    }
}

/// the number of the format a file says, None when it says another format
pub fn format_number_of(value: Option<&Value>, prefix: &str) -> Option<i64> {
    let said = value.filter(|one| truthy(Some(one))).map(text_of).unwrap_or_default();
    said.strip_prefix(prefix)?.parse().ok()
}
