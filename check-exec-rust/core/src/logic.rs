//! Logic expressions (doc/dmt_impl_logic.md): AND, OR and NOT over leaves of any kind, nested as
//! deep as needed. The same tree the other tools of db-migration-tool keep (backend/dmt/logic): a
//! row filter, how a row finds its row, how the records two lookups refer to are held together are
//! each a logic expression whose leaves are their own.
//!
//! ```text
//! group    { op: and | or, itemList: [node, ...] }   every one, or any one, of its items holds
//!          { op: not, itemList: [node] }             exactly one item: holds when it does not
//! leaf     any mapping whose op is not and / or / not: what it says is its owner's
//! nothing  null, {} or a group of no items: holds
//! ```
//!
//! Nothing here knows a leaf: an owner gives what a leaf means as a function.

use serde_json::Value;

pub const LOGIC_OP_LIST: [&str; 3] = ["and", "or", "not"];
pub const LOGIC_DEPTH_MAX: usize = 12;
pub const LOGIC_NOT_PROBLEM: &str = "NOT takes exactly one item: put a group inside it to negate several";

#[derive(Debug, Clone, PartialEq)]
pub struct Problem {
    pub level: &'static str,
    pub message: String,
}

pub fn op_of(node: &Value) -> &str {
    node.get("op").and_then(Value::as_str).unwrap_or("")
}

pub fn is_group(node: &Value) -> bool {
    node.is_object() && LOGIC_OP_LIST.contains(&op_of(node))
}

fn item_list(node: &Value) -> &[Value] {
    node.get("itemList").and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[])
}

/// nothing said: null, {}, or a group of no items
pub fn is_empty(node: &Value) -> bool {
    match node {
        Value::Null => true,
        Value::Object(map) => map.is_empty() || (is_group(node) && item_list(node).is_empty()),
        Value::String(text) => text.is_empty(),
        Value::Array(list) => list.is_empty(),
        _ => false,
    }
}

/// a not holding no item or several: never judged, never read as and or as or
fn not_is_wrong(node: &Value) -> bool {
    if op_of(node) != "not" {
        return false;
    }
    match node.get("itemList") {
        None | Some(Value::Null) => true,
        Some(Value::Array(list)) => list.len() != 1,
        Some(_) => false,
    }
}

