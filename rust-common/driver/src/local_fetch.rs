//! A FetchXML query answered by a local database (backend/dmt/local/fetchxml.py,
//! doc/dmt_impl_connection.md#the-local-database), as Dataverse answers one where a reader meets it: so a query is
//! written, tried and tested with no Dataverse at hand.
//!
//! ```text
//! fetch_run(store, xml) -> FetchFound { rowList, isMore, lookupKeyList, table }
//! row     { value: { key: raw }, text: { key: what is shown } }
//! key     a column of the first table by its logical name; of a linked table alias.column (the alias of its
//!         link-entity, else {table}{n}); an aggregate or an attribute given an alias by that alias
//! text    the label of an option, the primary name of what a lookup refers to: what Dataverse shows
//! ```
//!
//! What it knows: attributes (alias), all-attributes, filters of and / or nested, link-entity (inner, outer, and
//! the links that only keep rows: in, exists, any, not any), order, top, count and page, distinct, aggregates
//! (count, countcolumn, sum, avg, min, max) with groupby. An operator it has no rule for is refused in words (a
//! 400), never answered wrongly. Python's order of judging is kept, and with it which refusal comes first.

use chrono::{Datelike, Duration, NaiveDate};
use serde_json::{Map, Value, json};
use std::cell::RefCell;
use std::cmp::Ordering;
use std::collections::HashMap;
use std::rc::Rc;

use super::DriverError;
use super::local::{LocalStore, float_of};
use dmt_base::value::{py_repr_text, py_str, text_at};
use dmt_base::xml::{Element, parse};

const PAGE_SIZE_DEFAULT: i64 = 5000;
const NUMBER_TYPE_LIST: [&str; 8] = ["Integer", "BigInt", "Decimal", "Double", "Money", "Picklist", "State", "Status"];
const LOOKUP_TYPE_LIST: [&str; 3] = ["Lookup", "Customer", "Owner"];
const CHOICE_TYPE_LIST: [&str; 4] = ["Picklist", "State", "Status", "MultiSelectPicklist"];
const LINK_KEEP_LIST: [&str; 3] = ["in", "exists", "any"];
const LINK_DROP: &str = "not any";
const AGGREGATE_LIST: [&str; 6] = ["count", "countcolumn", "sum", "avg", "min", "max"];

/// what a query answered: a page of its rows
#[derive(Debug, Clone)]
pub struct FetchFound {
    pub row_list: Vec<Value>,
    pub is_more: bool,
    pub lookup_key_list: Vec<String>,
    pub table: String,
}

type Row = Rc<Map<String, Value>>;
/// a row of the query: the row of each table by its alias (None: an outer link that found none)
type Bound = Vec<(String, Option<Row>)>;

fn refuse(message: impl Into<String>) -> DriverError {
    DriverError { code: "0x80041103".into(), ..DriverError::new(message, 400) }
}

/// what python raises that is no refusal of the database: its words, as a run's failure says them
fn raised(message: impl Into<String>) -> DriverError {
    DriverError::new(message, 0)
}

fn is_empty(value: Option<&Value>) -> bool {
    matches!(value, None | Some(Value::Null)) || value.and_then(Value::as_str) == Some("")
}

fn bound_get<'a>(bound: &'a Bound, alias: &str) -> Option<&'a Row> {
    bound.iter().find(|(one, _)| one == alias).and_then(|(_, row)| row.as_ref())
}

fn bound_with(bound: &Bound, alias: &str, row: Option<Row>) -> Bound {
    let mut out = bound.clone();
    match out.iter_mut().find(|(one, _)| one == alias) {
        Some(found) => found.1 = row,
        None => out.push((alias.to_string(), row)),
    }
    out
}

/// a value as it is compared: a number as a number, anything else as a text without case. A number stands before
/// any text, as python's tuples (0, n) and (1, t) do
#[derive(Debug, Clone)]
enum Key {
    Number(f64),
    Text(String),
}

impl Key {
    fn compare(&self, other: &Key) -> Option<Ordering> {
        match (self, other) {
            (Key::Number(one), Key::Number(two)) => one.partial_cmp(two),
            (Key::Text(one), Key::Text(two)) => Some(one.cmp(two)),
            (Key::Number(_), Key::Text(_)) => Some(Ordering::Less),
            (Key::Text(_), Key::Number(_)) => Some(Ordering::Greater),
        }
    }

    fn is_same(&self, other: &Key) -> bool {
        self.compare(other) == Some(Ordering::Equal)
    }

    fn is_text(&self) -> bool {
        matches!(self, Key::Text(_))
    }
}

fn text_lower(value: &Value) -> String {
    py_str(value).trim().to_lowercase()
}

fn comparable(value: &Value, column: Option<&Value>) -> Key {
    let kind = column.map(|column| text_at(column, "type")).unwrap_or("");
    let is_number = matches!(value, Value::Number(_));
    if NUMBER_TYPE_LIST.contains(&kind) || is_number {
        if let Some(number) = float_of(value) {
            return Key::Number(number);
        }
    }
    if kind == "Boolean" || value.is_boolean() {
        let said = text_lower(value);
        return Key::Number(if said == "1" || said == "true" { 1.0 } else { 0.0 });
    }
    Key::Text(text_lower(value))
}

