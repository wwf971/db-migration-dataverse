//! Ranks (`dmt/util/rank.py`): the order a person gives things that have none of their own, each kept as
//! a text of its own (the digits 0-9a-z, compared as texts), so moving one thing changes one text; and
//! the order of a list of things by data folder, then rank (`dmt/core/resource_order.py`).

use serde_json::Value;

use dmt_base::error::{Result, invalid};

const ALPHABET: &str = "0123456789abcdefghijklmnopqrstuvwxyz";
const BASE: usize = 36;

pub fn rank_is(rank: &str) -> bool {
    !rank.is_empty() && rank.chars().all(|one| ALPHABET.contains(one)) && !rank.ends_with('0')
}

fn digit(text: &str, index: usize) -> Option<usize> {
    text.as_bytes().get(index).and_then(|byte| ALPHABET.find(*byte as char))
}

/// a rank after low and before high; either may be empty (the first, the last)
pub fn rank_between(low: &str, high: &str) -> Result<String> {
    if !high.is_empty() && low >= high {
        return Err(invalid(format!("ValueError: no rank stands between '{low}' and '{high}'")));
    }
    let mut high = high.to_string();
    let mut out = String::new();
    let mut index = 0;
    loop {
        let digit_low = digit(low, index).unwrap_or(0);
        let digit_high = if index < high.len() { digit(&high, index).unwrap_or(BASE) } else { BASE };
        if digit_high - digit_low > 1 {
            out.push(ALPHABET.as_bytes()[(digit_low + digit_high) / 2] as char);
            return Ok(out);
        }
        // the same digit, or two next to each other: it is kept, and the rank is a digit longer
        out.push(ALPHABET.as_bytes()[digit_low] as char);
        if digit_high != digit_low {
            high.clear();
        }
        index += 1;
    }
}

/// the ranks of things standing in an order, those that have none given one between their neighbours;
/// one out of order is given a new one too
pub fn rank_list_fill(rank_list: &[String]) -> Result<Vec<String>> {
    let given: Vec<String> = rank_list.iter().map(|rank| if rank_is(rank) { rank.clone() } else { String::new() }).collect();
    let mut out: Vec<String> = Vec::new();
    for (index, rank) in given.iter().enumerate() {
        let low = out.last().cloned().unwrap_or_default();
        if !rank.is_empty() && *rank > low {
            out.push(rank.clone());
            continue;
        }
        let high = given[index + 1..].iter().find(|later| !later.is_empty() && **later > low).cloned().unwrap_or_default();
        out.push(rank_between(&low, &high)?);
    }
    Ok(out)
}

/// count ranks after low and before high, in order, spread evenly over the room between them: as few
/// digits as that room allows
pub fn rank_list_between(low: &str, high: &str, count: usize) -> Result<Vec<String>> {
    if !high.is_empty() && low >= high {
        return Err(invalid(format!("ValueError: no rank stands between '{low}' and '{high}'")));
    }
    if count == 0 {
        return Ok(Vec::new());
    }
    if count == 1 {
        return Ok(vec![rank_between(low, high)?]);
    }
    let value_of = |rank: &str, width: usize| -> u128 {
        let mut out: u128 = 0;
        for index in 0..width {
            out = out * BASE as u128 + digit(rank, index).unwrap_or(0) as u128;
        }
        out
    };
    let rank_of = |mut value: u128, width: usize| -> String {
        let mut digit_list = vec![b'0'; width];
        for index in (0..width).rev() {
            digit_list[index] = ALPHABET.as_bytes()[(value % BASE as u128) as usize];
            value /= BASE as u128;
        }
        String::from_utf8(digit_list).unwrap_or_default().trim_end_matches('0').to_string()
    };
    let mut width = low.len().max(high.len()).max(1);
    loop {
        let value_low = value_of(low, width);
        let value_high = if high.is_empty() { (BASE as u128).pow(width as u32) } else { value_of(high, width) };
        if value_high - value_low >= count as u128 + 1 {
            let step = (value_high - value_low) / (count as u128 + 1);
            return Ok((0..count).map(|index| rank_of(value_low + step * (index as u128 + 1), width)).collect());
        }
        width += 1;
    }
}

/// things moved to an index of a list kept in rank order: the ranks to write, as few as can be (python's
/// rank_move, react-comp-misc's rankMove). id_list: the ids as the list stands in rank order; rank_of:
/// the rank of each now; moved: the ids moved, in order; index: where they go in the list without them
/// (None: the end). -> [(id, rank)] of what changes
pub fn rank_move(id_list: &[String], rank_of: &dyn Fn(&str) -> String, moved: &[String], index: Option<usize>) -> Result<Vec<(String, String)>> {
    let stay_list: Vec<&String> = id_list.iter().filter(|one| !moved.contains(one)).collect();
    let at = index.map(|index| index.min(stay_list.len())).unwrap_or(stay_list.len());
    let rank_now = |one: &str| {
        let rank = rank_of(one);
        if rank_is(&rank) { rank } else { String::new() }
    };
    let mut ranked_count = 0;
    while ranked_count < stay_list.len() && !rank_now(stay_list[ranked_count]).is_empty() {
        ranked_count += 1;
    }
    let attempt = || -> Result<(Vec<String>, Vec<String>)> {
        if at <= ranked_count {
            let low = if at > 0 { rank_now(stay_list[at - 1]) } else { String::new() };
            let high = if at < ranked_count { rank_now(stay_list[at]) } else { String::new() };
            Ok((moved.to_vec(), rank_list_between(&low, &high, moved.len())?))
        } else {
            let low = if ranked_count > 0 { rank_now(stay_list[ranked_count - 1]) } else { String::new() };
            let mut written: Vec<String> = stay_list[ranked_count..at].iter().map(|one| (*one).clone()).collect();
            written.extend(moved.iter().cloned());
            let ranks = rank_list_between(&low, "", written.len())?;
            Ok((written, ranks))
        }
    };
    let (written, ranks) = match attempt() {
        Ok(found) => found,
        Err(_) => {
            // two neighbours of the same rank: the whole list ranked anew
            let mut order: Vec<String> = stay_list[..at].iter().map(|one| (*one).clone()).collect();
            order.extend(moved.iter().cloned());
            order.extend(stay_list[at..].iter().map(|one| (*one).clone()));
            let ranks = rank_list_between("", "", order.len())?;
            (order, ranks)
        }
    };
    Ok(written.into_iter().zip(ranks).filter(|(one, rank)| rank_now(one) != *rank).collect())
}

