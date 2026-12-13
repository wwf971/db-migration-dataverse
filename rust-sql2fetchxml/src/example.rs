//! The examples of sql2fetchxml (doc/s2f_impl.md#examples), as python's `dmt/sql2fetchxml/example.py`
//! lists them: declared in example/example.yaml, each text a file beside it. Every name in them is invented.

use serde_json::{Value, json};

use dmt_base::error::{Result, not_found};
use dmt_base::value::text_at;

use crate::resource::file_text;

/// the examples, of one target or of every one, each with its text (target: the text it is for, fetchxml
/// or csharp; a program in JavaScript is written from the same T-SQL as one in C#: their examples are the same)
pub fn example_list(target: Option<&str>) -> Vec<Value> {
    let declared = file_text("example/example.yaml").and_then(|text| dmt_base::yaml::yaml_read(&text).ok()).unwrap_or_else(|| json!({}));
    let wanted = match target {
        Some("javascript") => Some("csharp"),
        other => other,
    };
    dmt_base::value::list_at(&declared, "exampleList")
        .iter()
        .filter(|one| wanted.is_none_or(|wanted| text_at(one, "target") == wanted))
        .map(|one| {
            let mut out = one.as_object().cloned().unwrap_or_default();
            out.insert("sql".into(), json!(file_text(&format!("example/{}.sql", text_at(one, "id"))).unwrap_or_default()));
            Value::Object(out)
        })
        .collect()
}

pub fn example_get(example_id: &str) -> Result<Value> {
    example_list(None).into_iter().find(|one| text_at(one, "id") == example_id).ok_or_else(|| not_found(format!("no example {example_id}")))
}