/// python's date.fromisoformat (3.11) of the first ten characters of a value's text
fn day_of(value: &Value) -> Option<NaiveDate> {
    let text: String = py_str(value).chars().take(10).collect();
    let chars: Vec<char> = text.chars().collect();
    if !chars.iter().all(char::is_ascii) || ![7, 8, 10].contains(&chars.len()) {
        return None;
    }
    let number = |from: usize, to: usize| -> Option<u32> { if chars[from..to].iter().all(char::is_ascii_digit) { text[from..to].parse().ok() } else { None } };
    let year = number(0, 4)? as i32;
    let has_dash = chars[4] == '-';
    let mut at = 4 + usize::from(has_dash);
    if chars.get(at) == Some(&'W') {
        at += 1;
        let week = number(at, (at + 2).min(chars.len()))?;
        at += 2;
        let mut day = 1;
        if chars.len() > at {
            if (chars[at] == '-') != has_dash {
                return None;
            }
            at += usize::from(has_dash);
            day = number(at, (at + 1).min(chars.len()))?;
            if at + 1 != chars.len() {
                return None;
            }
        } else if at != chars.len() {
            return None;
        }
        if !(1..=7).contains(&day) || !(1..=53).contains(&week) {
            return None;
        }
        let found = NaiveDate::from_isoywd_opt(year, week, chrono::Weekday::try_from((day - 1) as u8).ok()?)?;
        return if week == 53 && found.iso_week().week() != 53 { None } else { Some(found) };
    }
    if chars.len() != if has_dash { 10 } else { 8 } {
        return None;
    }
    let month = number(at, at + 2)?;
    at += 2;
    if (chars[at] == '-') != has_dash {
        return None;
    }
    at += usize::from(has_dash);
    let day = number(at, at + 2)?;
    NaiveDate::from_ymd_opt(year, month, day).filter(|date| (1..=9999).contains(&date.year()))
}

fn today() -> NaiveDate {
    chrono::Utc::now().date_naive()
}

/// a day moved by days, as python's date arithmetic does it, or its words when it cannot be
fn day_moved(day: NaiveDate, days: i64) -> Result<NaiveDate, DriverError> {
    if days.abs() > 999_999_999 {
        return Err(raised(format!("days={days}; must have magnitude <= 999999999")));
    }
    day.checked_add_signed(Duration::days(days)).filter(|moved| (1..=9999).contains(&moved.year())).ok_or_else(|| raised("date value out of range"))
}

/// python's int() of the number of days an operator is given
fn day_count(value: &Value) -> Result<i64, DriverError> {
    match float_of(value) {
        None => Ok(0),
        Some(number) if number == 0.0 => Ok(0),
        Some(number) if number.is_nan() => Err(raised("cannot convert float NaN to integer")),
        Some(number) if number.is_infinite() => Err(raised("cannot convert float infinity to integer")),
        Some(number) => Ok(number.trunc() as i64),
    }
}

/// python's int() of a text the query says (top, count, page)
fn int_of(text: &str) -> Result<i64, DriverError> {
    let said = text.trim();
    let digits = said.strip_prefix(['+', '-']).unwrap_or(said);
    let is_well = !digits.is_empty() && digits.chars().all(|c| c.is_ascii_digit() || c == '_') && !digits.starts_with('_') && !digits.ends_with('_') && !digits.contains("__");
    match is_well.then(|| said.replace('_', "").parse::<i64>().ok()).flatten() {
        Some(number) => Ok(number),
        None => Err(raised(format!("invalid literal for int() with base 10: {}", py_repr_text(text)))),
    }
}

/// a table of the query: the first, or a linked one (with how it is linked to the one above it)
struct Source {
    el: Element,
    table: Value,
    logical: String,
    alias: String,
    is_root: bool,
    column_by: Map<String, Value>,
    link_list: Vec<usize>,
    own: String,
    other: String,
    link_type: String,
    by_key: RefCell<Option<Rc<HashMap<String, Vec<Row>>>>>,
}

impl Source {
    fn key_of(&self, name: &str) -> String {
        if self.is_root { name.to_string() } else { format!("{}.{name}", self.alias) }
    }

    fn primary_id(&self) -> &str {
        text_at(&self.table, "primaryId")
    }

    fn is_column_answered(&self) -> bool {
        !LINK_KEEP_LIST.contains(&self.link_type.as_str()) && self.link_type != LINK_DROP
    }
}

struct Query<'a> {
    store: &'a LocalStore,
    fetch: Element,
    source_list: Vec<Source>,
    is_aggregate: bool,
    info: Value,
    choice_by: HashMap<String, Value>,
    like_by: RefCell<HashMap<String, Rc<regex::Regex>>>,
}

