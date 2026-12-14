//! The words every graph of a tool says (`dmt/core/graph.py`; doc/dmt_impl_project.md#the-resources-as-a-graph):
//! how a node says the data folder of its resource, and a number with its word. The graphs themselves are the
//! tools' (rust-migration `graph.rs`: the resources every tool working on databases stands on, and the
//! migration's; rust-check: the migration check's), as each names its own kinds.

use serde_json::{Map, Value, json};

use dmt_base::value::{text_at, truthy};

/// what a node says of the data folder of its resource: of an example, isExample and the instance it is of
/// (exampleInstance: small-1); of a file opened as External, isExternal and the id of the file (externalId)
pub fn example_mark(one: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    if truthy(one.get("isExternal")) {
        out.insert("isExternal".into(), json!(true));
        out.insert("externalId".into(), json!(one.get("external").map(|external| text_at(external, "id")).unwrap_or("")));
    } else if truthy(one.get("isExample")) {
        out.insert("isExample".into(), json!(true));
        out.insert("exampleInstance".into(), json!(one.get("example").map(|example| text_at(example, "instance")).unwrap_or("")));
    }
    out
}

/// a number and its word: "1 table", "3 tables" (plural: when the word does not take an s)
pub fn count_said(number: usize, word: &str, plural: &str) -> String {
    if number == 1 {
        format!("{number} {word}")
    } else if plural.is_empty() {
        format!("{number} {word}s")
    } else {
        format!("{number} {plural}")
    }
}

/// a node of a graph: { path, parent, kind, label, text, ...more }
pub fn node_of(path: &str, parent: Value, kind: &str, label: &str, text: &str, more: Map<String, Value>) -> Value {
    let mut node = Map::new();
    node.insert("path".into(), json!(path));
    node.insert("parent".into(), parent);
    node.insert("kind".into(), json!(kind));
    node.insert("label".into(), json!(label));
    node.insert("text".into(), json!(text));
    node.extend(more);
    Value::Object(node)
}

/// the keys given, as a map (a node's more)
pub fn more_of(list: Vec<(&str, Value)>) -> Map<String, Value> {
    list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}