/// whether it holds. A group of no items holds; a not holds when its one item does not
pub fn eval(node: &Value, leaf_eval: &mut dyn FnMut(&Value) -> bool) -> Result<bool, String> {
    if is_empty(node) {
        return Ok(true);
    }
    if !is_group(node) {
        return Ok(leaf_eval(node));
    }
    if not_is_wrong(node) {
        return Err(LOGIC_NOT_PROBLEM.into());
    }
    let list = item_list(node);
    match op_of(node) {
        "and" => {
            for item in list {
                if !eval(item, leaf_eval)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        "or" => {
            for item in list {
                if eval(item, leaf_eval)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        _ => Ok(!eval(&list[0], leaf_eval)?),
    }
}

/// its leaves, in the order they are met
pub fn leaf_list(node: &Value) -> Vec<&Value> {
    fn walk<'a>(one: &'a Value, out: &mut Vec<&'a Value>) {
        if is_empty(one) {
            return;
        }
        if is_group(one) {
            for item in item_list(one) {
                walk(item, out);
            }
        } else {
            out.push(one);
        }
    }
    let mut out = Vec::new();
    walk(node, &mut out);
    out
}

/// what is wrong with it as it is written: its form and each leaf (leaf_check)
pub fn check(node: &Value, leaf_check: &mut dyn FnMut(&Value) -> Vec<Problem>, what: &str) -> Vec<Problem> {
    fn walk(one: &Value, depth: usize, what: &str, leaf_check: &mut dyn FnMut(&Value) -> Vec<Problem>, out: &mut Vec<Problem>) {
        if not_is_wrong(one) {
            out.push(Problem { level: "error", message: format!("NOT in {what} takes exactly one item: put a group inside it to negate several") });
        }
        if is_empty(one) {
            return;
        }
        if !one.is_object() {
            out.push(Problem { level: "error", message: format!("{what} is a leaf or a group {{ op: and | or | not, itemList }}") });
            return;
        }
        if is_group(one) {
            if depth > LOGIC_DEPTH_MAX {
                out.push(Problem { level: "error", message: format!("{what} is nested no deeper than {LOGIC_DEPTH_MAX} groups") });
                return;
            }
            match one.get("itemList") {
                Some(Value::Array(list)) => {
                    for item in list {
                        walk(item, depth + 1, what, leaf_check, out);
                    }
                }
                _ => out.push(Problem { level: "error", message: format!("a group of {what} holds a list of items (itemList)") }),
            }
            return;
        }
        out.extend(leaf_check(one));
    }
    let mut out = Vec::new();
    walk(node, 0, what, leaf_check, &mut out);
    out
}

/// it in words: the leaves as leaf_text says them, joined by and / or, not (...) around the one
/// item of a not; a nested group in parentheses
pub fn text(node: &Value, leaf_text: &dyn Fn(&Value) -> String) -> String {
    fn walk(node: &Value, leaf_text: &dyn Fn(&Value) -> String, is_top: bool) -> String {
        if is_empty(node) {
            return String::new();
        }
        if !is_group(node) {
            return leaf_text(node);
        }
        let op = op_of(node);
        let part_list: Vec<String> = item_list(node).iter().map(|item| walk(item, leaf_text, op == "not")).filter(|one| !one.is_empty()).collect();
        if part_list.is_empty() {
            return String::new();
        }
        if op == "not" {
            return format!("not ({})", part_list.join(", "));
        }
        if part_list.len() == 1 {
            return part_list.into_iter().next().unwrap_or_default();
        }
        let joined = part_list.join(&format!(" {op} "));
        if is_top { joined } else { format!("({joined})") }
    }
    walk(node, leaf_text, true)
}

/// the same tree with each leaf replaced by what leaf_map answers
pub fn map(node: &Value, leaf_map: &mut dyn FnMut(&Value) -> Value) -> Value {
    if is_empty(node) {
        return node.clone();
    }
    if !is_group(node) {
        return leaf_map(node);
    }
    let mut out = node.clone();
    let list: Vec<Value> = item_list(node).iter().map(|item| map(item, leaf_map)).collect();
    if let Some(object) = out.as_object_mut() {
        object.insert("itemList".into(), Value::Array(list));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn holds(node: &Value) -> bool {
        eval(node, &mut |leaf| leaf.get("v").and_then(Value::as_bool).unwrap_or(false)).unwrap()
    }

    #[test]
    fn groups_hold_as_and_or_not() {
        let yes = json!({"v": true});
        let no = json!({"v": false});
        assert!(holds(&json!(null)));
        assert!(holds(&json!({"op": "and", "itemList": []})));
        assert!(holds(&json!({"op": "and", "itemList": [yes, yes]})));
        assert!(!holds(&json!({"op": "and", "itemList": [yes, no]})));
        assert!(holds(&json!({"op": "or", "itemList": [no, yes]})));
        assert!(holds(&json!({"op": "not", "itemList": [no]})));
        assert!(holds(&json!({"op": "and", "itemList": [yes, {"op": "not", "itemList": [{"op": "or", "itemList": [no, no]}]}]})));
    }

    #[test]
    fn a_not_of_several_is_never_judged() {
        let node = json!({"op": "not", "itemList": [{"v": true}, {"v": true}]});
        assert!(eval(&node, &mut |_| true).is_err());
        assert_eq!(check(&node, &mut |_| vec![], "a filter").len(), 1);
    }

    #[test]
    fn it_reads_in_words() {
        let node = json!({"op": "and", "itemList": [{"n": "a"}, {"op": "or", "itemList": [{"n": "b"}, {"n": "c"}]}, {"op": "not", "itemList": [{"n": "d"}]}]});
        let said = text(&node, &|leaf| leaf["n"].as_str().unwrap().to_string());
        assert_eq!(said, "a and (b or c) and not (d)");
        assert_eq!(leaf_list(&node).len(), 4);
    }
}
