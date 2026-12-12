//! Ids and times, as python gives them (`dmt/util/ids.py`): an id is base36 of the microseconds since the
//! epoch (ids sort by creation, are ASCII and short, as react-doc's are); a time is ISO 8601 with the
//! local offset, to the millisecond.

use regex::Regex;
use std::sync::{Mutex, OnceLock};

use dmt_base::error::{Result, invalid};

const ALPHABET: &[u8] = b"0123456789abcdefghijklmnopqrstuvwxyz";

pub fn base36(mut number: u128) -> String {
    if number == 0 {
        return "0".into();
    }
    let mut out = Vec::new();
    while number > 0 {
        out.push(ALPHABET[(number % 36) as usize]);
        number /= 36;
    }
    out.reverse();
    String::from_utf8(out).unwrap_or_default()
}

/// a new id: never the same twice in this process, after every id made before it
pub fn id_new() -> String {
    static LAST: Mutex<u128> = Mutex::new(0);
    let mut last = LAST.lock().unwrap_or_else(|poison| poison.into_inner());
    let mut now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|time| time.as_micros()).unwrap_or(0);
    if now <= *last {
        now = *last + 1;
    }
    *last = now;
    base36(now)
}

/// ISO 8601 with the local offset, to the millisecond: 2026-12-13T05:32:11.123+09:00
pub fn time_now() -> String {
    chrono::Local::now().format("%Y-%m-%dT%H:%M:%S%.3f%:z").to_string()
}

fn slug_regex() -> &'static Regex {
    static SLUG: OnceLock<Regex> = OnceLock::new();
    SLUG.get_or_init(|| Regex::new(r"^[a-z0-9][a-z0-9_.-]*$").expect("the form of an id"))
}

/// an id of the form every id has, else refused saying what it is
pub fn slug_check(text: &str, what: &str) -> Result<String> {
    if slug_regex().is_match(text) {
        Ok(text.to_string())
    } else {
        Err(invalid(format!("ValueError: {what} is lowercase ASCII letters, digits, \"_\", \"-\" and \".\", starting with a letter or digit: '{text}'")))
    }
}

/// an ASCII folder name from any name: what is not ASCII gives way
pub fn slug_from(text: &str, fallback: &str) -> String {
    static NOT_SLUG: OnceLock<Regex> = OnceLock::new();
    let lowered = text.to_lowercase();
    let replaced = NOT_SLUG.get_or_init(|| Regex::new(r"[^a-z0-9_.-]+").expect("what a slug is not")).replace_all(&lowered, "-");
    let slug: String = replaced.trim_matches(['-', '.']).chars().take(48).collect();
    if slug.is_empty() { fallback.to_string() } else { slug }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_sort_by_creation_and_names_become_folders() {
        let (one, two) = (id_new(), id_new());
        assert!(one < two && one.len() == two.len());
        assert_eq!(base36(35), "z");
        assert_eq!(slug_from("My Workspace (2)", "x"), "my-workspace-2");
        assert_eq!(slug_from("日本", "workspace"), "workspace");
        assert!(time_now().len() >= 29);
    }
}