fn text_of(one: &Value, key: &str) -> String {
    one.get(key).and_then(Value::as_str).unwrap_or("").to_string()
}

/// the things in the order a person gave them: by data folder (the folders in the order their first thing
/// comes), in a folder the ranked by rank, the unranked after them in the order given
pub fn order_sorted(thing_list: Vec<Value>) -> Vec<Value> {
    let folder_of = |one: &Value| {
        let folder = text_of(one, "partition");
        if folder.is_empty() { "real".to_string() } else { folder }
    };
    let mut folder_list: Vec<String> = Vec::new();
    for one in &thing_list {
        let folder = folder_of(one);
        if !folder_list.contains(&folder) {
            folder_list.push(folder);
        }
    }
    let mut keyed: Vec<((usize, u8, String), Value)> = thing_list
        .into_iter()
        .map(|one| {
            let index = folder_list.iter().position(|folder| *folder == folder_of(&one)).unwrap_or(0);
            let rank = text_of(&one, "rank");
            let key = if rank_is(&rank) { (index, 0, rank) } else { (index, 1, String::new()) };
            (key, one)
        })
        .collect();
    // a stable sort keeps the order given among the unranked
    keyed.sort_by(|one, two| one.0.cmp(&two.0));
    keyed.into_iter().map(|(_, one)| one).collect()
}

fn folder_of(one: &Value) -> String {
    let folder = text_of(one, "partition");
    if folder.is_empty() { "real".to_string() } else { folder }
}

/// the ranks to write for a thing put right before one (before), right after one (after), or last,
/// among the things of its data folder (thing_list: every thing of the list, in the order they were
/// made); `word` names the things in a refusal
pub fn order_move(thing_list: &[Value], moved: &str, before: &str, after: &str, word: &str) -> Result<Vec<(String, String)>> {
    if !before.is_empty() && !after.is_empty() {
        return Err(invalid(format!("a {word} is put right before one, or right after one, not both")));
    }
    let by_id = |id: &str| thing_list.iter().find(|one| text_of(one, "id") == id);
    let Some(moved_one) = by_id(moved) else { return Err(dmt_base::error::not_found(format!("no {word} {moved}"))) };
    let folder = folder_of(moved_one);
    let id_list: Vec<String> = order_sorted(thing_list.to_vec()).iter().filter(|one| folder_of(one) == folder).map(|one| text_of(one, "id")).collect();
    let stay_list: Vec<&String> = id_list.iter().filter(|one| one.as_str() != moved).collect();
    let beside = if before.is_empty() { after } else { before };
    let mut index = None;
    if !beside.is_empty() {
        if beside == moved {
            return Err(invalid(format!("a {word} is put beside another, not beside itself")));
        }
        let Some(beside_one) = by_id(beside) else { return Err(dmt_base::error::not_found(format!("no {word} {beside}"))) };
        if folder_of(beside_one) != folder {
            let name = |one: &Value, id: &str| { let name = text_of(one, "name"); if name.is_empty() { id.to_string() } else { name } };
            return Err(invalid(format!("{} lies in another data folder than {}: a {word} is put in order among those of its own data folder (your data, or its example instance)", name(beside_one, beside), name(moved_one, moved))));
        }
        index = stay_list.iter().position(|one| one.as_str() == beside).map(|at| at + usize::from(before.is_empty()));
    }
    rank_move(&id_list, &|id| by_id(id).map(|one| text_of(one, "rank")).unwrap_or_default(), &[moved.to_string()], index)
}

#[cfg(test)]
mod tests {
    use super::*;

    // what python's rank_between and rank_list_fill answer
    #[test]
    fn ranks_stand_between_their_neighbours_as_python_puts_them() {
        assert_eq!(rank_between("", "").unwrap(), "i");
        assert_eq!(rank_between("i", "").unwrap(), "r");
        assert_eq!(rank_between("i", "j").unwrap(), "ii");
        assert_eq!(rank_between("a", "a1").unwrap(), "a0i");
        assert!(rank_between("b", "a").is_err());
        assert_eq!(rank_list_fill(&["".into(), "i".into(), "".into(), "c".into()]).unwrap(), ["9", "i", "r", "v"]);
        assert_eq!(rank_list_between("", "", 3).unwrap(), ["9", "i", "r"]);
        assert_eq!(rank_list_between("a", "b", 2).unwrap(), ["ac", "ao"]);
        let id_list: Vec<String> = ["a", "b", "c"].map(String::from).to_vec();
        let ranks = |id: &str| if id == "a" { "i".to_string() } else { String::new() };
        assert_eq!(rank_move(&id_list, &ranks, &["c".to_string()], Some(1)).unwrap(), [("c".to_string(), "r".to_string())]);
        assert_eq!(rank_move(&id_list, &ranks, &["a".to_string()], None).unwrap(), [("b".to_string(), "9".to_string()), ("c".to_string(), "i".to_string()), ("a".to_string(), "r".to_string())]);
    }
}