/// an operator: how many values it takes (0, 1, 2; -1 a list)
fn operator_count(operator: &str) -> Option<i32> {
    Some(match operator {
        "eq" | "gt" | "ge" | "lt" | "le" | "ne" | "neq" | "like" | "not-like" | "begins-with" | "not-begin-with" | "ends-with" | "not-end-with" | "on" | "on-or-after" | "on-or-before" => 1,
        "null" | "not-null" | "eq-userid" | "ne-userid" | "today" | "yesterday" | "tomorrow" | "this-month" | "this-year" => 0,
        "last-x-days" | "next-x-days" => 1,
        "in" | "not-in" => -1,
        "between" | "not-between" => 2,
        _ => return None,
    })
}

impl<'a> Query<'a> {
    fn new(store: &'a LocalStore, xml: &str) -> Result<Query<'a>, DriverError> {
        let fetch = parse(xml).map_err(|error| refuse(format!("the FetchXML is not well formed: {error}")))?;
        if fetch.tag != "fetch" {
            return Err(refuse("a FetchXML query starts with <fetch>"));
        }
        let Some(entity) = fetch.find("entity").filter(|entity| entity.get("name").is_some_and(|name| !name.is_empty())).cloned() else {
            return Err(refuse("the query names no entity"));
        };
        let choice_by: HashMap<String, Value> = store.schema.get("choiceList").and_then(Value::as_array).into_iter().flatten().map(|choice| (text_at(choice, "name").to_string(), choice.clone())).collect();
        let mut query = Query { store, source_list: Vec::new(), is_aggregate: fetch.get("aggregate").is_some_and(|said| said.to_lowercase() == "true"), fetch, info: store.info.clone(), choice_by, like_by: RefCell::new(HashMap::new()) };
        let alias = entity.get("name").unwrap_or("").to_lowercase();
        query.source_add(entity, alias, true)?;
        let mut link_count = 0;
        query.sources(0, &mut link_count)?;
        Ok(query)
    }

    fn source_add(&mut self, el: Element, alias: String, is_root: bool) -> Result<usize, DriverError> {
        let table = self.store.table_require(&el.get("name").unwrap_or("").to_lowercase())?.clone();
        let logical = text_at(&table, "logical").to_string();
        let column_by: Map<String, Value> = table.get("columnList").and_then(Value::as_array).into_iter().flatten().map(|column| (text_at(column, "logical").to_string(), column.clone())).collect();
        let own = el.get("from").unwrap_or("").to_lowercase();
        let other = el.get("to").unwrap_or("").to_lowercase();
        let link_type = el.get("link-type").filter(|said| !said.is_empty()).unwrap_or("inner").to_lowercase();
        self.source_list.push(Source { el, table, logical, alias, is_root, column_by, link_list: Vec::new(), own, other, link_type, by_key: RefCell::new(None) });
        Ok(self.source_list.len() - 1)
    }

    /// the linked tables under a table, each with its alias (its own, else {table}{n} as Dataverse numbers them)
    fn sources(&mut self, parent: usize, link_count: &mut usize) -> Result<(), DriverError> {
        let link_list: Vec<Element> = self.source_list[parent].el.find_all("link-entity").cloned().collect();
        for el in link_list {
            *link_count += 1;
            let alias = match el.get("alias").filter(|said| !said.is_empty()) {
                Some(said) => said.to_lowercase(),
                None => format!("{}{link_count}", el.get("name").unwrap_or("None").to_lowercase()),
            };
            let index = self.source_add(el, alias, false)?;
            let source = &self.source_list[index];
            if source.own.is_empty() || source.other.is_empty() {
                return Err(refuse(format!("the link-entity {} names no from or no to", source.logical)));
            }
            if !(LINK_KEEP_LIST.contains(&source.link_type.as_str()) || source.link_type == LINK_DROP || ["inner", "outer", "natural"].contains(&source.link_type.as_str())) {
                return Err(refuse(format!("the local database has no rule for the link-type {}", source.link_type)));
            }
            self.source_list[parent].link_list.push(index);
            self.sources(index, link_count)?;
        }
        Ok(())
    }

    /// the source an alias names: the last made under it, as python's dictionary keeps it
    fn source_of_alias(&self, alias: &str) -> Option<usize> {
        self.source_list.iter().rposition(|one| one.alias == alias)
    }

    fn rows_of(&self, logical: &str) -> Result<Vec<Row>, DriverError> {
        Ok(self.store.row_all(logical)?.into_iter().map(Rc::new).collect())
    }

    fn by_key(&self, index: usize) -> Result<Rc<HashMap<String, Vec<Row>>>, DriverError> {
        let source = &self.source_list[index];
        if let Some(found) = source.by_key.borrow().as_ref() {
            return Ok(Rc::clone(found));
        }
        let mut out: HashMap<String, Vec<Row>> = HashMap::new();
        for row in self.rows_of(&source.logical)? {
            if !is_empty(row.get(&source.own)) {
                out.entry(py_str(&row[&source.own]).to_lowercase()).or_default().push(row);
            }
        }
        let out = Rc::new(out);
        *source.by_key.borrow_mut() = Some(Rc::clone(&out));
        Ok(out)
    }

    // ---------- rows: each the row of each table by its alias
    fn rows(&self) -> Result<Vec<Bound>, DriverError> {
        let root = &self.source_list[0];
        let mut out: Vec<Bound> = self.rows_of(&root.logical)?.into_iter().map(|row| vec![(root.alias.clone(), Some(row))]).collect();
        out = self.links(0, out)?;
        let mut kept = Vec::new();
        for bound in out {
            if self.filters(0, &bound)? {
                kept.push(bound);
            }
        }
        Ok(kept)
    }

    fn links(&self, parent: usize, mut bound_list: Vec<Bound>) -> Result<Vec<Bound>, DriverError> {
        for &index in &self.source_list[parent].link_list {
            let source = &self.source_list[index];
            let by_key = self.by_key(index)?;
            let mut next_list: Vec<Bound> = Vec::new();
            for bound in bound_list {
                let parent_row = bound_get(&bound, &self.source_list[parent].alias);
                let key = parent_row.filter(|row| !is_empty(row.get(&source.other))).map(|row| py_str(&row[&source.other]).to_lowercase());
                let match_list: Vec<Bound> = match &key {
                    Some(key) => by_key.get(key).into_iter().flatten().map(|row| bound_with(&bound, &source.alias, Some(Rc::clone(row)))).collect(),
                    None => Vec::new(),
                };
                // the links under it, and its own conditions, decide which of its rows are there
                let mut kept = Vec::new();
                for one in self.links(index, match_list)? {
                    if self.filters(index, &one)? {
                        kept.push(one);
                    }
                }
                match source.link_type.as_str() {
                    kind if LINK_KEEP_LIST.contains(&kind) => {
                        if !kept.is_empty() {
                            next_list.push(bound);
                        }
                    }
                    LINK_DROP => {
                        if kept.is_empty() {
                            next_list.push(bound);
                        }
                    }
                    "outer" => {
                        if kept.is_empty() {
                            next_list.push(bound_with(&bound, &source.alias, None));
                        } else {
                            next_list.extend(kept);
                        }
                    }
                    _ => next_list.extend(kept),
                }
            }
            bound_list = next_list;
        }
        Ok(bound_list)
    }

    /// every filter of a table holds (the first that does not ends the asking)
    fn filters(&self, index: usize, bound: &Bound) -> Result<bool, DriverError> {
        for el in self.source_list[index].el.find_all("filter") {
            if !self.filter(index, el, bound)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// a filter: each of its conditions and filters judged, then all of them (and) or any (or)
    fn filter(&self, index: usize, el: &Element, bound: &Bound) -> Result<bool, DriverError> {
        let is_or = el.get("type").is_some_and(|said| said.to_lowercase() == "or");
        let mut said = Vec::new();
        for one in el.find_all("condition") {
            said.push(self.condition(index, one, bound)?);
        }
        for one in el.find_all("filter") {
            said.push(self.filter(index, one, bound)?);
        }
        if said.is_empty() {
            return Ok(true);
        }
        Ok(if is_or { said.iter().any(|one| *one) } else { said.iter().all(|one| *one) })
    }

    fn condition(&self, index: usize, el: &Element, bound: &Bound) -> Result<bool, DriverError> {
        let mut owner = index;
        if let Some(named) = el.get("entityname").filter(|said| !said.is_empty()) {
            owner = self.source_of_alias(&named.to_lowercase()).ok_or_else(|| refuse(format!("a condition names {named}, which the query does not link")))?;
        }
        let source = &self.source_list[owner];
        let name = el.get("attribute").unwrap_or("").to_lowercase();
        let column = source.column_by.get(&name);
        if column.is_none() && name != source.primary_id() {
            return Err(refuse(format!("'{}' entity doesn't contain attribute with Name = '{name}'", source.logical)));
        }
        let value = bound_get(bound, &source.alias).and_then(|row| row.get(&name)).cloned().unwrap_or(Value::Null);
        let operator = el.get("operator").unwrap_or("").to_lowercase();
        let count = operator_count(&operator).ok_or_else(|| refuse(format!("the local database has no rule for the operator {operator}")))?;
        let value_list: Vec<Value> = if let Some(other) = el.get("valueof").filter(|said| !said.is_empty()) {
            let mut other_name = other.to_lowercase();
            let mut other_source = owner;
            if let Some((alias, rest)) = other_name.clone().split_once('.') {
                other_name = rest.to_string();
                other_source = self.source_of_alias(alias).unwrap_or(owner);
            }
            let found = bound_get(bound, &self.source_list[other_source].alias).and_then(|row| row.get(&other_name)).cloned().unwrap_or(Value::Null);
            if is_empty(Some(&found)) {
                return Ok(false);
            }
            vec![found]
        } else if count == -1 || (count != 0 && el.get("value").is_none()) {
            el.find_all("value").map(|one| json!(one.text.clone().unwrap_or_default())).collect()
        } else {
            el.get("value").map(|said| vec![json!(said)]).unwrap_or_default()
        };
        if (count > 0 && (value_list.len() as i32) < count) || (count == -1 && value_list.is_empty()) {
            return Err(refuse(format!("the operator {operator} of {name} takes {}", if count != 1 { "values" } else { "a value" })));
        }
        self.judge(&operator, &value, &value_list, column)
    }

    fn like(&self, pattern: &str) -> Result<Rc<regex::Regex>, DriverError> {
        if let Some(found) = self.like_by.borrow().get(pattern) {
            return Ok(Rc::clone(found));
        }
        let mut body = String::new();
        for c in pattern.chars() {
            match c {
                '%' => body.push_str(".*"),
                '_' => body.push('.'),
                c => body.push_str(&regex::escape(&c.to_string())),
            }
        }
        // python's $ stands before a line feed that ends the text too
        let made = Rc::new(regex::Regex::new(&format!("(?is)\\A{body}\\n?\\z")).map_err(|error| raised(error.to_string()))?);
        self.like_by.borrow_mut().insert(pattern.to_string(), Rc::clone(&made));
        Ok(made)
    }

    fn judge(&self, operator: &str, value: &Value, value_list: &[Value], column: Option<&Value>) -> Result<bool, DriverError> {
        let empty = is_empty(Some(value));
        let first = value_list.first().cloned().unwrap_or(Value::Null);
        let compare = |wanted: &[Ordering]| -> bool {
            if empty {
                return false;
            }
            let (mut left, mut right) = (comparable(value, column), comparable(&first, column));
            if left.is_text() != right.is_text() {
                left = Key::Text(text_lower(value));
                right = Key::Text(text_lower(&first));
            }
            left.compare(&right).is_some_and(|said| wanted.contains(&said))
        };
        let text_test = |test: &dyn Fn(&str, &str) -> bool, is_not: bool| -> bool { !empty && test(&py_str(value).to_lowercase(), &py_str(&first).to_lowercase()) != is_not };
        // python's str(value or '').lower()
        let user = |value: &Value| -> String { if dmt_base::value::truthy(Some(value)) { py_str(value).to_lowercase() } else { String::new() } };
        let day_compare = |wanted: &[Ordering], symbol: &str| -> Result<bool, DriverError> {
            let Some(day) = day_of(value) else { return Ok(false) };
            match day_of(&first) {
                Some(other) => Ok(wanted.contains(&day.cmp(&other))),
                None if symbol == "==" => Ok(false),
                None => Err(raised(format!("'{symbol}' not supported between instances of 'datetime.date' and 'NoneType'"))),
            }
        };
        let day_test = |test: &dyn Fn(NaiveDate, NaiveDate, i64) -> Result<bool, DriverError>, is_counted: bool| -> Result<bool, DriverError> {
            let Some(day) = day_of(value) else { return Ok(false) };
            let number = if is_counted { day_count(&first)? } else { 0 };
            test(day, today(), number)
        };
        let key_in = || {
            let key = comparable(value, column);
            value_list.iter().any(|one| comparable(one, column).is_same(&key))
        };
        let between = || {
            let key = comparable(value, column);
            let low = comparable(&value_list[0], column);
            let high = comparable(&value_list[1], column);
            low.compare(&key).is_some_and(|said| said != Ordering::Greater) && key.compare(&high).is_some_and(|said| said != Ordering::Greater)
        };
        Ok(match operator {
            "eq" => compare(&[Ordering::Equal]),
            "gt" => compare(&[Ordering::Greater]),
            "ge" => compare(&[Ordering::Greater, Ordering::Equal]),
            "lt" => compare(&[Ordering::Less]),
            "le" => compare(&[Ordering::Less, Ordering::Equal]),
            "ne" | "neq" => empty || !comparable(value, column).is_same(&comparable(&first, column)),
            "null" => empty,
            "not-null" => !empty,
            "like" => !empty && self.like(&py_str(&first))?.is_match(&py_str(value)),
            "not-like" => empty || !self.like(&py_str(&first))?.is_match(&py_str(value)),
            "begins-with" => text_test(&|one, two| one.starts_with(two), false),
            "not-begin-with" => text_test(&|one, two| one.starts_with(two), true),
            "ends-with" => text_test(&|one, two| one.ends_with(two), false),
            "not-end-with" => text_test(&|one, two| one.ends_with(two), true),
            "in" => !empty && key_in(),
            "not-in" => empty || !key_in(),
            "between" => !empty && between(),
            "not-between" => empty || !between(),
            "eq-userid" => user(value) == user(self.info.get("userId").unwrap_or(&Value::Null)),
            "ne-userid" => user(value) != user(self.info.get("userId").unwrap_or(&Value::Null)),
            "on" => day_compare(&[Ordering::Equal], "==")?,
            "on-or-after" => day_compare(&[Ordering::Greater, Ordering::Equal], ">=")?,
            "on-or-before" => day_compare(&[Ordering::Less, Ordering::Equal], "<=")?,
            "today" => day_test(&|day, today, _| Ok(day == today), false)?,
            "yesterday" => day_test(&|day, today, _| Ok(day == day_moved(today, -1)?), false)?,
            "tomorrow" => day_test(&|day, today, _| Ok(day == day_moved(today, 1)?), false)?,
            "last-x-days" => day_test(&|day, today, number| Ok(day_moved(today, -number)? <= day && day <= today), true)?,
            "next-x-days" => day_test(&|day, today, number| Ok(today <= day && day <= day_moved(today, number)?), true)?,
            "this-month" => day_test(&|day, today, _| Ok((day.year(), day.month()) == (today.year(), today.month())), false)?,
            "this-year" => day_test(&|day, today, _| Ok(day.year() == today.year()), false)?,
            _ => false,
        })
    }

    // ---------- what a row answers
    fn shown(&self, source: &Source, name: &str, value: &Value) -> Result<Option<Value>, DriverError> {
        let Some(column) = source.column_by.get(name) else { return Ok(None) };
        if is_empty(Some(value)) {
            return Ok(None);
        }
        let kind = text_at(column, "type");
        if LOOKUP_TYPE_LIST.contains(&kind) {
            for target in column.get("targetList").and_then(Value::as_array).into_iter().flatten() {
                let target = py_str(target);
                let Some(table) = self.store.schema.get("tableList").and_then(Value::as_array).and_then(|list| list.iter().find(|one| text_at(one, "logical") == target)) else { continue };
                let primary_name = table.get("primaryName").filter(|said| dmt_base::value::truthy(Some(said)));
                let Some(primary_name) = primary_name else { continue };
                if let Some(found) = self.store.row_get(&target, &py_str(value))? {
                    // a record without a name shows nothing: the id is what a reader gets
                    return Ok(found.get(&py_str(primary_name)).filter(|said| dmt_base::value::truthy(Some(said))).cloned());
                }
            }
            return Ok(None);
        }
        if CHOICE_TYPE_LIST.contains(&kind) || dmt_base::value::truthy(column.get("choice")) {
            let name = column.get("choice").filter(|said| dmt_base::value::truthy(Some(said))).map(py_str).unwrap_or_default();
            if let Some(choice) = self.choice_by.get(&name) {
                for option in choice.get("optionList").and_then(Value::as_array).into_iter().flatten() {
                    if py_str(option.get("value").unwrap_or(&Value::Null)) == py_str(value) {
                        return Ok(option.get("label").filter(|said| !said.is_null()).cloned());
                    }
                }
            }
        }
        Ok(None)
    }

    /// the attributes of the query in the order it writes them, each with its table
    fn attribute_list(&self) -> Vec<(usize, Element)> {
        let mut out = Vec::new();
        self.attribute_walk(0, &mut out);
        out
    }

    fn attribute_walk(&self, index: usize, out: &mut Vec<(usize, Element)>) {
        let source = &self.source_list[index];
        if source.el.find("all-attributes").is_some() {
            let primary = source.primary_id().to_string();
            for name in std::iter::once(primary.clone()).chain(source.column_by.keys().filter(|name| **name != primary).cloned()) {
                let mut el = Element::new("attribute");
                el.set("name", &name);
                out.push((index, el));
            }
        }
        out.extend(source.el.find_all("attribute").map(|el| (index, el.clone())));
        for &linked in &source.link_list {
            // a link that only keeps or drops rows answers no column
            if self.source_list[linked].is_column_answered() {
                self.attribute_walk(linked, out);
            }
        }
    }

    fn plain_rows(&self, bound_list: &[Bound]) -> Result<(Vec<Value>, Vec<String>), DriverError> {
        let mut lookup_key_list = Vec::new();
        let mut key_list: Vec<(String, usize, String)> = Vec::new();
        for (index, el) in self.attribute_list() {
            let source = &self.source_list[index];
            let name = el.get("name").unwrap_or("").to_lowercase();
            if !source.column_by.contains_key(&name) && name != source.primary_id() {
                return Err(refuse(format!("'{}' entity doesn't contain attribute with Name = '{name}'", source.logical)));
            }
            let alias = el.get("alias").filter(|said| !said.is_empty());
            let key = alias.map(str::to_string).unwrap_or_else(|| source.key_of(&name));
            if source.is_root && alias.is_none() && source.column_by.get(&name).is_some_and(|column| LOOKUP_TYPE_LIST.contains(&text_at(column, "type"))) {
                lookup_key_list.push(key.clone());
            }
            key_list.push((key, index, name));
        }
        let root = &self.source_list[0];
        let primary = root.primary_id().to_string();
        let mut out = Vec::new();
        for bound in bound_list {
            // as Dataverse: the id of the row of the first table is always answered
            let mut value = Map::new();
            value.insert(primary.clone(), bound_get(bound, &root.alias).and_then(|row| row.get(&primary)).cloned().unwrap_or(Value::Null));
            let mut text = Map::new();
            for (key, index, name) in &key_list {
                let source = &self.source_list[*index];
                let Some(found) = bound_get(bound, &source.alias).and_then(|row| row.get(name)).filter(|said| !is_empty(Some(said))) else { continue };
                value.insert(key.clone(), found.clone());
                if let Some(shown) = self.shown(source, name, found)? {
                    text.insert(key.clone(), shown);
                }
            }
            out.push(json!({ "value": value, "text": text }));
        }
        Ok((out, lookup_key_list))
    }

    fn aggregate_rows(&self, bound_list: &[Bound]) -> Result<Vec<Value>, DriverError> {
        let mut group_list: Vec<(String, usize, String)> = Vec::new();
        let mut measure_list: Vec<(String, usize, String, String, bool)> = Vec::new();
        for (index, el) in self.attribute_list() {
            let name = el.get("name").unwrap_or("").to_lowercase();
            let Some(alias) = el.get("alias").filter(|said| !said.is_empty()) else { return Err(refuse("an attribute of an aggregate query has an alias")) };
            if el.get("groupby").is_some_and(|said| said.to_lowercase() == "true") {
                group_list.push((alias.to_string(), index, name));
            } else {
                let function = el.get("aggregate").unwrap_or("").to_lowercase();
                if !AGGREGATE_LIST.contains(&function.as_str()) {
                    return Err(refuse(format!("the local database has no rule for the aggregate {}", if function.is_empty() { "(none)" } else { &function })));
                }
                measure_list.push((alias.to_string(), index, name, function, el.get("distinct").is_some_and(|said| said.to_lowercase() == "true")));
            }
        }
        let held = |bound: &Bound, index: usize, name: &str| -> Option<Value> { bound_get(bound, &self.source_list[index].alias).and_then(|row| row.get(name)).cloned() };
        let mut bucket_list: Vec<(Vec<Option<String>>, Vec<&Bound>)> = Vec::new();
        let mut bucket_at: HashMap<Vec<Option<String>>, usize> = HashMap::new();
        for bound in bound_list {
            let key: Vec<Option<String>> = group_list.iter().map(|(_, index, name)| held(bound, *index, name).filter(|said| !is_empty(Some(said))).map(|said| py_str(&said))).collect();
            match bucket_at.get(&key) {
                Some(at) => bucket_list[*at].1.push(bound),
                None => {
                    bucket_at.insert(key.clone(), bucket_list.len());
                    bucket_list.push((key, vec![bound]));
                }
            }
        }
        if group_list.is_empty() && bucket_list.is_empty() {
            bucket_list.push((Vec::new(), Vec::new()));
        }
        let mut out = Vec::new();
        for (_, member_list) in &bucket_list {
            let mut value = Map::new();
            let mut text = Map::new();
            if let Some(first) = member_list.first() {
                for (alias, index, name) in &group_list {
                    if let Some(raw) = held(first, *index, name).filter(|said| !is_empty(Some(said))) {
                        if let Some(shown) = self.shown(&self.source_list[*index], name, &raw)? {
                            text.insert(alias.clone(), shown);
                        }
                        value.insert(alias.clone(), raw);
                    }
                }
            }
            for (alias, index, name, function, is_distinct) in &measure_list {
                let filled: Vec<Value> = member_list.iter().filter_map(|one| held(one, *index, name)).filter(|said| !is_empty(Some(said))).collect();
                let column = self.source_list[*index].column_by.get(name);
                match function.as_str() {
                    "count" => {
                        value.insert(alias.clone(), json!(member_list.len()));
                    }
                    "countcolumn" => {
                        let counted = if *is_distinct {
                            let mut seen: Vec<String> = filled.iter().map(|one| py_str(one).to_lowercase()).collect();
                            seen.sort();
                            seen.dedup();
                            seen.len()
                        } else {
                            filled.len()
                        };
                        value.insert(alias.clone(), json!(counted));
                    }
                    _ if filled.is_empty() => {}
                    "min" | "max" => {
                        let wanted = if function == "min" { Ordering::Less } else { Ordering::Greater };
                        let mut best = &filled[0];
                        for one in &filled[1..] {
                            if comparable(one, column).compare(&comparable(best, column)) == Some(wanted) {
                                best = one;
                            }
                        }
                        value.insert(alias.clone(), best.clone());
                    }
                    _ => {
                        let number_list: Vec<f64> = filled.iter().filter_map(float_of).collect();
                        if !number_list.is_empty() {
                            let total: f64 = number_list.iter().fold(0.0, |sum, one| sum + one);
                            let answer = if function == "sum" { total } else { total / number_list.len() as f64 };
                            let said = if function == "sum" && answer.is_finite() && answer.fract() == 0.0 && answer.abs() < 9.2e18 { json!(answer as i64) } else { json!(answer) };
                            value.insert(alias.clone(), said);
                        }
                    }
                }
            }
            out.push(json!({ "value": value, "text": text }));
        }
        Ok(out)
    }

    fn ordered(&self, row_list: &mut [Value]) {
        let mut order_list: Vec<(String, bool, Option<Value>)> = Vec::new();
        self.order_walk(0, &mut order_list);
        for (key, is_down, column) in order_list.iter().rev() {
            // what holds nothing first, then numbers, then texts
            let key_of = |row: &Value| -> Option<Key> {
                let said = row["value"].get(key.as_str());
                if is_empty(said) { None } else { Some(comparable(said.unwrap(), column.as_ref())) }
            };
            let compare = |one: &Value, two: &Value| match (key_of(one), key_of(two)) {
                (None, None) => Ordering::Equal,
                (None, Some(_)) => Ordering::Less,
                (Some(_), None) => Ordering::Greater,
                (Some(one), Some(two)) => one.compare(&two).unwrap_or(Ordering::Equal),
            };
            if *is_down {
                row_list.sort_by(|one, two| compare(two, one));
            } else {
                row_list.sort_by(compare);
            }
        }
    }

    fn order_walk(&self, index: usize, out: &mut Vec<(String, bool, Option<Value>)>) {
        let source = &self.source_list[index];
        for el in source.el.find_all("order") {
            let is_down = el.get("descending").is_some_and(|said| said.to_lowercase() == "true");
            match el.get("alias").filter(|said| !said.is_empty()) {
                Some(alias) => out.push((alias.to_string(), is_down, None)),
                None => {
                    let name = el.get("attribute").unwrap_or("").to_lowercase();
                    out.push((source.key_of(&name), is_down, source.column_by.get(&name).cloned()));
                }
            }
        }
        for &linked in &source.link_list {
            self.order_walk(linked, out);
        }
    }
}

/// the rows a FetchXML query answers, as one page of them: the query says which (top, or count and page); without
/// either, the first PAGE_SIZE_DEFAULT
pub fn fetch_run(store: &LocalStore, xml: &str) -> Result<FetchFound, DriverError> {
    let query = Query::new(store, xml)?;
    let bound_list = query.rows()?;
    let mut lookup_key_list = Vec::new();
    let mut row_list = if query.is_aggregate {
        query.aggregate_rows(&bound_list)?
    } else {
        // in the order of the ids of the first table, as a query without an order is read
        let (mut row_list, lookup) = query.plain_rows(&bound_list)?;
        lookup_key_list = lookup;
        if query.fetch.get("distinct").is_some_and(|said| said.to_lowercase() == "true") {
            let primary = query.source_list[0].primary_id().to_string();
            let has_primary = query.attribute_list().iter().any(|(index, el)| query.source_list[*index].is_root && el.get("name").unwrap_or("").to_lowercase() == primary);
            let mut seen: std::collections::HashSet<Vec<(String, String)>> = std::collections::HashSet::new();
            row_list.retain(|row| {
                let mut key: Vec<(String, String)> = row["value"].as_object().into_iter().flatten().filter(|(name, _)| has_primary || **name != primary).map(|(name, said)| (name.clone(), py_str(said))).collect();
                key.sort();
                seen.insert(key)
            });
        }
        row_list
    };
    query.ordered(&mut row_list);
    let table = query.source_list[0].logical.clone();
    if let Some(top) = query.fetch.get("top") {
        let top = int_of(top)?.max(0) as usize;
        row_list.truncate(top);
        return Ok(FetchFound { row_list, is_more: false, lookup_key_list, table });
    }
    let size = match query.fetch.get("count").filter(|said| !said.is_empty()) {
        Some(said) => int_of(said)?,
        None => PAGE_SIZE_DEFAULT,
    }
    .max(1) as usize;
    let page = match query.fetch.get("page").filter(|said| !said.is_empty()) {
        Some(said) => int_of(said)?,
        None => 1,
    }
    .max(1) as usize;
    let start = (page - 1).saturating_mul(size);
    let is_more = row_list.len() > start.saturating_add(size);
    let row_list = row_list.into_iter().skip(start).take(size).collect();
    Ok(FetchFound { row_list, is_more, lookup_key_list, table })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_day_read_as_python_reads_one() {
        let day = |text: &str| day_of(&json!(text)).map(|day| day.to_string());
        assert_eq!(day("2026-12-14T10:00:00Z").as_deref(), Some("2026-12-14"));
        assert_eq!(day("20261214").as_deref(), Some("2026-12-14"));
        assert_eq!(day("2026-W01-1").as_deref(), Some("2025-12-29"));
        assert_eq!(day("2026W011").as_deref(), Some("2025-12-29"));
        assert_eq!(day("2026-W01").as_deref(), Some("2025-12-29"));
        assert_eq!(day("2026-02-30"), None);
        assert_eq!(day("2026-1214"), None);
        assert_eq!(day("x"), None);
    }

    #[test]
    fn a_number_of_the_query_read_as_python_reads_one() {
        assert_eq!(int_of(" 5 ").unwrap(), 5);
        assert_eq!(int_of("1_0").unwrap(), 10);
        assert_eq!(int_of("5.0").unwrap_err().message, "invalid literal for int() with base 10: '5.0'");
    }
}
