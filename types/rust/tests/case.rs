//! The cases of the type system run in Rust (../../case/README.md): every case file, every question, the answer held
//! as far as the case says it. The same files are run by the tests of python (`../python/tests/test_case.py`).

use std::path::PathBuf;

use serde_json::{Value, json};
use type_system::{TypeSet, py_eq, yaml_value_of};

fn case_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("case")
}

fn total_is_sum(value: &Value) -> Vec<Value> {
    let Some(total) = value.get("total").filter(|one| !one.is_null()) else { return Vec::new() };
    let amount: f64 = value.get("lineList").and_then(Value::as_array).into_iter().flatten().map(|line| line.get("amount").and_then(Value::as_f64).unwrap_or(0.0)).sum();
    if total.as_f64() == Some(amount) {
        Vec::new()
    } else {
        vec![json!({ "at": "/total", "message": format!("total is {total}: its lines come to {amount}") })]
    }
}

fn unit_default(value: &Value) -> Value {
    let mut out = value.clone();
    if let Some(list) = out.get_mut("lineList").and_then(Value::as_array_mut) {
        for line in list.iter_mut().filter_map(Value::as_object_mut) {
            line.entry("unit").or_insert(json!("piece"));
        }
    }
    out
}

fn give(types: &mut TypeSet, name: &str) {
    match name {
        "case.total-is-sum" => types.check_give(name, Box::new(total_is_sum)),
        "case.unit-default" => types.upgrade_give("shop.order", 1, 2, Box::new(unit_default)),
        other => panic!("a case asks for {other}, which this runner does not give"),
    }
}

/// what does not hold of an answer, as far as the case says it: '' when it holds
fn held(expected: &Value, actual: &Value, at: &str) -> String {
    match expected {
        Value::Object(map) => {
            let Some(actual_map) = actual.as_object() else { return format!("{at}: {actual} is no map") };
            for (key, value) in map {
                let Some(found) = actual_map.get(key) else { return format!("{at}: no {key} in {actual}") };
                let problem = held(value, found, &format!("{at}.{key}"));
                if !problem.is_empty() {
                    return problem;
                }
            }
            String::new()
        }
        Value::Array(list) => {
            let Some(actual_list) = actual.as_array().filter(|one| one.len() == list.len()) else { return format!("{at}: {actual} holds not the {} of {expected}", list.len()) };
            for (index, value) in list.iter().enumerate() {
                let problem = held(value, &actual_list[index], &format!("{at}[{index}]"));
                if !problem.is_empty() {
                    return problem;
                }
            }
            String::new()
        }
        // a boolean is held by a boolean alone; a number by any number of its value
        Value::Bool(_) if !actual.is_boolean() => format!("{at}: {actual} is not {expected}"),
        _ if actual.is_boolean() && !expected.is_boolean() => format!("{at}: {actual} is not {expected}"),
        _ if py_eq(expected, actual) => String::new(),
        _ => format!("{at}: {actual} is not {expected}"),
    }
}

fn text(one: &Value, key: &str) -> String {
    one.get(key).and_then(Value::as_str).unwrap_or("").to_string()
}

fn ask(types: &TypeSet, one: &Value) -> Value {
    let said = text(one, "ask");
    let type_said = one.get("type").and_then(Value::as_str);
    match said.as_str() {
        "check" => Value::Array(types.check(&one["value"], type_said)),
        "type_of" => types.type_of(&one["value"]).map(Value::String).unwrap_or(Value::Null),
        "is_of" => json!(types.is_of(&one["value"], &text(one, "type"))),
        "made_of" => Value::Array(types.made_of(&text(one, "type"))),
        "reach" => Value::Array(types.reach(&text(one, "given"), &text(one, "asked"))),
        "part_list" => Value::Array(types.part_list(&one["value"], &text(one, "asked"), type_said)),
        "given_where_asked" => types.given_where_asked(&text(one, "given"), &text(one, "asked")),
        "upgrade" => {
            let before = one["value"].clone();
            let (value, problems) = types.upgrade(&one["value"], &text(one, "to"));
            assert_eq!(one["value"], before, "an upgrade changed the value it was given");
            json!({ "value": value, "problems": problems })
        }
        "problems" => Value::Array(types.problems()),
        other => panic!("a case asks {other}, which this runner does not know"),
    }
}

#[test]
fn every_case() {
    let mut path_list: Vec<PathBuf> = std::fs::read_dir(case_dir()).expect("the cases").flatten().map(|one| one.path()).filter(|one| one.extension().is_some_and(|ext| ext == "yaml")).collect();
    path_list.sort();
    assert!(!path_list.is_empty(), "no case found");
    let mut count = 0;
    let mut failed: Vec<String> = Vec::new();
    for path in &path_list {
        let name = path.file_name().unwrap().to_string_lossy().to_string();
        let case = yaml_value_of(&std::fs::read_to_string(path).unwrap()).unwrap();
        assert_eq!(case["format"], "types.case/1", "{name}");
        let mut types = TypeSet::new();
        for declaration in case.get("typeList").and_then(Value::as_array).into_iter().flatten() {
            let where_ = format!("{name}: {}/{}", text(declaration, "id"), declaration.get("version").map(Value::to_string).unwrap_or_default());
            types.declare(declaration, "case", &where_).unwrap_or_else(|error| panic!("{error}"));
        }
        for give_name in case.get("giveList").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str) {
            give(&mut types, give_name);
        }
        for (index, one) in case.get("askList").and_then(Value::as_array).into_iter().flatten().enumerate() {
            let where_ = format!("{name} ask {} ({})", index + 1, text(one, "ask"));
            count += 1;
            if text(one, "ask") == "declare" {
                let answer = types.declare(&one["declaration"], "case", "the case");
                match (one.get("refused").and_then(Value::as_str), answer) {
                    (Some(words), Err(error)) if error.0.contains(words) => {}
                    (Some(words), answer) => failed.push(format!("{where_}: refused with {words:?} expected, answered {answer:?}")),
                    (None, Err(error)) => failed.push(format!("{where_}: refused: {error}")),
                    (None, Ok(_)) => {}
                }
                continue;
            }
            let answer = ask(&types, one);
            let problem = held(&one["answer"], &answer, "answer");
            if !problem.is_empty() {
                failed.push(format!("{where_}: {problem}\n  answered: {answer}"));
            }
        }
    }
    assert!(failed.is_empty(), "{}", failed.join("\n"));
    assert!(count > 60, "{count} questions asked");
}

#[test]
fn a_folder_is_loaded_and_what_does_not_read_is_refused() {
    let folder = std::env::temp_dir().join(format!("type-system-load-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    std::fs::write(folder.join("thing.1.yaml"), "format: types.type/1\nid: my.thing\nversion: 1\nlabel: Thing\nschema: { type: object }\n").unwrap();
    std::fs::write(folder.join("README.md"), "not a declaration, not read").unwrap();
    let mut types = TypeSet::new();
    let loaded = types.load(&folder, "me").unwrap();
    assert_eq!(loaded.iter().map(|one| one["ref"].clone()).collect::<Vec<_>>(), vec![json!("my.thing/1")]);
    assert_eq!(types.get("my.thing/1").unwrap()["by"], "me");
    assert!(types.load(&folder, "again").is_err());
    std::fs::write(folder.join("broken.yaml"), "format: [").unwrap();
    assert!(TypeSet::new().load(&folder, "").is_err());
    std::fs::remove_dir_all(&folder).unwrap();
}
